"""Map pipeline results onto the existing frontend response contract
(data/mock-rag-response.json, validated by validateResponse/validateData in
scripts/results.js), and validate the result the same way."""
from __future__ import annotations

from datetime import datetime

from .config import REFERENCE_TIME
from .tools import LookupResult, PolicyParam, ProviderResult, UNMET_LABELS, member_data

DOC_ABBR = {"DOC-MBG-2026": "MBG", "DOC-CPS-2026": "CPS", "DOC-RG-2026": "RG", "DOC-APR-2026": "APR"}
INTENT_LABELS = {
    "find_provider": "Find a provider", "compare_providers": "Compare providers",
    "find_availability": "Find availability", "check_coverage": "Check coverage",
    "explain_referral": "Explain a benefit rule", "estimate_cost": "Estimate a cost",
    "appointment_process": "Appointment requests", "policy_question": "Plan question",
    "unsupported": "Not supported in this prototype", "emergency": "Urgent symptoms",
}
PRESENTATION = {
    "find_provider": ("provider_cards", ["provider_cards", "comparison_table"]),
    "find_availability": ("provider_cards", ["provider_cards", "comparison_table"]),
    "compare_providers": ("comparison_table", ["comparison_table", "provider_cards"]),
}
FOLLOW_UPS = {  # existing scenario keys, so the current UI can run them
    # Live answers have no conversation memory, so each label is a complete question on its own
    # ("Compare these doctors" would imply the previous answer is remembered).
    "provider": [("Compare in-network cardiologists", "compare_providers"),
                 ("Explain my referral requirement", "explain_referral"),
                 ("Find the earliest cardiology appointment", "earlier_appointments")],
    "policy": [("Find a cardiologist", "find_cardiologist"), ("Explain my referral requirement", "explain_referral")],
    "clarify": [("Find a cardiologist", "find_cardiologist"), ("Does my insurance cover cardiology?", "coverage_check")],
    # Phase 4: only offered when the conversation remembers the doctors just shown (live sessions)
    "provider_context": [("Compare these doctors", "compare_providers"),
                         ("Which of them has the earliest appointment?", "earlier_appointments"),
                         ("Explain my referral requirement", "explain_referral")],
}
PRESENTATIONS = ["provider_cards", "comparison_table", "benefit_summary", "clarification"]
STATUSES = ["complete", "partial", "no_results", "clarification", "error"]
RUN_STATUSES = ["pending", "loading", "completed", "partial", "failed"]


def source_id_for(chunk: dict) -> str:
    base = f"CIT-{DOC_ABBR.get(chunk['document_id'], chunk['document_id'])}-{chunk['page']}"
    return base if not chunk.get("chunk_index") else f"{base}-{chunk['chunk_index']}"


def policy_source(chunk: dict, how: str) -> dict:
    return {
        "id": source_id_for(chunk), "kind": "policy_document", "title": chunk["title"], "page": chunk["page"],
        "section": chunk["section_label"], "excerpt": chunk["text"], "documentId": chunk["document_id"],
        "effectiveDate": chunk["effective_date"], "chunkId": chunk["id"], "retrieval": how,
        **({"score": chunk["score"]} if "score" in chunk else {}),
    }


def when(iso: str) -> str:
    d = datetime.fromisoformat(iso)
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b')}, {d.strftime('%I:%M %p').lstrip('0').lower()}"


def money(n: int) -> str:
    return f"₹{n:,}"


# ---------------------------------------------------------------------------
# Tool facts (text given to the LLM and shown as tool evidence)
# ---------------------------------------------------------------------------
def tool_facts(lookup: LookupResult) -> dict[str, str]:
    m = member_data()
    rows = lookup.matches + lookup.alternatives
    if not rows:
        return {"TOOL-DIR": f"Provider directory (fictional): no {lookup.specialty or ''} doctors are listed near "
                            f"{m['searchArea']}.".replace("  ", " ")}
    d_lines, s_lines, c_lines = [], [], []
    for r in rows:
        p = r.provider
        status = "matches your request" if not r.unmet else "alternative: " + ", ".join(UNMET_LABELS[u] for u in r.unmet)
        d_lines.append(f"- {p['name']}, {p['specialty']} ({p['subspecialty']}), {p['clinic']}, {p['area']}: "
                       f"{p['distanceKm']} km away, {'in network' if p['network'] == 'in_network' else 'out of network'}"
                       f", referral {'required' if p['referralRequired'] else 'not required'}. Status: {status}.")
        if r.slots_in_range:
            s_lines.append(f"- {p['name']}: earliest opening {when(r.slots_in_range[0])} IST; "
                           f"{len(r.slots_in_range)} opening{'s' if len(r.slots_in_range) != 1 else ''} in the requested dates.")
        else:
            s_lines.append(f"- {p['name']}: no openings in the requested dates.")
        c = r.cost
        if c and c.available and c.method == "copay":
            c_lines.append(f"- {p['name']} (in network): estimated {money(c.amount)} in-network copay per visit.")
        elif c and c.available:
            extra = f" That is {money(c.extra_vs_in_network)} more than the in-network copay." if c.extra_vs_in_network else ""
            c_lines.append(f"- {p['name']} (out of network): estimated {money(c.amount)} member cost = "
                           f"{round(c.rate * 100)}% coinsurance × {money(c.listed_fee)} listed fee, assuming the "
                           f"deductible is already met.{extra}")
        elif c:
            c_lines.append(f"- {p['name']}: cost estimate unavailable. {c.uncertainty}")
    span = f"{lookup.date_from} to {lookup.date_to}"
    facts = {
        "TOOL-DIR": f"Provider directory (fictional) as of 7 Dec 2026, search area {m['searchArea']}:\n" + "\n".join(d_lines),
        "TOOL-SCHED": f"Appointment openings (fictional) as of 7 Dec 2026, 8:00 am IST, for {span}. Showing a time "
                      f"does not reserve it.\n" + "\n".join(s_lines),
    }
    if c_lines:
        facts["TOOL-COST"] = ("Cost estimates calculated by CareCompass from the Copayment Schedule and directory "
                              "fees (illustrative):\n" + "\n".join(c_lines))
    return facts


TOOL_TITLES = {"TOOL-DIR": ("Provider directory search", "provider_directory.search"),
               "TOOL-SCHED": ("Appointment availability", "scheduling.availability"),
               "TOOL-COST": ("Cost estimate (calculated)", "cost.estimate")}


def tool_sources(facts: dict[str, str]) -> list[dict]:
    return [{"id": sid, "kind": "tool_result", "title": TOOL_TITLES[sid][0], "tool": TOOL_TITLES[sid][1],
             "excerpt": text, "retrievedAt": REFERENCE_TIME.isoformat()} for sid, text in facts.items()]


# ---------------------------------------------------------------------------
# Providers and benefits in the frontend shape
# ---------------------------------------------------------------------------
def provider_record(r: ProviderResult) -> dict:
    p, c = r.provider, r.cost
    rec = {k: v for k, v in p.items() if k not in ("listedConsultationFee", "sourceId")}
    rec["availability"] = r.all_slots
    rec["sourceIds"] = ["TOOL-DIR", "TOOL-SCHED"] + (["TOOL-COST"] if c else [])
    rec["matchesRequest"] = not r.unmet
    rec["unmetConstraints"] = r.unmet
    if c and c.available:
        rec["estimatedCopay"] = {"amount": c.amount, "currency": c.currency}
        rec["costBasis"] = c.basis
        if c.method == "coinsurance":
            rec["costEstimate"] = {"method": "coinsurance", "rate": c.rate,
                                   "listedFee": {"amount": c.listed_fee, "currency": c.currency},
                                   "assumption": c.assumption}
    else:
        rec["estimatedCopay"] = None
        rec["costBasis"] = c.basis if c else None
        rec["costUnavailable"] = (c.uncertainty if c else "No cost estimate was calculated.")
    return rec


def benefit_records(params: dict[str, PolicyParam], cite) -> list[dict]:
    """Benefit cards from verified parameters only. `cite(chunk_id)` returns the
    source id after adding that passage to the response's sources."""
    out = []
    cov = params.get("inNetworkSpecialistConsultationCovered")
    copay, rate = params.get("inNetworkSpecialistCopay"), params.get("outOfNetworkSpecialistCoinsurance")
    ref, days = params.get("cardiologyReferralRequired"), params.get("referralValidityDays")
    if cov and cov.verified:
        out.append({"id": "BEN-COVERAGE", "kind": "coverage", "label": "Coverage",
                    "value": "Eligible for in-network consultation", "statusLabel": "Covered", "tone": "success",
                    "detail": "Cardiology consultations with in-network specialists are covered when you have a valid referral.",
                    "citationIds": [cite(cov.chunk_id)]})
    if copay and copay.verified:
        detail = (f"Out-of-network visits are charged at {round(rate.value * 100)}% coinsurance after deductible."
                  if rate and rate.verified else "Out-of-network cost sharing couldn't be confirmed.")
        out.append({"id": "BEN-COPAY", "kind": "copay", "label": "In-network copay",
                    "value": money(copay.value["amount"]), "statusLabel": "Per visit", "tone": "info",
                    "detail": detail, "citationIds": [cite(copay.chunk_id)]})
    if ref and ref.verified:
        validity = f" It stays valid for {days.value} days." if days and days.verified else ""
        out.append({"id": "BEN-REFERRAL", "kind": "referral", "label": "Referral", "value": "Required",
                    "statusLabel": "Action needed", "tone": "warning",
                    "detail": f"Ask your primary care physician for a referral before your first cardiology visit.{validity}",
                    "citationIds": [cite(ref.chunk_id)]})
    return out


# ---------------------------------------------------------------------------
# Validation (Python port of validateResponse + provider checks in validateData)
# ---------------------------------------------------------------------------
def _is_str(v) -> bool:
    return isinstance(v, str) and v.strip() != ""


def validate(result: dict, followup_scenarios: set[str]) -> list[str]:
    r, errs = result.get("response"), []
    if not isinstance(r, dict):
        return ["Response missing"]
    sources = {s["id"]: s for s in result.get("sources", [])}
    providers = {p["id"]: p for p in result.get("providers", [])}
    benefits = {b["id"]: b for b in result.get("benefits", [])}
    if not _is_str(r.get("responseId")):
        errs.append("responseId missing")
    if r.get("status") not in STATUSES:
        errs.append(f"status {r.get('status')!r} not supported")
    if not (isinstance(r.get("intent"), dict) and _is_str(r["intent"].get("name")) and _is_str(r["intent"].get("label"))):
        errs.append("intent incomplete")
    pres = r.get("presentation") or {}
    if pres.get("recommended") not in PRESENTATIONS:
        errs.append("presentation.recommended not a known component type")
    if not isinstance(pres.get("allowed"), list):
        errs.append("presentation.allowed must be an array")
    if not (isinstance(r.get("summary"), dict) and isinstance(r["summary"].get("text"), str)):
        errs.append("summary.text missing")
    for sid in (r.get("summary") or {}).get("citationIds", []):
        if sid not in sources:
            errs.append(f"unknown citation {sid}")
    for bid in r.get("benefitIds", []):
        if bid not in benefits:
            errs.append(f"unknown benefit {bid}")
        else:
            errs += [f"benefit {bid} cites unknown {c}" for c in benefits[bid]["citationIds"] if c not in sources]
    for pid in r.get("providerIds", []):
        if pid not in providers:
            errs.append(f"unknown provider {pid}")
    if not isinstance(r.get("toolRuns"), list):
        errs.append("toolRuns must be an array")
    for t in r.get("toolRuns") or []:
        if not _is_str(t.get("label")) or t.get("status") not in RUN_STATUSES:
            errs.append(f"toolRun {t.get('id')!r} invalid")
    for f in r.get("followUps") or []:
        if not _is_str(f.get("label")) or f.get("scenario") not in followup_scenarios:
            errs.append(f"follow-up {f.get('label')!r} has unknown scenario")
    for b in r.get("blocks", []):
        if b not in ("benefits", "providers", "steps"):
            errs.append(f"unknown block {b}")
    for i, p in enumerate(providers.values()):
        for f in ["id", "name", "initials", "specialty", "clinic", "area", "network"]:
            if not _is_str(p.get(f)):
                errs.append(f"providers[{i}].{f} missing")
        if p.get("network") not in ("in_network", "out_of_network"):
            errs.append(f"providers[{i}].network invalid")
        ec = p.get("estimatedCopay")
        if ec is None:
            if not _is_str(p.get("costUnavailable")):
                errs.append(f"providers[{i}].estimatedCopay missing without an explanation")
        elif not isinstance(ec.get("amount"), (int, float)):
            errs.append(f"providers[{i}].estimatedCopay invalid")
        ce = p.get("costEstimate")
        if ce and (not isinstance(ce.get("rate"), (int, float)) or round(ce["rate"] * ce["listedFee"]["amount"]) != (ec or {}).get("amount")):
            errs.append(f"providers[{i}].costEstimate does not match estimatedCopay")
        if not isinstance(p.get("availability"), list):
            errs.append(f"providers[{i}].availability must be an array")
    for i, s in enumerate(sources.values()):
        if not (_is_str(s.get("id")) and _is_str(s.get("title")) and _is_str(s.get("excerpt"))):
            errs.append(f"sources[{i}] incomplete")
        if s.get("kind") not in ("policy_document", "tool_result"):
            errs.append(f"sources[{i}].kind invalid")
    return errs
