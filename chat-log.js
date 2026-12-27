/* Server-side chat, presence, and error logging plus the owner-only admin API.
   The service role key stays in Cloudflare Pages env vars and is never sent to the browser. */

export const OWNER_EMAIL = "meltedlamp1@gmail.com";
export const ACTIVE_MS = 5 * 60 * 1000;
const SESSION_ID_RE = /^[A-Za-z0-9:_-]{8,80}$/;
const SOURCES = ["client", "worker", "clipserver", "swarm"];
const SEVERITIES = ["warn", "error", "critical"];
const telemetryHits = new Map();

export function json(data, status, extra) {
  return new Response(JSON.stringify(data), {
    status: status || 200,
    headers: Object.assign({
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
      "x-content-type-options": "nosniff"
    }, extra || {})
  });
}

export function loggingConfigured(env) {
  return !!(env && String(env.SUPABASE_URL || "").trim() && String(env.SUPABASE_SERVICE_ROLE_KEY || "").trim());
}

export function isOwnerEmail(email) {
  return String(email || "").trim().toLowerCase() === OWNER_EMAIL;
}

export function bearerToken(request) {
  const header = String(request && request.headers && request.headers.get("authorization") || "");
  if (!/^bearer\s+/i.test(header)) return "";
  return header.replace(/^bearer\s+/i, "").trim();
}

export function cleanText(value, max) {
  return String(value == null ? "" : value)
    .replace(/[\u0000-\u0008\u000b-\u001f]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, max || 500);
}

export function sanitizeSecretText(value, max) {
  let text = String(value == null ? "" : value);
  text = text.replace(/(bearer\s+)[a-z0-9._\-+=\/]+/gi, "$1[redacted]");
  text = text.replace(/\beyJ[a-zA-Z0-9_-]{10,}\.[a-zA-Z0-9._-]+\b/g, "[redacted-jwt]");
  text = text.replace(/\b(sb_secret_|sb_publishable_|sk-ant-|sk-proj-|sk-|ghp_|xai-|pplx-|AIza)[A-Za-z0-9._-]+/g, "[redacted-key]");
  text = text.replace(/(service[_-]?role[_-]?key|api[_-]?key|access[_-]?token|refresh[_-]?token|authorization|x-cf-ai-key|x-api-key)\s*[:=]\s*["']?[^"'&\s]+/gi, "$1=[redacted]");
  return cleanText(text, max || 500);
}

export function validSessionId(value) {
  const id = String(value || "").trim();
  return SESSION_ID_RE.test(id) ? id : "";
}

export function guestLabelFromId(visitorId) {
  const hex = String(visitorId || "").replace(/[^a-fA-F0-9]/g, "").toLowerCase();
  if (hex.length >= 4) return "Guest #" + hex.slice(0, 4);
  return "Guest";
}

export function parseSwarmMeta(header) {
  const raw = String(header || "");
  const repairs = Number((/repairs=(\d+)/.exec(raw) || [])[1] || 0);
  const fallback = /(?:^|;)fb=1(?:;|$)/.test(raw);
  return { raw, repairs, fallback, flagged: fallback || repairs > 0 };
}

function supabaseBase(env) {
  return String(env.SUPABASE_URL || "").trim().replace(/\/$/, "");
}

function serviceHeaders(env, extra) {
  const key = String(env.SUPABASE_SERVICE_ROLE_KEY || "").trim();
  return Object.assign({
    apikey: key,
    Authorization: "Bearer " + key,
    "content-type": "application/json"
  }, extra || {});
}

async function sbFetch(env, path, options) {
  const url = supabaseBase(env) + path;
  const res = await fetch(url, options);
  const text = await res.text();
  let body = null;
  if (text) {
    try { body = JSON.parse(text); } catch (e) { body = text; }
  }
  if (!res.ok) {
    const err = new Error("supabase " + res.status);
    err.status = res.status;
    err.body = body;
    throw err;
  }
  return body;
}

export async function verifySupabaseUser(env, token) {
  if (!token) return { ok: false, status: 401, error: "missing_token" };
  const base = supabaseBase(env);
  const key = String((env && (env.SUPABASE_SERVICE_ROLE_KEY || env.SUPABASE_ANON_KEY)) || "").trim();
  if (!base || !key) return { ok: false, status: 503, error: "auth_unconfigured" };
  try {
    const res = await fetch(base + "/auth/v1/user", {
      headers: { apikey: key, Authorization: "Bearer " + token }
    });
    if (!res.ok) return { ok: false, status: 401, error: "invalid_token" };
    const user = await res.json();
    if (!user || !user.id) return { ok: false, status: 401, error: "invalid_token" };
    return { ok: true, user };
  } catch (e) {
    return { ok: false, status: 401, error: "invalid_token" };
  }
}

export async function requireAdmin(request, env) {
  const token = bearerToken(request);
  if (!token) return { ok: false, response: json({ error: "unauthorized", message: "Sign in required." }, 401) };
  const verified = await verifySupabaseUser(env, token);
  if (!verified.ok) {
    const status = verified.status === 503 ? 503 : 401;
    return { ok: false, response: json({ error: verified.error || "unauthorized" }, status) };
  }
  if (!isOwnerEmail(verified.user.email)) {
    return { ok: false, response: json({ error: "forbidden", message: "Access restricted to " + OWNER_EMAIL }, 403) };
  }
  return { ok: true, user: verified.user, token };
}

export async function optionalUser(request, env) {
  const token = bearerToken(request);
  if (!token || !loggingConfigured(env)) return null;
  const verified = await verifySupabaseUser(env, token);
  return verified.ok ? verified.user : null;
}

function visitorLabelFor(user, body) {
  if (user && user.email) return cleanText(user.email, 120);
  const given = cleanText(body && body.visitorLabel, 40);
  if (/^Guest #[a-f0-9]{4}$/i.test(given)) return "Guest #" + given.slice(-4).toLowerCase();
  if (body && body.visitorId) return guestLabelFromId(body.visitorId);
  return given || "Guest";
}

export async function upsertSession(env, row) {
  const id = validSessionId(row && row.id);
  if (!id || !loggingConfigured(env)) return null;
  const now = new Date().toISOString();
  const existingRows = await sbFetch(env, "/rest/v1/chat_sessions?id=eq." + encodeURIComponent(id) + "&select=*", {
    headers: serviceHeaders(env)
  });
  const existing = Array.isArray(existingRows) ? existingRows[0] : null;
  const next = {
    id,
    user_id: row.user_id || (existing && existing.user_id) || null,
    user_email: row.user_email || (existing && existing.user_email) || null,
    visitor_label: row.visitor_label || (existing && existing.visitor_label) || "Guest",
    title: row.title || (existing && existing.title) || "New chat",
    last_task: row.last_task || (existing && existing.last_task) || null,
    page_path: row.page_path || (existing && existing.page_path) || null,
    message_count: typeof row.message_count === "number" ? row.message_count : ((existing && existing.message_count) || 0),
    last_seen_at: now
  };
  if (!existing) next.created_at = now;
  await sbFetch(env, "/rest/v1/chat_sessions?on_conflict=id", {
    method: "POST",
    headers: serviceHeaders(env, { Prefer: "resolution=merge-duplicates,return=minimal" }),
    body: JSON.stringify(next)
  });
  return Object.assign({}, existing || {}, next);
}

export async function insertMessages(env, rows) {
  if (!loggingConfigured(env) || !rows || !rows.length) return;
  await sbFetch(env, "/rest/v1/chat_messages", {
    method: "POST",
    headers: serviceHeaders(env, { Prefer: "return=minimal" }),
    body: JSON.stringify(rows)
  });
}

const PROBE_STATUSES = [403, 404, 405];
const MALFORMED_AI_ERRORS = ["method", "forbidden", "bad request", "bad json", "unknown task", "no message", "too big"];

export function isProbeStatus(status) {
  return PROBE_STATUSES.indexOf(Number(status)) >= 0;
}

export function isMalformedAiError(status, payload) {
  if (isProbeStatus(status)) return true;
  const code = String((payload && (payload.error || payload.code)) || "").trim().toLowerCase();
  return Number(status) === 400 && MALFORMED_AI_ERRORS.indexOf(code) >= 0;
}

export function userContentFromBody(body) {
  const task = body && body.task;
  if (task === "chat") {
    const messages = Array.isArray(body.messages) ? body.messages : [];
    const last = messages[messages.length - 1];
    return sanitizeSecretText(last && (last.text || last.content), 2000) || "(empty chat)";
  }
  if (task === "write") {
    const clips = Array.isArray(body.clips) ? body.clips : [];
    return sanitizeSecretText(clips.map((c) => c && c.text).filter(Boolean).join(" | "), 2000) || "Write hooks and titles";
  }
  if (task === "rate") {
    const clip = body.clip || {};
    return sanitizeSecretText("Rate: " + (clip.title || "") + " " + (clip.transcript || ""), 2000);
  }
  if (task === "gen_plan") return sanitizeSecretText(body.idea, 2000) || "Generate a clip";
  if (task === "byok_test") return "BYOK key test";
  if (task === "gen_image") return cleanText(body.visual, 2000) || "Generate a scene image";
  if (task === "gen_voice") return cleanText(body.text, 2000) || "Generate a voice line";
  return cleanText(task || "AI request", 200);
}

export function assistantContentFromResponse(task, payload, binary) {
  if (binary) return task === "gen_image" ? "[scene image]" : "[voice audio]";
  if (!payload || typeof payload !== "object") return "";
  if (payload.reply) return cleanText(payload.reply, 4000);
  if (payload.error) return cleanText((payload.message || payload.error), 500);
  if (Array.isArray(payload.clips)) {
    return cleanText(payload.clips.map((c) => [c.hook, c.title, c.description].filter(Boolean).join(" — ")).join(" | "), 4000);
  }
  if (payload.title || payload.scenes) {
    const scenes = Array.isArray(payload.scenes) ? payload.scenes.map((s) => s && s.narration).filter(Boolean).join(" ") : "";
    return cleanText((payload.title || "Plan") + (scenes ? ": " + scenes : ""), 4000);
  }
  if (typeof payload.score === "number" || typeof payload.overall === "number") {
    return cleanText("Score " + (payload.score || payload.overall) + (Array.isArray(payload.suggestions) ? ". " + payload.suggestions.join(" ") : ""), 2000);
  }
  return cleanText(JSON.stringify(payload), 1000);
}

export function shouldLogChatTurn(body, response, payload) {
  if (!response) return false;
  const status = response.status;
  if (isProbeStatus(status)) return false;
  if (!response.ok) {
    if (isMalformedAiError(status, payload || {})) return false;
    if (!(body && body.task)) return false;
    if (body.task === "chat") {
      const userText = userContentFromBody(body || {});
      if (!userText || userText === "(empty chat)") return false;
    }
  }
  return true;
}

export async function logChatTurn(env, request, body, response) {
  if (!loggingConfigured(env)) return;
  let payload = null;
  const type = response && response.headers ? (response.headers.get("content-type") || "") : "";
  if (response && /json/.test(type)) {
    try { payload = await response.clone().json(); } catch (e) { payload = null; }
  }
  if (!shouldLogChatTurn(body, response, payload)) return;
  const sessionId = validSessionId(body && body.sessionId);
  if (!sessionId) return;
  const user = await optionalUser(request, env);
  const swarm = response && response.headers ? response.headers.get("x-cf-swarm") : "";
  let binary = false;
  if (!(response && /json/.test(type)) && response && response.ok) {
    binary = true;
  }
  const task = cleanText(body && body.task, 40);
  const userText = userContentFromBody(body || {});
  const assistantText = assistantContentFromResponse(task, payload, binary) || (response && !response.ok ? "Request failed (" + response.status + ")" : "");
  const title = cleanText(body && body.title, 80) || cleanText(userText, 48) || "New chat";
  const existing = await upsertSession(env, {
    id: sessionId,
    user_id: user && user.id,
    user_email: user && user.email ? String(user.email).toLowerCase() : null,
    visitor_label: visitorLabelFor(user, body),
    title,
    last_task: task,
    page_path: cleanText(body && body.pagePath, 120) || "/app"
  });
  const added = assistantText ? 2 : 1;
  await upsertSession(env, {
    id: sessionId,
    message_count: ((existing && existing.message_count) || 0) + added,
    last_task: task,
    title
  });
  const model = payload && payload.model ? cleanText(payload.model, 80) : null;
  const rows = [{
    session_id: sessionId,
    role: "user",
    task,
    content: userText,
    model: null,
    swarm_meta: null
  }];
  if (assistantText) {
    rows.push({
      session_id: sessionId,
      role: "assistant",
      task,
      content: assistantText,
      model,
      swarm_meta: swarm || null
    });
  }
  await insertMessages(env, rows);
}

export async function pingSession(env, request, body) {
  if (!loggingConfigured(env)) return;
  const sessionId = validSessionId(body && body.sessionId);
  if (!sessionId) return;
  const user = await optionalUser(request, env);
  await upsertSession(env, {
    id: sessionId,
    user_id: user && user.id,
    user_email: user && user.email ? String(user.email).toLowerCase() : null,
    visitor_label: visitorLabelFor(user, body),
    title: cleanText(body && body.title, 80) || undefined,
    page_path: cleanText(body && body.pagePath, 120) || "/app",
    last_task: cleanText(body && body.lastTask, 40) || undefined
  });
}

export async function logErrorEvent(env, event) {
  if (!loggingConfigured(env)) return;
  const source = SOURCES.indexOf(event && event.source) >= 0 ? event.source : "worker";
  const severity = SEVERITIES.indexOf(event && event.severity) >= 0 ? event.severity : "error";
  const message = sanitizeSecretText(event && event.message, 500) || "Unknown error";
  let sessionId = validSessionId(event && event.session_id);
  if (sessionId) {
    try {
      await upsertSession(env, {
        id: sessionId,
        user_email: event.user_email || null,
        visitor_label: event.visitor_label || "Guest",
        page_path: event.page_path || null
      });
    } catch (e) {
      sessionId = "";
    }
  }
  const details = event && event.details && typeof event.details === "object" && !Array.isArray(event.details) ? event.details : {};
  await sbFetch(env, "/rest/v1/error_events", {
    method: "POST",
    headers: serviceHeaders(env, { Prefer: "return=minimal" }),
    body: JSON.stringify({
      session_id: sessionId || null,
      user_email: event.user_email ? cleanText(event.user_email, 120) : null,
      source,
      severity,
      code: event.code ? cleanText(event.code, 80) : null,
      route: event.route ? cleanText(event.route, 160) : null,
      message,
      details,
      page_path: event.page_path ? cleanText(event.page_path, 120) : null,
      user_agent: event.user_agent ? cleanText(event.user_agent, 240) : null
    })
  });
}

export function schedule(ctx, work) {
  const task = Promise.resolve().then(work).catch(function () { /* logging must never break the request */ });
  if (ctx && typeof ctx.waitUntil === "function") ctx.waitUntil(task);
  return task;
}

function telemetryAllowed(request, kind, limit) {
  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  const now = Date.now();
  const key = kind + ":" + ip;
  let rec = telemetryHits.get(key);
  if (!rec || now - rec.start > 60000) rec = { start: now, n: 0 };
  rec.n += 1;
  telemetryHits.set(key, rec);
  if (telemetryHits.size > 4000) telemetryHits.clear();
  return rec.n <= limit;
}

function sameOrigin(request) {
  const url = new URL(request.url);
  const origin = request.headers.get("origin");
  if (origin && origin !== url.origin) return false;
  return request.headers.get("x-clipfarmer") === "1";
}

async function readJsonBody(request, max) {
  const raw = await request.text();
  if (raw.length > max) return { error: json({ error: "too big" }, 413) };
  try { return { body: raw ? JSON.parse(raw) : {} }; }
  catch (e) { return { error: json({ error: "bad json" }, 400) }; }
}

export async function handleTelemetryPing(request, env, ctx) {
  if (request.method !== "POST") return json({ error: "method" }, 405, { allow: "POST" });
  if (!sameOrigin(request)) return json({ error: "forbidden" }, 403);
  if (!telemetryAllowed(request, "ping", 20)) return json({ error: "slow down" }, 429, { "retry-after": "60" });
  const parsed = await readJsonBody(request, 2000);
  if (parsed.error) return parsed.error;
  const body = parsed.body || {};
  if (!validSessionId(body.sessionId)) return json({ error: "bad session" }, 400);
  schedule(ctx, () => pingSession(env, request, body));
  return json({ ok: true }, 200);
}

export async function handleTelemetryError(request, env, ctx) {
  if (request.method !== "POST") return json({ error: "method" }, 405, { allow: "POST" });
  if (!sameOrigin(request)) return json({ error: "forbidden" }, 403);
  if (!telemetryAllowed(request, "error", 12)) return json({ error: "slow down" }, 429, { "retry-after": "60" });
  const parsed = await readJsonBody(request, 4000);
  if (parsed.error) return parsed.error;
  const body = parsed.body || {};
  const message = sanitizeSecretText(body.message, 500);
  if (!message) return json({ error: "no message" }, 400);
  const user = await optionalUser(request, env);
  schedule(ctx, () => logErrorEvent(env, {
    session_id: body.sessionId,
    user_email: user && user.email,
    visitor_label: visitorLabelFor(user, body),
    source: "client",
    severity: SEVERITIES.indexOf(body.severity) >= 0 ? body.severity : "error",
    code: body.code,
    route: body.route || "/app",
    message,
    details: {
      kind: cleanText(body.kind, 40) || "client",
      stack: sanitizeSecretText(body.stack, 400)
    },
    page_path: body.pagePath || "/app",
    user_agent: request.headers.get("user-agent")
  }));
  return json({ ok: true }, 200);
}

export async function inspectAiOutcome(env, request, body, response) {
  if (!response) return;
  const swarm = parseSwarmMeta(response.headers.get("x-cf-swarm"));
  const status = response.status;
  if (status >= 400) {
    let payload = {};
    try { payload = await response.clone().json(); } catch (e) { payload = {}; }
    if (!isProbeStatus(status) && !isMalformedAiError(status, payload)) {
      await logErrorEvent(env, {
        session_id: body && body.sessionId,
        source: "worker",
        severity: status >= 500 ? "error" : "warn",
        code: payload.error || String(status),
        route: "/api/ai",
        message: payload.message || payload.error || ("AI request failed with " + status),
        details: { task: body && body.task, status },
        page_path: body && body.pagePath,
        user_agent: request.headers.get("user-agent")
      });
    }
  }
  if (swarm.flagged) {
    await logErrorEvent(env, {
      session_id: body && body.sessionId,
      source: "swarm",
      severity: "warn",
      code: swarm.fallback ? "fallback" : "repair",
      route: "/api/ai",
      message: swarm.fallback ? "Swarm used a fallback plan." : "Swarm repaired model output.",
      details: { swarm: swarm.raw, repairs: swarm.repairs, fallback: swarm.fallback, task: body && body.task },
      page_path: body && body.pagePath,
      user_agent: request.headers.get("user-agent")
    });
  }
}

export async function inspectClipserverOutcome(env, request, response) {
  if (!response) return;
  const url = new URL(request.url);
  const swarm = parseSwarmMeta(response.headers.get("x-cf-swarm"));
  let payload = null;
  const type = response.headers.get("content-type") || "";
  if (/json/.test(type)) {
    try { payload = await response.clone().json(); } catch (e) { payload = null; }
  }
  const code = payload && (typeof payload.error === "string" ? payload.error : (payload.error && payload.error.code) || payload.error);
  const offline = code === "server_offline" || response.status === 503;
  const failedJob = payload && payload.status === "failed";
  const backend = payload && payload.backend ? payload.backend : (String(code || "").indexOf("fallback") === 0 ? "github-actions" : null);
  if ((response.status >= 400 || offline || failedJob) && !isProbeStatus(response.status)) {
    const jobMessage = payload && payload.error && typeof payload.error === "object" ? payload.error.message : null;
    await logErrorEvent(env, {
      source: "clipserver",
      severity: offline || failedJob || response.status >= 500 ? "error" : "warn",
      code: code || (failedJob ? "job_failed" : String(response.status)),
      route: url.pathname,
      message: (payload && (payload.message || jobMessage || (typeof payload.error === "string" ? payload.error : ""))) || ("Clip server request failed with " + response.status),
      details: {
        status: response.status,
        backend: backend,
        job_id: payload && payload.job_id || null,
        job_status: payload && payload.status || null
      },
      page_path: "/app",
      user_agent: request.headers.get("user-agent")
    });
  }
  if (swarm.flagged) {
    await logErrorEvent(env, {
      source: "swarm",
      severity: "warn",
      code: swarm.fallback ? "fallback" : "repair",
      route: url.pathname,
      message: swarm.fallback ? "Clip-server discovery used a swarm fallback." : "Clip-server discovery repaired model output.",
      details: { swarm: swarm.raw },
      page_path: "/app",
      user_agent: request.headers.get("user-agent")
    });
  }
}

function startOfUtcDay() {
  return new Date().toISOString().slice(0, 10) + "T00:00:00.000Z";
}

function hoursAgoIso(hours) {
  return new Date(Date.now() - hours * 3600 * 1000).toISOString();
}

function activeSinceIso() {
  return new Date(Date.now() - ACTIVE_MS).toISOString();
}

async function sbSelect(env, path) {
  return sbFetch(env, path, { headers: serviceHeaders(env, { Prefer: "count=exact" }) });
}

export async function handleAdmin(request, env) {
  const gate = await requireAdmin(request, env);
  if (!gate.ok) return gate.response;
  if (!loggingConfigured(env)) return json({ error: "logging_unconfigured", message: "Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY on the Pages project." }, 503);
  const url = new URL(request.url);
  const path = url.pathname.replace(/\/$/, "") || "/";

  if (path === "/api/admin/overview" && request.method === "GET") {
    const [sessions, messagesToday, messagesAll, errors] = await Promise.all([
      sbSelect(env, "/rest/v1/chat_sessions?select=id,user_email,visitor_label,last_seen_at"),
      sbSelect(env, "/rest/v1/chat_messages?select=id&created_at=gte." + encodeURIComponent(startOfUtcDay())),
      sbSelect(env, "/rest/v1/chat_messages?select=id"),
      sbSelect(env, "/rest/v1/error_events?select=id&created_at=gte." + encodeURIComponent(hoursAgoIso(24)))
    ]);
    const list = Array.isArray(sessions) ? sessions : [];
    const active = list.filter((row) => Date.parse(row.last_seen_at) >= Date.now() - ACTIVE_MS);
    const signedIn = list.filter((row) => row.user_email).length;
    return json({
      activeNow: active.length,
      totalSessions: list.length,
      messagesToday: Array.isArray(messagesToday) ? messagesToday.length : 0,
      totalMessages: Array.isArray(messagesAll) ? messagesAll.length : 0,
      signedIn,
      guests: list.length - signedIn,
      errors24h: Array.isArray(errors) ? errors.length : 0
    });
  }

  if (path === "/api/admin/sessions" && request.method === "GET") {
    const filter = url.searchParams.get("filter") || "all";
    const task = url.searchParams.get("task") || "";
    const q = cleanText(url.searchParams.get("q") || "", 80).toLowerCase();
    let rows = await sbSelect(env, "/rest/v1/chat_sessions?select=*&order=last_seen_at.desc&limit=300");
    rows = Array.isArray(rows) ? rows : [];
    if (filter === "active") rows = rows.filter((row) => Date.parse(row.last_seen_at) >= Date.now() - ACTIVE_MS);
    if (filter === "signed") rows = rows.filter((row) => row.user_email);
    if (filter === "guest") rows = rows.filter((row) => !row.user_email);
    if (task) rows = rows.filter((row) => row.last_task === task);
    if (q) {
      const msgHits = await sbSelect(env, "/rest/v1/chat_messages?select=session_id,content&content=ilike.*" + encodeURIComponent(q) + "*&limit=200");
      const ids = new Set((Array.isArray(msgHits) ? msgHits : []).map((m) => m.session_id));
      rows = rows.filter((row) => ids.has(row.id) || String(row.user_email || "").toLowerCase().includes(q) || String(row.title || "").toLowerCase().includes(q) || String(row.visitor_label || "").toLowerCase().includes(q));
    }
    return json({ sessions: rows });
  }

  const sessionMatch = /^\/api\/admin\/sessions\/([^/]+)$/.exec(path);
  if (sessionMatch && request.method === "GET") {
    const id = validSessionId(decodeURIComponent(sessionMatch[1]));
    if (!id) return json({ error: "bad session" }, 400);
    const sessions = await sbSelect(env, "/rest/v1/chat_sessions?id=eq." + encodeURIComponent(id) + "&select=*");
    const session = Array.isArray(sessions) ? sessions[0] : null;
    if (!session) return json({ error: "not found" }, 404);
    const messages = await sbSelect(env, "/rest/v1/chat_messages?session_id=eq." + encodeURIComponent(id) + "&select=*&order=created_at.asc");
    return json({ session, messages: Array.isArray(messages) ? messages : [] });
  }

  if (path === "/api/admin/errors" && request.method === "GET") {
    const source = url.searchParams.get("source") || "";
    const severity = url.searchParams.get("severity") || "";
    const q = cleanText(url.searchParams.get("q") || "", 80).toLowerCase();
    let rows = await sbSelect(env, "/rest/v1/error_events?select=*&order=created_at.desc&limit=300");
    rows = Array.isArray(rows) ? rows : [];
    if (source) rows = rows.filter((row) => row.source === source);
    if (severity) rows = rows.filter((row) => row.severity === severity);
    if (q) {
      rows = rows.filter((row) => [row.message, row.code, row.route, row.user_email, row.session_id, row.page_path, row.source].join(" ").toLowerCase().includes(q));
    }
    const groups = [];
    const seen = new Map();
    rows.forEach((row) => {
      const key = [row.source, row.code || "", row.message].join("|");
      if (!seen.has(key)) {
        const group = { key, count: 0, latest: row, source: row.source, severity: row.severity, code: row.code, message: row.message };
        seen.set(key, group);
        groups.push(group);
      }
      seen.get(key).count += 1;
    });
    return json({ errors: rows, groups });
  }

  return json({ error: "not found" }, 404);
}
