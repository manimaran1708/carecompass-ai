"""Phase 4: the CareCompass flow as a compiled LangGraph StateGraph.

    START → safety_screen ─urgent─▶ emergency ───────────────────────────────┐
                 │                                                          │
                 ▼                                                          │
           resolve_context ─ambiguous─▶ clarify ────────────────────────────┤
                 │                                                          │
                 ▼                                                          │
           understand_intent ─model unavailable─▶ offline ──────────────────┤
                 │          └─unsupported / too vague─▶ clarify             │
                 ▼                                                          │
           retrieve_policy ─needs directory─▶ lookup_providers              │
                 │                                   │                      │
                 ▼                                   ▼                      │
           assess_evidence ◀─────────────────────────┘                      │
                 │ ├─nothing found─▶ no_evidence ───────────────────────────┤
                 │ └─unsupported specialty─▶ clarify                        │
                 ▼                                                          │
           draft_answer ◀──retry with feedback──┐                           │
                 │ └─model error─▶ degraded     │                           │
                 ▼                              │                           │
           validate_claims ─issues, 1st try─────┘                           │
                 │ └─issues, 2nd try─▶ degraded ────────────────────────────┤
                 ▼                                                          │
           compose_answer ──────────────────────────────────────────────────┤
                                                                            ▼
                                                    finalize → update_session → END

Safety runs first on the raw question, before any context or model call, so neither a
conversation nor a follow-up can route around it. Each node is a step of the existing
modules (safety, understanding, rag, tools, generation, pipeline builders); nothing is
re-implemented.

Dependencies (model client, retriever, parameter loader) arrive through LangGraph's
runtime context, so they are never written to a checkpoint. Only `session` (see
context.py) outlives a turn: `update_session` clears every per-turn field, and runs use
durability="exit", so the stored state holds no question, evidence or answer.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from . import context as ctxmod
from . import contract, pipeline, rag, safety, tools
from .generation import SCHEMA as ANSWER_SCHEMA
from .generation import Answer, build_prompt, validate_answer
from .llm import GroqLLM, LLMError
from .understanding import understand

MAX_DRAFTS = 2


class State(TypedDict, total=False):
    # --- this turn (cleared by update_session) ---
    question: str                     # the member's question, whitespace-normalised
    resolved_question: str            # the question plus the doctors it refers to
    safety: Any                       # safety.SafetyResult
    resolution: Any                   # context.Resolution
    intent: str | None                # intent understood for this question
    previous_intent: str | None       # the session's last answered intent
    constraints: dict                 # search filters applied this turn
    carried: list                     # filters carried over from the conversation
    referenced_provider_ids: list     # doctors the question refers to
    understanding: Any                # understanding.Understanding (after context is applied)
    notes: list                       # limitations to tell the member about
    evidence: list                    # retrieval hits
    retrieval_ok: bool
    params: dict                      # verified policy parameters
    tool_results: Any                 # tools.LookupResult, or None
    prepared: Any                     # pipeline.Prepared
    draft: Any                        # generation.Answer awaiting validation
    attempts: int
    feedback: list
    issues_by_attempt: list
    gen_error: str | None
    clarification: str | None
    status: str                       # route taken: emergency | clarify | offline | no_evidence | degraded | answer
    result: dict | None               # the validated response (frontend contract)
    # --- kept between turns of one conversation ---
    session: dict


TRANSIENT = [k for k in State.__annotations__ if k != "session"]


@dataclass
class Deps:
    llm: Callable | None = None
    retriever: Callable = rag.retrieve
    params_loader: Callable = tools.verify_policy_parameters
    memory: bool = False              # True when the turn belongs to a conversation (session)


def fresh_turn(question: str) -> dict:
    """Input for one turn: every per-turn field reset, so nothing leaks from the previous turn."""
    q = " ".join((question or "").split())[:500]
    return {**{k: None for k in TRANSIENT}, "question": q, "notes": [], "attempts": 0, "issues_by_attempt": []}


def _llm(rt: Runtime[Deps]) -> Callable:
    return rt.context.llm or GroqLLM()


# ---------------------------------------------------------------------------
# Nodes
def safety_screen(state: State) -> dict:
    return {"safety": safety.check(state["question"])}


def emergency(state: State) -> dict:
    return {"status": "emergency", "result": pipeline.emergency_response(state["question"], state["safety"])}


def resolve_context(state: State) -> dict:
    session = state.get("session") or {}
    res = ctxmod.resolve(state["question"], session)
    out = {"resolution": res, "resolved_question": res.resolved_question,
           "previous_intent": session.get("intent"), "referenced_provider_ids": res.provider_ids}
    if res.ambiguity:
        out["clarification"] = res.ambiguity
    return out


def understand_intent(state: State, runtime: Runtime[Deps]) -> dict:
    llm = _llm(runtime)
    res = state["resolution"]
    try:
        u = understand(state["question"], llm, context=res.model_context)
    except LLMError as e:
        return {"status": "offline", "result": {"mode": "offline", "reason": e.kind, "response": None}}
    provider_topic = (u.intent in pipeline.PROVIDER_INTENTS or u.provider_lookup_needed or bool(res.provider_ids))
    u, carried = ctxmod.merge_constraints(u, res, state.get("session"), provider_topic)
    notes: list[str] = []
    if u.unsupported_constraints:
        notes.append("I can't filter by " + ", ".join(u.unsupported_constraints) + " in this demonstration, so "
                     "those requirements weren't applied.")
    if state["safety"].level == "caution":
        notes.append(safety.CAUTION_TEXT)
    out = {"understanding": u, "intent": u.intent, "carried": carried, "notes": notes,
           "constraints": {"network": u.network_preference, "max_distance_km": u.max_distance_km,
                           "date_from": u.date_from.isoformat() if u.date_from else None,
                           "date_to": u.date_to.isoformat() if u.date_to else None}}
    if u.intent == "unsupported":
        out["clarification"] = pipeline.UNSUPPORTED_TEXT
    elif u.needs_clarification:
        out["clarification"] = u.clarification_question
    return out


def retrieve_policy(state: State, runtime: Runtime[Deps]) -> dict:
    try:
        hits = runtime.context.retriever(state["resolved_question"], k=rag.DEFAULT_K)
        ok = True
    except Exception:
        hits, ok = [], False
    return {"evidence": hits, "retrieval_ok": ok, "params": runtime.context.params_loader()}


def lookup_providers(state: State) -> dict:
    notes = list(state["notes"])
    lookup = pipeline.run_lookup(state["understanding"], state["params"], notes, state.get("referenced_provider_ids"))
    return {"tool_results": lookup, "notes": notes}


def assess_evidence(state: State) -> dict:
    u, lookup, notes = state["understanding"], state.get("tool_results"), state["notes"]
    relevant = [h for h in state["evidence"] if h["relevant"]]
    if pipeline.lookup_needed(u, state.get("referenced_provider_ids")) and lookup is None and not relevant:
        return {"clarification": notes[-1] + " I can help you find a cardiologist or explain your plan's coverage, "
                                              "costs and referral rules."}
    p = pipeline.prepare(state["resolved_question"], u, state["evidence"], state["retrieval_ok"], lookup,
                         state["params"], notes)
    return {"prepared": p}


def draft_answer(state: State, runtime: Runtime[Deps]) -> dict:
    p = state["prepared"]
    attempt = (state.get("attempts") or 0) + 1
    try:
        raw = _llm(runtime)(build_prompt(state["resolved_question"], p.context(), state.get("feedback")),
                            "grounded_answer", ANSWER_SCHEMA)
    except LLMError as e:
        return {"attempts": attempt, "gen_error": e.kind, "draft": None}
    return {"attempts": attempt, "draft": raw, "gen_error": None}


def validate_claims(state: State) -> dict:
    """Schema, citation and claim-support checks (generation.validate_answer) on the draft."""
    from pydantic import ValidationError
    try:
        ans = Answer.model_validate(state["draft"])
    except ValidationError as e:
        issues = [f"output did not match the answer schema ({e.error_count()} errors)"]
    else:
        issues = validate_answer(ans, state["prepared"].context())
        if not issues:
            return {"draft": ans, "issues_by_attempt": state["issues_by_attempt"] + [[]], "feedback": None}
    return {"draft": None, "issues_by_attempt": state["issues_by_attempt"] + [issues], "feedback": issues,
            "gen_error": "invalid_output"}


def _gen_meta(state: State, runtime: Runtime[Deps]) -> dict:
    return {"model": getattr(runtime.context.llm, "model", None)}


def degraded(state: State, runtime: Runtime[Deps]) -> dict:
    meta = _gen_meta(state, runtime)
    issues = state["issues_by_attempt"] or None
    meta.update(error=state.get("gen_error"), issues=issues)
    return {"status": "degraded", "result": pipeline.degraded_result(state["prepared"], meta)}


def compose_answer(state: State, runtime: Runtime[Deps]) -> dict:
    meta = _gen_meta(state, runtime)
    meta.update(attempts=state["attempts"], validated=True, issuesByAttempt=state["issues_by_attempt"])
    return {"status": "answer", "result": pipeline.answer_result(state["prepared"], state["draft"], meta)}


def no_evidence(state: State) -> dict:
    return {"status": "no_evidence", "result": pipeline.no_evidence_result(state["prepared"])}


def clarify(state: State) -> dict:
    u = state.get("understanding")
    intent = "unsupported" if u is None or u.intent == "unsupported" else u.intent
    if state.get("resolution") is not None and state["resolution"].ambiguity:
        intent = state["previous_intent"] or "find_provider"
    return {"status": "clarify", "result": pipeline.clarification_response(state["question"], u,
                                                                           state["clarification"], intent=intent)}


def offline(state: State) -> dict:
    return {}   # result already set by understand_intent


def finalize(state: State, runtime: Runtime[Deps]) -> dict:
    """Conversation details on the response: the context note, and follow-ups that use memory."""
    result = state["result"]
    if not runtime.context.memory or not result or not result.get("response"):
        return {}
    r = result["response"]
    res = state.get("resolution")
    if state["status"] in ("answer", "degraded") and res is not None:
        note = ctxmod.context_note(res, state.get("carried") or [])
        if note:
            r["context"] = {"note": note, "providerIds": list(res.provider_ids)}
    if state["status"] in ("answer", "degraded") and state.get("tool_results"):
        r["followUps"] = pipeline._follow("provider_context")
    pipeline._finish(result)
    return {"result": result}


def update_session(state: State) -> dict:
    """Keep only deterministic context for the next turn, then clear everything per-turn."""
    status = state.get("status")
    mode = {"emergency": "emergency", "offline": "offline", "clarify": "clarify"}.get(status, "answered")
    lookup = state.get("tool_results")
    u = state.get("understanding")
    provider_topic = bool(lookup) or (u is not None and u.intent in pipeline.PROVIDER_INTENTS)
    ids = ctxmod.display_order(lookup) if lookup else None
    session = ctxmod.updated_session(state.get("session"), mode=mode, intent=state.get("intent"),
                                     provider_topic=provider_topic, constraints=state.get("constraints"),
                                     provider_ids=ids)
    return {"session": session, **{k: None for k in TRANSIENT}}


# ---------------------------------------------------------------------------
# Routing
def after_safety(state: State) -> Literal["emergency", "resolve_context"]:
    return "emergency" if state["safety"].level == "urgent" else "resolve_context"


def after_context(state: State) -> Literal["clarify", "understand_intent"]:
    return "clarify" if state.get("clarification") else "understand_intent"


def after_understanding(state: State) -> Literal["offline", "clarify", "retrieve_policy"]:
    if state.get("status") == "offline":
        return "offline"
    return "clarify" if state.get("clarification") else "retrieve_policy"


def after_retrieval(state: State) -> Literal["lookup_providers", "assess_evidence"]:
    return ("lookup_providers" if pipeline.lookup_needed(state["understanding"], state.get("referenced_provider_ids"))
            else "assess_evidence")


def after_assessment(state: State) -> Literal["clarify", "no_evidence", "draft_answer"]:
    if state.get("clarification"):
        return "clarify"
    p = state["prepared"]
    return "no_evidence" if not p.relevant and not p.lookup else "draft_answer"


def after_draft(state: State) -> Literal["degraded", "validate_claims"]:
    return "degraded" if state.get("draft") is None else "validate_claims"


def after_validation(state: State) -> Literal["compose_answer", "draft_answer", "degraded"]:
    if state.get("draft") is not None and not state.get("feedback"):
        return "compose_answer"
    return "draft_answer" if state["attempts"] < MAX_DRAFTS else "degraded"


def build_graph():
    g = StateGraph(State, context_schema=Deps)
    for name, fn in [("safety_screen", safety_screen), ("emergency", emergency), ("resolve_context", resolve_context),
                     ("understand_intent", understand_intent), ("clarify", clarify), ("offline", offline),
                     ("retrieve_policy", retrieve_policy), ("lookup_providers", lookup_providers),
                     ("assess_evidence", assess_evidence), ("no_evidence", no_evidence),
                     ("draft_answer", draft_answer), ("validate_claims", validate_claims),
                     ("degraded", degraded), ("compose_answer", compose_answer),
                     ("finalize", finalize), ("update_session", update_session)]:
        g.add_node(name, fn)
    g.add_edge(START, "safety_screen")
    g.add_conditional_edges("safety_screen", after_safety)
    g.add_conditional_edges("resolve_context", after_context)
    g.add_conditional_edges("understand_intent", after_understanding)
    g.add_conditional_edges("retrieve_policy", after_retrieval)
    g.add_edge("lookup_providers", "assess_evidence")
    g.add_conditional_edges("assess_evidence", after_assessment)
    g.add_conditional_edges("draft_answer", after_draft)
    g.add_conditional_edges("validate_claims", after_validation)
    for end in ("emergency", "clarify", "offline", "no_evidence", "degraded", "compose_answer"):
        g.add_edge(end, "finalize")
    g.add_edge("finalize", "update_session")
    g.add_edge("update_session", END)
    return g


def run_turn(app, query: str, deps: Deps, config: dict | None = None) -> tuple[dict, dict]:
    """Run one turn and return (result, path). The result is read from the node updates as they
    stream, because update_session clears it from the state before anything is stored."""
    turn = fresh_turn(query)
    if not turn["question"]:
        raise ValueError("empty query")
    result, path = None, []
    kw = {"durability": "exit"} if getattr(app, "checkpointer", None) else {}   # store only the end of the turn
    for update in app.stream(turn, config, context=deps, stream_mode="updates", **kw):
        for node, values in update.items():
            path.append(node)
            if isinstance(values, dict) and values.get("result") is not None:
                result = values["result"]
    if result is None:
        raise RuntimeError("graph finished without a result")
    return result, {"nodes": path}


_STATELESS = None


def run_once(query: str, llm=None, retriever=rag.retrieve, params_loader=tools.verify_policy_parameters) -> dict:
    """One question without a conversation (no checkpointer): the Stage 3.3/3.4 behaviour."""
    global _STATELESS
    if _STATELESS is None:
        _STATELESS = build_graph().compile()
    result, _ = run_turn(_STATELESS, query, Deps(llm=llm, retriever=retriever, params_loader=params_loader))
    return result


# contract follow-ups must exist; checked at import so a typo fails fast
assert "provider_context" in contract.FOLLOW_UPS
