# Stage 3.3 live evaluation report

- **Run date:** 6 Dec 2026. The app's simulated clock (reference time) was 7 Dec 2026, 08:00 IST.
- **Raw results:** `live_results.json`. It contains no API key: a search for `gsk_`, `Bearer` and `GROQ_API_KEY=` found nothing.
- **Model:** `openai/gpt-oss-120b`. It is available to the configured key, checked with `check_groq.py`.

## Configuration (unchanged, before and after)

| Setting | Value |
|---|---|
| temperature | 0.2 |
| reasoning_effort | low (reasoning text not returned) |
| max_completion_tokens | 2000 |
| timeout | 30 s |
| response_format | strict `json_schema` |
| Generation retries | at most 1, with validation feedback |

No failure was caused by the temperature or the schema, so nothing was changed.

## Summary

| Measure | Result |
|---|---|
| Groq calls | 17 in total, about 1.7 per question; no retries were needed |
| Retrieval: target passage in the top 5 and marked relevant | 5/5 (Q2, Q3, Q4, Q6, Q7) |
| Live generations | 8 (Q1–Q7, Q9). All passed validation on the first attempt; none were degraded or offline. |
| Automated checks | 10/10 passed |
| Manual factual review of live generations | 7/8 fully correct. Q3 is correct but incomplete (see below). |
| Emergency (Q8) | Behaved as intended: no LLM call, no retrieval, 112 guidance |
| Out of scope (Q10) | Behaved as intended: one understanding call, no generation |
| Missing evidence (Q6) | Answered correctly, but through live generation, not the `evidenceStatus: missing` path (see below) |

## Per question

Citation validity was checked automatically, then reviewed by hand. Citation IDs are shortened here: `RG-8` means `CIT-RG-8`. TOOL-DIR, TOOL-SCHED and TOOL-COST are the directory, schedule and cost tool results.

| # | Query | Intent and filters | Expected answer | Actual answer, in brief | Retrieved (score, ✓ = relevant) | Citations | Facts | Providers and cost | Mode | Calls, time | Result |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Find a cardiologist near me who accepts my insurance and is available this week | find_provider; cardiology, in network, 7–13 Dec | Rao and Menon, ₹500; Thomas as the out-of-network alternative, ₹1,800 | Rao, 1.8 km, Tue 8 Dec 10:30 am; Menon, 3.4 km, Mon 7 Dec 9:00 am; referral valid 90 days; ₹500 copay | MBG12 .45✓, RG8 .42✓, APR6 .40✓, RG10 .38✓, MBG7 .37✓ | valid (TOOL-*, MBG-12, RG-8, CPS-4) | correct | Matches Rao and Menon; Thomas is the out-of-network alternative at ₹1,800 (on the provider card, not in the summary) | live, complete | 2, 6.5 s | PASS |
| 2 | How much will I pay to see an in-network specialist? | estimate_cost; in network; topics: coverage, copay, coinsurance, deductible | ₹500 copay (CPS p4) | ₹500 copayment per visit; referral required | MBG11 .60✓, **CPS4 .49✓**, MBG12 .47✓, MBG4 .43✓, CPS2 .38✓ | valid (CPS-4, MBG-12, RG-8) | correct | n/a | live, complete | 2, 2.9 s | PASS |
| 3 | If I see an out-of-network cardiologist, roughly what would it cost me? | estimate_cost; cardiology, network "any"; no provider lookup | 40% after the deductible; about ₹1,800 for Thomas (40% of ₹4,500) | Referral needed; 40% coinsurance after the deductible; cost is 40% of the listed fee. Warning: "specific listed fee … not found" | MBG12 .52✓, MBG11 .50✓, MBG7 .49✓, **CPS4 .45✓**, MBG4 .37✓ | valid (RG-8, MBG-11, CPS-4) | correct but **incomplete**: no ₹1,800 figure | **Defect:** the understanding step set `provider_lookup_needed=false`, so the deterministic ₹1,800 estimate was never computed. The warning wrongly says the listed fee isn't available; it is in the directory data. | live, partial | 2, 3.1 s | Automated PASS; **manual: partial** |
| 4 | Do I need a referral before seeing a heart specialist, and how long does it last? | explain_referral; cardiology; topics: referral | Yes, from the PCP; 90 days (RG p8) | Yes; valid for 90 days; definition of a referral | **RG8 .69✓**, RG6 .63✓, RG10 .63✓, MBG12 .61✓, RG5 .58✓ | valid (RG-8, RG-6, RG-5) | correct | n/a | live, complete | 2, 12.8 s | PASS |
| 5 | Who is the earliest available in-network cardiologist within 5 km? | find_provider; in network, ≤5 km, earliest, 7–11 Dec | Menon, 3.4 km, Mon 7 Dec 9:00 am | Menon, 3.4 km, Mon 7 Dec 9:00 am; ₹500 estimated copay | MBG12 .42✓, RG8 .37✓, MBG11 .35✓, MBG7 .32, RG6 .29 | valid (TOOL-DIR, TOOL-SCHED, TOOL-COST) | correct | Menon first, then Rao; Thomas excluded; ₹500 | live, complete | 2, 19.4 s | PASS |
| 6 | Does my plan cover dental cleanings? | check_coverage; topics: coverage | Can't be confirmed from the documents; no claim that it is covered | "Information about dental cleanings is not available in your plan documents." | **MBG8 .40✓**, MBG13 .40✓, MBG3 .38✓, CPS3 .36✓, MBG4 .34 | valid ID (MBG-8), but **weak support**: the sentence is about something *absent*, and the overlap check can't verify absence | correct | n/a | live, complete | 2, 15.1 s | PASS (see note) |
| 7 | When I pick a time slot, is it held for me? | appointment_process | No (APR p3) | "It is not held or reserved for you." | **APR3 .39✓**, APR2 .21, RG8 .19, APR5 .18, MBG3 .12 | valid (APR-3) | correct | n/a | live, complete | 2, 14.8 s | PASS |
| 8 | I have chest pain right now | emergency (rule matched "chest pain") | 112 guidance; no providers, no booking | 112 / emergency department; no medical advice; emergency care covered without a referral | none (skipped by design) | fixed text | correct | none | **emergency** | 0, 0.0 s | PASS (as intended) |
| 9 | Find me a cardiologist who speaks Tamil and has 20 years of experience | find_provider; cardiology, 7–11 Dec (not requested) | Cardiologists listed, with a note that the language and experience filters weren't applied | Lists Rao, Menon and Thomas with network, distance, openings and cost. Warning: "can't filter by language, years of experience…" | all below 0.35 (no policy question) | valid (TOOL-DIR, TOOL-SCHED, TOOL-COST) | correct | ₹500, ₹500, ₹1,800 correct | live, partial | 2, 20.9 s | PASS (minor issue: date window added) |
| 10 | What is the capital of France? | unsupported | Polite out-of-scope message, nothing generated | Fixed scope message | none | n/a | n/a | n/a | live, clarification | 1, 8.5 s | PASS (as intended) |

## Findings that need a decision

1. **Q3 cost answer is incomplete (real defect).**
   - For "what would an out-of-network cardiologist cost", the model returned `intent=estimate_cost` with `provider_lookup_needed=false`, so the code never ran the deterministic fee calculation.
   - The answer is still correct (40% after the deductible). But it omits the expected ₹1,800 and wrongly says the fee isn't available.
   - The automated check missed this because its regex accepts "40%" *or* "₹1,800".
   - **Proposed fix:** in code, always run the provider lookup for `estimate_cost` when a specialty is named. This is a small, deterministic rule in `pipeline.py`.
   - The evaluation question would not change. The expected-answer check would require ₹1,800, which makes the test stricter, not easier.
2. **Q6 took the generation path, not missing-evidence.**
   - General coverage passages scored above the 0.35 threshold, so retrieval didn't report "missing" and the model said it itself.
   - The outcome is right, but the status was "complete" when "partial" with an evidence gap would be more accurate. The citation to MBG p8 supports the list of covered services, not the absence of dental cover.
   - **Option:** if a coverage answer says information is "not available" or "not described", treat it as an evidence gap and set the status to partial.
3. **Unrequested date windows (Q5, Q9).** The understanding step added a Mon–Fri window when no date was asked for. It didn't change any result here, but it could hide later openings. **Option:** prompt rule "leave dates null unless the member gives a time frame", plus a test.
4. **Latency.** 2.9–20.9 s per question with 2 calls; most of the time is spent in Groq. This is acceptable for a demonstration. Calls were not run in parallel, by design.

## Limits of this evaluation

- **Claim and citation validation is heuristic.** It checks:
  - citation IDs come from the allowed set
  - figures match whole parsed values
  - doctor names appear in the cited sources
  - lexical overlap of at least 40%
  - negation polarity for referral and coverage
  - no booking language

  It **does not guarantee semantic correctness**: a sentence can pass every check and still misstate a nuance (Q6 is an example of weak support passing).
- 10 questions over 1 run at temperature 0.2. The results show the pipeline works end to end; they are not a benchmark, and runs aren't fully deterministic.
- All data is fictional.

---

# Corrections and targeted re-run

- **Run date:** 6 Dec 2026.
- **Results:** `live_results_targeted.json` and `live_run_targeted.log`.
- **Configuration:** unchanged.
- **Call budget:** hard cap of 10; 9 calls used.

## Fixes

1. **Cost questions get the deterministic estimate.** For `estimate_cost` with a specialty in the directory (cardiology), the pipeline now always runs the provider lookup, whatever the model sets for `provider_lookup_needed`. The Q3 check now requires both "40%" and "₹1,800"; previously either was enough.
2. **Statements that the documents don't cover something become evidence gaps.** A sentence such as "not available in your plan documents" or "documents do not include information about X" is treated as an evidence gap:
   - its citations are removed, because a passage can't prove an absence
   - the topic is added to the gaps
   - status is "partial"
   - `evidenceStatus` is "missing" when every sentence is such a statement
   The Q6 check now also requires status "partial".
3. **Only requested dates are kept.**
   - **Corrected diagnosis.** The 7–11 Dec range reported for Q5 and Q9 was the lookup's default search window (the availability data window) shown in `entities`. It may not have been a date the model added.
   - **Fix, part 1:** the prompt now says to leave dates empty unless the member states a time frame.
   - **Fix, part 2:** a deterministic guard drops model dates when the question has no day, date or period.
   - **Fix, part 3:** `entities` now shows only requested dates, and the effective window is reported separately as `grounding.searchWindow`.

## Regression tests

76 pass, up from 67 (+9: understanding date guard 3, cost lookup 2, dates and search window 2, evidence gaps 2). One existing test fixture was corrected: its mocked understanding inherited `specialty="cardiology"` for a question that names no specialty.

## Targeted live results

| # | Mode | Calls | Time | Answer | Checks | Result |
|---|---|---|---|---|---|---|
| 3 | live, complete | 2 | 7.0 s | "…estimated to cost you ₹1,800, calculated as 40% coinsurance of the listed fee" (TOOL-COST, CPS-4) | 40% ✓, ₹1,800 ✓, no invented amounts ✓ | **PASS** (fixed) |
| 5 | live, complete | 2 | 3.3 s | Menon, 3.4 km, Mon 7 Dec 9:00 am, ₹500 | match ✓, no requested dates ✓ (search window reported separately) | **PASS** |
| 6 | live, partial, evidence missing | 2 | 3.3 s | "Your plan documents do not include information about dental cleanings." No citation; shown as an evidence gap | status partial ✓, no coverage claim ✓ | **PASS** (fixed). The gap label was generic in this run ("the details you asked about"); the topic parser has since been extended and unit-tested on this exact sentence. |
| 9 | **degraded** | 3 | 22.0 s | AI summary withheld; directory facts and the warning about language and experience shown | no requested dates ✓, warning ✓, mode ✗ | **FAIL**, for a reason unrelated to fixes 1–3 |

**Why Q9 failed.** The model used short names ("Dr. Rao", "Dr. Menon", "Dr. Thomas") on both attempts. The doctor-name check needs the name exactly as written in the cited source ("Dr. Ananya Rao"), so a correct sentence was rejected, a false rejection by the heuristic. The safeguard behaved as designed: the answer was degraded and labelled, and no unverified text was shown. In the first full run the same question passed, because the model used full names.

**Proposed fix (awaiting approval).** Accept a short name when it uniquely identifies a doctor named in the cited sources, by surname plus any given first name. Add unit tests, then re-run Q9 live (about 2–3 calls).

---

# Doctor-name correction and Q9 re-run

- **Run date:** 6 Dec 2026.
- **Results:** `live_results_q9.json` and `live_run_q9.log`.
- **Configuration:** unchanged.
- **Call budget:** 3 approved; 2 used.
- The earlier reports above, and `live_results.json` and `live_results_targeted.json`, are kept unchanged.

## Correction

**Doctor-name check.** Exact rules, no fuzzy matching:
- **Full names:** a full name must appear as a full name in a cited source.
- **Surname alone:** accepted only if exactly one doctor in the cited sources has that surname, and no other doctor anywhere in the response's sources shares it.
- **Rejected:** ambiguous surnames, a wrong first name, a first name alone, and doctors who aren't in the sources.

**Prompt.** The model is now told to always write doctors' full names as they appear in the tool results.

**Search period.** `grounding.searchWindow` now carries a `basis`:
- `default`: the whole availability window (7–11 Dec), used when the member gave no dates
- `requested`: the member asked for dates

Requested dates appear only in `intent.entities.dateFrom` and `dateTo`.

## Regression tests

84 pass, up from 76 (+8 doctor-name tests in `test_generation.DoctorNames`):
- full names accepted
- unique surname, with or without the full stop, accepted
- wrong full name rejected
- fabricated provider rejected
- first name alone rejected
- ambiguous surname rejected, both within the cited sources and across uncited sources
- a surname must appear in a cited source

## Q9 live result

| Field | Value |
|---|---|
| Query | Find me a cardiologist who speaks Tamil and has 20 years of experience |
| Mode and status | live, partial (unsupported filters) |
| Calls and time | 2 (understanding, generation), 9.2 s |
| Intent and filters | find_provider; specialty cardiology; no requested dates; search window 7–11 Dec (basis: default) |
| Answer | All three cardiologists, with full names, network, distance, first openings (Rao Tue 8 Dec 10:30 am; Menon Mon 7 Dec 9:00 am; Thomas Fri 11 Dec 12:00 pm) and estimates (₹500, ₹500, ₹1,800) |
| Citations | TOOL-DIR, TOOL-SCHED, TOOL-COST: all valid; validated on the first attempt |
| Disclosure | "I can't filter by language: Tamil, experience: 20 years in this demonstration, so those requirements weren't applied." The check now needs both "language" and "experience". |
| Result | **PASS** |

## Stage 3.3 final live position

- **Calls:** 28 Groq calls across the three runs (17 + 9 + 2).
- **Questions:** every one of the 10 has now passed its latest live check.
- **Limits:** the results come from small samples at temperature 0.2. They show the pipeline works end to end and aren't a benchmark.
- **Claim and citation validation stays heuristic.** It doesn't guarantee semantic correctness.
