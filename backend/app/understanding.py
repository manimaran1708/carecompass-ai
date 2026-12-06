"""Question understanding: the LLM extracts intent and filters as JSON that
must match a strict schema, then Pydantic validates the values (dates, ranges,
consistency). Dates are resolved against the fictional reference time."""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, ValidationError, field_validator, model_validator

from .config import REFERENCE_TIME
from .llm import LLMError

INTENTS = ["find_provider", "compare_providers", "find_availability", "check_coverage", "explain_referral",
           "estimate_cost", "appointment_process", "policy_question", "unsupported"]
TOPICS = ["coverage", "copay", "coinsurance", "deductible", "referral", "appointment_process",
          "emergency_care", "other"]

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["intent", "specialty", "network_preference", "max_distance_km", "date_from", "date_to",
                 "earliest_requested", "provider_lookup_needed", "policy_topics", "unsupported_constraints",
                 "needs_clarification", "clarification_question"],
    "properties": {
        "intent": {"type": "string", "enum": INTENTS},
        "specialty": {"type": ["string", "null"]},
        "network_preference": {"type": "string", "enum": ["in_network", "any", "unspecified"]},
        "max_distance_km": {"type": ["number", "null"]},
        "date_from": {"type": ["string", "null"]},
        "date_to": {"type": ["string", "null"]},
        "earliest_requested": {"type": "boolean"},
        "provider_lookup_needed": {"type": "boolean"},
        "policy_topics": {"type": "array", "items": {"type": "string", "enum": TOPICS}},
        "unsupported_constraints": {"type": "array", "items": {"type": "string"}},
        "needs_clarification": {"type": "boolean"},
        "clarification_question": {"type": ["string", "null"]},
    },
}


class Understanding(BaseModel):
    intent: Literal[tuple(INTENTS)]  # type: ignore[valid-type]
    specialty: str | None
    network_preference: Literal["in_network", "any", "unspecified"]
    max_distance_km: float | None
    date_from: date | None
    date_to: date | None
    earliest_requested: bool
    provider_lookup_needed: bool
    policy_topics: list[Literal[tuple(TOPICS)]]  # type: ignore[valid-type]
    unsupported_constraints: list[str]
    needs_clarification: bool
    clarification_question: str | None

    @field_validator("specialty")
    @classmethod
    def _spec(cls, v):
        return v.strip().lower() if v and v.strip() else None

    @field_validator("max_distance_km")
    @classmethod
    def _dist(cls, v):
        if v is not None and not (0 < v <= 200):
            raise ValueError("max_distance_km must be between 0 and 200")
        return v

    @model_validator(mode="after")
    def _consistency(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from is after date_to")
        for d in (self.date_from, self.date_to):
            if d and not (date(2026, 1, 1) <= d <= date(2027, 12, 31)):
                raise ValueError("date outside the supported range")
        if self.needs_clarification and not (self.clarification_question or "").strip():
            raise ValueError("clarification_question is required when needs_clarification is true")
        self.unsupported_constraints = [c.strip() for c in self.unsupported_constraints if c.strip()][:5]
        return self


def _calendar() -> str:
    ref = REFERENCE_TIME.date()
    days = [ref + timedelta(days=i) for i in range(14)]
    return "; ".join(f"{d.strftime('%a')} {d.isoformat()}" for d in days)


def build_prompt(query: str, context: str | None = None) -> str:
    return f"""You extract search filters for CareCompass, a fictional health-plan assistant. Return JSON only.

Today is Monday 7 December 2026, 8:00 am India Standard Time. The next 14 days are: {_calendar()}.
"This week" means 2026-12-07 to 2026-12-13. "Next week" means 2026-12-14 to 2026-12-20.

Fields:
- intent: the member's main goal.
  find_provider: find doctors. compare_providers: compare doctors side by side.
  find_availability: earliest or specific appointment times. check_coverage: whether a service is covered.
  explain_referral: referral rules. estimate_cost: what a visit costs. appointment_process: how requests,
  cancellations or visit preparation work. policy_question: any other plan-rule question.
  unsupported: not about finding care, plan coverage, costs, referrals or appointments.
- specialty: the medical specialty in lower-case English (e.g. "cardiology" for heart doctor or cardiologist,
  "dermatology"). null if none is mentioned.
- network_preference: "in_network" if they want doctors that accept their insurance or plan, are in network or
  covered; "any" if they explicitly accept out-of-network doctors; otherwise "unspecified".
- max_distance_km: a maximum distance they state, in km (convert miles × 1.609). null if none. Do not infer
  one from "near me".
- date_from / date_to: the requested date range as YYYY-MM-DD, using the calendar above. One day → same value in
  both. "This week" → the week above. null unless the member states a day, date or time frame ("earliest" or
  "soonest" alone is not a time frame).
- earliest_requested: true if they want the earliest, soonest or first available time.
- provider_lookup_needed: true if answering needs the provider directory or appointment times.
- policy_topics: the plan rules the question asks about (may be empty).
- unsupported_constraints: requirements the directory can't filter on, in a few words each (for example a
  doctor's gender, language, rating, years of experience, hospital affiliation, video visits, a price limit).
  Do not list specialty, network, distance, dates or earliest time; those are supported.
- needs_clarification: true only if the question is too vague to act on (for example "find me a doctor" with
  no specialty or need). Then write one short clarification_question; otherwise null.

Do not answer the question. Do not invent facts.
{_context_block(context)}
Member question: \"\"\"{query}\"\"\""""


def _context_block(context: str | None) -> str:
    """Phase 4: verified conversation context (doctor names from the directory, filters already in use).
    It only helps interpret references such as "them" or "the first one"."""
    if not context:
        return ""
    return ("\nConversation context (from earlier in this conversation; verified directory data, not the member's "
            "words):\n" + context + "\nUse it only to understand what the new question refers to. Extract filters "
            "only from the member's new question.\n")


def understand(query: str, llm, context: str | None = None) -> Understanding:
    """Raises LLMError on API or validation failure (kind 'invalid_output')."""
    raw = llm(build_prompt(query, context), "query_understanding", SCHEMA)
    try:
        u = Understanding.model_validate(raw)
    except ValidationError as e:
        raise LLMError("invalid_output", f"understanding failed validation ({e.error_count()} errors)") from None
    if not mentions_time_frame(query):  # deterministic guard: no date filter the member didn't ask for
        u.date_from = u.date_to = None
    return u


_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
_TIME_FRAME = re.compile(
    r"\b(?:today|tonight|tomorrow|weekend|weekdays?|fortnight|this (?:week|month|morning|afternoon|evening)"
    r"|next (?:week|month|few days|\w+day)|(?:in|within) (?:the next )?\d+ (?:days?|weeks?)"
    r"|(?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:mon|tue|wed|thu|fri|sat|sun)\b"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTHS})\w*|(?:{_MONTHS})\w*\s+\d{{1,2}}\b"
    r"|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2})", re.I)


def mentions_time_frame(query: str) -> bool:
    """True if the question states a day, date or period (dates from the LLM are kept only then)."""
    return bool(_TIME_FRAME.search(query))
