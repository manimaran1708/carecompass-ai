# CareCompass AI

A health-plan assistant prototype that helps a member find an in-network cardiologist, understand what the visit will cost, and see where every answer comes from.

Built as a UX and applied-AI portfolio project. **All plans, documents, doctors, prices and appointments are fictional.** It is an independent concept, not a real insurer or booking service, and it gives no medical advice.

**Live demo (static, simulated responses):** https://manimaran1708.github.io/carecompass-ai/

| Desktop | Mobile |
|---|---|
| ![Search results with cited answer, benefit cards and doctor cards](design/reviews/phase-5/p5-02-results-desktop.png) | ![The same results on a phone](design/reviews/phase-5/p5-07-results-mobile.png) |

## What it does

- **Answers in plain language, with sources.** Every sentence carries numbered citations to a page of a plan document, or a tool chip for directory and cost data. Selecting a citation opens the evidence panel at the cited passage.
- **Keeps matches and alternatives apart.** "Accepts my insurance" shows in-network doctors as matches; an out-of-network doctor appears separately, with the reason and a higher estimated cost.
- **Shows the cost before the visit.** In-network copay, or an out-of-network estimate with the deductible assumption spelled out. Costs are calculated in code, never by the model.
- **Simulated appointment requests.** Choosing a time and sending a request is labelled as a simulation throughout; nothing is ever shown as booked.
- **Safety first.** A rule-based urgent-symptom check runs before anything else. For a recognised statement such as "I have chest pain right now", it shows only emergency guidance (call 112), with no doctors or appointment actions. In the full application the check runs on the server, before any model call. The static demo applies the same rules in the browser. It is a limited demonstration safeguard, not validated triage, and it will miss emergencies phrased in other ways.

## Two ways to run it

| | Static demo (GitHub Pages) | Full application (local) |
|---|---|---|
| Answers | Prepared, labelled **Simulated** | Generated live by an LLM from retrieved documents and verified data |
| Server | None | FastAPI |
| Conversation context | None: each question is answered on its own | Short-lived, per-session context for follow-ups ("compare these doctors") |
| Needs an API key | No | Yes (Groq) |

### Static demo

```powershell
.venv\Scripts\python tools\build_pages.py         # writes dist/github-pages/ (needs the Python setup below)
python -m http.server 8000 -d dist/github-pages
# open http://localhost:8000/
```

The build copies only the public front-end files and marks the pages as a static demonstration. In the built pages:
- no API calls are made
- every answer is labelled as simulated
- wording that implies conversation memory is avoided
- the emergency rules are copied from the server's safety check, along with an "In a medical emergency, call 112" notice near the search

All paths are relative, so the site works under a repository subpath.

### Full application

Requires Python 3.11 and a Groq API key.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env                 # then add GROQ_API_KEY to .env (never commit it)
.venv\Scripts\python backend\scripts\ingest.py      # build the local document index
.venv\Scripts\python backend\scripts\serve.py       # http://127.0.0.1:8000/
```

The server binds to `127.0.0.1` only. Without a key, the page falls back to the labelled demonstration.

## How the full application works

```
question → safety screen ─urgent→ emergency guidance (no model call)
         → conversation context (deterministic: which doctors and filters are referred to)
         → question understanding (Groq, strict JSON schema)
         → document retrieval (ChromaDB, local embeddings) + directory, availability and cost tools
         → grounded answer (Groq) → claim validation (one retry) → response with citations
```

- **Orchestration:** a [LangGraph](https://github.com/langchain-ai/langgraph) `StateGraph` with 16 nodes and conditional routing (clarify, offline, degraded, no-evidence, retry). Conversation state is limited to doctor IDs and the filters actually applied; questions, answers and symptoms are never stored.
- **Grounding:** each generated sentence must cite a retrieved passage or tool result. Figures, doctor names, dates and booking language are checked against the sources before an answer is shown; if checking fails twice, only verified facts are shown, labelled as limited.
- **Honest modes:** every answer is labelled Live, Live · limited, Safety, Simulated or Offline demo.
- **Server hardening:** an explicit file allowlist (no directory serving), security headers and CSP, request size and rate limits, a model-call budget, and logs without questions, prompts or keys.

**Stack:** Python 3.11, FastAPI, LangGraph, ChromaDB (ONNX MiniLM embeddings), Groq (`openai/gpt-oss-120b`), and vanilla HTML, CSS and JavaScript with no front-end framework.

## Evaluation

- **145 automated tests** (no model calls): knowledge base, retrieval, safety rules, tools, generation checks, understanding, pipeline, server security, the conversation graph and the static build (including a check that the browser's emergency rules agree with the server's).
- **Retrieval:** the correct passage was in the top 5 for 13 of 13 evaluated questions. This is a small set, not a benchmark.
- **Live validation** in a real browser against the real model: single questions (Stage 3.4) and a 10-turn conversation (Phase 4) covering follow-ups, clarification, topic changes, an emergency mid-conversation and reset.

Reports: [Phase 4 evaluation](design/PHASE4_EVALUATION.md) · [UX evaluation](design/UX_EVALUATION.md) · [Project status](PROJECT_STATUS.md) · [Deployment readiness](DEPLOYMENT_READINESS.md)

## Project structure

```
index.html, results.html      Front-end pages
styles/, scripts/, assets/    CSS, JavaScript and images
data/                         Fictional plan, member, directory and demonstration data
backend/app/                  FastAPI server, LangGraph graph, retrieval, tools, generation and validation
backend/kb/                   Fictional plan documents (PDF) and their sources
backend/tests/                Automated tests and browser checks
tools/build_pages.py          Static GitHub Pages build
design/                       Design audits, evaluations and review screenshots
```

## Limitations

- Fictional data only: one sample member, one specialty (cardiology) and a fixed reference date.
- The static demo answers from prepared responses matched by keywords, so it can answer a different question than the one asked. For example, "Is emergency care covered?" gets the cardiology coverage answer. Its emergency check recognises only a short list of clearly urgent statements.
- The full application is a local prototype, not a deployable service: sessions live in memory, there is no sign-in, and the claim checks are heuristic. See [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md).
- Accessibility was checked with automated and keyboard tests; WCAG conformance has not been audited.

## Disclaimer

CareCompass AI is an independent, fictional healthcare concept created for a personal portfolio:
- It is not affiliated with, sponsored by or endorsed by any health plan, insurer, healthcare provider or employer.
- All names, plans, documents, prices, doctors and appointments are invented; any resemblance to real organisations or people is coincidental.
- It does not provide medical, legal or financial advice.
- In a medical emergency, call your local emergency number (112 in India).

## Copyright

Copyright © 2026 Manimaran Samikannu. All rights reserved.

This repository is published for portfolio review. No open-source license is granted: you may view the code here, but copying, modifying or redistributing it requires permission.
