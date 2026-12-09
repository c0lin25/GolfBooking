"""Filter and rank tee times against a target window."""
from __future__ import annotations

from datetime import datetime, time
from typing import Iterable, List, Tuple

from .models import TeeTime


def parse_hhmm(s: str) -> time:
    s = s.strip().lower().replace(" ", "")
    pm = s.endswith("pm")
    am = s.endswith("am")
    s = s.rstrip("apm")
    h, _, m = s.partition(":")
    h, m = int(h), int(m or 0)
    if pm and h != 12:
        h += 12
    if am and h == 12:
        h = 0
    return time(h, m)


def parse_window(window: str) -> Tuple[time, time]:
    a, b = window.split("-")
    return parse_hhmm(a), parse_hhmm(b)


def holes_ok(tt: TeeTime, holes: int) -> bool:
    if not tt.holes:
        return True
    return str(holes) in tt.holes.replace(" ", "").split("/")


def pick(times: Iterable[TeeTime], window: str, players: int, holes: int = 18,
         prefer: str = "earliest") -> List[TeeTime]:
    lo, hi = parse_window(window)
    out = [t for t in times
           if lo <= t.start.time() <= hi and t.fits(players) and holes_ok(t, holes)]
    if prefer in ("earliest", "", None):
        out.sort(key=lambda t: t.start)
    elif prefer == "latest":
        out.sort(key=lambda t: t.start, reverse=True)
    else:  # "HH:MM" -> closest to that time, earlier wins ties
        target = parse_hhmm(prefer)

        def dist(t: TeeTime) -> Tuple[int, datetime]:
            mins = t.start.hour * 60 + t.start.minute
            return abs(mins - (target.hour * 60 + target.minute)), t.start
        out.sort(key=dist)
    return out
