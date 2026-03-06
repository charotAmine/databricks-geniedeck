"""
LLM Synthesizer — Databricks Claude Integration (AI Gateway)

Sends a deep-research Markdown report to a Claude model hosted on
Databricks AI Gateway and returns structured slide JSON.

Environment variables required:
    DATABRICKS_TOKEN      – a valid PAT or OAuth token
    CLAUDE_ENDPOINT_URL   – full AI Gateway URL for chat completions
    CLAUDE_MODEL_NAME     – model name (e.g. databricks-claude-sonnet-4-5)
"""

import json
import logging
import os
import re
from typing import Any, Dict

import httpx
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("llm_processor")

SLIDE_SCHEMA_DESCRIPTION = """\
Return a JSON object with this exact schema (no extra keys).
EVERY slide object MUST include a "pitch" key — the speaker talking points
for that slide (2-4 sentences a presenter would say out loud).

{
  "deck_title": "string",
  "deck_subtitle": "string",
  "slides": [
    {
      "layout": "title",
      "title": "string",
      "subtitle": "string",
      "pitch": "string"
    },
    {
      "layout": "section_header",
      "title": "string",
      "pitch": "string"
    },
    {
      "layout": "content",
      "title": "string",
      "bullets": ["string", ...],
      "pitch": "string"
    },
    {
      "layout": "two_column",
      "title": "string",
      "left_title": "string",
      "left_bullets": ["string", ...],
      "right_title": "string",
      "right_bullets": ["string", ...],
      "pitch": "string"
    },
    {
      "layout": "key_metrics",
      "title": "string",
      "metrics": [
        {"label": "string", "value": "string", "detail": "string"}
      ],
      "pitch": "string"
    },
    // --- Chart slides: use ONLY when the report contains numeric data ---
    // --- worth visualising. Pick the chart type that fits best.       ---
    // --- EVERY chart slide MUST include 2-4 "bullets" that explain   ---
    // --- what the chart shows, key observations, and implications.   ---
    {
      "layout": "bar_chart",
      "title": "string",
      "chart_data": {
        "categories": ["string – use FULL names, never abbreviate", ...],
        "series": [
          {"name": "string", "values": [number, ...]}
        ],
        "y_axis_label": "string – unit/label for the value axis (e.g. 'EV/EBITDA (x)', 'Revenue ($M)')"
      },
      "bullets": ["string – key insight about the chart", ...],
      "pitch": "string"
    },
    {
      "layout": "line_chart",
      "title": "string",
      "chart_data": {
        "categories": ["string", ...],
        "series": [
          {"name": "string", "values": [number, ...]}
        ],
        "y_axis_label": "string – unit/label for the value axis"
      },
      "bullets": ["string – key insight about the chart", ...],
      "pitch": "string"
    },
    {
      "layout": "pie_chart",
      "title": "string",
      "chart_data": {
        "categories": ["string – use FULL names, never abbreviate", ...],
        "values": [number, ...]
      },
      "bullets": ["string – key insight about the chart", ...],
      "pitch": "string"
    },
    {
      "layout": "takeaway",
      "title": "string",
      "message": "string – one bold sentence",
      "supporting_points": ["string", ...],
      "pitch": "string"
    }
  ]
}
"""

SYSTEM_PROMPT = f"""\
You are an expert management-consulting presentation designer.

The user will give you a detailed research report (Markdown or plain text).
Your job is to distill it into a compelling executive slide deck of 8-15 slides.

Rules:
1. Start with a "title" slide, then use "section_header" to divide major themes.
2. Prefer "key_metrics" when the report contains standout KPIs.
3. Use "two_column" for comparisons, pros/cons, or before/after.
4. Use "content" for explanatory bullets (max 6 bullets, each ≤ 20 words).
5. End with a "takeaway" slide summarising the #1 insight and next steps.
6. Write like a senior banker: concise, data-driven, no filler.
7. Every bullet must add unique insight — never repeat information.
8. EVERY slide MUST have a "pitch" field — what the presenter says out loud
   (2-4 natural sentences, conversational but authoritative).
9. USE CHARTS when the report contains numeric comparisons or trends:
   - "bar_chart" for comparing values across categories (e.g. multiples by company).
   - "line_chart" for trends over time (e.g. market growth by year).
   - "pie_chart" for proportional breakdowns (e.g. deal mix by type).
   Include at least 2-3 chart slides when the data supports it.
   All numeric values in chart_data MUST be actual numbers, not strings.
10. EVERY chart slide MUST include 2-4 "bullets" explaining the chart: what
    it shows, standout data points, and what it means for the thesis.
11. NEVER abbreviate category names — use full labels (e.g. "Financial Services"
    not "Financial Serv…", "Consumer Staples" not "Consumer Sta…").
12. ALWAYS provide "y_axis_label" on bar_chart and line_chart slides
    (e.g. "EV/EBITDA (x)", "Revenue ($M)", "Growth (%)").

Output ONLY the JSON object described below. No markdown fences, no commentary.

{SLIDE_SCHEMA_DESCRIPTION}
"""


def _get_endpoint_url(endpoint_url: str | None = None) -> str:
    url = endpoint_url or os.getenv("CLAUDE_ENDPOINT_URL", "")
    if not url:
        raise ValueError(
            "CLAUDE_ENDPOINT_URL is not set. "
            "Set it in .env or pass endpoint_url to synthesize_to_slides()."
        )
    return url


def _get_headers() -> Dict[str, str]:
    token = os.getenv("DATABRICKS_TOKEN", "")
    if not token:
        raise ValueError(
            "DATABRICKS_TOKEN is not set. "
            "Export it or add it to a .env file in the project root."
        )
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def _extract_json(raw: str) -> Dict[str, Any]:
    """Robustly extract the JSON object from the LLM response,
    handling markdown fences or leading/trailing prose."""
    # Strip markdown code fences if present
    cleaned = re.sub(r"```(?:json)?\s*", "", raw)
    cleaned = cleaned.strip()

    # Find the outermost { ... }
    start = cleaned.find("{")
    if start == -1:
        raise ValueError("No JSON object found in LLM response")
    depth, end = 0, start
    for i in range(start, len(cleaned)):
        if cleaned[i] == "{":
            depth += 1
        elif cleaned[i] == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    return json.loads(cleaned[start:end])


def synthesize_to_slides(
    deep_research_text: str,
    endpoint_url: str | None = None,
    model_name: str | None = None,
    max_tokens: int = 8192,
    temperature: float = 0.3,
) -> Dict[str, Any]:
    """Send the research report to Claude on Databricks and return slide JSON.

    Parameters
    ----------
    deep_research_text : str
        The full Markdown / plain-text report from Genie Deep Research.
    endpoint_url : str, optional
        Full AI Gateway URL.  Falls back to CLAUDE_ENDPOINT_URL env var.
    model_name : str, optional
        Model name to send in the payload.  Falls back to CLAUDE_MODEL_NAME.
    max_tokens : int
        Maximum tokens for Claude's response.
    temperature : float
        Sampling temperature (lower = more deterministic).

    Returns
    -------
    dict
        Parsed slide-deck JSON matching the schema above.
    """
    url = _get_endpoint_url(endpoint_url)
    headers = _get_headers()
    model = model_name or os.getenv("CLAUDE_MODEL_NAME", "databricks-claude-sonnet-4-5")

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": deep_research_text},
        ],
        "max_tokens": max_tokens,
        "temperature": temperature,
    }

    logger.info("Calling Databricks Claude endpoint: %s", url)

    resp = httpx.post(url, headers=headers, json=payload, timeout=120.0)
    resp.raise_for_status()

    body = resp.json()
    raw_text = (
        body.get("choices", [{}])[0]
        .get("message", {})
        .get("content", "")
    )

    if not raw_text:
        raise RuntimeError(
            f"Empty response from model endpoint. Full body: {json.dumps(body)[:500]}"
        )

    slide_data = _extract_json(raw_text)

    if "slides" not in slide_data:
        raise ValueError(
            "LLM response JSON is missing the 'slides' key. "
            f"Keys received: {list(slide_data.keys())}"
        )

    logger.info(
        "Synthesised %d slides from research report", len(slide_data["slides"])
    )
    return slide_data
