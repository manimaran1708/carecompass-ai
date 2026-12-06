"""Stage 3.1 checks: PDFs, page references and structured-data consistency.

Run:  .venv\\Scripts\\python -m unittest backend.tests.test_kb -v
"""
import json
import unittest
from pathlib import Path

import pymupdf

from backend.app.rag import normalize_text

ROOT = Path(__file__).resolve().parents[2]
DATA, KB = ROOT / "data", ROOT / "backend" / "kb"
DOC_FILES = {d["id"]: KB / "pdf" / d["file"]
             for d in json.loads((KB / "manifest.json").read_text(encoding="utf-8"))["documents"]}
TITLE_TO_DOC = {"Member Benefits Guide": "DOC-MBG-2026", "Copayment Schedule": "DOC-CPS-2026",
                "Referral Guidelines": "DOC-RG-2026"}


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def page_text(doc_id, page):
    with pymupdf.open(DOC_FILES[doc_id]) as d:
        return normalize_text(d[page - 1].get_text())


class KnowledgeBase(unittest.TestCase):
    def test_four_documents_exist(self):
        self.assertEqual(len(DOC_FILES), 4)
        for path in DOC_FILES.values():
            self.assertTrue(path.exists(), path)

    def test_every_page_is_marked_fictional(self):
        for doc_id, path in DOC_FILES.items():
            with pymupdf.open(path) as d:
                for i, page in enumerate(d, start=1):
                    self.assertIn("FICTIONAL", page.get_text(), f"{doc_id} p{i}")
                    self.assertIn(f"Page {i} of {d.page_count}", page.get_text(), f"{doc_id} p{i}")

    def test_existing_citations_are_verbatim_on_their_pdf_page(self):
        mock = load("mock-rag-response.json")
        for s in (s for s in mock["sources"] if s["kind"] == "policy_document"):
            doc_id = TITLE_TO_DOC[s["title"]]
            self.assertEqual(doc_id, s["documentId"])
            text = page_text(doc_id, s["page"])
            self.assertIn(s["excerpt"], text, f"{s['id']} not found on page {s['page']}")
            self.assertIn(s["section"].split(" ", 1)[0], text)

    def test_rupee_sign_round_trips(self):
        self.assertIn("₹500 copayment per visit", page_text("DOC-CPS-2026", 4))

    def test_policy_parameters_quote_their_pages(self):
        for name, p in load("policy-parameters.json")["parameters"].items():
            self.assertIn(p["quote"], page_text(p["documentId"], p["page"]), name)

    def test_no_slot_holding_claim_in_new_material(self):
        for doc_id in DOC_FILES:
            with pymupdf.open(DOC_FILES[doc_id]) as d:
                text = " ".join(p.get_text() for p in d).lower()
            self.assertNotIn("held for", text)
        self.assertIn("does not hold or reserve", load("availability.json")["notice"])


class StructuredData(unittest.TestCase):
    def setUp(self):
        self.mock = load("mock-rag-response.json")
        self.providers = load("providers.json")["providers"]
        self.avail = load("availability.json")
        self.params = load("policy-parameters.json")["parameters"]

    def test_providers_match_existing_records(self):
        mock = {p["id"]: p for p in self.mock["providers"]}
        self.assertEqual({p["id"] for p in self.providers}, set(mock))
        for p in self.providers:
            for k in ("name", "clinic", "distanceKm", "network", "referralRequired"):
                self.assertEqual(p[k], mock[p["id"]][k], f"{p['id']}.{k}")
            self.assertNotIn("estimatedCopay", p)  # costs are calculated, never stored

    def test_availability_matches_and_is_in_window(self):
        for p in self.mock["providers"]:
            self.assertEqual(self.avail["slots"][p["id"]], p["availability"])
            for iso in p["availability"]:
                self.assertTrue(self.avail["windowStart"] <= iso[:10] <= self.avail["windowEnd"], iso)
        self.assertEqual(self.avail["asOf"], "2026-12-07T08:00:00+05:30")

    def test_deterministic_costs_reproduce_existing_estimates(self):
        copay = self.params["inNetworkSpecialistCopay"]["value"]["amount"]
        rate = self.params["outOfNetworkSpecialistCoinsurance"]["value"]
        for p in self.providers:
            expected = next(m for m in self.mock["providers"] if m["id"] == p["id"])["estimatedCopay"]["amount"]
            cost = copay if p["network"] == "in_network" else round(rate * p["listedConsultationFee"]["amount"])
            self.assertEqual(cost, expected, p["id"])

    def test_mock_fallback_unchanged_shape(self):
        self.assertEqual(self.mock["schemaVersion"], "1.1")
        self.assertEqual(self.mock["generatedAt"], "2026-12-07T08:00:00+05:30")


if __name__ == "__main__":
    unittest.main()
