import assert from "node:assert/strict";
import test from "node:test";
import worker from "../_worker.js";
import {
  BYOK_KEY_HEADER,
  BYOK_MODELS,
  BYOK_PROVIDER_HEADER,
  buildProviderRequest,
  callProvider,
  parseProviderResponse,
  readByok,
  redactSecrets,
  requestLeaksKey,
  testProvider
} from "../byok.js";
import { fallbackAnalyst, fallbackDirector, fallbackResearcher, fallbackScript, fallbackTrend, PROMPTS } from "../swarm.js";
import { logChatTurn, logErrorEvent, sanitizeSecretText, userContentFromBody } from "../chat-log.js";

globalThis.caches = {
  default: {
    async match() { return null; },
    async put() {}
  }
};

const KEYS = {
  claude: "sk-ant-test-claude-key-123456",
  chatgpt: "sk-test-openai-key-123456789",
  gemini: "AIzaSyTestGeminiKey1234567890",
  perplexity: "pplx-test-perplexity-key-123",
  grok: "xai-test-grok-key-123456789"
};

function headersFor(provider) {
  return {
    [BYOK_PROVIDER_HEADER]: provider,
    [BYOK_KEY_HEADER]: KEYS[provider]
  };
}

test("BYOK adapters target official APIs and never put the key in the URL", () => {
  const messages = [{ role: "system", content: "sys" }, { role: "user", content: "hello" }];
  const expected = {
    claude: "https://api.anthropic.com/v1/messages",
    chatgpt: "https://api.openai.com/v1/chat/completions",
    gemini: "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent",
    perplexity: "https://api.perplexity.ai/v1/agent",
    grok: "https://api.x.ai/v1/chat/completions"
  };
  Object.keys(expected).forEach((provider) => {
    const built = buildProviderRequest(provider, KEYS[provider], messages, 32, 0.2);
    assert.equal(built.url, expected[provider]);
    assert.equal(requestLeaksKey(built, KEYS[provider]), false);
    assert.equal(built.url.includes("?"), false);
    assert.equal(JSON.stringify(built.body).includes(KEYS[provider]), false);
    if (provider === "claude") assert.equal(built.headers["x-api-key"], KEYS[provider]);
    else if (provider === "gemini") assert.equal(built.headers["x-goog-api-key"], KEYS[provider]);
    else assert.equal(built.headers.authorization, "Bearer " + KEYS[provider]);
    if (provider === "gemini") {
      assert.match(built.url, new RegExp(BYOK_MODELS[provider]));
      assert.equal(built.body.generationConfig.temperature, undefined);
      assert.equal(built.body.generationConfig.thinkingConfig.thinkingLevel, "minimal");
    } else if (provider === "chatgpt") {
      assert.equal(built.body.model, BYOK_MODELS[provider]);
      assert.equal(built.body.max_tokens, undefined);
      assert.equal(built.body.max_completion_tokens, 32);
      assert.equal(built.body.reasoning_effort, "none");
    } else if (provider === "perplexity") {
      assert.equal(built.body.effort, "fast");
      assert.equal(built.body.model, undefined);
      assert.ok(Array.isArray(built.body.input));
    } else assert.equal(built.body.model, BYOK_MODELS[provider]);
  });
  assert.equal(parseProviderResponse("claude", { content: [{ type: "text", text: "OK" }] }), "OK");
  assert.equal(parseProviderResponse("chatgpt", { choices: [{ message: { content: "OK" } }] }), "OK");
  assert.equal(parseProviderResponse("gemini", { candidates: [{ content: { parts: [{ text: "OK" }] } }] }), "OK");
  assert.equal(parseProviderResponse("perplexity", { choices: [{ message: { content: "OK" } }] }), "OK");
  assert.equal(parseProviderResponse("perplexity", { output_text: "OK" }), "OK");
  assert.equal(parseProviderResponse("grok", { choices: [{ message: { content: "OK" } }] }), "OK");
  assert.equal(readByok(headersFor("claude"), "chat").active, true);
  assert.equal(readByok({}, "chat").active, false);
  assert.equal(readByok({ [BYOK_PROVIDER_HEADER]: "claude" }, "chat").active, false);
});

test("BYOK calls parse provider payloads and Test reports a bad key without echoing it", async () => {
  const seen = [];
  const fetchImpl = async (url, init) => {
    seen.push({ url: String(url), headers: init.headers, body: init.body });
    assert.equal(String(url).includes(KEYS.chatgpt), false);
    if (String(url).includes("openai.com")) {
      return new Response(JSON.stringify({ choices: [{ message: { content: "OK" } }] }), { status: 200 });
    }
    return new Response("nope", { status: 401 });
  };
  const ok = await callProvider({ provider: "chatgpt", key: KEYS.chatgpt }, [{ role: "user", content: "ping" }], 16, 0, fetchImpl);
  assert.equal(ok.text, "OK");
  const tested = await testProvider({ provider: "chatgpt", key: KEYS.chatgpt, active: true }, fetchImpl);
  assert.equal(tested.ok, true);
  const bad = await testProvider({ provider: "claude", key: KEYS.claude, active: true }, fetchImpl);
  assert.equal(bad.ok, false);
  assert.equal(JSON.stringify(bad).includes(KEYS.claude), false);
  assert.equal(seen.every((item) => !String(item.url).includes("sk-")), true);
});

function aiEnv(handler) {
  return {
    AI: {
      async run(model, payload) {
        return handler(model, payload);
      }
    }
  };
}

let ip = 20;
function postAi(body, env, extraHeaders) {
  ip += 1;
  return worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
    method: "POST",
    headers: Object.assign({
      origin: "https://clipfarmer-epx.pages.dev",
      "content-type": "application/json",
      "x-clipfarmer": "1",
      "cf-connecting-ip": "203.0.113." + (ip % 200)
    }, extraHeaders || {}),
    body: JSON.stringify(body)
  }), env, { waitUntil() {} });
}

test("chat, swarm, and ratings use BYOK then fall back to Cloudflare without leaking the key", async () => {
  const prev = globalThis.fetch;
  const outbound = [];
  globalThis.fetch = async (url, init) => {
    outbound.push({ url: String(url), body: init && init.body, headers: init && init.headers });
    const href = String(url);
    if (href.includes("api.openai.com")) {
      const payload = JSON.parse(init.body);
      const sys = payload.messages && payload.messages[0] && payload.messages[0].content;
      if (sys && sys.indexOf("You are Clip Farmer") === 0) {
        return new Response(JSON.stringify({ choices: [{ message: { content: "ChatGPT says drop a video." } }] }), { status: 200 });
      }
      if (sys === PROMPTS.analyst) return new Response(JSON.stringify({ choices: [{ message: { content: JSON.stringify(fallbackAnalyst({ idea: "cats" })) } }] }), { status: 200 });
      if (sys === PROMPTS.trend) return new Response(JSON.stringify({ choices: [{ message: { content: JSON.stringify(fallbackTrend({ idea: "cats" })) } }] }), { status: 200 });
      if (sys === PROMPTS.researcher) return new Response(JSON.stringify({ choices: [{ message: { content: JSON.stringify(fallbackResearcher({ idea: "cats" })) } }] }), { status: 200 });
      if (sys === PROMPTS.script) {
        const user = JSON.parse(payload.messages[1].content);
        return new Response(JSON.stringify({ choices: [{ message: { content: JSON.stringify(fallbackScript(user)) } }] }), { status: 200 });
      }
      if (sys === PROMPTS.director) {
        const user = JSON.parse(payload.messages[1].content);
        return new Response(JSON.stringify({ choices: [{ message: { content: JSON.stringify(fallbackDirector(user)) } }] }), { status: 200 });
      }
      if (sys && sys.indexOf("You are a strict, fair editor") === 0) {
        return new Response(JSON.stringify({ choices: [{ message: { content: JSON.stringify({ quality: { captions: 7, framing: 6, pacing: 8, audio: 7 }, viewer_value: { hook: 8, entertainment: 7, shorts_fit: 8 }, overall: 7, suggestions: ["Tighten the first second."] }) } }] }), { status: 200 });
      }
      return new Response(JSON.stringify({ choices: [{ message: { content: "OK" } }] }), { status: 200 });
    }
    return new Response("nope", { status: 500 });
  };
  try {
    const env = aiEnv((model, payload) => {
      if (String(model).includes("llama-guard")) return { response: "safe" };
      const sys = payload.messages && payload.messages[0] && payload.messages[0].content;
      if (sys && sys.indexOf("You are Clip Farmer") === 0) return { response: "Cloudflare fallback chat." };
      return { response: "{}" };
    });
    const chat = await postAi({ task: "chat", messages: [{ role: "user", text: "hey what can you do?" }], facts: { left: 10 } }, env, headersFor("chatgpt"));
    assert.equal(chat.status, 200);
    const chatBody = await chat.json();
    assert.match(chatBody.reply, /ChatGPT/);
    assert.equal(chatBody.provider, "chatgpt");
    assert.equal(JSON.stringify(chatBody).includes(KEYS.chatgpt), false);

    const plan = await postAi({ task: "gen_plan", idea: "make a funny short about cats hating Mondays", style: "funny", seconds: 30 }, env, headersFor("chatgpt"));
    assert.equal(plan.status, 200);
    const planBody = await plan.json();
    assert.ok(planBody.scenes.length >= 3);
    assert.equal(JSON.stringify(planBody).includes(KEYS.chatgpt), false);

    const rate = await postAi({ task: "rate", clip: { title: "Clutch", hook: "BIG WIN", duration: 20, layout: "fit", wordsPerSecond: 2, transcript: "that was an insane clutch win" } }, env, headersFor("chatgpt"));
    assert.equal(rate.status, 200);
    const rating = await rate.json();
    assert.equal(rating.n, 1);
    assert.equal(JSON.stringify(rating).includes(KEYS.chatgpt), false);

    globalThis.fetch = async () => new Response("nope", { status: 401 });
    const fallen = await postAi({ task: "chat", messages: [{ role: "user", text: "hey what can you do?" }], facts: { left: 10 } }, env, headersFor("chatgpt"));
    assert.equal(fallen.status, 200);
    const fallenBody = await fallen.json();
    assert.match(fallenBody.reply, /Cloudflare fallback chat/);
    assert.match(fallenBody.note, /free Cloudflare AI/);
    assert.equal(JSON.stringify(fallenBody).includes(KEYS.chatgpt), false);
    assert.equal(outbound.every((item) => !String(item.url).includes(KEYS.chatgpt)), true);
  } finally {
    globalThis.fetch = prev;
  }
});

test("query strings cannot carry a BYOK key and Test uses headers only", async () => {
  const env = aiEnv(() => ({ response: "unused" }));
  const prev = globalThis.fetch;
  globalThis.fetch = async (url) => {
    assert.equal(String(url).includes("sk-"), false);
    return new Response(JSON.stringify({ content: [{ type: "text", text: "OK" }] }), { status: 200 });
  };
  try {
    const denied = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai?key=" + KEYS.claude, {
      method: "POST",
      headers: {
        origin: "https://clipfarmer-epx.pages.dev",
        "content-type": "application/json",
        "x-clipfarmer": "1",
        "cf-connecting-ip": "203.0.113.77",
        [BYOK_PROVIDER_HEADER]: "claude",
        [BYOK_KEY_HEADER]: KEYS.claude
      },
      body: JSON.stringify({ task: "byok_test" })
    }), env, { waitUntil() {} });
    assert.equal(denied.status, 400);
    const deniedBody = await denied.json();
    assert.equal(JSON.stringify(deniedBody).includes(KEYS.claude), false);
    const tested = await postAi({ task: "byok_test" }, env, headersFor("claude"));
    assert.equal(tested.status, 200);
    const body = await tested.json();
    assert.equal(body.ok, true);
    assert.equal(JSON.stringify(body).includes(KEYS.claude), false);
  } finally {
    globalThis.fetch = prev;
  }
});

test("chat logs and error events never persist BYOK headers or key strings", async () => {
  const writes = [];
  const env = {
    AI: { async run() { return { response: "Hey there." }; } },
    SUPABASE_URL: "https://vrahzmiypyqytoeplfrc.supabase.co",
    SUPABASE_SERVICE_ROLE_KEY: "service-role-test"
  };
  const prev = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    writes.push({ href: String(url), body: init && init.body });
    if (String(url).includes("/rest/v1/chat_sessions") && (!init || !init.method || init.method === "GET")) {
      return new Response(JSON.stringify([]), { status: 200, headers: { "content-type": "application/json" } });
    }
    if (String(url).includes("/rest/v1/")) return new Response(JSON.stringify([]), { status: 201, headers: { "content-type": "application/json" } });
    if (String(url).includes("api.anthropic.com")) return new Response("nope", { status: 401 });
    return new Response("{}", { status: 200 });
  };
  const pending = [];
  const ctx = { waitUntil(promise) { pending.push(Promise.resolve(promise)); } };
  try {
    const res = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
      method: "POST",
      headers: {
        origin: "https://clipfarmer-epx.pages.dev",
        "content-type": "application/json",
        "x-clipfarmer": "1",
        "cf-connecting-ip": "203.0.113.88",
        [BYOK_PROVIDER_HEADER]: "claude",
        [BYOK_KEY_HEADER]: KEYS.claude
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
    await Promise.all(pending);
    const dumped = writes.map((item) => item.body || "").join("\n");
    assert.equal(dumped.includes(KEYS.claude), false);
    assert.equal(dumped.includes("x-cf-ai-key"), false);
    assert.match(sanitizeSecretText("x-cf-ai-key=" + KEYS.claude), /redacted/);
    assert.equal(userContentFromBody({ task: "chat", messages: [{ role: "user", text: "my key is " + KEYS.claude }] }).includes(KEYS.claude), false);
    await logErrorEvent(env, { source: "worker", message: "provider failed with " + KEYS.claude, details: { task: "chat" } });
    await logChatTurn(env, new Request("https://clipfarmer-epx.pages.dev/api/ai", {
      headers: { [BYOK_KEY_HEADER]: KEYS.claude }
    }), {
      task: "chat",
      sessionId: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
      messages: [{ role: "user", text: "hello" }]
    }, new Response(JSON.stringify({ reply: "hi", model: "x" }), { headers: { "content-type": "application/json" } }));
    const again = writes.map((item) => item.body || "").join("\n");
    assert.equal(again.includes(KEYS.claude), false);
    assert.equal(redactSecrets("Authorization: Bearer " + KEYS.chatgpt).includes(KEYS.chatgpt), false);
  } finally {
    globalThis.fetch = prev;
  }
});
