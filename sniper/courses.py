"""Course registry: platform IDs and booking-window rules.

Researched Dec 2026 against each course's live booking engine.

days_out   = how far ahead the LAST bookable date is (play_date - days_out = the day it opens)
release    = local time the new date opens ("HH:MM"), or None if unknown.
             Unknown releases are polled adaptively; run `python -m sniper discover <course>`
             once to measure the real time, and it gets saved and used from then on.
"""
from __future__ import annotations

TZ = "America/New_York"

COURSES = {
    # ---- Leroy Springs group (foreUP) ------------------------------------------------
    # Public booking class: 7-day window counting today, opens 00:00, credit card on file required.
    "springfield": {
        "short": "Springfield",
        "name": "Springfield Golf Club (Fort Mill, SC)",
        "platform": "foreup",
        "course_id": 20825,
        "schedule_id": 5730,
        "booking_class": 6572,
        "days_out": 6,
        "release": "00:00",
        "url": "https://foreupsoftware.com/index.php/booking/20825/5730#teetimes",
    },
    "fort_mill": {
        "short": "Fort Mill",
        "name": "Fort Mill Golf Club (Fort Mill, SC)",
        "platform": "foreup",
        "course_id": 20825,
        "schedule_id": 5728,
        "booking_class": 6569,
        "days_out": 7,
        "release": "00:00",
        "url": "https://foreupsoftware.com/index.php/booking/20825/5728#teetimes",
    },
    # ---- Tega Cay (Club Prophet / cps.golf) ---------------------------------------------
    "tega_cay": {
        "short": "Tega Cay",
        "name": "Tega Cay GC - Carolina Pines/Grande View",
        "platform": "cps",
        "base": "https://tegacay.cps.golf",
        "days_out": 7,
        "release": None,
        "url": "https://tegacay.cps.golf/onlineresweb/search-teetime?TeeOffTimeMin=0&TeeOffTimeMax=23",
    },
    # ---- Mecklenburg County munis (TeeItUp / GolfNow, managed by Ratcliffe) ------------
    # Booking engine shows 14 days out. Banner says singles must call the pro shop.
    "myers": {
        "short": "Myers",
        "name": "Charles T. Myers GC",
        "platform": "teeitup",
        "facility_id": 1560,
        "days_out": 14,
        "release": None,
    },
    "harry_jones": {
        "short": "Harry Jones",
        "name": "Harry L. Jones Sr. GC",
        "platform": "teeitup",
        "facility_id": 1557,
        "days_out": 14,
        "release": None,
    },
    "sunset_hills": {
        "short": "Sunset Hills",
        "name": "Sunset Hills GC",
        "platform": "teeitup",
        "facility_id": 3686,
        "days_out": 14,
        "release": None,
    },
    "sifford": {
        "short": "Sifford (9)",
        "name": "Dr. Charles L. Sifford GC at Revolution Park (9 holes)",
        "platform": "teeitup",
        "facility_id": 1563,
        "days_out": 14,
        "release": None,
    },
}

TEEITUP_SITE = "https://meck-county-golf-booking-engine.book.teeitup.com"
TEEITUP_API = "https://phx-api-be-east-1b.kenna.io"
TEEITUP_ALIAS = "multicourse-booking-engine"


def get(key: str) -> dict:
    if key not in COURSES:
        raise SystemExit(f"Unknown course '{key}'. Options: {', '.join(COURSES)}")
    c = dict(COURSES[key])
    c["key"] = key
    c.setdefault("tz", TZ)
    return c
