"""Club Prophet / cps.golf (Tega Cay).

Availability: the site's own TeeTimes API. It needs the short-lived token the web app gets on load,
so the bot loads the search page in its browser, captures that request, and replays it for the
target date (fast: one HTTP call per poll; the page is reloaded only if the token expires).
Booking: deep link straight to checkout for the chosen tee time
  /onlineresweb/teetime/pre-checkout?id=<teeSheetId>&holes=<0|9|18>&numberOfPlayer=<n>
then walks the checkout. Log in once with `python -m sniper login tega_cay`.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import date, datetime
from typing import List, Optional
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from ..models import BookResult, TeeTime
from ..ui import screenshot, settle, walk_checkout
from .base import Platform

log = logging.getLogger("sniper")
_DROP = {"host", "content-length", "cookie", "connection", "accept-encoding"}


class ClubProphet(Platform):
    def __init__(self, course, rt):
        super().__init__(course, rt)
        self._page = None
        self._template = None      # (url, headers) of the app's own TeeTimes request
        self._lock = asyncio.Lock()

    async def _ensure_template(self, force: bool = False) -> None:
        async with self._lock:
            if self._template and not force:
                return
            if self._page is None or self._page.is_closed():
                self._page = await self.rt.browser.new_page()
            got = asyncio.get_event_loop().create_future()

            async def on_request(req):
                if "/onlinereservation/TeeTimes?" in req.url and not got.done():
                    got.set_result((req.url, await req.all_headers()))

            self._page.on("request", on_request)
            try:
                await self._page.goto(self.c["url"], wait_until="domcontentloaded")
                self._template = await asyncio.wait_for(got, timeout=30)
            finally:
                self._page.remove_listener("request", on_request)

    async def prepare(self) -> None:
        await self._ensure_template(force=True)

    def _url_for(self, d: date) -> str:
        url, _ = self._template
        parts = urlsplit(url)
        q = dict(parse_qsl(parts.query, keep_blank_values=True))
        q["searchDate"] = d.strftime("%a %b %d %Y")          # app format: "Wed Dec 16 2026"
        return urlunsplit(parts._replace(query=urlencode(q, quote_via=quote)))

    async def fetch(self, d: date) -> List[TeeTime]:
        await self._ensure_template()
        for attempt in range(2):
            _, headers = self._template
            hdrs = {k: v for k, v in headers.items() if k.lower() not in _DROP and not k.startswith(":")}
            r = await self._page.request.get(self._url_for(d), headers=hdrs)
            if r.status in (401, 403) and attempt == 0:
                await self._ensure_template(force=True)      # token expired -> reload page
                continue
            if r.status != 200:
                raise RuntimeError(f"cps TeeTimes HTTP {r.status}")
            data = await r.json()
            break
        tz = ZoneInfo(self.c["tz"])
        out = []
        for t in (data or {}).get("content") or []:
            try:
                start = datetime.fromisoformat(t["startTime"]).replace(tzinfo=tz)
            except Exception:
                continue
            sizes = [int(x) for x in (t.get("availableParticipantNo") or []) if str(x).isdigit()]
            hd = str(t.get("holesDisplay") or t.get("holes") or "")
            holes = "9/18" if "or" in hd else re.sub(r"\D", "", hd)
            out.append(TeeTime(course=self.c["key"], start=start,
                               spots=max(sizes) if sizes else int(t.get("maxPlayer") or 0),
                               min_players=int(t.get("minPlayer") or 1),
                               allowed_sizes=sizes or None, holes=holes, ref=t))
        return out

    def manual_url(self, d: date, tt: Optional[TeeTime] = None) -> str:
        if tt is not None:
            return (f"{self.c['base']}/onlineresweb/teetime/pre-checkout?"
                    f"id={tt.ref['teeSheetId']}&holes={self._holes_param(tt)}&numberOfPlayer=0")
        return self.c["url"]

    @staticmethod
    def _holes_param(tt: TeeTime, holes: int = 18) -> int:
        return 0 if "/" in (tt.holes or "") else holes

    async def check_login(self) -> str:
        page = await self.rt.browser.new_page()
        try:
            await page.goto(self.c["base"] + "/onlineresweb/", wait_until="domcontentloaded")
            await settle(page, 6000)
            txt = await page.inner_text("body")
            return "NOT logged in" if re.search(r"\bSign In\b", txt) else "OK (logged in)"
        finally:
            await page.close()

    async def book(self, tt: TeeTime, players: int, holes: int, rehearse: bool) -> BookResult:
        url = (f"{self.c['base']}/onlineresweb/teetime/pre-checkout?id={tt.ref['teeSheetId']}"
               f"&holes={self._holes_param(tt, holes)}&numberOfPlayer={players}")
        page = await self.rt.browser.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded")
            res = await walk_checkout(page, players=players, holes=holes, rehearse=rehearse,
                                      tag=self.c["key"])
            res.manual_url = url
            return res
        except Exception as e:
            shot = await screenshot(page, f"{self.c['key']}-error")
            return BookResult(False, f"Browser error: {e}", manual_url=url, screenshot=shot)
        finally:
            if not rehearse:
                await page.close()

