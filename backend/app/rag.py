"""Policy-document retrieval for CareCompass AI.

PDF → text blocks (PyMuPDF, header/footer removed) → one chunk per section
(split further only when long) → ONNX all-MiniLM-L6-v2 embeddings (ChromaDB's
built-in model, no PyTorch) → persistent ChromaDB collection (cosine distance).

Kept independent of FastAPI and Groq so Phase 4 (LangGraph) can call
`retrieve()` as a tool.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
KB = ROOT / "backend" / "kb"
PDF_DIR = KB / "pdf"
CHROMA_DIR = ROOT / "backend" / ".chroma"
COLLECTION = "carecompass_policies"

# Chunking configuration
MAX_CHARS = 900        # sections longer than this are split on paragraph boundaries
OVERLAP_PARAGRAPHS = 1  # paragraphs repeated between consecutive pieces of a split section
BODY_TOP, BODY_BOTTOM_MARGIN = 50, 45  # points; text outside this band is header/footer
# Retrieval configuration
DEFAULT_K = 5         # passages passed to generation
MIN_RELEVANCE = 0.35   # 1 − cosine distance; below this a passage is treated as not relevant

# PDF fonts often map several characters to one glyph, so extraction can return a
# look-alike code point (hyphen → U+2010, "(" → U+FD3E). Normalise before indexing
# so excerpts and citation checks compare like with like.
_LOOKALIKES = str.maketrans({"‐": "-", "‑": "-", "­": "-", "﴾": "(", "﴿": ")",
                             " ": " ", "ꞏ": "·", "∙": "·"})


def normalize_text(s: str) -> str:
    return re.sub(r"\s+", " ", s.translate(_LOOKALIKES)).strip()


HEADING = re.compile(r"^(?:(\d+(?:\.\d+)?)\.?\s+|(Table \d+)\s+—\s+)(.+)$")


@dataclass
class Chunk:
    id: str
    text: str          # passage text as it appears in the PDF (used for excerpts and citation checks)
    metadata: dict

    @property
    def embed_text(self) -> str:
        """Text sent to the embedding model: document title and section heading give the passage context."""
        m = self.metadata
        return f"{m['title']} — {m['section_label']}\n{self.text}"


def _manifest() -> list[dict]:
    return json.loads((KB / "manifest.json").read_text(encoding="utf-8"))["documents"]


def _page_blocks(page: pymupdf.Page) -> list[tuple[str, bool]]:
    """Body text blocks in reading order as (text, is_heading)."""
    out = []
    data = page.get_text("dict", sort=True)
    for b in data["blocks"]:
        if b.get("type") != 0:
            continue
        y0, y1 = b["bbox"][1], b["bbox"][3]
        if y0 < BODY_TOP or y1 > page.rect.height - BODY_BOTTOM_MARGIN:
            continue
        spans = [s for line in b["lines"] for s in line["spans"] if s["text"].strip()]
        if not spans:
            continue
        text = " ".join(" ".join(s["text"] for s in line["spans"]).strip() for line in b["lines"]).strip()
        text = normalize_text(text)
        is_heading = all(("Bold" in s["font"] or "segoeuib" in s["font"].lower() or s["flags"] & 16) for s in spans) \
            and spans[0]["size"] >= 14
        out.append((text, is_heading))
    return out


def _split(paragraphs: list[str]) -> list[str]:
    pieces, cur = [], []
    for para in paragraphs:
        if cur and len("\n".join(cur + [para])) > MAX_CHARS:
            pieces.append("\n".join(cur))
            cur = cur[-OVERLAP_PARAGRAPHS:] if OVERLAP_PARAGRAPHS else []
        cur.append(para)
    if cur:
        pieces.append("\n".join(cur))
    return pieces


def extract_chunks() -> list[Chunk]:
    chunks: list[Chunk] = []
    for doc in _manifest():
        path = PDF_DIR / doc["file"]
        with pymupdf.open(path) as pdf:
            for pno, page in enumerate(pdf, start=1):
                blocks = _page_blocks(page)
                if not blocks:
                    continue
                heading = blocks[0][0] if blocks[0][1] else ""
                # Front matter (cover, contents) is not policy text
                if pno == 1 or heading.lower() == "contents":
                    continue
                m = HEADING.match(heading)
                section = (m.group(1) or m.group(2)) if m else ""
                section_title = m.group(3) if m else heading
                body = [t for t, is_h in blocks[1:]]
                for i, piece in enumerate(_split(body)):
                    chunks.append(Chunk(
                        id=f"{doc['id']}:p{pno}:c{i}",
                        text=piece,
                        metadata={
                            "document_id": doc["id"], "title": doc["title"], "file": doc["file"],
                            "page": pno, "section": section, "section_title": section_title,
                            "section_label": heading, "doc_description": doc.get("description", ""), "effective_date": doc["effectiveDate"],
                            "chunk_index": i, "chars": len(piece), "fictional": True,
                        },
                    ))
    return chunks


def _client():
    import chromadb
    from chromadb.config import Settings
    return chromadb.PersistentClient(path=str(CHROMA_DIR), settings=Settings(anonymized_telemetry=False))


def _embedding_function():
    from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2
    return ONNXMiniLM_L6_V2()


def ingest() -> list[Chunk]:
    """(Re)build the collection from the PDFs. Idempotent."""
    chunks = extract_chunks()
    client = _client()
    try:
        client.delete_collection(COLLECTION)
    except Exception:
        pass
    col = client.create_collection(COLLECTION, embedding_function=_embedding_function(),
                                   metadata={"hnsw:space": "cosine", "embedding_model": "all-MiniLM-L6-v2 (ONNX)"})
    col.add(ids=[c.id for c in chunks], documents=[c.embed_text for c in chunks],
            metadatas=[{**c.metadata, "text": c.text} for c in chunks])
    return chunks


def retrieve(query: str, k: int = DEFAULT_K, document_ids: list[str] | None = None,
             min_relevance: float = MIN_RELEVANCE) -> list[dict]:
    """Top-k passages for a query, most similar first. `score` is the semantic
    similarity (1 − cosine distance) and `relevant` says whether it clears the
    relevance threshold; callers must treat non-relevant hits as missing evidence."""
    col = _client().get_collection(COLLECTION, embedding_function=_embedding_function())
    where = {"document_id": {"$in": document_ids}} if document_ids else None
    res = col.query(query_texts=[query], n_results=k, where=where)
    hits = []
    for cid, dist, meta in zip(res["ids"][0], res["distances"][0], res["metadatas"][0]):
        score = round(1 - dist, 4)
        hits.append({"id": cid, "score": score, "relevant": score >= min_relevance,
                     "text": meta["text"], **{k2: v for k2, v in meta.items() if k2 != "text"}})
    return hits
