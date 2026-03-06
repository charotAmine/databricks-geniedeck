"""Debug: click Continue on browser and handle potential navigation/popup."""

import asyncio
from playwright.async_api import async_playwright

MEETING_URL = "https://teams.microsoft.com/meet/23737668557930?p=wihrvtWwVK6fHrAdxq"


async def main():
    pw = await async_playwright().start()
    browser = await pw.chromium.launch(
        headless=False,
        args=[
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            "--disable-web-security",
            "--autoplay-policy=no-user-gesture-required",
        ],
    )
    context = await browser.new_context(
        permissions=["microphone", "camera"],
        viewport={"width": 1920, "height": 1080},
    )
    page = await context.new_page()

    print("Navigating to Teams...", flush=True)
    await page.goto(MEETING_URL, wait_until="domcontentloaded", timeout=30000)
    await page.wait_for_timeout(5000)
    print(f"URL: {page.url}", flush=True)
    print(f"Pages in context: {len(context.pages)}", flush=True)

    # Strategy: click button and watch for new page or navigation
    btn = page.locator('[data-tid="joinOnWeb"]')
    await btn.wait_for(state="visible", timeout=5000)
    print("Found joinOnWeb button", flush=True)

    # Listen for new page events
    new_page_future = asyncio.Future()

    def on_page(new_page):
        if not new_page_future.done():
            new_page_future.set_result(new_page)

    context.on("page", on_page)

    # Click with expect_navigation
    print("Clicking 'Continue on this browser'...", flush=True)
    
    # Try approach: click and wait for either navigation or new page
    async with page.expect_navigation(timeout=15000, wait_until="domcontentloaded") as nav_info:
        await btn.click()
    
    print(f"Navigation happened! URL: {page.url}", flush=True)
    await page.wait_for_timeout(5000)
    await page.screenshot(path="generated/debug_after_nav.png")
    print(f"Pages in context: {len(context.pages)}", flush=True)

    # Check for any extra pages
    for i, p in enumerate(context.pages):
        print(f"  Page {i}: {p.url[:150]}", flush=True)

    # Dump elements on the new page
    elements = await page.evaluate("""
        () => {
            const els = document.querySelectorAll('button, a, [role="button"], input');
            return Array.from(els).filter(el => el.textContent?.trim()).map(el => ({
                tag: el.tagName,
                text: el.textContent?.trim().substring(0, 100),
                type: el.type || '',
                ariaLabel: el.getAttribute('aria-label'),
                dataTid: el.getAttribute('data-tid'),
            })).slice(0, 30);
        }
    """)
    print(f"\nInteractive elements on page:", flush=True)
    for el in elements:
        print(f"  {el['tag']}: {el['text'][:60]} | data-tid={el['dataTid']} | aria={el['ariaLabel']}", flush=True)

    await browser.close()
    await pw.stop()
    print("\nDone!", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
