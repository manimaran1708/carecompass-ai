"""Phase 4: LangGraph orchestration and conversation context (scripted model, no Groq calls)."""
import json
import re
import unittest

from fastapi.testclient import TestClient

from backend.app import context as ctxmod
from backend.app import graph, server
from backend.app.llm import LLMError, fake_llm
from backend.app.sessions import Sessions
from backend.tests import e2e_stub_server as stub

Q1 = "Find a cardiologist who accepts my insurance this week"
NAMES = {"PRV-001": "Dr. Ananya Rao", "PRV-002": "Dr. Vikram Menon", "PRV-003": "Dr. Sarah Thomas"}


def scripted(overrides=None, answers=None, fail=None):
    """Understanding from the stub's keyword rules plus per-question overrides; grounded answers
    copy source sentences (so they pass validation) unless `answers` supplies drafts.
    `fail`: a substring of the question that makes the model unavailable."""
    overrides = overrides or {}
    answers = list(answers or [])

    def respond(prompt, schema_name):
        q = re.search(r'Member question: """(.*)"""', prompt, re.S).group(1)
        if fail and fail in q:
            return LLMError("api_error", "scripted outage")
        if schema_name == "query_understanding":
            u = stub.understanding(q)
            for key, upd in overrides.items():
                if key.lower() in q.lower():
                    u.update(upd)
            return u
        return answers.pop(0) if answers else stub.grounded(prompt)
    return fake_llm(respond)


class Conversation:
    def __init__(self, llm, sessions=None):
        self.llm, self.s = llm, sessions or Sessions()
        self.sid, _ = self.s.resolve(None)

    def ask(self, q):
        before = len(self.llm.calls)
        res, path = graph.run_turn(self.s.app, q, graph.Deps(llm=self.llm, retriever=_retriever(), memory=True),
                                   self.s.config(self.sid))
        res["_calls"], res["_path"] = len(self.llm.calls) - before, path["nodes"]
        return res

    @property
    def session(self):
        return self.s.context(self.sid)


_RETRIEVER = None


def _retriever():
    global _RETRIEVER
    if _RETRIEVER is None:
        from backend.app import rag
        _RETRIEVER = rag.retrieve
    return _RETRIEVER


def ids(res):
    return res["response"]["providerIds"]


class GraphStructure(unittest.TestCase):
    def test_compiled_graph_has_real_nodes_and_routes(self):
        g = graph.build_graph().compile().get_graph()
        nodes = set(g.nodes) - {"__start__", "__end__"}
        for n in ["safety_screen", "emergency", "resolve_context", "understand_intent", "clarify", "offline",
                  "retrieve_policy", "lookup_providers", "assess_evidence", "no_evidence", "draft_answer",
                  "validate_claims", "degraded", "compose_answer", "finalize", "update_session"]:
            self.assertIn(n, nodes)
        edges = {(e.source, e.target) for e in g.edges}
        self.assertIn(("__start__", "safety_screen"), edges)
        self.assertIn(("safety_screen", "emergency"), edges)
        self.assertIn(("validate_claims", "draft_answer"), edges)   # retry loop
        self.assertNotIn(("__start__", "resolve_context"), edges)   # context never runs before safety

    def test_validation_retry_runs_through_the_graph(self):
        bad = {"sentences": [{"text": "A referral is required.", "source_ids": ["CIT-FAKE-1"]}], "evidence_gaps": []}
        c = Conversation(scripted(answers=[bad]))
        res = c.ask("Do I need a referral to see a cardiologist?")
        self.assertEqual(res["mode"], "live")
        self.assertEqual(res["_path"].count("draft_answer"), 2)
        self.assertEqual(res["_path"].count("validate_claims"), 2)
        self.assertEqual(res["response"]["generation"]["attempts"], 2)


class Context(unittest.TestCase):
    def setUp(self):
        self.c = Conversation(scripted({
            "second one": {"intent": "find_provider"},
            "earliest": {"intent": "find_availability", "earliest_requested": True},
            "compare": {"intent": "compare_providers"},
            "within 2 km": {"max_distance_km": 2},
            "dental": {"intent": "check_coverage", "specialty": None, "provider_lookup_needed": False,
                       "policy_topics": ["coverage"]},
        }))
        self.first = self.c.ask(Q1)

    def test_first_turn_has_no_context_and_offers_contextual_follow_ups(self):
        self.assertEqual(self.first["mode"], "live")
        self.assertNotIn("context", self.first["response"])
        self.assertEqual([f["label"] for f in self.first["response"]["followUps"]][0], "Compare these doctors")
        self.assertEqual(self.c.session["provider_ids"], ["PRV-002", "PRV-001", "PRV-003"])   # display order: earliest opening first
        self.assertEqual(self.c.session["constraints"]["network"], "in_network")

    def test_previous_provider_reference(self):
        res = self.c.ask("Tell me more about the second one")   # the second card shown: Dr. Ananya Rao
        self.assertEqual(ids(res), ["PRV-001"])
        self.assertIn("Dr. Ananya Rao", res["response"]["context"]["note"])

    def test_earliest_follow_up_keeps_filters(self):
        res = self.c.ask("Which of them has the earliest appointment?")
        self.assertEqual(res["response"]["intent"]["name"], "find_availability")
        self.assertTrue(res["response"]["intent"]["entities"]["earliest"])
        self.assertEqual(res["response"]["intent"]["entities"]["network"], "in_network")   # carried over
        self.assertEqual(res["response"]["intent"]["entities"]["dateFrom"], "2026-12-07")
        self.assertIn("keeping your earlier filters", res["response"]["context"]["note"])
        self.assertEqual(res["response"]["grounding"]["providerGroups"]["matches"][0], "PRV-002")   # Mon 9:00

    def test_distance_refinement(self):
        res = self.c.ask("Only the ones within 2 km")
        groups = res["response"]["grounding"]["providerGroups"]
        self.assertEqual(groups["matches"], ["PRV-001"])
        self.assertEqual(res["response"]["intent"]["entities"]["maxDistanceKm"], 2)
        self.assertEqual(res["response"]["intent"]["entities"]["network"], "in_network")

    def test_contextual_comparison(self):
        res = self.c.ask("Compare these doctors")
        self.assertEqual(res["response"]["intent"]["name"], "compare_providers")
        self.assertEqual(sorted(ids(res)), ["PRV-001", "PRV-002", "PRV-003"])
        self.assertIn("Using Dr. Vikram Menon, Dr. Ananya Rao and Dr. Sarah Thomas", res["response"]["context"]["note"])

    def test_topic_change_does_not_inherit_filters(self):
        dental = self.c.ask("Does my plan cover dental cleaning?")
        self.assertNotIn("context", dental["response"])
        self.assertEqual(self.c.session["topic"], "policy")
        self.assertEqual(self.c.session["constraints"], {})
        again = self.c.ask("Find a cardiologist near me")
        self.assertNotIn("network", again["response"]["intent"]["entities"])
        self.assertNotIn("dateFrom", again["response"]["intent"]["entities"])

    def test_new_search_without_reference_starts_fresh(self):
        res = self.c.ask("Find a cardiologist near me")
        self.assertNotIn("context", res["response"])
        self.assertNotIn("network", res["response"]["intent"]["entities"])

    def test_ambiguous_reference_asks_without_a_model_call(self):
        res = self.c.ask("Is that doctor available on Friday?")
        self.assertEqual(res["response"]["status"], "clarification")
        self.assertEqual(res["_calls"], 0)
        for name in NAMES.values():
            self.assertIn(name, res["response"]["summary"]["text"])
        self.assertEqual(self.c.session["provider_ids"], ["PRV-002", "PRV-001", "PRV-003"])   # context kept

    def test_unknown_doctor_asks(self):
        res = self.c.ask("Is Dr. Kumar in network?")
        self.assertEqual(res["response"]["status"], "clarification")
        self.assertIn("couldn't find Dr. Kumar", res["response"]["summary"]["text"])

    def test_named_doctor_resolves(self):
        res = self.c.ask("Does Dr. Thomas need a referral?")
        self.assertEqual(ids(res), ["PRV-003"])
        # a question about a named doctor isn't a search: the earlier filters don't apply to it
        self.assertNotIn("network", res["response"]["intent"]["entities"])
        self.assertNotIn("filters", res["response"]["context"]["note"])

    def test_emergency_overrides_conversation(self):
        res = self.c.ask("I have chest pain right now, which of them is closest?")
        self.assertEqual(res["mode"], "emergency")
        self.assertEqual(res["_calls"], 0)
        self.assertEqual(res["_path"][:2], ["safety_screen", "emergency"])
        self.assertEqual(self.c.session["provider_ids"], [])           # nothing carries across an emergency
        after = self.c.ask("Compare these doctors")
        self.assertNotIn("context", after["response"])

    def test_degraded_keeps_only_directory_facts(self):
        bad = {"sentences": [{"text": "Dr. Fake is the best.", "source_ids": ["CIT-FAKE-1"]}], "evidence_gaps": []}
        c = Conversation(scripted(answers=[bad, bad]))
        res = c.ask(Q1)
        self.assertEqual(res["mode"], "degraded")
        self.assertEqual(c.session["provider_ids"], ["PRV-002", "PRV-001", "PRV-003"])
        self.assertNotIn("Fake", json.dumps(c.session))

    def test_missing_evidence_in_conversation(self):
        c = Conversation(scripted({"dental": {"intent": "check_coverage", "specialty": None,
                                              "provider_lookup_needed": False, "policy_topics": ["coverage"]}},
                                  answers=[{"sentences": [{"text": "Information about dental cleaning is not "
                                                           "available in your plan documents.",
                                                           "source_ids": ["CIT-MBG-8"]}], "evidence_gaps": []}]))
        c.ask("Does my plan cover dental cleaning?")
        res = c.ask("Does my plan cover dental cleaning?")
        self.assertEqual(res["response"]["grounding"]["evidenceStatus"], "missing")

    def test_offline_keeps_context_unchanged(self):
        c = Conversation(scripted({"compare": {"intent": "compare_providers"}}, fail="outage"))
        c.ask(Q1)
        before = c.session
        res = c.ask("Compare these doctors during an outage")
        self.assertEqual((res["mode"], res["reason"]), ("offline", "api_error"))
        self.assertEqual(c.session, before)


class Memory(unittest.TestCase):
    def test_sessions_are_isolated(self):
        sessions = Sessions()
        llm = scripted({"compare": {"intent": "compare_providers"}})
        a, b = Conversation(llm, sessions), Conversation(llm, sessions)
        self.assertNotEqual(a.sid, b.sid)
        a.ask(Q1)
        self.assertEqual(b.session, {})                          # A's conversation is invisible to B
        res = b.ask("Compare these doctors")
        self.assertEqual(res["response"]["status"], "clarification")   # B has no doctors to refer to
        self.assertEqual(res["_calls"], 0)
        self.assertNotIn("context", res["response"])
        self.assertEqual(a.session["constraints"]["network"], "in_network")
        self.assertFalse(b.session.get("provider_ids"))
        b.ask("Find a cardiologist near me")                     # B's own search keeps its own filters
        self.assertEqual(b.session["constraints"]["network"], "unspecified")

    def test_new_search_resets(self):
        c = Conversation(scripted({"compare": {"intent": "compare_providers"}}))
        c.ask(Q1)
        c.s.end(c.sid)
        c.sid, new = c.s.resolve(c.sid)
        self.assertTrue(new)
        self.assertEqual(c.session, {})
        res = c.ask("Compare these doctors")
        self.assertEqual(res["response"]["status"], "clarification")   # nothing to compare after a reset
        self.assertIn("no earlier results", res["response"]["summary"]["text"])
        self.assertEqual(res["_calls"], 0)
        self.assertNotIn("context", res["response"])

    def test_reference_without_context_asks_but_plain_questions_pass(self):
        c = Conversation(scripted({"compare": {"intent": "compare_providers"}}))
        for q in ("Which of them has the earliest appointment?", "Tell me about the first one",
                  "Is that doctor in network?"):
            self.assertEqual(c.ask(q)["response"]["status"], "clarification", q)
        for q in ("Do these plans cover cardiology?", "Compare in-network cardiologists",
                  "Is Dr. Ananya Rao available this week?"):
            self.assertNotEqual(c.ask(q)["response"]["status"], "clarification", q)
        res = c.ask("I have chest pain right now, which of them is closest?")
        self.assertEqual(res["mode"], "emergency")              # safety still comes first
        self.assertEqual(res["_calls"], 0)

    def test_stored_state_has_no_question_or_answer_text(self):
        sessions = Sessions()
        c = Conversation(scripted(), sessions)
        c.ask(Q1 + " my-private-words")
        c.ask("Which of them has the earliest appointment? my-private-words")
        blobs = b"".join(v[1] if isinstance(v, tuple) else b"" for v in sessions.saver.blobs.values())
        blobs += b"".join(x[0][1] for x in sessions.saver.storage[c.sid][""].values())
        self.assertNotIn(b"my-private-words", blobs)
        self.assertNotIn(b"cardiologist", blobs.lower())
        self.assertEqual(len(sessions.saver.storage[c.sid][""]), 1)         # one checkpoint per session
        self.assertEqual(set(c.session), {"topic", "intent", "constraints", "provider_ids", "turns"})

    def test_ids_are_server_issued_and_expire(self):
        sessions = Sessions(ttl=60)
        sid, new = sessions.resolve("A" * 32)                 # a made-up id is not adopted
        self.assertTrue(new)
        self.assertNotEqual(sid, "A" * 32)
        self.assertRegex(sid, r"^[A-Za-z0-9_-]{32}$")
        self.assertEqual(sessions.resolve(sid), (sid, False))  # still alive
        # Age it past the TTL directly (a short sleep is unreliable: Windows' monotonic clock ticks ~16 ms)
        sessions.saver.seen[sid] -= 61
        sid2, new2 = sessions.resolve(sid)                    # expired
        self.assertTrue(new2)
        self.assertNotEqual(sid2, sid)

    def test_session_count_is_bounded(self):
        sessions = Sessions(max_sessions=3)
        for _ in range(10):
            sessions.resolve(None)
        self.assertLessEqual(sessions.saver.count(), 4)

    def test_turn_limit_clears_context(self):
        s = {"topic": "providers", "intent": "find_provider", "constraints": {}, "provider_ids": ["PRV-001"],
             "turns": ctxmod.MAX_TURNS}
        self.assertEqual(ctxmod.updated_session(s, mode="answered", intent="find_provider", provider_topic=True,
                                                constraints={}, provider_ids=["PRV-001"]), ctxmod.empty_session())


class Api(unittest.TestCase):
    def setUp(self):
        self.llm = scripted({"compare": {"intent": "compare_providers"}})
        self.c = TestClient(server.create_app(self.llm, warm_index=False, rate_limit=100))

    def test_conversation_over_http(self):
        sid = self.c.post("/api/session", json={}).json()["sessionId"]
        first = self.c.post("/api/answer", json={"query": Q1, "sessionId": sid}).json()
        self.assertEqual(first["session"], {"id": sid, "new": False})
        second = self.c.post("/api/answer", json={"query": "Compare these doctors", "sessionId": sid}).json()
        self.assertIn("note", second["response"]["context"])
        self.assertNotIn("cached", second)

    def test_conversation_turns_are_not_cached(self):
        sid = self.c.post("/api/session", json={}).json()["sessionId"]
        self.c.post("/api/answer", json={"query": Q1, "sessionId": sid})
        n = len(self.llm.calls)
        again = self.c.post("/api/answer", json={"query": Q1, "sessionId": sid}).json()
        self.assertNotIn("cached", again)
        self.assertGreater(len(self.llm.calls), n)

    def test_unknown_session_gets_a_new_one(self):
        body = self.c.post("/api/answer", json={"query": "Compare these doctors", "sessionId": "x" * 32}).json()
        self.assertTrue(body["session"]["new"])
        self.assertNotEqual(body["session"]["id"], "x" * 32)
        self.assertNotIn("context", body["response"])

    def test_new_search_ends_the_old_session(self):
        sid = self.c.post("/api/session", json={}).json()["sessionId"]
        self.c.post("/api/answer", json={"query": Q1, "sessionId": sid})
        new = self.c.post("/api/session", json={"sessionId": sid}).json()["sessionId"]
        self.assertNotEqual(new, sid)
        old = self.c.post("/api/answer", json={"query": "Compare these doctors", "sessionId": sid}).json()
        self.assertTrue(old["session"]["new"])                 # the old conversation is gone
        self.assertEqual(self.c.post("/api/session/end", json={"sessionId": new}).status_code, 204)

    def test_session_id_is_validated(self):
        r = self.c.post("/api/answer", json={"query": "hi", "sessionId": "x" * 65})
        self.assertEqual(r.status_code, 422)

    def test_session_creation_is_rate_limited(self):
        # A flood of new sessions must not push other visitors' conversations out of the store.
        c = TestClient(server.create_app(self.llm, warm_index=False, session_rate_limit=3))
        codes = [c.post("/api/session", json={}).status_code for _ in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])


if __name__ == "__main__":
    unittest.main()
