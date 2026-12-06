"""Phase 5.1 check of the static GitHub Pages build, served under a repository subpath.

Run:  .venv\\Scripts\\python tools\\build_pages.py
      .venv\\Scripts\\python backend\\tests\\pages_check.py
Serves dist/github-pages/ at http://127.0.0.1:8766/CareCompass-AI/ (like <user>.github.io/<repo>/),
logs every request, and drives the pages in headless Chrome at desktop and mobile sizes.
No live server and no AI calls are involved.
"""
import http.server
import json
import shutil
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.tests.browser_check import ROOT, Page, launch  # noqa: E402
from backend.tests.conversation_check import TURN, send  # noqa: E402
from backend.tests.ux_check import LAST, wait_idle  # noqa: E402

SITE = ROOT / "dist" / "github-pages"
PREFIX = "/CareCompass-AI/"
PORT = 8766
BASE = f"http://127.0.0.1:{PORT}{PREFIX}"
REQUESTS: list[tuple[str, int]] = []


class SubpathHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(SITE), **kw)

    def translate_path(self, path):
        if not path.startswith(PREFIX):
            return str(SITE / "__outside_subpath__")      # anything outside the subpath is 404
        return super().translate_path("/" + path[len(PREFIX):])

    def log_request(self, code="-", size="-"):
        REQUESTS.append((self.path.split("?")[0], int(code) if str(code).isdigit() else 0))

    def log_message(self, *a):
        pass


PAGE_STATE = """(() => ({
  badge: document.querySelector('.app-header__proto')?.textContent.trim(),
  placeholder: document.getElementById('composer-input')?.placeholder,
  label: document.querySelector('label[for=composer-input]')?.textContent,
  note: document.querySelector('.composer__note')?.textContent,
  offlineAlerts: [...document.querySelectorAll('.alert__title')].map((e) => e.textContent).filter((t) => /unavailable|offline/i.test(t)),
  contextNotes: document.querySelectorAll('.context-note').length,
  modeTags: [...new Set([...document.querySelectorAll('.turn .sim-tag')].map((e) => e.textContent.trim()).filter(Boolean))],
  memoryWording: /follow-up|previous search|previous answer|earlier answers|this conversation/i.test(document.body.innerText),
  overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
}))()"""


EMERGENCY_DETAIL = f"""(() => {{ const t = {LAST};
  return {{ modeTags: [...t.querySelectorAll('.sim-tag')].map((e) => e.textContent.trim()),
    intent: t.querySelector('.intent-chip strong')?.textContent, alertTitles: [...t.querySelectorAll('.alert__title')].map((e) => e.textContent),
    mentions112: /call 112/.test(t.textContent), providerCards: t.querySelectorAll('.provider-card').length,
    bookButtons: t.querySelectorAll('[data-book]').length, followUps: t.querySelectorAll('.followups .chip').length,
    benefitCards: t.querySelectorAll('.benefit-card, .benefits').length, citations: t.querySelectorAll('.citation').length,
    validationNote: t.querySelector('.prototype-note')?.textContent.trim() || null }}; }})()"""
# Every resource the browser loaded, on any domain (to prove there are no backend or AI requests)
RESOURCES = "performance.getEntriesByType('resource').map((e) => e.name).concat([location.href])"
HOME_NOTE = """(() => { const n = document.querySelector('.static-emergency-note'); if (!n) return null;
  const r = n.getBoundingClientRect(), f = document.getElementById('care-search').getBoundingClientRect();
  return { text: n.textContent, visible: r.height > 0 && r.width > 0, belowSearch: r.top >= f.bottom - 1,
           gapPx: Math.round(r.top - f.bottom), fontSize: getComputedStyle(n).fontSize }; })()"""


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if not (SITE / "index.html").exists():
        sys.exit("Build first: tools\\build_pages.py")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), SubpathHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    shots = ROOT / "design" / "reviews" / "phase-5"
    shots.mkdir(parents=True, exist_ok=True)
    proc, ws, profile = launch()
    out: dict = {}
    try:
        page = Page(ws)
        page.call("Page.enable")
        # Desktop: home page, then a search from its form (relative link to results.html)
        page.viewport(1440, 1000, False)
        page.call("Page.navigate", url=BASE)
        page.pump(2.5)
        out["homeTitle"] = page.js("document.title")
        out["homeNote"] = page.js(HOME_NOTE)
        out["resources"] = list(page.js(RESOURCES))
        page.shot(shots / "p5-01-home-desktop.png")
        page.js("(() => { document.getElementById('care-search-input').value = 'Find a cardiologist who accepts my insurance this week'; "
                "document.getElementById('care-search').requestSubmit(); })()")
        page.pump(2.0)
        wait_idle(page)
        out["resultsUrl"] = page.js("location.pathname + location.search")
        out["t1"] = page.js(TURN)
        out["state"] = page.js(PAGE_STATE)
        page.shot(shots / "p5-02-results-desktop.png")
        # Evidence: open a citation
        page.js(f"{LAST}.querySelector('.answer .citation')?.click()")
        page.pump(0.6)
        out["evidence"] = page.js("({ open: document.body.dataset.evidence === 'open', highlighted: document.querySelector('#evidence-body .is-highlighted')?.id || null })")
        page.shot(shots / "p5-03-evidence-panel.png")
        page.js("document.getElementById('evidence-close')?.click()")
        page.pump(0.3)
        # Table view and comparison
        page.js(f"{LAST}.querySelector('[data-view=table]')?.click()")
        page.pump(0.4)
        out["tableRows"] = page.js(f"{LAST}.querySelectorAll('tbody tr').length")
        page.js(f"{LAST}.querySelector('[data-view=cards]')?.click()")
        page.pump(0.3)
        # Simulated appointment request
        page.js(f"{LAST}.querySelector('[data-book]:not([aria-disabled=true])')?.click()")
        page.pump(0.6)
        page.js("document.querySelector('#appt-drawer input[name=drawer-time]')?.click()")
        page.pump(0.3)
        page.js("[...document.querySelectorAll('#appt-drawer button')].find((b) => /Review request/.test(b.textContent))?.click()")
        page.pump(1.2)
        page.js("[...document.querySelectorAll('#appt-drawer button')].find((b) => /Send request/.test(b.textContent))?.click()")
        page.pump(2.5)
        out["appointment"] = page.js("""(() => { const d = document.getElementById('appt-drawer'); const t = (d?.textContent || '').replace(/\\s+/g, ' ');
          return { drawerOpen: !!d?.open, submitted: /Simulated request submitted/.test(t), excerpt: t.slice(0, 220),
                   bookedWording: /\\b(appointment (is )?(booked|confirmed)|you're booked|booking confirmed)\\b/i.test(document.body.innerText.replace(/no appointment has been booked|no appointment will be booked|doesn't book an appointment/gi, '')) }; })()""")
        page.shot(shots / "p5-04-simulated-request.png")
        page.js("document.getElementById('drawer-close')?.click()")
        page.pump(0.4)
        # Follow-up chip: reworded, and answered without implying memory
        out["followUpChips"] = page.js(f"[...{LAST}.querySelectorAll('.followups .chip')].map((c) => c.textContent.trim())")
        page.js(f"[...{LAST}.querySelectorAll('.followups .chip')].find((c) => /Compare/.test(c.textContent))?.click()")
        wait_idle(page)
        out["t2_compare"] = page.js(TURN)
        page.shot(shots / "p5-05-compare-desktop.png")
        out["t3_typed"] = send(page, "Which of them has the earliest appointment?")
        out["t4_emergency"] = send(page, "I have chest pain right now")
        out["t4_emergencyDetail"] = page.js(EMERGENCY_DETAIL)
        page.js(f"{LAST}.scrollIntoView({{block: 'start', behavior: 'instant'}})")
        page.pump(0.3)
        page.shot(shots / "p5-09-emergency-desktop.png")
        out["t4b_emergency_other"] = send(page, "My father collapsed and isn't breathing")
        out["t4b_emergencyDetail"] = page.js(EMERGENCY_DETAIL)
        out["t4c_informational"] = send(page, "Is emergency care covered if the hospital is out of network?")
        out["t4d_negated"] = send(page, "No chest pain, I just want a routine heart check-up")
        # Prototype controls: a missing-evidence state
        page.js("document.querySelector('input[name=sim-mode][value=missing_evidence]')?.click()")
        out["t5_missing"] = send(page, "Does my insurance cover cardiology?")
        page.js("document.querySelector('input[name=sim-mode][value=normal]')?.click()")
        out["stateAfter"] = page.js(PAGE_STATE)
        out["resources"] += list(page.js(RESOURCES))
        page.js("document.getElementById('new-search').click()")
        page.pump(0.6)
        out["afterNewSearch"] = page.js("document.querySelectorAll('.turn').length")
        out["consoleDesktop"] = list(page.console)
        # Mobile
        page.console.clear()
        page.viewport(390, 844, True)
        page.call("Page.navigate", url=BASE)
        page.pump(2.5)
        out["mobileHomeOverflow"] = page.js("document.documentElement.scrollWidth > window.innerWidth + 1")
        out["mobileHomeNote"] = page.js(HOME_NOTE)
        page.shot(shots / "p5-06-home-mobile.png")
        page.call("Page.navigate", url=BASE + "results.html?q=" + "Find%20a%20cardiologist")
        page.pump(2.0)
        wait_idle(page)
        out["mobile"] = page.js(PAGE_STATE)
        page.shot(shots / "p5-07-results-mobile.png")
        page.js("document.getElementById('sidebar-toggle')?.click()")
        page.pump(0.5)
        out["mobileSidebarOpen"] = page.js("document.body.dataset.sidebar === 'open'")
        page.js("document.getElementById('sidebar-toggle')?.click()")
        page.pump(0.4)
        page.js(f"{LAST}.querySelector('.answer .citation')?.click()")
        page.pump(0.6)
        out["mobileEvidence"] = page.js("({ open: document.body.dataset.evidence === 'open', overflow: document.documentElement.scrollWidth > window.innerWidth + 1 })")
        page.shot(shots / "p5-08-evidence-mobile.png")
        page.js("document.getElementById('evidence-close')?.click()")
        page.pump(0.4)
        out["mobileEmergency"] = send(page, "I have chest pain right now")
        out["mobileEmergencyDetail"] = page.js(EMERGENCY_DETAIL)
        out["mobileEmergencyOverflow"] = page.js("document.documentElement.scrollWidth > window.innerWidth + 1")
        page.js(f"{LAST}.scrollIntoView({{block: 'start', behavior: 'instant'}})")
        page.pump(0.3)
        page.shot(shots / "p5-10-emergency-mobile.png")
        out["resources"] += list(page.js(RESOURCES))
        out["consoleMobile"] = list(page.console)
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        shutil.rmtree(profile, ignore_errors=True)
        srv.shutdown()
    hosts = sorted({r.split("/")[2] for r in out.pop("resources", []) if "://" in r})
    out["browserHosts"] = hosts          # expected: this server and Google Fonts only
    paths = sorted({p for p, _ in REQUESTS})
    out["requests"] = {"count": len(REQUESTS), "paths": paths,
                       "non200": sorted({(p, c) for p, c in REQUESTS if c not in (200, 304)}),
                       "apiRequests": [p for p in paths if "/api/" in p],
                       "outsideSubpath": [p for p in paths if not p.startswith(PREFIX)]}
    (ROOT / "backend" / "eval" / "pages_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
