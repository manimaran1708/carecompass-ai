"""Phase 4: conversation context for follow-up questions (deterministic, no model calls).

What a session remembers between turns, and nothing else:
  topic         "providers" or "policy": what the last answered question was about
  intent        the last answered intent
  constraints   the provider-search filters actually applied (network, distance, dates)
  provider_ids  the directory doctors shown in the last provider answer, in display order
  turns         answered turns since the session started

Never stored: the member's questions, the generated answer text, symptoms, or anything a
model claimed. Provider IDs and filters come from the deterministic directory lookup.

Resolution rules:
  - Context is used only when the new question refers to it: "these doctors", "both",
    "the first one", a doctor's name, or a refinement of the last search ("closer",
    "within 5 km", "the earliest", "only in network").
  - A singular reference ("that doctor", "this one") with more than one doctor in
    context, or a named doctor who isn't in the directory, is ambiguous: ask, don't guess.
  - A clear reference to earlier results ("these doctors", "which of them") when no doctors
    have been shown yet (first question, or after New search) is also answered with a question.
  - Filters carry over only for a provider follow-up after a provider answer. A new topic,
    or a new search with no reference to the last one, starts from no filters.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import tools

MAX_TURNS = 20   # after this many answered turns the context is cleared
SEARCH_INTENTS = {"find_provider", "compare_providers", "find_availability"}


def display_order(lookup) -> list[str]:
    """Doctor IDs in the order the page shows them by default (matches, then alternatives; each by
    earliest opening, then distance), so "the first one" means the first card the member saw."""
    key = lambda r: (r.earliest or "9999", r.provider["distanceKm"])  # noqa: E731
    return [r.provider["id"] for r in sorted(lookup.matches, key=key) + sorted(lookup.alternatives, key=key)]

_REF_ALL = re.compile(r"\b(?:these|those|them|both|all three|all of them|either of them|each of them|"
                      r"the (?:two|three|doctors|cardiologists|ones|options|results|list))\b", re.I)
_REF_ONE = re.compile(r"\b(?:that|this|the) (?:doctor|cardiologist|one|specialist)\b|\b(?:him|her|he|she)\b", re.I)
_ORDINAL = re.compile(r"\b(?:the\s+)?(first|second|third|1st|2nd|3rd|last)\b"
                      r"(?!\s+(?:available|visit|appointment|time|opening|slot|consultation))"
                      r"(?:\s+(?:one|doctor|cardiologist|option))?", re.I)
_ORD_INDEX = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "last": -1}
_REFINE = re.compile(r"\b(?:closer|nearer|nearest|within\s+\d|under\s+\d|less than\s+\d|only\s+in[- ]network|"
                     r"in[- ]network only|earliest|soonest|sooner|first available|what about|how about|instead|"
                     r"any of|which (?:one|of)|cheapest|cheaper|lowest cost|same filters?)\b", re.I)
# Unmistakable references to earlier results; used to ask, rather than guess, when there are none.
_REF_PRIOR = re.compile(r"\b(?:these|those|both|either|each|all) (?:of them|doctors?|cardiologists?|specialists?|ones|options|results)\b"
                        r"|\b(?:that|this|the same) (?:doctor|cardiologist|specialist)\b"
                        r"|\bthe (?:first|second|third|last|other) (?:one|doctor|cardiologist|option)\b"
                        r"|\b(?:which|any|either|both|all|none|each) of them\b|\bcompare (?:them|these|those|both)\b", re.I)
NO_CONTEXT = ("There are no earlier results in this conversation to refer to. Which doctors do you mean? "
              "You could start with a search, for example “Find a cardiologist who accepts my insurance this week”.")
_DR_NAME = re.compile(r"\bDr\.?\s+([A-Z][a-z]+)(?:\s+([A-Z][a-z]+))?")


@dataclass
class Resolution:
    contextual: bool = False                  # the question relies on the conversation
    provider_ids: list[str] = field(default_factory=list)   # doctors it refers to
    ambiguity: str | None = None              # clarification question, when it can't be resolved
    refinement: bool = False                  # it refines the previous provider search
    model_context: str | None = None          # verified context text for the understanding prompt
    resolved_question: str = ""               # question plus the doctors it refers to


def empty_session() -> dict:
    return {"topic": None, "intent": None, "constraints": {}, "provider_ids": [], "turns": 0}


def _directory() -> dict[str, dict]:
    return {p["id"]: p for p in tools.providers_data()["providers"]}


def _name_list(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def describe_constraints(c: dict) -> list[str]:
    out = []
    if c.get("network") == "in_network":
        out.append("in network")
    if c.get("max_distance_km") is not None:
        out.append(f"within {c['max_distance_km']:g} km")
    if c.get("date_from") and c.get("date_to"):
        out.append(f"dates {c['date_from']} to {c['date_to']}")
    return out


def resolve(question: str, session: dict | None) -> Resolution:
    """Work out whether, and how, the question refers to the conversation so far."""
    r = Resolution(resolved_question=question)
    s = session or {}
    shown: list[str] = list(s.get("provider_ids") or [])
    if not shown and _REF_PRIOR.search(question) and not _DR_NAME.search(question):
        r.ambiguity, r.contextual = NO_CONTEXT, True   # "compare these doctors" with nothing shown yet: ask
        return r
    if not shown and not s.get("topic"):
        return r                                    # nothing to refer to
    directory = _directory()

    # Named doctors: resolved against the whole (fictional) directory
    named: list[str] = []
    for m in _DR_NAME.finditer(question):
        words = {w.lower() for w in m.groups() if w}
        hits = [pid for pid, p in directory.items()
                if words & {t.lower() for t in p["name"].replace("Dr. ", "").split()}]
        if len(hits) == 1:
            named += [h for h in hits if h not in named]
        elif not hits:
            r.ambiguity = (f"I couldn't find Dr. {' '.join(w for w in m.groups() if w)} in this fictional directory. "
                           "Which doctor do you mean: " + _name_list([directory[i]['name'] for i in shown or directory]) + "?")
            r.contextual = True
            return r
        else:
            r.ambiguity = "Which doctor do you mean: " + _name_list([directory[i]["name"] for i in hits]) + "?"
            r.contextual = True
            return r

    refs: list[str] = list(named)
    if not refs and shown:
        if _REF_ALL.search(question):
            refs = shown
        else:
            m = _ORDINAL.search(question)
            if m:
                i = _ORD_INDEX[m.group(1).lower()]
                if -len(shown) <= i < len(shown):
                    refs = [shown[i]]
            elif _REF_ONE.search(question):
                if len(shown) == 1:
                    refs = shown
                else:
                    r.ambiguity = ("Which doctor do you mean: " + _name_list([directory[i]["name"] for i in shown])
                                   + "?")
                    r.contextual = True
                    return r

    r.provider_ids = refs
    r.refinement = bool(_REFINE.search(question)) and s.get("topic") == "providers"
    r.contextual = bool(refs) or r.refinement
    if not r.contextual:
        return r

    lines = []
    if shown:
        lines.append("Cardiologists shown in the previous answer, in order: "
                     + "; ".join(f"{n}. {directory[i]['name']}" for n, i in enumerate(shown, 1)))
    if refs:
        lines.append("The new question refers to: " + "; ".join(directory[i]["name"] for i in refs))
    filters = describe_constraints(s.get("constraints") or {})
    if filters and s.get("topic") == "providers":
        lines.append("Filters already in use: " + ", ".join(filters))
    r.model_context = "\n".join(lines)
    if refs:
        r.resolved_question = f"{question} (referring to {', '.join(directory[i]['name'] for i in refs)})"
    return r


def merge_constraints(u, res: Resolution, session: dict | None, provider_topic: bool):
    """Apply the conversation to the model's reading of the new question. Returns the updated
    understanding and the list of filters carried over (for the note shown to the member)."""
    s = session or {}
    updates: dict = {}
    carried: list[str] = []
    if res.contextual and provider_topic:
        if u.specialty is None:
            updates["specialty"] = "cardiology"
        if res.provider_ids:
            updates["provider_lookup_needed"] = True
            if u.needs_clarification:          # the reference is resolved; don't ask which doctors
                updates.update(needs_clarification=False, clarification_question=None)
        prev = s.get("constraints") or {}
        # Filters belong to searches: a question about a named doctor's referral or cost doesn't take them.
        if s.get("topic") == "providers" and u.intent in SEARCH_INTENTS:
            if u.network_preference == "unspecified" and prev.get("network") == "in_network":
                updates["network_preference"] = "in_network"
                carried.append("in network")
            if u.max_distance_km is None and prev.get("max_distance_km") is not None:
                updates["max_distance_km"] = prev["max_distance_km"]
                carried.append(f"within {prev['max_distance_km']:g} km")
            if u.date_from is None and u.date_to is None and prev.get("date_from") and prev.get("date_to"):
                from datetime import date
                updates["date_from"] = date.fromisoformat(prev["date_from"])
                updates["date_to"] = date.fromisoformat(prev["date_to"])
                carried.append("your earlier dates")
    return (u.model_copy(update=updates) if updates else u), carried


def context_note(res: Resolution, carried: list[str]) -> str | None:
    """One plain sentence shown with the answer, so the member can see what was carried over."""
    if not res.contextual:
        return None
    directory = _directory()
    parts = []
    if res.provider_ids:
        names = [directory[i]["name"] for i in res.provider_ids]
        parts.append(f"Using {_name_list(names).replace(' or ', ' and ')} from your previous answer")
    if carried:
        parts.append(("keeping " if parts else "Keeping ") + "your earlier filters: " + ", ".join(carried))
    if not parts:
        parts.append("Refining your previous search")
    return "; ".join(parts) + ". Start a new search to clear this."


def updated_session(session: dict | None, *, mode: str, intent: str | None, provider_topic: bool,
                    constraints: dict | None, provider_ids: list[str] | None) -> dict:
    """What the session keeps after a turn. Only deterministic facts are stored."""
    s = dict(session or empty_session())
    if mode == "emergency":
        return empty_session()                       # nothing carries across an emergency
    if mode == "offline" or mode == "clarify":
        return s                                     # nothing was answered: keep the context as it was
    turns = int(s.get("turns") or 0) + 1
    if turns > MAX_TURNS:
        return empty_session()
    if provider_topic:
        return {"topic": "providers", "intent": intent, "constraints": constraints or {},
                "provider_ids": list(provider_ids or [])[:10], "turns": turns}
    # A policy answer: filters don't apply to it, so they are dropped; the doctors stay referable.
    return {"topic": "policy", "intent": intent, "constraints": {},
            "provider_ids": list(s.get("provider_ids") or []), "turns": turns}
