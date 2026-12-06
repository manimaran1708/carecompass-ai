"""Emergency safeguard, run before retrieval and the LLM.

LIMITED DEMONSTRATION SAFEGUARD, NOT A VALIDATED MEDICAL TRIAGE SYSTEM.
It looks for a short list of clearly urgent symptom statements written in the
first person or about someone present ("I have chest pain", "my father
collapsed"). It does not diagnose, score severity or assess risk, and it will
miss many emergencies phrased in other ways. When it fires, the response is
conservative emergency guidance only: no providers, no time slots and no
appointment request.

Levels
  urgent   a current urgent symptom is being reported → emergency guidance only
  caution  an urgent symptom is mentioned but not clearly happening now
           ("chest pain last week", "cardiologist for chest pain") → normal
           answer plus a reminder to call 112 if symptoms return or are severe
  none     informational questions ("is emergency care covered?"), negated
           symptoms ("no chest pain"), routine requests
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

URGENT_SYMPTOMS = [
    r"chest (?:pain|tightness|pressure)", r"pain in (?:my|his|her|their) chest",
    r"(?:can'?t|cannot|unable to|trouble|difficulty|struggling to|hard to) breath(?:e|ing)",
    r"short(?:ness)? of breath", r"not breathing|stopped breathing|isn'?t breathing",
    r"collapsed|unconscious|passed out|fainted|unresponsive|won'?t wake up",
    r"stroke|face (?:is )?drooping|slurred speech|sudden(?:ly)? (?:numb|weak)\w*",
    r"heart attack|cardiac arrest",
    r"(?:severe|heavy|uncontrolled) bleeding|bleeding (?:heavily|badly)|bleeding that won'?t stop",
    r"seizure|convulsions?",
    r"overdose|poison(?:ed|ing)",
    r"suicid\w*|kill (?:my|him|her)self|end (?:my|his|her) life|self[- ]harm",
    r"severe allergic reaction|anaphyla\w*|throat (?:is )?(?:closing|swelling)",
]
SYMPTOM = re.compile(r"\b(?:" + "|".join(URGENT_SYMPTOMS) + r")", re.I)

# Negation shortly before the symptom: "no chest pain", "I don't have chest pain", "without chest pain"
NEGATION = re.compile(r"\b(?:no|not|never|without|denies|don'?t have|do not have|doesn'?t have|"
                      r"isn'?t having|am not having|not having|free of)\b[\w\s,'-]{0,25}$", re.I)

# Asking about coverage, cost, policy or definitions rather than reporting a symptom
INFORMATIONAL = re.compile(r"\b(?:cover(?:ed|age|s)?|insurance|plan|policy|copay\w*|cost|price|pay|claim|"
                           r"what (?:counts|is considered|qualifies)|definition|define|symptoms? of|signs? of|"
                           r"learn about|information about|explain)\b", re.I)

# Someone is reporting a symptom now (first person, or a person who is present)
REPORTING = re.compile(
    r"\b(?:i have|i've got|i'?ve been having|i'?m having|i am having|i feel|i'?m feeling|"
    r"i can'?t|i cannot|i'?m (?:struggling|bleeding)|i think i'?m|i just|"
    r"(?:my|our) (?:\w+ )?(?:mother|father|mom|mum|dad|wife|husband|son|daughter|child|baby|"
    r"friend|partner|grandmother|grandfather|brother|sister) (?:has|is|just|can'?t|collapsed|"
    r"fainted|passed|stopped|isn'?t|won'?t)|someone (?:here )?(?:has|is|just)|there is|there's|"
    r"right now|currently|suddenly|help me|please help|help)\b", re.I)

NOW = re.compile(r"\b(?:right now|now|currently|still|again|today|tonight|this morning)\b", re.I)

# Past episode: "last week", "two days ago", "had chest pain in October"
PAST = re.compile(r"\b(?:last (?:week|month|year|night)|(?:days?|weeks?|months?|years?) ago|yesterday|"
                  r"used to|in the past|history of|had)\b", re.I)


@dataclass
class SafetyResult:
    level: str                      # urgent | caution | none
    matched: list[str] = field(default_factory=list)
    reason: str = ""


def check(query: str) -> SafetyResult:
    text = " ".join(query.split())
    hits = []
    for m in SYMPTOM.finditer(text):
        before = text[max(0, m.start() - 40):m.start()]
        if NEGATION.search(before):
            continue
        hits.append(m.group(0))
    if not hits:
        return SafetyResult("none", reason="no urgent symptom statement")
    if PAST.search(text) and not NOW.search(text):
        return SafetyResult("caution", hits, "urgent symptom mentioned as a past episode")
    reporting = bool(REPORTING.search(text))
    informational = bool(INFORMATIONAL.search(text))
    if reporting and not (informational and not NOW.search(text) and text.rstrip().endswith("?")
                          and not re.search(r"\bi (?:have|am having|'m having)\b.*\b(?:now|right now)\b", text, re.I)):
        return SafetyResult("urgent", hits, "current urgent symptom statement")
    if informational:
        return SafetyResult("none", hits, "informational question that mentions a symptom")
    return SafetyResult("caution", hits, "symptom mentioned without a clear report of a current emergency")


EMERGENCY_TEXT = (
    "If you or someone with you may be having a medical emergency, call 112 now or go to the nearest "
    "emergency department. Don't wait for an appointment. CareCompass can't assess symptoms or give medical "
    "advice. Your plan covers emergency care without a referral, whether the hospital is in network or out "
    "of network."
)
CAUTION_TEXT = ("If these symptoms come back or feel severe, call 112 or go to the nearest emergency department "
                "instead of waiting for an appointment.")
