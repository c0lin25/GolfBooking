"""Release-time math and the persisted state (discovered release times, bookings made)."""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

HOME = Path.home() / ".teetime-sniper"
STATE_FILE = HOME / "state.json"


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {"release": {}, "booked": {}}


def save_state(state: dict) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, default=str))
    tmp.replace(STATE_FILE)


def now_in(tz: str) -> datetime:
    return datetime.now(ZoneInfo(tz))


def release_rule(course: dict, state: Optional[dict] = None) -> Tuple[int, Optional[time]]:
    """(lead_days, release_time or None). Discovered values override the registry."""
    state = state or load_state()
    d = state.get("release", {}).get(course["key"])
    if d:
        hh, mm, ss = (int(x) for x in d["time"].split(":"))
        return int(d["lead_days"]), time(hh, mm, ss)
    rel = course.get("release")
    t = None
    if rel:
        hh, mm = (int(x) for x in rel.split(":"))
        t = time(hh, mm)
    return int(course["days_out"]), t


def release_dt(course: dict, play_date: date, state: Optional[dict] = None) -> Tuple[datetime, bool]:
    """When play_date opens. Returns (datetime, known). If unknown, returns midnight of the
    expected open day and known=False (caller polls adaptively around it)."""
    lead, t = release_rule(course, state)
    tz = ZoneInfo(course["tz"])
    open_day = play_date - timedelta(days=lead)
    if t is None:
        return datetime.combine(open_day, time(0, 0), tz), False
    return datetime.combine(open_day, t, tz), True


def is_probably_open(course: dict, play_date: date, state: Optional[dict] = None) -> bool:
    rel, known = release_dt(course, play_date, state)
    now = now_in(course["tz"])
    if known:
        return now >= rel
    return play_date <= now.date() + timedelta(days=int(course["days_out"]))


def adaptive_interval(now: datetime) -> float:
    """Unknown release: poll hard around the top of every hour (when tee sheets roll),
    lightly otherwise."""
    m, s = now.minute, now.second
    if m == 59 and s >= 30 or m == 0 or (m == 1 and s < 30):
        return 2.0
    return 30.0
