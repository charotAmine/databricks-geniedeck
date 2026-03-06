"""
Deep Research → Executive Deck — Flask Backend

API endpoints:
  GET  /api/presentations          – list presentation templates
  POST /api/generate               – SSE stream: genie progress → claude → pptx
  GET  /api/download/<filename>    – download generated .pptx
"""

import asyncio
import json
import logging
import os
import importlib.util
import uuid
import time

from flask import Flask, Response, jsonify, request, send_from_directory
from flask_cors import CORS
from dotenv import load_dotenv

load_dotenv()

from llm_processor import synthesize_to_slides
from ppt_builder import create_ergonomic_deck
from teams_presenter import TeamsPresenter

# Import Genie client from file with spaces in name
_genie_path = os.path.join(os.path.dirname(__file__), "genie_deep_research (2).py")
_spec = importlib.util.spec_from_file_location("genie_deep_research", _genie_path)
_genie_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_genie_mod)
GenieDeepResearchClient = _genie_mod.GenieDeepResearchClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("app")

app = Flask(__name__, static_folder="frontend/dist", static_url_path="")
CORS(app)

GENERATED_DIR = os.path.join(os.path.dirname(__file__), "generated")
os.makedirs(GENERATED_DIR, exist_ok=True)

PRESENTATIONS = [
    {
        "id": "comps", "icon": "bar-chart-2",
        "title": "Comparable Company Analysis",
        "desc": "Peer group benchmarking with EV/EBITDA, EV/Revenue, margins, and growth rates across sectors.",
        "query": (
            "Create a detailed comparable company analysis. "
            "For each sector, list all companies with their market cap, enterprise value, "
            "revenue, EBITDA, EV/EBITDA multiple, EV/Revenue multiple, EBITDA margin, "
            "revenue growth, and net margin. Highlight the highest and lowest valuations. "
            "Include a sector-level summary of median multiples."
        ),
    },
    {
        "id": "precedent", "icon": "handshake",
        "title": "Precedent Transactions",
        "desc": "Historical M&A deal analysis — multiples paid, premiums, advisors, and deal structure.",
        "query": (
            "Analyse all precedent M&A transactions. For each deal show acquirer, target, "
            "deal value, EV/Revenue multiple, EV/EBITDA multiple, premium paid, payment type, "
            "and advisors. Calculate median and mean multiples by sector. "
            "Identify deals with highest premiums. Separate completed from pending."
        ),
    },
    {
        "id": "pipeline", "icon": "trending-up",
        "title": "Deal Pipeline Review",
        "desc": "Active mandates, expected fees, win rates, and banker workload.",
        "query": (
            "Provide a comprehensive deal pipeline review. Show all deals grouped by stage. "
            "For each deal include client, deal type, size, expected fee, probability, "
            "lead banker, and region. Calculate total probability-weighted fees. "
            "Summarize performance by banker and by region."
        ),
    },
    {
        "id": "sector", "icon": "globe",
        "title": "Sector & Market Overview",
        "desc": "Market sizing, growth rates, M&A volumes, IPO activity, and key trends by sector.",
        "query": (
            "Create a comprehensive sector overview. For each sector show "
            "market size, growth rate, M&A deal count, total M&A value, "
            "average EV/EBITDA and EV/Revenue multiples, IPO count and proceeds. "
            "Highlight key trends. Rank sectors by growth and M&A activity."
        ),
    },
    {
        "id": "valuation", "icon": "diamond",
        "title": "Valuation Football Field",
        "desc": "Multi-methodology valuation ranges — comps vs precedents, side by side.",
        "query": (
            "Build a valuation overview combining comps and precedent multiples. "
            "For each sector show min, median, max EV/EBITDA from public comps vs "
            "precedent transactions. Also EV/Revenue from both. "
            "Identify sectors with widest gap between trading and transaction multiples."
        ),
    },
    {
        "id": "custom", "icon": "pen-tool",
        "title": "Custom Presentation",
        "desc": "Write your own research question and generate a tailored deck.",
        "query": "",
    },
]


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/api/presentations")
def get_presentations():
    return jsonify(PRESENTATIONS)


@app.route("/api/generate", methods=["POST"])
def generate():
    body = request.json or {}
    pres_id = body.get("presentation_id", "custom")
    custom_query = body.get("custom_query", "")
    pasted_report = body.get("pasted_report", "")

    pres = next((p for p in PRESENTATIONS if p["id"] == pres_id), None)
    query = custom_query if pres_id == "custom" else (pres["query"] if pres else "")

    def stream():
        report_text = None

        # ── STEP 1: Get report ───────────────────────────────────────
        if pasted_report and pasted_report.strip():
            yield _sse("step", {"id": "report", "label": "Using pasted report", "status": "done"})
            report_text = pasted_report.strip()
        elif query:
            yield _sse("step", {"id": "genie_init", "label": "Initialising Genie Deep Research", "status": "running"})

            space_id = os.getenv("GENIE_SPACE_ID", "01f1188363ec16e5a6399fb48becfe2c")
            client = GenieDeepResearchClient()

            # Step 1a: create conversation
            yield _sse("step", {"id": "genie_conv", "label": "Creating research conversation", "status": "running"})
            try:
                conv_id = asyncio.run(client._create_conversation(space_id, query))
            except Exception as e:
                yield _sse("error", {"message": f"Failed to create conversation: {e}"})
                return
            if not conv_id:
                yield _sse("error", {"message": "Failed to create conversation — check space ID & permissions"})
                return
            yield _sse("step", {"id": "genie_conv", "label": "Conversation created", "status": "done"})

            # Step 1b: send message
            yield _sse("step", {"id": "genie_msg", "label": "Sending research query", "status": "running"})
            try:
                msg_id = asyncio.run(client._send_message(space_id, conv_id, query))
            except Exception as e:
                yield _sse("error", {"message": f"Failed to send message: {e}"})
                return
            if not msg_id:
                yield _sse("error", {"message": "Failed to send research query"})
                return
            yield _sse("step", {"id": "genie_msg", "label": "Query sent to Genie", "status": "done"})

            # Step 1c: poll for results with live reasoning steps
            yield _sse("step", {"id": "genie_research", "label": "Genie is researching your data …", "status": "running"})
            seen_steps = set()
            result = None
            poll_url = f"{client._host}/api/2.0/data-rooms/{space_id}/conversations/{conv_id}/messages/{msg_id}"
            headers = client._get_auth_headers()
            interval = 2.0

            import httpx
            for attempt in range(120):
                try:
                    resp = httpx.get(poll_url, headers=headers, timeout=30.0)
                    if resp.status_code != 200:
                        time.sleep(interval)
                        continue
                    data = resp.json()
                    status = data.get("status", "UNKNOWN")
                    is_final = data.get("is_final", False)

                    # Extract and stream reasoning steps
                    steps = client._extract_reasoning_steps(data)
                    for step in steps:
                        step_key = f"{step.type}:{step.title}"
                        if step_key not in seen_steps:
                            seen_steps.add(step_key)
                            icon = {"thinking": "brain", "sub_question": "search", "query": "database", "report": "file-text"}.get(step.type, "loader")
                            yield _sse("genie_step", {
                                "type": step.type,
                                "title": step.title,
                                "content": (step.content or "")[:200],
                                "status": step.status,
                                "icon": icon,
                            })

                    if status == "COMPLETED" and is_final:
                        final = client._extract_final_results(data, steps)
                        result = final
                        break
                    if status in ("FAILED", "CANCELLED"):
                        err = data.get("error", {}).get("message", "Research failed")
                        yield _sse("error", {"message": err})
                        return

                    time.sleep(interval)
                    interval = min(interval * 1.05, 5.0)
                except Exception:
                    time.sleep(interval)

            if not result or not result.success:
                yield _sse("error", {"message": "Timeout waiting for Genie research"})
                return

            report_text = result.report_summary
            if not report_text:
                yield _sse("error", {"message": "Genie returned no report summary"})
                return

            yield _sse("step", {"id": "genie_research", "label": f"Research complete — {len(report_text):,} chars", "status": "done"})
            yield _sse("step", {"id": "genie_init", "label": "Genie Deep Research complete", "status": "done"})
        else:
            yield _sse("error", {"message": "No query or report provided"})
            return

        # ── STEP 2: Claude synthesis ─────────────────────────────────
        yield _sse("step", {"id": "claude", "label": "Claude is designing your slides …", "status": "running"})
        try:
            slide_json = synthesize_to_slides(
                report_text,
                endpoint_url=os.getenv("CLAUDE_ENDPOINT_URL"),
                model_name=os.getenv("CLAUDE_MODEL_NAME"),
            )
        except Exception as e:
            yield _sse("error", {"message": f"Claude synthesis failed: {e}"})
            return
        n = len(slide_json.get("slides", []))
        yield _sse("step", {"id": "claude", "label": f"Synthesised {n} slides with speaker notes", "status": "done"})

        # ── STEP 3: Build PPTX ───────────────────────────────────────
        yield _sse("step", {"id": "pptx", "label": "Building PowerPoint deck …", "status": "running"})
        filename = f"deck_{uuid.uuid4().hex[:8]}.pptx"
        out_path = os.path.join(GENERATED_DIR, filename)
        try:
            create_ergonomic_deck(slide_json, output_path=out_path)
        except Exception as e:
            yield _sse("error", {"message": f"PPTX build failed: {e}"})
            return
        yield _sse("step", {"id": "pptx", "label": "PowerPoint ready for download", "status": "done"})

        # ── DONE ─────────────────────────────────────────────────────
        yield _sse("complete", {"slides": slide_json, "file": filename, "report": report_text})

    return Response(stream(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })


@app.route("/api/download/<filename>")
def download(filename):
    return send_from_directory(GENERATED_DIR, filename, as_attachment=True)


@app.route("/api/narrate", methods=["POST"])
def narrate():
    """Stream GPT Audio narration for a slide's pitch text.

    Request body: { "text": "...", "slide_title": "..." }
    Response: SSE with events 'audio' (base64 PCM16 chunks) and 'transcript'.
    """
    import httpx

    body = request.json or {}
    text = body.get("text", "")
    slide_title = body.get("slide_title", "")

    if not text:
        return jsonify({"error": "No text provided"}), 400

    endpoint = os.getenv("GPT_AUDIO_ENDPOINT", "")
    token = os.getenv("DATABRICKS_TOKEN", "")
    if not endpoint or not token:
        return jsonify({"error": "GPT_AUDIO_ENDPOINT or DATABRICKS_TOKEN not set"}), 500

    system_prompt = (
        "You are narrating a presentation slide. You receive the slide content "
        "(title, data, bullets) and speaker notes. Deliver a smooth narration that "
        "covers what is on the slide using the speaker notes as your script. "
        "Stay faithful to the actual data and speaker notes — do not invent numbers "
        "or facts. Never add bracketed stage directions like '[Confident tone]' or "
        "'[Pause]'. Just speak naturally and clearly."
    )
    user_prompt = text

    payload = {
        "messages": [
            {"role": "system", "content": [{"type": "text", "text": system_prompt}]},
            {"role": "user", "content": [{"type": "text", "text": user_prompt}]},
        ],
        "temperature": 0.7,
        "top_p": 0.95,
        "max_tokens": 4096,
        "modalities": ["text", "audio"],
        "audio": {"voice": "alloy", "format": "pcm16"},
        "stream": True,
    }

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    def stream():
        try:
            with httpx.stream("POST", endpoint, json=payload, headers=headers, timeout=120.0) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line or line.strip() == "":
                        continue
                    if line.startswith("data: [DONE]"):
                        yield _sse("narrate_done", {})
                        break
                    if not line.startswith("data: "):
                        continue
                    try:
                        chunk = json.loads(line[6:])
                    except json.JSONDecodeError:
                        continue

                    choices = chunk.get("choices", [])
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {})
                    audio = delta.get("audio")
                    if not audio:
                        continue

                    audio_data = audio.get("data")
                    transcript = audio.get("transcript")

                    if transcript:
                        yield _sse("narrate_transcript", {"text": transcript})
                    if audio_data:
                        yield _sse("narrate_audio", {"data": audio_data})

        except Exception as e:
            logger.error("Narrate error: %s", e)
            yield _sse("narrate_error", {"message": str(e)})

    return Response(stream(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })


SLIDES_DIR = os.path.join(GENERATED_DIR, "slides")
AUDIO_DIR = os.path.join(GENERATED_DIR, "audio")
SLIDE_VIEWER_PATH = os.path.join(os.path.dirname(__file__), "slide_viewer.html")


@app.route("/api/slide-viewer")
def slide_viewer():
    return send_from_directory(os.path.dirname(SLIDE_VIEWER_PATH), "slide_viewer.html")


@app.route("/api/slide-image/<filename>")
def slide_image(filename):
    return send_from_directory(SLIDES_DIR, filename)


@app.route("/api/slide-audio/<filename>")
def slide_audio(filename):
    return send_from_directory(AUDIO_DIR, filename)


@app.route("/api/present", methods=["POST"])
def present():
    """Join a Teams meeting, share slides, and play narration.

    Request body: { "meeting_url": "...", "guest_name": "...", "filename": "...",
                    "slides_json": { ... } }
    Response: SSE stream of progress events.
    """
    body = request.json or {}
    meeting_url = body.get("meeting_url", "")
    guest_name = body.get("guest_name", os.getenv("TEAMS_GUEST_NAME", "AI Presenter"))
    filename = body.get("filename", "")
    slides_json = body.get("slides_json", {})

    if not meeting_url:
        return jsonify({"error": "No meeting_url provided"}), 400
    if not filename:
        return jsonify({"error": "No filename provided"}), 400

    def stream():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        presenter = TeamsPresenter(generated_dir=GENERATED_DIR)

        try:
            # Phase 1: Prepare assets
            async def run_prepare():
                events = []
                async for evt in presenter.prepare_assets(filename, slides_json):
                    events.append(evt)
                return events

            for evt in loop.run_until_complete(run_prepare()):
                yield _sse(evt["event"], evt["data"])

            # Phase 2: Join meeting
            async def run_join():
                events = []
                async for evt in presenter.join_meeting(meeting_url, guest_name):
                    events.append(evt)
                return events

            for evt in loop.run_until_complete(run_join()):
                yield _sse(evt["event"], evt["data"])

            # Phase 3: Present slides
            async def run_present():
                events = []
                async for evt in presenter.present():
                    events.append(evt)
                return events

            for evt in loop.run_until_complete(run_present()):
                yield _sse(evt["event"], evt["data"])

            # Phase 4: Leave
            loop.run_until_complete(presenter.leave())
            yield _sse("present_done", {"status": "complete"})

        except Exception as e:
            logger.error("Present error: %s", e, exc_info=True)
            yield _sse("present_error", {"message": str(e)})
            try:
                loop.run_until_complete(presenter.leave())
            except Exception:
                pass
        finally:
            loop.close()

    return Response(stream(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })


@app.route("/api/export-video", methods=["POST"])
def export_video():
    """Generate a narrated MP4 video from a presentation.

    Request body: { "filename": "deck_xxx.pptx", "slides_json": { ... } }
    Response: SSE stream of progress, ending with a download link.
    """
    from video_exporter import export_presentation_video

    body = request.json or {}
    filename = body.get("filename", "")
    slides_json = body.get("slides_json", {})

    if not filename:
        return jsonify({"error": "No filename provided"}), 400

    def stream():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        presenter = TeamsPresenter(generated_dir=GENERATED_DIR)

        try:
            # Phase 1: Prepare assets (PPTX → PNGs + generate audio for ALL slides)
            yield _sse("export_status", {"status": "preparing", "detail": "Converting slides & generating audio…"})

            async def run_prepare():
                events = []
                async for evt in presenter.prepare_assets(filename, slides_json):
                    events.append(evt)
                return events

            for evt in loop.run_until_complete(run_prepare()):
                yield _sse(evt["event"], evt["data"])

            slide_pngs = [str(p) for p in presenter.slide_pngs]
            slide_wavs = [str(p) for p in presenter.slide_wavs]

            if not slide_pngs:
                yield _sse("export_error", {"message": "No slides found"})
                return

            # Phase 2: Export to MP4
            yield _sse("export_status", {"status": "encoding", "detail": f"Encoding {len(slide_pngs)} slides to video…"})

            video_name = filename.replace(".pptx", ".mp4")
            video_path = os.path.join(GENERATED_DIR, video_name)

            def on_progress(i, total):
                pass  # SSE can't be sent from callback in sync context

            export_presentation_video(
                slide_pngs=slide_pngs,
                slide_wavs=slide_wavs,
                output_path=video_path,
                on_progress=on_progress,
            )

            yield _sse("export_status", {"status": "done", "detail": "Video ready for download"})
            yield _sse("export_complete", {"file": video_name})

        except Exception as e:
            logger.error("Export video error: %s", e, exc_info=True)
            yield _sse("export_error", {"message": str(e)})
        finally:
            loop.close()

    return Response(stream(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })


if __name__ == "__main__":
    app.run(debug=True, port=5001)
