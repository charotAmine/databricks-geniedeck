"""Quick test: launch Playwright, navigate to a Teams meeting, attempt to join."""

import asyncio
import os
import sys

sys.stdout.reconfigure(line_buffering=True)

from dotenv import load_dotenv
load_dotenv()

from teams_presenter import TeamsPresenter

MEETING_URL = "https://teams.microsoft.com/meet/23737668557930?p=wihrvtWwVK6fHrAdxq"
GUEST_NAME = os.getenv("TEAMS_GUEST_NAME", "AI Presenter")
PPTX_FILE = "deck_4420d01a.pptx"


def log(msg):
    print(msg, flush=True)


async def main():
    presenter = TeamsPresenter(generated_dir="generated", flask_port=5001)

    log("=== Phase 1: Preparing assets ===")
    async for evt in presenter.prepare_assets(PPTX_FILE, {"slides": [
        {"layout": "title", "title": "Test Presentation", "subtitle": "Teams Bot Demo", "pitch": "Welcome to this demo."},
        {"layout": "content", "title": "Slide 2", "bullets": ["Point A", "Point B"], "pitch": "Here are two points."},
    ]}):
        log(f"  [{evt['event']}] {evt['data'].get('detail', evt['data'].get('status', ''))}")

    log(f"\n  Slide PNGs: {len(presenter.slide_pngs)}")
    log(f"  Slide WAVs: {len(presenter.slide_wavs)}")
    log(f"  Durations:  {presenter.slide_durations}")

    log("\n=== Phase 2: Joining Teams meeting ===")
    log(f"  URL:  {MEETING_URL}")
    log(f"  Name: {GUEST_NAME}")
    try:
        async for evt in presenter.join_meeting(MEETING_URL, GUEST_NAME):
            log(f"  [{evt['event']}] {evt['data'].get('detail', evt['data'].get('status', ''))}")
    except TimeoutError as e:
        log(f"  TIMEOUT: {e}")
        log("  (This is expected if no one admits the bot from the lobby)")
        log("  Taking a screenshot for debugging...")
        if presenter._teams_page:
            await presenter._teams_page.screenshot(path="generated/teams_debug.png")
            log("  Screenshot saved to generated/teams_debug.png")
        await presenter.leave()
        return
    except Exception as e:
        log(f"  ERROR: {e}")
        if presenter._teams_page:
            await presenter._teams_page.screenshot(path="generated/teams_debug.png")
            log("  Screenshot saved to generated/teams_debug.png")
        await presenter.leave()
        return

    log("\n=== Phase 3: Presenting slides ===")
    log("  (Waiting 10s before starting so you can check the meeting)")
    import time; await asyncio.sleep(10)
    async for evt in presenter.present():
        log(f"  [{evt['event']}] {evt['data']}")

    log("\n=== Phase 4: Leaving meeting ===")
    await presenter.leave()
    log("  Done!")


if __name__ == "__main__":
    asyncio.run(main())
