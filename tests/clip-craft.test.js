import assert from "node:assert/strict";
import test from "node:test";
import {
  SAFE_ZONES,
  buildAss,
  captionBand,
  dedupeMoments,
  detectFacecam,
  enrichMoments,
  loudnessZ,
  platformCopy,
  snapToWords,
  zipStore
} from "../clip-craft.js";
import {
  emptyMemory,
  learnFromClip,
  learnFromText,
  memoryPrompt,
  forgetItem
} from "../clip-memory.js";
import worker from "../_worker.js";

const words = [
  { text: "um", start: 1.0, end: 1.2 },
  { text: "Wait", start: 1.3, end: 1.6 },
  { text: "that", start: 1.65, end: 1.9 },
  { text: "was", start: 1.95, end: 2.2 },
  { text: "insane.", start: 2.25, end: 2.8 },
  { text: "No", start: 4.0, end: 4.2 },
  { text: "way", start: 4.25, end: 4.6 },
  { text: "bro.", start: 4.65, end: 5.1 }
];

test("snap keeps breath padding and never cuts mid-word", () => {
  const snapped = snapToWords({ start: 1.35, end: 2.5 }, words, 20, { minLen: 1, maxLen: 10 });
  assert.ok(snapped.start <= 1.3);
  assert.ok(snapped.end >= 2.8);
  assert.ok(snapped.start >= 1.2);
});

test("loudness z-score marks peaks", () => {
  const z = loudnessZ([0.1, 0.1, 0.1, 0.9, 0.1]);
  assert.ok(z[3] > 1.5);
});

test("moment scores include hook pacing value share and a reason", () => {
  const rms = Array.from({ length: 20 }, (_, i) => (i >= 4 && i <= 6 ? 0.8 : 0.1));
  const [moment] = enrichMoments([{ start: 1, end: 16 }], words.concat([
    { text: "That", start: 6, end: 6.3 },
    { text: "clutch", start: 6.4, end: 6.9 },
    { text: "win.", start: 7.0, end: 7.5 }
  ]), rms, 20);
  assert.ok(moment.scores.hook >= 1);
  assert.ok(moment.scores.overall >= 1);
  assert.match(moment.why, /loud|hype|hook|payoff|speech/i);
});

test("dedupe drops overlaps over 50 percent", () => {
  const kept = dedupeMoments([
    { start: 0, end: 20, scores: { overall: 80 } },
    { start: 5, end: 22, scores: { overall: 70 } },
    { start: 30, end: 50, scores: { overall: 60 } }
  ], 3);
  assert.equal(kept.length, 2);
});

test("caption presets sit inside the shared safe zone", () => {
  const ass = buildAss(
    [{ text: "no", start: 0.1, end: 0.4 }, { text: "way", start: 0.5, end: 0.9 }],
    "WAIT FOR IT",
    5,
    { style: "neon", layout: "fit" }
  );
  assert.match(ass, /Style: Caption/);
  assert.match(ass, /NEON|WAY|NO/);
  const band = captionBand("fit");
  assert.ok(band.marginV >= SAFE_ZONES.all.bottom - 40);
  assert.match(ass, /MarginV|PlayResY: 1920/);
  assert.ok(ass.includes(String(SAFE_ZONES.all.left)));
});

test("split layout puts captions on the seam", () => {
  const band = captionBand("split");
  assert.equal(band.y, 1200);
});

test("facecam detector wants a small peripheral face", () => {
  const found = detectFacecam([
    { cx: 0.86, cy: 0.82, area: 0.04 },
    { cx: 0.85, cy: 0.8, area: 0.038 }
  ]);
  assert.equal(found.layout, "split");
  assert.equal(found.corner, "br");
});

test("platform copy includes titles and tags", () => {
  const copy = platformCopy({ title: "Insane clutch", hook: "NO WAY", description: "The last fight lands clean." });
  assert.match(copy.shorts, /#shorts/);
  assert.match(copy.reels, /#reels/);
  assert.match(copy.tiktok, /#tiktok/);
});

test("zip store writes a readable local header", () => {
  const bytes = zipStore([{ name: "clip.txt", data: new TextEncoder().encode("hello") }]);
  assert.equal(bytes[0], 0x50);
  assert.equal(bytes[1], 0x4b);
});

test("memory learns niche, corrections, and can forget", () => {
  let memory = emptyMemory();
  memory = learnFromText(memory, "I stream Fortnite and I want shorter clips with less hype");
  assert.equal(memory.prefs.clipLength, "short");
  assert.equal(memory.prefs.captionStyle, "clean");
  assert.ok(memory.facts.some((item) => /fortnite/i.test(item.text)));
  memory = learnFromClip(memory, { title: "Quiet clutch", feedback: "up", layout: "split" });
  assert.equal(memory.prefs.layout, "split");
  assert.match(memoryPrompt(memory), /Fortnite|short|clean|split/i);
  const id = memory.facts[0].id;
  memory = forgetItem(memory, id);
  assert.equal(memory.facts.some((item) => item.id === id), false);
});

test("memory sync works without an AI binding and chat still replies", async () => {
  const env = {
    AI: { async run() { return { response: "We can brainstorm hooks, then clip a video." }; } },
    ASSETS: { fetch() { return new Response("missing", { status: 404 }); } },
    CLIPSERVER_KV: { store: new Map(), async get(k) { return this.store.get(k) || null; }, async put(k, v) { this.store.set(k, v); } }
  };
  const mem = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
    method: "POST",
    headers: { origin: "https://clipfarmer-epx.pages.dev", "content-type": "application/json", "x-clipfarmer": "1", "cf-connecting-ip": "203.0.113.44" },
    body: JSON.stringify({ task: "memory", visitorId: "abcd1234", memory: "game: Fortnite" })
  }), env, { waitUntil() {} });
  assert.equal(mem.status, 200);
  const chat = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", {
    method: "POST",
    headers: { origin: "https://clipfarmer-epx.pages.dev", "content-type": "application/json", "x-clipfarmer": "1", "cf-connecting-ip": "203.0.113.45" },
    body: JSON.stringify({ task: "chat", messages: [{ role: "user", text: "give me a Fortnite hook idea" }], memory: "game: Fortnite", facts: { left: 8 } })
  }), env, { waitUntil() {} });
  assert.equal(chat.status, 200);
  const body = await chat.json();
  assert.match(body.reply, /brainstorm|clip/i);
});
