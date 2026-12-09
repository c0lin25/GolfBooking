from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from typing import List, Optional

import httpx

from ..browser import Browser
from ..models import BookResult, TeeTime

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


class Runtime:
    """Shared resources for one process."""

    def __init__(self, headless: bool = False):
        self.http = httpx.AsyncClient(timeout=10, headers={"User-Agent": UA}, follow_redirects=True)
        self.browser = Browser(headless=headless)

    async def close(self) -> None:
        await self.http.aclose()
        await self.browser.close()


class Platform(ABC):
    def __init__(self, course: dict, rt: Runtime):
        self.c = course
        self.rt = rt

    async def prepare(self) -> None:
        """Warm up before release (log in, open pages)."""

    @abstractmethod
    async def fetch(self, d: date) -> List[TeeTime]:
        ...

    @abstractmethod
    async def book(self, tt: TeeTime, players: int, holes: int, rehearse: bool) -> BookResult:
        ...

    @abstractmethod
    def manual_url(self, d: date, tt: Optional[TeeTime] = None) -> str:
        ...

    async def check_login(self) -> str:
        return "n/a"
