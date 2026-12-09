"""Generic checkout walker for browser-based booking flows (Club Prophet, TeeItUp).

Each step: pick player count / holes if asked, tick terms boxes, then press the next button.
Buttons are split into SAFE steps (continue / next / proceed to checkout ...) and COMMIT buttons
(book / reserve / confirm / complete / purchase ...). In rehearsal mode the walker never presses a
COMMIT button: it stops, screenshots, and reports what it would have pressed.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time as _time
from typing import Optional

from .models import BookResult
from .schedule import HOME

log = logging.getLogger("sniper")
SHOTS = HOME / "screenshots"

COMMIT = re.compile(r"\b(book|reserve|confirm|complete|purchase|pay|finali[sz]e|submit|place)\b", re.I)
SAFE = re.compile(r"^(continue|next|proceed( to (checkout|payment|cart))?|check ?out|go to cart|view cart|"
                  r"choose rate|select( rate)?|add to cart)\b", re.I)
IGNORE = re.compile(r"(cancel|back|close|sign ?out|log ?out|log ?in|sign ?in|sign ?up|apply|promo|alert|reset|"
                    r"remove|delete|edit|change|filter|menu|english|language|facebook|google|apple)", re.I)
DONE = re.compile(r"(reservation (is )?confirmed|booking (is )?confirmed|confirmation (number|#|code)|"
                  r"you('| a)re booked|thank you for (your )?(booking|reservation)|reservation (is )?complete|"
                  r"successfully (booked|reserved))", re.I)
LOGIN = re.compile(r"(please enter email to continue|sign in to continue|log in to continue|"
                   r"enter your password)", re.I)
TAKEN = re.compile(r"(no longer available|already (been )?(booked|reserved)|not available|"
                   r"someone else|unavailable|exceeds? (the )?available)", re.I)

_LIST_BUTTONS = """
() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const els = [...document.querySelectorAll('button, [role=button], input[type=submit], a.btn, a.button')];
  const out = [];
  els.forEach((el, i) => {
    if (!vis(el)) return;
    const text = (el.innerText || el.value || el.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' ');
    if (!text || text.length > 60) return;
    el.setAttribute('data-sniper-idx', String(i));
    out.push({ i, text, disabled: !!(el.disabled || el.getAttribute('aria-disabled') === 'true'
                                     || /disabled/.test(el.className || '')) });
  });
  return out;
}
"""

_CLICK_NEAR = """
([text, kw]) => {
  const re = new RegExp(kw, 'i');
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  // native <select>
  for (const sel of document.querySelectorAll('select')) {
    const ctx = (sel.closest('div,fieldset,section') || sel.parentElement || sel).innerText || '';
    if (!re.test(ctx + ' ' + (sel.name || '') + ' ' + (sel.id || ''))) continue;
    const opt = [...sel.options].find(o => o.text.trim() === text || o.text.trim().startsWith(text + ' '));
    if (opt) { sel.value = opt.value; sel.dispatchEvent(new Event('change', {bubbles: true})); return 'select'; }
  }
  const cands = [...document.querySelectorAll('button,[role=button],[role=radio],[role=option],[role=tab],label,mat-button-toggle,li,a,span,div')]
    .filter(el => vis(el) && (el.innerText || '').trim() === text);
  for (const el of cands) {
    let p = el, ok = false;
    for (let i = 0; i < 5 && p; i++) { p = p.parentElement; if (p && re.test((p.innerText || '').slice(0, 500))) { ok = true; break; } }
    if (!ok) continue;
    const target = el.closest('button,[role=button],[role=radio],[role=tab],label,mat-button-toggle,a') || el;
    if (/selected|active|checked/.test(target.className || '') || target.getAttribute('aria-checked') === 'true'
        || target.getAttribute('aria-pressed') === 'true' || target.getAttribute('aria-selected') === 'true') return 'already';
    target.click(); return 'clicked';
  }
  return '';
}
"""

_TICK_TERMS = """
() => {
  let n = 0;
  for (const cb of document.querySelectorAll('input[type=checkbox]')) {
    if (cb.checked) continue;
    const t = ((cb.closest('label') || cb.parentElement || {}).innerText || '');
    if (/agree|terms|polic|acknowledge|cancell?ation|understand/i.test(t)) { cb.click(); n++; }
  }
  return n;
}
"""


async def settle(page, ms: int = 4000) -> None:
    try:
        await page.wait_for_load_state("networkidle", timeout=ms)
    except Exception:
        pass
    await asyncio.sleep(0.4)


async def body_text(page) -> str:
    try:
        return await page.inner_text("body", timeout=3000)
    except Exception:
        return ""


async def screenshot(page, name: str) -> str:
    SHOTS.mkdir(parents=True, exist_ok=True)
    path = SHOTS / f"{_time.strftime('%Y%m%d-%H%M%S')}-{name}.png"
    try:
        await page.screenshot(path=str(path), full_page=True)
    except Exception:
        return ""
    return str(path)


async def choose(page, text: str, keyword: str) -> str:
    try:
        return await page.evaluate(_CLICK_NEAR, [text, keyword])
    except Exception:
        return ""


async def walk_checkout(page, *, players: int, holes: int, rehearse: bool, tag: str,
                        max_steps: int = 10) -> BookResult:
    last_sig: Optional[str] = None
    repeats = 0
    for step in range(max_steps):
        await settle(page)
        text = await body_text(page)
        if DONE.search(text):
            shot = await screenshot(page, f"{tag}-confirmed")
            return BookResult(True, "Booking confirmed on page", screenshot=shot)
        if LOGIN.search(text) or "/auth/" in page.url or "/login" in page.url.lower():
            shot = await screenshot(page, f"{tag}-login-needed")
            return BookResult(False, "Not logged in. Run: python -m sniper login " + tag, screenshot=shot)
        if TAKEN.search(text) and step > 0:
            return BookResult(False, "Slot taken before checkout finished", slot_gone=True)

        await choose(page, str(players), r"player|golfer")
        await choose(page, str(holes), r"hole")
        await choose(page, f"{holes} Holes", r"hole|rate")
        try:
            await page.evaluate(_TICK_TERMS)
        except Exception:
            pass

        try:
            buttons = await page.evaluate(_LIST_BUTTONS)
        except Exception:
            buttons = []
        usable = [b for b in buttons if not b["disabled"] and not IGNORE.search(b["text"])]
        commit = [b for b in usable if COMMIT.search(b["text"])]
        safe = [b for b in usable if SAFE.search(b["text"]) and not COMMIT.search(b["text"])]
        log.debug("[%s] step %d buttons: %s", tag, step, [b["text"] for b in usable])

        sig = page.url + "|" + "|".join(b["text"] for b in usable)
        repeats = repeats + 1 if sig == last_sig else 0
        last_sig = sig
        if repeats >= 2:
            shot = await screenshot(page, f"{tag}-stuck")
            return BookResult(False, f"Checkout stuck at: {[b['text'] for b in usable]}", screenshot=shot)

        if commit:
            btn = commit[-1]  # primary action usually sits last on the page
            if rehearse:
                shot = await screenshot(page, f"{tag}-rehearsal")
                return BookResult(False, f"REHEARSAL: stopped before pressing '{btn['text']}'",
                                  rehearsal=True, screenshot=shot)
            log.info("[%s] pressing '%s'", tag, btn["text"])
            await page.click(f'[data-sniper-idx="{btn["i"]}"]', timeout=5000)
            continue
        if safe:
            btn = safe[0]
            log.info("[%s] pressing '%s'", tag, btn["text"])
            await page.click(f'[data-sniper-idx="{btn["i"]}"]', timeout=5000)
            continue
        shot = await screenshot(page, f"{tag}-no-button")
        return BookResult(False, f"No checkout button found (saw: {[b['text'] for b in usable]})", screenshot=shot)
    shot = await screenshot(page, f"{tag}-too-many-steps")
    return BookResult(False, "Checkout took too many steps", screenshot=shot)
