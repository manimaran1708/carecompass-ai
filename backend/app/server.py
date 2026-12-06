"""CareCompass web server (Stage 3.4): the frontend and the answer API from one origin.

Security model
- Only the files in PUBLIC_FILES are served, by exact path match. Nothing else
  in the project (.env, .git, .venv, backend/, data/*.json except the offline
  demonstration file, documents, tests) can be downloaded: every other path is 404.
  There is no static-directory mount, so traversal ("../", encoded or not) has
  nothing to escape from.
- Approved API endpoints only: GET /api/health and POST /api/answer. The
  interactive docs and the OpenAPI schema are disabled.
- Secrets stay server-side. Responses, errors and logs never include the API
  key, prompts, stack traces or the member's question text.
- Security headers on every response (CSP, nosniff, frame denial, no referrer).
- Abuse limits: a request-size limit, a per-client rate limit on /api/answer and
  at most two concurrent pipeline runs. Identical questions are answered from a
  small in-memory cache, because the fictional data and reference time are fixed.

Run:  .venv\\Scripts\\python backend\\scripts\\serve.py   (binds 127.0.0.1:8000)
"""
from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from collections import OrderedDict, defaultdict, deque
from contextlib import asynccontextmanager
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import pipeline, rag
from .graph import Deps, run_turn
from .sessions import Sessions
from .config import ROOT, groq_settings
from .llm import GroqLLM

log = logging.getLogger("carecompass.server")

# Exact served path → (file under the project root, media type). Nothing else is reachable.
_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
          ".js": "text/javascript; charset=utf-8", ".json": "application/json", ".png": "image/png"}
PUBLIC_FILES = [
    "index.html", "results.html",
    "styles/tokens.css", "styles/base.css", "styles/components.css", "styles/header-float.css",
    "styles/home.css", "styles/results.css",
    "scripts/home.js", "scripts/results.js", "scripts/header-float.js", "scripts/header-notes.js",
    "assets/images/hero/medical-hero.png",
    "data/mock-rag-response.json",  # the labelled offline demonstration
]

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
        "img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; "
        "form-action 'self'; frame-ancestors 'none'"),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}

MAX_QUERY_CHARS = 500
MAX_BODY_BYTES = 4096
CACHEABLE_MODES = {"live", "emergency"}  # degraded and offline answers are retried, never cached


class AnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=MAX_QUERY_CHARS)
    # Phase 4: a server-issued conversation id (see sessions.py); absent = a single question
    sessionId: str | None = Field(default=None, max_length=64)


class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sessionId: str | None = Field(default=None, max_length=64)


class RateLimiter:
    """Sliding window per client: at most `limit` requests in `window_s` seconds."""

    def __init__(self, limit: int, window_s: float = 60.0):
        self.limit, self.window_s = limit, window_s
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, client: str) -> float | None:
        """None if allowed (and counted), otherwise seconds until the next request is allowed."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[client]
            while q and now - q[0] >= self.window_s:
                q.popleft()
            if len(q) >= self.limit:
                return max(1.0, self.window_s - (now - q[0]))
            q.append(now)
            return None


class AnswerCache:
    def __init__(self, size: int):
        self.size, self._d, self._lock = size, OrderedDict(), threading.Lock()

    @staticmethod
    def key(query: str) -> str:
        return " ".join(query.lower().split())

    def get(self, query: str) -> dict | None:
        with self._lock:
            k = self.key(query)
            if k in self._d:
                self._d.move_to_end(k)
                return self._d[k]
            return None

    def put(self, query: str, result: dict) -> None:
        if self.size <= 0:
            return
        with self._lock:
            self._d[self.key(query)] = result
            self._d.move_to_end(self.key(query))
            while len(self._d) > self.size:
                self._d.popitem(last=False)


_PUBLIC_SOURCE_FIELDS = ("id", "kind", "title", "page", "section", "excerpt", "documentId", "effectiveDate",
                         "tool", "retrievedAt")
_PUBLIC_GROUNDING_FIELDS = ("evidenceStatus", "providerGroups", "searchWindow", "policySourceIds",
                            "parameterSourceIds", "toolSourceIds")


def _public_result(res: dict) -> dict:
    """Only the fields the frontend needs. Internal diagnostics (validation issues,
    retrieval scores, model and attempt details) stay on the server."""
    response = res.get("response")
    if response is not None:
        response = {k: v for k, v in response.items() if k not in ("generation", "grounding")}
        g = res["response"].get("grounding")
        if g is not None:
            response["grounding"] = {k: g[k] for k in _PUBLIC_GROUNDING_FIELDS if k in g}
    out = {"mode": res["mode"], "response": response,
           "sources": [{k: s[k] for k in _PUBLIC_SOURCE_FIELDS if k in s} for s in res.get("sources", [])],
           "providers": res.get("providers", []), "benefits": res.get("benefits", [])}
    if res["mode"] == "offline":
        out["reason"] = res.get("reason") or "unavailable"
    return out


_ISSUE_KINDS = [("not provided", "unknown_source"), ("no source", "uncited_sentence"),
                ("does not appear", "unsupported_figure"), ("ambiguous", "ambiguous_doctor"),
                ("is not in the cited", "unknown_doctor"), ("not supported closely", "low_overlap"),
                ("isn't needed", "referral_polarity"), ("isn't covered", "coverage_polarity"),
                ("booked", "booking_language"), ("schema", "schema")]


def _diagnostics(res: dict) -> str:
    """Sanitized summary for the local log: issue categories and counts only, never the
    question, the model's text, prompts or keys."""
    gen = (res.get("response") or {}).get("generation") or {}
    parts = []
    if gen.get("attempts"):
        parts.append(f"attempts={gen['attempts']}")
    if gen.get("error"):
        parts.append(f"generation_error={gen['error']}")
    history = gen.get("issues") or gen.get("issuesByAttempt") or []
    kinds = [sorted({k for i in attempt for key, k in _ISSUE_KINDS if key in i}) for attempt in history if attempt]
    if kinds:
        parts.append("issues=" + "|".join(",".join(k) or "other" for k in kinds))
    if res.get("reason"):
        parts.append(f"reason={res['reason']}")
    return " ".join(parts)


class _CallCounter:
    """Counts model calls for one answer and enforces an optional process-wide cap
    (CARECOMPASS_LLM_CALL_LIMIT, for evaluation runs). Past the cap the call fails like
    an unavailable service, so the answer degrades or goes offline instead of calling."""

    def __init__(self, inner, budget: dict):
        self.inner, self.budget, self.calls = inner, budget, 0
        self.model = getattr(inner, "model", None)

    def __call__(self, prompt, schema_name, schema):
        from .llm import LLMError
        with self.budget["lock"]:
            if self.budget["remaining"] is not None:
                if self.budget["remaining"] <= 0:
                    raise LLMError("rate_limited", "evaluation call limit reached")
                self.budget["remaining"] -= 1
            self.budget["used"] += 1
        self.calls += 1
        return self.inner(prompt, schema_name, schema)


def create_app(llm: Callable | None = None, *, rate_limit: int = 12, cache_size: int = 64,
               retriever: Callable | None = None, warm_index: bool = True,
               llm_call_limit: int | None = None, session_ttl: float = 1800,
               max_sessions: int = 500, session_rate_limit: int = 20) -> FastAPI:
    """`llm`/`retriever` are injectable for tests; by default Groq and the ChromaDB index are used."""
    state = {"index": "unknown"}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if warm_index:  # load the embedding model and index once, so the first question isn't slow
            try:
                (retriever or rag.retrieve)("cardiology referral", k=1)
                state["index"] = "ready"
            except Exception as e:  # report the type only
                state["index"] = "unavailable"
                log.warning("index warm-up failed: %s", type(e).__name__)
        yield

    app = FastAPI(title="CareCompass AI", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    limiter, cache = RateLimiter(rate_limit), AnswerCache(cache_size)
    sessions = Sessions(ttl=session_ttl, max_sessions=max_sessions)
    # Separate from the answer limit (page loads and New search use it): a flood of new sessions
    # would otherwise push other visitors' conversations out of the bounded store.
    session_limiter = RateLimiter(session_rate_limit)
    runs = threading.BoundedSemaphore(2)
    files = {p: (ROOT / p, _TYPES[p[p.rfind("."):]]) for p in PUBLIC_FILES}
    get_llm = (lambda: llm) if llm is not None else _default_llm()
    if llm_call_limit is None and os.getenv("CARECOMPASS_LLM_CALL_LIMIT", "").isdigit():
        llm_call_limit = int(os.environ["CARECOMPASS_LLM_CALL_LIMIT"])
    budget = {"remaining": llm_call_limit, "used": 0, "lock": threading.Lock()}
    if llm_call_limit is not None:
        log.info("model call limit for this process: %d", llm_call_limit)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        length = request.headers.get("content-length")
        if length is not None and (not length.isdigit() or int(length) > MAX_BODY_BYTES):
            response = JSONResponse({"error": "request_too_large"}, status_code=413)
        else:
            try:
                response = await call_next(request)
            except Exception as e:  # never return a stack trace
                log.error("unhandled %s on %s", type(e).__name__, request.url.path)
                response = JSONResponse({"error": "internal_error"}, status_code=500)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return JSONResponse({"error": code}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request: Request, exc: RequestValidationError):
        # Field names only: the submitted values (the member's question) are not echoed back.
        fields = sorted({".".join(str(p) for p in e.get("loc", [])[1:]) or "body" for e in exc.errors()})
        return JSONResponse({"error": "invalid_request", "fields": fields,
                             "maxQueryChars": MAX_QUERY_CHARS}, status_code=422)

    # ---- API -------------------------------------------------------------
    @app.get("/api/health")
    def health():
        s = groq_settings()
        return {"status": "ok", "llm": "configured" if (llm is not None or s.configured) else "not_configured",
                "model": getattr(llm, "model", None) or s.model, "index": state["index"],
                "conversation": "in_memory"}

    @app.post("/api/session")
    def new_session(body: SessionRequest, request: Request):
        """Start a conversation. Ends the given one first (New search), then issues a fresh id."""
        wait = session_limiter.check(request.client.host if request.client else "unknown")
        if wait is not None:
            return JSONResponse({"error": "rate_limited", "retryAfter": round(wait)}, status_code=429,
                                headers={"Retry-After": str(round(wait))})
        sessions.end(body.sessionId)
        sid, _ = sessions.resolve(None)
        return {"sessionId": sid, "ttlSeconds": int(session_ttl)}

    @app.post("/api/session/end")
    def end_session(body: SessionRequest):
        sessions.end(body.sessionId)
        return Response(status_code=204)

    @app.post("/api/answer")
    def answer(body: AnswerRequest, request: Request):
        query = " ".join(body.query.split())
        if not query:
            return JSONResponse({"error": "invalid_request", "fields": ["query"],
                                 "maxQueryChars": MAX_QUERY_CHARS}, status_code=422)
        conversational = body.sessionId is not None
        cached = None if conversational else cache.get(query)   # conversation turns are never cached
        if cached is not None:
            # The cache key ignores case and spacing; the reply still carries this request's own
            # wording and a fresh id, never another visitor's text.
            response = {**cached["response"], "query": query, "responseId": f"LIVE-{uuid.uuid4().hex[:8]}"}
            return {**cached, "response": response, "cached": True}
        wait = limiter.check(request.client.host if request.client else "unknown")
        if wait is not None:
            return JSONResponse({"error": "rate_limited", "retryAfter": round(wait)}, status_code=429,
                                headers={"Retry-After": str(round(wait))})
        started = time.perf_counter()
        session_log = ""
        with runs:
            kwargs = {"retriever": retriever} if retriever is not None else {}
            counter = _CallCounter(get_llm(), budget)
            if conversational:
                sid, is_new = sessions.resolve(body.sessionId)
                deps = Deps(llm=counter, memory=True, **kwargs)
                res, path = run_turn(sessions.app, query, deps, sessions.config(sid))
                contextual = bool((res.get("response") or {}).get("context"))
                session_log = (f" session={'new' if is_new else 'continued'} contextual={str(contextual).lower()}"
                               f" route={path['nodes'][-3] if len(path['nodes']) >= 3 else '-'}")
            else:
                res = pipeline.answer(query, llm=counter, **kwargs)
        out = _public_result(res)
        if conversational:
            out["session"] = {"id": sid, "new": is_new}
        elif res["mode"] in CACHEABLE_MODES:
            cache.put(query, out)
        log.info("answer mode=%s status=%s model_calls=%d total_model_calls=%d %.1fs%s %s", res["mode"],
                 (res.get("response") or {}).get("status"), counter.calls, budget["used"],
                 time.perf_counter() - started, session_log, _diagnostics(res))
        return out

    # ---- Frontend (explicit allowlist) ------------------------------------
    @app.api_route("/", methods=["GET", "HEAD"])
    def home():
        return _file("index.html")

    @app.api_route("/favicon.ico", methods=["GET", "HEAD"])
    def favicon():
        # Browsers request this automatically; answer with no content instead of a
        # 404 that shows up as a console error. No file is served.
        return Response(status_code=204)

    @app.api_route("/{path:path}", methods=["GET", "HEAD"])
    def public_file(path: str):
        return _file(path)

    def _file(path: str):
        entry = files.get(path)
        if entry is None or not entry[0].is_file():
            raise StarletteHTTPException(404)
        return FileResponse(entry[0], media_type=entry[1], headers={"Cache-Control": "no-cache"})

    return app


def _default_llm() -> Callable[[], GroqLLM]:
    """One Groq client for the process, created on first use."""
    holder: dict = {}
    lock = threading.Lock()

    def get() -> GroqLLM:
        with lock:
            if "llm" not in holder:
                holder["llm"] = GroqLLM()
            return holder["llm"]
    return get


app = create_app()
