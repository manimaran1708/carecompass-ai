"""Build the static portfolio site for GitHub Pages into dist/github-pages/ (no server, no AI calls).

Run:  .venv\\Scripts\\python tools\\build_pages.py

- Copies only the public front-end files (the same allowlist the live server uses). Nothing
  else in the project (backend, .env, tests, evaluation files, documents) is included.
- Marks the build as a static demonstration: the page then makes no API requests, labels every
  answer "Simulated", answers each question on its own and shows no offline notices.
- Rewords conversation-memory phrases ("Ask a follow-up", "Compare these doctors") in the copies.
  The source files used by the live application are not changed.
- All paths stay relative, so the site works under a repository subpath (/<repo>/).
Every rewrite must match exactly once, so a change to the source pages fails the build loudly.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "github-pages"

# Keep in step with PUBLIC_FILES in backend/app/server.py (checked by check_allowlist()).
FILES = [
    "index.html", "results.html",
    "styles/tokens.css", "styles/base.css", "styles/components.css", "styles/header-float.css",
    "styles/home.css", "styles/results.css",
    "scripts/home.js", "scripts/results.js", "scripts/header-float.js", "scripts/header-notes.js",
    "assets/images/hero/medical-hero.png",
    "data/mock-rag-response.json",
]

MARKER = ('  <meta name="carecompass-build" content="static-demo">\n'
          # No favicon file exists; an empty inline icon stops the browser requesting /favicon.ico
          # from the site root (outside the repository subpath), which would log a 404.
          '  <link rel="icon" href="data:,">\n')

REWRITES = {
    "results.html": [
        ('<head>\n  <meta charset="utf-8">\n', '<head>\n  <meta charset="utf-8">\n' + MARKER),
        ('<label class="visually-hidden" for="composer-input">Ask a follow-up question</label>',
         '<label class="visually-hidden" for="composer-input">Ask a question</label>'),
        ('placeholder="Ask a follow-up or start a new search"',
         'placeholder="Ask about cardiologists, coverage or appointments"'),
        ('<p class="composer__note">Simulated responses from fictional data. Always confirm coverage with your plan.</p>',
         '<p class="composer__note">Simulated responses from fictional data. Each question is answered on its own. '
         'In a medical emergency, call 112. Always confirm coverage with your plan.</p>'),
        ('<script src="scripts/results.js" defer></script>',
         '<script src="scripts/static-safety.js" defer></script>\n<script src="scripts/results.js" defer></script>'),
        ('<p class="sim-controls__note">Responses come from a local JSON file. No AI model or backend is connected.</p>',
         '<p class="sim-controls__note">This published demo uses prepared, simulated responses from a local JSON file. '
         'No AI model or backend is connected.</p>'),
    ],
    "index.html": [
        ('<head>\n  <meta charset="utf-8">\n', '<head>\n  <meta charset="utf-8">\n' + MARKER),
        ("<span>Ask a follow-up…</span>", "<span>Ask a question…</span>"),
        # Emergency notice under the home search, styled like the results page's composer note
        # A near-white backing keeps the small text legible on every part of the hero gradient
        ("</head>", '  <style>.static-emergency-note { display: inline-block; margin-top: var(--space-2); '
                    'padding: 0.25rem 0.625rem; border-radius: var(--radius-md); background: rgb(255 255 255 / 0.94); '
                    'font-size: var(--text-label); color: var(--color-text-secondary-strong); }</style>\n</head>'),
    ],
}
HERO_FORM_END = '          </form>\n\n          <ul class="hero__actions"'
HERO_NOTE = ('          </form>\n          <p class="static-emergency-note">Simulated demo with fictional data. '
             "In a medical emergency, call 112. This demo can't assess symptoms.</p>\n\n          <ul class=\"hero__actions\"")

# Follow-up chips in the demonstration data that read as conversation memory
FOLLOW_UP_LABELS = {
    "Compare these doctors": "Compare cardiologists",
    "Show earlier appointments": "Find the earliest cardiology appointment",
}


def safety_rules() -> dict:
    """The server's emergency rules and response, for scripts/static-safety.js (same patterns, same wording)."""
    sys.path.insert(0, str(ROOT))
    from backend.app import pipeline, safety   # noqa: PLC0415
    resp = pipeline.emergency_response("", safety.check("I have chest pain right now"))["response"]
    for k in ("responseId", "query"):
        resp.pop(k, None)
    resp["intent"]["entities"] = {}
    return {"patterns": {"symptom": safety.SYMPTOM.pattern, "negation": safety.NEGATION.pattern,
                         "informational": safety.INFORMATIONAL.pattern, "reporting": safety.REPORTING.pattern,
                         "now": safety.NOW.pattern, "past": safety.PAST.pattern,
                         # the one rule written inline in safety.check()
                         "iHaveNow": r"\bi (?:have|am having|'m having)\b.*\b(?:now|right now)\b"},
            "response": resp}


def check_allowlist() -> None:
    text = (ROOT / "backend" / "app" / "server.py").read_text(encoding="utf-8")
    missing = [f for f in FILES if f'"{f}"' not in text]
    if missing:
        sys.exit(f"build_pages: not in the server's PUBLIC_FILES: {missing}")


def rewrite(name: str, text: str) -> str:
    text = text.replace("\r\n", "\n")
    for old, new in REWRITES.get(name, []):
        n = text.count(old)
        if n != 1:
            sys.exit(f"build_pages: expected 1 match in {name}, found {n}: {old[:60]!r}")
        text = text.replace(old, new)
    return text


def build() -> list[str]:
    check_allowlist()
    if OUT.exists():
        shutil.rmtree(OUT)
    written = []
    for rel in FILES:
        src, dst = ROOT / rel, OUT / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if rel.endswith(".html"):
            text = rewrite(rel, src.read_text(encoding="utf-8"))
            if rel == "index.html":
                if text.count(HERO_FORM_END) != 1:
                    sys.exit("build_pages: hero search form end not found exactly once in index.html")
                text = text.replace(HERO_FORM_END, HERO_NOTE)
            dst.write_text(text, encoding="utf-8", newline="\n")
        elif rel == "data/mock-rag-response.json":
            data = json.loads(src.read_text(encoding="utf-8"))
            for resp in data["responses"].values():
                for f in resp.get("followUps") or []:
                    f["label"] = FOLLOW_UP_LABELS.get(f["label"], f["label"])
            dst.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        else:
            shutil.copyfile(src, dst)
        written.append(rel)
    # Build-only file: the static emergency check, filled with the server's rules
    placeholder = "/*__CARECOMPASS_SAFETY_RULES__*/null"
    src = (ROOT / "scripts" / "static-safety.js").read_text(encoding="utf-8").replace("\r\n", "\n")
    if src.count(placeholder) != 1:
        sys.exit("build_pages: rules placeholder not found in scripts/static-safety.js")
    rules = json.dumps(safety_rules(), ensure_ascii=False).replace("</", "<\\/")
    (OUT / "scripts" / "static-safety.js").write_text(src.replace(placeholder, rules), encoding="utf-8", newline="\n")
    written.append("scripts/static-safety.js")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")   # serve files as-is (no Jekyll processing)
    written.append(".nojekyll")
    return written


if __name__ == "__main__":
    files = build()
    print(f"Built {len(files)} files into {OUT.relative_to(ROOT)}")
