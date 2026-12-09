"""python -m sniper <command>   (see README.md)"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import date, timedelta

from . import courses as C
from .schedule import HOME, adaptive_interval, load_state, now_in, release_rule, save_state


def setup_logging(verbose: bool) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    fmt = "%(asctime)s %(levelname)-5s %(message)s"
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, format=fmt,
                        handlers=[logging.StreamHandler(sys.stdout),
                                  logging.FileHandler(HOME / "sniper.log")])
    for noisy in ("httpx", "httpcore", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def parse_date(s: str) -> date:
    s = s.strip().lower()
    today = now_in(C.TZ).date()
    if s in ("today", "tomorrow"):
        return today + timedelta(days=0 if s == "today" else 1)
    days = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    if s[:3] in days:                                   # "sat" -> next Saturday
        delta = (days.index(s[:3]) - today.weekday()) % 7 or 7
        return today + timedelta(days=delta)
    return date.fromisoformat(s)


# ---------------------------------------------------------------- commands
async def cmd_courses(a) -> None:
    st = load_state()
    print(f"{'key':<13} {'platform':<8} {'opens':<34} name")
    for k in C.COURSES:
        c = C.get(k)
        lead, t = release_rule(c, st)
        opens = f"{lead} days ahead at {t.strftime('%H:%M')}" if t else f"{lead} days ahead, time unknown"
        print(f"{k:<13} {c['platform']:<8} {opens:<34} {c['name']}")


async def cmd_check(a) -> None:
    from .platforms import make
    from .platforms.base import Runtime
    from .select import pick
    rt = Runtime(headless=a.headless)
    try:
        for key in a.course:
            c = C.get(key)
            d = parse_date(a.date)
            times = await make(c, rt).fetch(d)
            good = pick(times, a.window, a.players, a.holes, a.prefer) if a.window else times
            print(f"\n{c['name']} - {d:%a %b %d}: {len(times)} times on sheet"
                  + (f", {len(good)} match {a.window} for {a.players}" if a.window else ""))
            for t in good:
                print("   ", t.label())
    finally:
        await rt.close()


async def cmd_login(a) -> None:
    from .browser import Browser
    c = C.get(a.course)
    if c["platform"] == "foreup":
        print("foreUP books through its API - save your login on the app's Accounts tab "
              "(or FOREUP_EMAIL / FOREUP_PASSWORD env vars). Keep a credit card saved in your foreUP account.")
        return
    url = c.get("url") or C.TEEITUP_SITE
    b = Browser(headless=False)
    ctx = await b.context()
    page = ctx.pages[0] if ctx.pages else await ctx.new_page()
    await page.goto(url)
    if a.until_closed:
        print(f"Sign in to {c['name']} in the browser window, then close the window.")
        closed = asyncio.get_event_loop().create_future()
        ctx.on("close", lambda *_: closed.done() or closed.set_result(True))
        await closed
        try:
            await b.close()
        except Exception:
            pass
    else:
        print(f"\nA browser window opened at {c['name']}.\nSign in there (tick 'remember me' if offered), "
              f"then come back here and press Enter.")
        await asyncio.get_event_loop().run_in_executor(None, input)
        await b.close()
    print("Saved. The bot will reuse this login.")


async def cmd_status(a) -> None:
    from .platforms import make
    from .platforms.base import Runtime
    rt = Runtime(headless=True)
    seen = set()
    try:
        for k in C.COURSES:
            c = C.get(k)
            if c["platform"] in seen:
                continue
            seen.add(c["platform"])
            print(f"{c['platform']:<8} ({k}): {await make(c, rt).check_login()}")
    finally:
        await rt.close()


async def cmd_snipe(a, rehearse: bool = False) -> None:
    from .engine import Target, snipe
    from .notify import Notifier
    from .platforms.base import Runtime
    from .daemon import load_config
    topic = ""
    try:
        topic = load_config(a.config).get("ntfy_topic", "")
    except Exception:
        pass
    rt = Runtime(headless=a.headless)
    try:
        tg = Target(course=a.course, play_date=parse_date(a.date), window=a.window, players=a.players,
                    holes=a.holes, prefer=a.prefer, keep_watching=getattr(a, "watch", False),
                    rehearse=rehearse, once=rehearse)
        res = await snipe(rt, tg, Notifier(topic))
        print("\nRESULT:", res.message)
        if res.screenshot:
            print("Screenshot:", res.screenshot)
        if rehearse and C.get(a.course)["platform"] != "foreup":
            if sys.stdin.isatty():
                print("\nLook at the browser window. It should be on the final 'book' step. "
                      "Press Enter to close it (nothing was booked).")
                await asyncio.get_event_loop().run_in_executor(None, input)
            else:                      # launched from the app: leave it up so you can look
                logging.getLogger("sniper").info("Rehearsal browser stays open for 60s (nothing was booked)")
                await asyncio.sleep(60)
        if rehearse:
            st = load_state()
            st.setdefault("rehearsals", {})[C.get(a.course)["platform"]] = {
                "ok": bool(res.rehearsal), "message": res.message, "when": now_in(C.TZ).isoformat()}
            save_state(st)
    finally:
        await rt.close()


async def cmd_discover(a) -> None:
    """Watch the first not-yet-open date and record exactly when it opens."""
    from .engine import record_release
    from .platforms import make
    from .platforms.base import Runtime
    c = C.get(a.course)
    log = logging.getLogger("sniper")
    rt = Runtime(headless=a.headless)
    plat = make(c, rt)
    try:
        today = now_in(c["tz"]).date()
        d = None
        for i in range(c["days_out"] - 1, c["days_out"] + 4):   # find the first empty date
            cand = today + timedelta(days=i)
            n = len(await plat.fetch(cand))
            log.info("%s %s: %d times", a.course, cand, n)
            if n == 0:
                d = cand
                break
        if d is None:
            print("Couldn't find an unreleased date - try again later.")
            return
        end = now_in(c["tz"]) + timedelta(hours=a.hours)
        log.info("Watching %s for %s (up to %sh). Leave this running.", a.course, d, a.hours)
        while now_in(c["tz"]) < end:
            try:
                n = len(await plat.fetch(d))
            except Exception as e:
                log.warning("fetch error: %s", e)
                n = 0
            if n:
                seen = now_in(c["tz"])
                record_release(c, d, seen, force=True)
                print(f"\n{a.course}: {d} opened at {seen:%a %I:%M:%S %p} "
                      f"({(d - seen.date()).days} days ahead). Saved - snipes will use it.")
                return
            await asyncio.sleep(adaptive_interval(now_in(c["tz"])))
        print("Didn't open within the watch window.")
    finally:
        await rt.close()


async def cmd_plan(a) -> None:
    from .daemon import load_config, plan
    rows = plan(load_config(a.config))
    if not rows:
        print("No requests in config.")
    for name, d, course, when in rows:
        print(f"{name:<20} {d:%a %b %d}  {course:<13} opens {when}")


async def cmd_run(a) -> None:
    from .daemon import load_config, run
    await run(load_config(a.config), headless=a.headless)


async def cmd_forget(a) -> None:
    st = load_state()
    st.get("release", {}).pop(a.course, None)
    save_state(st)
    print(f"Forgot learned release time for {a.course}.")


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m sniper", description="Tee time sniper")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--headless", action="store_true", help="hide the browser (not recommended for booking)")
    p.add_argument("--config", default="config.yaml")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("courses", help="list courses and their release rules")
    sub.add_parser("status", help="check logins / credentials")
    s = sub.add_parser("login", help="sign in to a course's booking site in the bot browser")
    s.add_argument("course")
    s.add_argument("--until-closed", action="store_true", help="finish when the browser window is closed")

    def target_args(s):
        s.add_argument("course")
        s.add_argument("date", help="YYYY-MM-DD, 'sat', 'tomorrow' ...")
        s.add_argument("--window", "-w", default="06:00-19:00", help="e.g. 07:00-09:00")
        s.add_argument("--players", "-p", type=int, default=2)
        s.add_argument("--holes", type=int, default=18)
        s.add_argument("--prefer", default="earliest", help="earliest | latest | HH:MM (closest to)")

    s = sub.add_parser("check", help="show open times (no booking)")
    s.add_argument("course", nargs="+")
    s.add_argument("--date", "-d", required=True)
    s.add_argument("--window", "-w", default="")
    s.add_argument("--players", "-p", type=int, default=2)
    s.add_argument("--holes", type=int, default=18)
    s.add_argument("--prefer", default="earliest")

    s = sub.add_parser("snipe", help="wait for release and book one date")
    target_args(s)
    s.add_argument("--watch", action="store_true", help="keep watching for cancellations after release")

    s = sub.add_parser("rehearse", help="walk the booking flow on an open date, stop before the final click")
    target_args(s)

    s = sub.add_parser("discover", help="measure when a course's tee sheet releases")
    s.add_argument("course")
    s.add_argument("--hours", type=float, default=30)

    sub.add_parser("plan", help="show upcoming snipes from config.yaml")
    sub.add_parser("run", help="run all standing requests from config.yaml (leave running)")
    s = sub.add_parser("forget-release", help="drop a learned release time")
    s.add_argument("course")

    a = p.parse_args()
    setup_logging(a.verbose)
    fn = {"courses": cmd_courses, "check": cmd_check, "login": cmd_login, "status": cmd_status,
          "snipe": cmd_snipe, "rehearse": lambda a: cmd_snipe(a, rehearse=True),
          "discover": cmd_discover, "plan": cmd_plan, "run": cmd_run,
          "forget-release": cmd_forget}[a.cmd]
    try:
        asyncio.run(fn(a))
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
