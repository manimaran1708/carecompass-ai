/* CareCompass AI: emergency check for the static portfolio build only (GitHub Pages).

   LIMITED DEMONSTRATION SAFEGUARD, NOT A VALIDATED MEDICAL TRIAGE SYSTEM.
   It applies the same short list of rules as the full application's server-side check
   (backend/app/safety.py): tools/build_pages.py copies those exact patterns and the same
   emergency response into this file. It will miss many emergencies phrased in other ways.

   This source file is not used by the live application (the server does its own check).
   Without the build step, RULES stays null and nothing is defined. */
(() => {
  const RULES = {"patterns": {"symptom": "\\b(?:chest (?:pain|tightness|pressure)|pain in (?:my|his|her|their) chest|(?:can'?t|cannot|unable to|trouble|difficulty|struggling to|hard to) breath(?:e|ing)|short(?:ness)? of breath|not breathing|stopped breathing|isn'?t breathing|collapsed|unconscious|passed out|fainted|unresponsive|won'?t wake up|stroke|face (?:is )?drooping|slurred speech|sudden(?:ly)? (?:numb|weak)\\w*|heart attack|cardiac arrest|(?:severe|heavy|uncontrolled) bleeding|bleeding (?:heavily|badly)|bleeding that won'?t stop|seizure|convulsions?|overdose|poison(?:ed|ing)|suicid\\w*|kill (?:my|him|her)self|end (?:my|his|her) life|self[- ]harm|severe allergic reaction|anaphyla\\w*|throat (?:is )?(?:closing|swelling))", "negation": "\\b(?:no|not|never|without|denies|don'?t have|do not have|doesn'?t have|isn'?t having|am not having|not having|free of)\\b[\\w\\s,'-]{0,25}$", "informational": "\\b(?:cover(?:ed|age|s)?|insurance|plan|policy|copay\\w*|cost|price|pay|claim|what (?:counts|is considered|qualifies)|definition|define|symptoms? of|signs? of|learn about|information about|explain)\\b", "reporting": "\\b(?:i have|i've got|i'?ve been having|i'?m having|i am having|i feel|i'?m feeling|i can'?t|i cannot|i'?m (?:struggling|bleeding)|i think i'?m|i just|(?:my|our) (?:\\w+ )?(?:mother|father|mom|mum|dad|wife|husband|son|daughter|child|baby|friend|partner|grandmother|grandfather|brother|sister) (?:has|is|just|can'?t|collapsed|fainted|passed|stopped|isn'?t|won'?t)|someone (?:here )?(?:has|is|just)|there is|there's|right now|currently|suddenly|help me|please help|help)\\b", "now": "\\b(?:right now|now|currently|still|again|today|tonight|this morning)\\b", "past": "\\b(?:last (?:week|month|year|night)|(?:days?|weeks?|months?|years?) ago|yesterday|used to|in the past|history of|had)\\b", "iHaveNow": "\\bi (?:have|am having|'m having)\\b.*\\b(?:now|right now)\\b"}, "response": {"intent": {"name": "emergency", "label": "Urgent symptoms", "entities": {}}, "status": "complete", "presentation": {"recommended": "clarification", "allowed": ["clarification"]}, "summary": {"text": "If you or someone with you may be having a medical emergency, call 112 now or go to the nearest emergency department. Don't wait for an appointment. CareCompass can't assess symptoms or give medical advice. Your plan covers emergency care without a referral, whether the hospital is in network or out of network.", "citationIds": []}, "blocks": [], "benefitIds": [], "providerIds": [], "followUps": [], "toolRuns": [{"id": "safety", "label": "Checking for urgent symptoms", "status": "completed"}], "mode": "emergency", "safety": {"level": "urgent", "note": "Limited demonstration safeguard, not a validated triage system."}}};
  if (!RULES) return;
  const re = (key, flags = "i") => new RegExp(RULES.patterns[key], flags);
  const SYMPTOM = re("symptom", "gi"), NEGATION = re("negation"), INFORMATIONAL = re("informational");
  const REPORTING = re("reporting"), NOW = re("now"), PAST = re("past"), I_HAVE_NOW = re("iHaveNow");

  // Mirrors safety.check(): urgent | caution | none
  function check(query) {
    const text = String(query).split(/\s+/).filter(Boolean).join(" ");
    const hits = [];
    for (const m of text.matchAll(SYMPTOM)) {
      const before = text.slice(Math.max(0, m.index - 40), m.index);
      if (NEGATION.test(before)) continue;
      hits.push(m[0]);
    }
    if (!hits.length) return { level: "none", matched: [] };
    if (PAST.test(text) && !NOW.test(text)) return { level: "caution", matched: hits };
    const reporting = REPORTING.test(text);
    const informational = INFORMATIONAL.test(text);
    if (reporting && !(informational && !NOW.test(text) && text.trimEnd().endsWith("?") && !I_HAVE_NOW.test(text)))
      return { level: "urgent", matched: hits };
    if (informational) return { level: "none", matched: hits };
    return { level: "caution", matched: hits };
  }

  globalThis.CareCompassStaticSafety = Object.freeze({ check, response: RULES.response });
})();
