"""Credentials.

Only foreUP (Springfield / Fort Mill) needs a stored username + password, because the bot books
through foreUP's API. They live in the macOS Keychain (via `keyring`), never in config.yaml or git.
Env vars FOREUP_EMAIL / FOREUP_PASSWORD still work and take priority.

Tega Cay (Club Prophet) and the county courses (TeeItUp) never see a password from the bot: you sign
in once in the bot's own browser window and the site's login cookie is reused.
"""
from __future__ import annotations

import os
from typing import Optional, Tuple

SERVICE = "teetime-sniper"


def _kr():
    try:
        import keyring
        return keyring
    except Exception:
        return None


def get_foreup() -> Tuple[Optional[str], Optional[str], str]:
    """(email, password, source)."""
    e, p = os.environ.get("FOREUP_EMAIL"), os.environ.get("FOREUP_PASSWORD")
    if e and p:
        return e, p, "environment variables"
    kr = _kr()
    if kr:
        try:
            e = kr.get_password(SERVICE, "foreup_email")
            p = kr.get_password(SERVICE, "foreup_password")
            if e and p:
                return e, p, "Keychain"
        except Exception:
            pass
    return None, None, "not set"


def set_foreup(email: str, password: str) -> None:
    kr = _kr()
    if kr is None:
        raise RuntimeError("Install keyring: pip install keyring")
    kr.set_password(SERVICE, "foreup_email", email.strip())
    kr.set_password(SERVICE, "foreup_password", password)


def clear_foreup() -> None:
    kr = _kr()
    if kr is None:
        return
    for k in ("foreup_email", "foreup_password"):
        try:
            kr.delete_password(SERVICE, k)
        except Exception:
            pass
