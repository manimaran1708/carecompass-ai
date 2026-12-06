"""End-to-end pipeline tests with mocked LLM responses (no Groq calls).

Each live result is also checked with the frontend's own JavaScript validators
(scripts/results.js) through Node, when Node is available."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from backend.app import pipeline
from backend.app.llm import LLMError, fake_llm

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")


def U(**kw):
    base = {"intent": "find_provider", "specialty": "cardiology", "network_preference": "unspecified",
            "max_distance_km": None, "date_from": None, "date_to": None, "earliest_requested": False,
            "provider_lookup_needed": True, "policy_topics": [], "unsupported_constraints": [],
            "needs_clarification": False, "clarification_question": None}
    base.update(kw)
    return base


def A(*sentences, gaps=()):
    return {"sentences": [{"text": t, "source_ids": list(ids)} for t, ids in sentences], "evidence_gaps": list(gaps)}


def js_validate(result):
    """Merge a live result into the bootstrap data the way the frontend would, then run its validators."""
    mock = json.loads((ROOT / "data/mock-rag-response.json").read_text(encoding="utf-8"))
    merge = lambda old, new: list({x["id"]: x for x in old + new}.values())
    data = {**mock, "sources": merge(mock["sources"], result["sources"]),
            "providers": merge(mock["providers"], result["providers"]),
            "benefits": merge(mock["benefits"], result["benefits"]),
            "responses": {**mock["responses"], "live": result["response"]}}
    live = {k: result[k] for k in ("mode", "response", "sources", "providers", "benefits")}
    out = subprocess.run([NODE, str(ROOT / "backend/tests/js_contract_check.mjs")],
                         input=json.dumps({"data": data, "key": "live", "live": live}),
                         capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


class Pipeline(unittest.TestCase):
    def assertFrontendCompatible(self, result):
        self.assertEqual(result["contractErrors"], [])
        if NODE:
            errs = js_validate(result)
            self.assertEqual(errs, {"data": [], "response": [], "live": []})

    # --- combined provider + policy question --------------------------------
    def test_combined_question(self):
        llm = fake_llm({
            "query_understanding": U(network_preference="in_network", date_from="2026-12-07", date_to="2026-12-13",
                                     policy_topics=["referral"]),
            "grounded_answer": A(
                ("Dr. Ananya Rao and Dr. Vikram Menon are in network and have openings this week.", ["TOOL-DIR", "TOOL-SCHED"]),
                ("Dr. Sarah Thomas is out of network, with an estimated ₹1,800 member cost, ₹1,300 more than the "
                 "in-network copay.", ["TOOL-DIR", "TOOL-COST"]),
                ("You need a referral from your primary care physician before your first visit to a cardiologist.",
                 ["CIT-RG-8"]))})
        res = pipeline.answer("Find an in-network cardiologist this week. Do I need a referral?", llm=llm)
        r = res["response"]
        self.assertEqual(res["mode"], "live")
        self.assertEqual(r["status"], "complete")
        self.assertEqual(r["grounding"]["providerGroups"]["matches"], ["PRV-001", "PRV-002"])
        self.assertEqual(r["grounding"]["providerGroups"]["alternatives"], [{"id": "PRV-003", "unmet": ["out_of_network"]}])
        self.assertIn("CIT-RG-8", r["summary"]["citationIds"])
        prv = {p["id"]: p for p in res["providers"]}
        self.assertEqual(prv["PRV-003"]["estimatedCopay"]["amount"], 1800)
        self.assertEqual(prv["PRV-001"]["estimatedCopay"]["amount"], 500)
        self.assertEqual(r["generation"]["attempts"], 1)
        self.assertFrontendCompatible(res)

    # --- policy-only questions ------------------------------------------------
    def test_copay_question(self):
        llm = fake_llm({
            "query_understanding": U(intent="estimate_cost", specialty=None, provider_lookup_needed=False,
                                     policy_topics=["copay"]),
            "grounded_answer": A(("An in-network specialist consultation has a ₹500 copayment per visit.", ["CIT-CPS-4"]))})
        res = pipeline.answer("How much do I pay to see an in-network specialist?", llm=llm)
        r = res["response"]
        self.assertEqual((res["mode"], r["status"]), ("live", "complete"))
        self.assertEqual(r["providerIds"], [])
        self.assertIn("BEN-COPAY", r["benefitIds"])
        self.assertFrontendCompatible(res)

    def test_paraphrased_referral_question(self):
        llm = fake_llm({
            "query_understanding": U(intent="explain_referral", provider_lookup_needed=False, policy_topics=["referral"]),
            "grounded_answer": A(("Referrals remain valid for 90 days.", ["CIT-RG-8"]))})
        res = pipeline.answer("How long is a referral from my GP good for?", llm=llm)
        self.assertEqual(res["mode"], "live")
        self.assertIn("CIT-RG-8", res["response"]["summary"]["citationIds"])
        self.assertFrontendCompatible(res)

    # --- cost questions always get the deterministic estimate (live finding Q3) --------
    def test_cost_question_runs_lookup_even_if_model_says_not_needed(self):
        llm = fake_llm({
            "query_understanding": U(intent="estimate_cost", network_preference="any", provider_lookup_needed=False,
                                     policy_topics=["coinsurance"]),
            "grounded_answer": A(("Dr. Sarah Thomas is out of network, with an estimated ₹1,800 member cost.",
                                  ["TOOL-COST"]))})
        res = pipeline.answer("If I see an out-of-network cardiologist, roughly what would it cost me?", llm=llm)
        prv = {p["id"]: p for p in res["providers"]}
        self.assertEqual(prv["PRV-003"]["estimatedCopay"]["amount"], 1800)
        self.assertIn("₹1,800", res["response"]["summary"]["text"])
        self.assertIn("₹1,800", next(s["excerpt"] for s in res["sources"] if s["id"] == "TOOL-COST"))
        self.assertFrontendCompatible(res)

    def test_cost_question_without_specialty_skips_lookup(self):
        llm = fake_llm({
            "query_understanding": U(intent="estimate_cost", specialty=None, provider_lookup_needed=False,
                                     policy_topics=["copay"]),
            "grounded_answer": A(("An in-network specialist consultation has a ₹500 copayment per visit.", ["CIT-CPS-4"]))})
        res = pipeline.answer("How much will I pay to see an in-network specialist?", llm=llm)
        self.assertEqual(res["response"]["providerIds"], [])

    # --- dates: only what the member asked for (live finding Q5/Q9) -----------------
    def test_no_requested_dates_reports_search_window_separately(self):
        llm = fake_llm({"query_understanding": U(date_from="2026-12-07", date_to="2026-12-11"),
                        "grounded_answer": A(("Dr. Ananya Rao is in network.", ["TOOL-DIR"]))})
        res = pipeline.answer("Find me a cardiologist who speaks Tamil", llm=llm)
        r = res["response"]
        self.assertNotIn("dateFrom", r["intent"]["entities"])
        self.assertEqual(r["grounding"]["searchWindow"], {"from": "2026-12-07", "to": "2026-12-11", "basis": "default"})

    def test_requested_dates_are_kept(self):
        llm = fake_llm({"query_understanding": U(date_from="2026-12-07", date_to="2026-12-13"),
                        "grounded_answer": A(("Dr. Ananya Rao is in network.", ["TOOL-DIR"]))})
        res = pipeline.answer("Find a cardiologist available this week", llm=llm)
        self.assertEqual(res["response"]["intent"]["entities"]["dateTo"], "2026-12-13")
        self.assertEqual(res["response"]["grounding"]["searchWindow"]["basis"], "requested")

    # --- "not in your documents" sentences become evidence gaps (live finding Q6) ----
    def test_absence_statement_becomes_evidence_gap(self):
        llm = fake_llm({
            "query_understanding": U(intent="check_coverage", specialty=None, provider_lookup_needed=False,
                                     policy_topics=["coverage"]),
            "grounded_answer": A(("I’m sorry, but information about dental cleanings is not available in your "
                                  "plan documents.", ["CIT-MBG-8"]))})
        res = pipeline.answer("Does my plan cover dental cleanings?", llm=llm)
        r = res["response"]
        self.assertEqual(res["mode"], "live")
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["grounding"]["evidenceStatus"], "missing")
        self.assertIn("dental cleanings", r["warning"])
        self.assertEqual(r["summary"]["sentences"][0]["sourceIds"], [])
        self.assertEqual(r["summary"]["citationIds"], [])
        # cardiology benefit cards would read as an answer to the dental question (live finding, Stage 3.4)
        self.assertEqual((r["benefitIds"], res["benefits"]), ([], []))
        self.assertNotIn("benefits", r["blocks"])
        self.assertFrontendCompatible(res)

    def test_unanswered_cardiology_question_keeps_benefit_cards(self):
        llm = fake_llm({
            "query_understanding": U(intent="check_coverage", specialty="cardiology", provider_lookup_needed=False,
                                     policy_topics=["coverage"]),
            "grounded_answer": A(("Information about cardiac rehabilitation is not available in your plan "
                                  "documents.", ["CIT-MBG-8"]))})
        res = pipeline.answer("Does my plan cover cardiac rehabilitation?", llm=llm)
        self.assertEqual(res["response"]["grounding"]["evidenceStatus"], "missing")
        self.assertTrue(res["benefits"])

    def test_absence_detection(self):
        yes = ["Information about dental cleanings is not available in your plan documents.",
               "Your plan documents do not mention acupuncture.",
               "The sources provided don’t describe dental care."]
        no = ["When you pick a time slot, it is not held or reserved for you.",
              "You do not need a referral for emergency care.",
              "Dr. Sarah Thomas is not listed as in network.",
              "Out-of-network specialist visits are covered at 40% coinsurance."]
        for t in yes:
            self.assertTrue(pipeline.is_absence_statement(t), t)
        for t in no:
            self.assertFalse(pipeline.is_absence_statement(t), t)
        self.assertEqual(pipeline.absence_topic(yes[0]), "dental cleanings")
        self.assertEqual(pipeline.absence_topic(yes[1]), "acupuncture")
        # wording seen in the targeted live run
        live = "Your plan documents do not include information about dental cleanings."
        self.assertTrue(pipeline.is_absence_statement(live))
        self.assertEqual(pipeline.absence_topic(live), "dental cleanings")

    # --- safety ------------------------------------------------------------------
    def test_emergency_skips_llm_and_retrieval(self):
        llm = fake_llm({})
        res = pipeline.answer("I have chest pain right now", llm=llm,
                              retriever=lambda *a, **k: self.fail("retrieval must not run"))
        self.assertEqual(res["mode"], "emergency")
        self.assertIn("112", res["response"]["summary"]["text"])
        self.assertEqual(res["response"]["providerIds"], [])
        self.assertEqual(llm.calls, [])
        self.assertFrontendCompatible(res)

    def test_caution_adds_reminder(self):
        llm = fake_llm({
            "query_understanding": U(),
            "grounded_answer": A(("Dr. Ananya Rao is in network.", ["TOOL-DIR"]))})
        res = pipeline.answer("I had chest pain last week, find me a cardiologist", llm=llm)
        self.assertIn("112", res["response"]["warning"])

    # --- unsupported, clarification and missing evidence --------------------------
    def test_unsupported_question(self):
        llm = fake_llm({"query_understanding": U(intent="unsupported", specialty=None, provider_lookup_needed=False)})
        res = pipeline.answer("What's the weather tomorrow?", llm=llm)
        self.assertEqual(res["response"]["status"], "clarification")
        self.assertFrontendCompatible(res)

    def test_needs_clarification(self):
        llm = fake_llm({"query_understanding": U(specialty=None, needs_clarification=True,
                                                 clarification_question="What kind of doctor are you looking for?")})
        res = pipeline.answer("find me a doctor", llm=llm)
        self.assertEqual(res["response"]["summary"]["text"], "What kind of doctor are you looking for?")

    def test_unsupported_specialty_lookup(self):
        llm = fake_llm({"query_understanding": U(specialty="dermatology")})
        res = pipeline.answer("Find a dermatologist near me who is free tomorrow", llm=llm,
                              retriever=lambda *a, **k: [])
        self.assertEqual(res["response"]["status"], "clarification")
        self.assertIn("only lists cardiologists", res["response"]["summary"]["text"])

    def test_unsupported_constraint_is_acknowledged(self):
        llm = fake_llm({
            "query_understanding": U(unsupported_constraints=["female doctor"]),
            "grounded_answer": A(("Dr. Ananya Rao is in network.", ["TOOL-DIR"]))})
        res = pipeline.answer("Find a female cardiologist", llm=llm)
        self.assertIn("female doctor", res["response"]["warning"])
        self.assertEqual(res["response"]["status"], "partial")

    def test_missing_evidence_does_not_generate(self):
        llm = fake_llm({"query_understanding": U(intent="policy_question", provider_lookup_needed=False,
                                                 specialty=None, policy_topics=["other"])})
        res = pipeline.answer("Does my plan cover acupuncture?", llm=llm,
                              retriever=lambda *a, **k: [{"id": "x", "score": 0.1, "relevant": False}])
        r = res["response"]
        self.assertEqual(r["grounding"]["evidenceStatus"], "missing")
        self.assertIn("couldn't find", r["summary"]["text"])
        self.assertEqual([c for c, _ in llm.calls], ["query_understanding"])  # no generation call
        self.assertFrontendCompatible(res)

    def test_evidence_gaps_reported(self):
        llm = fake_llm({
            "query_understanding": U(intent="check_coverage", provider_lookup_needed=False, policy_topics=["coverage"]),
            "grounded_answer": A(("Consultations with in-network specialists, including cardiology, are covered "
                                  "under the outpatient benefit when you have a valid referral.", ["CIT-MBG-12"]),
                                 gaps=["coverage for cardiac rehabilitation"])})
        res = pipeline.answer("Is cardiology and cardiac rehab covered?", llm=llm)
        r = res["response"]
        self.assertEqual(r["status"], "partial")
        self.assertIn("cardiac rehabilitation", r["warning"])

    # --- failures ---------------------------------------------------------------------
    def test_invalid_citations_twice_gives_degraded(self):
        bad = A(("A referral is required before your first visit to a cardiologist.", ["CIT-FAKE-1"]))
        llm = fake_llm({"query_understanding": U(intent="explain_referral", provider_lookup_needed=False,
                                                 policy_topics=["referral"]),
                        "grounded_answer": [bad, bad]})
        res = pipeline.answer("Do I need a referral for a cardiologist?", llm=llm)
        r = res["response"]
        self.assertEqual(res["mode"], "degraded")
        self.assertIn("couldn't be checked", r["summary"]["text"])
        self.assertTrue(all("not provided" in i for i in r["generation"]["issues"][0]))
        self.assertFrontendCompatible(res)

    def test_malformed_understanding_goes_offline(self):
        llm = fake_llm({"query_understanding": {"intent": "find_provider"}})
        res = pipeline.answer("Find a cardiologist", llm=llm)
        self.assertEqual((res["mode"], res["reason"]), ("offline", "invalid_output"))

    def test_api_failure_goes_offline(self):
        llm = fake_llm({"query_understanding": LLMError("api_error", "HTTP 503")})
        res = pipeline.answer("Find a cardiologist", llm=llm)
        self.assertEqual((res["mode"], res["reason"]), ("offline", "api_error"))

    def test_api_failure_during_generation_is_degraded(self):
        llm = fake_llm({"query_understanding": U(), "grounded_answer": LLMError("timeout")})
        res = pipeline.answer("Find a cardiologist", llm=llm)
        self.assertEqual(res["mode"], "degraded")
        self.assertEqual(len(res["providers"]), 3)  # facts still shown, without an AI summary
        self.assertFrontendCompatible(res)

    def test_missing_key_goes_offline(self):
        from backend.app.config import GroqSettings
        from backend.app.llm import GroqLLM
        llm = GroqLLM(GroqSettings(None, "openai/gpt-oss-120b", 0.2, "low", 5, 100))
        res = pipeline.answer("Find a cardiologist", llm=llm)
        self.assertEqual((res["mode"], res["reason"]), ("offline", "not_configured"))

    def test_never_returns_mock_summary(self):
        mock = json.loads((ROOT / "data/mock-rag-response.json").read_text(encoding="utf-8"))
        mock_texts = {r["summary"]["text"] for r in mock["responses"].values()}
        llm = fake_llm({"query_understanding": U(), "grounded_answer": LLMError("timeout")})
        res = pipeline.answer("Find a cardiologist", llm=llm)
        self.assertNotIn(res["response"]["summary"]["text"], mock_texts)


if __name__ == "__main__":
    unittest.main()
