"""Test-only launcher: the real server and pipeline with a scripted stand-in for
Groq, for browser checks without API calls. Not used in production.

Run:  .venv\\Scripts\\python backend\\tests\\e2e_stub_server.py [port]

Question keywords choose the path:
  "referral"            policy answer (explain_referral)
  "cost" / "cover"      cost or coverage answer
  "degraded"            generation keeps failing validation → degraded mode
  "offline"             the model API fails → offline (demonstration fallback)
  "capital"             unsupported question
  "dental"              coverage question the plan documents don't answer
  otherwise             provider search ("this week" sets dates; "insurance" → in network)
Grounded answers copy one sentence from each of the first sources verbatim, so
they pass the same claim validation as real answers.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.llm import LLMError  # noqa: E402


def understanding(q: str) -> dict:
    t = q.lower()
    u = {"intent": "find_provider", "specialty": "cardiology", "network_preference": "unspecified",
         "max_distance_km": None, "date_from": None, "date_to": None, "earliest_requested": False,
         "provider_lookup_needed": True, "policy_topics": [], "unsupported_constraints": [],
         "needs_clarification": False, "clarification_question": None}
    if "offline" in t:
        raise LLMError("api_error", "stub: simulated outage")
    if "capital" in t:
        u.update(intent="unsupported", specialty=None, provider_lookup_needed=False)
    elif "dental" in t:
        u.update(intent="check_coverage", specialty=None, provider_lookup_needed=False, policy_topics=["coverage"])
    elif "referral" in t:
        u.update(intent="explain_referral", provider_lookup_needed=False, policy_topics=["referral"])
    elif "cost" in t or "cover" in t:
        u.update(intent="estimate_cost", network_preference="any", provider_lookup_needed=False,
                 policy_topics=["copay", "coinsurance"])
    if "compare" in t and u["intent"] == "find_provider":
        u["intent"] = "compare_providers"
    if "earliest" in t or "soonest" in t:
        u.update(earliest_requested=True, intent="find_availability" if u["intent"] == "find_provider" else u["intent"])
    if "insurance" in t or "in-network" in t:
        u["network_preference"] = "in_network"
    if "friday" in t:                                  # Phase 4: an explicit day replaces earlier dates
        u.update(date_from="2026-12-11", date_to="2026-12-11",
                 intent="find_availability" if u["intent"] == "find_provider" else u["intent"])
    if m := re.search(r"within (\d+) ?km", t):
        u["max_distance_km"] = float(m[1])
    if "this week" in t:
        u.update(date_from="2026-12-07", date_to="2026-12-13")
    if "tamil" in t:
        u["unsupported_constraints"] = ["language: Tamil"]
    return u


def grounded(prompt: str) -> dict:
    question = re.search(r'Member question: """(.*)"""', prompt, re.S).group(1).lower()
    blocks = re.findall(r"^\[([A-Z]+-[A-Z0-9-]+)\][^\n]*\n(.+?)(?=\n\n\[|\n\nTool results|\n\nLimitations|\Z)",
                        prompt, re.S | re.M)
    if "degraded" in question:
        return {"sentences": [{"text": "A referral is required.", "source_ids": ["CIT-FAKE-1"]}], "evidence_gaps": []}
    if "dental" in question:
        first = blocks[0][0] if blocks else "CIT-MBG-8"
        return {"sentences": [{"text": "Information about dental cleaning is not available in your plan documents.",
                               "source_ids": [first]}], "evidence_gaps": []}
    sentences = []
    # two plan passages and, when there is one, a tool result (so tool citations are exercised too)
    chosen = [b for b in blocks if not b[0].startswith("TOOL")][:2] + [b for b in blocks if b[0].startswith("TOOL")][:1]
    for sid, text in chosen:
        lines = [ln.strip("- ").strip() for ln in text.strip().splitlines() if ln.strip()]
        line = lines[1] if sid.startswith("TOOL") and len(lines) > 1 else lines[0]
        first = re.split(r"(?<!Dr)\. ", line)[0].rstrip(".") + "."
        sentences.append({"text": first[:380], "source_ids": [sid]})
    return {"sentences": sentences or [{"text": "No sources.", "source_ids": []}], "evidence_gaps": []}


class StubLLM:
    model = "stub (no API calls)"

    def __init__(self):
        self.question = ""

    def __call__(self, prompt, schema_name, schema):
        if schema_name == "query_understanding":
            q = re.search(r'Member question: """(.*)"""', prompt, re.S).group(1)
            return understanding(q)
        return grounded(prompt)


def main():
    import uvicorn
    from backend.app.server import create_app
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    uvicorn.run(create_app(StubLLM(), rate_limit=100), host="127.0.0.1", port=port, server_header=False,
                access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
