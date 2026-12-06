# CareCompass AI: deployment readiness

Status: **not ready for public deployment. Do not deploy.** (Stage 3.4, 6 December 2026)

The Stage 3.4 server is built for a local demonstration on `127.0.0.1` with fictional data and one fictional member. This document lists what it already does safely and what must change before anyone else can reach it.

## Already in place (verified locally)

- **Only approved files are served.** An exact-path allowlist (`PUBLIC_FILES` in `backend/app/server.py`) covers 2 pages, 6 stylesheets, 4 scripts, 1 image and the labelled demonstration JSON. Everything else returns 404, including:
  - `.env`, `.git`, `.venv` and `.claude`
  - backend code, private data files, PDFs, evaluation reports and the vector store
  - encoded and backslash traversal

  Checked against the running server: 29 private paths and traversal variants.
- **Approved endpoints only.**
  - `GET /api/health` and `POST /api/answer`.
  - Interactive docs and the OpenAPI schema are disabled.
- **No secrets or internals in responses.**
  - The API key value was not found in any served file or API response (it was compared without being printed).
  - Responses carry no validation details, prompts, retrieval scores, chunk IDs, model names or stack traces.
- **Sanitized logs.** One line per answer:
  - mode, status, model-call counts, latency, and the category names of failed checks
  - no question text, answer text, doctor names or source IDs
  - the access log is off, because URLs could carry the question
- **Headers and input limits.**
  - Headers: CSP (scripts from self only), nosniff, `X-Frame-Options: DENY`, `no-referrer`, a Permissions-Policy, no `Server` header, and `no-store` on API responses.
  - Limits: 4 KB request body and a 500-character question.
- **A call budget for testing.** `CARECOMPASS_LLM_CALL_LIMIT` caps the model calls a process may make. Once the budget is spent, answers degrade to a labelled offline state.

## Required before any public deployment

1. **HTTPS and a reverse proxy.**
   - Terminate TLS at a proxy (or platform edge) and add HSTS.
   - Keep uvicorn bound to localhost or a private network.
   - Enable `proxy_headers` only for the proxy's own address (`forwarded_allow_ips`), so the client IP used for rate limiting can't be spoofed with `X-Forwarded-For`.
2. **Shared rate limiting and abuse controls.**
   - The current limiter is in memory, per process, keyed by client IP, and resets on restart.
   - Replace it with a shared store such as Redis, or with the platform's edge rate limiting. Add per-user limits once there are users, and bot protection on `/api/answer`.
3. **A model spending cap.**
   - Set a hard monthly budget and alerting in the Groq console.
   - Keep a server-side daily call budget (an extension of `CARECOMPASS_LLM_CALL_LIMIT`), so runaway traffic degrades to the offline notice instead of spending money.
4. **Cache keyed per member, or disabled.**
   - Today's answers depend only on the question, because there is one fictional member, fixed data, a fixed reference time and no sign-in. That makes a shared cache safe, and a cache hit never returns another visitor's wording or response ID.
   - With real members, an answer includes that member's plan, deductible status and location. The cache would then return one person's personalised answer to another.
   - Key the cache by member (and plan version), or turn it off. Never cache across accounts. Set short expiry times and clear the cache when documents or the directory change.
5. **Authentication and authorization.**
   - Real member data needs sign-in, sessions, CSRF protection for state-changing requests, and server-side checks that a member can only see their own plan and requests.
   - The "Sign in" button is a prototype placeholder.
6. **Secrets management.**
   - Supply `GROQ_API_KEY` from the host's secret store, not a `.env` file on disk.
   - Rotate the key used during development before go-live.
   - Never put the key in client code, logs or error reports.
7. **Monitoring with sanitized logs.**
   - Ship the existing one-line answer log, plus error counts, latency percentiles, the rate of degraded and offline answers, and model-call totals.
   - Add alerts for error spikes, spend and a rising degraded rate.
   - Keep question text out of logs and traces; if it is ever needed for quality review, it requires explicit consent and a retention policy.
8. **CSP and header review.**
   - Self-host the fonts so `fonts.googleapis.com` and `fonts.gstatic.com` can be removed.
   - Review whether `style-src 'unsafe-inline'` can be dropped.
   - Add `Strict-Transport-Security` at the proxy.
   - Run an external header scan after deployment.
9. **Real health data: legal and hosting requirements.**
   - Real plan documents, member details or symptoms are sensitive personal and health data. In India this falls under the Digital Personal Data Protection Act 2023, and other regulations apply elsewhere.
   - Before any real data is used, the following need review and a data-protection assessment:
     - a lawful basis and consent
     - data residency and the hosting region
     - a data-processing agreement with the model provider, covering whether prompts are retained or used for training
     - encryption at rest
     - retention and deletion rules
     - breach procedures
   - None of this is in place. The prototype must keep using fictional data only.
10. **Appointment requests.**
    - Booking is simulated and says so.
    - A real integration needs clinic-side confirmation and idempotent requests. It must never show "booked" before the clinic confirms.
11. **Operational basics.**
    - Run several workers behind the proxy, which needs the shared limiter and cache from items 2 and 4.
    - Add a health check that doesn't call the model, pinned dependencies with vulnerability scanning, and a tested rollback.
12. **Clinical and content review.**
    - The emergency rule and the claim checks are heuristics; see the PROJECT_STATUS limitations.
    - Get a qualified review of the safety wording and of the answer quality, on a larger evaluation set, before real members rely on it.
13. **Conversation sessions (Phase 4).**
    - Session context lives in one process (`InMemorySaver`), so it is lost on restart and doesn't work across several workers. A shared store (for example Redis or Postgres via a LangGraph checkpointer) with encryption, expiry and deletion is needed first.
    - A session ID is a bearer value, not tied to a signed-in member: anyone holding it can continue that conversation. With real members, bind sessions to the authenticated account and check ownership on every turn.
    - The 30-minute idle expiry, 500-session cap, 20-turn limit and the 20-per-minute limit on new sessions are per process and keyed by client IP. Many clients together (or spoofed addresses behind a proxy) could still fill the store and evict other visitors' sessions; a shared store with per-account limits is needed.
    - The stored record holds only doctor IDs and filters. With real members, filters such as location and dates are still personal data and need the retention and deletion rules in item 9.

## Not deployment blockers, but known gaps

- Conversation context is resolved by fixed patterns, not by the model; unusual references aren't recognised and are answered as new questions. It was validated live in one 10-turn conversation (design/PHASE4_EVALUATION.md).
- Groq's per-minute rate limit on the current account was reached at about ten calls in 70 seconds. Answers then degrade safely, but real use needs a higher tier or a back-off on Groq's 429.
- The claim checks are lexical, not semantic entailment, so a weakly supported sentence can pass.
- WCAG conformance has not been audited.
