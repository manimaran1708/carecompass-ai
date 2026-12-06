/* ==========================================================================
   CareCompass AI — Screen 02: Generative UI results

   Architecture
   1. Live      POST api/answer (FastAPI, same origin) returns a grounded,
                validated response in the same shape as the demonstration data.
                Every live response says which mode produced it: live, degraded
                (facts without an AI summary) or emergency (safety guidance).
   2. Offline   data/mock-rag-response.json — prepared demonstration answers.
                Used only when the API isn't reachable or can't answer, or when
                a prototype control asks for a simulated state, and always
                labelled as such: a demonstration answer is never shown as live.
   3. Validate  validateResponse() checks shape + references before render.
   4. Route     routeQuery() maps text to a demonstration scenario (offline only).
   5. Render    A registry of renderers for predefined component types.
                Everything is built with DOM APIs and textContent; model text
                is never parsed as HTML.
   ========================================================================== */
(() => {
  "use strict";

  const DATA_URL = "data/mock-rag-response.json";
  // Static portfolio build (GitHub Pages): no server, so no API calls, and every answer is a
  // labelled simulation answered on its own. Set only by tools/build_pages.py; absent in the live app.
  const STATIC_DEMO = document.querySelector('meta[name="carecompass-build"]')?.content === "static-demo";
  const API = { health: "api/health", answer: "api/answer", session: "api/session" };
  const API_TIMEOUT_MS = 60000;
  const MODE_TAG = { live: "Live", degraded: "Live · limited", emergency: "Safety", offline: "Offline demo", simulated: "Simulated" };
  const UNMET_TEXT = { out_of_network: "not in your plan's network", beyond_distance: "farther than your maximum distance", no_openings: "no openings in the requested dates" };
  const OFFLINE_REASON = {
    not_configured: "The AI model isn't configured on this server.",
    api_error: "The AI service didn't respond.", timeout: "The AI service took too long to respond.",
    rate_limited: "The AI service is busy.", invalid_output: "The AI service returned an answer that couldn't be checked.",
    unreachable: "The CareCompass server isn't reachable.", server_error: "The CareCompass server had a problem.",
  };
  // The live pipeline's steps, shown while a live answer is being prepared
  const LIVE_STEPS = [["understand", "Understanding request"], ["coverage", "Searching plan documents"],
    ["directory", "Searching provider directory"], ["availability", "Checking appointment availability"], ["prepare", "Preparing answer"]];
  const PRESENTATIONS = ["provider_cards", "comparison_table", "benefit_summary", "clarification"];
  const STATUSES = ["complete", "partial", "no_results", "clarification", "error"];
  const RUN_STATUSES = ["pending", "loading", "completed", "partial", "failed"];
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const STEP_MS = reduceMotion ? 120 : 420;

  const $ = (id) => document.getElementById(id);
  const els = {
    body: document.body, thread: $("thread"), composer: $("composer"), input: $("composer-input"),
    sr: $("sr-status"), history: $("history"), historyEmpty: $("history-empty"), examples: $("examples"),
    sidebarToggle: $("sidebar-toggle"), sidebar: $("sidebar"), evidence: $("evidence"),
    evidenceToggle: $("evidence-toggle"), evidenceClose: $("evidence-close"), evidenceBody: $("evidence-body"),
    scrim: $("scrim"), newSearch: $("new-search"),
  };

  const state = {
    data: null,
    api: { live: false, checked: false },   // set from api/health at boot
    sources: new Map(), providers: new Map(), benefits: new Map(),
    citationNumber: new Map(),
    turns: [],
    seq: 0,
    lastProviderTurn: null,
    latestTurn: null,
    drawer: null,           // appointment drawer state (see openDrawer)
    evidenceReturnFocus: null,
  };

  /* ---------------------------------------------------------------------
     Safe DOM helpers
     --------------------------------------------------------------------- */
  function h(tag, props = {}, ...children) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "text") el.textContent = v;
      else if (k === "dataset") Object.assign(el.dataset, v);
      else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
      else if (v === true) el.setAttribute(k, "");
      else el.setAttribute(k, String(v));
    }
    for (const c of children.flat()) {
      if (c == null || c === false) continue;
      el.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return el;
  }
  function icon(name, cls = "") {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    if (cls) svg.setAttribute("class", cls);
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", `#i-${name}`);
    svg.append(use);
    return svg;
  }
  const vh = (text) => h("span", { class: "visually-hidden", text });

  function announce(msg) {
    els.sr.textContent = "";
    setTimeout(() => { els.sr.textContent = msg; }, 60);
  }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  /* ---------------------------------------------------------------------
     Formatting
     --------------------------------------------------------------------- */
  const money = (m) => new Intl.NumberFormat("en-IN", { style: "currency", currency: m.currency, maximumFractionDigits: 0 }).format(m.amount);
  const dateFmt = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short", timeZone: "Asia/Kolkata" });
  const timeFmt = new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Kolkata" });
  const longFmt = new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long", hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Kolkata" });
  const IST = "Asia/Kolkata";
  const wkFmt = new Intl.DateTimeFormat("en-IN", { weekday: "short", timeZone: IST });
  const monFmt = new Intl.DateTimeFormat("en-IN", { month: "short", timeZone: IST });
  const monLongFmt = new Intl.DateTimeFormat("en-IN", { month: "long", timeZone: IST });
  const dayNumFmt = new Intl.DateTimeFormat("en-IN", { day: "numeric", timeZone: IST });
  const longDayFmt = new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long", timeZone: IST });
  const dayKeyFmt = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: IST });
  const hourFmt = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", hourCycle: "h23", timeZone: IST });
  const dayKey = (iso) => dayKeyFmt.format(new Date(iso));                 // "2026-12-07" in IST
  const dateAt = (key) => new Date(`${key}T12:00:00+05:30`);               // midday IST for a day key
  const longDate = (key) => longDayFmt.format(dateAt(key));                // "Monday, 7 December"
  const whenLabel = (iso) => `${dateFmt.format(new Date(iso))} · ${timeFmt.format(new Date(iso))}`;
  const period = (iso) => { const hr = parseInt(hourFmt.format(new Date(iso)), 10); return hr < 12 ? "morning" : hr < 17 ? "afternoon" : "evening"; };
  const keyUTC = (k) => Date.parse(`${k}T00:00:00Z`);
  function relDays(iso) {
    const n = Math.round((keyUTC(dayKey(iso)) - keyUTC(dayKey(state.data.generatedAt))) / 864e5);
    return n <= 0 ? "Today" : n === 1 ? "Tomorrow" : `In ${n} days`;
  }
  // "This week" = Monday–Sunday containing the reference date (data.generatedAt),
  // so relative labels and the requested range come from one fictional "now".
  // Live responses carry the dates the member asked for (entities.dateFrom/dateTo);
  // with no requested dates there is no range, and openings are shown for the whole window.
  function requestedWeek(turn) {
    const e = turn.resp.intent?.entities || {};
    if (e.dateFrom) {
      const end = e.dateTo || e.dateFrom;
      return { start: e.dateFrom, end, requested: true,
        label: e.dateFrom === end ? dateFmt.format(dateAt(end)) : `${dateFmt.format(dateAt(e.dateFrom))} – ${dateFmt.format(dateAt(end))}` };
    }
    if (!/this week/i.test(e.timeframe || "")) return null;
    const ref = keyUTC(dayKey(state.data.generatedAt));
    const dow = (new Date(ref).getUTCDay() + 6) % 7;            // Monday = 0
    const start = ref - dow * 864e5, end = start + 6 * 864e5;
    const key = (t) => new Date(t).toISOString().slice(0, 10);
    return { start: key(start), end: key(end), label: `${dateFmt.format(dateAt(key(start)))} – ${dateFmt.format(dateAt(key(end)))}` };
  }
  const openThisWeek = (p, wk) => !wk || (p.availability || []).some((iso) => { const k = dayKey(iso); return k >= wk.start && k <= wk.end; });
  function windowDays() {
    const { windowStart, windowEnd } = state.data.scheduling;
    const out = [];
    for (let t = keyUTC(windowStart); t <= keyUTC(windowEnd); t += 864e5) out.push(new Date(t).toISOString().slice(0, 10));
    return out;
  }
  const networkLabel = (n) => (n === "in_network" ? "In network" : "Out of network");

  /* ---------------------------------------------------------------------
     Validation (shape + references). Returns a list of problems.
     --------------------------------------------------------------------- */
  const isStr = (v) => typeof v === "string" && v.trim().length > 0;
  const isArr = Array.isArray;
  // Providers and benefits that came with a live response belong to that turn, so a later
  // response (live or demonstration) never changes what an earlier turn shows.
  const getProvider = (turn, id) => turn?.providers?.get(id) || state.providers.get(id);
  const getBenefit = (turn, id) => turn?.benefits?.get(id) || state.benefits.get(id);

  function validateData(d) {
    const errs = [];
    if (!d || typeof d !== "object") return ["Response is not an object"];
    if (!isArr(d.sources)) errs.push("sources must be an array");
    if (!isArr(d.providers)) errs.push("providers must be an array");
    if (!isArr(d.benefits)) errs.push("benefits must be an array");
    if (!d.responses || typeof d.responses !== "object") errs.push("responses must be an object");
    (d.providers || []).forEach((p, i) => errs.push(...validateProvider(p, i)));
    const sc = d.scheduling;
    if (!sc || !/^\d{4}-\d{2}-\d{2}$/.test(sc.windowStart || "") || !/^\d{4}-\d{2}-\d{2}$/.test(sc.windowEnd || "") || !isStr(sc.timeZoneLabel)) errs.push("scheduling window invalid");
    if (!d.member || !isStr(d.member.planShortName)) errs.push("member.planShortName missing");
    (d.sources || []).forEach((s, i) => errs.push(...validateSource(s, i)));
    return errs;
  }

  function validateSource(s, i) {
    const errs = [];
    if (!isStr(s.id) || !isStr(s.title) || !isStr(s.excerpt)) errs.push(`sources[${i}] incomplete`);
    if (!["policy_document", "tool_result"].includes(s.kind)) errs.push(`sources[${i}].kind invalid`);
    return errs;
  }

  function validateProvider(p, i) {
    const errs = [];
    for (const f of ["id", "name", "initials", "specialty", "clinic", "area", "network"]) if (!isStr(p[f])) errs.push(`providers[${i}].${f} missing`);
    if (!["in_network", "out_of_network"].includes(p.network)) errs.push(`providers[${i}].network invalid`);
    // A live estimate can be unavailable, but only with an explanation
    if (p.estimatedCopay == null) { if (!isStr(p.costUnavailable)) errs.push(`providers[${i}].estimatedCopay invalid`); }
    else if (typeof p.estimatedCopay.amount !== "number") errs.push(`providers[${i}].estimatedCopay invalid`);
    // A coinsurance estimate must add up: rate × listed fee = the amount shown
    const ce = p.costEstimate;
    if (ce && (typeof ce.rate !== "number" || typeof ce.listedFee?.amount !== "number" ||
        Math.round(ce.rate * ce.listedFee.amount) !== p.estimatedCopay?.amount)) errs.push(`providers[${i}].costEstimate does not match estimatedCopay`);
    if (!isArr(p.availability)) errs.push(`providers[${i}].availability must be an array`);
    else if (p.availability.some((iso) => !isStr(iso) || Number.isNaN(Date.parse(iso)))) errs.push(`providers[${i}].availability has an invalid time`);
    if (p.focusAreas != null && (!isArr(p.focusAreas) || !p.focusAreas.every(isStr))) errs.push(`providers[${i}].focusAreas invalid`);
    if (p.mapPosition != null && (typeof p.mapPosition.x !== "number" || typeof p.mapPosition.y !== "number")) errs.push(`providers[${i}].mapPosition invalid`);
    return errs;
  }

  // A live API result: { mode, response, sources, providers, benefits }
  function validateLive(res) {
    const errs = [];
    if (!res || typeof res !== "object") return ["Live result is not an object"];
    if (!["live", "degraded", "emergency"].includes(res.mode)) errs.push(`mode "${res.mode}" not supported`);
    for (const k of ["sources", "providers", "benefits"]) if (!isArr(res[k])) errs.push(`${k} must be an array`);
    if (errs.length) return errs;
    res.sources.forEach((s, i) => errs.push(...validateSource(s, i)));
    res.providers.forEach((p, i) => errs.push(...validateProvider(p, i)));
    res.benefits.forEach((b, i) => { if (!isStr(b.id) || !isStr(b.label) || !isArr(b.citationIds)) errs.push(`benefits[${i}] incomplete`); });
    for (const s of res.response?.summary?.sentences || []) if (typeof s.text !== "string" || !isArr(s.sourceIds)) errs.push("summary sentence invalid");
    return errs;
  }

  // `turn` (optional) supplies the providers and benefits that came with a live response.
  function validateResponse(r, turn) {
    const errs = [];
    if (!r || typeof r !== "object") return ["Response missing"];
    const hasBenefit = (id) => !!getBenefit(turn, id), hasProvider = (id) => !!getProvider(turn, id);
    if (!isStr(r.responseId)) errs.push("responseId missing");
    if (!STATUSES.includes(r.status)) errs.push(`status "${r.status}" not supported`);
    if (!r.intent || !isStr(r.intent.name) || !isStr(r.intent.label)) errs.push("intent incomplete");
    if (!r.presentation || !PRESENTATIONS.includes(r.presentation.recommended)) errs.push("presentation.recommended not a known component type");
    if (r.presentation && !isArr(r.presentation.allowed)) errs.push("presentation.allowed must be an array");
    if (!r.summary || typeof r.summary.text !== "string") errs.push("summary.text missing");
    for (const id of r.summary?.citationIds || []) if (!state.sources.has(id)) errs.push(`unknown citation ${id}`);
    for (const id of r.benefitIds || []) if (!hasBenefit(id)) errs.push(`unknown benefit ${id}`);
    for (const id of r.providerIds || []) if (!hasProvider(id)) errs.push(`unknown provider ${id}`);
    if (!isArr(r.toolRuns)) errs.push("toolRuns must be an array");
    for (const t of r.toolRuns || []) if (!isStr(t.label) || !RUN_STATUSES.includes(t.status)) errs.push(`toolRun "${t.id}" invalid`);
    for (const f of r.followUps || []) if (!isStr(f.label) || !state.data.responses[f.scenario]) errs.push(`follow-up "${f.label}" has unknown scenario`);
    return errs;
  }

  /* ---------------------------------------------------------------------
     Simulated intent routing (keyword rules — stand-in for an LLM router)
     --------------------------------------------------------------------- */
  const OTHER_SPECIALTIES = /\b(dermat\w*|skin|ortho\w*|bones?|pa?ediatric\w*|child\w*|dentist\w*|dental|eyes?|ophthal\w*|psychi\w*|gyn\w*|ent|neuro\w*)\b/i;
  function routeQuery(q) {
    const t = q.toLowerCase();
    if (OTHER_SPECIALTIES.test(t)) return "unsupported";
    if (/compar|side.by.side|\bvs\b|versus/.test(t)) return "compare_providers";
    if (/referr/.test(t)) return "explain_referral";
    if (/earlier|sooner|soonest|first available|tomorrow/.test(t)) return "earlier_appointments";
    if (/\bcover(ed|s|age)?\b|copay|co-pay|how much|cost|price/.test(t)) return "coverage_check";
    if (/schedul|\bbook\b|booking/.test(t)) return "schedule_visit";
    if (/cardio|heart|doctor|specialist|physician|find/.test(t)) return "find_cardiologist";
    return "unsupported";
  }

  /* ---------------------------------------------------------------------
     Simulation modes (prototype controls) — transform a valid response
     --------------------------------------------------------------------- */
  const simMode = () => document.querySelector('input[name="sim-mode"]:checked')?.value || "normal";

  function applyMode(resp, mode) {
    const r = structuredClone(resp);
    r.simulation = mode;
    r.providerOverrides = {};
    if (mode === "empty") {
      r.status = "no_results";
      r.providerIds = [];
      if (!r.blocks.includes("providers")) r.benefitIds = [];
      r.summary = { text: r.blocks.includes("providers")
        ? "I couldn't find cardiologists that match all of your filters this week."
        : "I couldn't find benefit information for that service in your plan documents.", citationIds: [] };
    }
    if (mode === "partial") {
      r.status = "partial";
      const last = r.providerIds[r.providerIds.length - 1];
      if (last) r.providerOverrides[last] = { availability: null };
      const step = r.toolRuns.find((t) => t.id === "availability") || r.toolRuns[r.toolRuns.length - 2];
      if (step) { step.status = "partial"; step.note = "Some results incomplete"; }
      r.warning = last
        ? `Appointment availability couldn't be retrieved for ${state.providers.get(last).name}. Other results are complete.`
        : "Some information couldn't be retrieved. What's shown is complete.";
    }
    if (mode === "missing_evidence") {
      r.evidenceMissing = true;
      r.summary.citationIds = [];
      r.benefitCitationsStripped = true;
    }
    if (mode === "tool_failure") {
      const step = r.toolRuns.find((t) => t.id === "availability") || r.toolRuns.find((t) => t.id === "coverage") || r.toolRuns[0];
      step.status = "failed";
      r.failedStep = step.label;
      r.status = "error";
    }
    return r;
  }

  /* ---------------------------------------------------------------------
     Turns
     --------------------------------------------------------------------- */
  async function runQuery(queryText, { scenario, mode } = {}) {
    if (!state.data) return;
    const query = queryText.trim();
    if (!query) { els.input.focus(); return; }
    const m = mode || simMode();
    // Static build: recognised urgent-symptom statements get emergency guidance only (same rules
    // and wording as the server's safety check). The live app does this on the server instead.
    if (STATIC_DEMO && globalThis.CareCompassStaticSafety?.check(query).level === "urgent") return showStaticEmergency(query);
    // Normal requests get a live answer when the API is up. The prototype controls
    // (empty, partial, missing evidence, tool failure) always show a simulated state.
    if (state.api.live && m === "normal") return runLive(query, scenario);
    return runDemo(query, { scenario, mode: m, turnMode: "simulated" });
  }

  function newTurn(query, resp, extra = {}) {
    return {
      id: `t${++state.seq}`, query, resp, scenarioId: null, contextNote: null, mode: "simulated",
      view: "cards", sort: { key: null, direction: "ascending" },
      selected: new Set(), onlySelected: false,
      selections: new Map(),   // providerId -> chosen slot (only after the member picks one)
      requests: new Map(),     // providerId -> { iso, ref } simulated requests
      networkPreference: null, providers: null, benefits: null, live: false, apiError: null, offlineReason: null,
      ...extra,
    };
  }
  function pushTurn(turn) {
    state.turns.push(turn);
    state.latestTurn = turn;
    addHistory(turn);
    renderTurnShell(turn);
  }
  // The table is the recommended view for comparisons, but on narrow screens cards stay the default.
  function setView(turn) {
    const p = turn.resp.presentation || {};
    turn.view = p.recommended === "comparison_table" && !matchMedia("(max-width: 640px)").matches ? "table" : "cards";
    turn.sort = p.defaultSort ? { ...p.defaultSort } : { key: null, direction: "ascending" };
  }

  /* ---------- Static build: emergency guidance (no providers, booking or follow-ups) ---------- */
  function showStaticEmergency(query) {
    const resp = structuredClone(globalThis.CareCompassStaticSafety.response);
    Object.assign(resp, { query, responseId: `STATIC-${state.seq + 1}` });
    const turn = newTurn(query, resp, { mode: "emergency" });
    pushTurn(turn);
    resetShell(turn);
    const items = [...turn.activity.querySelectorAll(".activity__item")];
    resp.toolRuns.forEach((t, i) => setStep(items[i], t.status, t.note));
    turn.activity.querySelector(".activity__progress").textContent = `${resp.toolRuns.length} of ${resp.toolRuns.length} steps complete`;
    turn.activity.open = false;
    renderResponse(turn);
  }

  /* ---------- Demonstration answers (offline fallback and prototype controls) ---------- */
  async function runDemo(query, { scenario, mode, turnMode, reason = null, turn = null }) {
    const scenarioId = scenario && state.data.responses[scenario] ? scenario : routeQuery(query);
    const resp = applyMode(state.data.responses[scenarioId], mode);

    // Conversational context: "compare these" uses the doctors selected in the last provider result
    const ctx = STATIC_DEMO ? null : state.lastProviderTurn;   // the static build doesn't imply memory
    let contextNote = null;
    if (scenarioId === "compare_providers" && ctx && ctx.selected.size >= 2 && resp.status !== "no_results") {
      resp.providerIds = resp.providerIds.filter((id) => ctx.selected.has(id));
      contextNote = `Comparing the ${resp.providerIds.length} doctors you selected in your previous search.`;
    } else if (["compare_providers", "earlier_appointments", "schedule_visit"].includes(scenarioId) && ctx) {
      contextNote = "Using the cardiologists from your previous search near Indiranagar.";
    }
    // An offline fallback during a live conversation must not look like live conversation memory.
    if (turnMode === "offline") contextNote = null;

    const fields = {
      scenarioId, resp, contextNote, mode: turnMode, offlineReason: reason, live: false, apiError: null,
      providers: null, benefits: null,
      // "accepts my insurance" / "in network" -> keep out-of-network doctors in a separate group
      networkPreference: /insurance|in[\s-]?network|my plan|accepts?|covered by/i.test(query) ? "in_network" : null,
    };
    if (turn) { Object.assign(turn, fields); setView(turn); resetShell(turn); }
    else { turn = newTurn(query, resp, fields); setView(turn); pushTurn(turn); }
    if (turnMode === "offline") {   // no live step ran, so none is shown as completed
      hideSteps(turn, "Live steps didn't run");
      renderResponse(turn);
      return;
    }
    await playActivity(turn);
  }

  /* ---------- Live answers (api/answer) ---------- */
  const pendingResponse = () => ({ intent: { label: "Working…" }, toolRuns: LIVE_STEPS.map(([id, label]) => ({ id, label, status: "pending" })) });

  async function runLive(query, scenarioHint, turn = null) {
    if (turn) { Object.assign(turn, { resp: pendingResponse(), mode: "live", apiError: null }); resetShell(turn); }
    else { turn = newTurn(query, pendingResponse(), { mode: "live", scenarioHint }); pushTurn(turn); }
    // The steps run on the server and the page can't see which one is under way, so none is
    // shown as in progress: only that the answer is being prepared. Real statuses come with the answer.
    hideSteps(turn, "Working on your answer…");
    announce(`Working on: ${turn.query}`);

    const out = await callAnswer(query);
    if (out.kind === "offline") {
      // Never shown as live: the demonstration answer is labelled with the reason.
      await runDemo(query, { scenario: turn.scenarioHint, mode: "normal", turnMode: "offline", reason: out.reason, turn });
      return;
    }
    if (out.kind === "error") {
      turn.apiError = out;
      hideSteps(turn, "Not answered");
      turn.intentLabel.textContent = "Not identified";   // don't leave "Working…" on an unanswered question
      renderResponse(turn);
      return;
    }
    const problems = validateLive(out.result);
    if (problems.length) {
      console.warn("CareCompass: live response failed validation", problems);   // local debugging only
      turn.apiError = { title: "This answer couldn't be displayed", retry: true,
        text: "Something went wrong while preparing this answer, so nothing is shown rather than something unchecked. Please try again." };
      hideSteps(turn, "Not answered");
      turn.intentLabel.textContent = "Not identified";   // don't leave "Working…" on an unanswered question
      renderResponse(turn);
      return;
    }
    adoptLive(turn, out.result);
    resetShell(turn);
    const runs = turn.resp.toolRuns || [];
    const done = [...turn.activity.querySelectorAll(".activity__item")];
    runs.forEach((t, i) => setStep(done[i], t.status, t.note));
    const ok = runs.filter((t) => t.status === "completed" || t.status === "partial").length;
    turn.activity.querySelector(".activity__progress").textContent = `${ok} of ${runs.length} steps complete`;
    turn.activity.open = false;
    renderResponse(turn);
  }

  async function callAnswer(query) {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), API_TIMEOUT_MS);
    try {
      // A conversation id (server-issued, kept in page memory only) lets follow-ups use earlier answers.
      if (state.api.memory && !state.api.sessionId) await startSession(false);   // e.g. New search was rate-limited
      const payload = state.api.memory && state.api.sessionId ? { query, sessionId: state.api.sessionId } : { query };
      const res = await fetch(API.answer, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload), cache: "no-store", signal: ctl.signal });
      let body = null;
      try { body = await res.json(); } catch {}
      if (res.status === 429) return { kind: "error", title: "Too many questions in a short time", retry: true,
        text: `Please wait about ${Number(body?.retryAfter) || 60} seconds, then try again.` };
      if (res.status === 422 || res.status === 413) return { kind: "error", title: "Question not accepted",
        text: `Please ask a question of up to ${Number(body?.maxQueryChars) || 500} characters.` };
      if (!res.ok || !body) return { kind: "offline", reason: res.status >= 500 ? "server_error" : "unreachable" };
      if (body.session?.id) state.api.sessionId = body.session.id;   // a new id if the old one expired
      if (body.mode === "offline") return { kind: "offline", reason: body.reason };
      return { kind: "live", result: body };
    } catch {
      return { kind: "offline", reason: ctl.signal.aborted ? "timeout" : "unreachable" };
    } finally {
      clearTimeout(timer);
    }
  }

  // Keep the live result with its turn. Tool results (directory, availability, cost)
  // are specific to one response, so their ids are made unique per response.
  function adoptLive(turn, res) {
    const r = res.response;
    const toolIds = {};
    for (const s of res.sources) {
      if (s.kind === "tool_result") {
        const id = `${s.id}@${r.responseId}`;
        toolIds[s.id] = id;
        state.sources.set(id, { ...s, id, baseId: s.id });
      } else {
        state.sources.set(s.id, s);
        if (!state.citationNumber.has(s.id)) state.citationNumber.set(s.id, state.citationNumber.size + 1);
      }
    }
    const mapIds = (ids) => (ids || []).map((x) => toolIds[x] || x);
    for (const s of r.summary?.sentences || []) s.sourceIds = mapIds(s.sourceIds);
    r.toolIds = toolIds;
    Object.assign(turn, {
      resp: r, mode: res.mode, live: true, cached: !!res.cached, apiError: null, offlineReason: null,
      providers: new Map(res.providers.map((p) => [p.id, { ...p, sourceIds: mapIds(p.sourceIds) }])),
      benefits: new Map(res.benefits.map((b) => [b.id, b])),
      networkPreference: r.intent?.entities?.network === "in_network" ? "in_network" : null,
      // What the server carried over from the conversation, shown with the answer (existing note style)
      contextNote: typeof r.context?.note === "string" ? r.context.note : null,
    });
    setView(turn);
  }
  const toolId = (turn, base) => turn?.resp?.toolIds?.[base] || base;

  /* ---------- Turn shell ---------- */
  const intentNote = (turn) => ({ live: " (detected by the AI model)", degraded: " (detected by the AI model)",
    emergency: " (detected by a safety rule)" }[turn.mode] || " (simulated)");

  function activityItems(turn) {
    return turn.resp.toolRuns.map((t) => h("li", { class: "activity__item", dataset: { step: t.id } },
      h("span", { class: "agent-status agent-status--pending" }, h("span", { class: "agent-status__dot", "aria-hidden": "true" }), h("span", { class: "agent-status__label", text: t.label })),
      h("span", { class: "activity__state", text: "Waiting" })));
  }

  function renderTurnShell(turn) {
    const qId = `${turn.id}-q`;
    turn.el = h("article", { class: "turn", id: turn.id, "aria-labelledby": qId, tabindex: "-1" });
    const query = h("div", { class: "turn__query" },
      h("h2", { class: "visually-hidden", id: qId, text: `You asked: ${turn.query}` }),
      h("p", { class: "query-bubble", "aria-hidden": "true", text: turn.query }));

    turn.modeTags = [h("span", { class: "sim-tag" }), h("span", { class: "sim-tag", "aria-hidden": "true" })];
    turn.activityList = h("ol", { class: "activity__list", role: "list" }, activityItems(turn));
    turn.activity = h("details", { class: "activity", open: true },
      h("summary", { class: "activity__summary" },
        h("span", { class: "activity__title" }, "Activity ", turn.modeTags[0]),
        h("span", { class: "activity__progress", text: "Starting…" }),
        icon("chevron", "activity__chevron")),
      turn.activityList);

    turn.intentLabel = h("strong");
    turn.intentNote = vh("");
    turn.body = h("div", { class: "response__body", "aria-busy": "true" }, skeleton());
    const response = h("section", { class: "response", "aria-label": `Response to: ${turn.query}` },
      h("div", { class: "response__meta" },
        h("span", { class: "response__from" }, icon("flask"), "CareCompass AI"),
        h("span", { class: "intent-chip" }, "Detected intent: ", turn.intentLabel, turn.intentNote, turn.modeTags[1])),
      turn.activity, turn.body);
    updateShellLabels(turn);

    turn.el.append(query, response);
    els.thread.append(turn.el);
    turn.el.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  }

  function updateShellLabels(turn) {
    for (const t of turn.modeTags) t.textContent = MODE_TAG[turn.mode] || MODE_TAG.simulated;
    turn.intentLabel.textContent = turn.resp.intent.label;
    turn.intentNote.textContent = intentNote(turn);
  }

  // Activity without step details: used while a live answer is pending, when it fails,
  // and for an offline fallback (where no live step ran).
  function hideSteps(turn, progress) {
    turn.activityList.hidden = true;
    turn.activity.open = false;
    turn.activity.querySelector(".activity__progress").textContent = progress;
  }

  // Rebuild the activity list and labels for a new response in an existing turn.
  function resetShell(turn) {
    turn.activityList.hidden = false;
    turn.activityList.replaceChildren(...activityItems(turn));
    turn.activity.open = true;
    turn.activity.querySelector(".activity__progress").textContent = "Starting…";
    updateShellLabels(turn);
    turn.body.replaceChildren(skeleton());
    turn.body.setAttribute("aria-busy", "true");
  }

  function skeleton() {
    return h("div", { class: "skeleton-stack", "aria-hidden": "true" },
      h("span", { class: "skeleton skeleton--text", style: "width:92%" }),
      h("span", { class: "skeleton skeleton--text", style: "width:78%" }),
      h("div", { class: "skeleton-row" }, [1, 2, 3].map(() => h("span", { class: "skeleton skeleton--block" }))));
  }

  async function playActivity(turn) {
    const runs = turn.resp.toolRuns;
    const items = [...turn.activity.querySelectorAll(".activity__item")];
    const progress = turn.activity.querySelector(".activity__progress");
    announce(`Working on: ${turn.query}`);
    let failed = null;
    for (let i = 0; i < runs.length; i++) {
      setStep(items[i], "loading");
      progress.textContent = `${runs[i].label}…`;
      await sleep(STEP_MS);
      const final = runs[i].status;
      setStep(items[i], final, runs[i].note);
      if (final === "failed") { failed = runs[i]; break; }
    }
    const done = items.filter((li) => li.dataset.state === "completed" || li.dataset.state === "partial").length;
    progress.textContent = failed ? `Stopped: ${failed.label} failed` : `${done} of ${runs.length} steps complete`;
    if (!failed) turn.activity.open = false;
    renderResponse(turn);
  }

  function setStep(li, status, note) {
    li.dataset.state = status;
    const dot = li.querySelector(".agent-status");
    dot.className = "agent-status agent-status--" + ({ loading: "working", completed: "done", partial: "waiting", failed: "error", pending: "pending" }[status]);
    li.querySelector(".activity__state").textContent = { loading: "In progress", completed: "Done", partial: note || "Incomplete", failed: "Failed", pending: "Waiting" }[status];
  }

  /* ---------------------------------------------------------------------
     Response rendering
     --------------------------------------------------------------------- */
  function renderResponse(turn) {
    const r = turn.resp;
    const body = turn.body;
    body.replaceChildren();
    body.removeAttribute("aria-busy");

    // Live request that wasn't answered (rate limit, rejected question, unreadable response)
    if (turn.apiError) {
      const e = turn.apiError;
      const retry = e.retry ? h("button", { class: "btn btn--secondary btn--sm", type: "button", onclick: () => retryTurn(turn) }, icon("retry"), "Retry") : null;
      body.append(alertBox("error", e.title, e.text, retry));
      announce(`${e.title}.${retry ? " Retry is available." : ""}`);
      return;
    }

    const errors = validateResponse(r, turn);
    if (errors.length) {
      console.warn("CareCompass: response failed validation", errors);   // local debugging only
      body.append(alertBox("error", "This answer couldn't be displayed", "Something went wrong while preparing this answer, so nothing is shown rather than something unchecked. Please try again."));
      announce("The response couldn't be displayed.");
      return;
    }

    if (r.status === "error") {
      const retry = h("button", { class: "btn btn--secondary btn--sm", type: "button", onclick: () => retryTurn(turn) }, icon("retry"), "Retry");
      body.append(alertBox("error", `${r.failedStep} failed (simulated)`,
        "The simulated tool didn't respond, so no results are shown rather than incomplete ones.", retry));
      announce(`${r.failedStep} failed. Retry is available.`);
      return;
    }

    // Emergency guidance replaces the answer: no providers, booking or follow-ups.
    if (turn.mode === "emergency") {
      body.append(alertBox("error", "If this might be an emergency", r.summary.text));
      if (r.safety?.note) body.append(h("p", { class: "prototype-note" }, icon("info"), r.safety.note));
      renderEvidence();
      announce("Emergency guidance shown. If this might be an emergency, call 112 now.");
      return;
    }

    if (turn.mode === "offline") body.append(alertBox("info", "Live answers are unavailable",
      `${OFFLINE_REASON[turn.offlineReason] || OFFLINE_REASON.unreachable} This is a prepared demonstration answer from fictional data, not a live answer.`));
    if (turn.contextNote) body.append(h("p", { class: "context-note" }, icon("history"), turn.contextNote));
    if (r.warning) body.append(alertBox("warning", turn.live ? (r.status === "partial" ? "Partial answer" : "Please note") : "Partial results", r.warning));
    if (r.evidenceMissing) body.append(alertBox("warning", "Missing evidence",
      "Some statements below have no supporting plan document. Treat them as unverified and confirm with your plan."));

    // Degraded: the AI summary failed validation, so only the grounded facts are shown.
    if (turn.mode === "degraded") body.append(alertBox("warning", "The AI summary couldn't be verified",
      "The written summary for this question didn't pass our checks against your plan documents, so it isn't shown. " +
      "The plan benefits and doctor details below are not AI-written: they come directly from your plan documents and the fictional directory."));
    else body.append(answerBlock(turn));

    for (const block of r.blocks) {
      const render = BLOCKS[block];
      if (render) body.append(render(turn));
    }

    if (r.status === "clarification" && !turn.live) body.append(h("p", { class: "prototype-note" }, icon("info"),
      "Prototype limitation: only fictional cardiology scenarios are available."));

    if (r.followUps?.length) body.append(followUps(turn));
    renderEvidence();
    const count = r.providerIds.length;
    announce(r.status === "no_results" ? "No results found." :
      `${turn.mode === "offline" ? "Demonstration answer shown." : "Results ready."}${count ? ` ${count} ${count === 1 ? "doctor" : "doctors"}.` : ""}${r.status === "partial" ? " Some information is incomplete." : ""}`);
  }

  // Live answers cite sources sentence by sentence; demonstration answers cite once.
  function answerBlock(turn) {
    const r = turn.resp;
    const sentences = r.summary.sentences;
    if (!sentences?.length) return h("div", { class: "answer" },
      h("p", { class: "answer__text", text: r.summary.text }),
      citationList(r.summary.citationIds, r.evidenceMissing));
    const p = h("p", { class: "answer__text" });
    sentences.forEach((s, i) => {
      if (i) p.append(" ");
      p.append(s.text);
      const cites = s.sourceIds.filter((id) => state.sources.get(id)?.kind === "policy_document");
      const tools = s.sourceIds.filter((id) => state.sources.get(id)?.kind === "tool_result");
      if (cites.length || tools.length) p.append(" ", h("span", { class: "citation-list" }, vh("Sources:"),
        cites.map(citationChip), tools.map(toolChip)));
    });
    return h("div", { class: "answer" }, p);
  }

  function retryTurn(turn) {
    if (turn.live || turn.apiError || turn.mode === "live") { runLive(turn.query, turn.scenarioHint, turn); return; }
    const original = state.data.responses[turn.scenarioId];
    turn.resp = applyMode(original, "normal");
    turn.resp.toolRuns.forEach((t, i) => {
      const li = turn.activity.querySelectorAll(".activity__item")[i];
      if (li) setStep(li, "pending");
    });
    turn.body.replaceChildren(skeleton());
    turn.body.setAttribute("aria-busy", "true");
    turn.activity.open = true;
    playActivity(turn);
  }

  function alertBox(kind, title, text, action) {
    const ic = { error: "x-circle", warning: "alert", success: "check", info: "info" }[kind];
    return h("div", { class: `alert alert--${kind}`, role: kind === "error" ? "alert" : null },
      h("span", { class: "alert__icon" }, icon(ic)),
      h("div", {},
        h("p", { class: "alert__title", text: title }),
        h("p", { text }),
        action ? h("div", { class: "alert__actions" }, action) : null));
  }

  /* ---------- Citations ---------- */
  function citationChip(id) {
    const s = state.sources.get(id);
    const n = state.citationNumber.get(id);
    return h("button", {
      class: "citation", type: "button",
      "aria-label": `Source ${n}: ${s.title}, page ${s.page}`,
      "aria-controls": "evidence",
      dataset: { source: id },
      onclick: (e) => openEvidence(id, e.currentTarget),
    }, String(n));
  }
  // A sentence backed by a lookup (directory, schedule, cost calculation): same chip,
  // marked with the tool icon used for tool results in the evidence panel.
  function toolChip(id) {
    const s = state.sources.get(id);
    return h("button", {
      class: "citation citation--tool", type: "button",
      "aria-label": `Source: ${s.title} (fictional data)`,
      "aria-controls": "evidence",
      dataset: { source: id },
      onclick: (e) => openEvidence(id, e.currentTarget),
    }, icon("tool"));
  }
  function citationList(ids, missing) {
    if (missing) return h("span", { class: "badge badge--out-network" }, icon("alert"), "No source found");
    if (!ids?.length) return null;
    return h("span", { class: "citation-list" }, h("span", { class: "visually-hidden", text: "Sources:" }), ids.map(citationChip));
  }

  /* ---------- Block: benefit summary ---------- */
  const BENEFIT_ICON = { coverage: "shield", copay: "wallet", referral: "referral" };
  const TONE_BADGE = { success: ["badge--in-network", "check"], info: ["badge--info", "info"], warning: ["badge--out-network", "alert"] };
  function benefitBlock(turn) {
    const r = turn.resp;
    const section = h("section", { class: "block", "aria-labelledby": `${turn.id}-ben` },
      h("h3", { class: "block__title", id: `${turn.id}-ben`, text: "Your cardiology benefits" }));
    if (!r.benefitIds.length) {
      section.append(emptyState("No benefit information found", "Your plan documents didn't include this service. Try asking about cardiology consultations."));
      return section;
    }
    section.append(h("ul", { class: "benefit-grid", role: "list" }, r.benefitIds.map((id) => {
      const b = getBenefit(turn, id);
      const [badgeCls, badgeIcon] = TONE_BADGE[b.tone] || TONE_BADGE.info;
      return h("li", { class: `card benefit-card benefit-card--${b.tone}` },
        h("div", { class: "benefit-card__head" },
          h("span", { class: `icon-tile icon-tile--sm benefit-card__icon` }, icon(BENEFIT_ICON[b.kind] || "info")),
          h("span", { class: `badge ${badgeCls}` }, icon(badgeIcon), b.statusLabel)),
        h("h4", { class: "benefit-card__label", text: b.label }),
        h("p", { class: "benefit-card__value", text: b.value }),
        h("p", { class: "benefit-card__detail", text: b.detail }),
        h("div", { class: "benefit-card__source" }, citationList(b.citationIds, r.benefitCitationsStripped)));
    })));
    return section;
  }

  /* ---------- Block: steps ---------- */
  function stepsBlock(turn) {
    return h("section", { class: "block", "aria-labelledby": `${turn.id}-steps` },
      h("h3", { class: "block__title", id: `${turn.id}-steps`, text: "What to do" }),
      h("ol", { class: "steps" }, (turn.resp.steps || []).map((s) => h("li", { text: s }))));
  }

  /* ---------- Block: providers (cards ⇄ table from the same data) ----------
     One provider list per turn feeds both views. Sorting, compare selections,
     chosen appointment times and simulated requests live on the turn, so
     switching views never loses them. */
  const SORTERS = {
    name: (p) => p.name.replace(/^Dr\.\s*/, ""),
    distance: (p) => p.distanceKm,
    availability: (p) => (p.availability?.length ? Date.parse(p.availability[0]) : Infinity),
    copay: (p) => (p.estimatedCopay ? p.estimatedCopay.amount : Infinity),
  };
  const SORT_LABEL = { name: "Doctor", distance: "Distance", availability: "Earliest availability", copay: "Estimated member cost" };
  const HIGHLIGHTS = {
    soonest: { label: "Soonest available", short: "Soonest", icon: "bolt" },
    closest: { label: "Closest to you", short: "Closest", icon: "pin" },
  };

  function providerList(turn) {
    let list = turn.resp.providerIds.map((id) => ({ ...getProvider(turn, id), ...(turn.resp.providerOverrides?.[id] || {}) }));
    if (turn.onlySelected) list = list.filter((p) => turn.selected.has(p.id));
    const { key, direction } = turn.sort;
    if (!key) {
      // Recommended: earliest opening, then shortest distance. Network matching is
      // applied by the grouping below. A sorting rule, not a clinical judgement.
      list.sort((a, b) => SORTERS.availability(a) - SORTERS.availability(b) || a.distanceKm - b.distanceKm);
    } else {
      const f = SORTERS[key];
      list.sort((a, b) => { const x = f(a), y = f(b); const c = typeof x === "string" ? x.localeCompare(y) : x - y; return direction === "ascending" ? c : -c; });
    }
    return list;
  }

  // When the member asked for in-network doctors, out-of-network results are
  // kept in their own group instead of being mixed into the matches.
  function providerGroups(turn) {
    const list = providerList(turn);
    const groups = turn.live && turn.resp.grounding?.providerGroups;
    if (groups) {
      // Live: the server says which doctors match and why the others don't.
      const unmet = new Map((groups.alternatives || []).map((a) => [a.id, a.unmet || []]));
      if (!unmet.size) return [{ key: "all", items: list }];
      const other = list.filter((p) => unmet.has(p.id));
      const reasons = [...new Set(other.flatMap((p) => unmet.get(p.id)))];
      const networkOnly = reasons.length === 1 && reasons[0] === "out_of_network";
      return [
        { key: "match", title: networkOnly ? "In your network" : "Matches your request", items: list.filter((p) => !unmet.has(p.id)) },
        { key: "other", title: networkOnly ? "Out-of-network alternative" : "Other options", items: other,
          note: networkOnly ? "Doesn't meet your request for doctors who accept your insurance. Estimated member costs are higher."
            : `These don't meet everything you asked for: ${reasons.map((u) => UNMET_TEXT[u] || u).join("; ")}.` },
      ].filter((g) => g.items.length);
    }
    if (turn.networkPreference !== "in_network") return [{ key: "all", items: list }];
    const match = list.filter((p) => p.network === "in_network");
    const other = list.filter((p) => p.network !== "in_network");
    return [
      { key: "match", title: "In your network", items: match },
      { key: "other", title: "Out-of-network alternative", items: other,
        note: "Doesn't meet your request for doctors who accept your insurance. Estimated member costs are higher." },
    ].filter((g) => g.items.length);
  }
  const orderedProviders = (turn) => providerGroups(turn).flatMap((g) => g.items);

  // Contextual highlights are derived from the data, within the first (matching) group.
  function highlightsFor(turn) {
    const map = new Map();
    const pool = providerGroups(turn)[0]?.items.filter((p) => p.availability?.length) || [];
    if (pool.length < 2) return map;
    const add = (p, k) => map.set(p.id, [...(map.get(p.id) || []), k]);
    add(pool.reduce((a, b) => (Date.parse(b.availability[0]) < Date.parse(a.availability[0]) ? b : a)), "soonest");
    add(pool.reduce((a, b) => (b.distanceKm < a.distanceKm ? b : a)), "closest");
    return map;
  }

  function providerBlock(turn) {
    const r = turn.resp;
    state.lastProviderTurn = r.providerIds.length ? turn : state.lastProviderTurn;
    const section = h("section", { class: "block", "aria-labelledby": `${turn.id}-prov` });
    const title = h("div", { class: "block__heading" },
      h("h3", { class: "block__title", id: `${turn.id}-prov`, text: "Cardiologists" }),
      h("span", { class: "result-count", text: `${r.providerIds.length} ${r.providerIds.length === 1 ? "result" : "results"}` }));

    if (!r.providerIds.length) {
      section.append(title, emptyState("No cardiologists found",
        "Try widening the distance, choosing a later week, or including out-of-network doctors.",
        h("button", { class: "btn btn--secondary btn--sm", type: "button", onclick: () => runQuery("Find a cardiologist near me", { mode: "normal" }) }, "Search again without filters")));
      return section;
    }

    turn.allowTable = r.presentation.allowed.includes("comparison_table");
    turn.toolbar = h("div", { class: "results-toolbar" });
    turn.region = h("div", { class: "results-region" });
    section.append(h("div", { class: "block__head" }, title, turn.toolbar), turn.region);
    renderToolbar(turn);
    renderProviders(turn);
    return section;
  }

  function renderToolbar(turn) {
    const tb = turn.toolbar;
    tb.replaceChildren();
    if (turn.allowTable) {
      tb.append(h("div", { class: "segmented", role: "group", "aria-label": "View" },
        [["cards", "Cards", "grid"], ["table", "Table", "table"]].map(([v, label, ic]) =>
          h("button", { type: "button", class: "segmented__btn", "aria-pressed": String(turn.view === v), dataset: { view: v },
            onclick: () => { turn.view = v; renderToolbar(turn); renderProviders(turn); tb.querySelector(`[data-view="${v}"]`).focus(); announce(`${label} view shown`); } },
            icon(ic), label))));
    }
    const sel = h("select", { class: "select", id: `${turn.id}-sort`, onchange: (e) => {
      const [key, dir] = e.target.value.split(":");
      turn.sort = { key: key || null, direction: dir || "ascending" };
      renderProviders(turn); announce(key ? `Sorted by ${SORT_LABEL[key]}, ${turn.sort.direction}` : "Recommended order");
    } },
      h("option", { value: "", text: "Recommended" }),
      h("option", { value: "availability:ascending", text: "Earliest availability" }),
      h("option", { value: "distance:ascending", text: "Nearest" }),
      h("option", { value: "copay:ascending", text: "Lowest estimated member cost" }),
      h("option", { value: "name:ascending", text: "Name (A–Z)" }));
    sel.value = turn.sort.key ? `${turn.sort.key}:${turn.sort.direction}` : "";
    if (![...sel.options].some((o) => o.value === sel.value)) sel.value = "";
    tb.append(h("div", { class: "sort-field" }, h("label", { class: "sort-label", for: `${turn.id}-sort` }, "Sort"), sel));

    const n = turn.selected.size;
    tb.append(h("button", { type: "button", class: "btn btn--secondary btn--sm compare-btn",
      "aria-disabled": String(n < 2 && !turn.onlySelected),
      onclick: () => {
        if (!turn.onlySelected && n < 2) { announce("Select at least 2 doctors to compare."); return; }
        turn.onlySelected = !turn.onlySelected;
        if (turn.onlySelected && turn.allowTable) turn.view = "table";
        renderToolbar(turn); renderProviders(turn);
        turn.toolbar.querySelector(".compare-btn")?.focus();
        announce(turn.onlySelected ? `Comparing ${n} selected doctors` : "Showing all doctors");
      } }, turn.onlySelected ? "Show all doctors" : `Compare (${n})`));
  }

  function renderProviders(turn) {
    const groups = providerGroups(turn);
    const marks = highlightsFor(turn);
    const table = turn.view === "table" && turn.allowTable;
    const wk = requestedWeek(turn);
    const all = groups.flatMap((g) => g.items);
    const none = wk && all.length && !all.some((p) => openThisWeek(p, wk));
    const ref = new Date(state.data.generatedAt);
    turn.region.replaceChildren(...[
      wk ? h("p", { class: "range-note" }, icon("calendar"),
        `${wk.requested ? "Openings for your dates" : "Openings this week"} (${wk.label}) · as of ${dateFmt.format(ref)}, ${timeFmt.format(ref)} ${state.data.scheduling.timeZoneLabel}`) : null,
      none ? (wk?.requested
        ? alertBox("info", "No openings for your dates", "None of these doctors has an opening on the dates you asked about. The next available times are shown instead.")
        : alertBox("info", "No openings this week", "None of these doctors has an opening this week. The next available times are shown instead.")) : null,
      turn.sort.key ? null : h("p", { class: "sort-note" }, icon("info"),
        h("span", {}, h("strong", { text: "Recommended order: " }),
          groups.some((g) => g.title === "Other options") ? "doctors who match your request first, then earliest opening, then shortest distance. "
            : turn.networkPreference === "in_network" || groups.some((g) => g.title === "Out-of-network alternative") ? "doctors who accept your insurance first, then earliest opening, then shortest distance. " : "earliest opening, then shortest distance. ",
          "It's a sorting rule, not a medical recommendation.")),
      table ? providerTable(turn, groups, marks) : providerCardGroups(turn, groups, marks)].filter(Boolean));
    turn.region.append(h("p", { class: "tool-source" }, icon("tool"),
      turn.live ? "Directory, availability and cost estimates calculated from fictional data. " : "Directory and availability from simulated tools. ",
      h("button", { type: "button", class: "link-btn", "aria-controls": "evidence", onclick: (e) => openEvidence(toolId(turn, "TOOL-DIR"), e.currentTarget) }, "View tool results")));
  }

  function compareCheckbox(turn, p, idSuffix) {
    const id = `${turn.id}-${p.id}-${idSuffix}`;
    const cb = h("input", { type: "checkbox", id, class: "checkbox" });
    cb.checked = turn.selected.has(p.id);
    cb.addEventListener("change", () => {
      cb.checked ? turn.selected.add(p.id) : turn.selected.delete(p.id);
      if (turn.onlySelected && turn.selected.size < 2) turn.onlySelected = false;
      renderToolbar(turn);
      announce(`${p.name} ${cb.checked ? "added to" : "removed from"} comparison. ${turn.selected.size} selected.`);
    });
    return { cb, id };
  }

  const specLabel = (p) => (p.subspecialty ? `${p.specialty} · ${p.subspecialty}` : p.specialty);
  function avatar(p, size = "") {
    // No real photographs exist for these fictional doctors: a rounded-square
    // initials tile stands in for the photo slot.
    return h("span", { class: `avatar avatar--square ${size} avatar--${p.avatarTone || "doctor"}`, "aria-hidden": "true", text: p.initials });
  }
  function networkBadge(p) {
    const inNet = p.network === "in_network";
    return h("span", { class: `badge ${inNet ? "badge--in-network" : "badge--out-network"}` }, icon(inNet ? "check" : "alert"), networkLabel(p.network));
  }
  const distanceChip = (p) => h("span", { class: "badge badge--neutral" }, icon("pin"), `${p.distanceKm} km`, vh(" away"));
  // A live estimate can be unavailable (for example, no listed fee): say so instead of a number.
  const costText = (p) => (p.estimatedCopay ? money(p.estimatedCopay) : "Estimate unavailable");
  function costExtra(p) {
    const base = state.data.member.inNetworkCopay;
    return p.network !== "in_network" && base && p.estimatedCopay && p.estimatedCopay.amount > base.amount
      ? money({ amount: p.estimatedCopay.amount - base.amount, currency: base.currency }) : null;
  }
  // M1: one vocabulary for cost. In-network visits have a fixed copay;
  // out-of-network visits are an estimate (coinsurance on a sample fee).
  const costLabel = (p) => (p.network === "in_network" ? "In-network copay" : "Out-of-network estimate");
  const availabilityText = (p) => (p.availability == null ? "Couldn't be retrieved" : p.availability.length ? whenLabel(p.availability[0]) : "No openings this week");

  function bookButton(turn, p, { compact = false } = {}) {
    const unavailable = !p.availability?.length;
    const req = turn.requests.get(p.id);
    const label = unavailable ? "Times unavailable" : req ? "View request" : compact ? "Request" : "Request appointment";
    return h("button", { type: "button", class: `btn ${compact ? "btn--sm" : "btn--block"}`, "aria-disabled": String(unavailable),
      dataset: { book: p.id },
      onclick: (e) => { if (unavailable) { announce(`No available times for ${p.name}.`); return; } openDrawer(turn, p.id, e.currentTarget); } },
      label, vh(` with ${p.name}`));
  }

  function openingTile(p, turn) {
    if (!p.availability?.length) {
      return h("div", { class: "opening opening--missing" },
        h("span", { class: "opening__icon" }, icon("alert")),
        h("div", {}, h("p", { class: "opening__label", text: "Earliest opening" }), h("p", { class: "opening__when", text: availabilityText(p) })));
    }
    const d = new Date(p.availability[0]);
    return h("div", { class: "opening" },
      h("span", { class: "date-chip", "aria-hidden": "true" },
        h("span", { class: "date-chip__mon", text: monFmt.format(d) }), h("span", { class: "date-chip__day", text: dayNumFmt.format(d) })),
      h("div", {},
        h("p", { class: "opening__label", text: openThisWeek(p, requestedWeek(turn)) ? "Earliest opening" : `Next available · not ${requestedWeek(turn)?.requested ? "in your dates" : "this week"}` }),
        h("p", { class: "opening__when" }, wkFmt.format(d), vh(` ${dayNumFmt.format(d)} ${monLongFmt.format(d)}`), ` · ${timeFmt.format(d)}`),
        h("p", { class: "opening__rel", text: relDays(p.availability[0]) })));
  }

  function statusLine(turn, p) {
    const req = turn.requests.get(p.id);
    if (req) return h("p", { class: "pc-status pc-status--requested" }, icon("check"),
      h("span", {}, "Request sent (simulated): ", h("strong", { text: whenLabel(req.iso) })));
    const sel = turn.selections.get(p.id);
    if (sel) return h("p", { class: "pc-status" }, icon("check"), h("span", {}, "Selected time: ", h("strong", { text: whenLabel(sel) })));
    return null;
  }

  function providerCard(turn, p, marks) {
    const { cb, id } = compareCheckbox(turn, p, "card");
    const tags = marks.get(p.id) || [];
    const extra = costExtra(p);
    return h("li", { class: `card provider-card${tags.includes("soonest") ? " provider-card--featured" : ""}` },
      h("div", { class: "provider-card__top" },
        h("ul", { class: "tag-list", role: "list", "aria-label": tags.length ? "Highlights" : null },
          tags.map((t) => h("li", { class: `tag tag--${t}` }, icon(HIGHLIGHTS[t].icon), HIGHLIGHTS[t].label))),
        h("label", { class: "compare-toggle", for: id }, cb, h("span", {}, "Compare", vh(` ${p.name}`)))),
      h("div", { class: "provider-card__head" }, avatar(p),
        h("div", { class: "provider-card__id" },
          h("h4", { class: "provider-card__name", text: p.name }),
          h("p", { class: "provider-card__spec", text: specLabel(p) }))),
      h("div", { class: "chip-row" }, networkBadge(p), distanceChip(p)),
      h("p", { class: "provider-card__loc" }, icon("building"), `${p.clinic}, ${p.area}`),
      openingTile(p, turn),
      h("dl", { class: "pc-facts" },
        h("div", { class: "pc-fact" },
          h("dt", {}, icon("wallet"), costLabel(p)),
          h("dd", { class: p.network !== "in_network" ? "is-oon" : "" }, costText(p),
            extra ? h("span", { class: "pc-fact__sub", text: `+${extra} additional estimated cost` }) : null)),
        h("div", { class: "pc-fact" },
          h("dt", {}, icon("referral"), "Referral"),
          h("dd", { text: p.referralRequired ? "Required" : "Not required" }))),
      statusLine(turn, p),
      h("div", { class: "provider-card__actions" }, bookButton(turn, p)));
  }

  function providerCardGroups(turn, groups, marks) {
    const wrap = h("div", { class: "provider-groups" });
    for (const g of groups) {
      const grid = h("ul", { class: `provider-grid provider-grid--n${Math.min(g.items.length, 3)}`, role: "list", "aria-labelledby": g.title ? `${turn.id}-g-${g.key}` : `${turn.id}-prov` },
        g.items.map((p) => providerCard(turn, p, marks)));
      if (g.key === "other") {
        // Alternatives that don't meet the insurance requirement: collapsed, one click away.
        const det = h("details", { class: "provider-group provider-group--other provider-alt" },
          h("summary", { class: "provider-alt__summary" },
            h("span", { class: "provider-group__title", id: `${turn.id}-g-${g.key}` }, g.title, h("span", { class: "result-count", text: String(g.items.length) })),
            h("span", { class: "provider-alt__meta", text: g.items.map((p) => `${p.name} · ${costText(p)} ${costLabel(p).toLowerCase()}`).join("; ") }),
            icon("chevron", "provider-alt__chev")),
          h("p", { class: "provider-group__note" }, icon("info"), g.note),
          grid);
        if (turn.altOpen || g.items.some((p) => turn.selections.get(p.id) || turn.requests.get(p.id))) det.open = true;
        det.addEventListener("toggle", () => { turn.altOpen = det.open; });
        wrap.append(det);
      } else if (g.title) {
        wrap.append(h("div", { class: `provider-group provider-group--${g.key}` },
          h("div", { class: "provider-group__head" },
            h("h4", { class: "provider-group__title", id: `${turn.id}-g-${g.key}` }, g.title, h("span", { class: "result-count", text: String(g.items.length) })),
            g.note ? h("p", { class: "provider-group__note" }, icon("info"), g.note) : null),
          grid));
      } else wrap.append(grid);
    }
    return wrap;
  }

  function providerTable(turn, groups, marks) {
    const th = (label, key, cls = "") => {
      if (!key) return h("th", { scope: "col", class: cls, text: label });
      const active = turn.sort.key === key;
      return h("th", { scope: "col", class: cls, "aria-sort": active ? turn.sort.direction : "none" },
        h("button", { type: "button", class: "sort-btn", dataset: { sort: key },
          onclick: () => {
            turn.sort = { key, direction: active && turn.sort.direction === "ascending" ? "descending" : "ascending" };
            renderToolbar(turn); renderProviders(turn);
            turn.region.querySelector(`[data-sort="${key}"]`)?.focus();
            announce(`Sorted by ${label}, ${turn.sort.direction}`);
          } },
          label, icon(active ? (turn.sort.direction === "ascending" ? "sort-asc" : "sort-desc") : "sort", "sort-btn__icon")));
    };
    const COLS = 8;
    const row = (p) => {
      const { cb, id } = compareCheckbox(turn, p, "row");
      const tags = marks.get(p.id) || [];
      const extra = costExtra(p);
      const sel = turn.selections.get(p.id);
      const req = turn.requests.get(p.id);
      const first = p.availability?.[0];
      return h("tr", { class: turn.selected.has(p.id) ? "is-highlight" : "" },
        h("td", { class: "col-select" }, h("label", { class: "row-select", for: id }, cb, vh(`Compare ${p.name}`))),
        h("th", { scope: "row" },
          h("span", { class: "cell-doctor" }, avatar(p, "avatar--sm"),
            h("span", { class: "cell-doctor__text" },
              h("span", { class: "cell-doctor__name", text: p.name }),
              h("span", { class: "cell-sub", text: specLabel(p) }),
              tags.length ? h("span", { class: "cell-tags" }, tags.map((t) => h("span", { class: `tag tag--${t} tag--sm` }, HIGHLIGHTS[t].short))) : null,
              // Compact layout only (narrow table region): the hidden columns' facts
              h("span", { class: "cell-compact" }, networkBadge(p)),
              h("span", { class: "cell-compact cell-sub", text: `${p.distanceKm} km · ${p.area} · Referral ${p.referralRequired ? "required" : "not required"}` })))),
        h("td", { class: "col-network" }, networkBadge(p)),
        h("td", {},
          h("span", { class: `cell-main${p.availability == null ? " is-missing" : ""}`, text: availabilityText(p) }),
          first ? h("span", { class: "cell-sub", text: relDays(first) }) : null,
          req ? h("span", { class: "cell-sel" }, icon("check"), `Requested: ${whenLabel(req.iso)}`)
            : sel ? h("span", { class: "cell-sel" }, icon("check"), `Selected: ${whenLabel(sel)}`) : null),
        h("td", { class: "col-distance" }, h("span", { class: "cell-main", text: `${p.distanceKm} km` }), h("span", { class: "cell-sub", text: p.area })),
        h("td", { class: "is-numeric col-cost" },
          h("span", { class: `cell-main${p.network !== "in_network" ? " is-oon" : ""}`, text: costText(p) }),
          h("span", { class: "cell-sub", text: costLabel(p) }),
          extra ? h("span", { class: "cell-sub cell-extra", text: `+${extra} additional` }) : null),
        h("td", { class: "col-referral", text: p.referralRequired ? "Required" : "Not required" }),
        h("td", { class: "col-action" }, bookButton(turn, p, { compact: true })));
    };
    const total = groups.reduce((n, g) => n + g.items.length, 0);
    const table = h("table", { class: "data-table compare-table" },
      h("caption", { class: "visually-hidden", text: `Comparison of ${total} cardiologists${groups.length > 1 ? ", grouped by network" : ""}. Sortable columns have buttons in their headers.` }),
      h("thead", {}, h("tr", {},
        h("th", { scope: "col", class: "col-select" }, vh("Select to compare")),
        th("Doctor", "name"), th("Network", null, "col-network"), th("Earliest availability", "availability"),
        th("Distance", "distance", "col-distance"), th("Estimated member cost", "copay", "is-numeric col-cost"), th("Referral", null, "col-referral"),
        h("th", { scope: "col", class: "col-action" }, vh("Action")))),
      groups.map((g) => h("tbody", {},
        g.title ? h("tr", { class: `group-row group-row--${g.key}` },
          h("th", { scope: "colgroup", colspan: String(COLS) }, g.title, ` (${g.items.length})`,
            g.note ? h("span", { class: "group-row__note", text: ` — ${g.note}` }) : null)) : null,
        g.items.map(row))));
    // Scroll affordance: the hint is shown only while the table overflows its region.
    const hintId = `${turn.id}-table-hint`;
    const hint = h("p", { class: "table-hint", id: hintId, hidden: true }, icon("chevron-right"), "Scroll sideways to see all columns");
    const region = h("div", { class: "table-scroll", role: "region", "aria-label": "Doctor comparison table", "aria-describedby": hintId, tabindex: "0" }, table);
    const check = () => { hint.hidden = region.scrollWidth <= region.clientWidth + 1; };
    if ("ResizeObserver" in window) new ResizeObserver(check).observe(region);
    requestAnimationFrame(check);
    return h("div", { class: "table-wrap" }, hint, region);
  }

  function emptyState(title, text, action) {
    return h("div", { class: "empty-state" }, icon("search", "empty-state__icon"),
      h("p", { class: "empty-state__title", text: title }), h("p", { text }), action || null);
  }

  /* ---------- Follow-ups ---------- */
  function followUps(turn) {
    return h("div", { class: "followups" },
      h("p", { class: "followups__label", id: `${turn.id}-fu`, text: "Suggested next steps" }),
      h("ul", { class: "followups__list", role: "list", "aria-labelledby": `${turn.id}-fu` },
        turn.resp.followUps.map((f) => h("li", {},
          h("button", { type: "button", class: "chip", onclick: () => runQuery(f.label, { scenario: f.scenario }) }, f.label)))));
  }

  const BLOCKS = { benefits: benefitBlock, providers: providerBlock, steps: stepsBlock };

  /* ---------------------------------------------------------------------
     Evidence panel
     --------------------------------------------------------------------- */
  // The panel shows every plan passage seen so far, and the tool results of one turn
  // (the latest, unless a citation in an earlier live turn was opened).
  function renderEvidence(turn = state.latestTurn) {
    const r = turn?.resp;
    state.evidenceTurn = turn;
    const cited = new Set([...(r?.summary?.citationIds || []), ...(r?.benefitCitationsStripped ? [] : (r?.benefitIds || []).flatMap((id) => getBenefit(turn, id)?.citationIds || []))]);
    const docs = [...state.sources.values()].filter((s) => s.kind === "policy_document");
    const liveTools = turn?.live ? new Set(Object.values(r.toolIds || {})) : null;
    const tools = [...state.sources.values()].filter((s) => s.kind === "tool_result" && (liveTools ? liveTools.has(s.id) : !s.baseId));
    const body = els.evidenceBody;
    body.replaceChildren();
    if (r?.evidenceMissing) body.append(alertBox("warning", "Missing evidence", "The latest answer includes statements without a matching plan document."));

    body.append(h("section", { class: "ev-group", "aria-labelledby": "ev-docs" },
      h("h3", { class: "ev-group__title", id: "ev-docs" }, icon("doc"), "Plan documents"),
      h("p", { class: "ev-group__desc", text: "Policy text retrieved from your plan's documents (fictional)." }),
      h("ul", { class: "ev-list", role: "list" }, docs.map((s) => h("li", {
        class: "evidence-panel ev-item ev-item--doc", id: `ev-${s.id}`, tabindex: "-1" },
        h("div", { class: "ev-item__head" },
          h("span", { class: "citation", "aria-hidden": "true", text: String(state.citationNumber.get(s.id)) }),
          h("p", { class: "ev-item__title" }, s.title, h("span", { class: "ev-item__page", text: ` · Page ${s.page}` })),
          cited.has(s.id) ? h("span", { class: "badge badge--info", text: "Cited" }) : null),
        h("p", { class: "ev-item__section", text: s.section }),
        h("blockquote", { class: "ev-item__quote", text: s.excerpt }),
        h("p", { class: "ev-item__meta", text: `${s.id} · ${s.documentId} · effective ${s.effectiveDate}` }))))));

    body.append(h("section", { class: "ev-group", "aria-labelledby": "ev-tools" },
      h("h3", { class: "ev-group__title", id: "ev-tools" }, icon("tool"), "Tool results ", h("span", { class: "sim-tag", text: liveTools ? "Fictional data" : "Simulated" })),
      h("p", { class: "ev-group__desc", text: liveTools
        ? "Lookups for this answer, not policy: a fictional provider directory and schedule, and cost estimates calculated in code."
        : "Live-data lookups, not policy. Provider directory and scheduling are simulated." }),
      h("ul", { class: "ev-list", role: "list" }, tools.map((s) => h("li", {
        class: "ev-item ev-item--tool", id: `ev-${s.id}`, tabindex: "-1" },
        h("p", { class: "ev-item__title", text: s.title }),
        h("p", { class: "ev-item__tool" }, h("code", { text: s.tool })),
        h("p", { class: "ev-item__quote", text: s.excerpt }),
        h("p", { class: "ev-item__meta", text: `${s.baseId || s.id} · retrieved ${longFmt.format(new Date(s.retrievedAt))}` }))))));
  }

  const isOverlay = (panel) => matchMedia(panel === "evidence" ? "(max-width: 1279px)" : "(max-width: 959px)").matches;

  function setEvidence(open, { focus = true } = {}) {
    els.body.dataset.evidence = open ? "open" : "closed";
    els.evidenceToggle.setAttribute("aria-expanded", String(open));
    updateScrim();
    if (open && focus) els.evidence.focus();
    if (!open && state.evidenceReturnFocus) { state.evidenceReturnFocus.focus(); state.evidenceReturnFocus = null; }
  }

  function openEvidence(sourceId, trigger) {
    state.evidenceReturnFocus = trigger || null;
    setEvidence(true, { focus: false });
    els.evidenceBody.querySelectorAll(".is-highlighted").forEach((n) => n.classList.remove("is-highlighted"));
    if (!$(`ev-${sourceId}`)) {
      const owner = state.turns.find((t) => Object.values(t.resp?.toolIds || {}).includes(sourceId));
      if (owner && owner !== state.evidenceTurn) renderEvidence(owner);
    }
    const item = $(`ev-${sourceId}`);
    if (item) {
      item.classList.add("is-highlighted");
      item.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "center" });
      item.focus({ preventScroll: true });
      const s = state.sources.get(sourceId);
      announce(`Evidence panel open. Showing ${s.title}${s.page ? `, page ${s.page}` : ""}.`);
    }
  }

  function setSidebar(open) {
    els.body.dataset.sidebar = open ? "open" : "closed";
    els.sidebarToggle.setAttribute("aria-expanded", String(open));
    updateScrim();
    if (open && isOverlay("sidebar")) els.newSearch.focus();
  }

  function updateScrim() {
    const overlayOpen = (els.body.dataset.sidebar === "open" && isOverlay("sidebar")) || (els.body.dataset.evidence === "open" && isOverlay("evidence"));
    els.scrim.hidden = !overlayOpen;
  }

  /* ---------------------------------------------------------------------
     Appointment drawer (desktop) / bottom sheet (mobile) — human in the loop
     Request appointment → date → time → Review request → explicit Send request →
     simulated success. Nothing is selected or confirmed automatically.
     --------------------------------------------------------------------- */
  const D = {
    el: $("appt-drawer"), provider: $("drawer-provider"), body: $("drawer-body"), foot: $("drawer-foot"),
    nav: $("drawer-nav"), prev: $("drawer-prev"), next: $("drawer-next"), pos: $("drawer-pos"), close: $("drawer-close"),
  };

  function drawerProvider() {
    const d = state.drawer;
    const id = d.order[d.index];
    return { ...getProvider(d.turn, id), ...(d.turn.resp.providerOverrides?.[id] || {}) };
  }

  function openDrawer(turn, providerId, trigger) {
    const order = orderedProviders(turn).map((p) => p.id);
    const index = Math.max(0, order.indexOf(providerId));
    state.drawer = { turn, order, index, trigger, dateKey: null, busy: false,
      step: turn.requests.has(order[index]) ? "done" : "select" };
    renderDrawer();
    D.el.showModal();
    focusDrawerStart();
    announce(`Appointment request for ${drawerProvider().name}. ${state.drawer.step === "done" ? "A simulated request was already submitted." : "Choose a date and time."}`);
  }

  function focusDrawerStart() {
    const d = state.drawer;
    if (d.step === "done") return $("done-title")?.focus();
    const target = D.body.querySelector('input[name="drawer-date"]:checked') || D.body.querySelector('input[name="drawer-date"]:not(:disabled)');
    (target || D.close).focus();
  }

  function renderDrawer() {
    const d = state.drawer;
    D.el.dataset.step = d.step;
    renderDrawerHeader();
    ({ select: renderSelectStep, review: renderReviewStep, done: renderDoneStep })[d.step]();
    D.body.scrollTop = 0;
  }

  function renderDrawerHeader() {
    const d = state.drawer;
    const p = drawerProvider();
    const tags = highlightsFor(d.turn).get(p.id) || [];
    const lock = d.step === "review" || d.busy;
    D.nav.hidden = d.order.length < 2;
    D.prev.setAttribute("aria-disabled", String(lock || d.index === 0));
    D.next.setAttribute("aria-disabled", String(lock || d.index === d.order.length - 1));
    D.pos.textContent = `${d.index + 1} of ${d.order.length}`;
    D.provider.replaceChildren(
      avatar(p, "avatar--lg"),
      h("div", { class: "drawer__who" },
        h("h2", { class: "drawer__name", id: "drawer-title" }, vh("Request an appointment with "), p.name),
        h("p", { class: "drawer__spec", text: specLabel(p) })),
      h("div", { class: "chip-row drawer__chips" }, networkBadge(p), distanceChip(p),
        tags.map((t) => h("span", { class: `tag tag--${t}` }, icon(HIGHLIGHTS[t].icon), HIGHLIGHTS[t].short))));
  }

  function navDrawer(delta, btn) {
    const d = state.drawer;
    if (!d || btn.getAttribute("aria-disabled") === "true") return;
    d.index += delta;
    d.dateKey = null;
    d.step = d.turn.requests.has(d.order[d.index]) ? "done" : "select";
    renderDrawer();
    if (btn.getAttribute("aria-disabled") === "true") (delta < 0 ? D.next : D.prev).focus();
    announce(`${drawerProvider().name}, doctor ${d.index + 1} of ${d.order.length}.`);
  }

  /* ----- Step 1: choose date and time ----- */
  function renderSelectStep() {
    const d = state.drawer;
    const p = drawerProvider();
    const sched = state.data.scheduling;
    const sel = d.turn.selections.get(p.id);
    D.body.replaceChildren();

    if (!p.availability?.length) {
      D.body.append(h("section", { class: "drawer-sec" },
        alertBox("warning", p.availability == null ? "Availability couldn't be retrieved" : "No openings in this window",
          p.availability == null
            ? "The simulated scheduling tool didn't return times for this doctor. Choose another doctor or search again."
            : "This doctor has no open times this week. Choose another doctor.")), ...infoSections(p));
      renderSelectFooter();
      return;
    }

    const days = windowDays().map((k) => ({ k, slots: p.availability.filter((iso) => dayKey(iso) === k) }));
    if (!d.dateKey) d.dateKey = sel ? dayKey(sel) : days.find((x) => x.slots.length)?.k;

    const strip = h("div", { class: "date-strip" }, days.map(({ k, slots }) => {
      const dt = dateAt(k);
      const full = !slots.length;
      const count = full ? "Full" : `${slots.length} ${slots.length === 1 ? "slot" : "slots"}`;
      const input = h("input", { type: "radio", name: "drawer-date", value: k, id: `dd-${k}`, class: "tile-input",
        disabled: full, "aria-label": `${longDate(k)}, ${full ? "fully booked" : count}` });
      input.checked = k === d.dateKey;
      input.addEventListener("change", () => {
        d.dateKey = k;
        renderTimes();
        announce(`${longDate(k)}. ${count} available.`);
      });
      return h("label", { class: `date-tile${full ? " is-full" : ""}`, for: `dd-${k}`, dataset: { day: k } }, input,
        h("span", { class: "date-tile__wk", "aria-hidden": "true", text: wkFmt.format(dt) }),
        h("span", { class: "date-tile__day", "aria-hidden": "true", text: dayNumFmt.format(dt) }),
        h("span", { class: "date-tile__count", "aria-hidden": "true", text: count }),
        h("span", { class: "date-tile__dot", "aria-hidden": "true" }));
    }));

    D.body.append(
      h("section", { class: "drawer-sec", "aria-labelledby": "ds-time" },
        h("div", { class: "drawer-sec__head" },
          h("h3", { class: "drawer-sec__title", id: "ds-time", text: "Choose a time" }),
          h("p", { class: "drawer-sec__aside", text: `Times shown in ${sched.timeZoneLabel}` })),
        h("fieldset", { class: "date-fieldset" }, h("legend", { class: "visually-hidden", text: "Date" }), strip),
        h("div", { class: "times", id: "drawer-times" })),
      ...infoSections(p));
    renderTimes();
    renderSelectFooter();
  }

  const PERIODS = [["morning", "Morning", "sun"], ["afternoon", "Afternoon", "sunset"], ["evening", "Evening", "moon"]];
  function renderTimes() {
    const d = state.drawer;
    const host = $("drawer-times");
    if (!d || !host) return;
    const p = drawerProvider();
    const sel = d.turn.selections.get(p.id);
    const earliest = [...p.availability].sort()[0];
    const slots = p.availability.filter((iso) => dayKey(iso) === d.dateKey).sort();
    host.replaceChildren(h("p", { class: "times__date" }, icon("calendar"), longDate(d.dateKey)));
    for (const [key, label, ic] of PERIODS) {
      const list = slots.filter((iso) => period(iso) === key);
      if (!list.length) continue; // evening only appears when the data has evening slots
      host.append(h("fieldset", { class: "time-group" },
        h("legend", { class: "time-group__label" }, icon(ic), label),
        h("div", { class: "time-grid" }, list.map((iso) => {
          const id = `tt-${iso.replace(/\W/g, "")}`;
          const t = timeFmt.format(new Date(iso));
          const input = h("input", { type: "radio", name: "drawer-time", value: iso, id, class: "tile-input",
            "aria-label": `${t}${iso === earliest ? ", earliest available" : ""}` });
          input.checked = iso === sel;
          input.addEventListener("change", () => {
            d.turn.selections.set(p.id, iso);
            markSelectedDay();
            renderSelectFooter();
            announce(`Selected ${whenLabel(iso)} ${state.data.scheduling.timeZoneLabel}. Review request is available.`);
          });
          return h("label", { class: "time-tile", for: id }, input,
            iso === earliest ? h("span", { class: "time-tile__flag", "aria-hidden": "true", text: "Earliest" }) : null,
            h("span", { class: "time-tile__time", "aria-hidden": "true", text: t }),
            icon("check", "time-tile__check"));
        }))));
    }
    markSelectedDay();
  }

  function markSelectedDay() {
    const d = state.drawer;
    const sel = d.turn.selections.get(d.order[d.index]);
    D.body.querySelectorAll(".date-tile").forEach((l) => l.classList.toggle("has-selection", !!sel && dayKey(sel) === l.dataset.day));
  }

  function clearSelection() {
    const d = state.drawer;
    d.turn.selections.delete(d.order[d.index]);
    D.body.querySelectorAll('input[name="drawer-time"]').forEach((i) => { i.checked = false; });
    markSelectedDay();
    renderSelectFooter();
    (D.body.querySelector('input[name="drawer-date"]:checked') || D.close).focus();
    announce("Selected time cleared.");
  }

  function renderSelectFooter() {
    const d = state.drawer;
    const p = drawerProvider();
    const sel = d.turn.selections.get(p.id);
    const tz = state.data.scheduling.timeZoneLabel;
    const summary = sel
      ? h("div", { class: "sel-summary" }, icon("clock", "sel-summary__icon"),
          h("div", { class: "sel-summary__text" },
            h("p", { class: "sel-summary__label", text: "Your selected time" }),
            h("p", { class: "sel-summary__value", text: `${whenLabel(sel)} ${tz}` })),
          h("button", { type: "button", class: "link-btn sel-summary__clear", onclick: clearSelection }, "Clear", vh(" selected time")))
      : h("div", { class: "sel-summary sel-summary--empty" }, icon("clock", "sel-summary__icon"),
          h("div", { class: "sel-summary__text" },
            h("p", { class: "sel-summary__label", text: "No time selected" }),
            h("p", { class: "sel-summary__hint", text: p.availability?.length ? "Choose a date and time to continue." : "There are no bookable times for this doctor." })));
    D.foot.replaceChildren(summary,
      h("button", { type: "button", class: "btn btn--block", id: "drawer-review", disabled: !sel,
        onclick: () => { if (!d.turn.selections.get(p.id)) return; d.step = "review"; renderDrawer(); $("review-title").focus(); announce("Review your appointment request."); } },
        "Review request"));
  }

  /* ----- Additional information (shared by select step) ----- */
  const kv = (label, value) => h("div", { class: "kv__row" }, h("dt", { text: label }), h("dd", {}, value));
  function networkValue(p) {
    const inNet = p.network === "in_network";
    return h("span", { class: `kv__status ${inNet ? "is-in" : "is-out"}` }, icon(inNet ? "check" : "alert"), networkLabel(p.network));
  }
  // Amount, then what kind of figure it is, then (out of network) the difference.
  function costValue(p) {
    const extra = costExtra(p);
    return h("span", { class: "cost-val" },
      h("span", { class: "cost-val__amt", text: costText(p) }),
      h("span", { class: "cost-val__basis", text: costLabel(p) }),
      extra ? h("span", { class: "cost-val__extra", text: `Additional estimated cost: +${extra} vs in-network copay` }) : null);
  }
  // M2: "How we estimated this" — only for estimates built from a sample fee.
  function costHow(p) {
    const ce = p.costEstimate;
    if (!ce) return null;
    const pct = `${Math.round(ce.rate * 100)}%`;
    return h("details", { class: "cost-how" },
      h("summary", {}, icon("info"), "How we estimated this"),
      h("dl", { class: "kv kv--compact" },
        kv("Sample listed fee", money(ce.listedFee)),
        kv("Coinsurance", `${pct} (Copayment Schedule, page 4)`),
        kv("Deductible", "Assumed already met"),
        kv("Estimated member cost", `${costText(p)} (${pct} × ${money(ce.listedFee)})`)),
      h("p", { class: "cost-how__note" },
        "Fictional data for this prototype. A real cost depends on the clinic's actual fee, your deductible and any other services during the visit. Check with your plan before you go."));
  }

  function infoSections(p) {
    const inNet = p.network === "in_network";
    const missing = state.drawer.turn.resp.evidenceMissing;
    const sections = [];

    sections.push(h("section", { class: "drawer-sec", "aria-labelledby": "ds-cost" },
      h("h3", { class: "drawer-sec__title", id: "ds-cost", text: "Cost & coverage" }),
      h("dl", { class: "kv" },
        kv("Plan", state.data.member.planShortName),
        kv("Network status", networkValue(p)),
        kv("Estimated member cost", costValue(p)),
        kv("Referral", p.referralRequired ? "Required before your first visit" : "Not required")),
      costHow(p),
      inNet ? null : alertBox("warning", "Out of network", `${p.name} isn't in your plan's network, so your estimated member cost is higher than the in-network copay.`)));

    const map = h("div", { class: "mini-map", "aria-hidden": "true" },
      h("span", { class: "mini-map__road" }), h("span", { class: "mini-map__you" }), h("span", { class: "mini-map__pin" }, icon("pin")));
    const pos = p.mapPosition || { x: 50, y: 50 };
    map.style.setProperty("--pin-x", `${Math.min(92, Math.max(8, Number(pos.x) || 50))}%`);
    map.style.setProperty("--pin-y", `${Math.min(85, Math.max(15, Number(pos.y) || 50))}%`);
    sections.push(h("section", { class: "drawer-sec", "aria-labelledby": "ds-loc" },
      h("h3", { class: "drawer-sec__title", id: "ds-loc", text: "Location" }),
      h("p", { class: "loc__name", text: p.clinic }),
      h("p", { class: "loc__meta", text: `${p.area}, ${p.city} · ${p.distanceKm} km away` }),
      map,
      h("p", { class: "mini-map__caption", text: `Illustrative map, not to scale. Distance is from your search area, ${state.data.member.searchArea}.` })));

    if (p.focusAreas?.length || p.languages?.length) {
      sections.push(h("section", { class: "drawer-sec", "aria-labelledby": "ds-focus" },
        h("h3", { class: "drawer-sec__title", id: "ds-focus", text: "Focus areas" }),
        p.focusAreas?.length ? h("ul", { class: "pill-list", role: "list" }, p.focusAreas.map((f) => h("li", { class: "pill", text: f }))) : null,
        p.languages?.length ? h("p", { class: "loc__meta", text: `Languages: ${p.languages.join(", ")}` }) : null));
    }

    const ids = [inNet ? "CIT-MBG-12" : null, "CIT-CPS-4", p.referralRequired ? "CIT-RG-8" : null, "TOOL-DIR", "TOOL-SCHED"]
      .map((id) => toolId(state.drawer.turn, id))
      .filter((id) => id && state.sources.has(id) && !(missing && state.sources.get(id).kind === "policy_document"));
    sections.push(h("section", { class: "drawer-sec", "aria-labelledby": "ds-src" },
      h("h3", { class: "drawer-sec__title", id: "ds-src", text: "Sources" }),
      missing ? h("p", { class: "loc__meta is-missing", text: "No plan document matched this answer. Confirm cost and coverage with your plan." }) : null,
      h("ul", { class: "src-list", role: "list" }, ids.map((id) => {
        const s = state.sources.get(id);
        const tool = s.kind === "tool_result";
        return h("li", {}, h("details", { class: `src ${tool ? "src--tool" : "src--doc"}` },
          h("summary", {},
            tool ? icon("tool", "src__lead") : h("span", { class: "citation", "aria-hidden": "true", text: String(state.citationNumber.get(id)) }),
            h("span", { class: "src__title" }, s.title, s.page ? `, page ${s.page}` : "", tool ? h("span", { class: "sim-tag", text: "Simulated" }) : null),
            icon("chevron", "src__chev")),
          h("p", { class: "src__quote", text: s.excerpt }),
          h("p", { class: "src__meta", text: tool ? `${s.id} · ${s.tool}` : `${s.id} · ${s.section}` })));
      }))));
    return sections;
  }

  /* ----- Step 2: review ----- */
  function renderReviewStep() {
    const d = state.drawer;
    const p = drawerProvider();
    const sel = d.turn.selections.get(p.id);
    const sched = state.data.scheduling;
    D.body.replaceChildren(h("section", { class: "review", "aria-labelledby": "review-title" },
      h("h3", { class: "review__title", id: "review-title", tabindex: "-1", text: "Review your appointment request" }),
      h("p", { class: "review__desc", text: "Check the details. Nothing is sent until you select Send request. This is a simulated request: no appointment will be booked." }),
      h("dl", { class: "kv kv--review" },
        kv("Doctor", `${p.name} · ${specLabel(p)}`),
        kv("Clinic", `${p.clinic}, ${p.area}, ${p.city}`),
        kv("Date", longDate(dayKey(sel))),
        kv("Time", `${timeFmt.format(new Date(sel))} ${sched.timeZoneLabel}`),
        kv("Time zone", sched.timeZoneName),
        kv("Network status", networkValue(p)),
        kv("Estimated member cost", costValue(p)),
        kv("Referral", p.referralRequired ? "Required. Get a referral from your primary care physician before the visit." : "Not required")),
      costHow(p),
      alertBox("info", "Simulated request", "This is a prototype. Sending the request doesn't book an appointment, contact the clinic or share any information.")));
    D.foot.replaceChildren(
      h("p", { class: "foot-summary" },
        h("span", {}, icon("wallet"), h("strong", { text: costText(p) }), ` ${costLabel(p).toLowerCase()}`),
        h("span", {}, icon("referral"), p.referralRequired ? "Referral required before the visit" : "No referral needed")),
      h("div", { class: "foot-actions" },
      h("button", { type: "button", class: "btn btn--secondary", id: "drawer-back",
        onclick: () => { if (d.busy) return; d.step = "select"; renderDrawer(); (D.body.querySelector('input[name="drawer-time"]:checked') || D.close).focus(); announce("Back to choosing a time. Your selection is kept."); } },
        icon("chevron-left"), "Back"),
      h("button", { type: "button", class: "btn", id: "drawer-confirm", onclick: confirmBooking }, "Send request")));
  }

  async function confirmBooking(e) {
    const d = state.drawer;
    if (!d || d.step !== "review" || d.busy) return; // guards against double activation
    d.busy = true;
    const btn = e.currentTarget;
    btn.setAttribute("aria-disabled", "true");
    btn.setAttribute("aria-busy", "true");
    btn.textContent = "Sending request…";
    $("drawer-back")?.setAttribute("aria-disabled", "true");
    renderDrawerHeader();
    announce("Sending simulated appointment request.");
    await sleep(reduceMotion ? 150 : 650);
    const p = drawerProvider();
    const iso = d.turn.selections.get(p.id);
    const ref = `SIM-${String(Date.now()).slice(-6)}`;
    d.turn.requests.set(p.id, { iso, ref });
    d.busy = false;
    d.step = "done";
    renderDrawer();
    $("done-title").focus();
    // Keep a record in the conversation thread
    d.turn.body.append(h("div", { class: "alert alert--success booking-result" },
      h("span", { class: "alert__icon" }, icon("check")),
      h("div", {},
        h("p", { class: "alert__title", text: "Simulated request submitted" }),
        h("p", { text: `${p.name} · ${p.clinic} · ${whenLabel(iso)} ${state.data.scheduling.timeZoneLabel} · ${costText(p)} ${costLabel(p).toLowerCase()}` }),
        h("p", { class: "booking-result__ref" }, "Request reference ", h("strong", { text: ref }), ". Prototype only: no appointment has been booked and no one was contacted."))));
    announce(`Simulated request submitted for ${p.name}, ${whenLabel(iso)}. No appointment has been booked.`);
  }

  /* ----- Step 3: simulated success ----- */
  function renderDoneStep() {
    const d = state.drawer;
    const p = drawerProvider();
    const req = d.turn.requests.get(p.id);
    D.body.replaceChildren(h("section", { class: "review review--done", "aria-labelledby": "done-title" },
      h("span", { class: "done-icon", "aria-hidden": "true" }, icon("check")),
      h("h3", { class: "review__title", id: "done-title", tabindex: "-1", text: "Simulated request submitted" }),
      h("p", { class: "review__desc", text: "Prototype only: no appointment has been booked and no one was contacted. A real service would show how the clinic responds to your request." }),
      h("dl", { class: "kv kv--review" },
        kv("Doctor", p.name),
        kv("Clinic", `${p.clinic}, ${p.area}`),
        kv("Date and time", `${whenLabel(req.iso)} ${state.data.scheduling.timeZoneLabel}`),
        kv("Estimated member cost", costValue(p)),
        kv("Request reference", req.ref)),
      p.referralRequired ? alertBox("warning", "Next step: referral", "Get a referral from your primary care physician before the visit.") : null));
    D.foot.replaceChildren(h("button", { type: "button", class: "btn btn--block", onclick: closeDrawer }, "Done"));
  }

  function closeDrawer() {
    if (!state.drawer || state.drawer.busy) return;
    D.el.close();
    finishDrawer(); // synchronous cleanup; the async "close" event is only a fallback (Escape)
  }

  D.prev.addEventListener("click", () => navDrawer(-1, D.prev));
  D.next.addEventListener("click", () => navDrawer(1, D.next));
  D.close.addEventListener("click", closeDrawer);
  D.el.addEventListener("cancel", (e) => { if (state.drawer?.busy) e.preventDefault(); }); // Escape
  D.el.addEventListener("click", (e) => { if (e.target === D.el) closeDrawer(); });         // backdrop
  D.el.addEventListener("close", () => { if (!D.el.open) finishDrawer(); });

  function finishDrawer() {
    const d = state.drawer;
    if (!d || D.el.open) return;
    state.drawer = null;
    const p = { ...getProvider(d.turn, d.order[d.index]) };
    if (d.step === "review") {
      d.turn.body.append(h("p", { class: "context-note" }, icon("info"), `Appointment request with ${p.name} was not sent. Your selected time is kept.`));
      announce("Appointment request not sent.");
    } else if (d.step === "select") announce("Appointment request closed. Nothing was sent.");
    renderProviders(d.turn);
    const back = d.turn.region.querySelector(`[data-book="${d.order[d.index]}"]`)
      || d.turn.region.querySelector(`[data-book="${d.trigger?.dataset?.book}"]`);
    (back || els.input).focus();
  }

  /* ---------------------------------------------------------------------
     Sidebar history + examples
     --------------------------------------------------------------------- */
  function addHistory(turn) {
    els.historyEmpty.hidden = true;
    els.history.prepend(h("li", {}, h("button", { type: "button", class: "history-item",
      onclick: () => { turn.el.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" }); turn.el.focus({ preventScroll: true }); if (isOverlay("sidebar")) setSidebar(false); } },
      icon("history"), h("span", { text: turn.query }))));
  }
  function renderExamples() {
    const ex = [["find_cardiologist", "Find a cardiologist"], ["compare_providers", "Compare cardiologists"], ["coverage_check", "Does my insurance cover cardiology?"]];
    els.examples.replaceChildren(...ex.map(([id, label]) => h("li", {}, h("button", { type: "button", class: "history-item",
      onclick: () => { if (isOverlay("sidebar")) setSidebar(false); runQuery(state.data.responses[id].query, { scenario: id }); } }, icon("search"), h("span", { text: label })))));
  }

  function welcome() {
    els.thread.replaceChildren(h("div", { class: "welcome" },
      h("p", { class: "welcome__title", text: "What can we help you with today?" }),
      h("p", { text: state.api.live
        ? "Ask about cardiologists, coverage or appointments. Answers come from fictional plan documents and data."
        : "Ask about cardiologists, coverage or appointments. Responses in this prototype are simulated from fictional data." })));
  }

  /* ---------------------------------------------------------------------
     Wiring
     --------------------------------------------------------------------- */
  els.composer.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = els.input.value;
    if (!q.trim()) { els.input.focus(); return; }
    els.input.value = "";
    if (!state.turns.length) els.thread.replaceChildren();
    runQuery(q);
  });
  els.sidebarToggle.addEventListener("click", () => setSidebar(els.body.dataset.sidebar !== "open"));
  const EVIDENCE_PREF = "cc.evidencePanel";
  const rememberEvidence = (v) => { if (!isOverlay("evidence")) try { sessionStorage.setItem(EVIDENCE_PREF, v); } catch {} };
  els.evidenceToggle.addEventListener("click", () => {
    state.evidenceReturnFocus = els.evidenceToggle;
    const open = els.body.dataset.evidence !== "open";
    rememberEvidence(open ? "open" : "closed");
    setEvidence(open);
  });
  els.evidenceClose.addEventListener("click", () => { if (!state.evidenceReturnFocus) state.evidenceReturnFocus = els.evidenceToggle; rememberEvidence("closed"); setEvidence(false); });
  els.scrim.addEventListener("click", () => { if (isOverlay("evidence")) setEvidence(false); if (isOverlay("sidebar")) setSidebar(false); });
  els.newSearch.addEventListener("click", () => {
    state.turns = []; state.lastProviderTurn = null; state.latestTurn = null;
    if (state.api.memory) startSession(true);   // the server forgets the old conversation
    welcome(); renderEvidence();
    if (isOverlay("sidebar")) setSidebar(false);
    els.input.focus();
    announce("New search started.");
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || D.el.open) return;
    if (els.body.dataset.evidence === "open" && isOverlay("evidence")) { if (!state.evidenceReturnFocus) state.evidenceReturnFocus = els.evidenceToggle; setEvidence(false); }
    else if (els.body.dataset.sidebar === "open" && isOverlay("sidebar")) { setSidebar(false); els.sidebarToggle.focus(); }
  });
  addEventListener("resize", updateScrim);

  /* ---------------------------------------------------------------------
     Boot
     --------------------------------------------------------------------- */
  // Live answers are used only when the CareCompass server answers and has an AI model
  // configured. Opened from a plain static server, the page stays a labelled simulation.
  // A new conversation: the server ends the previous one (if any) and issues a fresh id.
  // The id lives only in this page's memory, so it isn't shared with other tabs or sessions.
  async function startSession(endPrevious) {
    const previous = endPrevious ? state.api.sessionId : null;
    state.api.sessionId = null;
    try {
      const res = await fetch(API.session, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(previous ? { sessionId: previous } : {}), cache: "no-store" });
      const body = res.ok ? await res.json() : null;
      if (typeof body?.sessionId === "string") state.api.sessionId = body.sessionId;
    } catch {}
  }

  async function checkApi() {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 5000);
    try {
      const res = await fetch(API.health, { cache: "no-store", signal: ctl.signal });
      const body = res.ok ? await res.json() : null;
      state.api = { checked: true, live: body?.status === "ok" && body.llm === "configured" };
      state.api.memory = state.api.live && body.conversation === "in_memory";
    } catch {
      state.api = { checked: true, live: false };
    } finally {
      clearTimeout(timer);
    }
    if (!state.api.live) return;
    // The page's static wording describes the simulation; update it for live answers.
    const badge = document.querySelector(".app-header__proto");
    if (badge?.lastChild?.nodeType === Node.TEXT_NODE) badge.lastChild.textContent = " Prototype · fictional data ";
    const note = document.querySelector(".composer__note");
    const inputLabel = document.querySelector('label[for="composer-input"]');
    if (state.api.memory) {
      await startSession(false);
      if (!state.api.sessionId) state.api.memory = false;   // no conversation: answer questions on their own
    }
    if (state.api.memory) {
      // Conversation memory: follow-ups can refer to the doctors and filters of this conversation.
      // The original "Ask a follow-up" wording in the page applies.
      if (note) note.textContent = "Answers are generated from fictional plan documents and data. Follow-up questions can refer to doctors and filters from this conversation until you start a new search. Always confirm coverage with your plan.";
    } else {
      if (note) note.textContent = "Answers are generated from fictional plan documents and data. Each question is answered on its own; earlier answers aren't remembered. Always confirm coverage with your plan.";
      // No conversation memory: don't invite follow-ups that depend on an earlier answer.
      els.input.placeholder = "Ask a new question";
      if (inputLabel) inputLabel.textContent = "Ask a new question";
    }
    const simNote = document.querySelector(".sim-controls__note");
    if (simNote) simNote.textContent = "“Successful results” sends your question to the live assistant. The other options show prepared demonstration states from fictional data.";
  }

  async function boot() {
    // Initial panel state by viewport
    setSidebar(!matchMedia("(max-width: 959px)").matches);
    // Evidence is docked open by default only when there's room for it beside
    // the results (≥1600px). A choice made this session wins on docked layouts;
    // on tablet and mobile (overlay) it always starts closed.
    let pref = null;
    try { pref = sessionStorage.getItem(EVIDENCE_PREF); } catch {}
    els.body.dataset.evidence = isOverlay("evidence") ? "closed" : pref || (matchMedia("(min-width: 1600px)").matches ? "open" : "closed");
    els.evidenceToggle.setAttribute("aria-expanded", String(els.body.dataset.evidence === "open"));
    updateScrim();

    try {
      const res = await fetch(DATA_URL, { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      state.data = await res.json();
    } catch (err) {
      els.thread.replaceChildren(alertBox("error", "Couldn't load the prototype data",
        "Open this page through a local web server (browsers block reading local JSON files). In PowerShell, from the project folder run:  python -m http.server 8000  then visit http://localhost:8000/results.html"));
      return;
    }
    const problems = validateData(state.data);
    if (problems.length) {
      els.thread.replaceChildren(alertBox("error", "Prototype data is invalid", problems.slice(0, 5).join("; ")));
      return;
    }
    state.data.sources.forEach((s) => state.sources.set(s.id, s));
    state.data.providers.forEach((p) => state.providers.set(p.id, p));
    state.data.benefits.forEach((b) => state.benefits.set(b.id, b));
    state.data.sources.filter((s) => s.kind === "policy_document").forEach((s, i) => state.citationNumber.set(s.id, i + 1));
    $("plan-name").textContent = state.data.member.planName;
    $("plan-meta").textContent = `Member ${state.data.member.memberIdMasked} · ${state.data.member.searchArea}`;
    renderExamples();
    renderEvidence();
    if (STATIC_DEMO) state.api = { checked: true, live: false };   // no server to ask
    else await checkApi();

    const params = new URLSearchParams(location.search);
    const scenario = params.get("scenario");
    const q = params.get("q");
    if (scenario && state.data.responses[scenario] && scenario !== "unsupported") runQuery(q || state.data.responses[scenario].query, { scenario });
    else if (q) runQuery(q);
    else runQuery(state.data.responses.find_cardiologist.query, { scenario: "find_cardiologist" });
  }
  boot();
})();
