"""Offline tests: parsing uses payload shapes captured from the live booking engines (Dec 2026)."""
import asyncio
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from sniper import courses as C
from sniper.models import TeeTime
from sniper.schedule import adaptive_interval, release_dt
from sniper.select import parse_hhmm, pick

ET = ZoneInfo("America/New_York")


def tt(h, m, spots=4, holes="9/18", sizes=None, mn=1):
    return TeeTime("x", datetime(2026, 12, 19, h, m, tzinfo=ET), spots, mn, sizes, holes)


def test_parse_hhmm():
    assert parse_hhmm("7:30").hour == 7
    assert parse_hhmm("1:10pm").hour == 13
    assert parse_hhmm("12:00am").hour == 0
    assert parse_hhmm("12:15 PM").hour == 12


def test_pick_window_players_and_order():
    times = [tt(6, 50), tt(7, 0, spots=1), tt(7, 10), tt(8, 0, holes="9"), tt(9, 0), tt(9, 10)]
    got = pick(times, "07:00-09:00", players=2, holes=18)
    assert [t.start.strftime("%H:%M") for t in got] == ["07:10", "09:00"]
    got = pick(times, "07:00-09:00", players=2, holes=18, prefer="08:45")
    assert got[0].start.strftime("%H:%M") == "09:00"


def test_allowed_sizes():
    assert not tt(7, 0, sizes=[2, 3, 4]).fits(1)
    assert tt(7, 0, sizes=[2, 3, 4]).fits(2)
    assert not tt(7, 0, mn=2).fits(1)


def test_release_springfield_midnight():
    rel, known = release_dt(C.get("springfield"), date(2026, 12, 16), {"release": {}})
    assert known and rel == datetime(2026, 12, 10, 0, 0, tzinfo=ET)


def test_release_unknown_and_learned():
    c = C.get("tega_cay")
    rel, known = release_dt(c, date(2026, 12, 19), {"release": {}})
    assert not known and rel.date() == date(2026, 12, 12)
    st = {"release": {"tega_cay": {"lead_days": 7, "time": "06:00:00"}}}
    rel, known = release_dt(c, date(2026, 12, 19), st)
    assert known and rel == datetime(2026, 12, 12, 6, 0, tzinfo=ET)


def test_adaptive_interval():
    assert adaptive_interval(datetime(2026, 1, 1, 6, 59, 45)) == 2.0
    assert adaptive_interval(datetime(2026, 1, 1, 7, 0, 10)) == 2.0
    assert adaptive_interval(datetime(2026, 1, 1, 7, 20, 0)) == 30.0


class FakeResp:
    def __init__(self, data):
        self._d = data
        self.status_code = 200
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._d

    def raise_for_status(self):
        pass


class FakeHttp:
    def __init__(self, data):
        self.data = data
        self.calls = []

    async def get(self, url, params=None, headers=None):
        self.calls.append((url, params, headers))
        return FakeResp(self.data)


class FakeRT:
    def __init__(self, data):
        self.http = FakeHttp(data)
        self.browser = None


def test_foreup_parse():
    from sniper.platforms.foreup import ForeUp
    data = [{"time": "2026-12-12 12:40", "available_spots": 2, "minimum_players": "1",
             "allowed_group_sizes": ["1", "2"], "holes": "9/18", "green_fee": "85",
             "schedule_id": 5730, "teesheet_side_id": 1}]
    rt = FakeRT(data)
    out = asyncio.run(ForeUp(C.get("springfield"), rt).fetch(date(2026, 12, 12)))
    assert out[0].start == datetime(2026, 12, 12, 12, 40, tzinfo=ET)
    assert out[0].spots == 2 and out[0].allowed_sizes == [1, 2] and out[0].price == 85
    assert rt.http.calls[0][1]["date"] == "12-12-2026"
    assert rt.http.calls[0][1]["booking_class"] == 6572


def test_teeitup_parse_utc_to_local():
    from sniper.platforms.teeitup import TeeItUp
    data = [{"courseId": "abc", "teetimes": [{"teetime": "2026-12-12T12:21:00.000Z", "maxPlayers": 2,
                                              "minPlayers": 1, "rates": [{"holes": 18, "greenFeeWalking": 4825},
                                                                         {"holes": 9, "greenFeeWalking": 2650}]}]}]
    out = asyncio.run(TeeItUp(C.get("myers"), FakeRT(data)).fetch(date(2026, 12, 12)))
    assert out[0].start.strftime("%H:%M") == "07:21"
    assert out[0].holes == "9/18" and out[0].price == 26.5 and out[0].spots == 2


def test_cps_url_replay_format():
    from sniper.platforms.cps import ClubProphet
    p = ClubProphet(C.get("tega_cay"), FakeRT([]))
    p._template = ("https://tegacay.cps.golf/onlineres/onlineapi/api/v1/onlinereservation/TeeTimes?"
                   "searchDate=Wed%20Dec%2009%202026&holes=0&courseIds=1&transactionId=abc", {})
    u = p._url_for(date(2026, 12, 16))
    assert "searchDate=Wed%20Dec%2016%202026" in u and "transactionId=abc" in u and "courseIds=1" in u


def test_daemon_dates():
    from sniper.daemon import play_dates
    d = play_dates({"days": ["sat", "sun"], "skip_dates": ["2026-12-13"]}, date(2026, 12, 9), 14)
    assert date(2026, 12, 12) in d and date(2026, 12, 13) not in d and date(2026, 12, 20) in d


@pytest.mark.parametrize("text,commit", [("Book Now", True), ("Finalize Reservation", True),
                                         ("Proceed to Checkout", False), ("Continue", False)])
def test_button_classes(text, commit):
    from sniper.ui import COMMIT, SAFE
    assert bool(COMMIT.search(text)) == commit
    if not commit:
        assert SAFE.search(text)
