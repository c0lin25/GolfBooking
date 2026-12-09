"""The snipe loop: wait for release, poll hard, book the best slot in the window."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Callable, Optional

from . import courses as C
from .browser import open_for_user
from .models import BookResult
from .notify import Notifier
from .platforms import make
from .platforms.base import Runtime
from .schedule import adaptive_interval, load_state, now_in, release_dt, save_state
from .select import pick

log = logging.getLogger("sniper")

PREWARM = timedelta(seconds=90)      # log in / load pages this long before release
FAST = timedelta(minutes=3)          # poll every ~0.75s for this long after release
MEDIUM = timedelta(minutes=15)       # then every 4s; after that give up (or keep watching)


@dataclass
class Target:
    course: str
    play_date: date
    window: str                  # "07:00-09:00"
    players: int = 2
    holes: int = 18
    prefer: str = "earliest"     # earliest | latest | "HH:MM"
    keep_watching: bool = False  # after release, keep checking for cancellations until the day before
    rehearse: bool = False
    once: bool = False           # single pass (no waiting/polling) - used by rehearse/check


async def _sleep_until(when: datetime, tz: str) -> None:
    while True:
        left = (when - now_in(tz)).total_seconds()
        if left <= 0:
            return
        await asyncio.sleep(min(left, 30 if left > 60 else 0.05 if left < 1 else left - 0.5))


async def snipe(rt: Runtime, tg: Target, notifier: Notifier,
                already_booked: Optional[Callable[[], bool]] = None) -> BookResult:
    course = C.get(tg.course)
    tz = course["tz"]
    plat = make(course, rt)
    rel, known = release_dt(course, tg.play_date)
    name = course["name"]
    tag = f"[{tg.course} {tg.play_date:%a %m/%d} {tg.window} x{tg.players}]"

    now = now_in(tz)
    if tg.play_date < now.date():
        return BookResult(False, "Play date is in the past")

    # ---- wait for release ----------------------------------------------------------
    if known and rel > now:
        log.info("%s releases %s; sleeping until pre-warm", tag, rel.strftime("%a %b %d %I:%M:%S %p"))
        await _sleep_until(rel - PREWARM, tz)
        try:
            await plat.prepare()
            log.info("%s warmed up", tag)
        except Exception as e:
            log.warning("%s pre-warm problem: %s", tag, e)
            await notifier.send("Tee time bot: login problem", f"{name}: {e}", urgent=True)
        await _sleep_until(rel - timedelta(seconds=2), tz)
    elif not known:
        # unknown release: start polling from the evening before the expected open day
        start = rel - timedelta(hours=6)
        if start > now:
            log.info("%s release time unknown; adaptive polling from %s", tag, start.strftime("%a %I:%M %p"))
            await _sleep_until(start, tz)
        try:
            await plat.prepare()
        except Exception as e:
            log.warning("%s prepare problem: %s", tag, e)

    # ---- poll + book ---------------------------------------------------------------
    opened_at: Optional[datetime] = None
    seen_empty = False
    tried: set = set()
    errors = 0
    loop_start = now_in(tz)
    # If the release moment passed before we started (date already open, or restart), time everything
    # from when polling began - otherwise one failed check would end the snipe immediately.
    if not known and rel + timedelta(days=1) < loop_start:
        known = True                      # date is certainly released already
    ref = max(rel, loop_start) if known else loop_start
    give_up_unknown = max(rel, loop_start) + timedelta(hours=30)
    watch_until = datetime.combine(tg.play_date - timedelta(days=1), datetime.max.time(), rel.tzinfo)
    last_result = BookResult(False, "No tee times in window")
    while True:
        if already_booked and already_booked():
            return BookResult(False, "Already booked elsewhere for this request")
        now = now_in(tz)
        try:
            times = await plat.fetch(tg.play_date)
            errors = 0
        except Exception as e:
            errors += 1
            log.warning("%s fetch error #%d: %s", tag, errors, e)
            times = []
            if errors >= 20:
                await notifier.send("Tee time bot error", f"{name}: {e}", plat.manual_url(tg.play_date), urgent=True)
                return BookResult(False, f"Too many fetch errors: {e}")

        if times and opened_at is None:
            opened_at = now
            log.info("%s sheet is open: %d times (first %s)", tag, len(times), times[0].start.strftime("%I:%M %p"))
            if not known and seen_empty:
                record_release(course, tg.play_date, now)
        if not times:
            seen_empty = True

        cands = [t for t in pick(times, tg.window, tg.players, tg.holes, tg.prefer)
                 if t.start not in tried]
        for tt in cands[:4]:
            if already_booked and already_booked():
                return BookResult(False, "Already booked elsewhere for this request")
            log.info("%s trying %s", tag, tt.label())
            res = await plat.book(tt, tg.players, tg.holes, tg.rehearse)
            log.info("%s -> %s", tag, res.message)
            last_result = res
            if res.ok:
                await notifier.send(f"⛳ Booked: {name}", f"{tt.start:%a %b %d %I:%M %p}, {tg.players} players",
                                    res.manual_url or "", urgent=True)
                return res
            if res.rehearsal:
                await notifier.send("Tee time bot rehearsal", f"{name}: {res.message}")
                return res
            tried.add(tt.start)
            if not res.slot_gone:
                # couldn't finish automatically -> put the page in front of you right away
                await notifier.send(f"⚠️ Finish booking by hand: {name}",
                                    f"{tt.start:%a %b %d %I:%M %p} is open. {res.message}",
                                    res.manual_url or plat.manual_url(tg.play_date, tt), urgent=True)
                await open_for_user(rt.browser, res.manual_url or plat.manual_url(tg.play_date, tt))
                return res

        # ---- decide next poll ------------------------------------------------------
        if tg.once:
            return last_result if cands else BookResult(False, f"Nothing bookable in {tg.window} "
                                                               f"({len(times)} times on the sheet)")
        now = now_in(tz)
        if opened_at is None and known:
            since = now - ref
            interval = 0.75 if since < FAST else 4.0
            if since > MEDIUM:
                return await _finish_empty(tg, notifier, name, "sheet never opened", plat)
        elif opened_at is None:
            if now > give_up_unknown:
                return await _finish_empty(tg, notifier, name, "sheet never opened", plat)
            interval = adaptive_interval(now)
        else:
            since = now - opened_at
            if since < FAST:
                interval = 0.75
            elif since < MEDIUM:
                interval = 4.0
            elif tg.keep_watching and now < watch_until:
                interval = 60.0
            else:
                return await _finish_empty(tg, notifier, name, "nothing open in your window", plat)
        await asyncio.sleep(interval)


async def _finish_empty(tg: Target, notifier: Notifier, name: str, why: str, plat) -> BookResult:
    msg = f"{tg.play_date:%a %b %d} {tg.window}: {why}"
    await notifier.send(f"No tee time: {name}", msg, plat.manual_url(tg.play_date))
    return BookResult(False, msg)


def record_release(course: dict, play_date: date, seen: datetime, force: bool = False) -> None:
    """We watched an unknown sheet go from empty to open: remember when (to the minute)."""
    st = load_state()
    if course["key"] in st.get("release", {}) and not force:
        return
    lead = (play_date - seen.date()).days
    st.setdefault("release", {})[course["key"]] = {"lead_days": lead,
                                                   "time": seen.replace(second=0).strftime("%H:%M:00"),
                                                   "observed": seen.isoformat()}
    save_state(st)
    log.info("Learned release for %s: %d days ahead at %s", course["key"], lead, seen.strftime("%H:%M"))
