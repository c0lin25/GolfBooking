"""Standing requests from config.yaml -> scheduled snipes.

For every request and every matching play date, one task per course waits for that course's
release and snipes it. The first course to book wins; the other tasks for that request+date
stand down. Bookings are remembered in ~/.teetime-sniper/state.json so restarts never double-book.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Tuple

import yaml

from . import courses as C
from .engine import Target, snipe
from .notify import Notifier
from .platforms.base import Runtime
from .schedule import is_probably_open, load_state, now_in, release_dt, save_state

log = logging.getLogger("sniper")
DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def load_config(path: str) -> dict:
    cfg = yaml.safe_load(Path(path).read_text()) or {}
    for i, r in enumerate(cfg.get("requests") or []):
        r.setdefault("name", f"request-{i + 1}")
        for k in ("players", "holes", "prefer", "keep_watching"):
            r.setdefault(k, cfg.get(k, {"players": 2, "holes": 18, "prefer": "earliest",
                                         "keep_watching": False}[k]))
        bad = [c for c in r.get("courses", []) if c not in C.COURSES]
        if bad:
            raise SystemExit(f"{r['name']}: unknown course(s) {bad}. Options: {list(C.COURSES)}")
    return cfg


def play_dates(req: dict, today: date, horizon: int) -> List[date]:
    out = []
    if req.get("date"):
        d = req["date"] if isinstance(req["date"], date) else date.fromisoformat(str(req["date"]))
        if d >= today:
            out.append(d)
    days = [DAYS[x.lower()[:3]] for x in req.get("days", [])]
    for i in range(horizon + 1):
        d = today + timedelta(days=i)
        if d.weekday() in days:
            out.append(d)
    skip = {date.fromisoformat(str(x)) for x in req.get("skip_dates", [])}
    return sorted(set(out) - skip)


def plan(cfg: dict) -> List[Tuple[str, date, str, str]]:
    """(request name, play date, course, release description) for everything upcoming."""
    today = now_in(C.TZ).date()
    st = load_state()
    rows = []
    for r in cfg.get("requests") or []:
        horizon = max(C.COURSES[c]["days_out"] for c in r["courses"]) + 7
        for d in play_dates(r, today, horizon):
            if st.get("booked", {}).get(f"{r['name']}|{d}"):
                rows.append((r["name"], d, "-", "already booked"))
                continue
            for c in r["courses"]:
                rel, known = release_dt(C.get(c), d, st)
                if is_probably_open(C.get(c), d, st):
                    when = "OPEN NOW - books immediately if a time fits"
                else:
                    when = rel.strftime("%a %b %d %I:%M %p") if known else rel.strftime("%a %b %d") + " (time unknown - adaptive)"
                rows.append((r["name"], d, c, when))
    return rows


async def run(cfg: dict, headless: bool) -> None:
    rt = Runtime(headless=headless)
    notifier = Notifier(cfg.get("ntfy_topic", ""))
    tasks: Dict[Tuple[str, date, str], asyncio.Task] = {}
    booked_lock = asyncio.Lock()

    def is_booked(key: str) -> bool:
        return bool(load_state().get("booked", {}).get(key))

    async def one(req: dict, d: date, course: str) -> None:
        key = f"{req['name']}|{d}"
        tg = Target(course=course, play_date=d, window=req["window"], players=int(req["players"]),
                    holes=int(req["holes"]), prefer=str(req["prefer"]),
                    keep_watching=bool(req["keep_watching"]))
        try:
            res = await snipe(rt, tg, notifier, already_booked=lambda: is_booked(key))
        except Exception as e:  # keep the daemon alive
            log.exception("snipe crashed for %s %s: %s", course, d, e)
            return
        if res.ok:
            async with booked_lock:
                st = load_state()
                st.setdefault("booked", {})[key] = {"course": course, "message": res.message}
                save_state(st)

    try:
        while True:
            today = now_in(C.TZ).date()
            for req in cfg.get("requests") or []:
                horizon = max(C.COURSES[c]["days_out"] for c in req["courses"])
                for d in play_dates(req, today, horizon):
                    if is_booked(f"{req['name']}|{d}"):
                        continue
                    for c in req["courses"]:
                        k = (req["name"], d, c)
                        if k not in tasks:
                            tasks[k] = asyncio.create_task(one(req, d, c))
                            log.info("scheduled %s | %s | %s", req["name"], d, c)
            # forget finished tasks for past dates
            for k in [k for k, t in tasks.items() if t.done() and k[1] < today]:
                tasks.pop(k)
            await asyncio.sleep(3600)   # re-plan hourly to pick up new recurring dates
    finally:
        await rt.close()
