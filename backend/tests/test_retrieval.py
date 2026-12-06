"""Stage 3.2 checks: semantic retrieval over the indexed knowledge base.

Requires `backend/scripts/ingest.py` to have been run.
Run:  .venv\\Scripts\\python -m unittest backend.tests.test_retrieval -v
"""
import sys
import unittest

from backend.app import rag

# (question, acceptable (document, page) answers). Questions are paraphrased on
# purpose: few of them reuse the wording of the documents.
CASES = [
    ("Do I need a referral to see a cardiologist?", {("DOC-RG-2026", 8), ("DOC-RG-2026", 6)}),
    ("How long is a referral from my GP good for?", {("DOC-RG-2026", 8)}),
    ("How do I get my doctor to refer me to a heart specialist?", {("DOC-RG-2026", 10)}),
    ("What do I pay to see an in-network specialist?", {("DOC-CPS-2026", 4)}),
    ("How much would an out-of-network heart doctor cost me?", {("DOC-CPS-2026", 4)}),
    ("Is a cardiology consultation covered by my plan?", {("DOC-MBG-2026", 12)}),
    ("Has my deductible been taken into account in the estimate?", {("DOC-CPS-2026", 3)}),
    ("Are heart tests like an ECG covered?", {("DOC-MBG-2026", 7)}),
    ("If I pick a time slot, is it reserved for me?", {("DOC-APR-2026", 3)}),
    ("What should I bring to my appointment?", {("DOC-APR-2026", 5)}),
    ("How do I cancel an appointment request?", {("DOC-APR-2026", 6)}),
    ("Does my plan cover dental care?", {("DOC-MBG-2026", 8)}),
    ("Is emergency care covered if the hospital is out of network?", {("DOC-MBG-2026", 9)}),
]
# Questions the documents do not answer: the top passage should fall below the threshold.
OFF_TOPIC = [
    "What will the weather be in Bengaluru tomorrow?",
    "Recommend a good laptop for programming",
]
# Symptom descriptions do not match policy wording well with MiniLM. Printed as a
# diagnostic only: emergencies must be handled by a deterministic safety rule in
# Stage 3.3, never left to retrieval.
DIAGNOSTIC = "I have chest pain right now, what should I do?"


def rank_of(hits, expected):
    return next((i for i, h in enumerate(hits, 1) if (h["document_id"], h["page"]) in expected), None)


class Retrieval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.stdout.reconfigure(encoding="utf-8")
        cls.results = {q: rag.retrieve(q, k=rag.DEFAULT_K) for q, _ in CASES}

    def test_expected_passage_is_retrieved(self):
        ranks = []
        print(f"\n  {'question':<60} {'top hit':<22} score  rank")
        for q, expected in CASES:
            hits = self.results[q]
            r = rank_of(hits, expected)
            ranks.append(r)
            top = hits[0]
            print(f"  {q[:60]:<60} {top['document_id'] + ' p' + str(top['page']):<22} {top['score']:.3f}  {r}")
        n = len(CASES)
        h1 = sum(r == 1 for r in ranks)
        h3 = sum(r is not None and r <= 3 for r in ranks)
        h5 = sum(r is not None for r in ranks)
        mrr = sum(1 / r for r in ranks if r) / n
        print(f"  hit@1 {h1}/{n} · hit@3 {h3}/{n} · hit@{rag.DEFAULT_K} {h5}/{n} · MRR {mrr:.2f}")
        self.assertEqual(h5, n, f"every question should find its passage in the top {rag.DEFAULT_K} passed to generation")

    def test_relevant_hits_clear_threshold(self):
        for q, expected in CASES:
            best = next(h for h in self.results[q] if (h["document_id"], h["page"]) in expected)
            self.assertTrue(best["relevant"], f"{q}: score {best['score']}")

    def test_off_topic_questions_have_no_relevant_evidence(self):
        for q in OFF_TOPIC:
            top = rag.retrieve(q, k=1)[0]
            print(f"\n  off-topic: {q} → {top['document_id']} p{top['page']} score {top['score']:.3f}")
            self.assertFalse(top["relevant"], f"{q}: score {top['score']}")

    def test_symptom_question_diagnostic(self):
        hits = rag.retrieve(DIAGNOSTIC, k=rag.DEFAULT_K)
        print(f"\n  diagnostic: {DIAGNOSTIC} → top score {hits[0]['score']:.3f}, "
              f"emergency section rank {rank_of(hits, {('DOC-MBG-2026', 9)})}")

    def test_hits_carry_citation_metadata(self):
        hits = self.results["How long is a referral from my GP good for?"]
        h = next(h for h in hits if h["id"] == "DOC-RG-2026:p8:c0")
        for key in ("id", "document_id", "title", "page", "section", "section_title", "text", "effective_date", "score"):
            self.assertIn(key, h)
        self.assertEqual((h["page"], h["section"]), (8, "2.1"))
        self.assertIn("Referrals remain valid for 90 days.", h["text"])

    def test_document_filter(self):
        hits = rag.retrieve("copayment for specialists", k=3, document_ids=["DOC-CPS-2026"])
        self.assertTrue(all(h["document_id"] == "DOC-CPS-2026" for h in hits))


if __name__ == "__main__":
    unittest.main()
