"""One persistent Chromium profile for all courses, so you log in once per site and stay logged in."""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from .schedule import HOME

log = logging.getLogger("sniper")
PROFILE = HOME / "browser-profile"


class Browser:
    def __init__(self, headless: bool = False):
        self.headless = headless
        self._pw = None
        self._ctx = None
        self._lock = asyncio.Lock()

    async def context(self):
        async with self._lock:
            if self._ctx is None:
                from playwright.async_api import async_playwright
                PROFILE.mkdir(parents=True, exist_ok=True)
                self._pw = await async_playwright().start()
                kwargs = dict(user_data_dir=str(PROFILE), headless=self.headless,
                              viewport={"width": 1280, "height": 900},
                              timezone_id="America/New_York", locale="en-US")
                try:  # real Chrome is less likely to be flagged than bundled Chromium
                    self._ctx = await self._pw.chromium.launch_persistent_context(channel="chrome", **kwargs)
                except Exception:
                    self._ctx = await self._pw.chromium.launch_persistent_context(**kwargs)
            return self._ctx

    async def new_page(self):
        ctx = await self.context()
        return await ctx.new_page()

    async def close(self) -> None:
        if self._ctx is not None:
            try:
                await self._ctx.close()
            finally:
                await self._pw.stop()
                self._ctx = self._pw = None


async def open_for_user(browser: Browser, url: str) -> Optional[object]:
    """Leave a page open on screen (manual fallback)."""
    try:
        page = await browser.new_page()
        await page.goto(url, wait_until="domcontentloaded")
        await page.bring_to_front()
        return page
    except Exception as e:
        log.warning("Could not open %s: %s", url, e)
        return None
