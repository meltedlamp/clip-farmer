/* Creator memory for Clip Farmer. Learns preferences from chat, clip edits,
   thumbs feedback, and reference lookups. Stored in this browser; optional
   server sync is separate. */

const KEY = "cf-memory-v1";
const MAX_FACTS = 36;
const MAX_RULES = 20;

const GAME_RE = /\b(fortnite|valorant|minecraft|warzone|gta|league|apex|roblox|cod|fifa|nba|rocket league|overwatch)\b/i;
const NICHE_RE = /\b(i (?:stream|play|make|post)|my (?:niche|channel|game|content)|i'?m a)\s+([^.,!?]{3,40})/i;
const NICHE_STOP_RE = /\s+(?:and i|but i|and then|i like|i want|i prefer|with|who|that)\b.*$/i;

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
    refs: {
      subjects: [],
      styles: [],
      queries: [],
      notes: []
    },
    updatedAt: null
  };
}

function asList(value, max) {
  return (Array.isArray(value) ? value : []).map((item) => String(item || "").replace(/\s+/g, " ").trim()).filter((item) => item.length >= 2).slice(0, max);
}

function mergeMemory(memory) {
  const base = emptyMemory();
  const src = memory || {};
  return Object.assign(base, src, {
    prefs: Object.assign(base.prefs, src.prefs || {}),
    refs: {
      subjects: asList(src.refs && src.refs.subjects, 12),
      styles: asList(src.refs && src.refs.styles, 8),
      queries: asList(src.refs && src.refs.queries, 12),
      notes: asList(src.refs && src.refs.notes, 12)
    }
  });
}

export function loadMemory(store) {
  const raw = store || (typeof localStorage !== "undefined" ? localStorage : null);
  if (!raw) return emptyMemory();
  try {
    const parsed = JSON.parse(raw.getItem(KEY) || "null");
    if (!parsed || parsed.version !== 1) return emptyMemory();
    return mergeMemory(parsed);
  } catch (error) {
    return emptyMemory();
  }
}

export function saveMemory(memory, store) {
  const raw = store || (typeof localStorage !== "undefined" ? localStorage : null);
  const next = mergeMemory(memory);
  next.updatedAt = new Date().toISOString();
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

function pushUnique(list, value, max) {
  const clean = String(value || "").replace(/\s+/g, " ").trim().slice(0, 80);
  if (clean.length < 2) return list;
  const next = [clean].concat((list || []).filter((item) => item.toLowerCase() !== clean.toLowerCase()));
  return next.slice(0, max);
}

function clipNiche(raw) {
  return String(raw || "").replace(NICHE_STOP_RE, "").replace(/\s+/g, " ").trim();
}

function lengthPreference(lower) {
  const shorter = /\b(shorter|short clips?|under 20|15\s*s)\b/.test(lower);
  const longer = /\b(longer|long clips?|45\s*s|full moment)\b/.test(lower);
  const asking = /\?/.test(lower) || (/\b(do i|should i|which|or)\b/.test(lower) && shorter && longer);
  if (asking || (shorter && longer)) return null;
  if (shorter) return "short";
  if (longer) return "long";
  return null;
}

export function learnFromText(memory, text, source) {
  const next = mergeMemory(memory);
  const t = String(text || "");
  const lower = t.toLowerCase();
  const game = t.match(GAME_RE);
  if (game) upsertFact(next, "game", game[1], source);
  const niche = t.match(NICHE_RE);
  if (niche) {
    const clipped = clipNiche(niche[2]);
    if (clipped.length >= 3) upsertFact(next, "niche", clipped, source);
  }
  const count = lower.match(/\b(\d+)\s+clips?\b/);
  if (count) next.prefs.count = Math.max(1, Math.min(5, Number(count[1])));
  const length = lengthPreference(lower);
  if (length === "short") {
    next.prefs.clipLength = "short";
    upsertRule(next, "Prefer shorter clips", source);
  } else if (length === "long") {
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
  const next = mergeMemory(memory);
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

export function learnFromRefs(memory, found, source) {
  const next = mergeMemory(memory);
  const pack = found || {};
  (pack.subjects || []).forEach((name) => {
    next.refs.subjects = pushUnique(next.refs.subjects, name, 12);
    upsertFact(next, "character", name, source || "refs");
  });
  (pack.styles || []).forEach((style) => {
    next.refs.styles = pushUnique(next.refs.styles, style, 8);
    upsertFact(next, "style", style, source || "refs");
  });
  (pack.queries || []).forEach((query) => {
    next.refs.queries = pushUnique(next.refs.queries, query, 12);
    upsertFact(next, "query", query, source || "refs");
  });
  (pack.notes || []).forEach((note) => {
    next.refs.notes = pushUnique(next.refs.notes, note, 12);
  });
  if ((pack.subjects || []).length) {
    upsertRule(next, "Look up public references for " + pack.subjects.slice(0, 3).join(", "), source || "refs");
  }
  return next;
}

export function learnFromRefFeedback(memory, item, vote, source) {
  const next = mergeMemory(memory);
  const title = String((item && (item.title || item.query || item.note)) || "this reference").slice(0, 40);
  if (vote === "up") {
    upsertRule(next, "Helpful reference: " + title, source || "thumbs");
    if (item && item.query) next.refs.queries = pushUnique(next.refs.queries, item.query, 12);
    if (item && item.note) next.refs.notes = pushUnique(next.refs.notes, item.note, 12);
  } else if (vote === "down") {
    upsertRule(next, "Skip reference: " + title, source || "thumbs");
    if (item && item.title) {
      next.refs.notes = (next.refs.notes || []).filter((note) => note.toLowerCase().indexOf(String(item.title).toLowerCase()) < 0);
    }
  }
  return next;
}

export function forgetItem(memory, id) {
  const next = mergeMemory(memory);
  const gone = (next.facts || []).find((item) => item.id === id) || (next.rules || []).find((item) => item.id === id);
  next.facts = (next.facts || []).filter((item) => item.id !== id);
  next.rules = (next.rules || []).filter((item) => item.id !== id);
  if (gone && gone.text) {
    const needle = gone.text.toLowerCase();
    next.refs.subjects = next.refs.subjects.filter((item) => item.toLowerCase() !== needle);
    next.refs.styles = next.refs.styles.filter((item) => item.toLowerCase() !== needle);
    next.refs.queries = next.refs.queries.filter((item) => item.toLowerCase() !== needle);
    next.refs.notes = next.refs.notes.filter((item) => item.toLowerCase().indexOf(needle) < 0);
  }
  return next;
}

export function clearMemory() {
  return emptyMemory();
}

export function memoryPrompt(memory) {
  const m = mergeMemory(memory);
  const bits = [];
  (m.facts || []).slice(0, 10).forEach((item) => bits.push(item.kind + ": " + item.text));
  if (m.prefs.clipLength) bits.push("preferred clip length: " + m.prefs.clipLength);
  if (m.prefs.layout) bits.push("preferred layout: " + m.prefs.layout);
  if (m.prefs.captionStyle) bits.push("preferred captions: " + m.prefs.captionStyle);
  if (m.prefs.tone) bits.push("tone: " + m.prefs.tone);
  if (m.prefs.count) bits.push("usual clip count: " + m.prefs.count);
  if (m.refs.subjects.length) bits.push("known characters: " + m.refs.subjects.slice(0, 6).join(", "));
  if (m.refs.styles.length) bits.push("reference styles: " + m.refs.styles.slice(0, 4).join(", "));
  if (m.refs.queries.length) bits.push("good search queries: " + m.refs.queries.slice(0, 4).join(" | "));
  if (m.refs.notes.length) bits.push("reference notes: " + m.refs.notes.slice(0, 4).join(" | "));
  (m.rules || []).slice(0, 8).forEach((item) => bits.push("rule: " + item.text));
  return bits.join("; ").slice(0, 1100);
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
  learnFromRefs, learnFromRefFeedback, forgetItem, clearMemory, memoryPrompt, applyPrefsToJob
};

if (typeof window !== "undefined") window.ClipMemory = api;
export default api;
