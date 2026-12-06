# CareCompass AI: project status

Last updated: 6 December 2026

| Phase | State |
|---|---|
| 1–2. Frontend prototype (Screens 01–02) | Approved, committed (`c055771`) |
| Figma synchronization and prototype | Done; see [design/FIGMA_SYNC_STATUS.md](design/FIGMA_SYNC_STATUS.md) |
| **3.1 Environment and synthetic knowledge base** | **Done** |
| **3.2 Document ingestion and retrieval** | **Done** |
| 3.3 Structured lookup and grounded generation (Groq) | Waiting for approval |
| 3.4 FastAPI and frontend integration | Waiting for approval |
| 3.5 Full testing | Not started |
| 4. LangGraph orchestration | Not started |

## Architecture (planned live flow)

```
query → intent and filter extraction → semantic retrieval (ChromaDB)   ← done (3.2)
      → structured provider and availability lookup (data/*.json)      ← data ready (3.1)
      → deterministic cost calculation (policy-parameters.json)        ← parameters ready (3.1)
      → grounded generation (Groq) → citation validation
      → existing frontend response contract (results.js)
```

- Facts about providers, availability and fees come only from `data/*.json`.
- Policy rules come only from retrieved PDF passages.
- Displayed costs are calculated in code, never by the LLM.
- `data/mock-rag-response.json` stays unchanged as the offline demonstration fallback.

## Environment

- `.venv`: a dedicated Python 3.11.9 environment, created with `py -3.11` after clearing another project's active virtual environment.
- Installed packages (pinned in `requirements.txt`): fastapi, uvicorn, pymupdf, chromadb, groq, python-dotenv.
- MiniLM runs through ChromaDB's ONNX `all-MiniLM-L6-v2` model. PyTorch is not installed.
- `.env.example` has an empty `GROQ_API_KEY` and a `GROQ_MODEL` entry. `.env` is git-ignored. No key has been created, read or used.
- `backend/.chroma/` (the generated index, about 1.6 MB) is git-ignored.

## Knowledge base (fictional)

Every page is marked as fictional and for demonstration only.

| Document | ID | Pages | Cited passage |
|---|---|---|---|
| Member Benefits Guide | DOC-MBG-2026 | 13 | §4.2 Specialist consultations, **page 12** |
| Copayment Schedule | DOC-CPS-2026 | 5 | Table 2, Outpatient specialist visits, **page 4** |
| Referral Guidelines | DOC-RG-2026 | 10 | §2.1 When a referral is required, **page 8** |
| Appointment Request Procedures (new) | DOC-APR-2026 | 6 | Requests aren't bookings; selecting a time doesn't hold it |

- **Sources and PDFs:** the sources are in `backend/kb/source/*.md`. `backend/scripts/build_kb.py` renders them to PDFs with PyMuPDF, putting one section on each page so cited page numbers are physical PDF pages.
- **Quoted passages:** the existing quoted passages appear word for word on their cited pages, and a test checks this.
- **Deductible:** no amount is introduced. The schedule states that estimates assume the deductible has been met, which matches the existing ₹4,500 × 40% = ₹1,800 estimate.

## Structured data

All of it is generated from the existing records by `backend/scripts/make_structured_data.py`.

- `data/providers.json`: directory facts for the existing three doctors, plus the listed fee from the directory tool result. Costs are not stored.
- `data/availability.json`: open times as of 7 Dec 2026, 8:00 am IST, for the 7–11 Dec window. It states that showing a time doesn't hold it.
- `data/member.json`: the fictional member and plan.
- `data/policy-parameters.json`: the ₹500 copay, 40% coinsurance, the deductible-met assumption, the cardiology referral rule and 90-day referral validity. Each comes with a verbatim quote and page reference that a test checks against the PDF.

## Ingestion and retrieval (`backend/app/rag.py`)

- **Extraction:**
  - PyMuPDF reads the text blocks and drops the header and footer bands, plus the cover and contents pages.
  - The extracted text is normalised, because PDF fonts map some glyphs back to look-alike characters (U+2010 for a hyphen, U+FD3E for "(").
- **Chunking:**
  - Each section is one chunk. A section is split on paragraph boundaries only if it exceeds 900 characters, with a 1-paragraph overlap. None does today.
  - That gives 28 chunks of 153 to 512 characters each.
  - The text sent for embedding is "document title — section heading" followed by the passage.
- **Metadata on each chunk:**
  - document ID, title, file, page and section number
  - section title, effective date, chunk index and a fictional flag
- **Index:** a persistent ChromaDB collection `carecompass_policies` using cosine distance, with telemetry turned off.
- **Retrieval:**
  - It returns the top 5 passages, the number planned for generation.
  - Relevance is 1 minus the cosine distance. A passage counts as evidence only if it scores 0.35 or higher.

### Test results (16 tests, all passing)

`python -m unittest backend.tests.test_kb backend.tests.test_retrieval -v`

- **Stage 3.1 (10 tests):**
  - 4 PDFs exist, and every page carries the fictional marker and the right page number.
  - Existing citations appear verbatim on their pages, and ₹ is extracted correctly.
  - Policy parameters quote their pages, and no new document says a slot is held.
  - Providers and availability match the mock data.
  - The cost calculation reproduces ₹500 and ₹1,800.
- **Stage 3.2 (6 tests)**, on 13 paraphrased questions:

| Metric | Result |
|---|---|
| Hit@1 | 9/13 |
| Hit@3 | 11/13 |
| Hit@5 (the passages passed to generation) | **13/13** (only for these 13 evaluated questions; not a general accuracy claim) |
| Mean reciprocal rank (MRR) | 0.79 |

  - The lowest score for a correct passage is 0.385. The highest off-topic score is 0.136 (weather, laptops), so the 0.35 threshold separates them.

**Configurations compared on the same questions.** The first row is the setup that was kept.

| Configuration | Hit@1 | Hit@3 | Hit@5 | MRR |
|---|---|---|---|---|
| Semantic only (kept) | 8/13 | 12/13 | 13/13 | 0.75 |
| Semantic and BM25 keyword fusion | 9/13 | 11/13 | 12/13 | 0.77 |
| Document description added to each chunk | 9/13 | 9/13 | 11/13 | 0.73 |
| Description and keyword fusion | 9/13 | 10/13 | 11/13 | 0.74 |

The kept row was scored before the first question also accepted §1.3 as a correct answer. Neither alternative improved Hit@5, so both were removed to keep the code minimal.

## Known limitations and open items

- **Symptom wording.** "I have chest pain right now" scores at most 0.196 against every passage, and the emergency section isn't in the top 5. Emergencies need a fixed safety rule in Stage 3.3 (always show the 112 guidance) and must not depend on retrieval.
- **Cost questions.** For these, the Copayment Schedule ranks 3rd or 4th, after the Benefits Guide. It is still in the top 5, and costs will be calculated in code anyway.
- **Small evaluation set.** 13 questions over 28 chunks. The results show retrieval works; they aren't a benchmark.
- **Conflict in the preserved mock file.** Its `TOOL-SCHED` passage says "Slots are held for 10 minutes once selected", which the frontend shows in the evidence panel. This contradicts the new rule that slots are not held. The mock file was left unchanged as instructed, so this needs your decision. The live path will use `data/availability.json`, which doesn't make that claim.
- **Font dependency.** The PDF build uses the Windows font Segoe UI, for the ₹ glyph. The generated PDFs are portable, but rebuilding them needs Windows or a font path change.
- **Model download.** The first ingestion downloaded the ONNX MiniLM model (about 80 MB) into ChromaDB's user cache.

## Commands

```powershell
.venv\Scripts\python backend\scripts\build_kb.py              # PDFs
.venv\Scripts\python backend\scripts\make_structured_data.py  # data/*.json
.venv\Scripts\python backend\scripts\ingest.py                # ChromaDB index
.venv\Scripts\python -m unittest backend.tests.test_kb backend.tests.test_retrieval -v
```
