/* CareCompass AI: emergency check for the static portfolio build only (GitHub Pages).

   LIMITED DEMONSTRATION SAFEGUARD, NOT A VALIDATED MEDICAL TRIAGE SYSTEM.
   It applies the same short list of rules as the full application's server-side check
   (backend/app/safety.py): tools/build_pages.py copies those exact patterns and the same
   emergency response into this file. It will miss many emergencies phrased in other ways.

   This source file is not used by the live application (the server does its own check).
   Without the build step, RULES stays null and nothing is defined. */
(() => {
  const RULES = /*__CARECOMPASS_SAFETY_RULES__*/null;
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
