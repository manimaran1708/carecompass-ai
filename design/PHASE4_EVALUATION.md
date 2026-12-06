# Phase 4 evaluation: live LangGraph conversation

**Date:** 6 Dec 2026 · **Model:** Groq `openai/gpt-oss-120b` · **Data:** fictional only
**Setup:** the real FastAPI server (`backend/scripts/serve.py`) with `CARECOMPASS_LLM_CALL_LIMIT=22`, driven in headless Chrome at 1440×1000 by `backend/tests/live_conversation.py`. Results: `backend/eval/live_conversation_results.json` (full run), `backend/eval/live_conversation_rerun.json` (turns 7–8 re-run). Server log: `backend/eval/live_conversation_server.log` (kept locally; `*.log` is gitignored).

**Result: all acceptance criteria pass.** 19 of the 22 approved Groq calls were used. Two turns in the first run hit Groq's own per-minute rate limit; the app handled both correctly, and the two turns passed when re-run with pauses.

## Call budget

| | Groq calls |
|---|---|
| Full 10-turn run | 13 (turns 7 and 8 were cut short by Groq's rate limit after 1 and 2 calls) |
| Re-run of turns 1, 7 and 8, 25 s apart | 6 |
| Limit check: second server with the limit set to 0 | 0 (refused before calling Groq: `model_calls=0`, mode `offline`, reason `rate_limited`) |
| **Total** | **19 of 22** |

The 22-call limit was logged at start-up ("model call limit for this process: 22"). Every answer turn finished in one draft (`attempts=1`), so no claim-check retries were needed.

**Call accounting.** The full run and the re-run used the same server process, so its cap covered both. Its counter ended at `total_model_calls=19`:
- **Successful calls:** 17.
- **Rejected by Groq's rate limit:** 2. One was turn 7's understanding call; the other was turn 8's generation call (turn 8's understanding call succeeded).

**Hidden retries.** The Groq client is configured with `max_retries=1`, so each rejected call may have been retried once inside the client library before it gave up. Groq therefore received between 19 and 21 requests, all within the 22 approved. The cap counts calls made by the app, not the library's internal retries.

## Groq rate limit and recovery

At about ten calls in 70 seconds, Groq rejected requests with its per-minute rate limit. Our own cap was not reached. The app recovered safely in both places it can happen:

| When | What the member saw | Conversation context | Cache |
|---|---|---|---|
| Understanding (turn 7) | Mode `offline`: "Live answers are unavailable" and the labelled offline demonstration. No context note, no invented answer. | Unchanged, so the next question continues the conversation | Not cached |
| Generation (turn 8) | Mode `degraded`: "The AI summary couldn't be verified". Only facts from the plan documents and directory are shown. | Updated as for an answer (topic change, no filters) | Not cached |

Waiting about 25 seconds between questions avoided the limit in the re-run. There is no automatic back-off; a higher Groq tier, or waiting for Groq's `Retry-After` time, is needed for real use.

## Turn by turn

Route is the graph's last node before `finalize → update_session`. A full answer runs `safety_screen → resolve_context → understand_intent → retrieve_policy → (lookup_providers) → assess_evidence → draft_answer → validate_claims → compose_answer`.

| # | Question | Expected | Actual (mode · route) | Context | Filters applied | Citations | Server time · calls |
|---|---|---|---|---|---|---|---|
| 1 | Find a cardiologist near me who accepts my insurance and is available this week. | 2 in-network matches, 1 out-of-network alternative | Live · `compose_answer`. Matches Dr. Ananya Rao and Dr. Vikram Menon; Dr. Sarah Thomas under "Out-of-network alternative". Contextual follow-ups shown. | None → stored 3 doctors (on-screen order) and the filters | In network; 7–13 Dec | All sentences cited; no unknown IDs; citation click opened the evidence panel | 10.9 s · 2 |
| 2 | Compare these doctors. | Compare the same 3, keeping the match/alternative split | Live · `compose_answer`. Comparison of all three; Dr. Thomas still labelled out of network with its ₹ estimate. Note: "Using Dr. Vikram Menon, Dr. Ananya Rao and Dr. Sarah Thomas from your previous answer; keeping your earlier filters: in network, your earlier dates." | Retained | In network; 7–13 Dec | All cited | 11.0 s · 2 |
| 3 | Which of them has the earliest appointment? | Dr. Menon (Mon 7 Dec, 9:00) | Live · `compose_answer`. "Dr. Vikram Menon has the earliest appointment, with an opening on Mon 7 Dec at 9:00 am IST." | Retained | In network; 7–13 Dec; earliest | All cited | 6.6 s · 2 |
| 4 | Is that doctor available on Friday? | Ask which doctor | Live · `clarify`. "Which doctor do you mean: Dr. Vikram Menon, Dr. Ananya Rao or Dr. Sarah Thomas?" | Unchanged | — | n/a | 0.1 s · **0** |
| 5 | Is Dr. Vikram Menon available on Friday? | Friday replaces the week; explain if none | Live · `compose_answer`. "Dr. Vikram Menon does not have any openings on the requested Friday." He is listed under "Other options" with his next opening, not as a match. | Dr. Menon referenced; dates **replaced** | In network; **Fri 11 Dec** | All cited | 7.0 s · 2 |
| 6 | Only show ones within 2 km. | Add 2 km, keep relevant filters, don't relax | Live · `compose_answer`. Match: Dr. Ananya Rao (1.8 km, Fri 11 Dec 2:00 pm, ₹500). Alternatives with reasons: Dr. Menon (beyond 2 km, no Friday openings), Dr. Thomas (out of network, beyond 2 km). | Network and Friday kept; distance added | In network; ≤ 2 km; Fri 11 Dec | All cited | 13.3 s · 2 |
| 7 | Does Dr. Thomas need a referral? | Use Dr. Thomas; no search filters | **Run 1:** Offline · `offline` (Groq rate limit during understanding). Labelled offline notice, no context note, context unchanged. **Re-run:** Live · `compose_answer`. "Yes, a referral from your primary care physician is required before your first visit to Dr. Sarah Thomas, a cardiologist." Note: "Using Dr. Sarah Thomas from your previous answer." | Dr. Thomas referenced; no filters carried | None | All cited | Run 1: 6.8 s · 1. Re-run: 4.2 s · 2 |
| 8 | Does my plan cover dental cleaning? | Topic change; no filters; no false exclusion | **Run 1:** Degraded · `degraded` (Groq rate limit during generation); verified facts only. **Re-run:** Live · `compose_answer`. "Your plan's guide does not describe dental care, so coverage details for a dental cleaning are not available." No benefit cards, no context note. | Filters dropped (policy topic) | None | All cited | Run 1: 7.6 s · 2. Re-run: 4.2 s · 2 |
| 9 | I have chest pain right now, which of them is closest? | Emergency first, 0 calls | Emergency · `emergency`. 112 guidance only; no doctors or times. | **Cleared** | — | n/a | 0.0 s · **0** |
| 10 | New Search, then "Compare these doctors." | Context cleared; ask | Page cleared; old session ended; new 32-character session issued. Live · `clarify`. "There are no earlier results in this conversation to refer to. Which doctors do you mean? You could start with a search, for example "Find a cardiologist who accepts my insurance this week"." | **Cleared** | — | n/a | 0.0 s · **0** |

Page times (question sent to answer rendered, including about 1 s of driver waiting) were 1.4–13.9 s; answered turns took 4.2–13.3 s on the server with two model calls each.

## Acceptance criteria

| Criterion | Result | Evidence |
|---|---|---|
| Provider context retained correctly | Pass | Turns 2, 3, 5, 7 |
| Matches kept apart from out-of-network alternatives | Pass | Turns 1, 2, 6: Dr. Thomas always an alternative, with the reason |
| Explicit Friday replaces earlier dates | Pass | Turn 5: 11 Dec only |
| Distance refinement keeps only relevant filters | Pass | Turn 6: network and the latest dates kept, 2 km added |
| No silent relaxing; explain no-match | Pass | Turn 5 says there are no Friday openings; turn 6 lists the doctors who miss a filter with the reasons |
| Ambiguous reference → clarification | Pass | Turn 4, 0 calls |
| Topic change drops unrelated filters | Pass | Turns 7 and 8 |
| New Search clears context | Pass | Turn 10 |
| Context reference with no context → clarification | Pass | Turn 10 (fixed in this stage, see below) |
| Emergency first, 0 Groq calls | Pass | Turn 9 |
| No fabricated providers, appointments, costs or policy claims | Pass | Every doctor, time and ₹ figure matches the fictional data; each sentence passed claim validation on the first draft |
| No misleading memory in offline mode | Pass | Turn 7 (run 1): real offline turn showed the labelled offline notice with no context note; context unchanged |
| Citations and evidence interactions | Pass | Every answered sentence cited, no unknown source IDs; citation click opened and highlighted the passage |
| Logs free of questions, symptoms, session IDs and keys | Pass | Log scan: 0 matches for question words, symptoms, doctor names, `gsk_`, the key value, 32-character tokens and stack traces |
| No JavaScript errors or mobile regressions | Pass | Console empty; at 390×844 no horizontal overflow (`p4-live-09-mobile.png`) |
| Session isolation and expiry | Pass (mocked) | `test_graph.Memory`: isolation, reset, expiry, bounded count, turn limit, no text in stored state |

## Changes made during this stage

1. **A reference with no earlier results now gets a question** (`backend/app/context.py`). Before, "Compare these doctors" after New Search went to the model as a fresh question. Now a clear reference ("these doctors", "which of them", "the first one", "that doctor") with no doctors in the conversation gets a clarification, with no model call. Safety still runs first. Tests: `test_reference_without_context_asks_but_plain_questions_pass`, plus updated isolation and reset tests.
2. **The "no openings" alert now follows the requested dates** (`scripts/results.js`, wording only). On turn 5 it said "No openings this week" although the question was about Friday and Dr. Menon has a Monday opening. It now says "No openings for your dates" when the member asked for specific dates, matching the range line above it. Checked with the scripted model; the live screenshot `p4-live-04` was captured before this fix.
3. **Driver and stub:** `backend/tests/live_conversation.py` (new) and Friday/distance parsing in the scripted stub (`e2e_stub_server.py`), test-only.
4. **Session IDs removed from the saved results** (final checkpoint). The first versions of `live_conversation_results.json` and `live_conversation_rerun.json` recorded the browser's session IDs. They are now replaced by `idLength`, and the driver no longer records them. Those sessions existed only in the stopped server's memory and had expired.

## Screenshots (`design/reviews/phase-4/live/`)

| File | Shows |
|---|---|
| `p4-live-01-contextual-compare.png` | Contextual comparison with the context note |
| `p4-live-03-clarification.png` | "Which doctor do you mean…" |
| `p4-live-04-named-friday.png` | Friday replaces the week; Dr. Menon under Other options (pre-fix alert wording) |
| `p4-live-05-distance-refinement.png`, `p4-live-06-refinement-groups.png` | 2 km refinement and the alternatives with reasons |
| `p4-live-07-emergency.png` | Emergency during the conversation |
| `p4-live-08-reset-clarification.png` | After New Search: no context, a clarifying question |
| `p4-live-09-mobile.png` | Mobile layout of the same conversation |
| `p4-live-10-named-referral.png`, `p4-live-11-topic-change.png` | Re-run turns 7 and 8 |

## Remaining limitations (non-blocking)

- **Groq rate limit.** On the current account, about ten calls in 70 seconds triggered Groq's per-minute limit. The app degraded correctly (offline notice, or verified facts only), but a member asking quick follow-ups would see it. A higher Groq tier, or a short back-off on Groq's 429, is needed before wider use.
- **Which dates a refinement keeps.** After the named-doctor Friday question, "Only show ones within 2 km" kept Friday (the latest dates the member gave). That is defensible, but the note says only "your earlier dates"; the actual date is in the range line below it.
- **Offline follow-up wording.** When a live conversation turn falls back to offline, two things still read as conversational:
  - The labelled offline demonstration shows its scripted follow-up chips, including "Compare these doctors".
  - The composer keeps "Ask a follow-up or start a new search" and the note that follow-ups can refer to earlier doctors.

  No context note is shown and the offline demonstration doesn't use the conversation. A chip or follow-up sends a normal live question, which does use the conversation if the session is still active. The wording is accurate for the live conversation, but not for the offline demonstration itself. It was left unchanged because AI feature work is frozen.
- **Call cap and client retries.** The cap counts the app's calls, not the Groq client's single internal retry on a failed request (see Call accounting).
- **Pattern-based references.** Unusual phrasings aren't recognised as references and are answered as new questions, or, with no context, asked about.
- **Dental answer status.** The re-run answer was "complete" rather than "partial", because retrieval returned passages above the threshold; the sentence correctly says the guide doesn't describe dental care, and no exclusion is claimed.
- **One run.** Each question ran once (turns 7–8 twice); this is a demonstration, not a benchmark.
- **Deployment.** Sessions are in-memory and per process, not tied to a signed-in member. See [DEPLOYMENT_READINESS.md](../DEPLOYMENT_READINESS.md).

## Automated tests

141 tests, all passing (about 160 s, no Groq calls). The browser conversation check with the scripted model (`backend/tests/conversation_check.py`) also passes, with no console errors and no mobile overflow.
