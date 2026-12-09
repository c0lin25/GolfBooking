"""Tee Time Sniper - control panel.   Run:  streamlit run app.py"""
from __future__ import annotations

import asyncio
import subprocess
import sys
import uuid
from datetime import date, time, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st
import yaml

from sniper import botctl, creds
from sniper import courses as C
from sniper.daemon import plan
from sniper.platforms import make
from sniper.platforms.base import Runtime
from sniper.platforms.foreup import ForeUp
from sniper.schedule import HOME, load_state, now_in, release_rule
from sniper.select import pick

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.yaml"
EXAMPLE = ROOT / "config.example.yaml"
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_LABEL = dict(zip(DAYS, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]))
GROUPS = {"foreup": "Leroy Springs (foreUP)", "cps": "Tega Cay (Club Prophet)",
          "teeitup": "Meck County (TeeItUp)"}

st.set_page_config(page_title="Tee Time Sniper", page_icon="⛳", layout="wide")
st.markdown("""
<style>
  .block-container {padding-top: 2rem; max-width: 1150px;}
  .pill {display:inline-block;padding:.2rem .7rem;border-radius:999px;font-size:.85rem;font-weight:600;}
  .on  {background:#e3f1e6;color:#1f6b3a;} .off {background:#f1f1f1;color:#666;}
  .muted {color:#777;font-size:.85rem;}
</style>""", unsafe_allow_html=True)


# ------------------------------------------------------------------ config io
def load_cfg() -> dict:
    src = CONFIG if CONFIG.exists() else EXAMPLE
    cfg = yaml.safe_load(src.read_text()) or {}
    cfg.setdefault("requests", [])
    for r in cfg["requests"]:
        r["_id"] = uuid.uuid4().hex[:8]
    return cfg


def save_cfg(cfg: dict) -> None:
    out = {k: v for k, v in cfg.items() if k != "requests"}
    out["requests"] = [{k: v for k, v in r.items() if not k.startswith("_") and v not in (None, [], "")}
                       for r in cfg["requests"]]
    CONFIG.write_text("# Edited with the Tee Time Sniper app\n" + yaml.safe_dump(out, sort_keys=False))


def course_label(k: str) -> str:
    return C.COURSES[k].get("short", C.COURSES[k]["name"])


def hhmm(t: time) -> str:
    return t.strftime("%H:%M")


def parse_t(s: str, default: time) -> time:
    try:
        h, m = s.strip().split(":")
        return time(int(h), int(m))
    except Exception:
        return default


def run_async(coro):
    return asyncio.run(coro)


def record_login(platform: str, result: str) -> None:
    from sniper.schedule import save_state
    stt = load_state()
    stt.setdefault("logins", {})[platform] = {"ok": result.startswith("OK"), "result": result}
    save_state(stt)


def checklist(cfg: dict, pid) -> list:
    stt = load_state()
    used = {C.COURSES[c]["platform"] for r in cfg["requests"] for c in r.get("courses", []) if c in C.COURSES}
    logins, reh = stt.get("logins", {}), stt.get("rehearsals", {})
    items = [("Save at least one request", CONFIG.exists() and bool(cfg["requests"]), True)]
    if "foreup" in used or not used:
        items.append(("Springfield/Fort Mill: foreUP login saved and tested",
                      bool(creds.get_foreup()[0]) and logins.get("foreup", {}).get("ok", False), "foreup" in used))
    if "cps" in used or not used:
        items.append(("Tega Cay: signed in (Accounts → Check status)", logins.get("cps", {}).get("ok", False), "cps" in used))
    if "teeitup" in used or not used:
        items.append(("Meck County: signed in (Accounts → Check status)", logins.get("teeitup", {}).get("ok", False), "teeitup" in used))
    for plat, label in (("foreup", "Springfield/Fort Mill"), ("cps", "Tega Cay"), ("teeitup", "Meck County")):
        if plat in used:
            items.append((f"{label}: rehearsal reached the final step (Find times → Rehearse)",
                          reh.get(plat, {}).get("ok", False), True))
    items.append(("Start the bot", bool(pid), True))
    return items


if "cfg" not in st.session_state:
    st.session_state.cfg = load_cfg()
cfg = st.session_state.cfg

# ------------------------------------------------------------------ header
pid = botctl.running_pid()
h1, h2 = st.columns([3, 2])
with h1:
    st.title("⛳ Tee Time Sniper")
    st.markdown(f'<span class="pill {"on" if pid else "off"}">{"● Bot running" if pid else "○ Bot stopped"}</span>'
                f'&nbsp;&nbsp;<span class="muted">{"PID " + str(pid) if pid else "Start it to act on your requests"}</span>',
                unsafe_allow_html=True)
with h2:
    st.write("")
    b1, b2, b3 = st.columns(3)
    if b1.button("▶ Start", disabled=bool(pid), width="stretch", type="primary"):
        if not CONFIG.exists():
            save_cfg(cfg)
        botctl.start(str(CONFIG))
        st.rerun()
    if b2.button("■ Stop", disabled=not pid, width="stretch"):
        botctl.stop()
        st.rerun()
    if b3.button("↻ Restart", disabled=not pid, width="stretch",
                 help="Restart so the bot picks up saved changes"):
        botctl.stop()
        botctl.start(str(CONFIG))
        st.rerun()

_items = checklist(cfg, pid)
_done = sum(1 for _, ok, _ in _items if ok)
with st.expander(f"Getting started: {_done}/{len(_items)} done", expanded=_done < len(_items)):
    for label, ok, _ in _items:
        st.markdown(("✅ " if ok else "⬜ ") + label)
    st.caption("Items cover only the course groups used in your saved requests.")

tab_req, tab_up, tab_find, tab_acct, tab_log = st.tabs(
    ["📋 Requests", "🗓 Upcoming", "🔎 Find times", "🔐 Accounts", "📜 Activity"])

# ------------------------------------------------------------------ requests
with tab_req:
    with st.expander("Defaults & notifications"):
        d1, d2, d3, d4 = st.columns(4)
        cfg["players"] = d1.number_input("Players", 1, 4, int(cfg.get("players", 2)))
        cfg["holes"] = int(d2.selectbox("Holes", [18, 9], index=0 if int(cfg.get("holes", 18)) == 18 else 1))
        cfg["keep_watching"] = d3.toggle("Watch for cancellations", bool(cfg.get("keep_watching", False)),
                                         help="After release, keep checking every minute until the day before")
        cfg["ntfy_topic"] = d4.text_input("ntfy topic (phone push)", cfg.get("ntfy_topic", ""),
                                          help="Install the free ntfy app, subscribe to a random topic, paste it here")

    st.caption("Each request is tried at every listed course. The first course to book a time in "
               "your window wins and the others stand down for that date.")

    remove = None
    for i, r in enumerate(cfg["requests"]):
        rid = r["_id"]
        with st.container(border=True):
            top = st.columns([3, 2, 1])
            r["name"] = top[0].text_input("Name", r.get("name", f"Request {i + 1}"), key=f"n{rid}")
            mode = top[1].radio("Repeats", ["Weekly", "One date"], horizontal=True, key=f"m{rid}",
                                index=1 if r.get("date") and not r.get("days") else 0)
            top[2].write("")
            if top[2].button("🗑 Delete", key=f"del{rid}", width="stretch"):
                remove = i

            row = st.columns([3, 1.3, 1.3, 1])
            if mode == "Weekly":
                r["days"] = row[0].multiselect("Days", DAYS, default=[d for d in r.get("days", ["sat"]) if d in DAYS],
                                               format_func=DAY_LABEL.get, key=f"d{rid}")
                r.pop("date", None)
            else:
                cur = r.get("date")
                cur = cur if isinstance(cur, date) else (date.fromisoformat(str(cur)) if cur else date.today() + timedelta(days=7))
                r["date"] = row[0].date_input("Date", cur, key=f"dt{rid}")
                r.pop("days", None)
            a, b = (r.get("window") or "07:00-09:00").split("-")
            t0 = row[1].time_input("From", parse_t(a, time(7)), step=600, key=f"a{rid}")
            t1 = row[2].time_input("To", parse_t(b, time(9)), step=600, key=f"b{rid}")
            r["window"] = f"{hhmm(t0)}-{hhmm(t1)}"
            r["players"] = row[3].number_input("Players", 1, 4, int(r.get("players", cfg["players"])), key=f"p{rid}")

            row2 = st.columns([3, 1.6, 1, 1])
            r["courses"] = row2[0].multiselect("Courses (priority order)", list(C.COURSES),
                                               default=[c for c in r.get("courses", []) if c in C.COURSES],
                                               format_func=course_label, key=f"c{rid}")
            pref = str(r.get("prefer", "earliest"))
            kinds = ["Earliest", "Latest", "Closest to…"]
            k = row2[1].selectbox("Pick", kinds, key=f"pk{rid}",
                                  index=0 if pref == "earliest" else 1 if pref == "latest" else 2)
            if k == "Closest to…":
                r["prefer"] = hhmm(row2[2].time_input("Target", parse_t(pref, t0), step=600, key=f"pt{rid}"))
            else:
                r["prefer"] = k.lower()
            r["keep_watching"] = row2[3].toggle("Watch cancels", bool(r.get("keep_watching", cfg["keep_watching"])),
                                                key=f"w{rid}")
            if t1 <= t0:
                st.warning("The end of the window is before the start.")
            if not r["courses"]:
                st.warning("Pick at least one course.")
            if r["players"] == 1 and any(C.COURSES[c]["platform"] == "teeitup" for c in r["courses"]):
                st.info("Meck County courses don't take online bookings for singles. Use 2+ players there.")

    if remove is not None:
        cfg["requests"].pop(remove)
        st.rerun()

    c1, c2, _ = st.columns([1, 1, 3])
    if c1.button("＋ Add request", width="stretch"):
        cfg["requests"].append({"_id": uuid.uuid4().hex[:8], "name": f"Request {len(cfg['requests']) + 1}",
                                "days": ["sat"], "window": "07:00-09:00", "courses": ["springfield"],
                                "players": cfg["players"], "prefer": "earliest"})
        st.rerun()
    if c2.button("💾 Save", type="primary", width="stretch"):
        bad = [r["name"] for r in cfg["requests"] if not r["courses"]]
        if bad:
            st.error(f"Add a course to: {', '.join(bad)}")
        else:
            save_cfg(cfg)
            st.toast("Saved to config.yaml")
            if pid:
                st.info("The bot is running. Press ↻ Restart to apply the changes.")

# ------------------------------------------------------------------ upcoming
with tab_up:
    try:
        rows = plan({**cfg, "requests": [r for r in cfg["requests"] if r.get("courses")]})
    except Exception as e:
        rows = []
        st.error(f"Couldn't build the plan: {e}")
    if rows:
        df = pd.DataFrame(rows, columns=["Request", "Play date", "Course", "Tee sheet opens"])
        df["Course"] = df["Course"].map(lambda k: C.COURSES[k]["name"] if k in C.COURSES else k)
        df["Play date"] = pd.to_datetime(df["Play date"]).dt.strftime("%a %b %d")
        st.dataframe(df, hide_index=True, width="stretch")
    else:
        st.info("No upcoming requests yet. Add one on the Requests tab.")

    st.subheader("Release rules")
    stt = load_state()
    rr = []
    for k, c in C.COURSES.items():
        lead, t = release_rule(C.get(k), stt)
        rr.append({"Course": c["name"], "System": GROUPS[c["platform"]], "Days ahead": lead,
                   "Opens at": t.strftime("%I:%M %p") if t else "unknown (auto-detect)"})
    st.dataframe(pd.DataFrame(rr), hide_index=True, width="stretch")
    unknown = [k for k in C.COURSES if release_rule(C.get(k), stt)[1] is None and k != "sifford"]
    if unknown:
        dc1, dc2 = st.columns([2, 3])
        which = dc1.selectbox("Measure the exact release time for", unknown, format_func=course_label)
        if dc2.button("Start release-time discovery (runs in background, up to 30h)"):
            subprocess.Popen([sys.executable, "-m", "sniper", "--headless", "discover", which],
                             cwd=str(ROOT), start_new_session=True,
                             stdout=open(HOME / "discover.out", "ab"), stderr=subprocess.STDOUT)
            st.success(f"Watching {course_label(which)}. The result shows up here and in Activity.")

    booked = stt.get("booked", {})
    if booked:
        st.subheader("Booked by the bot")
        st.dataframe(pd.DataFrame([{"Request / date": k, "Course": v.get("course"), "Details": v.get("message")}
                                   for k, v in booked.items()]), hide_index=True, width="stretch")

# ------------------------------------------------------------------ find times
with tab_find:
    st.caption("See what's open right now. Nothing gets booked from here.")
    f1, f2, f3, f4, f5 = st.columns([3, 1.4, 1, 1, 0.8])
    sel = f1.multiselect("Courses", list(C.COURSES), default=["springfield", "tega_cay", "myers"],
                         format_func=course_label)
    today = now_in(C.TZ).date()
    sat = today + timedelta(days=(5 - today.weekday()) % 7 or 7)
    fd = f2.date_input("Date", sat)
    fa = f3.time_input("From", time(7), step=1800, key="fa")
    fb = f4.time_input("To", time(12), step=1800, key="fb")
    fp = f5.number_input("Players", 1, 4, int(cfg.get("players", 2)), key="fp")
    if any(C.COURSES[k]["platform"] == "cps" for k in sel) and pid:
        st.caption("Tega Cay lookups share the bot's browser. Stop the bot first if Tega Cay fails to load.")

    if st.button("Search", type="primary"):

        async def go():
            rt = Runtime(headless=True)
            out, errs = [], []
            try:
                for k in sel:
                    try:
                        ts = await make(C.get(k), rt).fetch(fd)
                        for t in pick(ts, f"{hhmm(fa)}-{hhmm(fb)}", fp, cfg.get("holes", 18)):
                            out.append({"Course": C.COURSES[k]["name"], "key": k, "Time": t.start.strftime("%I:%M %p"),
                                        "Open spots": t.spots, "Holes": t.holes or "?",
                                        "Price": f"${t.price:.0f}" if t.price else ""})
                    except Exception as e:
                        errs.append(f"{course_label(k)}: {e}")
            finally:
                await rt.close()
            return out, errs

        with st.spinner("Checking tee sheets…"):
            st.session_state.found, errs = run_async(go())
        for e in errs:
            st.error(e)

    found = st.session_state.get("found")
    if found is not None:
        if found:
            st.dataframe(pd.DataFrame(found).drop(columns=["key"]), hide_index=True, width="stretch")
            st.markdown("**Rehearse a booking** opens the bot's browser and walks the real checkout. "
                        "It stops one click before Book/Confirm, so nothing is booked.")
            r1, r2 = st.columns([3, 1])
            opts = {f"{x['Course']} – {x['Time']}": x for x in found}
            choice = r1.selectbox("Time", list(opts))
            if r2.button("Rehearse", width="stretch"):
                x = opts[choice]
                t = pd.to_datetime(x["Time"], format="%I:%M %p").time()
                win = f"{hhmm(t)}-{hhmm(t)}"
                subprocess.Popen([sys.executable, "-m", "sniper", "rehearse", x["key"], fd.isoformat(),
                                  "-w", win, "-p", str(fp)], cwd=str(ROOT), start_new_session=True)
                st.success("Rehearsal started. Watch the browser window. The result and screenshot appear in Activity.")
        else:
            st.info("Nothing open in that window.")

# ------------------------------------------------------------------ accounts
with tab_acct:
    st.markdown("""
**How logins are handled**
- **Springfield / Fort Mill (foreUP):** the bot books through foreUP's API, so it needs your email and password.
  They're stored in your **Mac Keychain**, not in config.yaml or GitHub. Keep a credit card saved in your
  foreUP account, because the public rate requires one.
- **Tega Cay and the county courses:** the bot never sees these passwords. You sign in once in the bot's own browser
  window, and the site keeps you signed in, the same way your regular browser does. If a site ever signs you out,
  the bot alerts you and you sign in again here.
""")
    st.subheader("foreUP · Springfield & Fort Mill")
    e, _, src = creds.get_foreup()
    st.markdown(f"Status: **{'saved in ' + src if e else 'not set'}**" + (f" · {e}" if e else ""))
    with st.form("foreup"):
        fe = st.text_input("foreUP email", e or "")
        fpw = st.text_input("foreUP password", type="password")
        s1, s2, s3 = st.columns(3)
        save = s1.form_submit_button("Save to Keychain", type="primary", width="stretch")
        test = s2.form_submit_button("Test login", width="stretch")
        clear = s3.form_submit_button("Remove", width="stretch")
    if save:
        if fe and fpw:
            creds.set_foreup(fe, fpw)
            st.success("Saved to Keychain.")
        else:
            st.error("Enter both email and password.")
    if clear:
        creds.clear_foreup()
        st.success("Removed from Keychain.")
    if test:

        async def t():
            rt = Runtime(headless=True)
            try:
                return await ForeUp(C.get("springfield"), rt).check_login()
            finally:
                await rt.close()
        _r = run_async(t())
        record_login("foreup", _r)
        st.info(_r)

    st.subheader("Browser sign-ins")
    if pid:
        st.warning("Stop the bot before signing in, because both use the same browser profile.")
    g1, g2 = st.columns(2)
    for col, key, label in ((g1, "tega_cay", "Tega Cay (Club Prophet)"), (g2, "myers", "Meck County courses (TeeItUp)")):
        with col.container(border=True):
            st.markdown(f"**{label}**")
            if st.button("Open sign-in window", key=f"login{key}", disabled=bool(pid), width="stretch"):
                botctl.login_window(key)
                st.info("A browser window opened. Sign in, tick 'remember me' if it's offered, then close the window.")
            if st.button("Check status", key=f"chk{key}", disabled=bool(pid), width="stretch"):

                async def chk(k=key):
                    rt = Runtime(headless=True)
                    try:
                        return await make(C.get(k), rt).check_login()
                    finally:
                        await rt.close()
                with st.spinner("Checking…"):
                    _r = run_async(chk())
                record_login(C.COURSES[key]["platform"], _r)
                st.info(_r)

# ------------------------------------------------------------------ activity
with tab_log:
    if st.button("↻ Refresh"):
        st.rerun()
    st.code(botctl.tail_log(80), language="log")
    shots = sorted((HOME / "screenshots").glob("*.png"), reverse=True)[:6]
    if shots:
        st.subheader("Latest screenshots")
        cols = st.columns(3)
        for i, p in enumerate(shots):
            cols[i % 3].image(str(p), caption=p.name, width="stretch")
