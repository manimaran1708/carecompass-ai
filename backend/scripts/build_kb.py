"""Render the fictional knowledge-base sources (backend/kb/source/*.md) to PDFs.

Each "<!-- page -->" marker starts a new PDF page, so the page numbers cited in
the frontend (for example Referral Guidelines section 2.1, page 8) are the
physical PDF page numbers. Every page carries a "fictional, demonstration only"
footer.

Run:  .venv\\Scripts\\python backend\\scripts\\build_kb.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
KB = ROOT / "backend" / "kb"
SRC, OUT = KB / "source", KB / "pdf"
FONT_DIR = Path("C:/Windows/Fonts")
REGULAR, BOLD = FONT_DIR / "segoeui.ttf", FONT_DIR / "segoeuib.ttf"

W, H, M = 595, 842, 64          # A4 portrait, margin
HEADER_Y, FOOTER_Y = 36, H - 30  # header / footer baselines (outside the body area)
INK, MUTED, BRAND = (0.09, 0.11, 0.16), (0.36, 0.40, 0.47), (0.0, 0.37, 0.72)
FOOTER = "FICTIONAL — for demonstration only. Not a real insurer, plan, policy or price."


def _manifest() -> list[dict]:
    return json.loads((KB / "manifest.json").read_text(encoding="utf-8"))["documents"]


def _blocks(page_src: str):
    """Yield (kind, text) for the markdown subset used by the sources."""
    para: list[str] = []
    for line in page_src.strip().splitlines() + [""]:
        s = line.strip()
        if not s:
            if para:
                yield "p", " ".join(para)
                para = []
            continue
        if s.startswith("# "):
            yield "h1", s[2:]
        elif s.startswith("## "):
            yield "h2", s[3:]
        elif s.startswith("- ") or re.match(r"^\d+\. ", s):
            if para:
                yield "p", " ".join(para)
                para = []
            yield "li", s
        else:
            para.append(s)


STYLE = {  # kind: (font, size, colour, space after)
    "h1": ("bold", 24, BRAND, 14),
    "h2": ("bold", 15, INK, 10),
    "p": ("reg", 11, INK, 10),
    "li": ("reg", 11, INK, 6),
}


def render(doc_meta: dict) -> Path:
    src = (SRC / doc_meta["source"]).read_text(encoding="utf-8")
    pages = [p for p in src.split("<!-- page -->")]
    pdf = pymupdf.open()
    total = len(pages)
    for n, page_src in enumerate(pages, start=1):
        page = pdf.new_page(width=W, height=H)
        page.insert_font(fontname="reg", fontfile=str(REGULAR))
        page.insert_font(fontname="bold", fontfile=str(BOLD))
        # header and footer (stripped again at ingestion time)
        page.insert_text((M, HEADER_Y), f"{doc_meta['title']} · CareCompass Silver PPO (fictional)",
                         fontname="reg", fontsize=8.5, color=MUTED)
        page.insert_text((M, FOOTER_Y), f"{FOOTER}  {doc_meta['id']} · Page {n} of {total}",
                         fontname="reg", fontsize=8, color=MUTED)
        y = M + 8
        for kind, text in _blocks(page_src):
            font, size, colour, after = STYLE[kind]
            indent = 14 if kind == "li" else 0
            if kind == "li" and text.startswith("- "):
                text = "•  " + text[2:]
            rect = pymupdf.Rect(M + indent, y, W - M, H - M)
            spare = page.insert_textbox(rect, text, fontname=font, fontsize=size, color=colour,
                                        lineheight=1.35)
            if spare < 0:
                raise ValueError(f"{doc_meta['id']} page {n}: text overflows the page")
            y += (rect.height - spare) + after
    pdf.set_metadata({
        "title": doc_meta["title"],
        "author": "CareCompass AI portfolio prototype (fictional)",
        "subject": f"{doc_meta['id']} · fictional demonstration document",
        "keywords": f"{doc_meta['id']}; fictional; demonstration only",
        "creationDate": "D:20260101000000+05'30'",
        "modDate": "D:20260101000000+05'30'",
    })
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / doc_meta["file"]
    pdf.save(out, garbage=4, deflate=True)
    return out


def main() -> None:
    for font in (REGULAR, BOLD):
        if not pymupdf.Font(fontfile=str(font)).has_glyph(0x20B9):
            raise SystemExit(f"{font.name} has no ₹ glyph")
    for meta in _manifest():
        out = render(meta)
        with pymupdf.open(out) as d:
            print(f"{meta['id']:<14} {out.name:<38} {d.page_count:>2} pages")


if __name__ == "__main__":
    main()
