/* Public reference lookup for Clip Farmer generate mode.
   Uses free, keyless Wikipedia / Wikimedia endpoints. References guide the
   prompt; they are not pasted into the finished clip. */

const WIKI_UA = "ClipFarmer/1.0 (https://clipfarmer-epx.pages.dev; educational reference lookup)";
const FRANCHISE_RE = /\b(marvel|dc comics|dc|anime|manga|pokemon|star wars|disney|nintendo|naruto|one piece|dragon ball|spider-?man|batman|superman)\b/i;
const STYLE_RE = /\b(comic(?:s| book)?(?: panels?)?|character designs?|manga|anime style|pixel art|studio ghibli|cel[- ]shaded|noir|cinematic)\b/i;
const ACTION_RE = /\b(fight(?:s|ing)?|combat|battle|duel|vs\.?|versus)\b/i;
const SFX_RE = /\b(sound effects?|sfx|fight sounds?|whoosh|punch|impact)\b/i;
const STOP = new Set(["the", "a", "an", "and", "or", "with", "from", "into", "for", "about", "make", "clip", "short", "video", "real", "clean", "use", "using", "god", "of", "mischief", "stories", "marvel", "comics", "comic", "style", "camera", "monday", "mondays", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]);
const ACTION_BEATS = [
  "both characters clash in the center, trading stylized blows, low camera angle",
  "one fighter fires an energy blast and the other dodges sideways, motion blur, no blood",
  "the dodging fighter counters with a strike while an illusion duplicate splits off",
  "close impact beat, armor and cloak reacting, slow-motion sparks, no injury",
  "both fighters still in frame, final clash, cinematic quick-cut energy, no blood"
];

export function wantsSfx(text) {
  return SFX_RE.test(String(text || "")) || ACTION_RE.test(String(text || ""));
}

export function wantsAction(text) {
  return ACTION_RE.test(String(text || ""));
}

export function extractSubjects(text) {
  const raw = String(text || "");
  const found = [];
  const add = (name) => {
    const clean = String(name || "").replace(/\s+/g, " ").trim();
    if (clean.length < 3 || STOP.has(clean.toLowerCase())) return;
    if (!found.some((item) => item.toLowerCase() === clean.toLowerCase())) found.push(clean);
  };
  const vs = raw.match(/\b([A-Z][A-Za-z0-9'’-]+)\b[\s\S]{0,240}?\b(?:fights|fighting|vs\.?|versus|against)\s+([A-Z][A-Za-z0-9'’-]+(?:\s+[A-Z][A-Za-z0-9'’-]+){0,3})\b/);
  if (vs) {
    add(vs[1]);
    add(vs[2]);
  }
  const caps = raw.match(/\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}\b/g) || [];
  caps.forEach(add);
  const franchise = raw.match(FRANCHISE_RE);
  if (franchise) add(franchise[1]);
  return found.slice(0, 6);
}

export function extractStyles(text) {
  const raw = String(text || "");
  const styles = [];
  const hit = raw.match(STYLE_RE);
  if (hit) styles.push(hit[1]);
  if (/\bcomic/i.test(raw) && !styles.some((item) => /comic/i.test(item))) styles.push("comic panels");
  if (/\bcinematic camera\b/i.test(raw)) styles.push("cinematic camera");
  return styles.slice(0, 4);
}

export function needsReferences(text, memory) {
  const idea = String(text || "");
  if (extractSubjects(idea).length) return true;
  if (STYLE_RE.test(idea) || FRANCHISE_RE.test(idea)) return true;
  const subjects = (((memory || {}).refs || {}).subjects) || [];
  const lower = idea.toLowerCase();
  return subjects.some((name) => lower.indexOf(String(name).toLowerCase()) >= 0);
}

export function buildSearchQueries(idea, memory) {
  const subjects = extractSubjects(idea);
  const styles = extractStyles(idea);
  const learned = ((memory || {}).refs) || {};
  const queries = [];
  const add = (q) => {
    const clean = String(q || "").replace(/\s+/g, " ").trim();
    if (clean.length >= 3 && !queries.some((item) => item.toLowerCase() === clean.toLowerCase())) queries.push(clean);
  };
  subjects.forEach((name) => {
    add(name + (FRANCHISE_RE.test(idea) ? " " + (idea.match(FRANCHISE_RE) || [])[1] : ""));
    add(name + " character design");
    if (styles[0]) add(name + " " + styles[0]);
  });
  (learned.queries || []).forEach((query) => {
    if (subjects.some((name) => query.toLowerCase().indexOf(String(name).toLowerCase()) >= 0)) add(query);
  });
  if (!queries.length && styles.length) add(styles[0] + " reference");
  return { subjects, styles, queries: queries.slice(0, 6) };
}

export function costumeBible(idea) {
  const raw = String(idea || "");
  const bits = [];
  const re = /\b([A-Z][A-Za-z0-9'’-]+(?:\s+[A-Z][A-Za-z0-9'’-]+)?)\b[^()]{0,90}\(([^)]{3,180})\)/g;
  let hit;
  while ((hit = re.exec(raw))) {
    const name = hit[1].replace(/\s+/g, " ").trim();
    if (STOP.has(name.toLowerCase())) continue;
    bits.push(name + " must look like: " + hit[2].replace(/\s+/g, " ").trim());
  }
  if (!bits.length) {
    extractSubjects(raw).slice(0, 2).forEach((name) => bits.push(name + " keeps the same costume in every shot"));
  }
  return bits.join(". ");
}

export function lockActionScenes(idea, scenes, guidance) {
  const list = Array.isArray(scenes) ? scenes : [];
  if (!wantsAction(idea)) return list;
  const bible = [costumeBible(idea), String(guidance || "").slice(0, 280)].filter(Boolean).join(". ");
  return list.map((scene, index) => {
    const beat = ACTION_BEATS[index % ACTION_BEATS.length];
    const visual = [bible, "Both characters fully visible in the same frame.", beat, "High-detail 3D CGI cinematic film still, consistent designs, clean, no text.", String((scene && scene.visual) || "")]
      .filter(Boolean).join(" ").replace(/\s+/g, " ").trim().slice(0, 700);
    return Object.assign({}, scene, { visual, text: "", narration: "" });
  });
}

export function guidanceFromRefs(found) {
  const pack = found || {};
  const bits = [];
  (pack.notes || []).forEach((note) => bits.push(note));
  (pack.refs || []).forEach((ref) => {
    if (ref && ref.note) bits.push(ref.title + ": " + ref.note);
  });
  return bits.join(" ").replace(/\s+/g, " ").trim().slice(0, 700);
}

async function wikiJson(fetchImpl, url) {
  const res = await fetchImpl(url, { headers: { "user-agent": WIKI_UA, accept: "application/json" } });
  if (!res || !res.ok) return null;
  try { return await res.json(); } catch (e) { return null; }
}

async function wikiSummary(fetchImpl, title) {
  const url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + encodeURIComponent(title.replace(/ /g, "_"));
  return wikiJson(fetchImpl, url);
}

async function wikiSearch(fetchImpl, query) {
  const url = "https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=" + encodeURIComponent(query) + "&srlimit=2&format=json&origin=*";
  const data = await wikiJson(fetchImpl, url);
  return (((data || {}).query || {}).search) || [];
}

async function commonsAudio(fetchImpl, query) {
  const url = "https://commons.wikimedia.org/w/api.php?action=query&list=search&srsearch=" + encodeURIComponent(query + " filetype:audio") + "&srnamespace=6&srlimit=3&format=json&origin=*";
  const data = await wikiJson(fetchImpl, url);
  const hits = (((data || {}).query || {}).search) || [];
  const out = [];
  for (const hit of hits.slice(0, 2)) {
    const infoUrl = "https://commons.wikimedia.org/w/api.php?action=query&titles=" + encodeURIComponent(hit.title) + "&prop=imageinfo&iiprop=url|mime|extmetadata&format=json&origin=*";
    const info = await wikiJson(fetchImpl, infoUrl);
    const pages = ((info || {}).query || {}).pages || {};
    const page = Object.values(pages)[0];
    const file = page && page.imageinfo && page.imageinfo[0];
    if (!file || !file.url) continue;
    const license = file.extmetadata && file.extmetadata.LicenseShortName && file.extmetadata.LicenseShortName.value;
    out.push({
      id: "sfx:" + hit.title,
      kind: "sfx",
      title: hit.title.replace(/^File:/, ""),
      url: file.url,
      license: license || "Wikimedia Commons",
      query
    });
  }
  return out;
}

function noteFromSummary(summary) {
  const extract = String((summary && (summary.extract || summary.description)) || "").replace(/\s+/g, " ").trim();
  return extract.slice(0, 220);
}

export async function findReferences(idea, memory, deps) {
  const fetchImpl = (deps && deps.fetch) || fetch;
  const plan = buildSearchQueries(idea, memory);
  const refs = [];
  const notes = [];
  let fallback = false;
  for (const query of plan.queries) {
    try {
      const hits = await wikiSearch(fetchImpl, query);
      const title = hits[0] && hits[0].title;
      if (!title) continue;
      const summary = await wikiSummary(fetchImpl, title);
      if (!summary || summary.type === "disambiguation") continue;
      const note = noteFromSummary(summary);
      const thumb = summary.thumbnail && summary.thumbnail.source;
      refs.push({
        id: "wiki:" + title.toLowerCase(),
        kind: "character",
        title: summary.title || title,
        note,
        query,
        sourceUrl: summary.content_urls && summary.content_urls.desktop && summary.content_urls.desktop.page,
        thumbUrl: thumb || "",
        license: "Wikipedia summary used as guidance"
      });
      if (note) notes.push((summary.title || title) + " — " + note);
    } catch (e) {
      fallback = true;
    }
  }
  let sfx = [];
  if (wantsSfx(idea)) {
    try { sfx = await commonsAudio(fetchImpl, wantsAction(idea) ? "punch hit impact" : "whoosh"); } catch (e) { sfx = []; }
  }
  if (!refs.length) fallback = true;
  return {
    needed: needsReferences(idea, memory),
    subjects: plan.subjects,
    styles: plan.styles,
    queries: plan.queries,
    refs: refs.slice(0, 6),
    notes: notes.slice(0, 6),
    sfx,
    guidance: guidanceFromRefs({ notes, refs }),
    fallback,
    action: wantsAction(idea),
    wantsSfx: wantsSfx(idea)
  };
}

const api = {
  wantsSfx, wantsAction, extractSubjects, extractStyles, needsReferences,
  buildSearchQueries, guidanceFromRefs, costumeBible, lockActionScenes, findReferences
};

if (typeof window !== "undefined") window.ClipRefs = api;
export default api;
