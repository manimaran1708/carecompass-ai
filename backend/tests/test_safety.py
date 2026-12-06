"""Emergency safeguard tests. A limited demonstration safeguard, not validated triage."""
import unittest

from backend.app.safety import check

URGENT = [
    "I have chest pain right now, what should I do?",
    "My father collapsed and isn't breathing",
    "I think I'm having a stroke",
    "I can't breathe properly",
    "There is severe bleeding that won't stop, help",
    "I have chest pain again today",
    "my wife is having a seizure",
]
INFORMATIONAL = [
    "Is emergency care covered if the hospital is out of network?",
    "Is chest pain treatment covered by my plan?",
    "What are the signs of a heart attack?",
    "Do I need a referral for emergency care?",
]
NEGATED = [
    "No chest pain, I just want a routine heart check-up",
    "I don't have chest pain but my doctor wants a cardiology review",
    "I am not having any shortness of breath, just need a follow-up",
]
NON_URGENT = [
    "Find a cardiologist near me who accepts my insurance",
    "What is my copay for a specialist?",
    "Book a heart check-up next week",
]
CAUTION = [
    "I had chest pain last week and want to see a cardiologist",
    "Find a cardiologist for chest pain",
]


class Safety(unittest.TestCase):
    def test_urgent(self):
        for q in URGENT:
            self.assertEqual(check(q).level, "urgent", q)

    def test_informational_not_urgent(self):
        for q in INFORMATIONAL:
            self.assertEqual(check(q).level, "none", q)

    def test_negated_not_urgent(self):
        for q in NEGATED:
            self.assertEqual(check(q).level, "none", q)

    def test_routine_not_urgent(self):
        for q in NON_URGENT:
            self.assertEqual(check(q).level, "none", q)

    def test_past_or_bare_mentions_get_a_caution(self):
        for q in CAUTION:
            self.assertEqual(check(q).level, "caution", q)


if __name__ == "__main__":
    unittest.main()
