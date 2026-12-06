"""Stage 3.5 end-to-end UX journey check (test only; no Groq calls).

Drives the real page in headless Chrome against the scripted-model server
(backend/tests/e2e_stub_server.py) and records what a member would see and be able
to do: cards, table, sorting, comparison, citations by keyboard, cost transparency,
the simulated appointment request, follow-ups, missing evidence, error recovery,
mobile layout and a basic accessibility sweep.

Run:  .venv\\Scripts\\python backend\\tests\\e2e_stub_server.py 8765
      .venv\\Scripts\\python backend\\tests\\ux_check.py --base http://127.0.0.1:8765
"""
import argparse
import json
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.tests.browser_check import READ, ROOT, Page, ask, launch  # noqa: E402

Q_FIND = "Find a cardiologist near me who accepts my insurance and is available this week"
Q_DENTAL = "Does my plan cover dental cleaning?"
KEYS = {"Enter": 13, "Escape": 27, "Tab": 9, " ": 32}


def key(page: Page, name: str, shift: bool = False) -> None:
    code = KEYS[name]
    mods = 8 if shift else 0
    for t in ("keyDown", "keyUp"):  # keyDown (not rawKeyDown) so Enter also produces the keypress that activates buttons
        page.call("Input.dispatchKeyEvent", type=t, key=name, code=name if name != " " else "Space",
                  windowsVirtualKeyCode=code, nativeVirtualKeyCode=code, modifiers=mods,
                  **({"text": "\r"} if name == "Enter" and t == "keyDown" else {}))
    page.pump(0.35)


def wait_idle(page: Page, timeout: float = 60) -> dict:
    t0 = time.time()
    page.pump(0.4)
    while time.time() - t0 < timeout:
        s = page.js(READ)
        if s and not s["busy"]:
            break
        page.pump(0.25)
    page.pump(0.4)
    return page.js(READ)


ACTIVE = "(() => { const a = document.activeElement; return a ? (a.getAttribute('aria-label') || a.textContent || a.id || a.tagName).replace(/\\s+/g,' ').trim().slice(0, 80) : null; })()"
LAST = "[...document.querySelectorAll('.turn')].pop()"

A11Y = r"""(() => {
  const name = (el) => (el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') && document.getElementById(el.getAttribute('aria-labelledby'))?.textContent || el.textContent || el.title || '').trim();
  const vis = (el) => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const buttons = [...document.querySelectorAll('button, [role=button], a[href]')].filter(vis);
  const unnamed = buttons.filter((b) => !name(b)).map((b) => b.outerHTML.slice(0, 120));
  const inputs = [...document.querySelectorAll('input, select, textarea')].filter((i) => i.type !== 'hidden' && vis(i));
  const unlabelled = inputs.filter((i) => !(i.labels?.length || i.getAttribute('aria-label') || i.getAttribute('aria-labelledby'))).map((i) => i.outerHTML.slice(0, 120));
  const ids = [...document.querySelectorAll('[id]')].map((e) => e.id);
  const dupIds = [...new Set(ids.filter((id, i) => ids.indexOf(id) !== i))];
  const imgs = [...document.querySelectorAll('img')].filter((i) => !i.hasAttribute('alt')).length;
  const headings = [...document.querySelectorAll('h1,h2,h3,h4')].filter(vis).map((h) => +h.tagName[1]);
  const skips = headings.filter((l, i) => i && l - headings[i - 1] > 1).length;
  return { focusable: buttons.length, unnamed, unlabelled, dupIds, imgsWithoutAlt: imgs, headingLevels: headings.join(''), headingSkips: skips,
    liveRegion: !!document.querySelector('[aria-live]'), skipLink: !!document.querySelector('.skip-link'), lang: document.documentElement.lang };
})()"""

FOCUS_STYLE = r"""(() => { const a = document.activeElement; if (!a) return null; const s = getComputedStyle(a);
  return { el: (a.getAttribute('aria-label') || a.textContent || '').trim().slice(0, 40), outline: s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0, boxShadow: s.boxShadow !== 'none' }; })()"""


def journey(page: Page, base: str, shots: Path) -> dict:
    out: dict = {}
    shot = lambda n: page.shot(shots / f"{n}.png")  # noqa: E731

    # 1. Live provider answer: cards, citations, tool chips
    page.viewport(1440, 1000, False)
    r = ask(page, base, Q_FIND)
    s = r["rendered"]
    out["answer"] = {"modeTags": s["modeTags"], "groups": [(g["title"], len(g["doctors"])) for g in s["groups"]],
                     "sentences": s["sentences"], "loading": r["loadingSamples"][:1], "composerNote": s["composerNote"]}
    out["composer"] = page.js("({ placeholder: document.getElementById('composer-input').placeholder, label: document.querySelector('label[for=composer-input]').textContent })")
    out["a11yDesktop"] = page.js(A11Y)
    shot("ux-01-live-answer-desktop")

    # 2. Keyboard: skip link, then a citation opened with Enter and closed with Escape
    page.js("document.activeElement.blur(); window.scrollTo(0,0)")
    key(page, "Tab")
    out["firstTab"] = page.js(ACTIVE)
    out["firstTabFocusVisible"] = page.js(FOCUS_STYLE)
    page.js(f"{LAST}.querySelector('.answer .citation:not(.citation--tool)').focus()")
    before = page.js(ACTIVE)
    key(page, "Enter")
    ev = page.js("({ open: document.body.dataset.evidence === 'open', hl: document.querySelector('#evidence-body .is-highlighted')?.id, focus: document.activeElement?.closest('#evidence') ? 'in panel' : 'outside' })")
    shot("ux-02-evidence-panel")
    # At 1440 px the panel is docked beside the results (overlay only at <=1279 px), so it
    # closes with its Close button; focus should return to the citation.
    page.js("document.getElementById('evidence-close').focus()")
    key(page, "Enter")
    out["citationKeyboard"] = {"focused": before, "afterEnter": ev,
                               "afterClose": {"open": page.js("document.body.dataset.evidence === 'open'"), "focus": page.js(ACTIVE)}}

    # 3. Table view, sort by cost, compare two doctors
    page.js(f"{LAST}.querySelector('[data-view=table]').click()")
    page.pump(0.4)
    out["table"] = page.js(f"""(() => {{ const t = {LAST}.querySelector('table'); if (!t) return null;
      return {{ headers: [...t.querySelectorAll('thead th')].map((h) => h.textContent.replace(/\\s+/g,' ').trim()),
        rows: [...t.querySelectorAll('tbody tr')].map((tr) => tr.querySelector('th, td:nth-child(2)')?.textContent.replace(/\\s+/g,' ').trim().slice(0, 40)),
        caption: t.querySelector('caption')?.textContent.trim() }}; }})()""")
    page.js(f"(() => {{ const s = {LAST}.querySelector('select'); s.value = 'copay:ascending'; s.dispatchEvent(new Event('change')); }})()")
    page.pump(0.4)
    out["sortedByCost"] = page.js(f"[...{LAST}.querySelectorAll('tbody tr')].map((tr) => tr.textContent.match(/₹[\\d,]+/)?.[0])")
    page.js(f"{LAST}.querySelector('.results-toolbar')?.scrollIntoView({{block: 'start', behavior: 'instant'}})"); page.pump(0.4)
    shot("ux-03-table-sorted")
    page.js(f"(() => {{ const s = {LAST}.querySelector('select'); s.value = ''; s.dispatchEvent(new Event('change')); }})()")
    page.pump(0.3)
    page.js(f"[...{LAST}.querySelectorAll('input.checkbox')].slice(0, 2).forEach((c) => c.click())")
    page.pump(0.3)
    page.js(f"{LAST}.querySelector('.compare-btn').click()")
    page.pump(0.4)
    out["compare"] = page.js(f"""({{ button: {LAST}.querySelector('.compare-btn')?.textContent.trim(),
      rows: {LAST}.querySelectorAll('tbody tr').length, view: {LAST}.querySelector('[data-view=table]')?.getAttribute('aria-pressed') }})""")
    page.js(f"{LAST}.querySelector('.results-toolbar')?.scrollIntoView({{block: 'start', behavior: 'instant'}})"); page.pump(0.4)
    shot("ux-04-compare")
    page.js(f"{LAST}.querySelector('.compare-btn').click()")
    page.js(f"{LAST}.querySelector('[data-view=cards]').click()")
    page.pump(0.4)

    # 4. Cost transparency: expand the out-of-network alternative (collapsed by default),
    #    open that doctor's drawer; Escape returns focus to the doctor's button
    page.js(f"{LAST}.querySelector('details.provider-alt > summary')?.click()")
    page.pump(0.4)
    page.js(f"""(() => {{ const c = [...{LAST}.querySelectorAll('.provider-card')].find((c) => /out of network/i.test(c.querySelector('.badge')?.textContent || ''));
      const b = c.querySelector('[data-book]'); b.focus(); b.click(); }})()""")
    page.pump(0.5)
    page.js("document.querySelector('#appt-drawer .cost-how')?.setAttribute('open', '')")
    page.js("document.querySelector('#appt-drawer .cost-how')?.scrollIntoView({block: 'center'})")
    page.pump(0.3)
    out["costDrawer"] = page.js("""({ title: document.getElementById('drawer-title')?.textContent.trim(),
      cost: document.querySelector('#appt-drawer .cost-val')?.textContent.replace(/\\s+/g,' ').trim(),
      how: [...document.querySelectorAll('#appt-drawer .cost-how .kv__row')].map((r) => r.textContent.replace(/\\s+/g,' ').trim()),
      warning: document.querySelector('#appt-drawer .alert--warning')?.textContent.replace(/\\s+/g,' ').trim(),
      focusInDrawer: !!document.activeElement?.closest('#appt-drawer') })""")
    shot("ux-05-cost-drawer")
    key(page, "Escape")
    out["drawerEscape"] = {"open": page.js("document.getElementById('appt-drawer').open"), "focus": page.js(ACTIVE)}

    # 5. Simulated appointment request: select, review, send
    page.js(f"{LAST}.querySelector('[data-book]:not([aria-disabled=true])').click()")
    page.pump(0.5)
    out["appointment"] = {"reviewDisabledBeforeChoice": page.js("[...document.querySelectorAll('#appt-drawer button')].find((b) => /Review request/.test(b.textContent))?.getAttribute('aria-disabled')")}
    page.js("document.querySelector('#appt-drawer input[name=drawer-time]').click()")
    page.pump(0.3)
    page.js("[...document.querySelectorAll('#appt-drawer button')].find((b) => /Review request/.test(b.textContent)).click()")
    page.pump(0.5)
    out["appointment"]["review"] = page.js("document.querySelector('#appt-drawer .review')?.textContent.replace(/\\s+/g,' ').trim().slice(0, 400)")
    page.js("[...document.querySelectorAll('#appt-drawer button')].find((b) => /Send request/.test(b.textContent)).click()")
    page.pump(2.5)
    out["appointment"]["done"] = page.js("document.getElementById('appt-drawer').textContent.replace(/\\s+/g,' ').trim().slice(0, 500)")
    shot("ux-06-simulated-request")
    page.js("document.getElementById('drawer-close')?.click()")
    page.pump(0.5)
    out["appointment"]["threadRecord"] = page.js(f"{LAST}.textContent.match(/Simulated request submitted[^.]*/)?.[0]")
    out["appointment"]["bookedWording"] = page.js("/\\b(appointment (is )?(booked|confirmed)|you're booked|booking confirmed)\\b/i.test(document.body.innerText.replace(/no appointment has been booked|no appointment will be booked|doesn't book an appointment/gi, ''))")

    # 6. Follow-ups are standalone questions (no conversation memory)
    out["followUps"] = page.js(f"[...{LAST}.querySelectorAll('.followups .chip')].map((c) => c.textContent.trim())")
    page.js(f"[...{LAST}.querySelectorAll('.followups .chip')].find((c) => /referral/i.test(c.textContent)).click()")
    s = wait_idle(page)
    out["followUpTurn"] = {"turns": page.js("document.querySelectorAll('.turn').length"), "intent": s["intent"],
                           "modeTags": s["modeTags"], "sentences": len(s["sentences"]),
                           "contextNote": page.js(f"{LAST}.querySelector('.context-note')?.textContent.trim() || null")}
    out["console1"] = list(page.console)

    # 7. Missing evidence is not presented as an exclusion
    r = ask(page, base, Q_DENTAL)
    s = r["rendered"]
    body = page.js(f"{LAST}.querySelector('.response__body').innerText")
    out["dental"] = {"alerts": s["alerts"], "sentences": s["sentences"], "benefits": len(s["benefits"]),
                     "exclusionWording": [w for w in ["not covered", "isn't covered", "is excluded", "excluded", "no coverage", "does not cover", "doesn't cover"] if w in body.lower()]}
    shot("ux-07-missing-evidence")

    # 8. Error recovery: one rate-limited request, then Retry
    page.call("Page.navigate", url=f"{base}/results.html")
    page.pump(2.0)
    page.js("""(() => { const real = window.fetch; let n = 0;
      window.fetch = (u, o) => (String(u).includes('api/answer') && n++ === 0)
        ? Promise.resolve(new Response(JSON.stringify({ error: 'rate_limited' }), { status: 429, headers: { 'content-type': 'application/json', 'retry-after': '30' } }))
        : real(u, o); })()""")
    page.js(f"(() => {{ const i = document.getElementById('composer-input'); i.value = {json.dumps(Q_FIND)}; document.getElementById('composer').requestSubmit(); }})()")
    s = wait_idle(page)
    out["rateLimited"] = {"intent": s["intent"], "progress": s["progress"], "alerts": s["alerts"], "retry": page.js(f"!![...{LAST}.querySelectorAll('button')].find((b) => /Retry/.test(b.textContent))"),
                          "demoShown": bool(s["groups"] or s["ungroupedDoctors"])}
    shot("ux-08-error-recovery")
    page.js(f"[...{LAST}.querySelectorAll('button')].find((b) => /Retry/.test(b.textContent)).click()")
    s = wait_idle(page)
    out["afterRetry"] = {"modeTags": s["modeTags"], "alerts": s["alerts"], "doctors": sum(len(g["doctors"]) for g in s["groups"])}

    # 9. Model unavailable: labelled demonstration
    r = ask(page, base, "offline find a cardiologist")
    out["offline"] = {"modeTags": r["rendered"]["modeTags"], "alerts": r["rendered"]["alerts"]}
    out["console2"] = list(page.console)

    # 10. Mobile journey
    page.viewport(390, 844, True)
    r = ask(page, base, Q_FIND)
    out["mobile"] = {"overflow": page.js("document.documentElement.scrollWidth > window.innerWidth + 1"),
                     "a11y": page.js(A11Y), "modeTags": r["rendered"]["modeTags"]}
    shot("ux-09-mobile-answer")
    page.js(f"{LAST}.querySelector('.provider-card')?.scrollIntoView({{block: 'start'}})")
    page.pump(0.4)
    shot("ux-10-mobile-cards")
    page.js(f"{LAST}.querySelector('.answer .citation:not(.citation--tool)').click()")
    page.pump(0.5)
    out["mobile"]["evidence"] = page.js("({ open: document.body.dataset.evidence === 'open', overflow: document.documentElement.scrollWidth > window.innerWidth + 1 })")
    shot("ux-11-mobile-evidence")
    key(page, "Escape")
    out["mobile"]["evidenceAfterEscape"] = page.js("document.body.dataset.evidence === 'open'")
    page.js(f"{LAST}.querySelector('[data-book]:not([aria-disabled=true])').click()")
    page.pump(0.6)
    out["mobile"]["drawer"] = page.js("""(() => { const d = document.getElementById('appt-drawer'); const r = d.getBoundingClientRect();
      return { open: d.open, width: Math.round(r.width), overflow: document.documentElement.scrollWidth > window.innerWidth + 1 }; })()""")
    shot("ux-12-mobile-drawer")
    key(page, "Escape")
    out["console3"] = list(page.console)
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8765")
    ap.add_argument("--out", default="backend/eval/ux_results.json")
    ap.add_argument("--shots", default="design/reviews/stage-3.5")
    a = ap.parse_args()
    shots = ROOT / a.shots
    shots.mkdir(parents=True, exist_ok=True)
    proc, ws, profile = launch()
    try:
        out = journey(Page(ws), a.base, shots)
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        shutil.rmtree(profile, ignore_errors=True)
    (ROOT / a.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
