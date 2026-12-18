// Clip Farmer Pages advanced-mode worker.
// Only /api/* reaches this file (see _routes.json); every other path is served as a static asset.
//
// ===== clipserver relay (self-contained; copy this block into any future _worker.js) =====
// Browser -> /api/clipserver/<route> (same origin) -> current tunnel URL from KV -> PC server.
// Bindings (Pages > Settings > Bindings, per environment):
//   CLIPSERVER_KV       KV namespace holding {"url","token"} under key "target" (written by the PC)
//   RELAY_SECRET_SHA256 secret: SHA-256 hex of the PC's shared secret (the secret itself never leaves the PC)
//   RELAY_EXTRA_HOST_SUFFIXES (optional) comma list of extra allowed upstream host suffixes, e.g. ".hf.space"
const CS_PREFIX = "/api/clipserver";
const CS_ROUTES = [
  { re: /^\/health$/, methods: ["GET", "HEAD"] },
  { re: /^\/jobs$/, methods: ["POST"] },
  { re: /^\/jobs\/[a-f0-9]{12}$/, methods: ["GET", "DELETE"] },
  { re: /^\/clips\/[a-f0-9]{12}_\d{1,2}\.(mp4|jpg)$/, methods: ["GET", "HEAD"] },
];
const CS_MAX_BODY = 4096;                  // POST /jobs body limit (bytes)
const CS_MAX_RESPONSE = 25 * 1024 * 1024;  // largest file we pass through (clips are < 20 MB)
const CS_PASS_HEADERS = ["content-type", "content-length", "content-range", "accept-ranges", "etag", "last-modified", "content-disposition", "cache-control"];
const CS_OFFLINE = {
  error: "server_offline",
  message: "The Clip Farmer cloud clipper is offline right now (its computer is off or restarting). Try again in a few minutes, or make clips in your browser or with the desktop app.",
};

function csJson(obj, status = 200, extra = {}) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff", ...extra },
  });
}
async function csSha256Hex(s) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
function csSafeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}
let csCache = { at: 0, value: null };
async function csTarget(env, fresh = false) {
  if (!fresh && Date.now() - csCache.at < 15000) return csCache.value;
  const value = env.CLIPSERVER_KV ? await env.CLIPSERVER_KV.get("target", { type: "json" }) : null;
  csCache = { at: Date.now(), value };
  return value;
}
function csAllowedUpstream(u, env) {
  let url;
  try { url = new URL(u); } catch { return false; }
  if (url.protocol !== "https:" || url.username || url.password || url.port || url.pathname !== "/" || url.search) return false;
  const host = url.hostname.toLowerCase();
  if (/^[a-z0-9-]+\.trycloudflare\.com$/.test(host)) return true;
  const extra = String(env.RELAY_EXTRA_HOST_SUFFIXES || "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
  return extra.some((s) => s.startsWith(".") && host.endsWith(s));
}
async function csAuthorized(request, env) {
  const auth = request.headers.get("authorization") || "";
  if (!auth.startsWith("Bearer ") || !env.RELAY_SECRET_SHA256) return false;
  const got = await csSha256Hex(auth.slice(7).trim());
  return csSafeEqual(got, String(env.RELAY_SECRET_SHA256).trim().toLowerCase());
}
async function csRegister(request, env) {
  if (!(await csAuthorized(request, env))) return csJson({ error: "unauthorized" }, 401);
  if (!env.CLIPSERVER_KV) return csJson({ error: "no_storage" }, 500);
  if (request.method === "DELETE") {
    await env.CLIPSERVER_KV.delete("target");
    csCache = { at: 0, value: null };
    return csJson({ ok: true, removed: true });
  }
  if (request.method !== "POST") return csJson({ error: "method_not_allowed" }, 405);
  const text = await request.text();
  if (text.length > 1024) return csJson({ error: "too_large" }, 413);
  let body;
  try { body = JSON.parse(text); } catch { return csJson({ error: "bad_json" }, 400); }
  const url = String(body.url || "").replace(/\/+$/, "");
  const token = String(body.token || "");
  if (!csAllowedUpstream(url + "/", env)) return csJson({ error: "url_not_allowed" }, 400);
  if (!/^[A-Za-z0-9_-]{32,128}$/.test(token)) return csJson({ error: "bad_token" }, 400);
  await env.CLIPSERVER_KV.put("target", JSON.stringify({ url, token, at: new Date().toISOString() }), { expirationTtl: 1800 });
  csCache = { at: 0, value: null };
  return csJson({ ok: true });
}

async function handleClipServer(request, env) {
  const url = new URL(request.url);
  const sub = url.pathname.slice(CS_PREFIX.length) || "/";
  if (sub === "/_register") return csRegister(request, env);

  const route = CS_ROUTES.find((r) => r.re.test(sub));
  if (!route) return csJson({ error: "not_found", message: "Unknown clip server route." }, 404);
  if (!route.methods.includes(request.method)) return csJson({ error: "method_not_allowed" }, 405, { allow: route.methods.join(", ") });

  // Writes must come from this site (stops other websites from spending visitors' daily clips).
  if (request.method === "POST" || request.method === "DELETE") {
    const origin = request.headers.get("origin");
    if (origin && origin !== url.origin) return csJson({ error: "forbidden_origin" }, 403);
  }

  let body;
  if (request.method === "POST") {
    const len = Number(request.headers.get("content-length") || 0);
    if (len > CS_MAX_BODY) return csJson({ error: "too_large", message: "Request too long." }, 413);
    const text = await request.text();
    if (text.length > CS_MAX_BODY) return csJson({ error: "too_large", message: "Request too long." }, 413);
    let j;
    try { j = JSON.parse(text); } catch { return csJson({ error: "bad_json", message: "Send JSON." }, 400); }
    const clean = { prompt: typeof j.prompt === "string" ? j.prompt.slice(0, 300) : "" };
    if (Number.isInteger(j.count)) clean.count = j.count;
    if (typeof j.style === "string") clean.style = j.style.slice(0, 10);
    if (typeof j.layout === "string") clean.layout = j.layout.slice(0, 10);
    body = JSON.stringify(clean);
  }

  const target = await csTarget(env);
  if (!target || !target.url || !csAllowedUpstream(target.url + "/", env)) return csJson(CS_OFFLINE, 503);

  const headers = new Headers({
    "x-relay-token": target.token,
    "x-client-ip": request.headers.get("cf-connecting-ip") || "",
    "x-public-base": url.origin + CS_PREFIX,
    "accept": request.headers.get("accept") || "*/*",
  });
  if (body) headers.set("content-type", "application/json");
  const range = request.headers.get("range");
  if (range && sub.startsWith("/clips/") && /^bytes=\d*-\d*$/.test(range)) headers.set("range", range);

  let resp;
  try {
    resp = await fetch(target.url + sub, {
      method: request.method, headers, body, redirect: "manual",
      signal: AbortSignal.timeout(sub.startsWith("/clips/") ? 60000 : 20000),
    });
  } catch (e) {
    csCache = { at: 0, value: null };
    return csJson(CS_OFFLINE, 503);
  }
  const ct = resp.headers.get("content-type") || "";
  if ([502, 504, 521, 522, 523, 524, 530].includes(resp.status) || (resp.status === 503 && !ct.includes("application/json")) || resp.status === 403 && !ct.includes("application/json")) {
    csCache = { at: 0, value: null };
    return csJson(CS_OFFLINE, 503);
  }
  if (resp.status >= 300 && resp.status < 400) return csJson({ error: "bad_upstream" }, 502);
  const len = Number(resp.headers.get("content-length") || 0);
  if (len > CS_MAX_RESPONSE) return csJson({ error: "too_large" }, 502);

  const out = new Headers({ "x-content-type-options": "nosniff", "x-robots-tag": "noindex" });
  for (const h of CS_PASS_HEADERS) { const v = resp.headers.get(h); if (v) out.set(h, v); }
  if (ct.includes("application/json")) out.set("cache-control", "no-store");
  if (sub.startsWith("/clips/")) out.set("cross-origin-resource-policy", "same-origin");
  return new Response(request.method === "HEAD" ? null : resp.body, { status: resp.status, headers: out });
}
// ===== end clipserver relay =====

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === CS_PREFIX || url.pathname.startsWith(CS_PREFIX + "/")) {
      try { return await handleClipServer(request, env); }
      catch (e) { return csJson({ error: "relay_error", message: "The relay hit an error." }, 500); }
    }
    return env.ASSETS.fetch(request);
  },
};
