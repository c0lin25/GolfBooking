from __future__ import annotations


def make(course: dict, rt):
    from .cps import ClubProphet
    from .foreup import ForeUp
    from .teeitup import TeeItUp
    return {"foreup": ForeUp, "teeitup": TeeItUp, "cps": ClubProphet}[course["platform"]](course, rt)
