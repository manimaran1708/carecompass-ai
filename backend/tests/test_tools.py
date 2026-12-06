"""Deterministic lookup and cost tests (no LLM)."""
import unittest

from backend.app import tools


class Tools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = tools.verify_policy_parameters()

    def ids(self, rows):
        return [r.provider["id"] for r in rows]

    def test_all_parameters_verified_against_index(self):
        self.assertTrue(all(p.verified for p in self.params.values()),
                        {k: p.verified for k, p in self.params.items()})

    def test_unverifiable_parameter_is_not_used(self):
        chunks = [c for c in tools.indexed_chunks() if c["document_id"] != "DOC-CPS-2026"]
        params = tools.verify_policy_parameters(chunks)
        self.assertFalse(params["inNetworkSpecialistCopay"].verified)
        prv = next(p for p in tools.providers_data()["providers"] if p["network"] == "in_network")
        cost = tools.estimate_cost(prv, params)
        self.assertIsNone(cost.amount)
        self.assertIn("couldn't be confirmed", cost.uncertainty)

    def test_costs(self):
        r = tools.lookup_providers(params=self.params)
        by = {x.provider["id"]: x.cost for x in r.matches + r.alternatives}
        self.assertEqual(by["PRV-001"].amount, 500)
        self.assertEqual(by["PRV-002"].amount, 500)
        oon = by["PRV-003"]
        self.assertEqual((oon.amount, oon.rate, oon.listed_fee, oon.extra_vs_in_network), (1800, 0.4, 4500, 1300))
        self.assertEqual(oon.assumption, "Deductible already met")

    def test_missing_fee_gives_uncertainty(self):
        prv = dict(next(p for p in tools.providers_data()["providers"] if p["network"] == "out_of_network"))
        prv["listedConsultationFee"] = None
        cost = tools.estimate_cost(prv, self.params)
        self.assertIsNone(cost.amount)
        self.assertIn("no listed consultation fee", cost.uncertainty)

    def test_network_filter_keeps_alternatives_separate(self):
        r = tools.lookup_providers(network="in_network")
        self.assertEqual(sorted(self.ids(r.matches)), ["PRV-001", "PRV-002"])
        self.assertEqual(self.ids(r.alternatives), ["PRV-003"])
        self.assertEqual(r.alternatives[0].unmet, ["out_of_network"])

    def test_unspecified_network_includes_out_of_network(self):
        r = tools.lookup_providers(network="unspecified")
        self.assertEqual(len(r.matches), 3)

    def test_distance_filter(self):
        r = tools.lookup_providers(max_distance_km=2)
        self.assertEqual(self.ids(r.matches), ["PRV-001"])
        self.assertTrue(all("beyond_distance" in a.unmet for a in r.alternatives))

    def test_date_filter(self):
        r = tools.lookup_providers(date_from="2026-12-10", date_to="2026-12-10")
        for m in r.matches:
            self.assertTrue(all(s.startswith("2026-12-10") for s in m.slots_in_range))
        for a in r.alternatives:
            self.assertIn("no_openings", a.unmet)

    def test_earliest_sorting(self):
        r = tools.lookup_providers(network="in_network", earliest=True)
        firsts = [m.earliest for m in r.matches]
        self.assertEqual(firsts, sorted(firsts))
        self.assertEqual(r.matches[0].provider["id"], "PRV-002")  # Mon 7 Dec 9:00 am

    def test_no_slots_before_reference_time(self):
        r = tools.lookup_providers()
        for m in r.matches:
            self.assertTrue(all(s >= "2026-12-07T08:00:00+05:30" for s in m.slots_in_range))

    def test_dates_outside_window_are_acknowledged(self):
        r = tools.lookup_providers(date_from="2027-01-05", date_to="2027-01-06")
        self.assertEqual(r.matches, [])
        self.assertTrue(any("can't be checked" in n for n in r.notes))

    def test_unsupported_specialty(self):
        r = tools.lookup_providers(specialty="dermatology")
        self.assertFalse(r.supported_specialty)
        self.assertEqual(r.matches + r.alternatives, [])


if __name__ == "__main__":
    unittest.main()
