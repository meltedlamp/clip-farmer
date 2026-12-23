import assert from "node:assert/strict";
import test from "node:test";
import worker from "../_worker.js";
import {
  BUDGETS,
  PROMPTS,
  buildBrief,
  createMemoryCache,
  discoverByRules,
  discoverNeedsModel,
  fallbackAnalyst,
  fallbackDirector,
  fallbackResearcher,
  fallbackScript,
  fallbackTrend,
  needsResearch,
  planSize,
  routeIntent,
  runDiscover,
  runGenerate,
  runPackage,
  runSwarm,
  specialistPlan,
  validateAnalyst,
  validateDirector,
  validateDiscovery,
  validateMergedPlan,
  validatePackage,
  validateResearcher,
  validateScript,
  validateTrend,
  watermarkAsked
} from "../swarm.js";

globalThis.caches = {
  default: {
    async match() { return null; },
    async put() {}
  }
};

function brief(seconds) {
  const spec = buildBrief({ idea: "make a funny short about cats hating Mondays", style: "funny", seconds: seconds || 30, tone: "funny", look: "bright cartoon" });
  spec.allowWatermark = false;
  return spec;
}

function specialistText(call, spec) {
  if (call.agent === "analyst" || call.agent === "analyst:repair") return { text: JSON.stringify(fallbackAnalyst(spec)), model: "analyst-model" };
  if (call.agent === "researcher" || call.agent === "researcher:repair") return { text: JSON.stringify(fallbackResearcher(spec)), model: "researcher-model" };
  if (call.agent === "trend" || call.agent === "trend:repair") return { text: JSON.stringify(fallbackTrend(spec)), model: "trend-model" };
  return null;
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function indexOf(trace, agent, event) {
  return trace.findIndex((item) => item.agent === agent && item.event === event);
}

test("fallbacks pass the same gates at every length", () => {
  [15, 30, 45, 60].forEach((seconds) => {
    const spec = brief(seconds);
    const size = planSize(seconds);
    assert.equal(spec.scenes, size.scenes);
    assert.equal(spec.words, size.words);
    const script = fallbackScript(spec);
    const director = fallbackDirector(spec);
    assert.deepEqual(validateScript(script, spec), []);
    assert.deepEqual(validateDirector(director, spec), []);
    assert.deepEqual(validateMergedPlan({
      title: script.title,
      hook: script.hook,
      description: script.description,
      scenes: script.narrations.map((narration, i) => ({ narration, visual: director.visuals[i], text: director.texts[i] }))
    }, spec), []);
  });
});

test("validators catch malformed, out-of-bounds, broken URL, and unrequested @Melted output", () => {
  const spec = brief(30);
  assert.deepEqual(validateScript(null, spec), ["json must be one object"]);
  const short = fallbackScript(spec);
  short.narrations = short.narrations.map(() => "too short");
  assert.ok(validateScript(short, spec).some((err) => /words/.test(err)));
  const linked = fallbackScript(spec);
  linked.narrations[0] += " see https://bad";
  assert.ok(validateScript(linked, spec).some((err) => /url/.test(err)));
  const stamped = fallbackScript(spec);
  stamped.description = "A clip with @Melted at the end.";
  assert.equal(watermarkAsked(spec.idea), false);
  assert.ok(validateScript(stamped, spec).some((err) => /watermark/.test(err)));
  spec.allowWatermark = true;
  assert.deepEqual(validateScript(stamped, spec), []);
  spec.allowWatermark = false;
  const director = fallbackDirector(spec);
  director.cues[0] = { text: "START", start: 5, end: 1 };
  assert.ok(validateDirector(director, spec).some((err) => /timestamp/.test(err)));
  director.pace = director.pace.map(() => 0);
  assert.ok(validateDirector(director, spec).some((err) => /pace/.test(err)));
  const packaged = { clips: [{ hook: "WATCH THIS", title: "Hello there", description: "A fine clip.", seconds: 500 }] };
  assert.ok(validatePackage(packaged, { clips: [{ text: "hello there friend", seconds: 30 }], allowWatermark: false }).some((err) => /duration/.test(err)));
  const evil = discoverByRules("https://evil.example/watch", null);
  assert.ok(validateDiscovery(evil, { prompt: "https://evil.example/watch", allowWatermark: false }).some((err) => /url/.test(err)));
  const invented = discoverByRules("GTA 6 trailer", null);
  invented.url = "https://www.youtube.com/watch?v=aaaaaaaaaaa";
  assert.ok(validateDiscovery(invented, { prompt: "GTA 6 trailer", allowWatermark: false }).some((err) => /url was not in the request/.test(err)));
  const emptyQuery = { creator: null, platform: "any", content: "any", latest: false, count: 9, mood: "best", search_query: "", url: null };
  const queryErrors = validateDiscovery(emptyQuery, { prompt: "yo", allowWatermark: false });
  assert.ok(queryErrors.some((err) => /count/.test(err)));
  assert.ok(queryErrors.some((err) => /search query empty/.test(err)));
});

test("orchestrator fast-path skips the swarm and explicit tasks win", async () => {
  let called = false;
  const llm = async () => {
    called = true;
    return { text: "{}" };
  };
  const hello = await runSwarm({ text: "hey what can you do?" }, { llm });
  assert.equal(hello.fast, true);
  assert.equal(hello.route, "chat");
  assert.equal(called, false);
  assert.ok(hello.accounting.tokensSaved >= BUDGETS.script + BUDGETS.director);
  const localJob = await runSwarm({ text: "make 3 clips" }, { llm });
  assert.equal(localJob.route, "chat");
  assert.equal(localJob.fast, true);
  const chatTask = await runSwarm({ task: "chat", text: "make a funny short about cats hating Mondays" }, { llm });
  assert.equal(chatTask.route, "chat");
  assert.equal(chatTask.fast, true);
  assert.equal(called, false);
  assert.equal(routeIntent({ task: "gen_plan", idea: "hello there friend" }).route, "generate");
  assert.equal(routeIntent({ text: "funniest moments from Kai Cenat's latest stream" }).route, "discover");
  assert.equal(routeIntent({ text: "make a funny short about cats hating Mondays" }).route, "generate");
  assert.equal(routeIntent({ task: "write" }).route, "package");
  assert.equal(routeIntent({ task: "rate", text: "make a clip about cats" }).fast, true);
});

test("script and director run in parallel, then the verifier", async () => {
  const spec = brief(30);
  let inflight = 0;
  let maxInflight = 0;
  const llm = async (call) => {
    inflight += 1;
    maxInflight = Math.max(maxInflight, inflight);
    await delay(40);
    inflight -= 1;
    const specialist = specialistText(call, spec);
    if (specialist) return specialist;
    if (call.agent === "script") return { text: JSON.stringify(fallbackScript(spec)), model: "script-model" };
    if (call.agent === "director") return { text: JSON.stringify(fallbackDirector(spec)), model: "director-model" };
    throw new Error("unexpected " + call.agent);
  };
  const result = await runGenerate(spec, { llm, cache: createMemoryCache() });
  assert.equal(result.ok, true);
  assert.equal(maxInflight, 2);
  assert.equal(result.accounting.parallel, true);
  assert.equal(result.accounting.modelCalls, 4);
  assert.deepEqual(result.accounting.roles, ["analyst", "trend"]);
  assert.equal(result.data.scenes.length, spec.scenes);
  const verifyAt = indexOf(result.accounting.trace, "verify", "start");
  assert.ok(verifyAt > indexOf(result.accounting.trace, "script", "end"));
  assert.ok(verifyAt > indexOf(result.accounting.trace, "director", "end"));
  assert.ok(indexOf(result.accounting.trace, "script", "start") > indexOf(result.accounting.trace, "analyst", "end"));
  assert.equal(result.data.scenes.some((scene) => /@\s*melted/i.test(JSON.stringify(scene))), false);
});

test("package and discovery are pipelines, not parallel swarms", async () => {
  const packTrace = [];
  let packInflight = 0;
  const packed = await runPackage({
    clips: [{ text: "that was an insane clutch win at the end", seconds: 28 }]
  }, {
    cache: createMemoryCache(),
    llm: async (call) => {
      packInflight += 1;
      packTrace.push(call.agent);
      await delay(15);
      packInflight -= 1;
      const spec = { idea: "that was an insane clutch win at the end", allowWatermark: false };
      const specialist = specialistText(call, spec);
      if (specialist) return specialist;
      return {
        text: JSON.stringify({ clips: [{ hook: "INSANE CLUTCH", title: "Insane clutch win", description: "The win lands at the end." }] }),
        model: "package-model"
      };
    }
  });
  assert.equal(packed.ok, true);
  assert.ok(packTrace.includes("analyst"));
  assert.ok(packTrace.includes("trend"));
  assert.equal(packTrace[packTrace.length - 1], "package");
  assert.ok(indexOf(packed.accounting.trace, "verify", "start") > indexOf(packed.accounting.trace, "package", "end"));
  assert.ok(indexOf(packed.accounting.trace, "package", "start") > indexOf(packed.accounting.trace, "analyst", "end"));
  assert.equal(packed.accounting.parallel, true);

  let discoverCalled = false;
  const clear = await runDiscover({ prompt: "funniest moments from Kai Cenat's latest stream", count: 2 }, {
    cache: createMemoryCache(),
    llm: async () => {
      discoverCalled = true;
      return { text: "{}" };
    }
  });
  assert.equal(discoverCalled, false);
  assert.equal(discoverNeedsModel("funniest moments from Kai Cenat's latest stream", 2), false);
  assert.equal(clear.data.creator, "Kai Cenat");
  assert.equal(clear.data.rewritten, false);
  assert.equal(clear.data.prompt, "funniest moments from Kai Cenat's latest stream");
  assert.ok(indexOf(clear.accounting.trace, "verify", "start") > indexOf(clear.accounting.trace, "discover", "end"));
  assert.equal(clear.accounting.tokensSaved, BUDGETS.discover);

  const messy = await runDiscover({ prompt: "yo kai last night the funny parts lol", count: 2 }, {
    cache: createMemoryCache(),
    llm: async (call) => {
      assert.equal(call.agent, "discover");
      assert.equal(call.messages.length, 2);
      return {
        text: JSON.stringify({
          creator: "Kai Cenat",
          platform: "twitch",
          content: "stream",
          latest: true,
          count: 2,
          mood: "funny",
          search_query: "Kai Cenat",
          url: null
        }),
        model: "discover-model"
      };
    }
  });
  assert.equal(messy.data.rewritten, true);
  assert.match(messy.data.prompt, /Kai Cenat/);
  assert.equal(/@\s*melted/i.test(messy.data.prompt), false);
  assert.ok(indexOf(messy.accounting.trace, "verify", "start") > indexOf(messy.accounting.trace, "discover", "end"));
});

test("a bad specialist output is repaired from the error delta, then falls back", async () => {
  const spec = brief(30);
  const cache = createMemoryCache();
  let repair;
  const repaired = await runGenerate(spec, {
    cache,
    llm: async (call) => {
      const specialist = specialistText(call, spec);
      if (specialist) return specialist;
      if (call.agent === "director") return { text: JSON.stringify(fallbackDirector(spec)), model: "director-model" };
      if (call.agent === "script") return { text: "nope, not json", model: "script-model" };
      if (call.agent === "script:repair") {
        repair = call;
        return { text: JSON.stringify(fallbackScript(spec)), model: "script-model" };
      }
      throw new Error(call.agent);
    }
  });
  assert.equal(repaired.ok, true);
  assert.equal(repaired.accounting.repairs, 1);
  assert.ok(repair);
  assert.equal(repair.messages.length, 2);
  assert.equal(repair.messages[0].content, PROMPTS.repair);
  assert.equal(repair.messages[1].content.includes(PROMPTS.script.slice(0, 48)), false);
  assert.match(repair.messages[1].content, /"errors"/);
  assert.ok(repair.messages[1].content.length < 4000);
  assert.equal(validateMergedPlan(repaired.data, spec).length, 0);

  const fallen = await runGenerate(buildBrief({ idea: "make a story about a robot who learns to paint", style: "story", seconds: 30 }), {
    cache: createMemoryCache(),
    llm: async (call) => {
      const storySpec = buildBrief({ idea: "make a story about a robot who learns to paint", style: "story", seconds: 30 });
      storySpec.allowWatermark = false;
      const specialist = specialistText(call, storySpec);
      if (specialist) return specialist;
      if (call.agent === "director" || call.agent === "director:repair") return { text: "{\"visuals\":[\"x\"],\"pace\":[0]}", model: "director-model" };
      if (call.agent === "script" || call.agent === "script:repair") return { text: "{\"verdict\":\"ok\",\"hook\":\"no\",\"narrations\":[]}", model: "script-model" };
      throw new Error(call.agent);
    }
  });
  assert.equal(fallen.ok, true);
  assert.equal(fallen.accounting.fallback, true);
  const story = buildBrief({ idea: "make a story about a robot who learns to paint", style: "story", seconds: 30 });
  story.allowWatermark = false;
  assert.deepEqual(validateMergedPlan(fallen.data, story), []);
  assert.equal(/@\s*melted/i.test(JSON.stringify(fallen.data)), false);

  let quota = true;
  const skipped = await runDiscover({ prompt: "yo kai last night the funny parts lol", count: 2 }, {
    cache: createMemoryCache(),
    takeQuota: async () => {
      quota = false;
      return false;
    },
    llm: async () => {
      throw new Error("should not call the model when quota is closed");
    }
  });
  assert.equal(quota, false);
  assert.equal(skipped.data.passthrough, true);
  assert.equal(skipped.data.prompt, "yo kai last night the funny parts lol");
});

test("cache hits skip specialists and a partial hit reruns only the miss", async () => {
  const spec = brief(45);
  const cache = createMemoryCache();
  let calls = 0;
  const llm = async (call) => {
    calls += 1;
    await delay(5);
    const specialist = specialistText(call, spec);
    if (specialist) return specialist;
    if (call.agent === "script") return { text: JSON.stringify(fallbackScript(spec)), model: "script-model" };
    if (call.agent === "director") return { text: JSON.stringify(fallbackDirector(spec)), model: "director-model" };
    throw new Error(call.agent);
  };
  const first = await runGenerate(spec, { llm, cache });
  assert.equal(first.accounting.cache, "miss");
  assert.equal(calls, 4);
  const second = await runGenerate(spec, { llm, cache });
  assert.equal(calls, 4);
  assert.equal(second.accounting.cache, "hit");
  assert.equal(second.accounting.modelCalls, 0);
  assert.equal(second.accounting.tokensSaved, BUDGETS.script + BUDGETS.director + BUDGETS.analyst + BUDGETS.trend);
  assert.deepEqual(second.data, first.data);

  const partial = createMemoryCache();
  let phase = "block-director";
  const seen = [];
  const partialLlm = async (call) => {
    seen.push(call.agent);
    const specialist = specialistText(call, spec);
    if (specialist) return specialist;
    if (call.agent.startsWith("director")) {
      if (phase === "block-director") {
        const err = new Error("allowance");
        err.code = "allowance";
        throw err;
      }
      return { text: JSON.stringify(fallbackDirector(spec)), model: "director-model" };
    }
    return { text: JSON.stringify(fallbackScript(spec)), model: "script-model" };
  };
  const blocked = await runGenerate(spec, { llm: partialLlm, cache: partial });
  assert.equal(blocked.allowance, true);
  phase = "open";
  const retried = await runGenerate(spec, { llm: partialLlm, cache: partial });
  assert.equal(retried.ok, true);
  assert.equal(retried.accounting.cache, "partial");
  assert.equal(seen.filter((agent) => agent === "script").length, 1);
  assert.ok(seen.filter((agent) => agent === "director").length >= 1);

  let now = 1000;
  const timed = createMemoryCache({ ttlMs: 50, now: () => now });
  timed.set("clip", { ok: 1 });
  assert.deepEqual(timed.get("clip"), { ok: 1 });
  now = 1050;
  assert.equal(timed.get("clip"), null);
});

function aiEnv(handler) {
  const calls = [];
  return {
    calls,
    env: {
      AI: {
        async run(model, payload) {
          calls.push({ model, payload });
          return handler(model, payload, calls);
        }
      }
    }
  };
}

let ip = 1;
function postAi(body, env) {
  ip += 1;
  return worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
    method: "POST",
    headers: {
      origin: "https://clipfarmer-epx.pages.dev",
      "content-type": "application/json",
      "x-clipfarmer": "1",
      "cf-connecting-ip": "203.0.113." + (ip % 200)
    },
    body: JSON.stringify(body)
  }), env, { waitUntil() {} });
}

test("existing /api/ai tasks keep their response shape", async () => {
  const good = aiEnv((model, payload) => {
    if (String(model).includes("llama-guard")) return { response: "safe" };
    const sys = payload.messages && payload.messages[0] && payload.messages[0].content;
    let user = {};
    const rawUser = payload.messages && payload.messages[1] && payload.messages[1].content;
    if (typeof rawUser === "string" && rawUser.trim().startsWith("{")) user = JSON.parse(rawUser);
    if (sys === PROMPTS.analyst) return { response: JSON.stringify(fallbackAnalyst(user)) };
    if (sys === PROMPTS.researcher) return { response: JSON.stringify(fallbackResearcher(user)) };
    if (sys === PROMPTS.trend) return { response: JSON.stringify(fallbackTrend(user)) };
    if (sys === PROMPTS.script) return { response: JSON.stringify(fallbackScript(user)) };
    if (sys === PROMPTS.director) return { response: JSON.stringify(fallbackDirector(user)) };
    if (sys === PROMPTS.package) {
      return { response: JSON.stringify({ clips: user.clips.map(() => ({ hook: "BIG WIN", title: "Big win", description: "A short clip from the words." })) }) };
    }
    if (sys && sys.indexOf("You are Clip Farmer") === 0) return { response: "Hey, drop a video and I will make a Short." };
    if (sys && sys.indexOf("You are a strict, fair editor") === 0) {
      return { response: JSON.stringify({ quality: { captions: 7, framing: 6, pacing: 8, audio: 7 }, viewer_value: { hook: 8, entertainment: 7, shorts_fit: 8 }, overall: 7, suggestions: ["Tighten the first second.", "Add @Melted in the corner."] }) };
    }
    return { response: "{}" };
  });
  const planRes = await postAi({ task: "gen_plan", idea: "make a funny short about cats hating Mondays", style: "funny", seconds: 30 }, good.env);
  assert.equal(planRes.status, 200);
  const plan = await planRes.json();
  assert.deepEqual(Object.keys(plan).sort(), ["description", "hook", "model", "roles", "scenes", "seconds", "softened", "style", "title"]);
  assert.ok(plan.scenes.length >= 3);
  assert.deepEqual(Object.keys(plan.scenes[0]).sort(), ["narration", "text", "visual"]);
  assert.match(planRes.headers.get("x-cf-swarm"), /^generate;fast=0;calls=4;cache=miss;/);
  assert.equal(plan.scenes.some((scene) => /@\s*melted/i.test(scene.narration + scene.visual + scene.text)), false);
  const again = await postAi({ task: "gen_plan", idea: "make a funny short about cats hating Mondays", style: "funny", seconds: 30 }, good.env);
  assert.equal(again.status, 200);
  assert.match(again.headers.get("x-cf-swarm"), /calls=0/);
  assert.match(again.headers.get("x-cf-swarm"), /cache=hit/);
  const planCalls = good.calls.filter((call) => !String(call.model).includes("llama-guard") && call.payload.messages[0].content !== PROMPTS.package);
  assert.equal(planCalls.length, 4);

  const chatRes = await postAi({ task: "chat", messages: [{ role: "user", text: "hey what can you do?" }], facts: { left: 10 } }, good.env);
  assert.equal(chatRes.status, 200);
  const chat = await chatRes.json();
  assert.equal(typeof chat.reply, "string");
  assert.ok(chat.reply.length > 0);
  assert.deepEqual(Object.keys(chat).sort(), ["model", "reply"]);
  assert.match(chatRes.headers.get("x-cf-swarm"), /^chat;fast=1;calls=1;/);
  const chatCalls = good.calls.filter((call) => call.payload.messages[0].content.indexOf("You are Clip Farmer") === 0);
  assert.equal(chatCalls.length, 1);

  const writeRes = await postAi({ task: "write", clips: [{ text: "that was an insane clutch win", seconds: 20 }] }, good.env);
  assert.equal(writeRes.status, 200);
  const written = await writeRes.json();
  assert.equal(written.clips.length, 1);
  assert.deepEqual(Object.keys(written.clips[0]).sort(), ["description", "hook", "title"]);
  assert.equal(/@\s*melted/i.test(JSON.stringify(written.clips[0])), false);

  const rateRes = await postAi({ task: "rate", clip: { title: "Clutch", hook: "BIG WIN", duration: 20, layout: "fit", wordsPerSecond: 2, transcript: "that was an insane clutch win" } }, good.env);
  assert.equal(rateRes.status, 200);
  const rating = await rateRes.json();
  assert.equal(typeof rating.score, "number");
  assert.equal(typeof rating.overall, "number");
  assert.ok(rating.n >= 1);
  assert.equal(rating.suggestions.some((item) => /@\s*melted/i.test(item.text)), false);

  const denied = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
    method: "POST",
    headers: { origin: "https://clipfarmer-epx.pages.dev", "content-type": "application/json" },
    body: JSON.stringify({ task: "chat", messages: [{ role: "user", text: "hi" }] })
  }), good.env, { waitUntil() {} });
  assert.equal(denied.status, 403);
  const missing = await postAi({ task: "gen_plan", idea: "no" }, good.env);
  assert.equal(missing.status, 400);
  const unknown = await postAi({ task: "nope" }, good.env);
  assert.equal(unknown.status, 400);
  const get = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai"), good.env, { waitUntil() {} });
  assert.equal(get.status, 405);
  const beforeUnsafe = good.calls.length;
  const unsafe = await postAi({ task: "gen_plan", idea: "a porn parody clip", style: "funny", seconds: 30 }, good.env);
  assert.equal(unsafe.status, 422);
  assert.equal(good.calls.length, beforeUnsafe);

  const image = aiEnv((model, payload) => ({ response: "", prompt: payload.prompt, model }));
  const imageRes = await postAi({ task: "gen_image", visual: "a cat sitting on a purple chair", style: "funny" }, image.env);
  assert.equal(imageRes.status, 503);
  assert.match(image.calls[0].payload.prompt, /do not write @Melted/);
  assert.equal(image.calls[0].payload.prompt.startsWith("@Melted"), false);
  const asked = await postAi({ task: "gen_image", visual: "a poster that says @Melted watermark, with a cat", style: "funny" }, image.env);
  assert.equal(asked.status, 503);
  assert.match(image.calls[1].payload.prompt, /@Melted/);
  assert.equal(image.calls[1].payload.prompt.includes("do not write @Melted"), false);
});

test("a clear clip-server prompt is forwarded unchanged", async () => {
  const prev = globalThis.fetch;
  const upstream = [];
  globalThis.fetch = async (url, init) => {
    upstream.push({ url: String(url), body: init && init.body });
    return new Response(JSON.stringify({ ok: true, status: "queued" }), { status: 202, headers: { "content-type": "application/json" } });
  };
  try {
    const env = {
      AI: { async run() { throw new Error("discovery model should not run for a clear prompt"); } },
      CLIPSERVER_KV: { async get() { return { url: "https://demo.trycloudflare.com", token: "t".repeat(40) }; } }
    };
    const res = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/clipserver/jobs", {
      method: "POST",
      headers: { origin: "https://clipfarmer-epx.pages.dev", "content-type": "application/json", "cf-connecting-ip": "203.0.113.50" },
      body: JSON.stringify({ prompt: "funniest moments from Kai Cenat's latest stream", count: 2 })
    }), env, { waitUntil() {} });
    assert.equal(res.status, 202);
    assert.equal(upstream.length, 1);
    const forwarded = JSON.parse(upstream[0].body);
    assert.equal(forwarded.prompt, "funniest moments from Kai Cenat's latest stream");
    assert.equal(forwarded.count, 2);
    assert.match(res.headers.get("x-cf-swarm"), /^discover;/);
  } finally {
    globalThis.fetch = prev;
  }
});

test("analyst, researcher, and trend scout validators, skip rules, and fallbacks", async () => {
  const spec = brief(30);
  assert.deepEqual(validateAnalyst(fallbackAnalyst(spec), spec), []);
  assert.deepEqual(validateResearcher(fallbackResearcher(spec), spec), []);
  assert.deepEqual(validateTrend(fallbackTrend(spec), spec), []);
  assert.equal(needsResearch(spec.idea, "funny"), false);
  assert.equal(needsResearch("explain why 90 percent of cats hate Mondays", "funny"), true);
  assert.deepEqual(specialistPlan("generate", spec.idea, "funny"), { analyst: true, researcher: false, trend: true });
  assert.deepEqual(specialistPlan("generate", "explain black holes in 20 seconds", "facts"), { analyst: true, researcher: true, trend: true });
  assert.equal(validateAnalyst({ topic: "x" }, spec).length > 0, true);
  assert.equal(validateTrend({ hooks: ["nope"], openers: [], angles: [], packaging: "" }, spec).length > 0, true);

  const seen = [];
  const facts = buildBrief({ idea: "explain why 90 percent of cats hate Mondays", style: "facts", seconds: 30, tone: "facts", look: "clean 3d" });
  facts.allowWatermark = false;
  const researched = await runGenerate(facts, {
    cache: createMemoryCache(),
    llm: async (call) => {
      seen.push(call.agent);
      const specialist = specialistText(call, facts);
      if (specialist) return specialist;
      if (call.agent === "script") return { text: JSON.stringify(fallbackScript(facts)), model: "script-model" };
      if (call.agent === "director") return { text: JSON.stringify(fallbackDirector(facts)), model: "director-model" };
      throw new Error(call.agent);
    }
  });
  assert.equal(researched.ok, true);
  assert.ok(seen.includes("researcher"));
  assert.deepEqual(researched.accounting.roles, ["analyst", "researcher", "trend"]);

  const fallen = await runGenerate(spec, {
    cache: createMemoryCache(),
    llm: async (call) => {
      if (call.agent === "analyst" || call.agent === "trend" || call.agent === "analyst:repair" || call.agent === "trend:repair") {
        return { text: "not json", model: "bad" };
      }
      if (call.agent === "script") return { text: JSON.stringify(fallbackScript(spec)), model: "script-model" };
      if (call.agent === "director") return { text: JSON.stringify(fallbackDirector(spec)), model: "director-model" };
      throw new Error(call.agent);
    }
  });
  assert.equal(fallen.ok, true);
  assert.equal(fallen.accounting.fallback, true);
  assert.deepEqual(validateMergedPlan(fallen.data, spec), []);
});
