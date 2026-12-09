from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, List, Optional


@dataclass
class TeeTime:
    course: str
    start: datetime                 # timezone-aware, course local time
    spots: int                      # max golfers that can still book this slot
    min_players: int = 1
    allowed_sizes: Optional[List[int]] = None
    holes: str = ""                 # "18", "9", "9/18", "" = unknown
    price: Optional[float] = None
    ref: Any = field(default=None, repr=False)   # raw platform payload

    def fits(self, players: int) -> bool:
        if players > self.spots or players < self.min_players:
            return False
        if self.allowed_sizes and players not in self.allowed_sizes:
            return False
        return True

    def label(self) -> str:
        p = f" ${self.price:.0f}" if self.price else ""
        return f"{self.start:%a %b %d %I:%M %p} [{self.spots} open, {self.holes or '?'} holes{p}]"


@dataclass
class BookResult:
    ok: bool
    message: str
    rehearsal: bool = False
    slot_gone: bool = False         # someone else got it - try the next candidate
    manual_url: Optional[str] = None
    screenshot: Optional[str] = None
