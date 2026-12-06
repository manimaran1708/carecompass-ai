"""Question-understanding post-processing (no API calls)."""
import unittest

from backend.app.llm import fake_llm
from backend.app.understanding import mentions_time_frame, understand


def raw(**kw):
    base = {"intent": "find_provider", "specialty": "cardiology", "network_preference": "unspecified",
            "max_distance_km": None, "date_from": "2026-12-07", "date_to": "2026-12-11", "earliest_requested": False,
            "provider_lookup_needed": True, "policy_topics": [], "unsupported_constraints": [],
            "needs_clarification": False, "clarification_question": None}
    base.update(kw)
    return base


class DateGuard(unittest.TestCase):
    def test_unrequested_dates_are_dropped(self):
        for q in ["Find me a cardiologist who speaks Tamil and has 20 years of experience",
                  "Who is the earliest available in-network cardiologist within 5 km?"]:
            u = understand(q, fake_llm({"query_understanding": raw()}))
            self.assertIsNone(u.date_from, q)
            self.assertIsNone(u.date_to, q)

    def test_requested_dates_are_kept(self):
        u = understand("Find a cardiologist available this week",
                       fake_llm({"query_understanding": raw(date_to="2026-12-13")}))
        self.assertEqual(u.date_to.isoformat(), "2026-12-13")

    def test_time_frame_detection(self):
        yes = ["available this week", "free tomorrow", "Anyone free on Tuesday?", "Can I go on 9 Dec?",
               "next Monday please", "within 3 days", "What about Wed morning", "on 2026-12-09", "today"]
        no = ["earliest available in-network cardiologist within 5 km", "speaks Tamil, 20 years of experience",
              "Does my plan cover dental cleanings?", "How much will I pay?"]
        for q in yes:
            self.assertTrue(mentions_time_frame(q), q)
        for q in no:
            self.assertFalse(mentions_time_frame(q), q)


if __name__ == "__main__":
    unittest.main()
