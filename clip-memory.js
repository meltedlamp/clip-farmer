/* Creator memory for Clip Farmer. Learns preferences from chat, clip edits,
   and thumbs feedback. Stored in this browser; optional server sync is separate. */

const KEY = "cf-memory-v1";
const MAX_FACTS = 24;
const MAX_RULES = 16;

const GAME_RE = /\b(fortnite|valorant|minecraft|warzone|gta|league|apex|roblox|cod|fifa|nba|rocket league|overwatch)\b/i;
const NICHE_RE = /\b(i (?:stream|play|make|post)|my (?:niche|channel|game|content)|i'?m a)\s+([^.,!?]{3,40})/i;

export function emptyMemory() {
  return {
    version: 1,
    facts: [],
    rules: [],
    prefs: {
      clipLength: null,
      layout: null,
      captionStyle: "neon",
      tone: null,
      count: null
    },
    updatedAt: null
  };
}

export function loadMemory(store) {
  const raw = store || (typeof localStorage !== "undefined" ? localStorage : null);
  if (!raw) return emptyMemory();
  try {
    const parsed = JSON.parse(raw.getItem(KEY) || "null");
    if (!parsed || parsed.version !== 1) return emptyMemory();
    return Object.assign(emptyMemory(), parsed, { prefs: Object.assign(emptyMemory().prefs, parsed.prefs || {}) });
  } catch (error) {
    return emptyMemory();
  }
}

export function saveMemory(memory, store) {
  const raw = store || (typeof localStorage !== "undefined" ? localStorage : null);
  const next = Object.assign(emptyMemory(), memory || {}, { updatedAt: new Date().toISOString() });
  if (raw) {
    try { raw.setItem(KEY, JSON.stringify(next)); } catch (error) { /* quota */ }
  }
  return next;
}

function upsertFact(memory, kind, text, source) {
  const clean = String(text || "").replace(/\s+/g, " ").trim().slice(0, 80);
  if (clean.length < 3) return memory;
  const facts = (memory.facts || []).filter((item) => !(item.kind === kind && item.text.toLowerCase() === clean.toLowerCase()));
  facts.unshift({ id: kind + ":" + clean.toLowerCase(), kind, text: clean, source: source || "chat", at: new Date().toISOString() });
  memory.facts = facts.slice(0, MAX_FACTS);
  return memory;
}

function upsertRule(memory, text, source) {
  const clean = String(text || "").replace(/\s+/g, " ").trim().slice(0, 100);
  if (clean.length < 4) return memory;
  const rules = (memory.rules || []).filter((item) => item.text.toLowerCase() !== clean.toLowerCase());
  rules.unshift({ id: "rule:" + clean.toLowerCase(), text: clean, source: source || "feedback", at: new Date().toISOString() });
  memory.rules = rules.slice(0, MAX_RULES);
  return memory;
}

export function learnFromText(memory, text, source) {
  const next = Object.assign(emptyMemory(), memory || {}, { prefs: Object.assign(emptyMemory().prefs, (memory && memory.prefs) || {}) });
  const t = String(text || "");
  const lower = t.toLowerCase();
  const game = t.match(GAME_RE);
  if (game) upsertFact(next, "game", game[1], source);
  const niche = t.match(NICHE_RE);
  if (niche) upsertFact(next, "niche", niche[2], source);
  const count = lower.match(/\b(\d+)\s+clips?\b/);
  if (count) next.prefs.count = Math.max(1, Math.min(5, Number(count[1])));
  if (/\b(shorter|short clips?|under 20|15\s*s)\b/.test(lower)) {
    next.prefs.clipLength = "short";
    upsertRule(next, "Prefer shorter clips", source);
  }
  if (/\b(longer|long clips?|45\s*s|full moment)\b/.test(lower)) {
    next.prefs.clipLength = "long";
    upsertRule(next, "Prefer longer clips", source);
  }
  if (/\b(less hype|calmer|cleaner captions?|minimal)\b/.test(lower)) {
    next.prefs.captionStyle = "clean";
    next.prefs.tone = "calm";
    upsertRule(next, "Keep captions clean and less hype", source);
  }
  if (/\b(more hype| louder|bounce|hype captions?)\b/.test(lower)) {
    next.prefs.captionStyle = "hype";
    next.prefs.tone = "hype";
    upsertRule(next, "Use hype captions", source);
  }
  if (/\b(hormozi|bold highlight)\b/.test(lower)) next.prefs.captionStyle = "hormozi";
  if (/\b(neon|purple captions?)\b/.test(lower)) next.prefs.captionStyle = "neon";
  if (/\b(more facecam|split|facecam)\b/.test(lower)) {
    next.prefs.layout = "split";
    upsertRule(next, "Prefer a facecam split when a cam is visible", source);
  }
  if (/\b(fill|crop in|follow (?:the )?face)\b/.test(lower)) next.prefs.layout = "fill";
  if (/\b(fit|blurred|keep the whole|full picture)\b/.test(lower)) next.prefs.layout = "fit";
  if (/\b(funny|jokes?)\b/.test(lower)) next.prefs.tone = next.prefs.tone || "funny";
  return next;
}

export function learnFromClip(memory, clip, source) {
  const next = Object.assign(emptyMemory(), memory || {}, { prefs: Object.assign(emptyMemory().prefs, (memory && memory.prefs) || {}) });
  if (clip && clip.layout) next.prefs.layout = clip.layout;
  if (clip && clip.captionStyle) next.prefs.captionStyle = clip.captionStyle;
  if (clip && clip.duration) {
    if (clip.duration < 22) next.prefs.clipLength = "short";
    else if (clip.duration > 38) next.prefs.clipLength = "long";
  }
  if (clip && clip.feedback === "up") upsertRule(next, "Liked: " + String(clip.title || "this clip").slice(0, 40), source || "thumbs");
  if (clip && clip.feedback === "down") upsertRule(next, "Avoid clips like: " + String(clip.title || "this one").slice(0, 40), source || "thumbs");
  if (clip && clip.note) learnFromText(next, clip.note, source || "correction");
  return next;
}

export function forgetItem(memory, id) {
  const next = Object.assign(emptyMemory(), memory || {}, { prefs: Object.assign(emptyMemory().prefs, (memory && memory.prefs) || {}) });
  next.facts = (next.facts || []).filter((item) => item.id !== id);
  next.rules = (next.rules || []).filter((item) => item.id !== id);
  return next;
}

export function clearMemory() {
  return emptyMemory();
}

export function memoryPrompt(memory) {
  const m = memory || emptyMemory();
  const bits = [];
  (m.facts || []).slice(0, 8).forEach((item) => bits.push(item.kind + ": " + item.text));
  if (m.prefs.clipLength) bits.push("preferred clip length: " + m.prefs.clipLength);
  if (m.prefs.layout) bits.push("preferred layout: " + m.prefs.layout);
  if (m.prefs.captionStyle) bits.push("preferred captions: " + m.prefs.captionStyle);
  if (m.prefs.tone) bits.push("tone: " + m.prefs.tone);
  if (m.prefs.count) bits.push("usual clip count: " + m.prefs.count);
  (m.rules || []).slice(0, 6).forEach((item) => bits.push("rule: " + item.text));
  return bits.join("; ").slice(0, 700);
}

export function applyPrefsToJob(memory, fallback) {
  const prefs = (memory && memory.prefs) || {};
  return {
    count: prefs.count || (fallback && fallback.count) || 1,
    layout: prefs.layout || (fallback && fallback.layout) || "fit",
    captionStyle: prefs.captionStyle || (fallback && fallback.captionStyle) || "neon",
    clipLength: prefs.clipLength || null
  };
}

const api = {
  KEY, emptyMemory, loadMemory, saveMemory, learnFromText, learnFromClip,
  forgetItem, clearMemory, memoryPrompt, applyPrefsToJob
};

if (typeof window !== "undefined") window.ClipMemory = api;
export default api;
