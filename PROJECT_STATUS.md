# CareCompass AI: project status

Last updated: 6 December 2026 (Phase 5.1)

| Phase | State |
|---|---|
| 1–2. Frontend prototype (Screens 01–02) | Approved, committed (`33a44fe`) |
| Figma synchronization and prototype | Done; see [design/FIGMA_SYNC_STATUS.md](design/FIGMA_SYNC_STATUS.md) |
| **3.1 Environment and synthetic knowledge base** | **Done** (commit `e00a3e2`) |
| **3.2 Document ingestion and retrieval** | **Done** (commit `e00a3e2`) |
| **3.3 Structured lookup and grounded generation (Groq)** | **Complete: 84 automated tests pass; live validation passed on all 10 questions after the approved corrections (28 Groq calls in total). Checkpoint committed locally; not pushed.** |
| **3.4 FastAPI and frontend integration** | **Complete (commit `36da167`): 111 automated tests pass; live browser validation passed on all 4 questions (8 Groq calls, the approved maximum). Not pushed. Not ready for public deployment: see [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md).** |
| **3.5 End-to-end UX evaluation** | **Complete: desktop and mobile journey evaluated with the scripted model (0 Groq calls) plus the Stage 3.4 live results; 2 critical demonstration issues fixed; 112 automated tests pass. See [design/UX_EVALUATION.md](design/UX_EVALUATION.md). Checkpoint committed locally; not pushed.** |
| **4. LangGraph orchestration and conversation context** | **Complete: 141 automated tests pass; live 10-turn browser conversation passed every acceptance criterion (19 of 22 approved Groq calls). Report: [design/PHASE4_EVALUATION.md](design/PHASE4_EVALUATION.md). Approved; AI feature development frozen. Commits `4b6048d`, `ab8c157` (history sanitized in Phase 5.1)** |
| **5.1 Portfolio publishing preparation** | **Approved: static GitHub Pages build, README, sanitized history, recoverable backup. 0 Groq calls** |
| **5.2 Final publishing preparation** | **Ready, awaiting approval to push: static emergency guidance, GitHub no-reply email throughout history, README copyright and disclaimer, 145 automated tests pass. 0 Groq calls. Not pushed or deployed** |

## Architecture (live flow; since Phase 4 run as a LangGraph graph in `backend/app/graph.py`, see Phase 4 below)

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

## Stage 3.4: FastAPI and frontend integration

### Server (`backend/app/server.py`, run with `backend/scripts/serve.py`)
- **Same origin.** One FastAPI app serves the pages and the API, bound to 127.0.0.1:8000. There is no CORS, because none is needed.
- **Explicit file allowlist (`PUBLIC_FILES`).** Only these are served, by exact path:
  - the 2 pages
  - 6 stylesheets and 4 scripts
  - the hero image
  - `data/mock-rag-response.json`, the labelled offline demonstration

  Everything else returns 404. There is no static-directory mount, so traversal (plain or encoded `../`, backslashes, `//`) has nothing to escape from. That covers `.env`, `.git`, `.venv`, `backend/`, the other data files, documents and tests.
- **Approved endpoints only.**
  - `GET /api/health` returns status, whether the model is configured, the model name and whether the index is ready. It never includes the key.
  - `POST /api/answer` takes `{query}` and returns `{mode, response, sources, providers, benefits}`, plus `reason` when offline.
  - `/docs`, `/redoc` and `/openapi.json` are disabled.
- **Security headers.**
  - CSP: scripts from self only; inline styles allowed for existing style attributes; Google Fonts; `frame-ancestors 'none'`.
  - Also nosniff, `X-Frame-Options: DENY`, `no-referrer` and a Permissions-Policy.
  - No `Server` header. API responses are `no-store`.
- **Errors.**
  - Validation errors list field names only; the question isn't echoed back.
  - Unexpected errors return `{"error": "internal_error"}` with no stack trace.
  - Offline answers report a reason kind (`api_error`, `timeout`, `not_configured`…), never an upstream message.
- **Limits.**
  - 4 KB request body; 500-character question.
  - 12 answers per minute per client (HTTP 429 with `Retry-After`).
  - At most 2 concurrent pipeline runs.
- **Cache.** Identical questions are served from an in-memory cache of 64 entries. This is valid because the data and reference time are fixed. Only live and emergency answers are cached; degraded and offline answers are retried.
- **Privacy.** The access log is off, because page URLs can contain the question. The server logs only mode, status and latency.
- **Warm-up.** The embedding model and index are loaded at startup, so the first question isn't slow.

### Frontend (`scripts/results.js`; HTML unchanged; one CSS rule sizes the tool icon in a citation chip)
- **Live answers.** Questions go to `POST api/answer` when `api/health` reports a configured model. Each response is labelled:
  - **Live**
  - **Live · limited** (degraded: facts shown, AI summary withheld)
  - **Safety** (emergency guidance only: no doctors, booking or follow-ups)
  - **Offline demo**
  - **Simulated** (the prototype controls)
- **Never presented as live.** The demonstration answer is used only when:
  - the server or model is unavailable (with an explicit "Live answers are unavailable" notice and the reason), or
  - a prototype control other than "Successful results" is chosen.

  Opened from a plain static server, the page behaves exactly as before.
- **Live content.**
  - Citations are shown sentence by sentence.
  - "Not in your documents" sentences have no citation.
  - Doctors are grouped by the server's match and unmet reasons: network, distance or no openings.
  - Requested dates are shown as "Openings for your dates".
  - An unavailable estimate shows "Estimate unavailable".
- **Per-turn data.** Providers and benefits belong to their turn. Tool sources get per-response IDs (`TOOL-DIR@<responseId>`), so a later answer never changes an earlier one. The evidence panel shows the viewed turn's tool results.
- **Errors in the page.**
  - A rate-limited or rejected question shows an error with Retry (or the length limit), not a demonstration answer.
  - A live response that fails `validateLive` is not displayed.
- **Static wording.** When live, the header badge, composer note and prototype-controls note are updated in script to stop saying that no AI is connected.
- **Tool citations.** A sentence backed by a lookup (directory, schedule or cost calculation) gets a citation chip with the tool icon. It opens that answer's tool result in the evidence panel, in the same style the panel already uses for tool results.
- **Pre-existing bug fixed in passing.** The in-network detection regex in the committed file contained a literal backspace character (`accepts?\x08`), so "accepts" never matched. The demonstration path now matches it.

### User-facing errors and internal diagnostics
- **What the API returns.** Internal validation details never reach the browser. Removed from every response:
  - the generation record (attempts and issues per attempt)
  - retrieval scores and chunk IDs
  - model names

  `grounding` keeps only what the page needs:
  - evidence status
  - provider groups
  - the search window
  - source ID lists

  Sources keep only their display fields.
- **What the page says.**
  - **Degraded answer:** a warning titled "The AI summary couldn't be verified". The written summary is withheld. The page says plainly that the benefit cards and doctor details below are not AI-written: they come directly from the plan documents and the fictional directory.
  - **Missing evidence:** "Partial answer — Not found in your plan documents: …". The gap sentence has no citation.
  - **Live response the page can't display:** a plain message. The validation details go to the browser console as a warning only.
- **What the server logs** (one line per answer, for local debugging):
  - mode, status, model calls (this answer and the process total), latency, attempts
  - the generation error kind
  - the category names of failed checks, e.g. `issues=unknown_source|uncited_sentence`
  - never the question, answer text, doctor names, source IDs, prompts or the key
- **Call budget.** `CARECOMPASS_LLM_CALL_LIMIT` caps the model calls a server process may make. Once it's spent, answers degrade, then go offline with reason `rate_limited`. It was used to hold the live check to 8 calls.
- **Favicon.** `/favicon.ico` returns an empty 204, so the browser's automatic request isn't a 404 console error. No file is served.

### Live browser validation (6 Dec 2026, real server, real Groq, headless Chrome)
How it was run:
- `serve.py` was started with `CARECOMPASS_LLM_CALL_LIMIT=8`.
- `backend/tests/browser_check.py` asked each question in the real page at 1440×1000, then at 390×844. The mobile pass is served from the cache: no model call.
- Results: `backend/eval/browser_live_results.json`.
- Screenshots: `design/reviews/stage-3.4/live-*.png`.

| # | Question | Mode | Status | Groq calls | Server time | Browser (API / page) |
|---|---|---|---|---|---|---|
| 1 | Find a cardiologist near me who accepts my insurance and is available this week. | Live | complete | 2 | 7.6 s | 7.6 s / 8.9 s |
| 2 | How much does an out-of-network cardiology consultation cost? | Live | complete | 2 | 5.7 s | 5.7 s / 6.7 s |
| 3 | Do I need a referral to see a cardiologist? | Live | complete | 2 | 5.1 s | 5.1 s / 6.2 s |
| 4 | Does my plan cover dental cleaning? | Live | partial (missing evidence) | 2 | 3.6 s | 3.6 s / 4.5 s |

**Groq calls: 8 of the approved 8.** Every answer passed validation on the first attempt. Mean server time was 5.5 s. A repeat of any question was answered from the cache in milliseconds.

Verified:
- **Mode labels.** Every answer showed "Live" (header and activity). The header badge read "Prototype · fictional data".
- **Provider grouping (Q1).**
  - "In your network": Dr. Vikram Menon (Mon 7 Dec, 9:00 am) and Dr. Ananya Rao (Tue 8 Dec, 10:30 am), both ₹500 copay.
  - "Out-of-network alternative": Dr. Sarah Thomas, with the reason "Doesn't meet your request for doctors who accept your insurance".
  - "Openings for your dates (Mon, 7 Dec – Sun, 13 Dec)".
  - The sort note says it is a sorting rule, not a medical recommendation.
- **Costs and deductible (Q2).** "An out-of-network cardiology consultation has an estimated member cost of ₹1,800", citing the cost calculation and Copayment Schedule p. 4. The doctor card shows the figures below. The drawer's breakdown was checked in the mocked run (same code and data), because the live run opened the in-network doctor's drawer:
  - ₹1,800, labelled "Out-of-network estimate", +₹1,300 vs the in-network copay
  - "How we estimated this": sample listed fee ₹4,500, 40% coinsurance, "Deductible: Assumed already met"
  - a note that the real cost depends on the actual fee and the member's deductible
- **Referral (Q3).** Required from the primary care physician before the first visit; valid for 90 days; same-concern follow-ups need no new referral. Each sentence cites Referral Guidelines p. 6 or p. 8.
- **Citations.** Citations are attached sentence by sentence. Clicking a citation opens the evidence panel and highlights the cited passage. "View tool results" highlights this answer's own tool results (`TOOL-DIR@<responseId>`), tagged "Fictional data".
- **Missing evidence (Q4).** A "Partial answer" warning names the gap ("dental cleaning benefits"). The answer sentence has no citation.
- **Loading.** During each request the page showed "Working on your answer…" with a skeleton. The step list was hidden, and no step was ever shown as running or completed before the response arrived. Steps appeared only from the server's actual `toolRuns`.
- **Appointment requests.** The flow says "simulated request: no appointment will be booked". It ends with "Simulated request submitted — Prototype only: no appointment has been booked and no one was contacted."
- **Console and layout.** No console errors or warnings on desktop or mobile, and no horizontal overflow at 390 px.

Two display problems were found, fixed and re-checked with the scripted model (no further Groq calls):
1. **Tool-backed sentences showed no citation.** In Q1 the doctor sentences cite the directory, schedule and cost calculation, but only plan documents had chips. So the four sentences read as one block with a single citation [3]. The API data was correct. Tool-backed sentences now carry a tool chip that opens the matching tool result.
2. **Dental question showed the cardiology benefit cards.** "Your cardiology benefits" with "Covered" appeared under an answer saying dental cleaning isn't in the plan documents. The cards are now omitted when nothing in the answer is supported, the question isn't about cardiology and no doctors were looked up (`pipeline.py`, with 2 tests).

The live screenshots show the pages before these two fixes. The mocked screenshots (`design/reviews/stage-3.4/mocked/`) show them after.

**Mocked regression** (`browser_mock_results.json`, scripted model, 5 questions) covered:
- live search with tool chips and the out-of-network cost drawer
- degraded ("Live · limited", facts shown, summary withheld)
- offline ("Offline demo" with the reason)
- emergency ("Safety")
- dental (no benefit cards)

All showed no console errors and no mobile overflow.

**Security check on the running server.** These returned 404:
- 29 private paths and traversal variants, covering `.env`, `.git`, `.venv`, `.claude`, backend code, data files, evaluation reports, the vector store, docs, the schema, and encoded or backslash `../`

In addition:
- The API key value appeared in none of the 17 public responses or 4 API answers.
- No internal diagnostic fields appeared in any answer.
- API responses were `no-store`.
- An oversized question returned 422 without echoing it; an oversized body returned 413.

### Cache review
- **Today: safe.** Answers depend only on the question: there is one fictional member, fixed data and reference time, and no sign-in. A cache hit returns the current visitor's own wording and a fresh `responseId`, never another request's.
- **With real members: unsafe as built.** An answer would include that member's plan, deductible status and location, so a shared cache could hand one member's answer to another. The cache must be keyed per member and plan version, or disabled. See [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md).

### Test results (111 automated tests, all passing, no Groq calls)
- **`test_server` (26 tests).**
  - Pages and asset types; every listed file exists.
  - 26 private paths and 8 traversal variants return 404.
  - Favicon returns 204; docs are disabled; pages reject write methods; security headers are present.
  - Health returns no secrets; live and emergency answers work.
  - Offline reports a kind, not a message.
  - Invalid bodies return 422 without echoing the question; oversized bodies return 413.
  - Rate limit returns 429.
  - The cache never echoes another request's wording, and skips degraded and offline answers.
  - An internal error returns no details.
  - No internal diagnostics in responses; degraded answers still return verified facts.
  - The log is sanitized; the call budget is enforced; index warm-up is reported.
- **`test_pipeline`.** Adds the dental case (no benefit cards) and an unanswered cardiology question (cards kept).
- **Node contract check.** It runs the frontend's `validateLive` on every live-shaped pipeline result.
- **Browser driver (`backend/tests/browser_check.py`).** Chrome DevTools Protocol, no extra dependencies. It records:
  - loading states
  - rendered sentences and citations
  - provider groups, benefits and alerts
  - citation, tool-chip and tool-result clicks
  - the out-of-network cost drawer and the simulated appointment flow
  - console messages, mobile overflow and screenshots

  On the mobile pass it re-asks a question only when the answer was cached, so it never spends extra model calls.

## Stage 3.5: end-to-end UX evaluation

Full report: [design/UX_EVALUATION.md](design/UX_EVALUATION.md).

- **Method.** `backend/tests/ux_check.py` drove the real server, pipeline and page with the scripted model in headless Chrome, with real keyboard events, at 1440×1000 and 390×844. Results: `backend/eval/ux_results.json`. Live behaviour comes from the Stage 3.4 run. **Groq calls: 0.**
- **Passed:**
  - cards, table, sorting and comparison
  - numbered and tool citations, and the evidence panel
  - cost transparency (out-of-network estimate, deductible assumption)
  - the simulated appointment request, with no booking language
  - missing coverage evidence shown as "not found in your plan documents", never as an exclusion, and with no benefit cards
  - rate-limit and outage recovery
  - keyboard paths: skip link, citation by Enter, focus return from the panel and the drawer
  - an automated accessibility sweep (names, labels, IDs, headings, alt text, live region)
  - mobile layout
  - no console errors
- **Fixed (critical demonstration issues only):**
  1. Live follow-up chips and the composer implied conversation memory. The chips are now standalone questions ("Compare in-network cardiologists", "Find the earliest cardiology appointment"). The composer says "Ask a new question" and that earlier answers aren't remembered. Covered by a test.
  2. After a rate-limited or undisplayable response, the intent chip kept saying "Working…". It now says "Not identified".
- **Not fixed (non-blocking, listed in the report):**
  - a less specific group label in compare-only view
  - the drawer cost-row alignment
  - the rate-limit text ignores `Retry-After`
  - live latency without streaming
- **Portfolio screenshots:** 8 listed in the report, in `design/reviews/stage-3.5/`.
- **Tests:** 112 automated tests, all passing.

## Phase 4: LangGraph orchestration and conversation context

**Status:** complete. Tested with the scripted model, then validated live in the browser (19 Groq calls of the 22 approved). Full report: [design/PHASE4_EVALUATION.md](design/PHASE4_EVALUATION.md).

### Dependency
`langgraph==1.2.25` (pinned in `requirements.txt`). It brings `langgraph-checkpoint` 4.3.2 (for `InMemorySaver`) and `langchain-core` 1.9.1. No multi-agent framework, no LangChain model wrappers: the existing Groq client, retriever and tools are called from the nodes.

### Graph (`backend/app/graph.py`)
A compiled `StateGraph` with 16 nodes. Each existing pipeline step is its own node; `pipeline.answer()` now runs the same graph without a checkpointer, so session-less requests behave exactly as before.

```
START → safety_screen ─urgent→ emergency ───────────────────────────────┐
                      └→ resolve_context ─ambiguous→ clarify ───────────┤
                                         └→ understand_intent           │
                         LLM error → offline ───────────────────────────┤
                         vague / unsupported → clarify ─────────────────┤
                         └→ retrieve_policy ─lookup needed→ lookup_providers ─┐
                                            └───────────────────────→ assess_evidence
                         unsupported specialty, nothing relevant → clarify ──┤
                         no evidence and no lookup → no_evidence ───────────┤
                         └→ draft_answer ─LLM error→ degraded ──────────────┤
                            └→ validate_claims ─ok→ compose_answer ─────────┤
                                               ─issues, attempt 1→ draft_answer (with feedback)
                                               ─issues, attempt 2→ degraded ┤
                                                         finalize ←─────────┘
                                                         → update_session → END
```

| Node | Responsibility | Model call |
|---|---|---|
| `safety_screen` | Emergency safeguard on the member's own words, before any context or model call | No |
| `emergency` | 112 guidance only; no retrieval, providers or slots | No |
| `resolve_context` | Deterministic reference resolution against the session (`context.py`) | No |
| `understand_intent` | Question understanding with verified context; merges carried filters | Yes (1) |
| `retrieve_policy` | Semantic retrieval for the resolved question | No |
| `lookup_providers` | Directory, availability and cost tools; restricted to referenced doctors when there are any | No |
| `assess_evidence` | Decides clarify / no evidence / draft | No |
| `draft_answer` | Grounded generation | Yes (1, or 2 with a retry) |
| `validate_claims` | Schema plus claim-support validation; feedback for one retry | No |
| `compose_answer`, `degraded`, `no_evidence`, `clarify`, `offline` | Build the response for each mode | No |
| `finalize` | Adds the context note and contextual follow-ups (memory only), finishes the contract | No |
| `update_session` | Stores the deterministic session record; clears every transient field | No |

### State
`State` (TypedDict): `question`, `resolved_question`, `safety`, `resolution`, `intent`, `previous_intent`, `constraints`, `carried`, `referenced_provider_ids`, `understanding`, `notes`, `evidence`, `retrieval_ok`, `params`, `tool_results`, `prepared`, `draft`, `attempts`, `feedback`, `issues_by_attempt`, `gen_error`, `clarification`, `status`, `result`, and `session`.

Only `session` survives a turn. `update_session` blanks every other field before the checkpoint is written, and the result is taken from the streamed node updates. Dependencies (model client, retriever, parameter loader, memory flag) come through the graph's runtime context, so they are never checkpointed.

### Conversation memory
- **What is stored:** `{topic, intent, constraints, provider_ids, turns}`. Constraints are the filters the directory lookup actually applied (network, distance, dates); provider IDs are the doctors shown, in display order. **Never stored:** questions, answer text, symptoms, or anything the model claimed.
- **Checkpointer:** `BoundedSaver` (`backend/app/sessions.py`), an `InMemorySaver` that keeps only the latest checkpoint per session, expires sessions after 30 minutes idle, and evicts the least recently used beyond 500 sessions. A session is cleared after 20 answered turns.
- **Session IDs:** issued by the server (`secrets.token_urlsafe(24)`), validated by format, kept in page memory only (no cookie, no storage). An unknown or expired ID gets a new session; a client-chosen ID is never adopted. Session IDs aren't logged.
- **Endpoints:** `POST /api/session` (new session; ends the one given; limited to 20 per client per minute, separately from answers, so a flood can't push other visitors' sessions out of the store), `POST /api/session/end`. `/api/health` reports `"conversation": "in_memory"`. If a session can't be obtained, the page retries before the next question and otherwise answers questions on their own.
- **Caching:** conversation turns bypass the shared answer cache; only session-less requests use it.
- **Resolution rules (`backend/app/context.py`):**
  - Context is used only when the question refers to it: "these doctors", "both", "the first one", a doctor's name, or a refinement ("closer", "within 2 km", "the earliest", "only in network").
  - "That doctor" with several doctors shown, or a name that isn't in the directory, gets a clarification question listing the doctors. No model call is made.
  - A clear reference to earlier results ("these doctors", "which of them") when no doctors have been shown yet (first question, or after New Search) gets a clarification, with no model call.
  - Filters carry over only for a provider search after a provider answer. A topic change or a new search without a reference starts with no filters. A question about a named doctor's referral or cost doesn't inherit search filters.
  - Context is given to the model as labelled, verified directory data; filters still come only from the member's new question.
  - Emergency clears the session; offline and clarification turns leave it unchanged.

### Frontend (`scripts/results.js`, logic only; no visual changes)
- When the server reports in-memory conversation, the page starts a session and the composer returns to "Ask a follow-up or start a new search", with the note that follow-ups can refer to doctors and filters until a new search.
- Live provider answers offer contextual follow-ups ("Compare these doctors", "Which of them has the earliest appointment?", "Explain my referral requirement").
- Every contextual answer shows a plain note, for example "Using Dr. Vikram Menon, Dr. Ananya Rao and Dr. Sarah Thomas from your previous answer; keeping your earlier filters: in network, your earlier dates. Start a new search to clear this."
- New Search ends the server session and starts a fresh one.
- Without server memory the Stage 3.5 wording stays; offline demonstration turns never show a context note. No agent activity is invented: the activity panel shows only the steps the response reports.

### Tests (141 automated tests, all passing, about 100–165 s, no Groq calls)
`backend/tests/test_graph.py` (29 tests) with a scripted model:
- **Structure:** all nodes and edges compiled; the validation retry loops through the graph.
- **Context:** first-turn display order; ordinal reference; earliest follow-up keeps filters; distance refinement; contextual comparison; topic change drops filters; a fresh search starts clean; ambiguous reference (0 model calls); unknown doctor; named doctor without search filters; emergency mid-conversation clears context; degraded keeps only directory facts; missing evidence; offline leaves context unchanged.
- **No context:** a reference to earlier results with none shown asks (0 model calls), plain questions still pass, and an emergency still comes first.
- **Memory:** two sessions isolated; New Search reset; checkpoints hold no question text or symptoms and one checkpoint per session; server-issued IDs that expire; session count bounded; turn limit.
- **API:** HTTP conversation; turns not cached; unknown session gets a new one; New Search ends the old session; session ID validation; session creation rate-limited.

Smoke test of the real app factory: `/api/session` issues 32-character IDs; ending returns 204; a malformed ID returns 422; `.env`, `.git`, `.venv`, backend source, `requirements.txt`, eval results and traversal variants all return 404.

### Browser conversation check (`backend/tests/conversation_check.py`, scripted model, 0 Groq calls)
Results: `backend/eval/conversation_results.json`. Screenshots: `design/reviews/phase-4/p4-01` to `p4-06`.

| Turn | Result |
|---|---|
| "Find a cardiologist who accepts my insurance this week" | 3 doctors; contextual follow-up chips |
| Chip "Compare these doctors" | Comparison of the 3 doctors; context note names them and the carried filters |
| "Which of them has the earliest appointment?" | Dr. Vikram Menon first; filters kept |
| "Is that doctor available on Friday?" | "Which doctor do you mean: Dr. Vikram Menon, Dr. Ananya Rao or Dr. Sarah Thomas?" |
| "Tell me more about the first one" | Dr. Vikram Menon only (the first card shown) |
| "Does Dr. Thomas need a referral?" | "Using Dr. Sarah Thomas from your previous answer." No search filters carried |
| "I have chest pain right now, which of them is closest?" | Emergency guidance only; context cleared |
| "Compare these doctors" after the emergency, and again after New Search | No context note; "There are no earlier results in this conversation to refer to. Which doctors do you mean?…" |
| Mobile follow-up (390×844) | Context note shown; no horizontal overflow |

No console errors. Limitation: the scripted model doesn't read "Friday", so dates in that stub turn came from the earlier filters; the real model reads it from the question.

### Live validation (6 Dec 2026, real server and Groq, headless Chrome)
Driver: `backend/tests/live_conversation.py`. Results: `backend/eval/live_conversation_results.json` and `live_conversation_rerun.json`; sanitized server log `live_conversation_server.log` (kept locally; `*.log` is gitignored); screenshots `design/reviews/phase-4/live/`.

- **Budget: cap respected.** `CARECOMPASS_LLM_CALL_LIMIT=22`, one server process for both runs.
  - 19 calls counted: 13 in the full run and 6 in a re-run of turns 1, 7 and 8.
  - Of these, 17 succeeded and 2 were rejected by Groq's rate limit.
  - The Groq client allows one internal retry on a failed request (`max_retries=1`), so Groq received between 19 and 21 requests, all within 22.
  - A second server with the limit set to 0 refused before calling Groq (`model_calls=0`, offline).
  - No further Groq calls are approved.
- **Passed:**
  - doctors carried through comparison, earliest and ordinal follow-ups
  - matches kept apart from the out-of-network alternative
  - Friday replaced "this week"
  - "within 2 km" kept network and dates and listed the excluded doctors with reasons (no silent relaxing)
  - "that doctor" asked which one (0 calls)
  - Dr. Thomas's referral question carried no search filters
  - dental carried no filters and claimed no exclusion
  - the emergency took priority (0 calls) and cleared the context
  - after New Search, "Compare these doctors" asked for clarification (0 calls)
  - every answered sentence cited, with no unknown source IDs and no retries
  - citation click opened the evidence panel
  - no console errors and no mobile overflow
  - the log contains no questions, symptoms, names, session IDs or key
- **Groq rate limit and recovery:** in the first run, turns 7 and 8 hit Groq's per-minute limit (11 calls used, not our cap).
  - Turn 7: rejected during understanding. The member saw the labelled offline notice, with no context note and no invented answer. The context was left unchanged and nothing was cached.
  - Turn 8: rejected during generation. The member got verified facts only, labelled "Live · limited".
  - Both turns passed when re-run with 25-second pauses. There is no automatic back-off yet.
- **Session IDs:** the saved live results no longer contain session IDs (replaced by `idLength`; the driver no longer records them).
- **Fixed during validation:**
  1. A reference with no earlier results now gets a clarification (above).
  2. The "no openings" alert says "No openings for your dates" when the member asked for specific dates. Before, it said "this week" even for a Friday question. Wording only, checked with the scripted model.
- **Latency:** answered turns took 4.2–13.3 s on the server (2 model calls each); clarification and emergency turns took 0.1 s or less.

## Phase 5.1: portfolio publishing preparation

**Groq calls: 0.** Nothing pushed or deployed; Figma untouched.

### Backup and history
- **Recoverable backup** in `.backups/` (gitignored, never published):
  - a verified git bundle of all refs before the rewrite (11 commits)
  - a 222-file archive of the working files, with no ignored files such as `.env`
  - a note recording the previous `main` hash

  The bundle still contains the expired session IDs, so it must stay local.
- **History sanitized.** The Phase 4 commit was the only commit containing session IDs (13 expired IDs in two live result files). It was rebuilt with the redacted files, keeping its authors, dates and messages. The final checkpoint commit has exactly the same files as before.
  - The two Phase 4 commits got new hashes. After the Phase 5.2 email rewrite (below), they are `4b6048d` and `ab8c157`.
  - Old objects were pruned from the repository; `git fsck` passes.
  - A scan of every blob in the history (11 commits, 252 blobs) found no session IDs, API key, `gsk_` strings or private keys. The only environment file ever committed is `.env.example` (empty key).

### Static GitHub Pages build (`tools/build_pages.py` → `dist/github-pages/`, gitignored)
- **Isolated.** It copies only the 14 public front-end files: the same allowlist the live server uses, checked against `PUBLIC_FILES`. It adds `.nojekyll`. No backend, data other than the demonstration file, tests, documents or evaluation files are included.
- **Static-demo marker.** The build adds `<meta name="carecompass-build" content="static-demo">` to both pages. With it, `results.js` makes no API calls, labels every answer "Simulated", and shows no conversation context notes or offline notices. Without it, the live application behaves exactly as before; the live-app regression check passed.
- **Reworded in the copies only:**
  - composer: "Ask a question", "Ask about cardiologists, coverage or appointments", and "Each question is answered on its own"
  - home illustration: "Ask a question…"
  - follow-up chips: "Compare cardiologists" and "Find the earliest cardiology appointment"
- **Relative paths throughout.** An inline empty icon prevents a root `/favicon.ico` request outside the repository subpath.

### Validation (`backend/tests/pages_check.py`, served at `/CareCompass-AI/`)
- **Requests:** 36 in total, all under the subpath and all 200. None went to `/api/`. No console errors on desktop or mobile.
- **Desktop interactions:**
  - home search opens the results page
  - the evidence panel opens at the cited passage
  - the table view shows 5 rows
  - the simulated appointment request shows "Simulated request submitted… no appointment has been booked", with no booked wording
  - the comparison chip works
  - the "missing evidence" prototype control works
  - New Search clears the thread
- **Mobile (390×844):** no overflow on the home or results pages; the sidebar and the evidence overlay open.
- **Wording:** every answer is labelled "Simulated", with no context notes, offline alerts or memory wording.
- **Screenshots:** `design/reviews/phase-5/` (8).

### README
`README.md` (new) covers:
- the product and its fictional-data disclaimer
- the static demo versus the full application
- how to run each
- the architecture, evaluation, structure and limitations

The demo URL is a placeholder until the repository name is fixed.

### Open decision before publishing (resolved in Phase 5.2)
- **Emergency wording in the static demo.** Before Phase 5.2, "I have chest pain right now" in the static demo got the generic "This prototype only has fictional cardiology data…" answer. Phase 5.2 added the emergency guidance.

## Phase 5.2: final publishing preparation

**Groq calls: 0.** Nothing pushed or deployed; Figma and the live AI pipeline untouched.

### Static emergency guidance (static build only)
- **`scripts/static-safety.js` (new).** It mirrors `safety.check()`. The build fills it with the server's exact patterns (exported from `backend/app/safety.py`) and with the server's emergency response (`pipeline.emergency_response`). The response has the same 112 text, no doctors, no follow-ups and the note "Limited demonstration safeguard, not a validated triage system."
- **`results.js`.** Only when the static-build marker is present, a recognised urgent statement shows that response, labelled "Safety", instead of a simulated answer. The live application is unchanged; it still checks on the server.
- **Visible notices:**
  - Results composer note: "… In a medical emergency, call 112. …"
  - Home page, under the hero search: "Simulated demo with fictional data. In a medical emergency, call 112. This demo can't assess symptoms." This line has a near-white backing, because grey text on the hero gradient wasn't legible on mobile.
- **No clinical claims.** The guidance says CareCompass can't assess symptoms. The README calls the check a limited demonstration safeguard that will miss emergencies phrased in other ways.
- **Tests:** `backend/tests/test_pages_build.py` (4 tests).
  - Only the public files are published.
  - The pages carry the static marker and the 112 notices.
  - The static emergency response equals the server's.
  - Run under Node, the browser check gives the same urgent / caution / none level as `safety.check()` for all 26 phrasings: the 19 in `test_safety` plus 7 more.

### Validation (`backend/tests/pages_check.py`, served at `/CareCompass-AI/`)
- **Emergency questions**, desktop and mobile ("I have chest pain right now", "My father collapsed and isn't breathing"):
  - shows: the "Safety" label, the "If this might be an emergency" alert with 112, and the safeguard note
  - doesn't show: doctor cards, appointment buttons, follow-ups, benefit cards or citations
- **Questions that shouldn't trigger it:** "Is emergency care covered if the hospital is out of network?" and "No chest pain, I just want a routine heart check-up" get normal simulated answers.
- **Normal search:** 3 doctor cards, comparison table, evidence panel and the simulated appointment request all work.
- **Network:** the browser loaded resources only from the site itself and Google Fonts. There were 0 `/api/` requests, 0 requests to Groq, 0 non-200 responses and 0 console errors.
- **Layout:** no mobile overflow; the home notice is visible 8 px below the search on desktop and mobile.

### Git privacy and repository
- **GitHub account:** `manimaran1708` (ID 4171174), a personal user account created in 2013 with no organisations or company.
- **Author and committer email:** replaced throughout the history with the account's GitHub no-reply address. Names, dates, messages and file contents are unchanged, and the session-ID sanitisation is preserved. This repository's git configuration uses the no-reply address; the global git configuration was not changed.
- **Backup:** a bundle of the history before the email rewrite is kept in `.backups/` (local and gitignored).
- **Repository:** `carecompass-ai` doesn't exist on the account yet.
  - Proposed repository: https://github.com/manimaran1708/carecompass-ai
  - Proposed GitHub Pages site: https://manimaran1708.github.io/carecompass-ai/
- **README:** demo URL, copyright (© 2026 Manimaran Samikannu, all rights reserved, no open-source license), and an independent fictional-concept disclaimer that names no company.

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
- **Stage 3.4 items resolved.** Tool sources get per-response IDs, new `CIT-*` passages get citation numbers, an unavailable estimate shows "Estimate unavailable", and every response is labelled with its mode.
- **Conversation memory (Phase 4).** Live answers now keep a small, deterministic per-session context (see Phase 4). It lives in one server process, is lost on restart and isn't tied to a signed-in member. It was validated live in one 10-turn conversation (see Phase 4). Groq's per-minute rate limit on the current account was reached at about ten calls in 70 seconds; quick follow-ups then degrade to the offline notice or to verified facts. After a named-doctor question, a refinement keeps that question's dates, and the note says only "your earlier dates".
- **Offline follow-up wording (Phase 4, not fixed: AI feature work frozen).** When a live conversation turn falls back to offline, two things still read as conversational:
  - the labelled offline demonstration's scripted follow-up chips (including "Compare these doctors")
  - the composer's "Ask a follow-up" wording and its note about referring to earlier doctors

  No context note is shown and the demonstration doesn't use the conversation; the next live question still does.
- **Call cap and client retries (Phase 4).** `CARECOMPASS_LLM_CALL_LIMIT` counts the app's model calls, not the Groq client's single internal retry on a failed request. In the worst case Groq receives one extra request per failed call. Reference resolution is pattern-based, so unusual phrasings ("the cheaper of the two hospitals' doctors") may not be recognised; those questions are answered on their own rather than guessed.
- **In-memory limits (Stage 3.4).** The rate limit and answer cache live in one server process and reset on restart. The rate limit is keyed by client IP, without trusted proxy headers. That is enough for a local demonstration, not for a multi-user or public deployment.
- **Not deployable yet (Stage 3.4).** HTTPS, a shared rate limiter, a spending cap, a per-member cache, authentication, secrets management, monitoring and data-protection review are all required first. See [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md).
- **Latency (Stage 3.4).** Live answers take about 3.5–7.5 s on the server (two model calls), with no streaming. The page shows a skeleton with no progress steps until the answer arrives.
- **Live check size (Stage 3.4).** 4 questions, 1 run each. The degraded and offline paths were exercised only with the scripted model in the browser, because none occurred live.
- **Font dependency.** The PDF build uses the Windows font Segoe UI, for the ₹ glyph. The generated PDFs are portable, but rebuilding them needs Windows or a font path change.
- **Model download.** The first ingestion downloaded the ONNX MiniLM model (about 80 MB) into ChromaDB's user cache.

## Commands

```powershell
.venv\Scripts\python backend\scripts\build_kb.py              # PDFs
.venv\Scripts\python backend\scripts\make_structured_data.py  # data/*.json
.venv\Scripts\python backend\scripts\ingest.py                # ChromaDB index
.venv\Scripts\python -m unittest backend.tests.test_kb backend.tests.test_retrieval backend.tests.test_safety backend.tests.test_tools backend.tests.test_generation backend.tests.test_understanding backend.tests.test_pipeline backend.tests.test_server backend.tests.test_graph backend.tests.test_pages_build
.venv\Scripts\python backend\scripts\serve.py           # http://127.0.0.1:8000/  (live answers; uses Groq)
.venv\Scripts\python backend\tests\e2e_stub_server.py   # http://127.0.0.1:8765/  (scripted model, no Groq calls)
.venv\Scripts\python backend\tests\ux_check.py --base http://127.0.0.1:8765   # Stage 3.5 UX journey (needs the stub server)
.venv\Scripts\python backend\tests\conversation_check.py --base http://127.0.0.1:8765   # Phase 4 conversation (needs the stub server)
# Phase 4 live conversation (uses Groq: about 16 calls). Start the server with the cap and a log, then:
#   $env:CARECOMPASS_LLM_CALL_LIMIT=22; .venv\Scripts\python backend\scripts\serve.py 2> backend\eval\live_conversation_server.log
.venv\Scripts\python backend\tests\live_conversation.py --log backend\eval\live_conversation_server.log --pause 25
.venv\Scripts\python tools\build_pages.py                 # static GitHub Pages build -> dist\github-pages
.venv\Scripts\python backend\tests\pages_check.py         # validate it under /CareCompass-AI/ (no server, no AI)
.venv\Scripts\python backend\tests\browser_check.py --base http://127.0.0.1:8765 --out backend\eval\browser_mock_results.json --shots design\reviews\stage-3.4\mocked --prefix mock "question" ...
.venv\Scripts\python backend\scripts\check_groq.py   # after adding GROQ_API_KEY to .env
.venv\Scripts\python backend\scripts\live_eval.py
```
