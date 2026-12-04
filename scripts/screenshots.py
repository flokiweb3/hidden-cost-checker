"""Capture screenshots at 1920x1080 with headless Chrome via Playwright.

usage: python scripts/screenshots.py [base_url] [no_key_url]
Everything shown is live data from the running app. Never captures the key
(it is never sent to the browser).
"""
import asyncio, sys
from pathlib import Path
from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8794"
NOKEY = sys.argv[2] if len(sys.argv) > 2 else None
OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)


async def ready(pg):
    await pg.wait_for_selector("#results[data-state='ready']", timeout=60000)
    await pg.wait_for_timeout(600)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        await pg.goto(BASE, wait_until="networkidle")
        await pg.wait_for_selector("#presets [data-preset='SOL']")
        await pg.screenshot(path=str(OUT / "01-start.png"))
        await pg.click("[data-preset='SOL']"); await ready(pg)
        await pg.screenshot(path=str(OUT / "02-sol-1000-buy.png"))
        await pg.click("#sizes [data-size='10000']"); await ready(pg)
        await pg.screenshot(path=str(OUT / "03-sol-10000-buy.png"))
        await pg.screenshot(path=str(OUT / "03b-sol-10000-full-page.png"), full_page=True)
        await pg.click("[data-preset='BONK']"); await pg.click("#side-sell"); await ready(pg)
        await pg.screenshot(path=str(OUT / "04-bonk-10000-sell.png"))
        await pg.click("[data-preset='SOL']"); await pg.check("#all-pairs"); await ready(pg)
        await pg.locator("#flag-panel").scroll_into_view_if_needed()
        await pg.screenshot(path=str(OUT / "05-flagged-pools-sol.png"))
        if NOKEY:
            pg2 = await b.new_page(viewport={"width": 1920, "height": 1080})
            await pg2.goto(NOKEY, wait_until="networkidle")
            await pg2.wait_for_selector("#banner")
            await pg2.screenshot(path=str(OUT / "06-key-not-configured.png"))
        await b.close()

asyncio.run(main())
