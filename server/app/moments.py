"""Find candidate moments: YouTube heatmap, captions, or our own transcript + loudness."""
import json
import logging
import re
import statistics

import httpx

from . import config, llm

log = logging.getLogger("clipfarmer.moments")

LEXICON = {
    "funny": ["haha", "hahaha", "lol", "lmao", "laugh", "laughing", "funny", "bro", "bruh", "no way", "why",
              "dude", "stop", "hilarious", "what", "chat", "yo", "nah"],
    "hype": ["let's go", "lets go", "oh my god", "omg", "insane", "crazy", "clutch", "no way", "yes", "holy",
             "wow", "huge", "win", "won", "goat", "what"],
    "rage": ["what", "no", "why", "are you serious", "stop", "oh my god", "dude", "trash", "cheat", "unbelievable",
             "bro"],
    "scary": ["oh my god", "what was that", "run", "scream", "scared", "help", "behind", "jumpscare", "no no"],
    "emotional": ["love", "thank", "thank you", "cry", "crying", "sorry", "family", "miss", "proud", "heart",
                  "means a lot"],
    "best": ["oh my god", "no way", "what", "insane", "crazy", "let's go", "haha", "wow", "bro", "dude", "yo"],
}


def _fmt(t: float) -> str:
    t = int(max(0, t))
    h, m, s = t // 3600, (t % 3600) // 60, t % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def text_score(text: str, mood: str, seconds: float) -> float:
    t = text.lower()
    hits = sum(len(re.findall(r"(?<![\w'])" + re.escape(k) + r"(?![\w'])", t)) for k in LEXICON.get(mood, LEXICON["best"]))
    excl = text.count("!")
    laugh = len(re.findall(r"\[(laughter|laughs|laughing|applause|cheering)\]|\(laughs?\)", t))
    music = len(re.findall(r"\[music\]", t))
    words = len(t.split())
    density = min(words / max(seconds * 2.2, 1), 1.2)       # talky beats silent
    s = hits * 1.0 + excl * 0.4 + laugh * 3 - music * 1.5 + density * 1.5
    if words < seconds * 0.5:
        s -= 2
    return s


def heat_value(heatmap: list[dict] | None, t0: float, t1: float) -> float:
    if not heatmap:
        return 0.0
    vals = [b["value"] for b in heatmap if b["end_time"] > t0 and b["start_time"] < t1]
    return sum(vals) / len(vals) if vals else 0.0


# ---------------------------------------------------------------- heatmap
def from_heatmap(heatmap: list[dict], duration: float, n: int) -> list[dict]:
    """Peaks of YouTube's 'most replayed' graph, as non-overlapping windows."""
    bins = sorted(heatmap, key=lambda b: b["start_time"])
    vals = [b["value"] for b in bins]
    smooth = [(vals[max(i - 1, 0)] + 2 * vals[i] + vals[min(i + 1, len(vals) - 1)]) / 4 for i in range(len(vals))]
    order = sorted(range(len(bins)), key=lambda i: smooth[i], reverse=True)
    target = config.CLIP_TARGET_SECONDS
    picked = []
    for i in order:
        c = (bins[i]["start_time"] + bins[i]["end_time"]) / 2
        if c < max(8.0, duration * 0.03) or c > duration * 0.985:   # skip the intro spike and end screen
            continue
        if any(abs(c - p["center"]) < target * 1.2 for p in picked):
            continue
        start = max(0.0, c - target * 0.45)
        end = min(duration, start + target)
        picked.append({"center": c, "start": start, "end": end, "score": smooth[i], "text": "",
                       "why": f"most-replayed peak at {_fmt(c)}"})
        if len(picked) >= n:
            break
    return sorted(picked, key=lambda p: -p["score"])


# ---------------------------------------------------------------- captions
def fetch_captions(info: dict) -> list[dict] | None:
    """YouTube captions (manual first, then auto) as segments. Fails soft (None)."""
    lang_pref = ["en", "en-US", "en-GB", "en-orig"]
    tracks = None
    for src in ("subtitles", "automatic_captions"):
        pool = info.get(src) or {}
        for lang in lang_pref + list(pool.keys())[:1]:
            if lang in pool:
                tracks = pool[lang]
                break
        if tracks:
            break
    if not tracks:
        return None
    j3 = next((t for t in tracks if t.get("ext") == "json3"), None)
    if not j3 or not j3.get("url"):
        return None
    try:
        r = httpx.get(j3["url"], timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200:
            log.info("captions http %s", r.status_code)
            return None
        data = json.loads(r.text)
    except Exception as e:
        log.info("captions failed: %s", e)
        return None
    segs = []
    for ev in data.get("events", []):
        if "segs" not in ev:
            continue
        text = "".join(s.get("utf8", "") for s in ev["segs"]).replace("\n", " ").strip()
        if not text:
            continue
        st = ev.get("tStartMs", 0) / 1000
        segs.append({"start": st, "end": st + ev.get("dDurationMs", 2000) / 1000, "text": text})
    return segs or None


# ---------------------------------------------------------------- transcripts
def from_segments(segs: list[dict], mood: str, n: int, loud: list[tuple[float, float]] | None = None,
                  heatmap: list[dict] | None = None, duration: float | None = None) -> list[dict]:
    target, lo, hi = config.CLIP_TARGET_SECONDS, config.CLIP_MIN_SECONDS, config.CLIP_MAX_SECONDS
    segs = sorted(segs, key=lambda s: s["start"])
    loud_map = {}
    if loud:
        dbs = [d for _, d in loud]
        mu, sd = statistics.mean(dbs), (statistics.pstdev(dbs) or 1.0)
        loud_map = {int(t): (d - mu) / sd for t, d in loud}
    wins = []
    for i in range(len(segs)):
        st = segs[i]["start"]
        j = i
        while j < len(segs) - 1 and segs[j]["end"] - st < target and segs[j + 1]["start"] - segs[j]["end"] < 6:
            j += 1
        en = min(segs[j]["end"], st + hi)
        if en - st < lo:
            continue
        text = " ".join(s["text"] for s in segs[i:j + 1])
        sc = text_score(text, mood, en - st)
        if loud_map:
            zs = [loud_map.get(t, 0.0) for t in range(int(st), int(en) + 1)]
            peak = sorted(zs, reverse=True)[: max(3, len(zs) // 6)]
            sc += 1.2 * (sum(peak) / len(peak))
        if heatmap:
            sc += 4 * heat_value(heatmap, st, en)
        loud = False
        if loud_map:
            zs = [loud_map.get(t, 0.0) for t in range(int(st), int(en) + 1)]
            loud = bool(zs) and max(zs) > 1.5
        why = "talk + reactions"
        if loud:
            why = "loud reaction plus talk"
        wins.append({"start": st, "end": en, "score": sc, "text": text, "why": why, "loud": loud})
    wins.sort(key=lambda w: -w["score"])
    picked = []
    for w in wins:
        if any(w["start"] < p["end"] + 2 and p["start"] < w["end"] + 2 for p in picked):
            continue
        picked.append(w)
        if len(picked) >= n:
            break
    return picked


def fallback_even(duration: float, n: int) -> list[dict]:
    t = config.CLIP_TARGET_SECONDS
    out = []
    for k in range(n):
        c = duration * (k + 1) / (n + 1)
        out.append({"start": max(0, c - t / 2), "end": min(duration, c + t / 2), "score": 0, "text": "",
                    "why": "evenly spaced (no transcript)"})
    return out


# ---------------------------------------------------------------- optional LLM pick + hook titles
def llm_choose(cands: list[dict], n: int, mood: str, title: str) -> tuple[list[dict], str | None]:
    if not llm.available() or len(cands) == 0:
        return cands[:n], None
    lines = []
    for i, c in enumerate(cands[:12]):
        mark = "(LOUD) " if c.get("loud") else ""
        lines.append(f"{i}. [{_fmt(c['start'])}-{_fmt(c['end'])}] {mark}{c['text'][:350]}")
    system = ("You pick the best moments for YouTube Shorts. Return ONLY JSON: "
              '{"picks":[{"i":<index>,"hook":"<max 6 words, punchy, no hashtags, no emojis>"}]}')
    user = f"Video: {title}\nWanted mood: {mood}\nPick the best {n}.\n" + "\n".join(lines)
    data, provider = llm.chat_json(system, user, max_tokens=300)
    try:
        out = []
        for p in (data or {}).get("picks", [])[:n]:
            i = int(p["i"])
            if 0 <= i < len(cands) and cands[i] not in out:
                c = dict(cands[i])
                hook = str(p.get("hook") or "").strip()[:48]
                c["hook"] = hook or None
                c["why"] += f" (picked by {provider})"
                out.append(c)
        if out:
            rest = [c for c in cands if c not in out]
            return (out + rest)[:n], provider
    except Exception:
        pass
    return cands[:n], None
