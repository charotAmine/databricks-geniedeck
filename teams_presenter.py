"""
Teams Meeting Presenter Bot

Joins a Microsoft Teams meeting as a guest via Playwright, shares a browser tab
showing slides, and plays GPT Audio narration through an injected MediaStream.

Usage (called from app.py):
    presenter = TeamsPresenter(generated_dir="generated")
    await presenter.prepare_assets("deck_abc123.pptx", slides_json)
    await presenter.join_meeting(meeting_url, guest_name)
    async for event in presenter.present():
        yield event   # SSE-style dicts
    await presenter.leave()
"""

import asyncio
import base64
import json
import logging
import os
import wave
from pathlib import Path

import httpx
from pdf2image import convert_from_path
from playwright.async_api import async_playwright

logger = logging.getLogger("teams_presenter")

SAMPLE_RATE = 24000
NUM_CHANNELS = 1
SAMPLE_WIDTH = 2  # 16-bit PCM


class TeamsPresenter:

    def __init__(self, generated_dir: str = "generated", flask_port: int = 5001):
        self.generated_dir = Path(generated_dir)
        self.generated_dir.mkdir(exist_ok=True)
        self.flask_port = flask_port

        self.slide_pngs: list[Path] = []
        self.slide_wavs: list[Path] = []
        self.slide_durations: list[float] = []

        self._playwright = None
        self._browser = None
        self._context = None
        self._teams_page = None
        self._viewer_page = None

    # ── Asset Preparation ────────────────────────────────────────────────

    async def prepare_assets(self, pptx_filename: str, slides_json: dict):
        """Convert PPTX to PNGs and generate WAV files for each slide."""
        pptx_path = self.generated_dir / pptx_filename
        if not pptx_path.exists():
            raise FileNotFoundError(f"PPTX not found: {pptx_path}")

        yield {"event": "present_status", "data": {"status": "preparing", "detail": "Converting slides to images…"}}
        self.slide_pngs = await self._pptx_to_pngs(pptx_path)

        slides = slides_json.get("slides", [])
        yield {"event": "present_status", "data": {"status": "preparing", "detail": f"Generating audio for {len(slides)} slides…"}}
        self.slide_wavs = []
        self.slide_durations = []

        for i, slide in enumerate(slides):
            yield {"event": "present_status", "data": {"status": "preparing_audio", "detail": f"Audio for slide {i + 1}/{len(slides)}", "slide": i}}
            wav_path, duration = await self._generate_slide_audio(i, slide)
            self.slide_wavs.append(wav_path)
            self.slide_durations.append(duration)

        yield {"event": "present_status", "data": {"status": "prepared", "detail": "All assets ready"}}

    async def _pptx_to_pngs(self, pptx_path: Path) -> list[Path]:
        """PPTX → PDF → individual PNGs via LibreOffice + pdf2image."""
        slides_dir = self.generated_dir / "slides"
        slides_dir.mkdir(exist_ok=True)

        pdf_dir = self.generated_dir / "pdf_tmp"
        pdf_dir.mkdir(exist_ok=True)

        proc = await asyncio.create_subprocess_exec(
            "soffice", "--headless", "--convert-to", "pdf",
            "--outdir", str(pdf_dir), str(pptx_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.wait()

        pdf_name = pptx_path.stem + ".pdf"
        pdf_path = pdf_dir / pdf_name
        if not pdf_path.exists():
            raise RuntimeError(f"LibreOffice conversion failed — {pdf_path} not found")

        images = convert_from_path(str(pdf_path), dpi=200, fmt="png")
        png_paths = []
        for idx, img in enumerate(images):
            out = slides_dir / f"slide_{idx:03d}.png"
            img.save(str(out), "PNG")
            png_paths.append(out)
            logger.info("Saved slide image: %s", out)

        return png_paths

    async def _generate_slide_audio(self, index: int, slide: dict) -> tuple[Path, float]:
        """Call GPT Audio endpoint, collect PCM16 chunks, save as WAV."""
        text = self._build_narration_text(slide)
        wav_path = self.generated_dir / "audio" / f"slide_{index:03d}.wav"
        wav_path.parent.mkdir(exist_ok=True)

        if not text.strip():
            self._write_silence_wav(wav_path, 2.0)
            return wav_path, 2.0

        endpoint = os.getenv("GPT_AUDIO_ENDPOINT", "")
        token = os.getenv("DATABRICKS_TOKEN", "")
        if not endpoint or not token:
            logger.warning("GPT_AUDIO_ENDPOINT or DATABRICKS_TOKEN not set — writing silence")
            self._write_silence_wav(wav_path, 3.0)
            return wav_path, 3.0

        system_prompt = (
            "You are narrating a presentation slide. You receive the slide content "
            "(title, data, bullets) and speaker notes. Deliver a smooth narration that "
            "covers what is on the slide using the speaker notes as your script. "
            "Stay faithful to the actual data and speaker notes — do not invent numbers "
            "or facts. Never add bracketed stage directions like '[Confident tone]' or "
            "'[Pause]'. Just speak naturally and clearly."
        )

        payload = {
            "messages": [
                {"role": "system", "content": [{"type": "text", "text": system_prompt}]},
                {"role": "user", "content": [{"type": "text", "text": text}]},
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

        pcm_chunks: list[bytes] = []

        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream("POST", endpoint, json=payload, headers=headers) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line or line.strip() == "":
                        continue
                    if line.startswith("data: [DONE]"):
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
                    if audio and audio.get("data"):
                        pcm_chunks.append(base64.b64decode(audio["data"]))

        pcm_data = b"".join(pcm_chunks)
        if not pcm_data:
            self._write_silence_wav(wav_path, 3.0)
            return wav_path, 3.0

        duration = len(pcm_data) / (SAMPLE_RATE * SAMPLE_WIDTH * NUM_CHANNELS)
        self._write_wav(wav_path, pcm_data)
        logger.info("Generated audio for slide %d: %.1fs", index, duration)
        return wav_path, duration

    @staticmethod
    def _build_narration_text(slide: dict) -> str:
        parts = []
        layout = slide.get("layout", "content")

        if layout == "title":
            parts.append(f"Title: {slide.get('title', '')}")
            if slide.get("subtitle"):
                parts.append(f"Subtitle: {slide['subtitle']}")
        elif layout == "key_metrics":
            parts.append(f"Slide: {slide.get('title', '')}")
            metrics = "; ".join(
                f"{m['label']}: {m['value']} ({m.get('detail', '')})"
                for m in slide.get("metrics", [])
            )
            if metrics:
                parts.append(f"Key metrics: {metrics}")
        elif layout == "two_column":
            parts.append(f"Slide: {slide.get('title', '')}")
            if slide.get("left_title"):
                parts.append(f"{slide['left_title']}: {'. '.join(slide.get('left_bullets', []))}")
            if slide.get("right_title"):
                parts.append(f"{slide['right_title']}: {'. '.join(slide.get('right_bullets', []))}")
        elif layout == "takeaway":
            parts.append(f"Slide: {slide.get('title', '')}")
            if slide.get("message"):
                parts.append(f"Key message: {slide['message']}")
            if slide.get("supporting_points"):
                parts.append(f"Supporting points: {'. '.join(slide['supporting_points'])}")
        elif layout in ("bar_chart", "line_chart", "pie_chart"):
            parts.append(f"Slide: {slide.get('title', '')}")
            if slide.get("bullets"):
                parts.append(f"Insights: {'. '.join(slide['bullets'])}")
        else:
            parts.append(f"Slide: {slide.get('title', '')}")
            if slide.get("bullets"):
                parts.append(f"Content: {'. '.join(slide['bullets'])}")

        if slide.get("pitch"):
            parts.append(f"Speaker notes: {slide['pitch']}")

        return "\n".join(filter(None, parts))

    @staticmethod
    def _write_wav(path: Path, pcm_data: bytes):
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(NUM_CHANNELS)
            wf.setsampwidth(SAMPLE_WIDTH)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(pcm_data)

    @staticmethod
    def _write_silence_wav(path: Path, seconds: float):
        path.parent.mkdir(parents=True, exist_ok=True)
        n_frames = int(SAMPLE_RATE * seconds)
        pcm_data = b"\x00" * (n_frames * SAMPLE_WIDTH * NUM_CHANNELS)
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(NUM_CHANNELS)
            wf.setsampwidth(SAMPLE_WIDTH)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(pcm_data)

    # ── Teams Meeting Join Flow ──────────────────────────────────────────

    async def join_meeting(self, meeting_url: str, guest_name: str):
        """Launch Chromium, navigate to Teams, and join as a guest."""
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=False,
            args=[
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                "--disable-web-security",
                "--allow-running-insecure-content",
                "--autoplay-policy=no-user-gesture-required",
                "--disable-features=ExternalProtocolDialog",
                "--auto-select-desktop-capture-source=Slide Viewer",
            ],
        )

        self._context = await self._browser.new_context(
            permissions=["microphone", "camera"],
            viewport={"width": 1920, "height": 1080},
        )

        self._teams_page = await self._context.new_page()
        self._teams_page.on("dialog", lambda d: asyncio.ensure_future(d.dismiss()))

        await self._teams_page.add_init_script("""
            (() => {
                // Block msteams:// protocol launches (native "Open app?" dialog)
                const origCreateElement = document.createElement.bind(document);
                document.createElement = function(tag, opts) {
                    const el = origCreateElement(tag, opts);
                    if (tag.toLowerCase() === 'iframe') {
                        const origSetAttr = el.setAttribute.bind(el);
                        el.setAttribute = function(name, value) {
                            if (name === 'src' && typeof value === 'string' && value.startsWith('msteams:')) return;
                            return origSetAttr(name, value);
                        };
                        Object.defineProperty(el, 'src', {
                            set(v) { if (typeof v === 'string' && v.startsWith('msteams:')) return; origSetAttr('src', v); },
                            get() { return el.getAttribute('src'); }
                        });
                    }
                    return el;
                };
                const origOpen = window.open;
                window.open = function(url) {
                    if (typeof url === 'string' && url.startsWith('msteams:')) return null;
                    return origOpen.apply(this, arguments);
                };
                if (navigator.msLaunchUri) navigator.msLaunchUri = () => {};

                // ── Canvas for slide rendering ──
                const canvas = document.createElement('canvas');
                canvas.width = 1280;
                canvas.height = 720;
                const ctx = canvas.getContext('2d');
                ctx.fillStyle = '#1a1a2e';
                ctx.fillRect(0, 0, 1280, 720);
                ctx.fillStyle = '#ffffff';
                ctx.font = '48px sans-serif';
                ctx.textAlign = 'center';
                ctx.fillText('Preparing presentation…', 640, 380);

                const canvasStream = canvas.captureStream(30);
                const canvasVideoTrack = canvasStream.getVideoTracks()[0];
                window.__slideCanvas = canvas;
                window.__slideCtx = ctx;
                window.__canvasVideoTrack = canvasVideoTrack;
                window.__videoSenders = [];

                // Load slide via fetch + createImageBitmap (no CORS issues)
                window.__updateSlide = async (url) => {
                    try {
                        const resp = await fetch(url);
                        const blob = await resp.blob();
                        const bmp = await createImageBitmap(blob);
                        const cw = canvas.width, ch = canvas.height;
                        const scale = Math.min(cw / bmp.width, ch / bmp.height);
                        const w = bmp.width * scale;
                        const h = bmp.height * scale;
                        ctx.fillStyle = '#000000';
                        ctx.fillRect(0, 0, cw, ch);
                        ctx.drawImage(bmp, (cw - w) / 2, (ch - h) / 2, w, h);
                        bmp.close();
                        return true;
                    } catch(e) {
                        console.error('[Presenter] slide load error:', e);
                        return false;
                    }
                };

                // ── Audio destination for mic replacement ──
                const audioCtx = new AudioContext({ sampleRate: 24000 });
                const audioDest = audioCtx.createMediaStreamDestination();
                window.__presenterAudioCtx = audioCtx;
                window.__presenterDest = audioDest;

                // ── Intercept RTCPeerConnection.addTrack ──
                // When Teams adds a video track to WebRTC, swap it with our canvas track.
                const origAddTrack = RTCPeerConnection.prototype.addTrack;
                RTCPeerConnection.prototype.addTrack = function(track, ...streams) {
                    if (track.kind === 'video') {
                        console.log('[Presenter] addTrack intercepted: replacing video with canvas');
                        const sender = origAddTrack.call(this, canvasVideoTrack, ...streams);
                        window.__videoSenders.push(sender);
                        return sender;
                    }
                    if (track.kind === 'audio') {
                        console.log('[Presenter] addTrack intercepted: replacing audio with presenter dest');
                        const audioTrack = audioDest.stream.getAudioTracks()[0];
                        if (audioTrack) {
                            const sender = origAddTrack.call(this, audioTrack, ...streams);
                            return sender;
                        }
                    }
                    return origAddTrack.call(this, track, ...streams);
                };

                // Also intercept addTransceiver for video
                const origAddTransceiver = RTCPeerConnection.prototype.addTransceiver;
                RTCPeerConnection.prototype.addTransceiver = function(trackOrKind, init) {
                    if (trackOrKind instanceof MediaStreamTrack && trackOrKind.kind === 'video') {
                        console.log('[Presenter] addTransceiver intercepted: replacing video');
                        return origAddTransceiver.call(this, canvasVideoTrack, init);
                    }
                    return origAddTransceiver.call(this, trackOrKind, init);
                };

                console.log('[Presenter] WebRTC track intercept installed');
            })();
        """)

        yield {"event": "present_status", "data": {"status": "joining", "detail": "Opening Teams meeting link…"}}
        await self._teams_page.goto(meeting_url, wait_until="domcontentloaded", timeout=30000)
        await self._teams_page.wait_for_timeout(2000)
        await self._teams_page.screenshot(path=str(self.generated_dir / "debug_01_loaded.png"))

        # Click "Continue on this browser"
        yield {"event": "present_status", "data": {"status": "joining", "detail": "Selecting browser client…"}}
        try:
            btn = self._teams_page.locator('[data-tid="joinOnWeb"]')
            await btn.wait_for(state="visible", timeout=8000)
            await btn.click()
            logger.info("Clicked joinOnWeb button")
        except Exception:
            logger.info("joinOnWeb button not found — trying text match")
            try:
                btn = self._teams_page.get_by_text("Continue on this browser", exact=False)
                await btn.click()
            except Exception:
                logger.info("No browser-continue button — may already be on join screen")

        # Wait for navigation to the pre-join screen
        yield {"event": "present_status", "data": {"status": "joining", "detail": "Loading pre-join screen…"}}
        try:
            await self._teams_page.wait_for_url("**/meetup-join/**", timeout=15000)
            logger.info("Navigated to meetup-join page")
        except Exception:
            logger.info("URL did not change to meetup-join — waiting for pre-join elements")

        await self._teams_page.wait_for_timeout(3000)
        await self._teams_page.screenshot(path=str(self.generated_dir / "debug_02_prejoin.png"))

        # Wait for name input or join button to appear
        try:
            await self._teams_page.locator(
                'input[placeholder*="name" i], '
                'input[data-tid="prejoin-display-name-input"], '
                'input[aria-label*="name" i], '
                'button:has-text("Join now"), '
                '[data-tid="prejoin-join-button"]'
            ).first.wait_for(state="visible", timeout=20000)
        except Exception:
            await self._teams_page.screenshot(path=str(self.generated_dir / "debug_prejoin_timeout.png"))
            logger.warning("Pre-join screen elements not detected — see debug_prejoin_timeout.png")

        # Enter guest name
        yield {"event": "present_status", "data": {"status": "joining", "detail": f"Entering name: {guest_name}"}}
        try:
            name_input = self._teams_page.locator(
                'input[placeholder*="name" i], '
                'input[data-tid="prejoin-display-name-input"], '
                'input[aria-label*="name" i]'
            ).first
            await name_input.wait_for(timeout=5000)
            await name_input.fill("")
            await name_input.fill(guest_name)
            await self._teams_page.wait_for_timeout(500)
        except Exception:
            logger.warning("Could not find name input — might be signed in already")

        # Keep camera ON — our canvas stream is wired as the camera via getUserMedia intercept
        yield {"event": "present_status", "data": {"status": "joining", "detail": "Camera active (canvas stream)…"}}

        await self._teams_page.screenshot(path=str(self.generated_dir / "debug_03_before_join.png"))

        # Click "Join now"
        yield {"event": "present_status", "data": {"status": "joining", "detail": "Clicking Join now…"}}
        join_clicked = False
        for selector in [
            '[data-tid="prejoin-join-button"]',
            'button:has-text("Join now")',
            'button[title*="Join" i]',
            'button:has-text("Join")',
        ]:
            if join_clicked:
                break
            try:
                btn = self._teams_page.locator(selector).first
                await btn.wait_for(state="visible", timeout=3000)
                await btn.click(force=True)
                join_clicked = True
                logger.info("Clicked Join via selector: %s", selector)
            except Exception:
                continue

        if not join_clicked:
            await self._teams_page.screenshot(path=str(self.generated_dir / "debug_join_failed.png"))
            raise RuntimeError("Could not find Join button — see debug_join_failed.png")

        await self._teams_page.wait_for_timeout(2000)
        await self._teams_page.screenshot(path=str(self.generated_dir / "debug_04_after_join.png"))

        # Wait for admission from lobby
        yield {"event": "present_status", "data": {"status": "lobby", "detail": "Waiting to be admitted…"}}
        admitted = False
        for attempt in range(120):
            try:
                in_meeting = await self._teams_page.locator(
                    '[data-tid="meeting-stage"], '
                    '[data-tid="call-composite"], '
                    '#roster-button, '
                    '[aria-label*="meeting" i][role="main"], '
                    '[data-tid="hangup-button"], '
                    'button[aria-label*="Leave" i]'
                ).first.is_visible()
                if in_meeting:
                    admitted = True
                    break
            except Exception:
                pass
            if attempt == 30:
                await self._teams_page.screenshot(path=str(self.generated_dir / "debug_05_lobby_30s.png"))
            await self._teams_page.wait_for_timeout(1000)

        if not admitted:
            await self._teams_page.screenshot(path=str(self.generated_dir / "debug_06_timeout.png"))
            raise TimeoutError("Timed out waiting to be admitted from lobby")

        yield {"event": "present_status", "data": {"status": "joined", "detail": "Successfully joined the meeting"}}
        await self._teams_page.wait_for_timeout(2000)

    # ── Presentation Loop ────────────────────────────────────────────────

    async def present(self):
        """Draw slides on the canvas (already wired as the camera) and play audio."""
        if not self.slide_pngs:
            yield {"event": "present_error", "data": {"message": "No slide images prepared"}}
            return

        # Force-replace any video senders that might have been missed by addTrack intercept
        replaced = await self._teams_page.evaluate("""
            () => {
                let count = 0;
                const track = window.__canvasVideoTrack;
                if (!track) return -1;
                // Try senders we already captured
                for (const sender of (window.__videoSenders || [])) {
                    try { sender.replaceTrack(track); count++; } catch(e) {}
                }
                // Also scan all PCs on the page by checking for RTCPeerConnection instances
                // via the global RTCPeerConnection.getStats trick
                return count;
            }
        """)
        logger.info("Force-replaced %s video senders", replaced)

        yield {"event": "present_status", "data": {"status": "presenting", "detail": "Slides playing through camera feed"}}

        for i, (png_path, wav_path, duration) in enumerate(
            zip(self.slide_pngs, self.slide_wavs, self.slide_durations)
        ):
            yield {"event": "present_slide", "data": {"slide": i, "total": len(self.slide_pngs), "duration": duration}}

            slide_img_url = f"http://localhost:{self.flask_port}/api/slide-image/slide_{i:03d}.png"
            try:
                await self._teams_page.evaluate(f"""
                    (() => {{
                        if (window.__updateSlide) window.__updateSlide('{slide_img_url}');
                    }})()
                """)
            except Exception as e:
                logger.warning("Slide update error for slide %d: %s", i, e)

            slide_audio_url = f"http://localhost:{self.flask_port}/api/slide-audio/slide_{i:03d}.wav"
            await self._play_audio_in_teams(slide_audio_url)

            wait_ms = int(duration * 1000) + 1500
            await self._teams_page.wait_for_timeout(wait_ms)

        yield {"event": "present_status", "data": {"status": "done", "detail": "All slides presented"}}

    async def _setup_audio_injection(self):
        """No-op: audio injection is now handled by the init script."""
        pass

    async def _play_audio_in_teams(self, audio_url: str):
        """Fetch a WAV file and play it through the presenter AudioContext
        so it goes out over the MediaStream (mic replacement)."""
        await self._teams_page.evaluate(f"""
        (async () => {{
            const ctx = window.__presenterAudioCtx;
            const dest = window.__presenterDest;
            if (!ctx || !dest) return;

            try {{
                const resp = await fetch('{audio_url}');
                const arrayBuffer = await resp.arrayBuffer();
                const audioBuffer = await ctx.decodeAudioData(arrayBuffer);
                const source = ctx.createBufferSource();
                source.buffer = audioBuffer;
                source.connect(dest);
                source.connect(ctx.destination);  // local monitor
                source.start();
            }} catch (e) {{
                console.error('Audio play error:', e);
            }}
        }})();
        """)

    # ── Leave Meeting ────────────────────────────────────────────────────

    async def leave(self):
        """Leave the Teams meeting."""
        try:
            if self._teams_page:
                await self._teams_page.bring_to_front()
                try:
                    leave_btn = self._teams_page.locator(
                        '[data-tid="call-hangup"], '
                        '[aria-label*="Leave" i], '
                        '#hangup-button'
                    ).first
                    await leave_btn.click(timeout=5000)
                except Exception:
                    logger.info("Could not find leave button")
        finally:
            await self._cleanup()

    async def _cleanup(self):
        try:
            if self._viewer_page:
                await self._viewer_page.close()
        except Exception:
            pass
        try:
            if self._context:
                await self._context.close()
        except Exception:
            pass
        try:
            if self._browser:
                await self._browser.close()
        except Exception:
            pass
        try:
            if self._playwright:
                await self._playwright.stop()
        except Exception:
            pass

        self._viewer_page = None
        self._teams_page = None
        self._context = None
        self._browser = None
        self._playwright = None
