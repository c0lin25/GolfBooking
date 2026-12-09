"""Mac notification + optional phone push via ntfy.sh (free app: install 'ntfy', subscribe to your topic)."""
from __future__ import annotations

import logging
import platform
import subprocess

import httpx

log = logging.getLogger("sniper")


class Notifier:
    def __init__(self, ntfy_topic: str = ""):
        self.topic = ntfy_topic.strip()

    async def send(self, title: str, body: str, url: str = "", urgent: bool = False) -> None:
        log.info("NOTIFY | %s | %s %s", title, body, url)
        if platform.system() == "Darwin":
            safe = lambda s: s.replace('"', "'")
            try:
                subprocess.run(["osascript", "-e",
                                f'display notification "{safe(body)}" with title "{safe(title)}" sound name "Glass"'],
                               timeout=5, check=False)
            except Exception:
                pass
        if self.topic:
            headers = {"Title": title, "Priority": "urgent" if urgent else "default", "Tags": "golf"}
            if url:
                headers["Click"] = url
            try:
                async with httpx.AsyncClient(timeout=10) as c:
                    await c.post(f"https://ntfy.sh/{self.topic}", content=body.encode(), headers=headers)
            except Exception as e:  # never let a notification failure kill a snipe
                log.warning("ntfy push failed: %s", e)
