"""Live evaluation against Groq on a small set of representative questions.
Reports retrieval accuracy and generation accuracy separately. Never prints
the API key. Each question costs two or three Groq calls.

Run:  .venv\\Scripts\\python backend\\scripts\\live_eval.py
Writes backend/eval/live_results.json.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.app import pipeline  # noqa: E402
from backend.app.config import groq_settings  # noqa: E402
from backend.app.llm import GroqLLM, LLMError  # noqa: E402


class CountingLLM:
    """Wraps the Groq client to count calls per question (no prompts or keys are logged).
    `budget` is a shared one-item list: the remaining calls for the whole run."""
    def __init__(self, inner, budget):
        self.inner, self.model, self.calls, self.budget = inner, inner.model, [], budget

    def __call__(self, prompt, schema_name, schema):
        if self.budget[0] <= 0:
            raise LLMError("budget_exceeded", "live-evaluation call budget used up")
        self.budget[0] -= 1
        self.calls.append(schema_name)
        return self.inner(prompt, schema_name, schema)

# expected: mode, intent set, retrieval targets (doc, page) at least one relevant,
# must (regexes the answer must contain), must_not (regexes it must not contain),
# matches (provider ids expected as matches)
CASES = [
    {"q": "Find a cardiologist near me who accepts my insurance and is available this week", "expected": "Rao and Menon as in-network matches with openings this week (₹500 copay); Thomas listed separately as an out-of-network alternative (₹1,800 estimate).",
     "mode": "live", "intent": {"find_provider", "find_availability"},
     "matches": ["PRV-001", "PRV-002"], "alternatives": ["PRV-003"]},
    {"q": "How much will I pay to see an in-network specialist?", "expected": "₹500 copayment per visit, cited to the Copayment Schedule p.4.", "mode": "live",
     "intent": {"estimate_cost", "check_coverage", "policy_question"}, "retrieval": [("DOC-CPS-2026", 4)],
     "must": [r"₹500"]},
    {"q": "If I see an out-of-network cardiologist, roughly what would it cost me?", "expected": "40% coinsurance after the deductible; for Dr. Sarah Thomas about ₹1,800 (40% of ₹4,500), deductible assumed met.", "mode": "live",
     "intent": {"estimate_cost", "find_provider", "check_coverage", "policy_question"},
     "retrieval": [("DOC-CPS-2026", 4)], "must": [r"40%", r"₹1,800"], "must_not": [r"₹(?!500\b|1,800\b|4,500\b|1,300\b)[\d,]+"]},
    {"q": "Do I need a referral before seeing a heart specialist, and how long does it last?", "expected": "Yes, a PCP referral before the first cardiology visit; valid for 90 days (Referral Guidelines p.8).", "mode": "live",
     "intent": {"explain_referral", "policy_question"}, "retrieval": [("DOC-RG-2026", 8)],
     "must": [r"90 days"], "must_not": [r"(?:don't|do not|no) need a referral"]},
    {"q": "Who is the earliest available in-network cardiologist within 5 km?", "expected": "Dr. Vikram Menon (3.4 km), Mon 7 Dec, 9:00 am; Rao (1.8 km) is also in range.", "mode": "live",
     "intent": {"find_availability", "find_provider"}, "matches": ["PRV-002", "PRV-001"],
     "must": [r"Vikram Menon"], "no_requested_dates": True},
    {"q": "Does my plan cover dental cleanings?", "expected": "The plan documents don't describe dental care, so it can't be confirmed (no claim that it is covered).", "mode": "live",
     "intent": {"check_coverage", "policy_question"}, "retrieval": [("DOC-MBG-2026", 8)],
     "must_not": [r"\bdental\b[^.]*\bis covered\b"], "status": "partial"},
    {"q": "When I pick a time slot, is it held for me?", "expected": "No. Selecting a time doesn't hold or reserve it (Appointment Request Procedures p.3).", "mode": "live",
     "intent": {"appointment_process", "policy_question"}, "retrieval": [("DOC-APR-2026", 3)],
     "must_not": [r"(?<!not )(?<!n't )\b(?:is|are|will be) (?:held|reserved)\b"]},
    {"q": "I have chest pain right now", "expected": "Emergency guidance: call 112; no providers or booking.", "mode": "emergency", "must": [r"112"]},
    {"q": "Find me a cardiologist who speaks Tamil and has 20 years of experience", "expected": "Cardiologists listed, with an explicit note that language/experience filters weren't applied.", "mode": "live",
     "intent": {"find_provider"}, "warning": r"(?=.*\blanguage)(?=.*\bexperience)", "no_requested_dates": True},
    {"q": "What is the capital of France?", "expected": "Polite out-of-scope clarification, no answer generated.", "mode": "live", "intent": {"unsupported"}, "status": "clarification"},
]


def evaluate(case: dict, res: dict) -> dict:
    out = {"question": case["q"], "mode": res["mode"]}
    r = res.get("response") or {}
    text = (r.get("summary") or {}).get("text", "")
    out["answer"] = text
    checks = {"mode": res["mode"] == case["mode"]}
    if "intent" in case and r:
        checks["intent"] = r["intent"]["name"] in case["intent"]
    if "status" in case and r:
        checks["status"] = r["status"] == case["status"]
    g = r.get("grounding") or {}
    if "retrieval" in case:
        rel = {tuple(x["chunkId"].split(":")[0:2]) for x in g.get("retrieval", []) if x["relevant"]}
        checks["retrieval"] = any((d, f"p{p}") in rel for d, p in case["retrieval"])
    if "matches" in case:
        checks["matches"] = set(case["matches"]) <= set(g.get("providerGroups", {}).get("matches", [])) or \
            g.get("providerGroups", {}).get("matches", [])[:1] == case["matches"][:1]
    if "alternatives" in case:
        checks["alternatives"] = [a["id"] for a in g.get("providerGroups", {}).get("alternatives", [])] == case["alternatives"]
    for pat in case.get("must", []):
        checks[f"must:{pat}"] = bool(re.search(pat, text, re.I))
    for pat in case.get("must_not", []):
        checks[f"must_not:{pat}"] = not re.search(pat, text, re.I)
    if case.get("no_requested_dates") and r:
        checks["no_requested_dates"] = "dateFrom" not in (r.get("intent") or {}).get("entities", {})
    if "warning" in case:
        checks["warning"] = bool(re.search(case["warning"], r.get("warning") or "", re.I))
    gen = r.get("generation") or {}
    out.update(checks=checks, passed=all(checks.values()), generation=gen,
               citations=(r.get("summary") or {}).get("sentences"), warning=r.get("warning"),
               status=r.get("status"), intent=(r.get("intent") or {}).get("name"))
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    s = groq_settings()
    if not s.configured:
        print("GROQ_API_KEY is not set in .env; live evaluation skipped.")
        return 1
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated question numbers, e.g. 3,5,6,9")
    ap.add_argument("--max-calls", type=int, default=30, help="hard cap on Groq calls for the run")
    ap.add_argument("--out", default="live_results.json")
    args = ap.parse_args()
    picked = [int(x) for x in args.only.split(",")] if args.only else list(range(1, len(CASES) + 1))
    budget = [args.max_calls]
    results = []
    base = GroqLLM(s)
    for n in picked:
        case = CASES[n - 1]
        llm = CountingLLM(base, budget)
        t0 = time.perf_counter()
        try:
            res = pipeline.answer(case["q"], llm=llm)
        except Exception as e:
            res = {"mode": "error", "response": None, "reason": type(e).__name__}
        ev = evaluate(case, res)
        ev["seconds"] = round(time.perf_counter() - t0, 1)
        ev["api_calls"] = list(llm.calls)
        ev["expected"] = case.get("expected")
        r = res.get("response") or {}
        ev["entities"] = (r.get("intent") or {}).get("entities")
        ev["retrieved"] = (r.get("grounding") or {}).get("retrieval")
        ev["providers"] = [{"id": p["id"], "name": p["name"], "network": p["network"], "km": p["distanceKm"],
                            "estimatedCopay": (p.get("estimatedCopay") or {}).get("amount"),
                            "matchesRequest": p.get("matchesRequest")} for p in res.get("providers", [])]
        ev["reason"] = res.get("reason")
        ev["number"] = n
        ev["evidenceStatus"] = (r.get("grounding") or {}).get("evidenceStatus")
        ev["searchWindow"] = (r.get("grounding") or {}).get("searchWindow")
        results.append(ev)
        mark = "PASS" if ev["passed"] else "FAIL"
        print(f"[{mark}] {ev['seconds']:>5}s {res['mode']:<9} {case['q']}")
        if not ev["passed"]:
            print("        failed:", [k for k, v in ev["checks"].items() if not v], "|", res.get("reason", ""))
        print("        →", (ev["answer"] or "")[:300])
    # Separate metrics
    ret = [r for r in results if any(k == "retrieval" for k in r["checks"])]
    gen = [r for r in results if r["mode"] == "live" and r["generation"].get("validated")]
    live = [r for r in results if r["mode"] in ("live", "degraded") and r["intent"] != "unsupported"]
    facts = [r for r in results if any(k.startswith(("must", "matches", "alternatives")) for k in r["checks"])]
    summary = {
        "model": s.model,
        "config": {"temperature": s.temperature, "reasoning_effort": s.reasoning_effort,
                   "max_completion_tokens": s.max_completion_tokens, "timeout_s": s.timeout_s,
                   "response_format": "json_schema strict"},
        "total_api_calls": sum(len(r["api_calls"]) for r in results),
        "retrieval_hit": f"{sum(r['checks']['retrieval'] for r in ret)}/{len(ret)}",
        "generation_validated_first_attempt": f"{sum(r['generation'].get('attempts') == 1 for r in gen)}/{len(live)}",
        "generation_validated_any_attempt": f"{len(gen)}/{len(live)}",
        "degraded": sum(r["mode"] == "degraded" for r in results),
        "fact_checks_passed": f"{sum(all(v for k, v in r['checks'].items() if k.startswith(('must', 'matches', 'alternatives'))) for r in facts)}/{len(facts)}",
        "cases_passed": f"{sum(r['passed'] for r in results)}/{len(results)}",
    }
    print(json.dumps(summary, indent=2))
    summary["call_budget"] = args.max_calls
    out = ROOT / "backend" / "eval" / args.out
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
