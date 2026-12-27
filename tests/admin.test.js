import assert from "node:assert/strict";
import test from "node:test";
import worker from "../_worker.js";
import {
  OWNER_EMAIL,
  guestLabelFromId,
  isOwnerEmail,
  loggingConfigured,
  parseSwarmMeta,
  requireAdmin,
  sanitizeSecretText,
  validSessionId
} from "../chat-log.js";

function waitCtx() {
  const pending = [];
  return {
    pending,
    waitUntil(promise) { pending.push(Promise.resolve(promise)); },
    async flush() { await Promise.all(pending); }
  };
}

function jsonResponse(body, status) {
  return new Response(JSON.stringify(body), {
    status: status || 200,
    headers: { "content-type": "application/json" }
  });
}

test("owner email check is exact and case-insensitive", () => {
  assert.equal(OWNER_EMAIL, "meltedlamp1@gmail.com");
  assert.equal(isOwnerEmail("MeltedLamp1@Gmail.com"), true);
  assert.equal(isOwnerEmail("other@gmail.com"), false);
  assert.equal(isOwnerEmail(""), false);
  assert.equal(guestLabelFromId("4f9a12ab-aaaa-bbbb-cccc-ddddeeeeffff"), "Guest #4f9a");
  assert.equal(validSessionId("visit-4f9a12ab-aaaa-bbbb-cccc-ddddeeeeffff"), "visit-4f9a12ab-aaaa-bbbb-cccc-ddddeeeeffff");
  assert.equal(validSessionId("no"), "");
  assert.equal(parseSwarmMeta("generate;fast=0;calls=2;cache=miss;repairs=1;saved=0;fb=1").flagged, true);
  assert.match(sanitizeSecretText("Bearer abc.def.ghi eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.aaa.bbb"), /redacted/);
  assert.equal(loggingConfigured({}), false);
  assert.equal(loggingConfigured({ SUPABASE_URL: "https://example.supabase.co", SUPABASE_SERVICE_ROLE_KEY: "role" }), true);
});

test("admin guard rejects missing tokens and non-owner emails", async () => {
  const env = {
    SUPABASE_URL: "https://vrahzmiypyqytoeplfrc.supabase.co",
    SUPABASE_SERVICE_ROLE_KEY: "service-role-test"
  };
  const missing = await requireAdmin(new Request("https://clipfarmer-epx.pages.dev/api/admin/overview"), env);
  assert.equal(missing.ok, false);
  assert.equal(missing.response.status, 401);

  const prev = globalThis.fetch;
  globalThis.fetch = async (url) => {
    if (String(url).includes("/auth/v1/user")) return jsonResponse({ id: "user-2", email: "someone@example.com" });
    return jsonResponse({ error: "unexpected" }, 500);
  };
  try {
    const other = await requireAdmin(new Request("https://clipfarmer-epx.pages.dev/api/admin/overview", {
      headers: { Authorization: "Bearer other-token" }
    }), env);
    assert.equal(other.ok, false);
    assert.equal(other.response.status, 403);
    const body = await other.response.json();
    assert.match(body.message, /meltedlamp1@gmail.com/);

    globalThis.fetch = async (url) => {
      if (String(url).includes("/auth/v1/user")) return jsonResponse({ id: "owner", email: "meltedlamp1@gmail.com" });
      return jsonResponse({ error: "unexpected" }, 500);
    };
    const owner = await requireAdmin(new Request("https://clipfarmer-epx.pages.dev/api/admin/overview", {
      headers: { Authorization: "Bearer owner-token" }
    }), env);
    assert.equal(owner.ok, true);
    assert.equal(owner.user.email, "meltedlamp1@gmail.com");
  } finally {
    globalThis.fetch = prev;
  }
});

test("admin routes return 401 without a token and 403 for the wrong email", async () => {
  const env = {
    SUPABASE_URL: "https://vrahzmiypyqytoeplfrc.supabase.co",
    SUPABASE_SERVICE_ROLE_KEY: "service-role-test",
    ASSETS: { fetch() { return new Response("asset"); } }
  };
  const ctx = waitCtx();
  const anon = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/admin/overview"), env, ctx);
  assert.equal(anon.status, 401);

  const prev = globalThis.fetch;
  globalThis.fetch = async (url) => {
    if (String(url).includes("/auth/v1/user")) return jsonResponse({ id: "user-2", email: "guest@example.com" });
    return jsonResponse([]);
  };
  try {
    const denied = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/admin/errors", {
      headers: { Authorization: "Bearer nope" }
    }), env, ctx);
    assert.equal(denied.status, 403);
  } finally {
    globalThis.fetch = prev;
  }
});

test("telemetry ping and error endpoints validate input and stay non-blocking", async () => {
  const writes = [];
  const env = {
    SUPABASE_URL: "https://vrahzmiypyqytoeplfrc.supabase.co",
    SUPABASE_SERVICE_ROLE_KEY: "service-role-test"
  };
  const prev = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    const href = String(url);
    writes.push({ href, method: (init && init.method) || "GET", body: init && init.body });
    if (href.includes("/rest/v1/chat_sessions") && (!init || init.method === "GET" || !init.method)) return jsonResponse([]);
    if (href.includes("/rest/v1/")) return jsonResponse([], 201);
    return jsonResponse({});
  };
  try {
    const ctx = waitCtx();
    const denied = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/telemetry/ping", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ sessionId: "visit-4f9a12ab-aaaa-bbbb-cccc-ddddeeeeffff" })
    }), env, ctx);
    assert.equal(denied.status, 403);

    const ping = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/telemetry/ping", {
      method: "POST",
      headers: {
        origin: "https://clipfarmer-epx.pages.dev",
        "content-type": "application/json",
        "x-clipfarmer": "1",
        "cf-connecting-ip": "203.0.113.80"
      },
      body: JSON.stringify({
        sessionId: "visit-4f9a12ab-aaaa-bbbb-cccc-ddddeeeeffff",
        visitorId: "4f9a12ab-aaaa-bbbb-cccc-ddddeeeeffff",
        visitorLabel: "Guest #4f9a",
        pagePath: "/app"
      })
    }), env, ctx);
    assert.equal(ping.status, 200);
    await ctx.flush();
    assert.equal(writes.some((item) => item.href.includes("/rest/v1/chat_sessions")), true);

    const bad = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/telemetry/error", {
      method: "POST",
      headers: {
        origin: "https://clipfarmer-epx.pages.dev",
        "content-type": "application/json",
        "x-clipfarmer": "1",
        "cf-connecting-ip": "203.0.113.81"
      },
      body: JSON.stringify({ sessionId: "visit-4f9a12ab-aaaa-bbbb-cccc-ddddeeeeffff" })
    }), env, waitCtx());
    assert.equal(bad.status, 400);

    const errCtx = waitCtx();
    const logged = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/telemetry/error", {
      method: "POST",
      headers: {
        origin: "https://clipfarmer-epx.pages.dev",
        "content-type": "application/json",
        "x-clipfarmer": "1",
        "cf-connecting-ip": "203.0.113.82"
      },
      body: JSON.stringify({
        sessionId: "visit-4f9a12ab-aaaa-bbbb-cccc-ddddeeeeffff",
        visitorLabel: "Guest #4f9a",
        message: "Editor failed Bearer secret-token",
        code: "clip_job",
        pagePath: "/app"
      })
    }), env, errCtx);
    assert.equal(logged.status, 200);
    await errCtx.flush();
    const errorWrite = writes.find((item) => item.href.includes("/rest/v1/error_events") && item.body);
    assert.ok(errorWrite);
    assert.match(errorWrite.body, /"source":"client"/);
    assert.equal(errorWrite.body.includes("secret-token"), false);
  } finally {
    globalThis.fetch = prev;
  }
});

test("GitHub Actions clipserver fallback failures are logged", async () => {
  const writes = [];
  const env = {
    GH_ACTIONS_TOKEN: "ghp_test_token_do_not_leak_0123456789",
    CLIPSERVER_KV: {
      store: new Map(),
      async get() { return null; },
      async put(key, value) { this.store.set(key, value); },
      async delete(key) { this.store.delete(key); }
    },
    SUPABASE_URL: "https://vrahzmiypyqytoeplfrc.supabase.co",
    SUPABASE_SERVICE_ROLE_KEY: "service-role-test"
  };
  const prev = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    const href = String(url);
    writes.push({ href, method: (init && init.method) || "GET", body: init && init.body });
    if (href.includes("api.github.com") && href.includes("/dispatches")) {
      return new Response(JSON.stringify({ message: "Bad credentials" }), { status: 401, headers: { "content-type": "application/json" } });
    }
    if (href.includes("/rest/v1/chat_sessions") && (!init || !init.method || init.method === "GET")) return jsonResponse([]);
    if (href.includes("/rest/v1/")) return jsonResponse([], 201);
    return jsonResponse({});
  };
  const ctx = waitCtx();
  try {
    const res = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/clipserver/jobs", {
      method: "POST",
      headers: { origin: "https://clipfarmer-epx.pages.dev", "content-type": "application/json", "cf-connecting-ip": "203.0.113.44" },
      body: JSON.stringify({ prompt: "make 1 clip from https://youtu.be/dQw4w9wgGcQ" })
    }), env, ctx);
    assert.equal(res.status, 503);
    const body = await res.json();
    assert.equal(body.error, "fallback_unavailable");
    await ctx.flush();
    const errorWrite = writes.find((item) => item.href.includes("/rest/v1/error_events") && item.body);
    assert.ok(errorWrite);
    assert.match(errorWrite.body, /"source":"clipserver"/);
    assert.match(errorWrite.body, /fallback_unavailable/);
    assert.equal(errorWrite.body.includes("ghp_test_token"), false);
  } finally {
    globalThis.fetch = prev;
  }
});

test("AI logging never delays the response when Supabase is down", async () => {
  const env = {
    AI: {
      async run() { return { response: "Hey, drop a video and I will make a Short." }; }
    },
    SUPABASE_URL: "https://vrahzmiypyqytoeplfrc.supabase.co",
    SUPABASE_SERVICE_ROLE_KEY: "service-role-test"
  };
  const prev = globalThis.fetch;
  globalThis.fetch = async () => { throw new Error("supabase down"); };
  const ctx = waitCtx();
  try {
    const started = Date.now();
    const res = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
      method: "POST",
      headers: {
        origin: "https://clipfarmer-epx.pages.dev",
        "content-type": "application/json",
        "x-clipfarmer": "1",
        "cf-connecting-ip": "203.0.113.90"
      },
      body: JSON.stringify({
        task: "chat",
        sessionId: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        visitorLabel: "Guest #abcd",
        messages: [{ role: "user", text: "hey" }],
        facts: { left: 10 }
      })
    }), env, ctx);
    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(typeof body.reply, "string");
    assert.ok(Date.now() - started < 2000);
    await ctx.flush();
  } finally {
    globalThis.fetch = prev;
  }
});

test("probe and empty /api/ai requests are not logged as warnings or fake chat turns", async () => {
  const writes = [];
  const env = {
    AI: {
      async run() { return { response: "Hey, drop a video and I will make a Short." }; }
    },
    SUPABASE_URL: "https://vrahzmiypyqytoeplfrc.supabase.co",
    SUPABASE_SERVICE_ROLE_KEY: "service-role-test",
    ASSETS: { fetch() { return new Response("missing", { status: 404 }); } }
  };
  const prev = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    const href = String(url);
    writes.push({ href, method: (init && init.method) || "GET", body: init && init.body });
    if (href.includes("/rest/v1/chat_sessions") && (!init || !init.method || init.method === "GET")) return jsonResponse([]);
    if (href.includes("/rest/v1/")) return jsonResponse([], 201);
    return jsonResponse({});
  };
  try {
    const ctx = waitCtx();
    const probeGet = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
      method: "GET",
      headers: { "cf-connecting-ip": "203.0.113.10", "user-agent": "scanner" }
    }), env, ctx);
    assert.equal(probeGet.status, 405);

    const probeForbidden = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
      method: "POST",
      headers: { "content-type": "application/json", "cf-connecting-ip": "203.0.113.11" },
      body: JSON.stringify({
        task: "chat",
        sessionId: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        messages: []
      })
    }), env, ctx);
    assert.equal(probeForbidden.status, 403);

    const emptyChat = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
      method: "POST",
      headers: {
        origin: "https://clipfarmer-epx.pages.dev",
        "content-type": "application/json",
        "x-clipfarmer": "1",
        "cf-connecting-ip": "203.0.113.12"
      },
      body: JSON.stringify({
        task: "chat",
        sessionId: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        visitorLabel: "Guest #abcd",
        messages: []
      })
    }), env, ctx);
    assert.equal(emptyChat.status, 400);
    const emptyBody = await emptyChat.json();
    assert.equal(emptyBody.error, "no message");

    const missing = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/no-such-admin-probe"), env, ctx);
    assert.equal(missing.status, 404);

    await ctx.flush();
    const chatWrites = writes.filter((item) => item.href.includes("/rest/v1/chat_messages") && item.body);
    const errorWrites = writes.filter((item) => item.href.includes("/rest/v1/error_events") && item.body);
    assert.equal(chatWrites.length, 0);
    assert.equal(errorWrites.length, 0);
    assert.equal(JSON.stringify(writes).includes("(empty chat)"), false);
    assert.equal(JSON.stringify(writes).includes("no message"), false);

    const realCtx = waitCtx();
    const busy = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
      method: "POST",
      headers: {
        origin: "https://clipfarmer-epx.pages.dev",
        "content-type": "application/json",
        "x-clipfarmer": "1",
        "cf-connecting-ip": "203.0.113.13"
      },
      body: JSON.stringify({
        task: "chat",
        sessionId: "bbbbbbbb-cccc-dddd-eeee-ffffffffffff",
        visitorLabel: "Guest #bbbb",
        messages: [{ role: "user", text: "hey there" }],
        facts: { left: 10 }
      })
    }), { ...env, AI: null }, realCtx);
    assert.equal(busy.status, 503);
    await realCtx.flush();
    const realErrors = writes.filter((item) => item.href.includes("/rest/v1/error_events") && item.body);
    assert.equal(realErrors.length > 0, true);
    assert.match(realErrors[realErrors.length - 1].body, /"severity":"error"/);
  } finally {
    globalThis.fetch = prev;
  }
});
