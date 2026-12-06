# CareCompass AI: project status

Last updated: 6 December 2026 (Stage 3.3)

| Phase | State |
|---|---|
| 1–2. Frontend prototype (Screens 01–02) | Approved, committed (`c055771`) |
| Figma synchronization and prototype | Done; see [design/FIGMA_SYNC_STATUS.md](design/FIGMA_SYNC_STATUS.md) |
| **3.1 Environment and synthetic knowledge base** | **Done** (commit `607c18e`) |
| **3.2 Document ingestion and retrieval** | **Done** (commit `607c18e`) |
| **3.3 Structured lookup and grounded generation (Groq)** | **Complete: 84 automated tests pass; live validation passed on all 10 questions after the approved corrections (28 Groq calls in total). Checkpoint committed locally; not pushed.** |
| 3.4 FastAPI and frontend integration | Waiting for approval |
| 3.5 Full testing | Not started |
| 4. LangGraph orchestration | Not started |

## Architecture (live flow, `backend/app/pipeline.py`)

```
query → emergency safeguard (safety.py)              urgent → emergency guidance only
      → question understanding (understanding.py, Groq, strict JSON schema + Pydantic)
      → semantic retrieval (rag.py, ChromaDB, top 5, threshold 0.35)
      → provider and availability lookup (tools.py, data/*.json)
      → deterministic costs (tools.py, verified policy-parameters.json)
      → grounded generation (generation.py, Groq, strict JSON schema)
      → claim-support validation, one retry with feedback
      → frontend response contract (contract.py, checked by Python and by results.js validators)
```

- Facts about providers, availability and fees come only from `data/*.json`.
- Policy rules come only from retrieved PDF passages.
- Displayed costs are calculated in code, never by the LLM.
- `data/mock-rag-response.json` stays as the offline demonstration fallback. Its only change is the approved availability sentence (see Stage 3.3).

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
| Hit@5 (the passages passed to generation) | **13/13**. This applies only to these 13 evaluated questions and is not a general accuracy claim. |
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

## Stage 3.3: structured lookup, question understanding and grounded generation

### Mock-data correction (approved)
In `data/mock-rag-response.json`, the `TOOL-SCHED` sentence "Slots are held for 10 minutes once selected." now reads: "Selecting a time does not reserve an appointment. All appointment requests in this demonstration are simulated and are not confirmed bookings."
- This is a one-line change; the schema is unchanged.
- No other text in the frontend or the data claimed that slots are held.

### Modules (`backend/app/`)
| Module | Responsibility |
|---|---|
| `config.py` | Settings from `.env`: `GROQ_API_KEY`, `GROQ_MODEL` (default `openai/gpt-oss-120b`), temperature 0.2, reasoning effort `low` and the timeout. The key is never printed, and the settings repr hides it. The reference time is 7 Dec 2026, 8:00 am IST. |
| `safety.py` | Emergency safeguard that runs before anything else (see below). |
| `understanding.py` | The LLM extracts intent, specialty, network, maximum distance, date range, earliest time, policy topics, unsupported constraints and whether clarification is needed. It uses a strict JSON schema, and Pydantic validates the values (ISO dates, ordered range, distance limits, a clarification question when one is needed). The prompt includes a 14-day calendar from the reference date. |
| `tools.py` | Policy parameters are used only if their quote is found in the indexed chunk. Provider lookup filters by specialty, network, distance, dates and earliest time, and keeps **matches** separate from **alternatives**, with the unmet constraints listed. Costs are calculated deterministically: ₹500 copay; 40% × ₹4,500 = ₹1,800, assuming the deductible is met; ₹1,300 more than in network. Missing or unverified inputs produce an explicit uncertainty instead of a number. |
| `llm.py` | Groq client using strict `json_schema` output, `reasoning_effort=low` and `include_reasoning=false`. Errors are mapped to error kinds that never include the key. Includes a fake LLM for tests. |
| `generation.py` | Grounded answer of 1–5 sentences, each with source IDs, plus `evidence_gaps`. Claim-support validation is described below. On failure, it retries once with the validation feedback. |
| `contract.py` | Builds the response in the existing frontend shape: sources (policy passages as `CIT-<doc>-<page>`, plus the `TOOL-DIR`, `TOOL-SCHED` and `TOOL-COST` tool results), providers with costs, and benefit cards from verified parameters only. Also holds the Python port of `validateResponse` and the provider checks. |
| `pipeline.py` | Orchestration (see Modes below). Each step is a plain function, ready to become a LangGraph node in Phase 4. |

### Modes (never silent)
| Mode | When | What the member gets |
|---|---|---|
| `live` | Generation passed validation | A grounded answer. Each sentence carries its sources, and policy sources are kept separate from tool sources (`grounding.policySourceIds`, `parameterSourceIds`, `toolSourceIds`). |
| `live`, evidence `missing` | No passage scored ≥ 0.35 and no lookup was needed | An explicit "couldn't find this in your plan documents" answer. No LLM generation runs. |
| `degraded` | Generation failed or couldn't be verified after 1 retry, or the Groq call failed during generation | Facts from retrieval and the tools, without an AI summary, and a message saying so |
| `emergency` | The safeguard fired | Emergency guidance (call 112). No retrieval, no LLM, no providers or time slots. |
| `offline` | Groq unavailable or invalid during understanding (including no key) | No answer. Stage 3.4 will show the labelled offline demonstration. |

The pipeline never returns a predefined mock summary, and a test checks this.

### Claim-support validation (beyond citation IDs)
For every sentence, the validation checks that:
1. It cites at least one source, and only sources it was given.
2. Every amount, percentage, distance, duration, time and date appears in a cited source.
3. Every doctor it names appears in a cited source.
4. If it cites only policy passages, at least 40% of its content words appear in those passages.
5. Negative claims ("no referral needed", "not covered") are matched by a negative statement in a cited source.
6. It never says an appointment is booked, reserved, held or confirmed.

### Emergency safeguard
This is a limited demonstration safeguard, not a validated medical triage system. It uses English regular expressions to match a short list of clearly urgent symptoms (chest pain, can't breathe, collapse, stroke signs, severe bleeding, seizure, overdose, suicidal thoughts, anaphylaxis).
- **Urgent:** a symptom reported now ("I have chest pain right now", "my father collapsed"). Only emergency guidance is shown.
- **Caution:** a past or bare mention ("chest pain last week", "cardiologist for chest pain"). The normal answer is shown with a 112 reminder.
- **None:** informational questions ("is chest pain treatment covered?") and negated symptoms ("no chest pain").

It does not diagnose, score severity or route urgent cases into booking. It will miss emergencies phrased differently, and it is English-only.

### Test results (84 automated tests, all passing, no Groq calls)
`.venv\Scripts\python -m unittest backend.tests.test_kb backend.tests.test_retrieval backend.tests.test_safety backend.tests.test_tools backend.tests.test_generation backend.tests.test_understanding backend.tests.test_pipeline`

| Suite | Tests | Covers |
|---|---|---|
| test_kb | 10 | PDFs, page references, data consistency |
| test_retrieval | 6 | Semantic retrieval (hit@5 13/13 on the 13 evaluated questions), off-topic threshold |
| test_safety | 5 (21 phrasings) | Urgent, informational, negated, routine and caution queries |
| test_tools | 12 | Parameter verification and unverifiable parameters; network, distance and date filters; earliest time; no openings before the reference time; dates outside the window; unsupported specialty; ₹500, ₹1,800 and ₹1,300; missing fee |
| test_generation | 25 | Doctor names (full names; unique surname only; ambiguous, wrong, first-name-only and fabricated names rejected); Whole-value figure matching (₹500 ≠ ₹4,500 or ₹4500; currency formats; percentages; distances, durations, times, dates; citation IDs ignored); supported answer; unknown or missing citation; invented amount; amount cited to the wrong source; invented doctor; unsupported claim; wrong and supported referral polarity; booking language; retry with feedback; malformed output |
| test_understanding | 3 | Unrequested dates dropped; requested dates kept; time-frame detection |
| test_pipeline | 23 | Cost questions always get the deterministic lookup; requested dates versus search window; statements that the documents don't cover something become evidence gaps; Combined question; copay; paraphrased referral; emergency (no LLM or retrieval); caution; unsupported question; clarification; unsupported specialty; unsupported constraint; missing evidence (no generation); evidence gaps; invalid citations → degraded; malformed understanding → offline; API failure → offline or degraded; missing key → offline; never returns a mock summary |

**Frontend compatibility.** Every live-shaped result in `test_pipeline` is merged into the bootstrap data and run through the frontend's own `validateData` and `validateResponse` from `scripts/results.js`, using Node (`backend/tests/js_contract_check.mjs`). All pass.

### Live Groq validation (6 Dec 2026)
Full report: `backend/eval/live_report.md`. Results: `live_results.json` (full run), `live_results_targeted.json` and `live_run_targeted.log` (targeted run). No secrets; checked.

- **Model and configuration.**
  - `openai/gpt-oss-120b` is available to the key.
  - Configuration unchanged throughout: temperature 0.2, reasoning low, max tokens 2000, timeout 30 s, strict `json_schema`, at most 1 retry.
- **Full run (10 questions, 17 calls).**
  - **Retrieval:** 5/5.
  - **Generation:** 8/8 validated on the first attempt; on manual review, 7/8 were fully correct.
  - **Emergency and out-of-scope:** behaved as intended.
- **Approved corrections (done).**
  1. Cost questions about a directory specialty always run the deterministic lookup.
  2. Statements that the documents don't cover something become evidence gaps: citations removed, status partial, evidence "missing".
  3. Dates are kept only when the question states a time frame. `entities` shows only requested dates, and the effective window is `grounding.searchWindow`.
  - The earlier "unrequested window" diagnosis was partly wrong: the window shown was the lookup's default.
- **Targeted re-run (Q3, Q5, Q6, Q9; 9 calls, cap 10).**
  - Q3, Q5 and Q6: PASS.
  - Q9: degraded. The model wrote short names ("Dr. Rao") and the doctor-name check needed the full name: a false rejection.
- **Doctor-name correction (approved, done).**
  - A surname alone is accepted only when it uniquely identifies one doctor in the cited sources and is unique across the response's sources.
  - Ambiguous surnames, wrong full names, a first name alone and fabricated doctors are rejected. No fuzzy matching.
  - The prompt now asks for full names.
- **Search period.** `grounding.searchWindow` carries `basis`: `default` (the whole availability window when no dates were asked for) or `requested`. Requested dates appear only in `intent.entities`.
- **Q9 re-run (2 calls, cap 3): PASS.**
  - Full names were used, validated on the first attempt.
  - Language and experience are both disclosed as unapplied filters.
- **Totals:** 28 Groq calls across the three runs. All 10 questions pass their latest live check.
- **Tests:** 84 automated tests, all passing.

## Known limitations and open items

- **Symptom wording.** "I have chest pain right now" scores at most 0.196 against every passage, and the emergency section isn't in the top 5. Emergencies need a fixed safety rule in Stage 3.3 (always show the 112 guidance) and must not depend on retrieval.
- **Cost questions.** For these, the Copayment Schedule ranks 3rd or 4th, after the Benefits Guide. It is still in the top 5, and costs will be calculated in code anyway.
- **Small evaluation set.** 13 questions over 28 chunks. The results show retrieval works; they aren't a benchmark.
- **Mock-file conflict, resolved in Stage 3.3.** The `TOOL-SCHED` sentence about holding slots was replaced with the approved wording.
- **Live API.** The strict JSON schemas, including the nullable types, worked on the first live run with no schema errors (10 questions, 1 run).
- **Claim and citation checks are heuristic and do not guarantee semantic correctness.**
  - Figures are compared as whole parsed values, but only for the kinds the parser knows.
  - The overlap check is lexical, not semantic entailment.
  - They catch invented figures, doctors, sources, polarity errors and booking language, but not every subtle misstatement.
  - A sentence that a passage doesn't actually support can still pass. In the live run, Q6 cited a list of covered services to say that dental cover isn't described.
- **Temperature.** It is 0.2 for consistency, which is below Groq's recommended 0.5–0.7 for reasoning models. It is configurable (`GROQ_TEMPERATURE`).
- **No offline understanding.** Without the LLM, questions can't be understood, so the pipeline returns `offline` and the API will show the labelled demonstration.
- **For Stage 3.4:**
  - Live tool sources reuse the IDs `TOOL-DIR` and `TOOL-SCHED`, so the frontend must replace them for each response.
  - New `CIT-*` IDs need citation numbers.
  - `estimatedCopay: null` with `costUnavailable` must render as "estimate unavailable".
  - The "Simulated" tags need live, degraded and offline labels.
  - Follow-ups currently point to the existing scenario keys.
- **Font dependency.** The PDF build uses the Windows font Segoe UI, for the ₹ glyph. The generated PDFs are portable, but rebuilding them needs Windows or a font path change.
- **Model download.** The first ingestion downloaded the ONNX MiniLM model (about 80 MB) into ChromaDB's user cache.

## Commands

```powershell
.venv\Scripts\python backend\scripts\build_kb.py              # PDFs
.venv\Scripts\python backend\scripts\make_structured_data.py  # data/*.json
.venv\Scripts\python backend\scripts\ingest.py                # ChromaDB index
.venv\Scripts\python -m unittest backend.tests.test_kb backend.tests.test_retrieval backend.tests.test_safety backend.tests.test_tools backend.tests.test_generation backend.tests.test_pipeline
.venv\Scripts\python backend\scripts\check_groq.py   # after adding GROQ_API_KEY to .env
.venv\Scripts\python backend\scripts\live_eval.py
```
