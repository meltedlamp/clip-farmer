r"""Clip Farmer "learn from other clippers": style study + autonomous study mode.

ANALYSIS ONLY. For each public Short we read metadata, captions/transcript, sample a few frames from a low-res copy of
its first <=60 s (for cut rhythm / on-screen captions), then DELETE the media straight away. Nothing is re-uploaded or
reused. No logins, no likes/comments/subscribes - only public yt-dlp reads (no YouTube Data API quota used).

data\study_records.jsonl  one row of measurements per studied video (no media)
data\study_state.json     visited ids, frontier, daily counter
data\study_journal.jsonl  short human-readable notes (shown on "What I've learned")
skills\STYLE_GUIDE.md     regenerated summary the agent reads
"""
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
for _p in (str(HERE), str(HERE.parent)):          # this Python runs in isolated/safe-path mode: add our folders ourselves
    if _p not in sys.path:
        sys.path.insert(0, _p)
DATA = HERE / "data"
RECORDS = DATA / "study_records.jsonl"
STATE = DATA / "study_state.json"
JOURNAL = DATA / "study_journal.jsonl"
GUIDE = HERE / "skills" / "STYLE_GUIDE.md"
SEEDS = {   # breadth-first curiosity: hashtag Shorts feeds per category (public pages)
    "gaming": ["#streamhighlights", "#fortniteclips", "#gta6", "#minecraftshorts", "#valorantclips"],
    "streamer": ["#kaicenat", "#ishowspeed", "#xqc", "#twitchclips", "#streamerclips"],
    "podcast": ["#podcastclips", "#joerogan", "#podcast"],
    "irl": ["#irlstream", "#vlogshorts"],
    "tutorial": ["#techtips", "#codingtips"],
    "sports": ["#footballshorts", "#nbahighlights"],
    "india": ["#bgmi", "#carryminati"],
}
# popular clipping channels found via public YouTube channel search (Dec 2026); used to seed the style study
CLIPPERS = {
    "podcast": ["https://www.youtube.com/channel/UCshPyRiu9XTQb2gEagNt-3A",    # Raj Shamani Clips
                "https://www.youtube.com/channel/UCkOhyFunM8NpDkNlghy3Y9g",    # RealTalk Clips
                "https://www.youtube.com/channel/UCZZHPXsg6LopvdOKF7qM6cQ"],   # H3 Podcast Highlights
    "irl": ["https://www.youtube.com/channel/UCReoPltky7B9H-uo1ijJ8Gg",        # RATIRL
            "https://www.youtube.com/channel/UCK3LEiOxZacoXc5uBx3hJaw"],       # IRL Moments
    "gaming": ["https://www.youtube.com/channel/UCo03CCLE1x34004iBmjcHnA",     # Vinesauce: Twitch Clips
               "https://www.youtube.com/channel/UCEkJ9m4N8y6RpMszW9FrrDg",     # TK Clips
               "https://www.youtube.com/channel/UCWm3jASd4f1kzT49ZpdnWOA"],    # Kai Cenat Shorts
}
UNSAFE = re.compile(r"(naked|nude|nsfw|porn|sex|boob|onlyfans|thirst)", re.I)
CHAN_CAT = {u.rstrip("/").rsplit("/", 1)[-1]: cat for cat, us in CLIPPERS.items() for u in us}   # channel id -> category


def _cat_for(url_or_id, fallback="misc"):
    key = (url_or_id or "").rstrip("/").replace("/shorts", "").replace("/videos", "").rsplit("/", 1)[-1]
    return CHAN_CAT.get(key, fallback)


def _ffmpeg():
    import editkit
    return editkit.find_ffmpeg()


def _ytdlp(args, timeout=120):
    try:
        r = subprocess.run([sys.executable, "-m", "yt_dlp", "--no-warnings", "--ignore-config", *args], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r
    except subprocess.TimeoutExpired:
        return None


def _limited(err):
    e = (err or "").lower()
    return "429" in e or "rate-limit" in e or "too many requests" in e or "not a bot" in e


def _json(args, timeout=120):
    r = _ytdlp(args, timeout)
    if r is None or r.returncode != 0:
        if r is not None and _limited(r.stderr):
            raise RuntimeError("rate-limited")
        return None
    try:
        return json.loads(r.stdout)
    except Exception:
        return None


def _vtt_words(path):
    """(start, text) cues from a .vtt file."""
    out = []
    try:
        txt = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for block in re.split(r"\n\n+", txt):
        m = re.search(r"(\d+):(\d+):(\d+)\.(\d+) -->", block) or re.search(r"(\d+):(\d+)\.(\d+) -->", block)
        if not m:
            continue
        g = m.groups()
        if len(g) == 4:
            t = int(g[0]) * 3600 + int(g[1]) * 60 + int(g[2]) + int(g[3]) / 1000
        else:
            t = int(g[0]) * 60 + int(g[1]) + int(g[2]) / 1000
        lines = [re.sub(r"<[^>]+>", "", ln).strip() for ln in block.splitlines()[1:] if "-->" not in ln]
        text = " ".join(l for l in lines if l)
        if text and (not out or out[-1][1] != text):
            out.append((t, text))
    return out


def _caption_presence(img):
    """Heuristic: big bright/yellow text with dark outline in the frame. Returns (has_text, band, colour)."""
    import cv2
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    white = cv2.inRange(hsv, (0, 0, 215), (180, 40, 255))
    yellow = cv2.inRange(hsv, (20, 120, 180), (35, 255, 255))
    green = cv2.inRange(hsv, (45, 120, 160), (85, 255, 255))
    best = (0, None, None)
    for name, mask in (("white", white), ("yellow", yellow), ("green", green)):
        n, lab, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
        boxes = [s for s in stats[1:] if 0.012 * h < s[3] < 0.09 * h and s[2] < 0.25 * w and s[4] > 25]
        if len(boxes) < 4:
            continue
        ys = np.array([b[1] + b[3] / 2 for b in boxes]) / h
        hist = np.histogram(ys, bins=10, range=(0, 1))[0]
        k = int(np.argmax(hist))
        if hist[k] >= 4 and hist[k] > best[0]:
            band = "upper" if k < 3 else ("middle" if k < 7 else "lower")
            best = (int(hist[k]), band, name)
    return (best[0] >= 4, best[1], best[2])


def analyze_video(url, tmp, category="misc", say=print, rate="1M"):
    meta = _json(["-J", "--skip-download", url], 90)
    if not meta:
        return None
    vid = meta.get("id")
    title = meta.get("title") or ""
    if UNSAFE.search(title):
        return None
    dur = float(meta.get("duration") or 0)
    rec = {"id": vid, "url": meta.get("webpage_url") or url, "category": category, "title": title, "channel": meta.get("channel"),
           "channel_id": meta.get("channel_id"), "views": meta.get("view_count"), "likes": meta.get("like_count"),
           "followers": meta.get("channel_follower_count"), "duration": dur, "upload_date": meta.get("upload_date"),
           "studied": datetime.now().isoformat(timespec="seconds")}
    # title patterns
    t = title
    rec["title_len"] = len(t)
    rec["title_emoji"] = bool(re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", t))
    letters = [c for c in t if c.isalpha()]
    rec["title_caps"] = round(sum(c.isupper() for c in letters) / max(1, len(letters)), 2)
    rec["title_question"] = "?" in t
    rec["title_has_number"] = bool(re.search(r"\d", t))
    rec["title_pov"] = bool(re.search(r"\bpov\b", t, re.I))
    rec["title_when"] = bool(re.search(r"\bwhen\b", t, re.I))
    # transcript (auto captions), first 2 s = hook
    subs = _ytdlp(["--skip-download", "--write-auto-subs", "--write-subs", "--sub-langs", "en.*,en,hi,es,pt",
                   "--sub-format", "vtt", "-o", str(Path(tmp) / "s.%(ext)s"), url], 90)
    cues = []
    for f in Path(tmp).glob("s*.vtt"):
        cues = _vtt_words(f)
        if cues:
            break
    words_total = sum(len(c[1].split()) for c in cues)
    rec["speech_wps"] = round(words_total / max(dur, 1), 2) if cues else None
    hook_line = " ".join(c[1] for c in cues if c[0] < 2.5)[:120]
    rec["hook_spoken"] = hook_line or None
    # low-res first <=60 s for rhythm + frames (deleted right after)
    seg_end = int(min(dur or 60, 60))
    r = _ytdlp(["-f", "worstvideo[height>=240]+worstaudio/worst[height>=240]/worst", "--limit-rate", rate,
                "--ffmpeg-location", _ffmpeg(), "--merge-output-format", "mp4",
                "--download-sections", f"*0-{seg_end}", "-o", str(Path(tmp) / "v.%(ext)s"), url], 240)
    if r is not None and r.returncode != 0 and _limited(r.stderr):
        rec["media_skipped"] = "YouTube asked for a bot check (rate-limited); metadata only"
    vids = [p for p in Path(tmp).glob("v.*") if p.suffix in (".mp4", ".webm", ".mkv")]
    if vids:
        v = vids[0]
        try:
            import engine
            if not cues:     # no YouTube captions: local whisper (tiny, CPU) on the low-res segment's audio
                ws, _, _ = engine.transcribe_words(v, model="tiny")
                if ws:
                    rec["speech_wps"] = round(len(ws) / max(1, min(seg_end, dur or seg_end)), 2)
                    rec["hook_spoken"] = " ".join(w["w"] for w in ws if w["s"] < 2.5)[:120] or None
                    rec["transcript_src"] = "whisper-tiny"
            mot, cuts = engine.motion_curve(v, fps=4)
            vdur = min(seg_end, dur or seg_end) or 1
            rec["cuts_per_10s"] = round(len(cuts) / vdur * 10, 2)
            rec["first_cut_s"] = round(cuts[0], 2) if cuts else None
            frames = engine.sample_frames(v, [0.3, 1.0, max(1.2, vdur * 0.5), max(1.5, vdur * 0.8)], width=360)
            pres = [_caption_presence(f) for f in frames]
            rec["text_at_start"] = bool(pres and pres[0][0])
            rec["captions_through"] = sum(1 for p in pres[1:] if p[0]) >= 2
            bands = Counter(p[1] for p in pres if p[0])
            cols = Counter(p[2] for p in pres if p[0])
            rec["caption_band"] = bands.most_common(1)[0][0] if bands else None
            rec["caption_color"] = cols.most_common(1)[0][0] if cols else None
            if frames:
                h, w = frames[0].shape[:2]
                rec["vertical"] = h > w
                import cv2
                hh = frames[1].shape[0] if len(frames) > 1 else h
                # split-screen layout guess: strong horizontal edge near 55-65% height
                g = cv2.cvtColor(frames[min(1, len(frames) - 1)], cv2.COLOR_BGR2GRAY).astype(np.float32)
                rowdiff = np.abs(np.diff(g.mean(axis=1)))
                band = rowdiff[int(hh * 0.4):int(hh * 0.7)]
                rec["split_screen"] = bool(len(band) and band.max() > 18)
            # meme beats we can see: freeze frames and flashes
            pr = subprocess.run([_ffmpeg(), "-hide_banner", "-nostats", "-i", str(v), "-vf",
                                 "freezedetect=n=0.0005:d=0.5,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-",
                                 "-an", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            rec["freeze_frames"] = pr.stderr.count("freeze_start")
            ys = [float(x) for x in re.findall(r"YAVG=([\d\.]+)", pr.stdout)]
            if ys:
                ya = np.array(ys)
                rec["flashes"] = int(np.sum((ya[1:] - ya[:-1]) > 60))
        except Exception as ex:
            rec["frame_error"] = str(ex)[:120]
    rec["hook_type"] = hook_type(rec)
    # delete every downloaded file immediately
    for p in Path(tmp).iterdir():
        try:
            p.unlink()
        except OSError:
            pass
    return rec


def hook_type(r):
    h = (r.get("hook_spoken") or "").lower()
    if r.get("text_at_start") and not h:
        return "text-on-screen"
    if "?" in h or re.match(r"^(why|how|what|who|did|do|is|are)\b", h):
        return "question"
    if re.search(r"(wait|watch|look at|bro|yo|no way|oh my god|what the)", h):
        return "reaction/shock"
    if re.search(r"(i |my |we )", h):
        return "story-start"
    if r.get("text_at_start"):
        return "text + speech"
    if not h:
        return "visual-only"
    return "statement"


def channel_avg(channel_id, cache={}):
    if not channel_id:
        return None
    if channel_id in cache:
        return cache[channel_id]
    d = _json(["--flat-playlist", "-J", "--playlist-end", "30", f"https://www.youtube.com/channel/{channel_id}/shorts"], 90)
    vs = [e.get("view_count") for e in (d or {}).get("entries") or [] if e and e.get("view_count")]
    cache[channel_id] = (sum(vs) / len(vs)) if vs else None
    return cache[channel_id]


def _read_jsonl(p):
    out = []
    try:
        for ln in Path(p).read_text(encoding="utf-8").splitlines():
            if ln.strip():
                out.append(json.loads(ln))
    except (OSError, ValueError):
        pass
    return out


def _append(p, row):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def journal(text, **extra):
    _append(JOURNAL, {"at": datetime.now().isoformat(timespec="seconds"), "text": text, **extra})


def _expand(src, n=8):
    """A #hashtag / channel / playlist / search -> list of Short urls (flat listing, cheap)."""
    url = src
    if src.startswith("#"):
        url = f"https://www.youtube.com/hashtag/{src[1:]}/shorts"
    elif ("/@" in src or "/channel/" in src) and not src.rstrip("/").endswith(("shorts", "videos", "streams")):
        url = src.rstrip("/") + "/shorts"
    elif "/shorts/" in src or "watch?v=" in src or "youtu.be/" in src:
        return [src]
    d = _json(["--flat-playlist", "-J", "--playlist-end", str(n * 2), url], 90)
    out = []
    for e in (d or {}).get("entries") or []:
        if not e or not e.get("id") or UNSAFE.search(e.get("title") or ""):
            continue
        u = e.get("url") or ""
        if "/shorts/" not in u and (not e.get("duration") or e["duration"] > 75):
            continue
        out.append(f"https://www.youtube.com/shorts/{e['id']}")
        if len(out) >= n:
            break
    return out


def study_urls(urls, category="study", say=print, limit=20, rate="1M"):
    """Style study of a given list of channel/Short URLs (the 'learn this clipper's style' tool)."""
    vids = []
    for u in urls:
        cat = category if category != "study" else _cat_for(u)
        vids += [(cat, v) for v in _expand(u, n=max(3, limit // max(1, len(urls))))]
    st = _state()
    done = []
    tmp = Path(tempfile.mkdtemp(prefix="cf_study_"))
    try:
        for cat, v in vids[:limit]:
            vid = v.rstrip("/").rsplit("/", 1)[-1]
            say(f"Studying {v} ({cat}) …")
            try:
                rec = analyze_video(v, tmp, cat, say, rate)
            except RuntimeError:
                say("Rate-limited - backing off 60 s")
                time.sleep(60)
                continue
            if not rec:
                continue
            avg = channel_avg(rec.get("channel_id"))
            rec["vs_channel_avg"] = round(rec["views"] / avg, 2) if avg and rec.get("views") else None
            _append(RECORDS, rec)
            st["visited"].append(vid)
            done.append(rec)
            journal(_journal_line(rec), id=rec["id"], url=rec["url"])
            time.sleep(random.uniform(2, 5))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        _save_state(st)
    write_guide()
    derive_lessons()
    return done


def _journal_line(r):
    bits = [f"\"{r['title'][:60]}\" ({r.get('channel') or '?'})"]
    if r.get("views"):
        bits.append(f"{r['views']:,} views" + (f", {r['vs_channel_avg']}x channel avg" if r.get("vs_channel_avg") else ""))
    bits.append(f"{r['duration']:.0f}s")
    if r.get("cuts_per_10s") is not None:
        bits.append(f"{r['cuts_per_10s']} cuts/10s")
    bits.append(f"hook: {r.get('hook_type')}")
    if r.get("captions_through"):
        bits.append(f"captions {r.get('caption_color') or ''} {r.get('caption_band') or ''}".strip())
    if r.get("freeze_frames"):
        bits.append(f"{r['freeze_frames']} freeze-frame(s)")
    if r.get("split_screen"):
        bits.append("split-screen layout")
    return " · ".join(bits)


def _state():
    try:
        s = json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        s = {}
    s.setdefault("visited", [])
    s.setdefault("frontier", [])
    s.setdefault("day", "")
    s.setdefault("count", 0)
    s.setdefault("cat_i", 0)
    return s


def _save_state(s):
    s["visited"] = s["visited"][-5000:]
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(s, indent=0), encoding="utf-8")


# ---------------------------------------------------------------- autonomous study mode
def is_idle(minutes=5):
    if os.name != "nt":
        return True
    try:
        import ctypes

        class LII(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        li = LII()
        li.cbSize = ctypes.sizeof(LII)
        ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li))
        idle_ms = ctypes.windll.kernel32.GetTickCount() - li.dwTime
        return idle_ms > minutes * 60000
    except Exception:
        return True


def is_metered():
    if os.name != "nt":
        return False
    try:
        ps = ("[void][Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime];"
              "$p=[Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile();"
              "if($p){$p.GetConnectionCost().NetworkCostType}else{'None'}")
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout.strip() in ("Fixed", "Variable")
    except Exception:
        return False


def study_session(max_videos=5, daily_cap=50, idle_only=False, say=print, rate="1M", force=False):
    """One curiosity-driven session. Breadth-first over categories + knowledge-base streamers; dedupes."""
    import appcore
    st = _state()
    today = datetime.now().strftime("%Y-%m-%d")
    if st["day"] != today:
        st["day"], st["count"] = today, 0
    if st["count"] >= daily_cap and not force:
        say(f"Daily study cap reached ({st['count']}/{daily_cap}).")
        return []
    if not force:
        if appcore.any_job_running():
            say("A clip job is running - study paused.")
            return []
        if idle_only and not is_idle():
            say("PC is in use - study waits for idle time.")
            return []
        if is_metered():
            say("Metered connection - study paused.")
            return []
    # frontier: rotate categories, add a knowledge-base streamer now and then
    cats = list(SEEDS)
    srcs = []
    for i in range(3):
        c = cats[(st["cat_i"] + i) % len(cats)]
        srcs.append((c, random.choice(SEEDS[c])))
    st["cat_i"] = (st["cat_i"] + 3) % len(cats)
    try:
        import knowledge
        kb = list(knowledge.load()["streamers"].values())
        kb = [e for e in kb if e.get("verified") and (e.get("platforms") or {}).get("youtube")]
        if kb:
            e = random.choice(kb)
            srcs.append(("streamer:" + e["name"], "#" + re.sub(r"[^a-z0-9]", "", e["name"].lower())))
    except Exception:
        pass
    visited = set(st["visited"])
    todo = []
    for cat, s in srcs:
        for v in _expand(s, n=8):
            vid = v.rstrip("/").rsplit("/", 1)[-1]
            if vid not in visited and all(vid not in t[1] for t in todo):
                todo.append((cat, v))
    random.shuffle(todo)
    # breadth: round-robin over categories
    by = {}
    for cat, v in todo:
        by.setdefault(cat, []).append(v)
    order = []
    while any(by.values()):
        for cat in list(by):
            if by[cat]:
                order.append((cat, by[cat].pop(0)))
    out = []
    tmp = Path(tempfile.mkdtemp(prefix="cf_study_"))
    backoff = 20
    try:
        for cat, v in order:
            if len(out) >= max_videos or st["count"] >= daily_cap:
                break
            if not force and appcore.any_job_running():
                say("A clip job started - study paused.")
                break
            say(f"[study] {cat}: {v}")
            try:
                rec = analyze_video(v, tmp, cat.split(":")[0], say, rate)
            except RuntimeError:
                say(f"rate-limited, waiting {backoff}s")
                time.sleep(backoff)
                backoff = min(600, backoff * 2)
                continue
            vid = v.rstrip("/").rsplit("/", 1)[-1]
            st["visited"].append(vid)
            if not rec:
                continue
            avg = channel_avg(rec.get("channel_id"))
            rec["vs_channel_avg"] = round(rec["views"] / avg, 2) if avg and rec.get("views") else None
            _append(RECORDS, rec)
            st["count"] += 1
            out.append(rec)
            journal(_journal_line(rec), id=rec["id"], url=rec["url"], category=cat)
            _kb_note(rec)
            time.sleep(random.uniform(6, 14))       # polite
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        _save_state(st)
    if out:
        write_guide()
        n = derive_lessons()
        journal(f"Session done: studied {len(out)} Shorts, {n} craft lesson(s) updated. Media deleted.")
    return out


def _kb_note(rec):
    """If a studied Short is about a known streamer, remember the clip title as a public example (with source)."""
    try:
        import knowledge
        hits = knowledge.find_mentions(rec["title"])
        if not hits:
            return
        kb = knowledge.load()
        for e in hits:
            k = knowledge._key(e["name"])
            ent = kb["streamers"].get(k)
            if not ent:
                continue
            ex = ent.setdefault("popular_clip_titles", [])
            if rec["title"] not in [x["title"] for x in ex]:
                ex.append({"title": rec["title"], "views": rec.get("views"), "url": rec["url"], "seen": rec["studied"][:10]})
                ent["popular_clip_titles"] = sorted(ex, key=lambda x: -(x.get("views") or 0))[:12]
        knowledge.save(kb)
    except Exception:
        pass


# ---------------------------------------------------------------- summarise
def _pct(xs):
    xs = [x for x in xs if x is not None]
    return round(100 * sum(1 for x in xs if x) / len(xs)) if xs else None


def _med(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return round(float(np.median(xs)), 1) if xs else None


def summarize(rows):
    if not rows:
        return {}
    hooks = Counter(r.get("hook_type") for r in rows)
    # common title words: counted once per channel, never the channel's own name, and (with 3+ channels) only words
    # that 2+ different channels use - otherwise one channel's series name dominates the list
    chan_words = {}
    for r in rows:
        own = set(re.findall(r"[a-z']+", (r.get("channel") or "").lower()))
        ws = {w for w in re.findall(r"[a-z']+", re.sub(r"#\w+", " ", r["title"].lower()))
              if len(w) > 3 and w not in own and w not in ("shorts", "with", "this", "that", "from", "they", "your", "what", "when")}
        chan_words.setdefault(r.get("channel") or r.get("id"), set()).update(ws)
    words = Counter(w for ws in chan_words.values() for w in ws)
    if len(chan_words) >= 3:
        words = Counter({w: n for w, n in words.items() if n >= 2})
    top = sorted([r for r in rows if r.get("vs_channel_avg")], key=lambda r: -r["vs_channel_avg"])
    topq = top[:max(2, len(top) // 3)]
    return {
        "n": len(rows), "median_len": _med([r["duration"] for r in rows]),
        "cuts_per_10s": _med([r.get("cuts_per_10s") for r in rows]),
        "first_cut": _med([r.get("first_cut_s") for r in rows]),
        "text_at_start_pct": _pct([r.get("text_at_start") for r in rows]),
        "captions_pct": _pct([r.get("captions_through") for r in rows]),
        "caption_band": Counter(r.get("caption_band") for r in rows if r.get("caption_band")).most_common(2),
        "caption_color": Counter(r.get("caption_color") for r in rows if r.get("caption_color")).most_common(2),
        "split_pct": _pct([r.get("split_screen") for r in rows]),
        "freeze_pct": _pct([(r.get("freeze_frames") or 0) > 0 for r in rows if "freeze_frames" in r]),
        "flash_pct": _pct([(r.get("flashes") or 0) > 0 for r in rows if "flashes" in r]),
        "hooks": hooks.most_common(4), "title_len": _med([r["title_len"] for r in rows]),
        "title_emoji_pct": _pct([r["title_emoji"] for r in rows]), "title_caps": _med([r["title_caps"] for r in rows]),
        "title_question_pct": _pct([r["title_question"] for r in rows]), "title_when_pct": _pct([r.get("title_when") for r in rows]),
        "title_words": [w for w, _ in words.most_common(12)],
        "speech_wps": _med([r.get("speech_wps") for r in rows]),
        "top_len": _med([r["duration"] for r in topq]), "top_cuts": _med([r.get("cuts_per_10s") for r in topq]),
        "top_text_start_pct": _pct([r.get("text_at_start") for r in topq]),
        "examples": [(r["title"][:70], r.get("views"), r.get("vs_channel_avg")) for r in top[:5]],
    }


def write_guide():
    rows = _read_jsonl(RECORDS)
    if not rows:
        return None
    s_all = summarize(rows)
    by = {}
    for r in rows:
        cat = r.get("category") or "misc"
        if cat in ("study", "misc"):
            cat = _cat_for(r.get("channel_id") or "", "misc")
        by.setdefault(cat, []).append(r)
    L = ["# Clip Farmer STYLE GUIDE (learned from public Shorts)", "",
         f"_Auto-generated {datetime.now():%Y-%m-%d %H:%M} from {s_all['n']} studied Shorts (analysis only - no footage kept or reused)._", "",
         "## What the best clippers do (all categories)", ""]
    L += _section(s_all)
    for cat, rs in sorted(by.items(), key=lambda kv: -len(kv[1])):
        if len(rs) < 2 or len(by) == 1:
            continue
        L += ["", f"## {cat.upper() if cat == 'irl' else cat.title()} ({len(rs)} Shorts)", ""] + _section(summarize(rs))
    L += ["", "## How Clip Farmer applies this", "",
          "- Put words on screen in the first second (hook text) when most top Shorts do.",
          "- Match the cut/zoom rhythm: one visual change (cut, punch-in, sticker) every few seconds.",
          "- Keep captions on, high-contrast, in the band the top Shorts use.",
          "- Titles: follow the length / caps / emoji habits above; lead with the moment, not the channel.",
          "- These are tendencies, not rules: the user's own lessons (What I've learned) win."]
    GUIDE.parent.mkdir(parents=True, exist_ok=True)
    GUIDE.write_text("\n".join(L) + "\n", encoding="utf-8")
    return GUIDE


def _section(s):
    def f(x, unit=""):
        return "?" if x is None else f"{x}{unit}"
    out = [f"- **Length:** median {f(s['median_len'], ' s')} (top performers: {f(s['top_len'], ' s')})",
           f"- **Pacing:** {f(s['cuts_per_10s'])} hard cuts per 10 s (top performers {f(s['top_cuts'])}); first cut at {f(s['first_cut'], ' s')}",
           f"- **Hook:** " + ", ".join(f"{h} {n}" for h, n in s["hooks"]) + f"; on-screen text in the first second: {f(s['text_at_start_pct'], '%')} (top: {f(s['top_text_start_pct'], '%')})",
           f"- **Captions:** burned-in through the clip in {f(s['captions_pct'], '%')}; position " +
           (", ".join(f"{b}" for b, _ in s["caption_band"]) or "?") + "; colour " + (", ".join(c for c, _ in s["caption_color"]) or "?"),
           f"- **Layout:** split-screen in {f(s['split_pct'], '%')}",
           f"- **Meme beats seen:** freeze-frames in {f(s['freeze_pct'], '%')}, flashes in {f(s['flash_pct'], '%')}",
           f"- **Speech:** {f(s['speech_wps'])} words/s",
           f"- **Titles:** median {f(s['title_len'])} chars, caps ratio {f(s['title_caps'])}, emoji in {f(s['title_emoji_pct'], '%')}, "
           f"questions {f(s['title_question_pct'], '%')}, 'when…' {f(s['title_when_pct'], '%')}; common words: "
           f"{', '.join(s['title_words'][:10]) or 'none shared (titles vary by channel)'}"]
    if s["examples"]:
        out.append("- **Over-performers (views vs their channel average):** " +
                   "; ".join(f"\"{t}\" ({v:,} views, {x}x)" for t, v, x in s["examples"] if v))
    return out


def derive_lessons():
    """Turn study records into shared craft lessons - only when 2+ examples support them."""
    import learn
    rows = _read_jsonl(RECORDS)
    n = 0
    if len(rows) < 2:
        return 0
    s = summarize(rows)
    if s.get("text_at_start_pct") is not None:
        k = sum(1 for r in rows if r.get("text_at_start"))
        if k >= 2 and s["text_at_start_pct"] >= 50:
            learn.add_study_lesson(f"Most studied Shorts ({s['text_at_start_pct']}%) show text in the first second: always use a hook title.",
                                   "hook_text", {"hook_on": 1}, k)
            n += 1
    if s.get("median_len"):
        short = sum(1 for r in rows if r["duration"] <= 35)
        if short >= 2 and s["median_len"] <= 35:
            learn.add_study_lesson(f"Studied Shorts are usually short (median {s['median_len']} s): keep clips tight.",
                                   "length", {"len_delta": -3}, short)
            n += 1
    if s.get("captions_pct") is not None:
        k = sum(1 for r in rows if r.get("captions_through"))
        if k >= 2 and s["captions_pct"] >= 50:
            learn.add_study_lesson(f"{s['captions_pct']}% of studied Shorts keep captions on the whole time.", "captions_on", {}, k)
            n += 1
    if s.get("cuts_per_10s") is not None and s["cuts_per_10s"] >= 1.5:
        k = sum(1 for r in rows if (r.get("cuts_per_10s") or 0) >= 1.5)
        if k >= 2:
            learn.add_study_lesson(f"Fast pacing wins: about {s['cuts_per_10s']} cuts per 10 s - add punch-ins/zooms between cuts.",
                                   "pace", {"w_motion": 0.04}, k)
            n += 1
    return n


def read_journal(n=50):
    return list(reversed(_read_jsonl(JOURNAL)))[:n]


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Clip Farmer study tools (analysis only)")
    ap.add_argument("--urls", nargs="*", help="channel or Short URLs to study")
    ap.add_argument("--session", type=int, default=0, help="run one study-mode session of N videos")
    ap.add_argument("--limit", type=int, default=12)
    a = ap.parse_args()
    if a.urls:
        study_urls(a.urls, limit=a.limit)
    if a.session:
        study_session(max_videos=a.session, force=True)
