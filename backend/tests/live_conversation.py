"""Phase 4 live validation: one 10-turn conversation in the real page against the real server and Groq.

Run (the server log is read for per-turn model calls and graph route; it holds no questions):
  $env:CARECOMPASS_LLM_CALL_LIMIT=22
  .venv\\Scripts\\python backend\\scripts\\serve.py --port 8000 2> backend\\eval\\live_conversation_server.log
  .venv\\Scripts\\python backend\\tests\\live_conversation.py --log backend\\eval\\live_conversation_server.log
"""
import argparse
import json
import re
import shutil
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.tests.browser_check import ROOT, Page, launch  # noqa: E402
from backend.tests.conversation_check import TURN  # noqa: E402
from backend.tests.ux_check import LAST, wait_idle  # noqa: E402

TURNS = [
    ("t01", "Find a cardiologist near me who accepts my insurance and is available this week."),
    ("t02", "Compare these doctors."),
    ("t03", "Which of them has the earliest appointment?"),
    ("t04", "Is that doctor available on Friday?"),
    ("t05", "Is Dr. Vikram Menon available on Friday?"),
    ("t06", "Only show ones within 2 km."),
    ("t07", "Does Dr. Thomas need a referral?"),
    ("t08", "Does my plan cover dental cleaning?"),
    ("t09", "I have chest pain right now, which of them is closest?"),
    ("t10", "Compare these doctors."),          # after New search
]
SHOTS = {"t02": "p4-live-01-contextual-compare", "t04": "p4-live-03-clarification",
         "t05": "p4-live-04-named-friday", "t06": "p4-live-05-distance-refinement",
         "t07": "p4-live-10-named-referral", "t08": "p4-live-11-topic-change",
         "t09": "p4-live-07-emergency", "t10": "p4-live-08-reset-clarification"}

# Records every /api/* call made by the page (status, time, body) before any page script runs.
RECORDER = """(() => { window.__api = []; const f = window.fetch.bind(window);
  window.fetch = async (u, o) => { const t0 = performance.now(); const r = await f(u, o);
    try { const b = await r.clone().json(); window.__api.push({ url: String(u), status: r.status, ms: Math.round(performance.now() - t0), body: b }); }
    catch { window.__api.push({ url: String(u), status: r.status, ms: Math.round(performance.now() - t0), body: null }); }
    return r; }; })()"""


def api_summary(call: dict) -> dict:
    b = call["body"] or {}
    r = b.get("response") or {}
    ent = (r.get("intent") or {}).get("entities") or {}
    g = r.get("grounding") or {}
    sentences = (r.get("summary") or {}).get("sentences") or []
    known = set(g.get("policySourceIds") or []) | set(g.get("parameterSourceIds") or []) | set(g.get("toolSourceIds") or [])
    cited = [i for s in sentences for i in (s.get("sourceIds") or [])]
    return {
        "httpStatus": call["status"], "apiMs": call["ms"], "mode": b.get("mode"), "status": r.get("status"),
        "intent": (r.get("intent") or {}).get("name"),
        "filters": {k: ent.get(k) for k in ("network", "maxDistanceKm", "dateFrom", "dateTo", "earliest") if k in ent},
        "contextNote": (r.get("context") or {}).get("note"), "contextProviderIds": (r.get("context") or {}).get("providerIds"),
        "matches": (g.get("providerGroups") or {}).get("matches"),
        "alternatives": (g.get("providerGroups") or {}).get("alternatives"),
        "evidenceStatus": g.get("evidenceStatus"), "sentences": len(sentences),
        "citationCheck": {"everySentenceCited": all(s.get("sourceIds") for s in sentences),
                          "unknownSourceIds": sorted(set(cited) - known)} if sentences else None,
        "summary": (r.get("summary") or {}).get("text"),
        # The session id itself is never recorded, only whether it was new and its length
        "session": {"new": (b.get("session") or {}).get("new"), "idLength": len((b.get("session") or {}).get("id") or "")},
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--log", required=True)
    ap.add_argument("--out", default="backend/eval/live_conversation_results.json")
    ap.add_argument("--shots", default="design/reviews/phase-4/live")
    ap.add_argument("--only", default="", help="comma-separated turn keys, e.g. t01,t07,t08")
    ap.add_argument("--pause", type=float, default=0, help="seconds between turns (provider rate limits)")
    a = ap.parse_args()
    only = set(filter(None, a.only.split(",")))
    shots = ROOT / a.shots
    shots.mkdir(parents=True, exist_ok=True)
    log = Path(a.log)
    proc, ws, profile = launch()
    out = {"turns": []}
    try:
        page = Page(ws)
        page.viewport(1440, 1000, False)
        page.call("Page.enable")
        page.call("Page.addScriptToEvaluateOnNewDocument", source=RECORDER)
        for key, q in TURNS:
            if only and key not in only:
                continue
            if a.pause and key != "t01":
                time.sleep(a.pause)
            if key == "t10":
                page.js("document.getElementById('new-search').click()")
                page.pump(1.5)
                out["newSearch"] = {"turnsOnPage": page.js("document.querySelectorAll('.turn').length"),
                                    "sessionCalls": page.js("window.__api.filter((c) => c.url.includes('api/session')).length")}
            lines_before = len(log.read_text(encoding="utf-8", errors="replace").splitlines())
            t0 = time.time()
            if key == "t01":                       # first question from the home page's search, as a member would
                n_before = 0
                page.call("Page.navigate", url=f"{a.base}/results.html?q={urllib.parse.quote(q)}")
                page.pump(1.5)
            else:
                n_before = page.js("window.__api.length")
                page.js(f"(() => {{ const i = document.getElementById('composer-input'); i.value = {json.dumps(q)}; "
                        "document.getElementById('composer').requestSubmit(); })()")
                page.pump(0.5)
            wait_idle(page, timeout=90)
            if key == "t01":
                out["composer"] = page.js("({ placeholder: document.getElementById('composer-input').placeholder, note: document.querySelector('.composer__note').textContent })")
                out["sessionStart"] = page.js("window.__api.filter((c) => c.url.includes('api/session')).map((c) => ({ status: c.status, idLength: c.body?.sessionId?.length }))")
            page_s = round(time.time() - t0, 1)
            calls = page.js(f"window.__api.slice({n_before}).filter((c) => c.url.includes('api/answer'))")
            time.sleep(0.3)
            new_lines = [ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines()[lines_before:]
                         if "answer mode=" in ln]
            server = None
            if new_lines:
                m = re.search(r"model_calls=(\d+) total_model_calls=(\d+) ([\d.]+)s(?: session=(\w+) contextual=(\w+) route=(\S+))?",
                              new_lines[-1])
                if m:
                    server = {"modelCalls": int(m[1]), "totalModelCalls": int(m[2]), "serverSeconds": float(m[3]),
                              "session": m[4], "contextual": m[5], "route": m[6]}
            row = {"key": key, "question": q, "pageSeconds": page_s, "server": server,
                   "api": api_summary(calls[-1]) if calls else None, "rendered": page.js(TURN)}
            out["turns"].append(row)
            print(json.dumps({k: row[k] for k in ("key", "server")} | {"mode": (row["api"] or {}).get("mode"),
                  "status": (row["api"] or {}).get("status"), "note": (row["api"] or {}).get("contextNote")},
                  ensure_ascii=False), flush=True)
            if key == "t01":
                # Existing evidence interaction: open the first policy citation
                page.js(f"{LAST}.querySelector('.answer .citation:not(.citation--tool)')?.click()")
                page.pump(0.8)
                out["citationClick"] = page.js("({ open: document.body.dataset.evidence === 'open', highlighted: document.querySelector('#evidence-body .is-highlighted')?.id || null })")
                page.js("document.getElementById('evidence-close')?.click()")
                page.pump(0.4)
            if key in SHOTS:
                page.js(f"{LAST}.scrollIntoView({{block: 'start', behavior: 'instant'}})")
                page.pump(0.3)
                page.shot(shots / f"{SHOTS[key]}.png")
            if key == "t06":
                # The two groups: matching doctors and alternatives that miss a filter
                page.js(f"{LAST}.querySelector('.provider-group:last-of-type')?.scrollIntoView({{block: 'center', behavior: 'instant'}})")
                page.pump(0.3)
                page.shot(shots / "p4-live-06-refinement-groups.png")
        out["console"] = list(page.console)
        # Mobile layout of the same page (no new questions, no model calls)
        page.viewport(390, 844, True)
        page.pump(1.0)
        out["mobileOverflow"] = page.js("document.documentElement.scrollWidth > window.innerWidth + 1")
        page.js(f"[...document.querySelectorAll('.turn')][5]?.scrollIntoView({{block: 'start', behavior: 'instant'}})")
        page.pump(0.4)
        page.shot(shots / "p4-live-09-mobile.png")
        out["console"] += [c for c in page.console if c not in out["console"]]
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        shutil.rmtree(profile, ignore_errors=True)
    (ROOT / a.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
