"""Index the knowledge-base PDFs into ChromaDB and print the chunk table.

Run:  .venv\\Scripts\\python backend\\scripts\\ingest.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.app import rag  # noqa: E402


def main() -> None:
    chunks = rag.ingest()
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"Indexed {len(chunks)} chunks into '{rag.COLLECTION}' at {rag.CHROMA_DIR.relative_to(rag.ROOT)}")
    for c in chunks:
        m = c.metadata
        print(f"  {c.id:<20} p{m['page']:<3} {m['section_label'][:48]:<48} {m['chars']:>4} chars")


if __name__ == "__main__":
    main()
