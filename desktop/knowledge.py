r"""Streamer knowledge base + trend check (public data only, via yt-dlp; no logins, no account actions).

knowledge\streamers.json   {"updated":..., "streamers": {key: entry}}
entry = {name, aliases, region, language, platforms:{youtube,twitch,kick}, youtube:{channel_id, title, followers,
         description}, categories, recent_topics, vibe, catchphrases, community_memes, schedule, layout_hints,
         sources:[{what,url,date}], verified, updated}
Unknown things stay null. Facts only come from the public pages listed in `sources`.
"""
import difflib
import json
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _p in (str(HERE), str(HERE.parent)):          # isolated/safe-path Python: add our folders ourselves
    if _p not in sys.path:
        sys.path.insert(0, _p)
KDIR = HERE / "knowledge"
KB_FILE = KDIR / "streamers.json"
GAMES = {
    "fortnite": "Fortnite", "minecraft": "Minecraft", "gta 6": "GTA 6", "gta vi": "GTA 6", "gta 5": "GTA 5", "gta rp": "GTA RP",
    "gta": "GTA", "valorant": "Valorant", "cs2": "Counter-Strike 2", "counter-strike": "Counter-Strike 2", "csgo": "Counter-Strike",
    "league": "League of Legends", "lol ": "League of Legends", "roblox": "Roblox", "warzone": "Call of Duty", "call of duty": "Call of Duty",
    "cod ": "Call of Duty", "apex": "Apex Legends", "fifa": "EA FC", "ea fc": "EA FC", "fc 25": "EA FC", "fc 26": "EA FC",
    "chess": "Chess", "pubg": "PUBG", "bgmi": "BGMI", "free fire": "Free Fire", "rust": "Rust", "elden ring": "Elden Ring",
    "dota": "Dota 2", "overwatch": "Overwatch", "rocket league": "Rocket League", "nba 2k": "NBA 2K", "2k": "NBA 2K",
    "horror": "Horror games", "among us": "Among Us", "wow": "World of Warcraft", "world of warcraft": "World of Warcraft",
    "pokemon": "Pokemon", "mario": "Mario", "zelda": "Zelda", "marvel rivals": "Marvel Rivals", "r6": "Rainbow Six",
    "rainbow six": "Rainbow Six", "clash": "Clash Royale", "brawl stars": "Brawl Stars", "genshin": "Genshin Impact",
    "podcast": "Podcast", "irl": "IRL", "reacts": "Reactions", "reaction": "Reactions", "react": "Reactions",
    "challenge": "Challenges", "vlog": "Vlogs", "football": "Football", "soccer": "Football", "basketball": "Basketball",
    "boxing": "Boxing", "cricket": "Cricket", "ufc": "UFC",
}
UNSAFE = __import__("re").compile(r"(naked|nude|nsfw|porn|sex|boob|onlyfans|gyatt|thirst|strip)", __import__("re").I)
STOP = set("the a an and or of to in on for with is it this that i you my me we he she they at by be are was so not no "
           "just from your our his her its de la el en le et un une der die das und ich du y que los las por con para "
           "shorts short live stream full video new ft vs official episode ep part clip clips".split())


def _now():
    return datetime.now().strftime("%Y-%m-%d")


def _key(name):
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower())


# Words that are never a streamer/channel name (pronouns, fillers). A live lookup of one of these once cached
# an unrelated channel ("it" -> "IT k Funde"); they are refused now and such cached entries are dropped on load.
NAME_STOP = set("it its this that these those him her them they me you u he she we us one any some all the a an "
                "his him my your our their stream streams livestream clip clips video videos channel streamer "
                "someone anyone something anything everything nothing funny best most out of from make".split())


def valid_name(name):
    """True if `name` could be a real streamer/channel name (not a pronoun/filler, has letters)."""
    n = re.sub(r"\s+", " ", (name or "").strip().strip("@").lower())
    if len(n) < 2 or not re.search(r"[a-z0-9]", n):
        return False
    toks = re.findall(r"[a-z0-9_']+", n)
    if not toks or all(t in NAME_STOP or t in STOP for t in toks):
        return False
    return n not in NAME_STOP


def _norm_title(t):
    t = re.sub(r"\b(live|official|tv|streams?|clips?|vods?|archive|highlights?|channel|yt|ttv)\b", " ", (t or "").lower())
    return _key(t)


def _sanitize(kb):
    """Drop unsafe/sexual titles that older refreshes stored (clip titles, topics), and cached entries whose
    name is a pronoun/filler (bad live lookups)."""
    S = kb.get("streamers") or {}
    for k in [k for k, e in S.items() if not valid_name(e.get("name") or k)]:
        S.pop(k, None)
    for e in S.values():
        for k in ("twitch_recent_clips", "recent_topics", "example_clips"):
            v = e.get(k)
            if isinstance(v, list):
                e[k] = [x for x in v if not (isinstance(x, str) and UNSAFE.search(x))
                        and not (isinstance(x, dict) and UNSAFE.search(str(x.get("title", ""))))]
    return kb


def load():
    try:
        return _sanitize(json.loads(KB_FILE.read_text(encoding="utf-8")))
    except Exception:
        return {"updated": None, "streamers": {}}


def save(kb):
    KDIR.mkdir(parents=True, exist_ok=True)
    kb["updated"] = datetime.now().isoformat(timespec="seconds")
    tmp = KB_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(kb, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(KB_FILE)


def _ytdlp(*args, timeout=90):
    cmd = [sys.executable, "-m", "yt_dlp", "--no-warnings", "--ignore-config", *args]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    try:
        return json.loads(r.stdout)
    except Exception:
        return None


def categories_from(texts):
    c = Counter()
    for t in texts:
        tl = " " + (t or "").lower() + " "
        for k, v in GAMES.items():
            if k in tl:
                c[v] += 1
    return [g for g, n in c.most_common(5) if n >= 2] or [g for g, n in c.most_common(2)]


def topics_from(titles, n=8, exclude=()):
    c = Counter()
    ex = set()
    for x in exclude:
        ex |= set(re.findall(r"[a-z0-9']+", (x or "").lower()))
    for t in titles:
        words = [w for w in re.findall(r"[a-z0-9']+", (t or "").lower()) if w not in STOP and len(w) > 2 and w not in ex]
        for w in set(words):
            c[w] += 1
        for a, b in zip(words, words[1:]):
            c[f"{a} {b}"] += 1.5
    return [w for w, k in c.most_common(n) if k >= 2]


def fetch_youtube(handle_or_url, n=20):
    url = handle_or_url if handle_or_url.startswith("http") else f"https://www.youtube.com/{handle_or_url}/videos"
    d = _ytdlp("--flat-playlist", "-J", "--playlist-end", str(n), url)
    if not d:
        return None
    ents = [e for e in (d.get("entries") or []) if e]
    titles = [e.get("title") or "" for e in ents]
    titles = [t for t in titles if not UNSAFE.search(t)]
    return {"channel_id": d.get("channel_id") or d.get("id"), "title": d.get("channel") or d.get("title"),
            "followers": d.get("channel_follower_count"), "description": (d.get("description") or "")[:500] or None,
            "tags": (d.get("tags") or [])[:20], "recent_titles": titles[:n],
            "recent_views": [e.get("view_count") for e in ents[:n]], "url": d.get("channel_url") or url}


def fetch_twitch(login, n=20):
    d = _ytdlp("--flat-playlist", "-J", "--playlist-end", str(n), f"https://www.twitch.tv/{login}/clips?filter=clips&range=30d")
    if not d:
        return None
    ents = [e for e in (d.get("entries") or []) if e]
    return {"clip_titles": [e.get("title") or "" for e in ents], "clip_views": [e.get("view_count") for e in ents],
            "url": f"https://www.twitch.tv/{login}"}


def blank_entry(name, aliases=(), region=None, language=None, yt=None, tw=None, kick=None, source="seed list"):
    return {"name": name, "aliases": sorted({a.lower() for a in aliases} | {name.lower()}), "region": region,
            "language": language, "platforms": {"youtube": f"https://www.youtube.com/{yt}" if yt else None,
                                                "twitch": f"https://www.twitch.tv/{tw}" if tw else None,
                                                "kick": f"https://kick.com/{kick}" if kick else None},
            "youtube": None, "categories": None, "recent_topics": None, "vibe": None, "catchphrases": None,
            "community_memes": None, "schedule": None, "layout_hints": None, "twitch_recent_clips": None,
            "sources": [{"what": "name/aliases/region/language/handles", "url": None, "date": _now(), "by": source}],
            "verified": False, "updated": _now()}


def enrich(e, say=print):
    """Fill an entry from public pages. Only what the pages say; the rest stays null."""
    texts, ok = [], False
    yt = e["platforms"].get("youtube")
    if yt:
        h = yt.rsplit("/", 1)[-1]
        y = fetch_youtube(h if h.startswith("@") else yt)
        if y:
            ok = True
            e["youtube"] = {k: y[k] for k in ("channel_id", "title", "followers", "description", "tags")}
            texts += y["recent_titles"] + y["tags"]
            e["recent_topics"] = topics_from(y["recent_titles"], exclude=[e.get("name")] + list(e.get("aliases") or []))
            e["sources"].append({"what": "youtube channel + 20 recent titles", "url": y["url"], "date": _now(), "by": "yt-dlp"})
    tw = e["platforms"].get("twitch")
    if tw:
        t = fetch_twitch(tw.rsplit("/", 1)[-1])
        if t and t["clip_titles"]:
            ok = True
            e["twitch_recent_clips"] = [x for x in t["clip_titles"] if not UNSAFE.search(x)][:10]
            texts += t["clip_titles"]
            e["sources"].append({"what": "twitch top clips (30d)", "url": t["url"], "date": _now(), "by": "yt-dlp"})
    if texts:
        e["categories"] = categories_from(texts) or None
    e["verified"] = ok or e.get("verified", False)
    e["updated"] = _now()
    return e


def build(seed_only=False, limit=None, say=print, delay=1.0):
    """Create/refresh the knowledge base from knowledge\\seed_streamers.py (resumable)."""
    sys.path.insert(0, str(KDIR))
    import seed_streamers
    kb = load()
    S = kb["streamers"]
    n = 0
    for name, aliases, region, lang, yt, tw, kick in seed_streamers.SEED:
        if not (yt or tw or kick):
            continue
        k = _key(name)
        if k not in S:
            S[k] = blank_entry(name, aliases, region, lang, yt, tw, kick)
        if seed_only:
            continue
        if S[k].get("updated") == _now() and S[k].get("verified"):
            continue
        n += 1
        if limit and n > limit:
            break
        say(f"[{n}] {name}")
        try:
            enrich(S[k], say)
        except Exception as ex:
            say(f"   failed: {ex}")
        if n % 10 == 0:
            save(kb)
        time.sleep(delay)
    save(kb)
    return kb


def lookup(name, live=True, say=print):
    """Fuzzy name/alias lookup; on a miss, search YouTube for the channel and cache a new entry."""
    kb = load()
    S = kb["streamers"]
    q = (name or "").strip().strip("@").lower()
    if not q or not valid_name(q):
        return None
    qk = _key(q)
    for k, e in S.items():
        if qk == k or q in e.get("aliases", []) or qk in {_key(a) for a in e.get("aliases", [])}:
            return e
    names = {}
    for k, e in S.items():
        for a in e.get("aliases", []) + [e["name"].lower()]:
            if len(a) >= 4:
                names[a] = k
    m = difflib.get_close_matches(q, list(names), n=1, cutoff=0.88) if len(q) >= 4 else []
    if m:
        return S[names[m[0]]]
    if not live:
        return None
    say(f"'{name}' is not in my streamer list yet - looking them up on YouTube…")
    d = _ytdlp("--flat-playlist", "-J", "--playlist-end", "5",
               f"https://www.youtube.com/results?search_query={re.sub(r'[^A-Za-z0-9 ]', '', name).replace(' ', '+')}&sp=EgIQAg%3D%3D")
    url = None
    for ent in (d or {}).get("entries") or []:
        u = ent.get("url") or ""
        if "/channel/" in u or "/@" in u:
            url = u
            break
    e = blank_entry(name, [name], source="live lookup")
    if not url:
        return None
    if url:
        e["platforms"]["youtube"] = url
        y = fetch_youtube(url.rstrip("/") + "/videos")
        # the channel must BE this name (e.g. "Kai Cenat Live" for "kai cenat"), not just contain one of its words
        if not y or _norm_title(y.get("title")) != _norm_title(name):
            say(f"Found “{(y or {}).get('title')}”, which isn't “{name}”: not using it.")
            return None
        if y:
            e["youtube"] = {k: y[k] for k in ("channel_id", "title", "followers", "description", "tags")}
            e["recent_topics"] = topics_from(y["recent_titles"], exclude=[e.get("name")] + list(e.get("aliases") or []))
            e["categories"] = categories_from(y["recent_titles"] + y["tags"]) or None
            e["aliases"] = sorted(set(e["aliases"]) | {(y["title"] or "").lower()})
            e["sources"].append({"what": "youtube channel search + 20 recent titles", "url": y["url"], "date": _now(), "by": "yt-dlp"})
            e["verified"] = True
    S[_key(name)] = e
    save(kb)
    return e


def remember_layout(name, facecam):
    """Called by the engine: cache where this streamer's facecam was found (a measured layout hint)."""
    if not name or not facecam:
        return
    kb = load()
    e = None
    for k, x in kb["streamers"].items():
        if _key(name) == k or name.lower() in x.get("aliases", []):
            e = x
            break
    if not e:
        return
    pos = ("left" if facecam["cx"] < 0.33 else "right" if facecam["cx"] > 0.66 else "centre") + "-" + \
          ("top" if facecam["cy"] < 0.33 else "bottom" if facecam["cy"] > 0.66 else "middle")
    e["layout_hints"] = {"facecam": pos, "box": {k: round(v, 3) for k, v in facecam.items() if k in ("cx", "cy", "fw", "fh")},
                         "measured": _now()}
    save(kb)


def clean_topics(e):
    """Recent topics without the streamer's own name/alias words."""
    ex = set()
    for x in [e.get("name")] + list(e.get("aliases") or []):
        ex |= set(re.findall(r"[a-z0-9']+", (x or "").lower()))
    out = []
    ts = [t for t in e.get("recent_topics") or [] if not set(t.split()) & ex]
    bigram_words = {w for t in ts if " " in t for w in t.split()}
    for t in ts:
        if t not in out and not (" " not in t and t in bigram_words):
            out.append(t)
    return out


def brief(e):
    """One compact paragraph for the AI prompt."""
    if not e:
        return ""
    bits = [f"{e['name']}"]
    if e.get("region") or e.get("language"):
        bits.append(f"({e.get('region') or '?'}, {e.get('language') or '?'})")
    if e.get("youtube") and e["youtube"].get("followers"):
        bits.append(f"YouTube {e['youtube']['followers']:,} subs")
    if e.get("categories"):
        bits.append("plays/makes: " + ", ".join(e["categories"]))
    if clean_topics(e):
        bits.append("recent topics: " + ", ".join(clean_topics(e)[:6]))
    if e.get("catchphrases"):
        bits.append("catchphrases: " + ", ".join(e["catchphrases"][:5]))
    if e.get("layout_hints"):
        bits.append("facecam: " + e["layout_hints"]["facecam"])
    try:
        import craft
        card = craft.for_entry(e)
        if card:
            bits.append("livestream: " + card["label"] + ". " + card["clip"])
    except Exception:
        pass
    return " | ".join(bits)


def find_mentions(text):
    """Streamers mentioned in a prompt (by alias, whole words)."""
    kb = load()
    t = " " + re.sub(r"[^a-z0-9 ]", " ", (text or "").lower()) + " "
    hits = []
    for k, e in kb["streamers"].items():
        for a in e.get("aliases", []):
            if len(a) >= 3 and f" {a} " in t:
                hits.append(e)
                break
    return hits[:3]


# ---------------------------------------------------------------- demand / trend check
def trend_check(topic, streamer_entry=None, say=print, n=25):
    """What do audiences want right now for this topic/streamer? Public YouTube search (sorted by views and by date)
    + Twitch top clips. Returns terms to boost in moment scoring and a short human summary."""
    q = re.sub(r"[^A-Za-z0-9 ]", " ", topic).strip()
    items = []
    # YouTube's own "sort by views" filter returns nothing through yt-dlp any more (tested Dec 2026), and yt-dlp has no
    # ytsearchdate: take the top relevance results (sorted by views below) + the upload-date-sorted results page.
    by_views = _ytdlp("--flat-playlist", "-J", "--playlist-end", str(n), f"ytsearch{n}:{q} shorts")
    recent = _ytdlp("--flat-playlist", "-J", "--playlist-end", str(n),
                    f"https://www.youtube.com/results?search_query={q.replace(' ', '+')}+shorts&sp=CAI%3D")
    for src, d in (("top", by_views), ("recent", recent)):
        for e in (d or {}).get("entries") or []:
            if e and e.get("title") and not UNSAFE.search(e["title"]):
                items.append({"title": e["title"], "views": e.get("view_count") or 0, "src": src,
                              "dur": e.get("duration"), "channel": e.get("channel") or e.get("uploader")})
    tw = (streamer_entry or {}).get("platforms", {}).get("twitch") if streamer_entry else None
    if tw:
        t = fetch_twitch(tw.rsplit("/", 1)[-1], n=15)
        if t:
            for ti, v in zip(t["clip_titles"], t["clip_views"]):
                if UNSAFE.search(ti or ""):
                    continue
                items.append({"title": ti, "views": v or 0, "src": "twitch", "dur": None, "channel": None})
    if not items:
        return {"ok": False, "summary": "Could not reach YouTube/Twitch search right now.", "terms": [], "examples": []}
    c = Counter()
    for it in items:
        w = 1 + (it["views"] or 0) ** 0.25 / 10
        words = [x for x in re.findall(r"[a-z0-9']+", it["title"].lower()) if x not in STOP and len(x) > 2]
        for x in set(words):
            c[x] += w
        for a, b in zip(words, words[1:]):
            c[f"{a} {b}"] += 1.3 * w
    qwords = set(q.lower().split())
    terms = [t for t, _ in c.most_common(30) if not set(t.split()) <= qwords][:10]
    games = categories_from([i["title"] for i in items])
    moods = Counter()
    MOOD = {"rage": ["rage", "angry", "mad", "tilted", "screaming"], "funny": ["funny", "lol", "😂", "💀", "😭", "funniest"],
            "clutch": ["clutch", "insane", "crazy", "1v", "best"], "scary": ["scared", "horror", "jumpscare"],
            "wholesome": ["wholesome", "cute", "emotional", "crying"], "collab": [" with ", " ft", " and ", " x "]}
    for it in items:
        tl = " " + it["title"].lower() + " "
        for m, ws in MOOD.items():
            if any(w in tl for w in ws):
                moods[m] += 1
    top = sorted(items, key=lambda i: -(i["views"] or 0))[:5]
    mood_txt = ", ".join(f"{m} ({k})" for m, k in moods.most_common(3)) or "mixed"
    summary = (f"Looked at {len(items)} popular/recent Shorts & clips for '{topic}'. Audiences are clicking: "
               f"{', '.join(terms[:6]) or 'general highlights'}. Mood: {mood_txt}."
               + (f" Games: {', '.join(games)}." if games else ""))
    return {"ok": True, "summary": summary, "terms": terms, "moods": dict(moods), "games": games,
            "examples": [{"title": t["title"], "views": t["views"]} for t in top], "checked": len(items),
            "date": datetime.now().isoformat(timespec="minutes")}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Clip Farmer streamer knowledge base")
    ap.add_argument("--refresh", action="store_true", help="refresh every streamer from public pages")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--lookup")
    ap.add_argument("--trend")
    a = ap.parse_args()
    if a.refresh:
        build(limit=a.limit)
    if a.lookup:
        print(json.dumps(lookup(a.lookup), indent=1, ensure_ascii=False)[:3000])
    if a.trend:
        print(json.dumps(trend_check(a.trend, lookup(a.trend, live=False)), indent=1, ensure_ascii=False))
