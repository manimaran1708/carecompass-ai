"""Answer-building steps for the live assistant (Stage 3.3, split into steps in Phase 4).

The flow itself is the LangGraph state graph in `graph.py`:

query → emergency safeguard → conversation context → question understanding (LLM)
      → semantic retrieval (ChromaDB) → provider and availability lookup (JSON)
      → deterministic costs (verified policy parameters) → grounded generation (LLM)
      → claim-support validation → frontend response contract → session update

This module keeps the pieces the graph's nodes use: the response builders and the
evidence preparation. `answer()` runs the same graph once, without a conversation.

Every result carries a `mode`:
  live       grounded answer generated and validated
  degraded   retrieval and lookups worked, but the AI explanation failed or
             couldn't be verified: facts are shown without an AI summary
  emergency  the safeguard fired: emergency guidance only
  offline    the LLM was unavailable before anything could be answered; the
             API (Stage 3.4) shows the offline demonstration instead, labelled
Nothing here ever returns a predefined mock summary.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable

from . import contract, rag, safety, tools
from .config import DATA
from .generation import Answer, Context
from .understanding import Understanding

PROVIDER_INTENTS = {"find_provider", "compare_providers", "find_availability"}
BENEFIT_INTENTS = {"find_provider", "check_coverage", "explain_referral", "estimate_cost"}
BENEFIT_TOPICS = {"coverage", "copay", "coinsurance", "deductible", "referral"}

UNSUPPORTED_TEXT = ("I can help with finding cardiologists in this fictional directory, and with plan coverage, "
                    "costs, referrals and appointment requests. I can't help with that question.")


@lru_cache(maxsize=1)
def _scenario_keys() -> frozenset[str]:
    return frozenset(json.loads((DATA / "mock-rag-response.json").read_text(encoding="utf-8"))["responses"])


def _runs(**status) -> list[dict]:
    labels = [("understand", "Understanding request"), ("coverage", "Searching plan documents"),
              ("directory", "Searching provider directory"), ("availability", "Checking appointment availability"),
              ("prepare", "Preparing answer")]
    return [{"id": i, "label": l, "status": status.get(i, "completed")} for i, l in labels if status.get(i) != "skip"]


def _follow(kind: str) -> list[dict]:
    return [{"label": l, "scenario": s} for l, s in contract.FOLLOW_UPS[kind]]


def _base(query: str, intent: str, entities: dict) -> dict:
    return {"responseId": f"LIVE-{uuid.uuid4().hex[:8]}", "query": query,
            "intent": {"name": intent, "label": contract.INTENT_LABELS.get(intent, intent), "entities": entities}}


def _finish(result: dict) -> dict:
    errs = contract.validate(result, set(_scenario_keys()))
    result["contractErrors"] = errs
    if errs:
        raise RuntimeError("response contract violated: " + "; ".join(errs[:5]))
    return result


# ---------------------------------------------------------------------------
def emergency_response(query: str, s: safety.SafetyResult) -> dict:
    r = {**_base(query, "emergency", {"matched": s.matched}),
         "status": "complete", "presentation": {"recommended": "clarification", "allowed": ["clarification"]},
         "summary": {"text": safety.EMERGENCY_TEXT, "citationIds": []},
         "blocks": [], "benefitIds": [], "providerIds": [], "followUps": [],
         "toolRuns": [{"id": "safety", "label": "Checking for urgent symptoms", "status": "completed"}],
         "mode": "emergency",
         "safety": {"level": "urgent", "note": "Limited demonstration safeguard, not a validated triage system."}}
    return _finish({"mode": "emergency", "response": r, "sources": [], "providers": [], "benefits": []})


def clarification_response(query: str, u: Understanding | None, text: str, intent: str = "unsupported") -> dict:
    r = {**_base(query, intent, {}), "status": "clarification",
         "presentation": {"recommended": "clarification", "allowed": ["clarification"]},
         "summary": {"text": text, "citationIds": []}, "blocks": [], "benefitIds": [], "providerIds": [],
         "followUps": _follow("clarify"), "toolRuns": _runs(coverage="skip", directory="skip", availability="skip"),
         "mode": "live", "grounding": {"evidenceStatus": "not_applicable"}}
    return _finish({"mode": "live", "response": r, "sources": [], "providers": [], "benefits": []})


def lookup_needed(u: Understanding, referenced: list[str] | None = None) -> bool:
    # A cost question about a specialty in the directory always needs the directory fees for a
    # deterministic estimate, whatever the model decided. Doctors referred to by the conversation do too.
    return bool(u.provider_lookup_needed or u.intent in PROVIDER_INTENTS or referenced
                or (u.intent == "estimate_cost" and u.specialty == "cardiology"))


def run_lookup(u: Understanding, params: dict, notes: list[str],
               only_ids: list[str] | None = None) -> tools.LookupResult | None:
    """Directory and availability lookup; `only_ids` keeps just the doctors a follow-up refers to."""
    if u.specialty and u.specialty != "cardiology":
        notes.append(f"This demonstration directory only lists cardiologists, so I couldn't search for "
                     f"{u.specialty} doctors.")
        return None
    lookup = tools.lookup_providers(
        "cardiology", u.network_preference, u.max_distance_km,
        u.date_from.isoformat() if u.date_from else None, u.date_to.isoformat() if u.date_to else None,
        u.earliest_requested, params)
    if only_ids:
        keep = set(only_ids)
        lookup.matches = [r for r in lookup.matches if r.provider["id"] in keep]
        lookup.alternatives = [r for r in lookup.alternatives if r.provider["id"] in keep]
    notes += lookup.notes
    return lookup


@dataclass
class Prepared:
    """Everything an answer is built from: sources, tool facts, records and the response skeleton."""
    query: str
    u: Understanding
    notes: list[str]
    lookup: tools.LookupResult | None
    retrieval_ok: bool
    relevant: list[dict]
    sources: dict[str, dict]
    facts: dict
    benefits: list[dict]
    providers: list[dict]
    base: dict
    grounding: dict
    all_sources: list[dict] = field(default_factory=list)

    def runs(self, prepare: str = "completed") -> list[dict]:
        lk = self.lookup
        return _runs(coverage="completed" if self.retrieval_ok else "failed",
                     directory="completed" if lk else "skip",
                     availability=("partial" if lk and lk.notes else "completed") if lk else "skip",
                     prepare=prepare)

    def context(self) -> Context:
        return Context(policy={sid: {"title": s_["title"], "page": s_["page"], "section": s_["section"],
                                     "text": s_["excerpt"]} for sid, s_ in self.sources.items()},
                       tools=self.facts, notes=self.notes + (self.lookup.info if self.lookup else []))


def prepare(query: str, u: Understanding, hits: list[dict], retrieval_ok: bool,
            lookup: tools.LookupResult | None, params: dict, notes: list[str]) -> Prepared:
    relevant = [h for h in hits if h["relevant"]]
    sources: dict[str, dict] = {}
    for h in relevant:
        src = contract.policy_source(h, "semantic")
        sources[src["id"]] = src

    def cite(chunk_id: str) -> str:
        """Add a policy passage fetched by parameter lookup and return its source id."""
        for s_ in sources.values():
            if s_.get("chunkId") == chunk_id:
                return s_["id"]
        src = contract.policy_source(tools.chunk_by_id(chunk_id), "parameter")
        sources[src["id"]] = src
        return src["id"]

    facts = contract.tool_facts(lookup) if lookup else {}
    if lookup:
        for r in lookup.matches + lookup.alternatives:
            if r.cost:
                for c in r.cost.evidence_chunk_ids:
                    if c:
                        cite(c)

    want_benefits = (u.intent in BENEFIT_INTENTS or BENEFIT_TOPICS & set(u.policy_topics)) and \
        (u.specialty in (None, "cardiology"))
    benefits = contract.benefit_records(params, cite) if want_benefits else []

    providers = [contract.provider_record(r) for r in (lookup.matches + lookup.alternatives)] if lookup else []
    blocks = (["benefits"] if benefits else []) + (["providers"] if lookup else [])
    pres, allowed = contract.PRESENTATION.get(u.intent, ("benefit_summary", ["benefit_summary"]))
    if not lookup:
        pres, allowed = "benefit_summary", ["benefit_summary"]
    entities = {k: v for k, v in {
        "specialty": u.specialty, "network": u.network_preference if u.network_preference != "unspecified" else None,
        "maxDistanceKm": u.max_distance_km, "dateFrom": u.date_from.isoformat() if u.date_from else None,
        "dateTo": u.date_to.isoformat() if u.date_to else None, "earliest": u.earliest_requested or None,
        "topics": u.policy_topics or None}.items() if v}
    grounding = {
        "policySourceIds": [sid for sid, s_ in sources.items() if s_["retrieval"] == "semantic"],
        "parameterSourceIds": [sid for sid, s_ in sources.items() if s_["retrieval"] == "parameter"],
        "toolSourceIds": list(facts),
        # The period actually searched. "default" = the whole availability window, used when the member
        # gave no dates; requested dates are in intent.entities.dateFrom/dateTo only.
        "searchWindow": {"from": lookup.date_from, "to": lookup.date_to,
                         "basis": "requested" if u.date_from or u.date_to else "default"} if lookup else None,
        "retrieval": [{"chunkId": h["id"], "score": h["score"], "relevant": h["relevant"]} for h in hits],
        "providerGroups": {"matches": [r.provider["id"] for r in lookup.matches] if lookup else [],
                           "alternatives": [{"id": r.provider["id"], "unmet": r.unmet} for r in lookup.alternatives]
                           if lookup else []},
    }
    base = {**_base(query, u.intent, entities), "presentation": {"recommended": pres, "allowed": allowed},
            "blocks": blocks, "benefitIds": [b["id"] for b in benefits], "providerIds": [p["id"] for p in providers],
            "followUps": _follow("provider" if lookup else "policy")}
    return Prepared(query, u, notes, lookup, retrieval_ok, relevant, sources, facts, benefits, providers, base,
                    grounding, list(sources.values()) + contract.tool_sources(facts))


def no_evidence_result(p: Prepared) -> dict:
    """No relevant policy evidence and nothing looked up: say so, don't generate."""
    text = ("I couldn't find information about this in your plan documents, so I can't answer it reliably. "
            "Please check with your plan before relying on it.")
    if not p.retrieval_ok:
        text = "I couldn't search your plan documents just now, so I can't answer this reliably. Please try again."
    r = {**p.base, "status": "partial", "summary": {"text": text, "citationIds": []}, "toolRuns": p.runs(),
         "mode": "live", "warning": " ".join(p.notes) or None,
         "grounding": {**p.grounding, "evidenceStatus": "missing" if p.retrieval_ok else "retrieval_failed"}}
    r["blocks"], r["benefitIds"] = [], []
    return _finish({"mode": "live", "response": r, "sources": [], "providers": [], "benefits": []})


def degraded_result(p: Prepared, gen_meta: dict) -> dict:
    """The AI explanation failed or couldn't be verified: show the grounded facts without it."""
    text = ("The AI explanation couldn't be checked against its sources, so it isn't shown. The plan details "
            "and doctors below come directly from your plan documents and the fictional directory.")
    cites = list(dict.fromkeys(c for b in p.benefits for c in b["citationIds"]))
    r = {**p.base, "status": "partial", "summary": {"text": text, "citationIds": cites}, "toolRuns": p.runs("partial"),
         "mode": "degraded", "warning": " ".join(p.notes) or None, "generation": gen_meta,
         "grounding": {**p.grounding, "evidenceStatus": "complete" if p.relevant else "missing"}}
    return _finish({"mode": "degraded", "response": r, "sources": p.all_sources, "providers": p.providers,
                    "benefits": p.benefits})


def answer_result(p: Prepared, ans: Answer, gen_meta: dict) -> dict:
    """A validated grounded answer, in the frontend contract."""
    sentences = [{"text": x.text, "sourceIds": list(dict.fromkeys(x.source_ids))} for x in ans.sentences]
    # A sentence saying the documents don't cover something is an evidence gap, not a supported claim:
    # a passage can't prove an absence, so its citations are dropped and the gap is reported.
    gaps = [x for x in ans.evidence_gaps if x.strip()]
    absent = [x for x in sentences if is_absence_statement(x["text"])]
    for x in absent:
        x["sourceIds"], x["kind"] = [], "evidence_gap"
        topic = absence_topic(x["text"])
        if not gaps and topic:
            gaps.append(topic)
    if absent and not gaps:
        gaps.append("the details you asked about")
    policy_cites = list(dict.fromkeys(i for x in sentences for i in x["sourceIds"] if i in p.sources))
    text = " ".join(x["text"] for x in sentences)
    warning_parts = list(p.notes)
    if gaps:
        warning_parts.append("Not found in your plan documents: " + "; ".join(gaps) + ".")
    status = "complete"
    lookup = p.lookup
    if lookup and not lookup.matches and not lookup.alternatives:
        status = "no_results"
    elif gaps or p.notes:
        status = "partial"
    r = {**p.base, "status": status, "summary": {"text": text, "citationIds": policy_cites, "sentences": sentences},
         "toolRuns": p.runs(), "mode": "live", "warning": " ".join(warning_parts) or None,
         "evidenceGaps": gaps, "generation": gen_meta,
         "grounding": {**p.grounding, "evidenceStatus": "missing" if absent and len(absent) == len(sentences)
                       else "partial" if gaps else ("complete" if p.relevant else "tools_only")}}
    benefits = p.benefits
    # Nothing in the answer is supported and the question wasn't about cardiology (e.g. dental
    # cleaning): don't show the cardiology benefit cards, which would look like an answer to it.
    if r["grounding"]["evidenceStatus"] == "missing" and p.u.specialty != "cardiology" and not lookup:
        benefits = []
        r["blocks"], r["benefitIds"] = [b for b in r["blocks"] if b != "benefits"], []
    return _finish({"mode": "live", "response": r, "sources": p.all_sources, "providers": p.providers,
                    "benefits": benefits})


def answer(query: str, llm: Callable | None = None,
           retriever: Callable = rag.retrieve,
           params_loader: Callable = tools.verify_policy_parameters) -> dict:
    """One question, no conversation: runs the LangGraph flow once without a checkpointer."""
    from .graph import run_once
    return run_once(query, llm=llm, retriever=retriever, params_loader=params_loader)


_ABSENCE = re.compile(
    r"(?:\bnot\b|n['’]t\b|\bno\b)[^.]{0,60}\b(?:available|described|mentioned|included|listed|found|addressed|"
    r"specified|stated|covered)\b[^.]{0,40}\b(?:documents?|sources?|information provided)\b"
    r"|\b(?:documents?|sources?)\b[^.]{0,30}\b(?:do not|don['’]t|does not|doesn['’]t)\s+(?:mention|describe|include|"
    r"list|address|specify|say|cover)", re.I)
_ABSENCE_TOPIC = re.compile(r"\b(?:information|details?)\s+(?:about|on|regarding|for)\s+(.+?)"
                            r"(?:\s+(?:is|are)\s+not\b|\s+in\s+(?:your|the)\b|[.,]|$)"
                            r"|\b(?:mention|describe|address|cover)\s+(.+?)[.,]", re.I)


def is_absence_statement(text: str) -> bool:
    return bool(_ABSENCE.search(text))


def absence_topic(text: str) -> str | None:
    m = _ABSENCE_TOPIC.search(text)
    return (m.group(1) or m.group(2)).strip() if m else None
