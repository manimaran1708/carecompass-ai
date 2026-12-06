"""Deterministic tools: policy-parameter verification, provider and availability
lookup, and cost calculation. Nothing here calls the LLM; every value comes
from data/*.json or the indexed policy documents.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache

from . import rag
from .config import DATA, REFERENCE_TIME


def _load(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def providers_data() -> dict:
    return _load("providers.json")


@lru_cache(maxsize=1)
def availability_data() -> dict:
    return _load("availability.json")


@lru_cache(maxsize=1)
def member_data() -> dict:
    return _load("member.json")


# ---------------------------------------------------------------------------
# Policy parameters: only used when their quote is present in the indexed text
# ---------------------------------------------------------------------------
@dataclass
class PolicyParam:
    name: str
    value: object
    document_id: str
    page: int
    quote: str
    verified: bool
    chunk_id: str | None


def verify_policy_parameters(chunks: list[dict] | None = None) -> dict[str, PolicyParam]:
    """Check each parameter's quote against the indexed chunk for its document
    and page. `chunks` lets tests pass the chunk table directly."""
    if chunks is None:
        chunks = indexed_chunks()
    params = _load("policy-parameters.json")["parameters"]
    out = {}
    for name, p in params.items():
        match = next((c for c in chunks if c["document_id"] == p["documentId"] and c["page"] == p["page"]
                      and rag.normalize_text(p["quote"]) in c["text"]), None)
        out[name] = PolicyParam(name, p["value"], p["documentId"], p["page"], p["quote"],
                                verified=match is not None, chunk_id=match["id"] if match else None)
    return out


def indexed_chunks() -> list[dict]:
    col = rag._client().get_collection(rag.COLLECTION)
    got = col.get(include=["metadatas"])
    return [{"id": i, **m} for i, m in zip(got["ids"], got["metadatas"])]


def chunk_by_id(chunk_id: str) -> dict | None:
    col = rag._client().get_collection(rag.COLLECTION)
    got = col.get(ids=[chunk_id], include=["metadatas"])
    return {"id": got["ids"][0], **got["metadatas"][0]} if got["ids"] else None


# ---------------------------------------------------------------------------
# Costs
# ---------------------------------------------------------------------------
@dataclass
class CostEstimate:
    amount: int | None
    currency: str = "INR"
    basis: str = ""                    # "In-network copay" | "Out-of-network estimate"
    method: str = ""                   # "copay" | "coinsurance"
    rate: float | None = None
    listed_fee: int | None = None
    assumption: str | None = None
    extra_vs_in_network: int | None = None
    evidence_chunk_ids: list[str] = field(default_factory=list)
    uncertainty: str | None = None     # set when the estimate can't be grounded

    @property
    def available(self) -> bool:
        return self.amount is not None


def estimate_cost(provider: dict, params: dict[str, PolicyParam]) -> CostEstimate:
    copay = params.get("inNetworkSpecialistCopay")
    rate = params.get("outOfNetworkSpecialistCoinsurance")
    deductible = params.get("deductibleAssumption")
    if provider["network"] == "in_network":
        if not (copay and copay.verified):
            return CostEstimate(None, basis="In-network copay", method="copay",
                                uncertainty="The in-network copayment couldn't be confirmed in your plan documents.")
        return CostEstimate(copay.value["amount"], basis="In-network copay", method="copay",
                            evidence_chunk_ids=[copay.chunk_id])
    fee = (provider.get("listedConsultationFee") or {}).get("amount")
    missing = []
    if not (rate and rate.verified):
        missing.append("the out-of-network coinsurance rate couldn't be confirmed in your plan documents")
    if not (deductible and deductible.verified):
        missing.append("the deductible assumption couldn't be confirmed in your plan documents")
    if fee is None:
        missing.append(f"{provider['name']} has no listed consultation fee in the directory")
    if missing:
        return CostEstimate(None, basis="Out-of-network estimate", method="coinsurance",
                            uncertainty="No estimate: " + "; ".join(missing) + ".")
    amount = round(rate.value * fee)
    extra = amount - copay.value["amount"] if copay and copay.verified else None
    return CostEstimate(amount, basis="Out-of-network estimate", method="coinsurance", rate=rate.value,
                        listed_fee=fee, assumption="Deductible already met", extra_vs_in_network=extra,
                        evidence_chunk_ids=[rate.chunk_id, deductible.chunk_id])


# ---------------------------------------------------------------------------
# Provider and availability lookup
# ---------------------------------------------------------------------------
@dataclass
class ProviderResult:
    provider: dict
    slots_in_range: list[str]
    all_slots: list[str]
    unmet: list[str]                   # constraints this provider does not satisfy
    cost: CostEstimate | None = None

    @property
    def earliest(self) -> str | None:
        return self.slots_in_range[0] if self.slots_in_range else None


@dataclass
class LookupResult:
    specialty: str | None
    supported_specialty: bool
    date_from: str
    date_to: str
    matches: list[ProviderResult]
    alternatives: list[ProviderResult]
    notes: list[str]                   # limitations to tell the member about
    info: list[str] = field(default_factory=list)  # context for the answer, not a limitation


UNMET_LABELS = {
    "out_of_network": "not in your plan's network",
    "beyond_distance": "farther than your maximum distance",
    "no_openings": "no openings in the requested dates",
}


def lookup_providers(specialty: str | None = "cardiology", network: str = "unspecified",
                     max_distance_km: float | None = None, date_from: str | None = None,
                     date_to: str | None = None, earliest: bool = False,
                     params: dict[str, PolicyParam] | None = None) -> LookupResult:
    pdata, adata = providers_data(), availability_data()
    notes: list[str] = []
    info: list[str] = []
    win_start, win_end = adata["windowStart"], adata["windowEnd"]
    spec = (specialty or "cardiology").strip().lower()
    pool = [p for p in pdata["providers"] if p["specialty"].lower() == spec]
    supported = bool(pool)

    d_from = date_from or win_start
    d_to = date_to or (date_from if date_from else win_end)
    if d_from > d_to:
        d_from, d_to = d_to, d_from
    if d_to < win_start or d_from > win_end:
        notes.append(f"Availability is only known for {_fmt(win_start)} to {_fmt(win_end)}, so openings for the "
                     f"dates you asked about can't be checked.")
    elif d_from < win_start or d_to > win_end:
        info.append(f"Openings are listed for {_fmt(win_start)} to {_fmt(win_end)} only.")
    if d_from < REFERENCE_TIME.date().isoformat():
        d_from = REFERENCE_TIME.date().isoformat()

    matches, alternatives = [], []
    for p in pool:
        all_slots = sorted(adata["slots"].get(p["id"], []))
        now = REFERENCE_TIME.isoformat()
        in_range = [s for s in all_slots if d_from <= s[:10] <= d_to and s >= now]
        unmet = []
        if network == "in_network" and p["network"] != "in_network":
            unmet.append("out_of_network")
        if max_distance_km is not None and p["distanceKm"] > max_distance_km:
            unmet.append("beyond_distance")
        if not in_range:
            unmet.append("no_openings")
        r = ProviderResult(p, in_range, all_slots, unmet)
        if params is not None:
            r.cost = estimate_cost(p, params)
        (alternatives if unmet else matches).append(r)

    key = (lambda r: (r.earliest or "9999", r.provider["distanceKm"])) if earliest else \
          (lambda r: (r.provider["network"] != "in_network", r.provider["distanceKm"]))
    matches.sort(key=key)
    alternatives.sort(key=lambda r: (len(r.unmet), r.provider["distanceKm"]))
    return LookupResult(spec, supported, d_from, d_to, matches, alternatives, notes, info)


def _fmt(iso_day: str) -> str:
    d = date.fromisoformat(iso_day)
    return f"{d.day} {d.strftime('%b')} {d.year}"
