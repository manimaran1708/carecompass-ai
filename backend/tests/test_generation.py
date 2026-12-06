"""Claim-support validation tests for grounded generation (no API calls)."""
import unittest

from backend.app.generation import Answer, Context, generate, validate_answer
from backend.app.llm import LLMError, fake_llm

CTX = Context(
    policy={
        "CIT-RG-8": {"title": "Referral Guidelines", "page": 8, "section": "2.1 When a referral is required",
                     "text": "A referral from your primary care physician is required before your first visit to a "
                             "cardiologist. Referrals remain valid for 90 days."},
        "CIT-CPS-4": {"title": "Copayment Schedule", "page": 4, "section": "Table 2",
                      "text": "In-network specialist consultation: ₹500 copayment per visit. Out-of-network specialist "
                              "consultation: 40% coinsurance after deductible."},
        "CIT-MBG-9": {"title": "Member Benefits Guide", "page": 9, "section": "3.5 Emergency care",
                      "text": "You do not need a referral for emergency care. Emergency care is covered whether the "
                              "hospital is in network or out of network."},
    },
    tools={"TOOL-DIR": "- Dr. Ananya Rao, Cardiology, Lakeview Heart Clinic: 1.8 km away, in network.",
           "TOOL-COST": "- Dr. Sarah Thomas (out of network): estimated ₹1,800 member cost. That is ₹1,300 more."},
)


def ans(*sentences, gaps=()):
    return Answer.model_validate({"sentences": [{"text": t, "source_ids": ids} for t, ids in sentences],
                                  "evidence_gaps": list(gaps)})


class ClaimSupport(unittest.TestCase):
    def test_supported_answer_passes(self):
        a = ans(("You need a referral from your primary care physician before your first cardiologist visit, "
                 "and it remains valid for 90 days.", ["CIT-RG-8"]),
                ("An in-network specialist visit has a ₹500 copayment.", ["CIT-CPS-4"]),
                ("Dr. Ananya Rao is in network and 1.8 km away.", ["TOOL-DIR"]),
                ("Dr. Sarah Thomas has an estimated ₹1,800 cost, ₹1,300 more.", ["TOOL-COST"]))
        self.assertEqual(validate_answer(a, CTX), [])

    def test_unknown_citation(self):
        a = ans(("A referral is required before your first visit to a cardiologist.", ["CIT-RG-99"]))
        self.assertTrue(any("not provided" in i for i in validate_answer(a, CTX)))

    def test_uncited_sentence(self):
        a = ans(("A referral is required.", []))
        self.assertTrue(any("no source" in i for i in validate_answer(a, CTX)))

    def test_invented_amount(self):
        a = ans(("An in-network specialist visit has a ₹750 copayment.", ["CIT-CPS-4"]))
        self.assertTrue(any("₹750" in i for i in validate_answer(a, CTX)))

    def test_amount_cited_to_wrong_source(self):
        a = ans(("Your referral is required and costs ₹500.", ["CIT-RG-8"]))
        self.assertTrue(any("₹500" in i for i in validate_answer(a, CTX)))

    def test_invented_doctor(self):
        a = ans(("Dr. Priya Nair is in network and 1.8 km away.", ["TOOL-DIR"]))
        self.assertTrue(any("Priya Nair" in i for i in validate_answer(a, CTX)))

    def test_unsupported_policy_claim(self):
        a = ans(("Physiotherapy sessions are unlimited under the wellness programme.", ["CIT-RG-8"]))
        self.assertTrue(any("not supported closely enough" in i for i in validate_answer(a, CTX)))

    def test_wrong_polarity_referral(self):
        a = ans(("You don't need a referral before your first visit to a cardiologist.", ["CIT-RG-8"]))
        self.assertTrue(any("referral isn't needed" in i for i in validate_answer(a, CTX)))

    def test_supported_negative_referral(self):
        a = ans(("You do not need a referral for emergency care.", ["CIT-MBG-9"]))
        self.assertEqual(validate_answer(a, CTX), [])

    def test_booking_language_rejected(self):
        a = ans(("Your appointment with Dr. Ananya Rao is booked.", ["TOOL-DIR"]))
        self.assertTrue(any("booked" in i for i in validate_answer(a, CTX)))

    def test_retry_then_success(self):
        bad = {"sentences": [{"text": "A visit costs ₹999.", "source_ids": ["CIT-CPS-4"]}], "evidence_gaps": []}
        good = {"sentences": [{"text": "An in-network specialist consultation has a ₹500 copayment per visit.",
                               "source_ids": ["CIT-CPS-4"]}], "evidence_gaps": []}
        llm = fake_llm({"grounded_answer": [bad, good]})
        g = generate("What is my copay?", CTX, llm)
        self.assertEqual(g.attempts, 2)
        self.assertIn("₹999", llm.calls[1][1])  # feedback was sent back

    def test_malformed_output_raises(self):
        llm = fake_llm({"grounded_answer": {"answer": "not the schema"}})
        with self.assertRaises(LLMError) as cm:
            generate("What is my copay?", CTX, llm)
        self.assertEqual(cm.exception.kind, "invalid_output")


class DoctorNames(unittest.TestCase):
    """Short names are accepted only when they identify exactly one doctor; no fuzzy matching."""
    DIR = ("- Dr. Ananya Rao, Cardiology: 1.8 km away, in network.\n"
           "- Dr. Vikram Menon, Cardiology: 3.4 km away, in network.\n"
           "- Dr. Sarah Thomas, Cardiology: 9.6 km away, out of network.")

    def issues(self, sentence, tools=None, cite=("TOOL-DIR",)):
        ctx = Context(policy={}, tools=tools or {"TOOL-DIR": self.DIR})
        return validate_answer(ans((sentence, list(cite))), ctx)

    def test_full_names_accepted(self):
        self.assertEqual(self.issues("Dr. Ananya Rao and Dr. Vikram Menon are in network."), [])

    def test_unique_surname_accepted(self):
        self.assertEqual(self.issues("Dr. Rao is 1.8 km away and Dr. Menon is 3.4 km away."), [])
        self.assertEqual(self.issues("Dr Thomas is out of network."), [])

    def test_wrong_full_name_rejected(self):
        self.assertTrue(any("Vikram Rao" in i for i in self.issues("Dr. Vikram Rao is in network.")))

    def test_fabricated_provider_rejected(self):
        self.assertTrue(any("Dr. Nair" in i for i in self.issues("Dr. Nair is in network.")))
        self.assertTrue(any("Priya Nair" in i for i in self.issues("Dr. Priya Nair is in network.")))

    def test_first_name_only_rejected(self):
        self.assertTrue(self.issues("Dr. Ananya is in network."))

    def test_ambiguous_surname_rejected(self):
        tools = {"TOOL-DIR": self.DIR + "\n- Dr. Kiran Rao, Cardiology: 5.0 km away, in network."}
        self.assertTrue(any("ambiguous" in i for i in self.issues("Dr. Rao is in network.", tools)))
        self.assertEqual(self.issues("Dr. Kiran Rao is in network.", tools), [])

    def test_ambiguous_across_uncited_sources_rejected(self):
        tools = {"TOOL-DIR": "- Dr. Ananya Rao, Cardiology: 1.8 km away, in network.",
                 "TOOL-SCHED": "- Dr. Kiran Rao: earliest opening Mon 7 Dec, 9:00 am IST."}
        self.assertTrue(any("ambiguous" in i for i in self.issues("Dr. Rao is in network.", tools)))

    def test_surname_must_be_in_cited_source(self):
        tools = {"TOOL-DIR": "- Dr. Ananya Rao, Cardiology: 1.8 km away, in network.",
                 "TOOL-COST": "- Dr. Sarah Thomas (out of network): estimated ₹1,800 member cost."}
        self.assertTrue(any("Dr. Thomas" in i for i in self.issues("Dr. Thomas is out of network.", tools)))


class FigureMatching(unittest.TestCase):
    """Whole-value comparison of figures (regression for the substring issue)."""

    def check(self, sentence, source):
        ctx = Context(policy={}, tools={"TOOL-X": source})
        return validate_answer(ans((sentence, ["TOOL-X"])), ctx)

    def assertAccepted(self, sentence, source):
        self.assertEqual(self.check(sentence, source), [], f"{sentence!r} vs {source!r}")

    def assertRejected(self, sentence, source):
        self.assertTrue(self.check(sentence, source), f"{sentence!r} should be rejected against {source!r}")

    def test_500_is_not_4500(self):
        self.assertRejected("The estimated cost is ₹500.", "Listed fee ₹4500.")
        self.assertRejected("The estimated cost is ₹500.", "Listed fee ₹4,500.")
        self.assertRejected("The listed fee is ₹4,500.", "Your copay is ₹500.")
        self.assertRejected("The estimate is ₹800.", "Estimated ₹1,800 member cost.")

    def test_currency_formats(self):
        self.assertAccepted("The estimate is ₹1,800.", "Estimated ₹1800 member cost.")
        self.assertAccepted("The estimate is ₹1800.", "Estimated ₹1,800 member cost.")
        self.assertAccepted("You pay Rs. 500 per visit.", "₹500 copayment per visit.")
        self.assertAccepted("You pay INR 500 per visit.", "₹500 copayment per visit.")
        self.assertAccepted("The estimate is ₹1,800.00.", "Estimated ₹1,800 member cost.")
        self.assertAccepted("The fee is ₹4,500 and you pay ₹1,800.", "₹1,800 = 40% × ₹4,500 listed fee")

    def test_percentages(self):
        self.assertAccepted("Coinsurance is 40%.", "40% coinsurance after deductible.")
        self.assertAccepted("Coinsurance is 40 per cent.", "40% coinsurance after deductible.")
        self.assertRejected("Coinsurance is 4%.", "40% coinsurance after deductible.")
        self.assertRejected("Coinsurance is 40%.", "140% of the fee.")

    def test_dates_distances_times_still_accepted(self):
        src = "Dr. Vikram Menon: 3.4 km away; earliest opening Mon 7 Dec, 9:00 am IST. Referrals remain valid for 90 days."
        self.assertAccepted("Dr. Vikram Menon is 3.4 km away.", src)
        self.assertAccepted("Dr. Vikram Menon is 3.4 kilometres away.", src)
        self.assertAccepted("The earliest opening is on 7 December at 9:00 am.", src)
        self.assertAccepted("The earliest opening is at 9:00.", src)
        self.assertAccepted("A referral lasts 90 days.", src)
        self.assertRejected("Dr. Vikram Menon is 4 km away.", src)
        self.assertRejected("The earliest opening is on 17 Dec.", src)
        self.assertRejected("The earliest opening is at 9:00 pm.", src)
        self.assertRejected("A referral lasts 9 days.", src)

    def test_citation_identifiers_and_sections_not_treated_as_figures(self):
        self.assertAccepted("See CIT-CPS-4, section 2.1 on page 8 of DOC-RG-2026.", "Referral Guidelines.")


if __name__ == "__main__":
    unittest.main()
