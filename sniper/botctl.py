"""Start/stop the background bot (python -m sniper run) and helpers for the app."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import Optional

from .schedule import HOME

PIDFILE = HOME / "bot.pid"
LOG = HOME / "sniper.log"
ROOT = Path(__file__).resolve().parent.parent


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def running_pid() -> Optional[int]:
    try:
        pid = int(PIDFILE.read_text().strip())
    except Exception:
        return None
    return pid if _alive(pid) else None


def start(config_path: str, headless: bool = False) -> int:
    if running_pid():
        return running_pid()
    HOME.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "sniper", "--config", str(Path(config_path).resolve())]
    if headless:
        cmd.append("--headless")
    cmd.append("run")
    if shutil.which("caffeinate"):           # keep the Mac awake while the bot runs
        cmd = ["caffeinate", "-dimsu"] + cmd
    with open(HOME / "bot.out", "ab") as out:
        p = subprocess.Popen(cmd, cwd=str(ROOT), stdout=out, stderr=subprocess.STDOUT,
                             start_new_session=True)
    PIDFILE.write_text(str(p.pid))
    return p.pid


def stop() -> bool:
    pid = running_pid()
    if not pid:
        return False
    try:
        os.killpg(os.getpgid(pid), signal.SIGTERM)
    except Exception:
        os.kill(pid, signal.SIGTERM)
    PIDFILE.unlink(missing_ok=True)
    return True


def login_window(course: str) -> subprocess.Popen:
    """Open the bot's browser on a course's site; finishes when you close the window."""
    return subprocess.Popen([sys.executable, "-m", "sniper", "login", course, "--until-closed"],
                            cwd=str(ROOT), start_new_session=True)


def tail_log(n: int = 60) -> str:
    try:
        lines = LOG.read_text(errors="replace").splitlines()
    except Exception:
        return "(no log yet)"
    return "\n".join(lines[-n:])
