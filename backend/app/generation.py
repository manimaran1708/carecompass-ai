"""Grounded answer generation and claim-support validation.

The LLM sees only (a) policy passages retrieved for this question and (b) text
summaries of the deterministic tool results. It must answer in short sentences,
each tagged with the source IDs that support it. Validation then checks more
than the IDs:

  1. every sentence cites at least one source, and only sources it was given
  2. every amount, percentage, distance, duration, time and date matches, as a
     whole parsed value, a figure in a cited source ("₹500" ≠ "₹4,500")
  3. every doctor named appears in a cited source
  4. policy sentences share enough wording with the passages they cite
  5. negative claims ("no referral needed", "not covered") have a negative
     statement in a cited source
  6. no sentence says an appointment is booked, reserved, held or confirmed
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from pydantic import BaseModel, Field, ValidationError

from .llm import LLMError

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["sentences", "evidence_gaps"],
    "properties": {
        "sentences": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "source_ids"],
                "properties": {"text": {"type": "string"}, "source_ids": {"type": "array", "items": {"type": "string"}}},
            },
        },
        "evidence_gaps": {"type": "array", "items": {"type": "string"}},
    },
}


class Sentence(BaseModel):
    text: str = Field(min_length=3, max_length=400)
    source_ids: list[str]


class Answer(BaseModel):
    sentences: list[Sentence] = Field(min_length=1, max_length=6)
    evidence_gaps: list[str] = Field(max_length=4)


@dataclass
class Context:
    policy: dict[str, dict]            # source id → {title, page, section, text}
    tools: dict[str, str]              # source id → fact text
    notes: list[str] = field(default_factory=list)  # limitations the answer should mention

    def text_of(self, sid: str) -> str:
        if sid in self.policy:
            return self.policy[sid]["text"]
        return self.tools.get(sid, "")

    @property
    def allowed(self) -> set[str]:
        return set(self.policy) | set(self.tools)


def build_prompt(query: str, ctx: Context, feedback: list[str] | None = None) -> str:
    pol = "\n\n".join(f"[{sid}] {p['title']}, page {p['page']}, {p['section']}\n{p['text']}"
                      for sid, p in ctx.policy.items()) or "(no relevant plan passages were found)"
    tools = "\n\n".join(f"[{sid}]\n{t}" for sid, t in ctx.tools.items()) or "(no directory lookup was needed)"
    notes = "\n".join(f"- {n}" for n in ctx.notes) or "- none"
    fix = ""
    if feedback:
        fix = ("\nYour previous answer was rejected for these reasons. Fix them:\n"
               + "\n".join(f"- {f}" for f in feedback) + "\n")
    return f"""You are CareCompass, a fictional health-plan assistant in a portfolio prototype. Answer the member's
question using ONLY the sources below. Return JSON only.

Rules:
- Write 1 to 5 short, plain-language sentences. Address the member as "you".
- Every sentence must list the IDs of the sources that support it in source_ids. Use only IDs shown in square
  brackets below. Policy facts must cite a plan passage (CIT-...). Doctor, distance, network, opening and cost
  facts must cite the tool result that contains them (TOOL-...).
- Copy every number, amount, percentage, distance, date and time exactly as written in the sources. Do not
  calculate, round or convert anything. Do not mention amounts that are not in the sources.
- Mention only doctors listed in the tool results. Never invent doctors, openings, coverage or costs.
- Always write each doctor's full name exactly as it appears in the tool results (for example "Dr. Ananya Rao"),
  not a surname alone.
- Costs are estimates: say "estimated" or "estimate".
- Appointments are never booked, reserved, held or confirmed by CareCompass. Do not say otherwise.
- If part of the question isn't answered by the sources, don't guess: add a short description of what is
  missing to evidence_gaps (for example "pharmacy benefits").
- Mention the limitations listed below if they affect the answer.
- No medical advice or diagnosis.

Plan passages (policy documents, fictional):
{pol}

Tool results (structured fictional data, not policy):
{tools}

Limitations:
{notes}
{fix}
Member question: \"\"\"{query}\"\"\""""


# ---------------------------------------------------------------------------
# Claim-support checks
# ---------------------------------------------------------------------------
_STOP = set("""a an the and or but if then than that this these those there their them they you your yours
it its is are was were be been being am do does did done have has had having to of for in on at by with from
as into about before after over under again also just only can could would should will shall may might must
not no yes so such very more most less any some each per what which who whom when where why how all both
need needs needed get gets got make makes made use used using see seen visit visits""".split())
# Figures checked against the cited sources. Each match becomes a typed value
# (kind, normalised value) so "₹500" never matches inside "₹4,500".
_FIGURE = re.compile(
    r"(?P<inr>(?:₹|\bRs\.?|\bINR)\s?(?P<inr_n>\d{1,3}(?:,\d{2,3})+|\d+)(?:\.(?P<inr_d>\d+))?)"
    r"|(?P<pct>\b(?P<pct_n>\d+(?:\.\d+)?)\s?(?:%|per\s?cent\b))"
    r"|(?P<km>\b(?P<km_n>\d+(?:\.\d+)?)\s?(?:km\b|kilomet(?:re|er)s?\b))"
    r"|(?P<dur>\b(?P<dur_n>\d+)\s?(?P<dur_u>days?|minutes?|hours?|weeks?|months?)\b)"
    r"|(?P<time>\b(?P<time_h>\d{1,2}):(?P<time_m>\d{2})\s?(?P<time_ap>am|pm|a\.m\.|p\.m\.)?)"
    r"|(?P<date>\b(?P<date_d>\d{1,2})\s(?:dec|december)\b)",
    re.I)


def _figures(text: str) -> list[tuple[str, tuple, str]]:
    """[(kind, value, original text)]; value is compared exactly."""
    out = []
    for m in _FIGURE.finditer(text):
        g = m.groupdict()
        if g["inr"]:
            n = float(g["inr_n"].replace(",", "") + ("." + g["inr_d"] if g["inr_d"] else ""))
            out.append(("inr", (n,), g["inr"]))
        elif g["pct"]:
            out.append(("pct", (float(g["pct_n"]),), g["pct"]))
        elif g["km"]:
            out.append(("km", (float(g["km_n"]),), g["km"]))
        elif g["dur"]:
            out.append(("dur", (int(g["dur_n"]), g["dur_u"].lower().rstrip("s")), g["dur"]))
        elif g["time"]:
            ap = (g["time_ap"] or "").lower().replace(".", "")
            out.append(("time", (int(g["time_h"]), int(g["time_m"]), ap), g["time"]))
        elif g["date"]:
            out.append(("date", (int(g["date_d"]),), g["date"]))
    return out


def _figure_supported(fig: tuple[str, tuple, str], cited: set[tuple[str, tuple]]) -> bool:
    kind, val, _ = fig
    if (kind, val) in cited:
        return True
    if kind == "time" and not val[2]:  # "9:00" without am/pm matches "9:00 am" or "9:00 pm"
        return any(k == "time" and v[:2] == val[:2] for k, v in cited)
    return False
_DOCTOR = re.compile(r"\bDr\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?")
_NEG_REFERRAL = re.compile(r"(?:\b(?:no|not|without|never)\b|n't\b)[^.]{0,30}\breferral|\breferral\b[^.]{0,25}"
                           r"\b(?:not required|isn't required|is not required|not needed|isn't needed)", re.I)
_SRC_NEG_REFERRAL = re.compile(r"(?:\b(?:do not|does not|not|no)\b|n't\b)[^.]{0,20}\b(?:need|require)\w*\b[^.]{0,10}"
                               r"referral|without a referral|no referral", re.I)
_NEG_COVER = re.compile(r"\b(?:not|isn't|aren't|doesn't|don't|never)\b[^.]{0,15}\b(?:cover\w*|include\w*)", re.I)
_SRC_NEG_COVER = re.compile(r"\b(?:not|does not|do not)\b[^.]{0,15}\b(?:cover\w*|describe\w*|include\w*)", re.I)
_BOOKED = re.compile(r"\b(?:is|are|has been|have been|will be|was|were|gets?)\s+(?:now\s+)?"
                     r"(?:booked|reserved|confirmed|held)\b", re.I)


def _full_names(text: str) -> set[tuple[str, str]]:
    """Doctors written in full ("Dr. Ananya Rao") in a source → {(first, surname)}."""
    out = set()
    for name in _DOCTOR.findall(text):
        parts = name.split()[1:]
        if len(parts) == 2:
            out.add((parts[0], parts[1]))
    return out


def _doctor_problem(name: str, cited: str, all_text: str) -> str | None:
    """None if `name` is supported by the cited sources, otherwise the reason.

    Exact rules, no fuzzy matching:
      - a full name ("Dr. Ananya Rao") must appear as a full name in a cited source
      - a surname alone ("Dr. Rao") is accepted only if exactly one doctor in the cited sources has that
        surname, and no other doctor anywhere in the context shares it (otherwise it is ambiguous)
      - anything else (first name alone, wrong first name, unknown surname) is rejected
    """
    parts = name.split()[1:]
    cited_names = _full_names(cited)
    if len(parts) == 2:
        return None if (parts[0], parts[1]) in cited_names else "is not in the cited sources"
    surname = parts[0]
    in_cited = {n for n in cited_names if n[1] == surname}
    in_context = {n for n in _full_names(all_text) | cited_names if n[1] == surname}
    if not in_cited:
        return "is not in the cited sources"
    if len(in_cited) > 1 or len(in_context) > 1:
        return "is ambiguous: write the doctor's full name"
    return None


def _content_words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", text.lower()) if len(w) >= 4 and w not in _STOP]


def _overlap(sentence: str, source: str) -> float:
    words = _content_words(sentence)
    if not words:
        return 1.0
    src = {w[:5] for w in _content_words(source)}
    return sum(w[:5] in src for w in words) / len(words)


MIN_OVERLAP = 0.4


def validate_answer(ans: Answer, ctx: Context) -> list[str]:
    issues = []
    allowed = ctx.allowed
    all_text = " ".join(ctx.text_of(x) for x in allowed)
    for i, s in enumerate(ans.sentences, 1):
        label = f"sentence {i}"
        ids = list(dict.fromkeys(s.source_ids))
        if not ids:
            issues.append(f"{label} has no source")
            continue
        unknown = [x for x in ids if x not in allowed]
        if unknown:
            issues.append(f"{label} cites sources that were not provided: {', '.join(unknown)}")
            continue
        cited = " ".join(ctx.text_of(x) for x in ids)
        cited_figs = {(k, v) for k, v, _ in _figures(cited)}
        for fig in _figures(s.text):
            if not _figure_supported(fig, cited_figs):
                issues.append(f"{label}: '{fig[2].strip()}' does not appear in the cited sources")
        for name in _DOCTOR.findall(s.text):
            problem = _doctor_problem(name, cited, all_text)
            if problem:
                issues.append(f"{label}: {name} {problem}")
        policy_ids = [x for x in ids if x in ctx.policy]
        if policy_ids and len(policy_ids) == len(ids):
            ov = _overlap(s.text, " ".join(ctx.policy[x]["text"] for x in policy_ids))
            if ov < MIN_OVERLAP:
                issues.append(f"{label} is not supported closely enough by its cited passages (overlap {ov:.2f})")
        if _NEG_REFERRAL.search(s.text) and not _SRC_NEG_REFERRAL.search(cited):
            issues.append(f"{label} says a referral isn't needed, but no cited source says so")
        if _NEG_COVER.search(s.text) and not _SRC_NEG_COVER.search(cited):
            issues.append(f"{label} says something isn't covered, but no cited source says so")
        if _BOOKED.search(s.text) and not re.search(r"\b(?:not|never|isn't|aren't|won't)\b", s.text, re.I):
            issues.append(f"{label} implies an appointment is booked, reserved or confirmed")
    return issues


@dataclass
class GenerationResult:
    answer: Answer
    attempts: int
    issues_by_attempt: list[list[str]]


def generate(query: str, ctx: Context, llm, max_attempts: int = 2) -> GenerationResult:
    """Generate and validate; retry once with the validation feedback.
    Raises LLMError('invalid_output') if no attempt passes."""
    history: list[list[str]] = []
    feedback = None
    for attempt in range(1, max_attempts + 1):
        raw = llm(build_prompt(query, ctx, feedback), "grounded_answer", SCHEMA)
        try:
            ans = Answer.model_validate(raw)
        except ValidationError as e:
            issues = [f"output did not match the answer schema ({e.error_count()} errors)"]
        else:
            issues = validate_answer(ans, ctx)
            if not issues:
                return GenerationResult(ans, attempt, history + [[]])
        history.append(issues)
        feedback = issues
    err = LLMError("invalid_output", "; ".join(history[-1])[:300])
    err.issues_by_attempt = history  # type: ignore[attr-defined]
    raise err
