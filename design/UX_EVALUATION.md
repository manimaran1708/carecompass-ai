# CareCompass AI: end-to-end UX evaluation (Stage 3.5)

6 December 2026 · Prototype with fictional data · Evaluated at commit `43c98fc` plus the Stage 3.5 fixes below

## Scope and method

The goal was to check the complete member journey on desktop and mobile with the live FastAPI integration in place, without making any new model calls.

- **Mocked journey (no Groq calls).** The real server, pipeline and page ran with the scripted stand-in model (`backend/tests/e2e_stub_server.py`) in headless Chrome.
  - Tool: `backend/tests/ux_check.py`, which uses real keyboard events through the Chrome DevTools Protocol.
  - Viewports: desktop 1440×1000 and mobile 390×844.
  - Results: `backend/eval/ux_results.json`.
  - Screenshots: `design/reviews/stage-3.5/`.
- **Live evidence (reused, not repeated).** The Stage 3.4 live browser run: 4 questions, 8 Groq calls, all Live (`backend/eval/browser_live_results.json`, `design/reviews/stage-3.4/live-*.png`). It covers real model wording, real latency and real grounding.
- **Groq calls in Stage 3.5: 0.**

## Results

| Area | What was checked | Result |
|---|---|---|
| Live answer | Mode labels, loading state, sentence citations, tool citations, doctor groups, dates | Pass |
| Loading | Only "Working on your answer…" and a skeleton; no step shown as running or done before the response | Pass |
| Cards | Network badge, distance, earliest opening, cost, referral; "In your network" / collapsed "Out-of-network alternative" with its reason | Pass |
| Table | Grouped rows, caption describing the table, sortable column buttons; sorting by lowest estimated cost (₹500, ₹500, ₹1,800) | Pass |
| Comparison | Select 2 doctors → Compare switches to the table with only those 2 → "Show all doctors" restores the list | Pass (minor label note below) |
| Citations | A numbered citation opens the evidence panel and highlights the passage; a tool chip highlights that answer's tool result; tagged "Fictional data" | Pass |
| Cost transparency | Out-of-network drawer: ₹1,800 "Out-of-network estimate", +₹1,300 vs in-network copay; "How we estimated this": sample fee ₹4,500 × 40% coinsurance, "Deductible: Assumed already met"; out-of-network warning | Pass |
| Appointment request | Choose a time → review says "Nothing is sent until you select Send request… no appointment will be booked" → "Simulated request submitted — Prototype only: no appointment has been booked and no one was contacted"; a record is left in the thread; no "booked/confirmed" wording anywhere | Pass |
| Missing coverage evidence | Dental: "Partial answer — Not found in your plan documents: dental cleaning"; the answer says the information isn't in the documents; no benefit cards; none of "not covered", "excluded", "doesn't cover" appears | Pass: absence of evidence is never presented as an exclusion |
| Follow-ups and memory | Live follow-up chips are standalone questions; the composer says "Ask a new question" and "Each question is answered on its own; earlier answers aren't remembered" | Pass after fix 1 |
| Error recovery | Rate-limited request → "Too many questions in a short time" with Retry, and no demonstration answer substituted → Retry returns a Live answer with 3 doctors; model outage → "Offline demo" with "Live answers are unavailable" | Pass after fix 2 |
| Keyboard | First Tab reaches "Skip to results" with a visible focus ring; Enter on a citation opens the panel with focus in it; Close returns focus to the citation; Escape closes the request drawer and focus returns to that doctor's button (in- and out-of-network) | Pass |
| Accessibility sweep (automated) | No unnamed buttons or links, no unlabelled inputs, no duplicate IDs, no images without alt, no skipped heading levels; live region, skip link and `lang="en"` present (desktop and mobile) | Pass. This is not a WCAG audit |
| Mobile (390 px) | No horizontal overflow on the answer, cards, evidence panel or drawer; the drawer opens as a full-width sheet; Escape closes the evidence overlay | Pass |
| Console | No errors or warnings across the journey | Pass |

## Fixes made (critical demonstration issues only)

1. **Follow-ups implied conversation memory.**
   - **Problem.** Live answers offered "Compare these doctors" and "Show earlier appointments". The composer said "Ask a follow-up", and its screen-reader label said "Ask a follow-up question". Each live question is answered on its own, so these chips sent context-dependent questions to a server that has no context.
   - **Fix.** Live follow-ups are now complete questions: "Compare in-network cardiologists", "Explain my referral requirement" and "Find the earliest cardiology appointment" (`backend/app/contract.py`). In live mode, the composer placeholder and label say "Ask a new question", and the note says earlier answers aren't remembered (`scripts/results.js`).
   - **Test.** `test_follow_ups_are_standalone_questions`.
   - **Unchanged.** The offline demonstration keeps its original chips, because its scripted answers carry their own context notes and it is labelled "Offline demo".
2. **"Working…" left on an unanswered question.**
   - **Problem.** After a rate-limited or undisplayable response, the intent chip still read "Detected intent: Working…" beside "Not answered".
   - **Fix.** It now reads "Not identified" (`scripts/results.js`).

## Non-blocking findings (not fixed: outside the critical-only scope)

- **Comparison group label.** When only selected doctors are shown, the group heading changes from "In your network" to "Matches your request". The doctors are the same; the heading is just less specific.
- **Drawer cost alignment.** In the drawer's "Estimated member cost" row, the amount and its basis are centred while the "Additional estimated cost" line is not. A visual nit.
- **Rate-limit wording.** The message always says "about 60 seconds" and ignores the server's `Retry-After` value.
- **Hidden alternatives.** The out-of-network alternative is collapsed by default (a deliberate design choice). Its request button is reachable only after expanding the group, which the summary row makes clear.
- **Docked evidence panel.** At 1280–1599 px the panel is docked, not an overlay, so Escape doesn't close it; the Close button does. This is consistent with a non-modal side panel.
- **Latency.** Live answers take 3.6–7.6 s (Stage 3.4) with no streaming; the page shows a skeleton only.
- **Missing-evidence alert.** It names the gap but doesn't suggest contacting the plan; the composer note does ("Always confirm coverage with your plan").
- **Not re-tested in this stage.** Clarification questions and unsupported filters (for example language) are covered by the Stage 3.3 automated tests and live evaluation.
- **Accessibility.** No WCAG conformance audit was done: colour contrast, screen-reader announcements and zoom/reflow were not measured, so no compliance is claimed.

## Portfolio screenshots

All are in `design/reviews/stage-3.5/`:

| # | File | Shows |
|---|---|---|
| 1 | `ux-01-live-answer-desktop.png` | Live answer with sentence and tool citations, benefit cards, mode labels |
| 2 | `ux-04-compare.png` | Two selected doctors compared in the table, grouped, with sort controls |
| 3 | `ux-05-cost-drawer.png` | Out-of-network cost breakdown with the deductible assumption |
| 4 | `ux-06-simulated-request.png` | Simulated appointment request: clearly not a booking |
| 5 | `ux-07-missing-evidence.png` | Dental question: missing evidence, not an exclusion |
| 6 | `ux-08-error-recovery.png` | Rate limit with Retry and honest status |
| 7 | `ux-09-mobile-answer.png` | Mobile answer |
| 8 | `ux-12-mobile-drawer.png` | Mobile appointment sheet |

Supporting screenshots: `ux-02` (evidence panel), `ux-03` (table sorted by cost), `ux-10` (mobile cards), `ux-11` (mobile evidence). Real-model screenshots are in `design/reviews/stage-3.4/live-*.png`.

## Readiness for Phase 4

**Ready to start Phase 4 (LangGraph orchestration)**, with these carried forward:

- **Conversation memory** is the main UX gap. Phase 4 should add per-session state, so follow-ups such as comparing the doctors just shown work as conversation, and restore context-dependent follow-up chips only when that state exists.
- **Keep the existing safeguards.** Phase 4 should keep the claim validation, the degraded and offline modes, the emergency rule and the sanitized diagnostics.
- **Not deployable.** See `DEPLOYMENT_READINESS.md`.
