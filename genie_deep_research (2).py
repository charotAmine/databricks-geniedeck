"""
Databricks Genie Deep Research Client

Implements the full Deep Research flow:
  1. Create a DEEP_RESEARCH conversation
  2. Send a message with force_deep_research_planning
  3. Poll for results, extracting chain-of-thought reasoning steps
"""

import asyncio
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import httpx
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("genie_deep_research")


# ─── Data classes ────────────────────────────────────────────────────────────


@dataclass
class ResearchStep:
    type: str  # "report", "thinking", "sub_question", "query"
    title: str
    content: str = ""
    query: Optional[str] = None
    statement_id: Optional[str] = None
    statement_id_signature: Optional[str] = None
    status: str = "running"  # "running", "completed"


@dataclass
class DeepResearchResult:
    success: bool
    data: List[Dict[str, Any]] = field(default_factory=list)
    sql: Optional[str] = None
    report_summary: Optional[str] = None
    reasoning_steps: List[ResearchStep] = field(default_factory=list)
    is_final: bool = False
    error: Optional[str] = None


# ─── Client ──────────────────────────────────────────────────────────────────


class GenieDeepResearchClient:
    """Async client for Databricks Genie Deep Research API."""

    def __init__(
        self,
        host: Optional[str] = None,
        token: Optional[str] = None,
        space_id: Optional[str] = None,
    ):
        self._host = (host or os.getenv("DATABRICKS_HOST", "")).rstrip("/")
        self._token = token or os.getenv("DATABRICKS_TOKEN", "")
        self._space_id = space_id or os.getenv("GENIE_SPACE_ID", "")

    # ── Auth ─────────────────────────────────────────────────────────────

    def _get_auth_headers(self) -> Dict[str, str]:
        if not self._token:
            raise ValueError("DATABRICKS_TOKEN is not set")
        return {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }

    # ── Public API ───────────────────────────────────────────────────────

    async def test_connection(self) -> bool:
        """Quick check that the workspace is reachable and token is valid."""
        url = f"{self._host}/api/2.0/preview/sql/data_sources"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, headers=self._get_auth_headers())
                logger.info(f"Connection test: HTTP {resp.status_code}")
                return resp.status_code == 200
        except Exception as e:
            logger.error(f"Connection test failed: {e}")
            return False

    async def list_genie_spaces(self) -> List[Dict[str, Any]]:
        """List available Genie spaces to find valid space IDs."""
        url = f"{self._host}/api/2.0/genie/spaces"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, headers=self._get_auth_headers())
                if resp.status_code == 200:
                    data = resp.json()
                    spaces = data.get("spaces", data) if isinstance(data, dict) else data
                    return spaces if isinstance(spaces, list) else [data]
                else:
                    logger.warning(f"List spaces: HTTP {resp.status_code} — {resp.text[:300]}")
                    return []
        except Exception as e:
            logger.error(f"List spaces failed: {e}")
            return []

    async def deep_research(
        self,
        query: str,
        space_id: Optional[str] = None,
    ) -> DeepResearchResult:
        """
        Full Deep Research flow:
          1. Create conversation
          2. Send message
          3. Poll until COMPLETED / FAILED
        """
        sid = space_id or self._space_id
        if not sid:
            return DeepResearchResult(success=False, error="No Genie Space ID provided")

        try:
            # Step 1 — create conversation
            logger.info("Step 1: Creating Deep Research conversation...")
            conversation_id = await self._create_conversation(sid, query)
            if not conversation_id:
                return DeepResearchResult(
                    success=False,
                    error="Failed to create conversation (check space_id & permissions)",
                )

            # Step 2 — send message
            logger.info(f"Step 2: Sending message to conversation {conversation_id}...")
            message_id = await self._send_message(sid, conversation_id, query)
            if not message_id:
                return DeepResearchResult(
                    success=False,
                    error="Failed to send message",
                )

            # Step 3 — poll for results
            logger.info(f"Step 3: Polling for results (message {message_id})...")
            result = await self._poll_results(sid, conversation_id, message_id)
            return result

        except Exception as e:
            logger.error(f"Deep Research failed: {e}")
            return DeepResearchResult(success=False, error=str(e))

    # ── Internal helpers ─────────────────────────────────────────────────

    async def _create_conversation(self, space_id: str, query: str) -> Optional[str]:
        url = f"{self._host}/api/2.0/data-rooms/{space_id}/conversations"
        payload = {
            "title": query[:100],
            "model": "SMART_AI",
            "visibility": "PRIVATE",
            "conversation_type": "DEEP_RESEARCH",
        }
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    url, headers=self._get_auth_headers(), json=payload
                )
                if resp.status_code not in (200, 201):
                    logger.error(
                        f"Create conversation: HTTP {resp.status_code} — {resp.text[:500]}"
                    )
                    return None
                data = resp.json()
                cid = data.get("conversation_id") or data.get("id")
                logger.info(f"Conversation created: {cid}")
                return cid
        except Exception as e:
            logger.error(f"Create conversation error: {e}")
            return None

    async def _send_message(
        self, space_id: str, conversation_id: str, content: str
    ) -> Optional[str]:
        url = f"{self._host}/api/2.0/data-rooms/{space_id}/conversations/{conversation_id}/messages"
        payload = {
            "content": content,
            "client_context": {
                "genie_app_context": {
                    "force_deep_research_planning": True,
                    "enable_verification": False,
                }
            },
        }
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    url, headers=self._get_auth_headers(), json=payload
                )
                if resp.status_code not in (200, 201):
                    logger.error(
                        f"Send message: HTTP {resp.status_code} — {resp.text[:500]}"
                    )
                    return None
                data = resp.json()
                mid = data.get("message_id") or data.get("id")
                logger.info(f"Message sent: {mid}")
                return mid
        except Exception as e:
            logger.error(f"Send message error: {e}")
            return None

    async def _poll_results(
        self,
        space_id: str,
        conversation_id: str,
        message_id: str,
        max_attempts: int = 120,
        poll_interval: float = 2.0,
        max_poll_interval: float = 5.0,
    ) -> DeepResearchResult:
        url = f"{self._host}/api/2.0/data-rooms/{space_id}/conversations/{conversation_id}/messages/{message_id}"
        headers = self._get_auth_headers()
        current_interval = poll_interval

        for attempt in range(max_attempts):
            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    resp = await client.get(url, headers=headers)

                    if resp.status_code != 200:
                        logger.warning(
                            f"Poll #{attempt+1}: HTTP {resp.status_code}"
                        )
                        await asyncio.sleep(current_interval)
                        continue

                    data = resp.json()
                    status = data.get("status", "UNKNOWN")
                    is_final = data.get("is_final", False)

                    # Extract reasoning steps so far
                    steps = self._extract_reasoning_steps(data)
                    active_steps = [s for s in steps if s.status == "running"]

                    logger.info(
                        f"Poll #{attempt+1}: status={status}, is_final={is_final}, "
                        f"steps={len(steps)}, active={len(active_steps)}"
                    )

                    if status == "COMPLETED" and is_final:
                        return self._extract_final_results(data, steps)

                    if status in ("FAILED", "CANCELLED"):
                        err = data.get("error", {}).get("message", "Query failed")
                        return DeepResearchResult(
                            success=False,
                            error=err,
                            reasoning_steps=steps,
                        )

                    await asyncio.sleep(current_interval)
                    current_interval = min(current_interval * 1.1, max_poll_interval)

            except Exception as e:
                logger.warning(f"Poll #{attempt+1} error: {e}")
                await asyncio.sleep(current_interval)

        return DeepResearchResult(
            success=False, error="Timeout waiting for Deep Research response"
        )

    # ── Parsing helpers ──────────────────────────────────────────────────

    def _extract_reasoning_steps(self, data: Dict[str, Any]) -> List[ResearchStep]:
        steps: List[ResearchStep] = []
        attachments = data.get("attachments", [])

        for att in attachments:
            if "deep_research_report" in att:
                report = att["deep_research_report"]
                summary = report.get("report_summary", "")
                initial = report.get("initial_question", "")
                if summary:
                    steps.append(
                        ResearchStep(
                            type="report",
                            title="Research Complete",
                            content=summary,
                            status="completed",
                        )
                    )
                elif initial:
                    steps.append(
                        ResearchStep(
                            type="thinking",
                            title="Analyzing Question",
                            content=f"Understanding: {initial}",
                            status="running",
                        )
                    )

            if "sub_question" in att:
                sq = att["sub_question"]
                title = sq.get("title", "Investigating...")
                title = title.replace("{{", "").replace("}}", "")
                steps.append(
                    ResearchStep(
                        type="sub_question",
                        title=title,
                        status="completed" if sq.get("attachment_ids") else "running",
                    )
                )

            if "research_thought" in att:
                thought = att["research_thought"]
                steps.append(
                    ResearchStep(
                        type="thinking",
                        title=thought.get("title", "Thinking..."),
                        content=thought.get("thought", ""),
                        status="completed",
                    )
                )

            if "query" in att:
                qi = att["query"]
                steps.append(
                    ResearchStep(
                        type="query",
                        title=qi.get("title", "Executing Query"),
                        content=qi.get("description", ""),
                        query=qi.get("query"),
                        statement_id=qi.get("statement_id"),
                        statement_id_signature=qi.get("statement_id_signature"),
                        status="completed" if qi.get("statement_id") else "running",
                    )
                )

        return steps

    def _extract_final_results(
        self, data: Dict[str, Any], reasoning_steps: List[ResearchStep]
    ) -> DeepResearchResult:
        attachments = data.get("attachments", [])
        report_summary = None
        generated_sql = None
        query_infos: List[Dict[str, Any]] = []

        for att in attachments:
            if "deep_research_report" in att:
                report_summary = att["deep_research_report"].get("report_summary")

            if "query" in att:
                qi = att["query"]
                sid = qi.get("statement_id")
                if sid:
                    query_infos.append(
                        {
                            "statement_id": sid,
                            "signature": qi.get("statement_id_signature"),
                        }
                    )
                    if not generated_sql:
                        generated_sql = qi.get("query")

        logger.info(
            f"Final: report={'yes' if report_summary else 'no'}, "
            f"sql={'yes' if generated_sql else 'no'}, "
            f"queries={len(query_infos)}, steps={len(reasoning_steps)}"
        )

        return DeepResearchResult(
            success=True,
            sql=generated_sql,
            report_summary=report_summary,
            reasoning_steps=reasoning_steps,
            is_final=True,
        )
