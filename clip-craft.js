/* Shared clip craft: moment scoring, word-safe boundaries, caption presets,
   9:16 layouts, platform safe zones, and paste-ready copy. Clean-room implementation. */

export const SAFE_ZONES = {
  tiktok: { top: 240, bottom: 660, left: 120, right: 300, label: "TikTok" },
  reels: { top: 269, bottom: 672, left: 65, right: 65, label: "Reels" },
  shorts: { top: 180, bottom: 190, left: 48, right: 170, label: "Shorts" },
  all: { top: 288, bottom: 672, left: 120, right: 192, label: "All platforms" }
};

export const CAPTION_PRESETS = {
  clean: { id: "clean", label: "Clean", font: "Inter", size: 64, primary: "&H00FFFFFF", active: "&H00E8D7A8", outline: 4, words: 4, upper: false, pop: 0 },
  hype: { id: "hype", label: "Hype", font: "Inter", size: 78, primary: "&H00FFFFFF", active: "&H0000E6FF", outline: 6, words: 3, upper: true, pop: 12 },
  hormozi: { id: "hormozi", label: "Hormozi", font: "Inter", size: 74, primary: "&H00FFFFFF", active: "&H0066FF00", outline: 5, words: 3, upper: true, pop: 8 },
  neon: { id: "neon", label: "Neon", font: "Inter", size: 72, primary: "&H00FFD6F4", active: "&H00FF4FD8", outline: 5, words: 3, upper: true, pop: 10 },
  bold: { id: "bold", label: "Bold", font: "Inter", size: 70, primary: "&H00FFFFFF", active: "&H0000E6FF", outline: 5, words: 3, upper: true, pop: 8 },
  none: { id: "none", label: "Off", font: "Inter", size: 68, primary: "&H00FFFFFF", active: "&H00FFFFFF", outline: 0, words: 3, upper: false, pop: 0 }
};

export const LAYOUTS = [
  { id: "fit", label: "Fit (blurred edges)" },
  { id: "fill", label: "Fill (crop to 9:16)" },
  { id: "split", label: "Split (game + facecam)" }
];

export const CAM_CORNERS = [
  { id: "tl", label: "Top left" },
  { id: "tr", label: "Top right" },
  { id: "bl", label: "Bottom left" },
  { id: "br", label: "Bottom right" }
];

const FILLER = new Set(["um", "uh", "erm", "ah", "like", "so", "and", "but", "well", "okay", "ok"]);
const HOOK_CUES = /\b(never|why|how|secret|mistake|nobody|always|stop|wait|listen)\b|\?|\d/;
const HYPE_WORDS = new Set(["wow", "insane", "crazy", "clutch", "holy", "no", "way", "lets", "let's", "omg", "bro", "dude"]);

export function clamp(n, lo, hi) {
  return Math.max(lo, Math.min(hi, n));
}

export function presetOf(style) {
  return CAPTION_PRESETS[style] || CAPTION_PRESETS.neon;
}

export function safeZone(name) {
  return SAFE_ZONES[name] || SAFE_ZONES.all;
}

export function captionBand(layout) {
  const zone = SAFE_ZONES.all;
  if (layout === "split") return { y: 1200, marginV: 640, align: 2 };
  const y = 1920 - zone.bottom - 80;
  return { y, marginV: zone.bottom - 20, align: 2 };
}

export function hookBand() {
  return { y: SAFE_ZONES.all.top + 36, marginV: SAFE_ZONES.all.top + 12, align: 8 };
}

function wordText(word) {
  return String((word && (word.text || word.word)) || "").trim();
}

export function loudnessZ(rms) {
  const values = Array.from(rms || []);
  if (!values.length) return [];
  const sorted = values.slice().sort((a, b) => a - b);
  const mid = sorted[Math.floor(sorted.length / 2)] || 0;
  const mad = sorted.map((v) => Math.abs(v - mid)).sort((a, b) => a - b)[Math.floor(sorted.length / 2)] || 1e-6;
  return values.map((v) => (v - mid) / (1.4826 * mad || 1e-6));
}

export function loudMarks(rms, threshold) {
  const z = loudnessZ(rms);
  const cut = threshold == null ? 1.5 : threshold;
  return z.map((value, second) => ({ second, z: value, loud: value > cut }));
}

function sentenceEnds(words) {
  const ends = [];
  for (let i = 0; i < words.length; i += 1) {
    const text = wordText(words[i]);
    const pause = i + 1 < words.length ? words[i + 1].start - words[i].end : 1;
    if (/[.!?]$/.test(text) || pause >= 0.5) ends.push(i);
  }
  if (words.length) ends.push(words.length - 1);
  return ends;
}

export function snapToWords(moment, words, duration, opts) {
  const options = opts || {};
  const minLen = options.minLen || 15;
  const maxLen = options.maxLen || 45;
  const list = (words || []).filter((w) => wordText(w));
  let start = Math.max(0, Number(moment.start) || 0);
  let end = Math.min(duration, Number(moment.end) || start + minLen);
  if (!list.length) {
    if (end - start < minLen) end = Math.min(duration, start + minLen);
    return { start, end: Math.min(duration, end) };
  }

  const inside = list.filter((w) => w.end > start && w.start < end);
  if (inside.length) {
    start = inside[0].start;
    end = inside[inside.length - 1].end;
  }

  const ends = sentenceEnds(list);
  let startIdx = list.findIndex((w) => w.end > start);
  if (startIdx < 0) startIdx = 0;
  while (startIdx > 0 && start - list[startIdx].start < 4 && !/[.!?]$/.test(wordText(list[startIdx - 1]))) startIdx -= 1;
  while (startIdx < list.length - 1 && FILLER.has(wordText(list[startIdx]).toLowerCase().replace(/[^a-z']/g, ""))) startIdx += 1;
  start = list[startIdx].start;

  let endIdx = list.length - 1;
  for (let i = 0; i < list.length; i += 1) {
    if (list[i].start >= end) { endIdx = Math.max(startIdx, i - 1); break; }
    endIdx = i;
  }
  const finish = ends.find((i) => i >= endIdx && list[i].end - start <= maxLen && list[i].end - end <= 12);
  if (finish != null) endIdx = finish;
  else {
    const prev = [...ends].reverse().find((i) => i >= startIdx && list[i].end - start >= minLen && list[i].end <= end + 0.4);
    if (prev != null) endIdx = prev;
  }
  end = list[endIdx].end;

  const prevWord = list[startIdx - 1];
  const nextWord = list[endIdx + 1];
  start = Math.max(0, start - 0.15);
  if (prevWord) start = Math.max(start, prevWord.end + 0.05);
  end = Math.min(duration, end + 0.35);
  if (nextWord) end = Math.min(end, nextWord.start - 0.05);

  if (end - start < minLen) end = Math.min(duration, start + minLen);
  if (end - start > maxLen) end = start + maxLen;
  if (end > duration) {
    end = duration;
    start = Math.max(0, end - Math.min(maxLen, Math.max(minLen, end - start)));
  }
  return { start: Math.max(0, start), end };
}

export function overlapRatio(a, b) {
  const left = Math.max(a.start, b.start);
  const right = Math.min(a.end, b.end);
  const inter = Math.max(0, right - left);
  const span = Math.min(a.end - a.start, b.end - b.start) || 1;
  return inter / span;
}

export function dedupeMoments(moments, limit) {
  const picked = [];
  for (const moment of moments) {
    if (picked.some((item) => overlapRatio(item, moment) > 0.5)) continue;
    picked.push(moment);
    if (limit && picked.length >= limit) break;
  }
  return picked;
}

function windowWords(words, start, end) {
  return (words || []).filter((w) => w.end > start && w.start < end);
}

export function scoreMoment(moment, words, rms) {
  const local = windowWords(words, moment.start, moment.end);
  const text = local.map(wordText).join(" ");
  const first = wordText(local[0] || {}).toLowerCase().replace(/[^a-z']/g, "");
  const openDelay = local.length ? Math.max(0, local[0].start - moment.start) : 2;
  const z = loudnessZ(rms);
  const from = Math.max(0, Math.floor(moment.start));
  const to = Math.min(z.length, Math.ceil(moment.end));
  let peak = 0;
  let loudHits = 0;
  for (let i = from; i < to; i += 1) {
    if (z[i] > peak) peak = z[i];
    if (z[i] > 1.5) loudHits += 1;
  }
  const hypeHits = local.filter((w) => HYPE_WORDS.has(wordText(w).toLowerCase().replace(/[^a-z']/g, ""))).length;
  const duration = Math.max(0.1, moment.end - moment.start);
  const wps = local.length / duration;

  let hook = 42;
  if (openDelay <= 1.5) hook += 16;
  if (!FILLER.has(first) && first) hook += 12;
  if (HOOK_CUES.test(text.slice(0, 80))) hook += 18;
  if (/^(they|this|that|it|he|she)\b/i.test(text)) hook -= 10;

  let pacing = 40 + Math.min(30, wps * 10);
  if (duration >= 18 && duration <= 36) pacing += 16;
  if (loudHits) pacing += Math.min(12, loudHits * 2);

  let value = 38 + Math.min(28, local.length);
  if (/[.!?]$/.test(wordText(local[local.length - 1] || {}))) value += 14;
  if (hypeHits) value += Math.min(16, hypeHits * 4);

  let share = 36 + Math.min(24, peak * 8) + Math.min(20, hypeHits * 5);
  if (HOOK_CUES.test(text)) share += 8;

  const scores = {
    hook: Math.round(clamp(hook, 1, 99)),
    pacing: Math.round(clamp(pacing, 1, 99)),
    value: Math.round(clamp(value, 1, 99)),
    share: Math.round(clamp(share, 1, 99))
  };
  scores.overall = Math.round(scores.hook * 0.3 + scores.pacing * 0.2 + scores.value * 0.25 + scores.share * 0.25);

  const reasons = [];
  if (loudHits) reasons.push("loud reaction (" + loudHits + "s above the usual level)");
  if (hypeHits) reasons.push("hype language in the transcript");
  if (scores.hook >= 70) reasons.push("opens quickly with a clear hook");
  if (scores.value >= 70) reasons.push("lands on a complete payoff");
  if (!reasons.length) reasons.push("strongest combined speech and loudness in this stretch");
  return { scores, why: reasons.join("; "), loud: loudHits > 0, peakZ: Math.round(peak * 10) / 10 };
}

export function enrichMoments(moments, words, rms, duration) {
  return (moments || []).map((moment) => {
    const snapped = snapToWords(moment, words, duration);
    const scored = scoreMoment(snapped, words, rms);
    return Object.assign({}, moment, snapped, scored);
  });
}

function assTime(seconds) {
  const clamped = Math.max(0, seconds);
  const hours = Math.floor(clamped / 3600);
  const minutes = Math.floor((clamped % 3600) / 60);
  const whole = Math.floor(clamped % 60);
  const centi = Math.min(99, Math.round((clamped - Math.floor(clamped)) * 100));
  return hours + ":" + String(minutes).padStart(2, "0") + ":" + String(whole).padStart(2, "0") + "." + String(centi).padStart(2, "0");
}

function assText(value) {
  return String(value || "").replace(/[{}\\]/g, "").replace(/\s+/g, " ").trim();
}

export function buildAss(words, hook, duration, options) {
  const opts = options || {};
  const preset = presetOf(opts.style || "neon");
  const layout = opts.layout || "fit";
  const cap = captionBand(layout);
  const hookPos = hookBand();
  const zone = SAFE_ZONES.all;
  const lines = [
    "[Script Info]",
    "ScriptType: v4.00+",
    "PlayResX: 1080",
    "PlayResY: 1920",
    "WrapStyle: 2",
    "ScaledBorderAndShadow: yes",
    "",
    "[V4+ Styles]",
    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
    "Style: Caption," + preset.font + "," + preset.size + "," + preset.primary + ",&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1," + preset.outline + ",0," + cap.align + "," + zone.left + "," + zone.right + "," + cap.marginV + ",1",
    "Style: Hook,Inter,58,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,3,0," + hookPos.align + "," + zone.left + "," + zone.right + "," + hookPos.marginV + ",1",
    "",
    "[Events]",
    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
  ];
  const hookEnd = Math.min(2.4, Math.max(0.4, duration));
  if (hook) lines.push("Dialogue: 0," + assTime(0) + "," + assTime(hookEnd) + ",Hook,,0,0,0,," + assText(hook).toUpperCase());
  if (preset.id === "none") return lines.join("\n");
  const captions = (words || []).filter((word) => wordText(word) && word.end > word.start);
  let index = 0;
  while (index < captions.length) {
    const room = captions.length - index;
    const size = Math.min(preset.words, room);
    const group = captions.slice(index, index + size);
    index += group.length;
    const start = Math.max(0, group[0].start);
    const end = Math.max(start + 0.2, group[group.length - 1].end);
    if (preset.id === "clean") {
      const text = group.map((word) => assText(wordText(word))).join(" ");
      lines.push("Dialogue: 0," + assTime(start) + "," + assTime(Math.min(duration, end)) + ",Caption,,0,0,0,," + text);
      continue;
    }
    for (let wi = 0; wi < group.length; wi += 1) {
      const st = group[wi].start;
      const en = wi + 1 < group.length ? group[wi + 1].start : end;
      if (en <= st) continue;
      const parts = group.map((word, k) => {
        const raw = assText(wordText(word));
        const shown = preset.upper ? raw.toUpperCase() : raw;
        if (k !== wi) return shown;
        const pop = preset.pop ? "{\\fscx" + (100 + preset.pop) + "\\fscy" + (100 + preset.pop) + "\\c" + preset.active + "}" : "{\\c" + preset.active + "}";
        return pop + shown + "{\\c" + preset.primary + "\\fscx100\\fscy100}";
      });
      lines.push("Dialogue: 0," + assTime(st) + "," + assTime(Math.min(duration, en)) + ",Caption,,0,0,0,," + parts.join(" "));
    }
  }
  return lines.join("\n");
}

export function camBox(corner, dims) {
  const w = (dims && dims.w) || 1280;
  const h = (dims && dims.h) || 720;
  const cw = Math.round(w * 0.28);
  const ch = Math.round(h * 0.38);
  const map = {
    tl: [0, 0],
    tr: [w - cw, 0],
    bl: [0, h - ch],
    br: [w - cw, h - ch]
  };
  const xy = map[corner] || map.br;
  return { x: xy[0], y: xy[1], w: cw, h: ch };
}

export function splitFilter(cam) {
  const box = cam || { x: 0, y: 0, w: 320, h: 240 };
  return [
    "[0:v]split=2[g][c]",
    "[g]scale=1080:1200:force_original_aspect_ratio=increase:flags=bicubic,crop=1080:1200,setsar=1[top]",
    "[c]crop=" + Math.max(2, box.w) + ":" + Math.max(2, box.h) + ":" + Math.max(0, box.x) + ":" + Math.max(0, box.y) + ",scale=1080:720:force_original_aspect_ratio=increase:flags=bicubic,crop=1080:720,setsar=1[bot]",
    "[top][bot]vstack,setsar=1[vb]"
  ].join(";");
}

export function detectFacecam(hits) {
  const small = (hits || []).filter((hit) => hit && hit.area >= 0.012 && hit.area <= 0.09 && (hit.cx < 0.36 || hit.cx > 0.64));
  if (small.length < 2) return null;
  const cx = small.map((h) => h.cx).sort((a, b) => a - b)[Math.floor(small.length / 2)];
  const cy = small.map((h) => h.cy).sort((a, b) => a - b)[Math.floor(small.length / 2)];
  const corner = (cy < 0.5 ? "t" : "b") + (cx < 0.5 ? "l" : "r");
  return { layout: "split", corner, cx, cy, why: "small steady face in a corner (facecam)" };
}

export function hashtagsFrom(text) {
  const words = String(text || "").toLowerCase().match(/[a-z]{4,}/g) || [];
  const skip = new Set(["that", "this", "with", "from", "have", "were", "they", "what", "when", "your", "just", "like"]);
  const tags = [];
  for (const word of words) {
    if (skip.has(word) || tags.includes(word)) continue;
    tags.push(word);
    if (tags.length >= 4) break;
  }
  return tags.map((tag) => "#" + tag);
}

export function platformCopy(record) {
  const title = String((record && record.title) || "Clip").trim();
  const hook = String((record && record.hook) || title).trim();
  const description = String((record && record.description) || "").trim();
  const tags = hashtagsFrom(title + " " + description).join(" ");
  return {
    shorts: (title + "\n\n" + description + "\n\n" + tags + " #shorts").trim(),
    reels: (hook + "\n\n" + description + "\n\n" + tags + " #reels").trim(),
    tiktok: (hook + "\n\n" + tags + " #fyp #tiktok").trim()
  };
}

export function zipStore(files) {
  const encoder = new TextEncoder();
  const locals = [];
  const centrals = [];
  let offset = 0;
  function crc32(buf) {
    let c = ~0;
    for (let i = 0; i < buf.length; i += 1) {
      c ^= buf[i];
      for (let k = 0; k < 8; k += 1) c = (c >>> 1) ^ (0xedb88320 & -(c & 1));
    }
    return ~c >>> 0;
  }
  function u16(n) { return Uint8Array.of(n & 255, (n >>> 8) & 255); }
  function u32(n) { return Uint8Array.of(n & 255, (n >>> 8) & 255, (n >>> 16) & 255, (n >>> 24) & 255); }
  function concat(parts) {
    const size = parts.reduce((n, p) => n + p.length, 0);
    const out = new Uint8Array(size);
    let at = 0;
    for (const part of parts) { out.set(part, at); at += part.length; }
    return out;
  }
  for (const file of files) {
    const name = encoder.encode(file.name);
    const data = file.data instanceof Uint8Array ? file.data : new Uint8Array(file.data);
    const crc = crc32(data);
    const local = concat([
      u32(0x04034b50), u16(20), u16(0), u16(0), u16(0), u16(0),
      u32(crc), u32(data.length), u32(data.length), u16(name.length), u16(0),
      name, data
    ]);
    const central = concat([
      u32(0x02014b50), u16(20), u16(20), u16(0), u16(0), u16(0), u16(0),
      u32(crc), u32(data.length), u32(data.length), u16(name.length), u16(0), u16(0),
      u16(0), u16(0), u32(0), u32(offset), name
    ]);
    locals.push(local);
    centrals.push(central);
    offset += local.length;
  }
  const centralDir = concat(centrals);
  const eocd = concat([
    u32(0x06054b50), u16(0), u16(0), u16(files.length), u16(files.length),
    u32(centralDir.length), u32(offset), u16(0)
  ]);
  return concat([...locals, centralDir, eocd]);
}

const api = {
  SAFE_ZONES, CAPTION_PRESETS, LAYOUTS, CAM_CORNERS,
  presetOf, safeZone, captionBand, hookBand, loudnessZ, loudMarks,
  snapToWords, overlapRatio, dedupeMoments, scoreMoment, enrichMoments,
  buildAss, camBox, splitFilter, detectFacecam, hashtagsFrom, platformCopy, zipStore
};

if (typeof window !== "undefined") window.ClipCraft = api;
export default api;
