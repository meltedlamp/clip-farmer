import assert from "node:assert/strict";
import test from "node:test";
import {
  emptyMemory,
  learnFromRefFeedback,
  learnFromRefs,
  learnFromText,
  memoryPrompt
} from "../clip-memory.js";
import {
  buildSearchQueries,
  extractSubjects,
  findReferences,
  lockActionScenes,
  needsReferences
} from "../clip-refs.js";
import { ltxPayload, parseGradioVideo, shotPrompt } from "../clip-video.js";
import worker from "../_worker.js";

test("memory ignores shorter-or-longer questions and clips niche tails", () => {
  let memory = emptyMemory();
  memory = learnFromText(memory, "do I prefer shorter or longer clips?");
  assert.equal(memory.prefs.clipLength, null);
  assert.equal(memory.rules.some((item) => /shorter|longer/i.test(item.text)), false);
  memory = learnFromText(memory, "I play Minecraft and I like shorter clips");
  const niche = memory.facts.find((item) => item.kind === "niche");
  assert.ok(niche);
  assert.equal(/like shorter/i.test(niche.text), false);
  assert.match(niche.text, /Minecraft/i);
  assert.equal(memory.prefs.clipLength, "short");
});

test("reference memory stores characters, queries, and feedback", () => {
  let memory = emptyMemory();
  memory = learnFromRefs(memory, {
    subjects: ["Loki", "Doctor Doom"],
    styles: ["comic panels"],
    queries: ["Loki Marvel character design"],
    notes: ["Loki wears green and gold"]
  });
  assert.match(memoryPrompt(memory), /Loki/);
  assert.match(memoryPrompt(memory), /character design/);
  memory = learnFromRefFeedback(memory, { title: "Loki", query: "Loki Marvel character design" }, "up");
  assert.equal(memory.rules.some((item) => /Helpful reference: Loki/.test(item.text)), true);
  const again = buildSearchQueries("another Loki fight", memory);
  assert.ok(again.queries.some((query) => /Loki/i.test(query)));
});

test("character prompts trigger reference search and reuse learned queries", async () => {
  assert.equal(needsReferences("a funny short about cats hating Mondays"), false);
  assert.equal(needsReferences("Loki fighting Doctor Doom, Marvel comics panels"), true);
  assert.deepEqual(extractSubjects("Loki fighting Doctor Doom").slice(0, 2), ["Loki", "Doctor Doom"]);
  const fightIdea = "Loki, the God of Mischief and God of Stories from Marvel comics (green and gold, horned crown) fights Doctor Doom from Marvel comics (silver metal mask and armor, green hooded cloak).";
  assert.deepEqual(extractSubjects(fightIdea).slice(0, 2), ["Loki", "Doctor Doom"]);
  assert.equal(extractSubjects(fightIdea).includes("Mischief"), false);
  const locked = lockActionScenes(fightIdea, [{ visual: "two heroes standing", text: "LOOK", narration: "They wait." }], "");
  assert.match(locked[0].visual, /silver metal mask/i);
  assert.match(locked[0].visual, /horned crown|green and gold/i);
  assert.match(locked[0].visual, /clash|blast|dodge|impact/i);
  assert.equal(locked[0].text, "");
  const fetchImpl = async (url) => {
    const href = String(url);
    if (href.includes("list=search") && href.includes("wikipedia.org")) {
      const title = href.includes("Doom") ? "Doctor Doom" : "Loki (Marvel Comics)";
      return { ok: true, json: async () => ({ query: { search: [{ title }] } }) };
    }
    if (href.includes("/page/summary/")) {
      const doom = href.includes("Doom");
      return {
        ok: true,
        json: async () => ({
          title: doom ? "Doctor Doom" : "Loki (Marvel Comics)",
          extract: doom ? "Doctor Doom is a Marvel Comics supervillain in armor and a green cloak." : "Loki is a Marvel Comics trickster who wears green and gold.",
          thumbnail: { source: "https://upload.wikimedia.org/wikipedia/en/example.jpg" },
          content_urls: { desktop: { page: "https://en.wikipedia.org/wiki/Loki" } }
        })
      };
    }
    return { ok: false, json: async () => ({}) };
  };
  const found = await findReferences("Loki fighting Doctor Doom, comic designs", emptyMemory(), { fetch: fetchImpl });
  assert.equal(found.needed, true);
  assert.ok(found.refs.length >= 1);
  assert.match(found.guidance, /Loki|Doom|green/i);
});

test("worker returns references without an AI binding and falls back when search fails", async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async (url) => {
    const href = String(url);
    if (href.includes("list=search")) {
      return new Response(JSON.stringify({ query: { search: [{ title: "Loki (Marvel Comics)" }] } }), { headers: { "content-type": "application/json" } });
    }
    if (href.includes("/page/summary/")) {
      return new Response(JSON.stringify({
        title: "Loki (Marvel Comics)",
        extract: "Loki is a Marvel Comics character in green and gold.",
        content_urls: { desktop: { page: "https://en.wikipedia.org/wiki/Loki_(Marvel_Comics)" } }
      }), { headers: { "content-type": "application/json" } });
    }
    return new Response("no", { status: 404 });
  };
  try {
    const env = { ASSETS: { fetch() { return new Response("missing", { status: 404 }); } } };
    const res = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
      method: "POST",
      headers: { origin: "https://clipfarmer-epx.pages.dev", "content-type": "application/json", "x-clipfarmer": "1", "cf-connecting-ip": "203.0.113.90" },
      body: JSON.stringify({ task: "gen_refs", idea: "Loki fighting Doctor Doom, Marvel comic panels" })
    }), env, { waitUntil() {} });
    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.needed, true);
    assert.ok(body.refs.length >= 1);
    globalThis.fetch = async () => { throw new Error("offline"); };
    const failed = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
      method: "POST",
      headers: { origin: "https://clipfarmer-epx.pages.dev", "content-type": "application/json", "x-clipfarmer": "1", "cf-connecting-ip": "203.0.113.91" },
      body: JSON.stringify({ task: "gen_refs", idea: "Loki fighting Doctor Doom" })
    }), env, { waitUntil() {} });
    assert.equal(failed.status, 200);
    const miss = await failed.json();
    assert.equal(miss.fallback, true);
  } finally {
    globalThis.fetch = original;
  }
});

test("video shot helpers stay portrait and parse a Gradio result", () => {
  const payload = ltxPayload(shotPrompt({ visual: "Loki in green and gold facing Doctor Doom" }, "comic panels", true), "", 2);
  assert.equal(payload.path, "/text_to_video");
  assert.equal(payload.data[5] < payload.data[4], true);
  assert.match(payload.data[0], /no blood|cinematic|comic/i);
  const url = parseGradioVideo([{ video: { url: "https://example.test/shot.mp4" } }, 1]);
  assert.equal(url, "https://example.test/shot.mp4");
});

test("gen_video falls back when the free space is unavailable", async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async () => new Response("nope", { status: 503 });
  try {
    const res = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
      method: "POST",
      headers: { origin: "https://clipfarmer-epx.pages.dev", "content-type": "application/json", "x-clipfarmer": "1", "cf-connecting-ip": "203.0.113.92" },
      body: JSON.stringify({ task: "gen_video", visual: "stylized Loki facing Doctor Doom, comic action" })
    }), { ASSETS: { fetch() { return new Response("missing", { status: 404 }); } } }, { waitUntil() {} });
    assert.equal(res.status, 503);
    const body = await res.json();
    assert.equal(body.fallback, true);
  } finally {
    globalThis.fetch = original;
  }
});
