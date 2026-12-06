"""FastAPI server tests (no Groq calls): file allowlist, security headers,
API contract, error handling, limits and caching."""
import json
import unittest

from fastapi.testclient import TestClient

from backend.app import server
from backend.app.llm import LLMError, fake_llm
from backend.tests.test_pipeline import A, U


def client(llm=None, **kw):
    kw.setdefault("warm_index", False)
    return TestClient(server.create_app(llm if llm is not None else fake_llm({}), **kw))


def live_llm():
    return fake_llm({
        "query_understanding": U(intent="explain_referral", specialty="cardiology", provider_lookup_needed=False,
                                 policy_topics=["referral"]),
        "grounded_answer": A(("Referrals remain valid for 90 days.", ["CIT-RG-8"]))})


class StaticFiles(unittest.TestCase):
    def setUp(self):
        self.c = client()

    def test_public_pages_and_assets(self):
        for path, ctype in [("/", "text/html"), ("/index.html", "text/html"), ("/results.html", "text/html"),
                            ("/styles/results.css", "text/css"), ("/scripts/results.js", "text/javascript"),
                            ("/assets/images/hero/medical-hero.png", "image/png"),
                            ("/data/mock-rag-response.json", "application/json")]:
            r = self.c.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertTrue(r.headers["content-type"].startswith(ctype), (path, r.headers["content-type"]))

    def test_every_listed_file_exists(self):
        for p in server.PUBLIC_FILES:
            self.assertTrue((server.ROOT / p).is_file(), p)

    def test_private_files_are_not_served(self):
        blocked = ["/.env", "/.env.example", "/.git/config", "/.git/HEAD", "/.gitignore", "/.venv/pyvenv.cfg",
                   "/.claude/launch.json", "/backend/app/config.py", "/backend/app/server.py",
                   "/backend/kb/pdf/referral-guidelines.pdf", "/backend/kb/source/referral-guidelines.md",
                   "/backend/eval/live_results.json", "/backend/.chroma/chroma.sqlite3",
                   "/data/providers.json", "/data/member.json", "/data/policy-parameters.json",
                   "/requirements.txt", "/PROJECT_STATUS.md", "/design/DESIGN_AUDIT.md",
                   "/assets/images/references/gradient-reference.png", "/styles/", "/scripts", "/data/",
                   "/index.html/", "/INDEX.HTML", "/index.html.bak"]
        for path in blocked:
            r = self.c.get(path)
            self.assertEqual(r.status_code, 404, path)
            self.assertNotIn("GROQ", r.text)

    def test_traversal_is_not_possible(self):
        for path in ["/styles/../.env", "/styles/..%2f.env", "/styles/%2e%2e/%2e%2e/.env", "/%2e%2e/.env",
                     "/scripts/..\\..\\.env", "/./.env", "//.env", "/styles/%2E%2E%2Fbackend%2Fapp%2Fconfig.py"]:
            # full URL, so "//.env" is sent as a path rather than read as a host name by the client
            r = self.c.get("http://testserver" + path)
            self.assertEqual(r.status_code, 404, path)

    def test_favicon_is_empty_not_an_error(self):
        r = self.c.get("/favicon.ico")
        self.assertEqual((r.status_code, r.content), (204, b""))

    def test_docs_and_schema_disabled(self):
        for path in ["/docs", "/redoc", "/openapi.json"]:
            self.assertEqual(self.c.get(path).status_code, 404, path)

    def test_write_methods_rejected_on_pages(self):
        self.assertEqual(self.c.post("/index.html").status_code, 405)
        self.assertEqual(self.c.delete("/scripts/results.js").status_code, 405)

    def test_security_headers(self):
        for path in ["/", "/scripts/results.js", "/api/health", "/missing"]:
            h = self.c.get(path).headers
            self.assertIn("script-src 'self'", h["content-security-policy"], path)
            self.assertIn("frame-ancestors 'none'", h["content-security-policy"])
            self.assertEqual(h["x-content-type-options"], "nosniff")
            self.assertEqual(h["x-frame-options"], "DENY")
            self.assertEqual(h["referrer-policy"], "no-referrer")
            self.assertNotIn("server", {k.lower() for k in h if k.lower() == "server" and "uvicorn" in h[k]})
        self.assertEqual(self.c.get("/api/health").headers["cache-control"], "no-store")


class Api(unittest.TestCase):
    def test_health_reports_without_secrets(self):
        r = client().get("/api/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(set(body), {"status", "llm", "model", "index", "conversation"})
        self.assertNotIn("gsk_", r.text)

    def test_live_answer(self):
        r = client(live_llm()).post("/api/answer", json={"query": "How long is a referral valid?"})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["mode"], "live")
        self.assertEqual(set(body), {"mode", "response", "sources", "providers", "benefits"})
        self.assertIn("CIT-RG-8", body["response"]["summary"]["citationIds"])
        self.assertNotIn("contractErrors", body)

    def test_follow_ups_are_standalone_questions(self):
        # Live answers have no conversation memory, so no follow-up may lean on the previous answer.
        from backend.app import contract
        for kind, items in contract.FOLLOW_UPS.items():
            if kind == "provider_context":
                continue   # offered only when the conversation remembers the doctors (Phase 4)
            for label, _ in items:
                self.assertNotRegex(label.lower(), r"\b(these|this|those|them|earlier|more|again)\b", (kind, label))

    def test_emergency_needs_no_llm(self):
        r = client(fake_llm({})).post("/api/answer", json={"query": "I have chest pain right now"})
        self.assertEqual(r.json()["mode"], "emergency")

    def test_offline_reason_is_a_kind_not_a_message(self):
        llm = fake_llm({"query_understanding": LLMError("api_error", "HTTP 503 from upstream with details")})
        body = client(llm).post("/api/answer", json={"query": "Find a cardiologist"}).json()
        self.assertEqual((body["mode"], body["reason"], body["response"]), ("offline", "api_error", None))
        self.assertNotIn("upstream", json.dumps(body))

    def test_invalid_requests(self):
        c = client()
        for payload in [{}, {"query": ""}, {"query": 5}, {"query": "x" * 501}, {"query": "ok", "extra": 1}, []]:
            r = c.post("/api/answer", json=payload)
            self.assertEqual(r.status_code, 422, payload)
            self.assertEqual(r.json()["error"], "invalid_request")
        r = c.post("/api/answer", json={"query": "   "})
        self.assertEqual(r.status_code, 422)
        r = c.post("/api/answer", content="not json", headers={"content-type": "application/json"})
        self.assertEqual(r.status_code, 422)

    def test_question_text_is_not_echoed_in_errors(self):
        r = client().post("/api/answer", json={"query": "my secret condition " + "x" * 600})
        self.assertNotIn("secret condition", r.text)

    def test_body_size_limit(self):
        r = client().post("/api/answer", content=b'{"query":"' + b"a" * 5000 + b'"}',
                          headers={"content-type": "application/json"})
        self.assertEqual(r.status_code, 413)

    def test_get_on_answer_is_not_allowed(self):
        self.assertIn(client().get("/api/answer").status_code, (404, 405))

    def test_rate_limit(self):
        c = client(fake_llm({}), rate_limit=2, cache_size=0)
        codes = [c.post("/api/answer", json={"query": f"I have chest pain right now {i}"}).status_code for i in range(3)]
        self.assertEqual(codes, [200, 200, 429])
        r = c.post("/api/answer", json={"query": "I have chest pain right now again"})
        self.assertEqual(r.json()["error"], "rate_limited")
        self.assertIn("retry-after", r.headers)

    def test_cache_serves_repeat_questions_without_llm_calls(self):
        llm = live_llm()
        c = client(llm, rate_limit=1)
        first = c.post("/api/answer", json={"query": "How long is a referral valid?"}).json()
        again = c.post("/api/answer", json={"query": "  how long is a REFERRAL valid?  "})
        self.assertEqual(again.status_code, 200)  # served from cache, so the rate limit isn't hit
        self.assertTrue(again.json()["cached"])
        self.assertEqual(again.json()["response"]["summary"], first["response"]["summary"])
        self.assertEqual(len(llm.calls), 2)  # understanding + generation, once

    def test_cache_hit_never_returns_another_requests_wording(self):
        c = client(live_llm())
        first = c.post("/api/answer", json={"query": "How long is a referral valid?"}).json()
        again = c.post("/api/answer", json={"query": "HOW LONG is a referral valid?"}).json()
        self.assertEqual(again["response"]["query"], "HOW LONG is a referral valid?")
        self.assertNotEqual(again["response"]["responseId"], first["response"]["responseId"])

    def test_degraded_and_offline_are_not_cached(self):
        llm = fake_llm({"query_understanding": LLMError("timeout")})
        c = client(llm)
        c.post("/api/answer", json={"query": "Find a cardiologist"})
        c.post("/api/answer", json={"query": "Find a cardiologist"})
        self.assertEqual(len(llm.calls), 2)

    def test_internal_error_has_no_details(self):
        def boom(*a, **k):
            raise RuntimeError("secret internal detail")
        c = TestClient(server.create_app(fake_llm({}), warm_index=False), raise_server_exceptions=False)
        orig = server.pipeline.answer
        server.pipeline.answer = boom
        try:
            r = c.post("/api/answer", json={"query": "Find a cardiologist"})
        finally:
            server.pipeline.answer = orig
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.json(), {"error": "internal_error"})
        self.assertNotIn("secret", r.text)


class Diagnostics(unittest.TestCase):
    """Internal validation details stay on the server; the log keeps a sanitized summary."""

    def degraded_llm(self):
        bad = A(("A referral is required before your first visit to a cardiologist, as Dr. Fake said.", ["CIT-FAKE-1"]))
        return fake_llm({"query_understanding": U(intent="explain_referral", provider_lookup_needed=False,
                                                  policy_topics=["referral"]),
                         "grounded_answer": [bad, bad]})

    def test_no_internal_diagnostics_in_responses(self):
        for llm, q in [(self.degraded_llm(), "Do I need a referral?"), (live_llm(), "How long is a referral valid?")]:
            body = client(llm).post("/api/answer", json={"query": q}).json()
            text = json.dumps(body)
            for leak in ["\"generation\"", "\"issues", "CIT-FAKE-1", "Dr. Fake", "\"attempts\"", "\"score\"", "chunkId",
                         "\"retrieval\"", "contractErrors", "openai/", "stub"]:
                self.assertNotIn(leak, text, (q, leak))
        self.assertEqual(body["response"]["grounding"]["evidenceStatus"], "complete")

    def test_degraded_still_returns_verified_facts(self):
        body = client(self.degraded_llm()).post("/api/answer", json={"query": "Do I need a referral?"}).json()
        self.assertEqual(body["mode"], "degraded")
        self.assertTrue(body["benefits"])

    def test_log_is_sanitized(self):
        with self.assertLogs("carecompass.server", level="INFO") as logs:
            client(self.degraded_llm()).post("/api/answer", json={"query": "Do I need a referral? my-private-words"})
        line = "\n".join(logs.output)
        self.assertIn("mode=degraded", line)
        self.assertIn("issues=unknown_source|unknown_source", line)
        self.assertIn("model_calls=3", line)
        for leak in ["my-private-words", "CIT-FAKE-1", "Dr. Fake", "referral"]:
            self.assertNotIn(leak, line)

    def test_call_limit(self):
        llm = live_llm()
        c = client(llm, llm_call_limit=3, cache_size=0)
        first = c.post("/api/answer", json={"query": "How long is a referral valid?"}).json()
        second = c.post("/api/answer", json={"query": "How long is a referral valid, again?"}).json()
        self.assertEqual(first["mode"], "live")
        self.assertEqual(second["mode"], "degraded")  # understanding used the last call; generation was refused
        third = c.post("/api/answer", json={"query": "And once more?"}).json()
        self.assertEqual((third["mode"], third["reason"]), ("offline", "rate_limited"))
        self.assertEqual(len(llm.calls), 3)


class Lifespan(unittest.TestCase):
    def test_index_warm_up_reported(self):
        with TestClient(server.create_app(fake_llm({}), warm_index=True)) as c:
            self.assertEqual(c.get("/api/health").json()["index"], "ready")


if __name__ == "__main__":
    unittest.main()
