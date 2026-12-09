"""TeeItUp / GolfNow booking engine (Mecklenburg County: Myers, Harry Jones, Sunset Hills, Sifford).

Availability: public Kenna API (verified Dec 2026).
Booking: drives the real booking site in the bot's browser profile (log in once with
`python -m sniper login myers`), opening the exact course+date and clicking the target time.
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from typing import List, Optional
from zoneinfo import ZoneInfo

from ..courses import TEEITUP_ALIAS, TEEITUP_API, TEEITUP_SITE
from ..models import BookResult, TeeTime
from ..ui import screenshot, settle, walk_checkout
from .base import Platform

log = logging.getLogger("sniper")
HDRS = {"x-be-alias": TEEITUP_ALIAS, "Origin": TEEITUP_SITE, "Referer": TEEITUP_SITE + "/",
        "Accept": "application/json"}

# Click "CHOOSE RATE" on the card whose time label matches.
_CLICK_CARD = """
(label) => {
  const vis = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const nodes = [...document.querySelectorAll('body *')].filter(el =>
      (el.innerText || '').trim().replace(/\\s+/g, ' ').toUpperCase() === label && vis(el)).reverse();
  for (const n of nodes) {
    let p = n;
    for (let i = 0; i < 6 && p; i++) {
      p = p.parentElement;
      if (!p) break;
      const btn = [...p.querySelectorAll('button,[role=button],a')].find(b => /choose rate|select|book/i.test(b.innerText || ''));
      if (btn) { btn.scrollIntoView({block: 'center'}); btn.click(); return true; }
    }
  }
  return false;
}
"""


class TeeItUp(Platform):
    async def fetch(self, d: date) -> List[TeeTime]:
        fid = self.c["facility_id"]
        r = await self.rt.http.get(f"{TEEITUP_API}/v2/tee-times", headers=HDRS,
                                   params={"date": d.isoformat(), "facilityIds": fid,
                                           "returnPromotedRates": "true"})
        r.raise_for_status()
        data = r.json()
        tz = ZoneInfo(self.c["tz"])
        out = []
        for course in data if isinstance(data, list) else []:
            for t in course.get("teetimes") or []:
                try:
                    start = datetime.fromisoformat(t["teetime"].replace("Z", "+00:00")).astimezone(tz)
                except Exception:
                    continue
                rates = t.get("rates") or []
                holes = "/".join(sorted({str(x.get("holes")) for x in rates if x.get("holes")}, key=int))
                fees = [x.get("greenFeeCart") or x.get("greenFeeWalking") for x in rates]
                fees = [f for f in fees if f]
                out.append(TeeTime(
                    course=self.c["key"], start=start,
                    spots=int(t.get("maxPlayers") or 0),
                    min_players=int(t.get("minPlayers") or 1),
                    holes=holes, price=(min(fees) / 100) if fees else None, ref=t))
        return out

    def manual_url(self, d: date, tt: Optional[TeeTime] = None) -> str:
        return f"{TEEITUP_SITE}/?course={self.c['facility_id']}&date={d.isoformat()}&max=999999"

    async def check_login(self) -> str:
        page = await self.rt.browser.new_page()
        try:
            await page.goto(TEEITUP_SITE, wait_until="domcontentloaded")
            await settle(page)
            txt = await page.inner_text("body")
            return "NOT logged in" if "Login / Sign Up" in txt else "OK (logged in)"
        finally:
            await page.close()

    async def book(self, tt: TeeTime, players: int, holes: int, rehearse: bool) -> BookResult:
        url = self.manual_url(tt.start.date(), tt)
        page = await self.rt.browser.new_page()
        tag = self.c["key"]
        try:
            await page.goto(url, wait_until="domcontentloaded")
            await settle(page, 6000)
            label = tt.start.strftime("%I:%M %p").lstrip("0")          # "7:30 AM"
            clicked = False
            for _ in range(10):                                      # cards render async
                clicked = await page.evaluate(_CLICK_CARD, label.upper())
                if clicked:
                    break
                await page.wait_for_timeout(500)
            if not clicked:
                shot = await screenshot(page, f"{tag}-card-missing")
                return BookResult(False, f"{label} not on page (taken?)", slot_gone=True,
                                  manual_url=url, screenshot=shot)
            res = await walk_checkout(page, players=players, holes=holes, rehearse=rehearse, tag=tag)
            res.manual_url = url
            if res.ok or res.rehearsal:
                await page.wait_for_timeout(1500)
            return res
        except Exception as e:
            shot = await screenshot(page, f"{tag}-error")
            return BookResult(False, f"Browser error: {e}", manual_url=url, screenshot=shot)
        finally:
            if not rehearse:
                await page.close()
