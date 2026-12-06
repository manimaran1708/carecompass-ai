"""Browser check of the integrated frontend through a running CareCompass server.

Drives headless Chrome over the DevTools protocol (websockets, installed with
uvicorn). For each question it loads results.html?q=…, samples the loading state
while the live request is in flight, then records what the page shows: mode
labels, intent, activity, alerts, the answer with its sentence citations,
provider groups and costs, and the evidence panel. It clicks a citation and
"View tool results", walks the appointment request to the simulated
confirmation (desktop only), collects JavaScript console errors and saves
desktop and mobile screenshots.

Each question is asked once per server process: the mobile pass is answered
from the server's cache, so it makes no extra model calls.

Run:  .venv\\Scripts\\python backend\\tests\\browser_check.py --base http://127.0.0.1:8000 \
          --out backend/eval/browser_live_results.json --shots design/reviews/stage-3.4 --prefix live \
          "question 1" "question 2" …
"""
from __future__ import annotations

import argparse
import base64
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[2]
CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
          r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]
PORT = 9333


class Page:
    def __init__(self, ws_url: str):
        self._conn = connect(ws_url, max_size=50_000_000, open_timeout=20)
        self.ws = self._conn.__enter__()
        self.seq = 0
        self.console: list[dict] = []
        for m in ("Runtime.enable", "Log.enable", "Page.enable"):
            self.call(m)

    def _event(self, msg: dict) -> None:
        m, p = msg.get("method"), msg.get("params", {})
        if m == "Runtime.consoleAPICalled" and p.get("type") in ("error", "warning", "assert"):
            text = " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))
            self.console.append({"level": p["type"], "text": text[:300]})
        elif m == "Runtime.exceptionThrown":
            d = p.get("exceptionDetails", {})
            self.console.append({"level": "exception", "text": (d.get("exception", {}).get("description") or d.get("text", ""))[:300]})
        elif m == "Log.entryAdded" and p.get("entry", {}).get("level") in ("error", "warning"):
            e = p["entry"]
            self.console.append({"level": e["level"], "text": f"{e.get('source')}: {e.get('text', '')[:300]}"})

    def call(self, method: str, **params):
        self.seq += 1
        i = self.seq
        self.ws.send(json.dumps({"id": i, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv(timeout=120))
            if msg.get("id") == i:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            self._event(msg)

    def js(self, expr: str):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description", "js error"))
        return r["result"].get("value")

    def pump(self, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end:
            try:
                self._event(json.loads(self.ws.recv(timeout=max(0.01, end - time.time()))))
            except TimeoutError:
                break

    def viewport(self, w: int, h: int, mobile: bool) -> None:
        self.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=mobile)

    def shot(self, path: Path) -> None:
        data = self.call("Page.captureScreenshot", format="png")["data"]
        path.write_bytes(base64.b64decode(data))


# What the page shows for the latest turn (read with DOM APIs only)
READ = r"""(() => {
  const t = [...document.querySelectorAll('.turn')].pop();
  if (!t) return null;
  const q = (sel, root = t) => [...root.querySelectorAll(sel)];
  const txt = (el) => el ? el.textContent.replace(/\s+/g, ' ').trim() : null;
  const answer = t.querySelector('.answer__text');
  const sentences = [];
  if (answer) {
    let cur = '';
    for (const n of answer.childNodes) {
      if (n.nodeType === 3) cur += n.textContent;
      else if (n.classList?.contains('citation-list')) {
        sentences.push({ text: cur.trim(), citations: q('.citation', n).map((c) => c.classList.contains('citation--tool') ? 'tool:' + c.dataset.source.split('@')[0] : c.textContent.trim()) });
        cur = '';
      }
    }
    if (cur.trim()) sentences.push({ text: cur.trim(), citations: [] });
  }
  return {
    modeTags: q('.sim-tag').map(txt),
    intent: txt(t.querySelector('.intent-chip strong')),
    progress: txt(t.querySelector('.activity__progress')),
    steps: q('.activity__item').map((li) => ({ label: txt(li.querySelector('.agent-status__label')), state: li.dataset.state || 'pending' })),
    stepsHidden: !!t.querySelector('.activity__list')?.hidden,
    busy: t.querySelector('.response__body')?.getAttribute('aria-busy') === 'true',
    skeleton: !!t.querySelector('.skeleton'),
    alerts: q('.alert').map((a) => ({ kind: [...a.classList].find((c) => c.startsWith('alert--'))?.slice(7), title: txt(a.querySelector('.alert__title')), text: txt(a.querySelector('.alert__title + p')) })),
    answer: txt(answer), sentences,
    benefits: q('.benefit-card').map((b) => ({ label: txt(b.querySelector('.benefit-card__label')), value: txt(b.querySelector('.benefit-card__value')), detail: txt(b.querySelector('.benefit-card__detail')) })),
    rangeNote: txt(t.querySelector('.range-note')), sortNote: txt(t.querySelector('.sort-note')),
    groups: q('.provider-group').map((g) => ({ title: txt(g.querySelector('.provider-group__title'))?.replace(/\s*\d+$/, ''), note: txt(g.querySelector('.provider-group__note')),
      doctors: q('.provider-card', g).map((c) => ({ name: txt(c.querySelector('.provider-card__name')), network: txt(c.querySelector('.badge')), cost: txt(c.querySelector('.pc-fact dd')), costLabel: txt(c.querySelector('.pc-fact dt')), opening: txt(c.querySelector('.opening__when')), openingLabel: txt(c.querySelector('.opening__label')) })) })),
    ungroupedDoctors: t.querySelector('.provider-group') ? [] : q('.provider-card').map((c) => ({ name: txt(c.querySelector('.provider-card__name')), network: txt(c.querySelector('.badge')), cost: txt(c.querySelector('.pc-fact dd')) })),
    toolSource: txt(t.querySelector('.tool-source')),
    followUps: q('.followups .chip').map(txt),
    composerNote: txt(document.querySelector('.composer__note')),
    headerBadge: txt(document.querySelector('.app-header__proto')),
    apiCalls: performance.getEntriesByType('resource').filter((e) => e.name.endsWith('/api/answer')).map((e) => Math.round(e.duration)),
  };
})()"""

CLICK_CITATION = r"""(() => {
  const t = [...document.querySelectorAll('.turn')].pop();
  const c = t.querySelector('.answer .citation:not(.citation--tool)') || t.querySelector('.benefit-card .citation');
  if (!c) return { clicked: false };
  const number = c.textContent.trim(), source = c.dataset.source;
  c.click();
  const hl = document.querySelector('#evidence-body .is-highlighted');
  return { clicked: true, number, source, panelOpen: document.body.dataset.evidence === 'open',
    highlighted: hl?.id, highlightedTitle: hl?.querySelector('.ev-item__title')?.textContent.replace(/\s+/g, ' ').trim(),
    highlightedNumber: hl?.querySelector('.citation')?.textContent.trim() };
})()"""

CLICK_TOOLS = r"""(() => {
  document.getElementById('evidence-close')?.click();
  const t = [...document.querySelectorAll('.turn')].pop();
  const b = t.querySelector('.tool-source .link-btn');
  if (!b) return { clicked: false };
  b.click();
  const hl = document.querySelector('#evidence-body .is-highlighted');
  const tag = document.querySelector('#ev-tools .sim-tag')?.textContent;
  const items = [...document.querySelectorAll('#evidence-body .ev-item--tool')].map((i) => i.id);
  return { clicked: true, panelOpen: document.body.dataset.evidence === 'open', highlighted: hl?.id, toolTag: tag, toolItems: items,
    excerptStart: hl?.querySelector('.ev-item__quote')?.textContent.slice(0, 160) };
})()"""

CLICK_TOOL_CHIP = r"""(() => {
  document.getElementById('evidence-close')?.click();
  const t = [...document.querySelectorAll('.turn')].pop();
  const c = t.querySelector('.answer .citation--tool');
  if (!c) return { clicked: false };
  const source = c.dataset.source, label = c.getAttribute('aria-label');
  c.click();
  const hl = document.querySelector('#evidence-body .is-highlighted');
  return { clicked: true, source, label, panelOpen: document.body.dataset.evidence === 'open', highlighted: hl?.id,
    highlightedTitle: hl?.querySelector('.ev-item__title')?.textContent.trim() };
})()"""

OON_COST = r"""(async () => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  document.getElementById('evidence-close')?.click();
  const t = [...document.querySelectorAll('.turn')].pop();
  const card = [...t.querySelectorAll('.provider-card')].find((c) => /out of network/i.test(c.querySelector('.badge')?.textContent || ''));
  const btn = card?.querySelector('[data-book]');
  if (!btn) return { opened: false };
  btn.click(); await wait(300);
  const d = document.getElementById('appt-drawer');
  const rows = [...d.querySelectorAll('.cost-how .kv__row')].map((r) => r.textContent.replace(/\s+/g, ' ').trim());
  const out = { opened: d.open, doctor: document.getElementById('drawer-title')?.textContent.replace(/\s+/g, ' ').trim(),
    cost: d.querySelector('.cost-val')?.textContent.replace(/\s+/g, ' ').trim(), howEstimated: rows,
    note: d.querySelector('.cost-how__note')?.textContent.trim() };
  document.getElementById('drawer-close')?.click(); await wait(200);
  if (d.open) d.close();
  return out;
})()"""

DRAWER = r"""(async () => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  document.getElementById('evidence-close')?.click();
  const t = [...document.querySelectorAll('.turn')].pop();
  const btn = t.querySelector('[data-book]:not([aria-disabled="true"])');
  if (!btn) return { opened: false };
  btn.click(); await wait(300);
  const out = { opened: document.getElementById('appt-drawer').open, doctor: document.getElementById('drawer-title')?.textContent.replace(/\s+/g, ' ').trim() };
  const time = document.querySelector('input[name="drawer-time"]');
  if (!time) return { ...out, timeChosen: false };
  time.click(); await wait(200);
  out.reviewEnabled = !document.getElementById('drawer-review').disabled;
  out.sources = [...document.querySelectorAll('.src__title')].map((s) => s.textContent.replace(/\s+/g, ' ').trim());
  out.howEstimated = [...document.querySelectorAll('.cost-how .kv__row')].map((r) => r.textContent.replace(/\s+/g, ' ').trim());
  document.getElementById('drawer-review').click(); await wait(200);
  out.reviewText = document.querySelector('.review__desc')?.textContent.trim();
  document.getElementById('drawer-confirm').click(); await wait(1200);
  out.doneTitle = document.getElementById('done-title')?.textContent.trim();
  out.doneText = document.querySelector('.review--done .review__desc')?.textContent.trim();
  out.threadRecord = t.querySelector('.booking-result')?.textContent.replace(/\s+/g, ' ').trim();
  document.querySelector('#appt-drawer .drawer__foot .btn')?.click(); await wait(200);
  out.closed = !document.getElementById('appt-drawer').open;
  return out;
})()"""


def launch() -> tuple[subprocess.Popen, str, str]:
    exe = next((c for c in CHROME if Path(c).exists()), None) or shutil.which("chrome")
    profile = tempfile.mkdtemp(prefix="cc-chrome-")
    proc = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={profile}",
                             "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--hide-scrollbars",
                             "--remote-allow-origins=*", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=1))
            page = next(t for t in targets if t["type"] == "page")
            return proc, page["webSocketDebuggerUrl"], profile
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("Chrome did not start")


def ask(page: Page, base: str, question: str, timeout: float = 90) -> dict:
    url = f"{base}/results.html?q={urllib.parse.quote(question)}"
    page.console.clear()
    t0 = time.time()
    page.call("Page.navigate", url=url)
    loading = []
    state = None
    while time.time() - t0 < timeout:
        page.pump(0.25)
        state = page.js(READ)
        if state and len(loading) < 4 and state["busy"]:
            loading.append({k: state[k] for k in ("modeTags", "intent", "progress", "stepsHidden", "skeleton", "steps")}
                           | {"atSeconds": round(time.time() - t0, 2)})
        if state and not state["busy"]:
            break
    page.pump(0.5)
    state = page.js(READ)
    return {"question": question, "pageSeconds": round(time.time() - t0, 1), "loadingSamples": loading,
            "rendered": state}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--out", required=True)
    ap.add_argument("--shots", required=True)
    ap.add_argument("--prefix", default="live")
    ap.add_argument("--no-drawer", action="store_true")
    ap.add_argument("questions", nargs="+")
    a = ap.parse_args()
    shots = ROOT / a.shots
    shots.mkdir(parents=True, exist_ok=True)
    proc, ws, profile = launch()
    results = []
    try:
        page = Page(ws)
        for i, q in enumerate(a.questions, 1):
            page.viewport(1440, 1000, False)
            r = ask(page, a.base, q)
            page.shot(shots / f"{a.prefix}-{i}-desktop.png")
            r["citationClick"] = page.js(CLICK_CITATION)
            page.pump(0.6)
            if r["citationClick"].get("clicked"):
                page.shot(shots / f"{a.prefix}-{i}-desktop-evidence.png")
            r["toolChipClick"] = page.js(CLICK_TOOL_CHIP)
            page.pump(0.4)
            r["toolClick"] = page.js(CLICK_TOOLS)
            page.pump(0.4)
            r["outOfNetworkCost"] = page.js(OON_COST)
            page.pump(0.4)
            if not a.no_drawer:
                r["appointment"] = page.js(DRAWER)
            r["consoleDesktop"] = list(page.console)
            # Mobile: ask again only when the server cached the answer (Live / Safety: no
            # model call). Other modes aren't cached, so re-asking would spend model calls:
            # resize the page that's already showing the answer instead.
            page.viewport(390, 844, True)
            tags = (r["rendered"] or {}).get("modeTags") or []
            if tags and tags[0] in ("Live", "Safety"):
                m = ask(page, a.base, q)
            else:
                page.js("document.querySelector('.thread-turn:last-child, main')?.scrollIntoView()")
                page.pump(0.8)
                m = {"rendered": page.js(READ)}
            page.shot(shots / f"{a.prefix}-{i}-mobile.png")
            r["mobile"] = {"modeTags": (m["rendered"] or {}).get("modeTags"),
                           "sameAnswer": (m["rendered"] or {}).get("answer") == (r["rendered"] or {}).get("answer"),
                           "horizontalOverflow": page.js("document.documentElement.scrollWidth > window.innerWidth + 1"),
                           "console": list(page.console)}
            results.append(r)
            print(f"[{i}] {q}\n    mode tags {r['rendered']['modeTags']} | page {r['pageSeconds']}s | api ms {r['rendered']['apiCalls']}")
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        shutil.rmtree(profile, ignore_errors=True)
    out = ROOT / a.out
    out.write_text(json.dumps({"base": a.base, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", out.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
