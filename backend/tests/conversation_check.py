"""Phase 4 browser check: a conversation with memory in the real page (scripted model, no Groq calls).

Run:  .venv\\Scripts\\python backend\\tests\\e2e_stub_server.py 8765
      .venv\\Scripts\\python backend\\tests\\conversation_check.py --base http://127.0.0.1:8765
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.tests.browser_check import ROOT, Page, ask, launch  # noqa: E402
from backend.tests.ux_check import LAST, wait_idle  # noqa: E402

TURN = f"""(() => {{ const t = {LAST};
  const txt = (e) => e ? e.textContent.replace(/\\s+/g, ' ').trim() : null;
  return {{ turns: document.querySelectorAll('.turn').length, query: txt(t.querySelector('.turn__query')),
    modeTags: [...t.querySelectorAll('.sim-tag')].map(txt), intent: txt(t.querySelector('.intent-chip strong')),
    contextNote: txt(t.querySelector('.context-note')), status: txt(t.querySelector('.answer__text')),
    doctors: [...t.querySelectorAll('.provider-card__name, .compare-table tbody th .provider-cell__name, .compare-table tbody td a')].map(txt).filter(Boolean),
    cards: [...t.querySelectorAll('.provider-card__name')].map(txt), tableRows: t.querySelectorAll('tbody tr').length,
    alerts: [...t.querySelectorAll('.alert__title')].map(txt),
    followUps: [...t.querySelectorAll('.followups .chip')].map(txt) }}; }})()"""
STATE = "({ placeholder: document.getElementById('composer-input').placeholder, label: document.querySelector('label[for=composer-input]').textContent, note: document.querySelector('.composer__note').textContent })"


def send(page: Page, q: str) -> dict:
    page.js(f"(() => {{ const i = document.getElementById('composer-input'); i.value = {json.dumps(q)}; "
            "document.getElementById('composer').requestSubmit(); })()")
    wait_idle(page)
    return page.js(TURN)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8765")
    ap.add_argument("--out", default="backend/eval/conversation_results.json")
    ap.add_argument("--shots", default="design/reviews/phase-4")
    a = ap.parse_args()
    shots = ROOT / a.shots
    shots.mkdir(parents=True, exist_ok=True)
    proc, ws, profile = launch()
    out = {}
    try:
        page = Page(ws)
        page.viewport(1440, 1000, False)
        ask(page, a.base, "Find a cardiologist who accepts my insurance this week")
        out["composer"] = page.js(STATE)
        out["t1"] = page.js(TURN)
        # Follow-up chip that relies on memory
        page.js(f"[...{LAST}.querySelectorAll('.followups .chip')].find((c) => /Compare these/.test(c.textContent)).click()")
        out["t2_compare_chip"] = wait_idle(page) and page.js(TURN)
        page.js(f"{LAST}.querySelector('.context-note')?.scrollIntoView({{block: 'start', behavior: 'instant'}})")
        page.pump(0.3)
        page.shot(shots / "p4-01-compare-these-doctors.png")
        out["t3_earliest"] = send(page, "Which of them has the earliest appointment?")
        page.js(f"{LAST}.querySelector('.context-note')?.scrollIntoView({{block: 'start', behavior: 'instant'}})")
        page.pump(0.3)
        page.shot(shots / "p4-02-earliest-follow-up.png")
        out["t4_ambiguous"] = send(page, "Is that doctor available on Friday?")
        page.shot(shots / "p4-03-ambiguous-reference.png")
        out["t3b_ordinal"] = send(page, "Tell me more about the first one")
        out["t5_named"] = send(page, "Does Dr. Thomas need a referral?")
        out["t6_emergency"] = send(page, "I have chest pain right now, which of them is closest?")
        page.shot(shots / "p4-04-emergency-in-conversation.png")
        out["t7_after_emergency"] = send(page, "Compare these doctors")
        # New search clears the conversation
        page.js("document.getElementById('new-search').click()")
        page.pump(1.0)
        out["newSearchTurns"] = page.js("document.querySelectorAll('.turn').length")
        out["t8_after_new_search"] = send(page, "Compare these doctors")
        page.shot(shots / "p4-05-after-new-search.png")
        out["console"] = list(page.console)
        # Mobile layout of a contextual answer
        page.viewport(390, 844, True)
        ask(page, a.base, "Find a cardiologist who accepts my insurance this week")
        out["m_followup"] = send(page, "Which of them has the earliest appointment?")
        out["m_overflow"] = page.js("document.documentElement.scrollWidth > window.innerWidth + 1")
        page.js(f"{LAST}.querySelector('.context-note')?.scrollIntoView({{block: 'start', behavior: 'instant'}})")
        page.pump(0.3)
        page.shot(shots / "p4-06-mobile-follow-up.png")
        out["console"] += list(page.console)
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
