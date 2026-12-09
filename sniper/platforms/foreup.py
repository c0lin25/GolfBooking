"""foreUP (Springfield, Fort Mill).

Availability: public JSON API, no login (verified Dec 2026).
Booking: foreUP's own booking API, the same calls its web page makes:
  1. POST api/booking/users/login            -> jwt
  2. POST api/booking/pending_reservation    -> holds the slot (a few minutes)
  3. POST api/booking/users/reservations     -> converts the hold into a reservation
Credentials come from env vars FOREUP_EMAIL / FOREUP_PASSWORD (your foreUP golfer account).
Springfield's public class requires a credit card on file in that account.
If step 3 fails, the hold is released and the booking page is opened for you to finish by hand.
"""
from __future__ import annotations

import logging
import os
from datetime import date, datetime
from typing import List, Optional
from zoneinfo import ZoneInfo

from ..models import BookResult, TeeTime
from .base import Platform

log = logging.getLogger("sniper")
BASE = "https://foreupsoftware.com/index.php/api/booking"
HDRS = {"Api-Key": "no_limits", "X-Requested-With": "XMLHttpRequest",
        "Origin": "https://foreupsoftware.com", "Referer": "https://foreupsoftware.com/"}


class ForeUp(Platform):
    _jwt_cache: dict = {}

    async def fetch(self, d: date) -> List[TeeTime]:
        sid = self.c["schedule_id"]
        params = {"time": "all", "date": d.strftime("%m-%d-%Y"), "holes": "all", "players": "0",
                  "booking_class": self.c["booking_class"], "schedule_id": sid,
                  "schedule_ids[]": sid, "specials_only": "0", "api_key": "no_limits"}
        r = await self.rt.http.get(f"{BASE}/times", params=params, headers=HDRS)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, list):
            return []
        tz = ZoneInfo(self.c["tz"])
        out = []
        for t in data:
            try:
                start = datetime.strptime(t["time"], "%Y-%m-%d %H:%M").replace(tzinfo=tz)
            except Exception:
                continue
            sizes = t.get("allowed_group_sizes")
            if isinstance(sizes, str):
                sizes = [int(x) for x in sizes.replace(",", " ").split() if x.isdigit()]
            elif isinstance(sizes, list):
                sizes = [int(x) for x in sizes if str(x).isdigit()]
            out.append(TeeTime(
                course=self.c["key"], start=start,
                spots=int(t.get("available_spots") or 0),
                min_players=int(t.get("minimum_players") or 1),
                allowed_sizes=sizes or None,
                holes=str(t.get("holes") or ""),
                price=float(t["green_fee"]) if t.get("green_fee") not in (None, "") else None,
                ref=t))
        return out

    def manual_url(self, d: date, tt: Optional[TeeTime] = None) -> str:
        return self.c["url"]

    # ---- auth ----------------------------------------------------------------------
    async def _login(self) -> str:
        key = (self.c["course_id"], self.c["booking_class"])
        if key in self._jwt_cache:
            return self._jwt_cache[key]
        email, pw = os.environ.get("FOREUP_EMAIL"), os.environ.get("FOREUP_PASSWORD")
        if not email or not pw:
            raise RuntimeError("Set FOREUP_EMAIL and FOREUP_PASSWORD (see README) to book foreUP courses")
        r = await self.rt.http.post(f"{BASE}/users/login", headers=HDRS, data={
            "username": email, "password": pw, "booking_class_id": self.c["booking_class"],
            "api_key": "no_limits", "course_id": self.c["course_id"]})
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        jwt = body.get("jwt") if isinstance(body, dict) else None
        if r.status_code != 200 or not jwt:
            raise RuntimeError(f"foreUP login failed ({r.status_code}): {r.text[:200]}")
        self._jwt_cache[key] = jwt
        return jwt

    async def prepare(self) -> None:
        await self._login()

    async def check_login(self) -> str:
        try:
            await self._login()
            return "OK (foreUP credentials work)"
        except Exception as e:
            return f"FAILED: {e}"

    # ---- booking -------------------------------------------------------------------
    async def book(self, tt: TeeTime, players: int, holes: int, rehearse: bool) -> BookResult:
        t = tt.ref
        url = self.manual_url(tt.start.date(), tt)
        try:
            jwt = await self._login()
        except Exception as e:
            return BookResult(False, str(e), manual_url=url)
        auth = dict(HDRS, **{"x-authorization": f"Bearer {jwt}"})
        carts = "true" if str(self.c.get("carts", "true")).lower() == "true" else "false"
        hold = {
            "time": t["time"], "holes": holes, "players": players, "carts": carts,
            "schedule_id": t.get("schedule_id", self.c["schedule_id"]),
            "teesheet_side_id": t.get("teesheet_side_id", ""),
            "course_id": t.get("course_id", self.c["course_id"]),
            "booking_class_id": t.get("booking_class_id", self.c["booking_class"]),
            "duration": 1, "foreup_discount": "false",
            "foreup_trade_discount_rate": t.get("foreup_trade_discount_rate", 0),
            "trade_min_players": t.get("trade_min_players", 0),
            "cart_fee": t.get("cart_fee", 0), "cart_fee_tax": t.get("cart_fee_tax", 0),
            "green_fee": t.get("green_fee", 0), "green_fee_tax": t.get("green_fee_tax", 0),
        }
        if rehearse:
            return BookResult(False, f"REHEARSAL: logged in OK; would hold {tt.label()} for {players}",
                              rehearsal=True, manual_url=url)

        r = await self.rt.http.post(f"{BASE}/pending_reservation", headers=auth, data=hold)
        pend = _json(r)
        pid = pend.get("reservation_id") if isinstance(pend, dict) else None
        if r.status_code != 200 or not pid:
            gone = "available" in r.text.lower() or r.status_code in (409, 410)
            return BookResult(False, f"Hold failed ({r.status_code}): {r.text[:200]}",
                              slot_gone=gone, manual_url=url)
        log.info("[%s] holding %s (%s)", self.c["key"], tt.label(), pid)

        final = dict(t)
        final.update({"players": players, "holes": holes, "carts": carts == "true",
                      "pending_reservation_id": pid, "allow_mobile_checkin": 0,
                      "airQuotesCart": [], "promo_code": "", "promo_discount": 0,
                      "player_list": False, "duration": 1, "foreup_discount": False,
                      "notes": [], "customer_message": "", "purchased": False,
                      "pay_players": players, "pay_carts": carts == "true", "pay_subtotal": 0,
                      "pay_total": 0, "paid_player_count": 0, "discount_percent": 0,
                      "discount": 0, "details": "", "teesheet_holes": t.get("teesheet_holes", holes)})
        r2 = await self.rt.http.post(f"{BASE}/users/reservations", headers=auth, json=final)
        res = _json(r2)
        if r2.status_code == 200 and isinstance(res, dict) and (res.get("TTID") or res.get("reservation_id")
                                                                 or res.get("success")):
            return BookResult(True, f"Booked {tt.label()} for {players} (ref {res.get('TTID') or res.get('reservation_id')})",
                              manual_url=url)
        # release the hold so you can grab it by hand
        try:
            await self.rt.http.delete(f"{BASE}/pending_reservation/{pid}", headers=auth)
        except Exception:
            pass
        return BookResult(False, f"Final booking step failed ({r2.status_code}): {r2.text[:300]}",
                          manual_url=url)


def _json(r):
    try:
        return r.json()
    except Exception:
        return {}
