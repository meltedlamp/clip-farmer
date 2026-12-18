"""Clip Farmer tools: the ONLY things the AI can do. Each wraps existing uploader code
(clipper package, post.py, prefetch.py). No shell, no arbitrary files, no Instagram.

Posting rules enforced here (not by the AI): typed 'Post? y/n' confirmation unless --yes, YouTube daily cap
per channel, YouTube quota (1600 units per upload of 10,000), never the same moment twice, --no-post blocks
every upload/post."""
import csv
import inspect
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = Path(os.environ.get("CLIPFARMER_UPLOADER") or HERE.parent).resolve()
sys.path.insert(0, str(BASE))
DATA = HERE / "data"
DATA.mkdir(exist_ok=True)
CANDS = DATA / "candidates.json"
UPLOADS = DATA / "uploads.csv"

from clipper import util, layout as L, captions as C, moments as M, transcribe as T, auth  # noqa: E402
from clipper import pipeline  # noqa: E402
import common  # noqa: E402
import effects  # noqa: E402

USER = None          # the logged-in users.User (None = old single-user behaviour)
OWNER_ONLY_TOOLS = ("phone_post", "phone_prefetch")     # phone uploader: owner profile only


def configure_user(user):
    """Point Clip Farmer's data at this user's own folders (the owner 'melted' keeps the original places).
    Call once, before Ctx()."""
    global USER, DATA, CANDS, UPLOADS
    USER = user
    if user is None or user.legacy:
        return
    DATA = user.data_dir
    DATA.mkdir(parents=True, exist_ok=True)
    CANDS = DATA / "candidates.json"
    UPLOADS = DATA / "uploads.csv"
    d = user.clip_dir
    util.CLIP_DIR = d
    util.READY, util.WORK, util.PREVIEW, util.SHOTS = d / "ready", d / "work", d / "preview", d / "screens"
    util.STATE = d / "state.json"
    util.POSTED_CSV = d / "posted_platforms.csv"
    util.ensure_dirs()


def tools_for_user():
    """The tool list the AI sees: non-owner profiles do not get the phone tools."""
    if USER is not None and not USER.owner:
        keep = [t for t in TOOLS if t["function"]["name"] not in OWNER_ONLY_TOOLS]
        return json.loads(json.dumps(keep).replace("Aman", "the user"))
    return TOOLS

GAME_ALIASES = {
    "gta 6": "grand theft auto vi", "gta6": "grand theft auto vi", "gta vi": "grand theft auto vi",
    "gta 5": "grand theft auto v", "gta5": "grand theft auto v", "gta v": "grand theft auto v",
    "gta": "grand theft auto", "cod": "call of duty", "codm": "call of duty", "warzone": "call of duty",
    "mc": "minecraft", "bgmi": "battlegrounds", "pubg": "battlegrounds", "r6": "rainbow six", "ff": "free fire",
    "fn": "fortnite", "val": "valorant",
}
UNITS_PER_UPLOAD = 1600
DAILY_UNITS = 10000


def pacific_date():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
    except Exception:
        return (datetime.now(timezone.utc) - timedelta(hours=8)).date().isoformat()


class ToolError(Exception):
    pass


class Ctx:
    def __init__(self, channel=None, yes=False, no_post=False, say=print, ask=input):
        self.user = USER
        self.isolated = bool(USER is not None and not USER.legacy)
        self.trace = []               # tool calls of the current prompt (for history.jsonl)
        self.cfg, self.c = util.load_cfg()
        if self.isolated:
            self.cfg = dict(self.cfg)
            self.cfg["cookies_file"] = ""       # never use the owner's browser cookies for another profile
        self.yes = yes
        self.no_post = no_post
        self.post_asked = False       # set per prompt: did Aman actually ask to post/upload?
        self.say = say
        self.ask = ask
        cfile = USER.channels_file if USER is not None else HERE / "channels.json"
        self.channels = json.loads(cfile.read_text(encoding="utf-8-sig"))
        self.channels.setdefault("channels", {})
        self.channel = None
        if self.isolated:
            self._park_youtube_env()
            want = channel or self.channels.get("default")
            if want and want in self.channels["channels"]:
                self.set_channel(want)
            elif channel:
                raise ToolError(f"channel '{channel}' is not set up for {USER.name}. Add it with:  clipfarmer.bat --channel {channel} --auth")
        else:
            self.set_channel(channel or self.channels.get("default", "melted"))

    # ---------------------------------------------------------------- channels
    def _park_youtube_env(self):
        """Isolated profiles must never fall back to the uploader's own token_youtube.json."""
        os.environ["YT_TOKEN_FILE"] = str(BASE / USER.rel_to_uploader("token_youtube_none.json"))
        os.environ["YT_CLIENT_FILE"] = str(BASE / USER.rel_to_uploader("client_secret_none.json"))
        _patch_auth_env()

    def set_channel(self, name):
        chs = self.channels["channels"]
        if self.isolated:
            if name not in chs:
                raise ToolError(f"channel '{name}' is not set up for {USER.name}")
            self.channel = name
            ch = chs[name]
            os.environ["YT_TOKEN_FILE"] = str(BASE / ch["token_file"])
            os.environ["YT_CLIENT_FILE"] = str(BASE / ch["client_file"])
            _patch_auth_env()
            return ch
        if name not in chs:
            # unknown name -> convention token_youtube_<name>.json / client_secret_<name>.json
            chs[name] = {"token_file": f"token_youtube_{name}.json", "client_file": f"client_secret_{name}.json",
                         "daily_cap": 3, "uses_main_project": False}
        self.channel = name
        ch = chs[name]
        if ch.get("uses_main_project") and name == self.channels.get("default", "melted"):
            for k in ("YT_TOKEN_FILE", "YT_CLIENT_FILE"):
                if os.environ.get("CLIPFARMER_SET_" + k):
                    os.environ.pop(k, None)
                    os.environ.pop("CLIPFARMER_SET_" + k, None)
        else:
            # same env overrides the uploader's clipper\auth.py understands
            for k, f in (("YT_TOKEN_FILE", ch["token_file"]), ("YT_CLIENT_FILE", ch["client_file"])):
                if not os.environ.get(k) or os.environ.get("CLIPFARMER_SET_" + k):
                    os.environ[k] = str(BASE / f)
                    os.environ["CLIPFARMER_SET_" + k] = "1"
        _patch_auth_env()
        return ch

    def ch(self):
        if self.channel is None:
            raise ToolError("no YouTube channel is set up for this profile yet. Run:  clipfarmer.bat --channel NAME --auth")
        return self.channels["channels"][self.channel]

    def pick_channel(self, name):
        """Channel asked for by the AI: only names listed in channels.json count (the AI cannot invent one)."""
        if not name:
            return
        n = str(name).strip().lower()
        for k in self.channels["channels"]:
            if k.lower() == n or k.lower() in n:
                if k != self.channel:
                    self.set_channel(k)
                return


_ORIG = {}


def _patch_auth_env():
    """If this copy of clipper\\auth.py does not read YT_TOKEN_FILE / YT_CLIENT_FILE itself, honour them here
    (in memory only; no uploader file is changed)."""
    try:
        src = inspect.getsource(auth)
    except Exception:
        src = ""
    if "YT_TOKEN_FILE" in src:
        return
    if not _ORIG:
        _ORIG["tok"], _ORIG["cli"] = auth.yt_token_file, auth.yt_client_file

    def tok(c):
        v = os.environ.get("YT_TOKEN_FILE")
        return (util.BASE / v) if v else _ORIG["tok"](c)

    def cli(c):
        v = os.environ.get("YT_CLIENT_FILE")
        return (util.BASE / v) if v else _ORIG["cli"](c)
    auth.yt_token_file, auth.yt_client_file = tok, cli


# ---------------------------------------------------------------- helpers
def load_cands():
    try:
        return json.loads(CANDS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_cands(d):
    CANDS.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")


def handle_for(name):
    return re.sub(r"[^a-z0-9_]", "", (name or "").lower())


def source_for(c, streamer, platform="twitch"):
    h = handle_for(streamer)
    for s in c.get("sources", []):
        if h in (handle_for(s["name"]), handle_for(s["handle"])):
            return dict(s)
    return {"name": streamer, "handle": h, "platform": platform, "kind": "gaming", "game": "", "tags": []}


def norm_game(g):
    g = (g or "").lower().strip()
    return GAME_ALIASES.get(g, g)


def game_match(want, cats):
    w = norm_game(want)
    if not w:
        return True
    for cat in cats or []:
        cl = cat.lower()
        if cl == w or (w in cl and (w != "grand theft auto" or True)):
            if w == "grand theft auto v" and "grand theft auto vi" in cl:
                continue
            return True
    return False


def ready_json(stem):
    stem = str(stem or "").strip()
    jf = util.READY / f"{stem}.json"
    if not jf.exists():
        # small models sometimes pass the clip_id (c3) instead of the stem: map it to its Short
        f = load_cands().get(stem)
        if f:
            pre = f"{f['platform'].lower()}:{f['video_id']}:"
            hits = [d for d in pipeline.ready_clips() if str(d.get("key", "")).startswith(pre)]
            if hits:
                hits.sort(key=lambda d: d.get("created", ""))
                jf = util.READY / f"{hits[-1]['stem']}.json"
    if not jf.exists():
        raise ToolError(f"no ready clip called '{stem}'. Use the stem from render_short or list_ready.")
    return jf, json.loads(jf.read_text(encoding="utf-8"))


def save_ready(jf, d):
    jf.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    (util.READY / f"{d['stem']}.captions.txt").write_text(pipeline._caps_text(d), encoding="utf-8")


def yt_quota_file(ctx):
    if ctx.ch().get("uses_main_project"):
        return util.CLIP_DIR / "quota_youtube.json"
    return util.CLIP_DIR / f"quota_youtube_{ctx.channel}.json"


def yt_quota(ctx):
    q = {}
    try:
        q = json.loads(yt_quota_file(ctx).read_text(encoding="utf-8"))
    except Exception:
        pass
    if q.get("date") != pacific_date():
        q = {"date": pacific_date(), "units": 0, "exhausted": False}
    return q


def uploads_today(ctx):
    n = 0
    if UPLOADS.exists():
        with open(UPLOADS, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("channel") == ctx.channel and r.get("pacific_date") == pacific_date():
                    n += 1
    if ctx.ch().get("uses_main_project"):
        n = max(n, int(yt_quota(ctx).get("units", 0)) // UNITS_PER_UPLOAD)
    return n


def confirm(ctx, heading, lines):
    ctx.say("")
    ctx.say("=" * 64)
    ctx.say("  " + heading)
    ctx.say("=" * 64)
    for ln in lines:
        ctx.say(ln)
    ctx.say("-" * 64)
    if ctx.yes:
        ctx.say("  --yes was given, so posting without asking.")
        return True
    if not sys.stdin or not sys.stdin.isatty():
        ctx.say("  Not posting: no keyboard to confirm on (run it in a normal window, or add --yes).")
        return False
    try:
        a = ctx.ask("  Post? y/n: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return a in ("y", "yes")


def _stream(ctx, cmd, timeout, env=None, prefix="   | "):
    t0 = time.time()
    tail = []
    p = subprocess.Popen([str(x) for x in cmd], cwd=str(BASE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace", env=env)
    try:
        for line in p.stdout:
            line = auth.redact(line.rstrip())
            ctx.say(prefix + line)
            tail.append(line)
            tail = tail[-25:]
            if time.time() - t0 > timeout:
                p.kill()
                tail.append("stopped: took too long")
                break
        p.wait(timeout=30)
    except Exception:
        p.kill()
    return p.returncode, tail


# ================================================================== tools
def t_youtube_status(ctx, channel=None):
    ctx.pick_channel(channel)
    if ctx.channel is None:
        return {"channel": None, "signed_in": False,
                "login": "No YouTube channel is set up for this profile yet. Run: clipfarmer.bat --channel NAME --auth",
                "uploads_today": 0, "uploads_left_today": 0, "ready_clips": len(pipeline.ready_clips()),
                "posting_blocked_this_run": ctx.no_post}
    try:
        ok, msg = auth.yt_check(ctx.c)
    except Exception as ex:
        ok, msg = False, auth.redact(f"{type(ex).__name__}: {ex}")
    q = yt_quota(ctx)
    cap = int(ctx.ch().get("daily_cap", 3))
    done = uploads_today(ctx)
    left_q = max(0, (DAILY_UNITS - int(q["units"])) // UNITS_PER_UPLOAD)
    return {"channel": ctx.channel, "signed_in": ok, "login": msg,
            "uploads_today": done, "daily_cap": cap, "uploads_left_today": 0 if q.get("exhausted") else max(0, min(cap - done, left_q)),
            "quota_units_used": q["units"], "quota_units_per_day": DAILY_UNITS,
            "quota_resets": "midnight Pacific (about 1:30 PM IST)",
            "ready_clips": len(pipeline.ready_clips()), "posting_blocked_this_run": ctx.no_post}


def _twitch_list(ctx, handle, rng, n):
    url = f"https://www.twitch.tv/{handle}/clips?filter=clips&range={rng}"
    r = util.run(util.ytdlp_cmd(ctx.cfg, "--flat-playlist", "-J", "--playlist-end", str(n), url), 180)
    if r.returncode != 0 or not r.stdout.strip():
        raise ToolError("could not list Twitch clips: " + auth.redact((r.stderr or "")[-200:]))
    return json.loads(r.stdout).get("entries") or []


def _twitch_details(ctx, url):
    try:
        d = util.ytdlp_json(ctx.cfg, url, timeout=60)
        return d.get("categories") or [], d.get("channel") or ""
    except Exception:
        return [], ""


def t_find_clips(ctx, streamer, game="", count=5, period="7d", source="twitch", keyword=""):
    count = max(1, min(int(count or 5), 10))
    src = source_for(ctx.c, streamer, source)
    cands = load_cands()
    found = []
    lo, hi = M._clip_bounds(ctx.c)
    posted = util.posted_keys("youtube")
    if source == "twitch":
        ranges = {"24h": "24hr", "24hr": "24hr", "day": "24hr", "7d": "7d", "week": "7d", "30d": "30d", "month": "30d", "all": "all"}
        rng = ranges.get(str(period).lower(), "7d")
        order = ["24hr", "7d", "30d", "all"]
        tried = order[order.index(rng):]
        for rg in tried:
            ctx.say(f"   searching Twitch clips of {src['handle']} ({rg})...")
            entries = _twitch_list(ctx, src["handle"], rg, max(20, count * 6))
            entries = [e for e in entries if lo <= float(e.get("duration") or 0) <= hi]
            if keyword:
                entries = [e for e in entries if keyword.lower() in (e.get("title") or "").lower()] or entries
            entries.sort(key=lambda e: -(e.get("view_count") or 0))
            if game:
                ctx.say(f"   checking which clips are {game}...")
                with ThreadPoolExecutor(8) as ex:
                    det = list(ex.map(lambda e: _twitch_details(ctx, e.get("url")), entries[:count * 5]))
                pairs = [(e, d) for e, d in zip(entries, det) if game_match(game, d[0])]
            else:
                pairs = [(e, ([], "")) for e in entries]
            for e, (cats, chn) in pairs:
                key = f"twitch:{e['id']}:0"
                if key in posted or any(x["key"] == key for x in found):
                    continue
                found.append({"key": key, "platform": "Twitch", "video_id": str(e["id"]), "url": e.get("url"),
                              "title": e.get("title") or "", "views": int(e.get("view_count") or 0),
                              "duration": float(e.get("duration") or 0), "game": (cats or [src.get("game", "")])[0],
                              "streamer": src["name"], "handle": src["handle"], "is_clip": True, "start": 0.0,
                              "kind": src.get("kind", "gaming")})
                if len(found) >= count:
                    break
            if len(found) >= count:
                break
    elif source == "youtube":
        q = " ".join(x for x in (streamer, game, keyword, "stream") if x)
        ctx.say(f"   searching YouTube for '{q}'...")
        r = util.run(util.ytdlp_cmd(ctx.cfg, "--flat-playlist", "-J", f"ytsearch{count * 4}:{q}"), 180)
        if r.returncode != 0 or not r.stdout.strip():
            raise ToolError("YouTube search failed: " + auth.redact((r.stderr or "")[-200:]))
        for e in json.loads(r.stdout).get("entries") or []:
            if not e.get("id") or e.get("live_status") == "is_live":
                continue
            dur = float(e.get("duration") or 0)
            if dur and dur < lo:
                continue
            key = f"youtube:{e['id']}:0"
            if key in posted:
                continue
            found.append({"key": key, "platform": "YouTube", "video_id": e["id"],
                          "url": f"https://www.youtube.com/watch?v={e['id']}", "title": e.get("title") or "",
                          "views": int(e.get("view_count") or 0), "duration": dur, "game": game,
                          "channel": e.get("channel") or e.get("uploader") or "", "streamer": src["name"],
                          "handle": src["handle"], "is_clip": bool(dur and dur <= hi), "start": 0.0,
                          "kind": src.get("kind", "gaming")})
            if len(found) >= count:
                break
    else:
        raise ToolError("source must be twitch or youtube")
    out = []
    n0 = max([int(k[1:]) for k in cands if k[1:].isdigit()] + [0])
    for i, f in enumerate(found, 1):
        cid = f"c{n0 + i}"
        cands[cid] = f
        out.append({"clip_id": cid, "title": f["title"], "views": f["views"], "seconds": round(f["duration"]),
                    "game": f["game"], "url": f["url"]})
    save_cands(cands)
    if not out:
        return {"clips": [], "note": f"no new clips found for {streamer} {game}".strip()}
    return {"clips": out, "note": "use the clip_id with render_short"}


def _moment(ctx, cid, start=None, duration=None):
    cands = load_cands()
    if cid not in cands:
        raise ToolError(f"unknown clip_id '{cid}'. Run find_clips first.")
    f = cands[cid]
    src = source_for(ctx.c, f["streamer"], f["platform"].lower())
    src["game"] = f.get("game") or src.get("game", "")
    lo, hi = M._clip_bounds(ctx.c)
    if f["platform"] == "YouTube" and not f["is_clip"] and start is None:
        ctx.say("   long video: finding its most replayed / loudest moment...")
        ms = M.heatmap_moments(ctx.cfg, ctx.c, src, {"id": f["video_id"]}, n=1)
        if not ms:
            ms = M.audio_moments(ctx.cfg, ctx.c, src, {"id": f["video_id"], "duration": f["duration"],
                                                         "title": f["title"]}, n=1)
        if not ms:
            raise ToolError("could not find a good moment in that video; give start= seconds")
        m = ms[0]
        m.streamer, m.handle = f["streamer"], f["handle"]
        return m, f
    if start is not None:
        st = float(start)
        dur = float(duration or ctx.c["clip_seconds"].get("target", 35))
        dur = max(lo, min(dur, hi))
        is_clip = False
    else:
        st, dur, is_clip = 0.0, min(f["duration"] or hi, hi), f["is_clip"]
    link = f["url"] if f["platform"] == "Twitch" or not st else f"{f['url']}&t={int(st)}s"
    m = M.Moment(key=f"{f['platform'].lower()}:{f['video_id']}:{int(st)}", streamer=f["streamer"], handle=f["handle"],
                 platform=f["platform"], kind=f.get("kind", "gaming"), game=f.get("game", ""), video_id=f["video_id"],
                 video_url=f["url"], link=link, title=f["title"], vod_title=f["title"], start=st, end=st + dur,
                 method="clipfarmer", score=float(f.get("views", 0)), is_clip=is_clip, views=int(f.get("views", 0)),
                 src=src)
    return m, f


def t_download_clip(ctx, clip_id, start=None, duration=None):
    m, f = _moment(ctx, clip_id, start, duration)
    stem = util.slug(f"{m.platform.lower()}_{m.video_id}_{int(m.start)}", 60)
    ctx.say(f"   downloading {m.link} ...")
    path, pad = pipeline.download_moment(ctx.cfg, ctx.c, m, stem)
    return {"clip_id": clip_id, "file": str(path), "size_mb": round(Path(path).stat().st_size / 1e6, 1),
            "note": "render_short will use this download"}


def t_render_short(ctx, clip_id, effect="none", caption="", start=None, duration=None):
    effect = (effect or "none").lower()
    if effect in ("evil", "villain-arc", "villain_arc"):
        effect = "villain"
    if effect in ("scary", "horror-meme", "horror_meme", "meme"):
        effect = "horror"
    if effect not in ("none", "villain", "horror"):
        raise ToolError("effect must be none, villain or horror")
    m, f = _moment(ctx, clip_id, start, duration)
    if m.key in util.posted_keys("youtube"):
        raise ToolError("that moment was already posted on YouTube; pick another clip")
    base = util.slug(f"{m.platform.lower()}_{m.video_id}_{int(m.start)}", 60)
    stem = base if effect == "none" else f"{base}_{effect}"
    t0 = time.time()
    ctx.say(f"   1/4 downloading {m.link}")
    src_file, pad = pipeline.download_moment(ctx.cfg, ctx.c, m, base)
    out = util.READY / f"{stem}.mp4"
    try:
        _, _, srcdur = L.probe(ctx.cfg, src_file)
        dur = (m.end - m.start) if not m.is_clip else srcdur
        dur = max(1.0, min(dur, srcdur - pad, 60.0))
        ctx.say("   2/4 finding the facecam and planning the layout")
        plan = L.plan_layout(ctx.cfg, ctx.c, m.src, src_file)
        ctx.say(f"   3/4 rendering 1080x1920 ({plan['mode']}: {plan.get('reason', '')})")
        L.render(ctx.cfg, ctx.c, plan, src_file, out, ss=pad, dur=dur)
    finally:
        try:
            Path(src_file).unlink()
        except OSError:
            pass
    fx = None
    if effect != "none":
        ctx.say(f"   4/4 adding the {effect} look (grade, zoom, shake, flash, caption)")
        fx = effects.apply(util.ffmpeg(ctx.cfg), out, out, effect, dur, caption=caption or None)
    else:
        ctx.say("   4/4 no extra effect")
    shot = util.READY / f"{stem}.jpg"
    L.screenshot(ctx.cfg, out, shot, t=min(3, dur / 2))
    md = m.to_dict()
    tr = {"text": "", "language": None, "segments": [], "ok": False, "note": "not transcribed yet"}
    caps = C.all_for(md, tr, ctx.c, ("youtube",))
    meta = {"stem": stem, "key": m.key, "file": str(out), "screenshot": str(shot),
            "created": datetime.now().isoformat(timespec="seconds"), "targets": ["youtube"], "moment": md,
            "layout": {k: v for k, v in plan.items() if k != "face"},
            "transcript": {"text": "", "language": None, "note": tr["note"]}, "captions": caps,
            "duration": round(dur, 1), "size_mb": round(out.stat().st_size / 1e6, 1),
            "effect": fx, "made_by": "clipfarmer"}
    jf = util.READY / f"{stem}.json"
    save_ready(jf, meta)
    return {"stem": stem, "seconds": round(dur, 1), "layout": plan["mode"], "effect": effect,
            "size_mb": meta["size_mb"], "auto_title": caps["youtube"]["title"], "took_s": round(time.time() - t0),
            "next": "transcribe (optional) then write_metadata"}


def t_transcribe(ctx, stem):
    jf, d = ready_json(stem)
    stem = d["stem"]
    ctx.say("   transcribing speech on this PC (faster-whisper, may take a minute)...")
    tr = T.transcribe(ctx.cfg, ctx.c, d["file"])
    d["transcript"] = {"text": tr["text"], "language": tr["language"], "note": tr["note"]}
    d["captions"] = C.all_for(d["moment"], tr, ctx.c, ("youtube",))
    save_ready(jf, d)
    return {"stem": stem, "said": tr["text"][:600] or "(no clear speech)", "note": tr["note"],
            "auto_title": d["captions"]["youtube"]["title"]}


def _clean_tag(t):
    return re.sub(r"[^0-9A-Za-z_]", "", str(t).lstrip("#"))


def fit_title(title, m):
    t = re.sub(r"\s+", " ", (title or "").replace("#shorts", "").strip())
    notes = []
    if len(t) > 70:
        t = C.trim(t, 70)
        notes.append("title cut to 70 chars")
    if len(t) < 40:
        game = (m.get("game") or "").replace("Grand Theft Auto VI", "GTA 6").replace("Grand Theft Auto V", "GTA 5")
        streamer = m["streamer"]
        for extra in ([f" in {game}"] if game and game.lower() not in t.lower() else []) + \
                     ([f" - {streamer}"] if streamer.lower() not in t.lower() else []) + \
                     ([] if re.search(r"[\U0001F300-\U0001FAFF]", t) else [" 😱"]) + [" on stream", " (live)"]:
            if len(t) < 40 and len(t + extra) <= 70:
                t += extra
        notes.append("title was short, padded")
    return t, notes


def t_write_metadata(ctx, stem, title="", hashtags=None, hook=""):
    jf, d = ready_json(stem)
    stem = d["stem"]
    m = d["moment"]
    auto = d["captions"].get("youtube") or C.youtube(m, {"text": "", "segments": []}, ctx.c)
    t, notes = fit_title(title or auto["title"], m)
    if isinstance(hashtags, str):
        hashtags = re.split(r"[\s,]+", hashtags)
    tags = [_clean_tag(h) for h in (hashtags or []) if _clean_tag(h)]
    game = (m.get("game") or "")
    gtag = {"grand theft auto vi": "gta6", "grand theft auto v": "gta5"}.get(game.lower(), _clean_tag(game).lower())
    base = ["shorts", _clean_tag(m["streamer"]).lower()] + ([gtag] if gtag else [])
    merged = []
    for h in base + tags + (auto.get("hashtags") or []):
        hl = h.lower()
        if hl and hl not in [x.lower() for x in merged]:
            merged.append(h)
    merged = merged[:15]
    credit = C.credit_line(m)
    desc = [t, ""]
    if hook:
        desc += [hook.strip()[:200], ""]
    desc += [credit, "All rights belong to the original creator – go support them!", "",
             " ".join("#" + h for h in merged[:3])]
    if len(merged) > 3:
        desc.append(" ".join("#" + h for h in merged[3:]))
    yt_tags = []
    for k in [m["streamer"], f"{m['streamer']} clips", game, gtag, "shorts", "gaming", "stream clip", "funny moments"] + merged:
        k = (k or "").replace("#", "").strip()
        if k and k.lower() not in [x.lower() for x in yt_tags]:
            yt_tags.append(k)
    yt_tags = yt_tags[:15]
    d["captions"]["youtube"] = {"title": t, "description": "\n".join(desc), "hashtags": merged, "yt_tags": yt_tags}
    save_ready(jf, d)
    return {"stem": stem, "title": t, "title_chars": len(t), "hashtags": len(merged),
            "description": "\n".join(desc), "notes": notes or ["ok"], "music": "none added (no copyright risk)"}


def t_preview_sheet(ctx, stem):
    jf, d = ready_json(stem)
    stem = d["stem"]
    out = util.READY / f"{stem}.sheet.jpg"
    dur = float(d.get("duration") or 30)
    fps = max(0.1, 6.0 / max(dur, 1))
    r = util.run([util.ffmpeg(ctx.cfg), "-y", "-v", "error", "-i", d["file"], "-vf",
                  f"fps={fps:.4f},scale=270:480,tile=6x1", "-frames:v", "1", str(out)], 120)
    if r.returncode != 0 or not out.exists():
        raise ToolError("could not make the preview: " + (r.stderr or "")[-200:])
    if os.name == "nt" and not ctx.yes:
        try:
            os.startfile(str(out))          # opens in the Photos app so Aman can look
        except Exception:
            pass
    return {"stem": stem, "preview": str(out), "note": "6 frames side by side; opened on screen"}


def t_list_ready(ctx):
    posted = util.posted_keys("youtube")
    rows = []
    for d in pipeline.ready_clips():
        y = d.get("captions", {}).get("youtube", {})
        rows.append({"stem": d["stem"], "streamer": d["moment"]["streamer"], "seconds": d.get("duration"),
                     "title": y.get("title", ""), "posted_on_youtube": d["key"] in posted,
                     "effect": (d.get("effect") or {}).get("style", "none")})
    return {"ready": rows[:25], "count": len(rows), "free_disk_gb": round(common.free_gb(util.CLIP_DIR), 1)}


def _record_upload(ctx, d, vid, privacy):
    new = not UPLOADS.exists()
    with open(UPLOADS, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["timestamp", "pacific_date", "channel", "stem", "key", "video_id", "privacy", "title"])
        w.writerow([datetime.now().isoformat(timespec="seconds"), pacific_date(), ctx.channel, d["stem"], d["key"],
                    vid, privacy, d["captions"]["youtube"]["title"]])
    util.append_posted({"timestamp": datetime.now().isoformat(timespec="seconds"), "platform": "youtube", "key": d["key"],
                        "status": "posted", "title": d["captions"]["youtube"]["title"],
                        "source_url": d["moment"].get("link", ""), "file": d["file"], "post_id": vid,
                        "note": f"clipfarmer channel={ctx.channel} privacy={privacy}"})


def t_upload_youtube(ctx, stem, privacy="public", channel=None):
    if ctx.no_post:
        raise ToolError("posting is switched off for this run (--no-post). Nothing was uploaded.")
    if not ctx.post_asked:
        raise ToolError("Aman did not ask to post in this message, so nothing was uploaded. Ask him first.")
    ctx.pick_channel(channel)
    privacy = (privacy or "public").lower()
    if privacy not in ("public", "unlisted", "private"):
        raise ToolError("privacy must be public, unlisted or private")
    jf, d = ready_json(stem)
    y = d.get("captions", {}).get("youtube")
    if not y or not y.get("title"):
        raise ToolError("write_metadata first")
    if d["key"] in util.posted_keys("youtube"):
        raise ToolError("this moment is already on YouTube (no double posts)")
    cap = int(ctx.ch().get("daily_cap", 3))
    done = uploads_today(ctx)
    if done >= cap:
        raise ToolError(f"daily cap reached for {ctx.channel}: {done}/{cap} today. Try again after the reset (about 1:30 PM IST).")
    q = yt_quota(ctx)
    if q.get("exhausted") or q["units"] + UNITS_PER_UPLOAD > DAILY_UNITS:
        raise ToolError(f"YouTube quota used up today ({q['units']}/{DAILY_UNITS} units).")
    ok, msg = auth.yt_check(ctx.c)
    if not ok:
        raise ToolError("YouTube is not signed in: " + msg)
    lines = [f"  Channel : {ctx.channel}   ({msg})", f"  Privacy : {privacy.upper()}",
             f"  File    : {d['file']}  ({d.get('duration')} s, {d.get('size_mb')} MB)",
             f"  Title   : {y['title']}", "  Description:"] + ["    " + ln for ln in y["description"].splitlines()] + \
            [f"  Uploads today: {done}/{cap}   quota after: {q['units'] + UNITS_PER_UPLOAD}/{DAILY_UNITS}"]
    if not confirm(ctx, f"CLIP FARMER wants to upload a YouTube Short ({privacy})", lines):
        return {"uploaded": False, "note": "Aman said no (or no confirmation). Nothing was uploaded."}
    from clipper import api_adapters
    from googleapiclient.http import MediaFileUpload
    from googleapiclient.errors import HttpError
    c = dict(ctx.c)
    adapter = api_adapters.YouTubeApiAdapter(ctx.cfg, c)
    adapter.quota_file = yt_quota_file(ctx)
    body = adapter.build_body({"title": y["title"], "description": y["description"], "yt_tags": y.get("yt_tags", [])})
    body["status"]["privacyStatus"] = privacy
    body["status"].pop("publishAt", None)
    body["status"]["selfDeclaredMadeForKids"] = False
    adapter.quota_ok()
    yt = adapter._service()
    ctx.say("   uploading...")
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(d["file"]), chunksize=8 * 1024 * 1024, resumable=True,
                                                        mimetype="video/mp4"))
    resp, retry = None, 0
    while resp is None:
        try:
            status, resp = req.next_chunk()
            if status:
                ctx.say(f"   {int(status.progress() * 100)}%")
        except HttpError as ex:
            reason = ""
            try:
                reason = json.loads(ex.content.decode("utf-8", "replace"))["error"]["errors"][0]["reason"]
            except Exception:
                pass
            if ex.resp.status in adapter.RETRY_STATUS and retry < 6:
                retry += 1
                time.sleep(min(60, 2 ** retry))
                continue
            if reason in ("quotaExceeded", "uploadLimitExceeded", "dailyLimitExceeded", "rateLimitExceeded"):
                adapter._add_units(exhausted=True)
                raise ToolError(f"YouTube refused: {reason} (quota/limit). Try after the reset.")
            raise ToolError(f"YouTube error {ex.resp.status} {reason}: {auth.redact(ex.content[:200])}")
        except (OSError, ConnectionError) as ex:
            retry += 1
            if retry > 6:
                raise ToolError("upload kept failing (network)")
            time.sleep(min(60, 2 ** retry))
    adapter._add_units()
    vid = resp["id"]
    _record_upload(ctx, d, vid, privacy)
    return {"uploaded": True, "channel": ctx.channel, "privacy": privacy, "video_id": vid,
            "link": f"https://www.youtube.com/shorts/{vid}",
            "next": "do not delete the local file; the user is asked and they decide"}


def _adb_connected(ctx):
    try:
        adb = common.find_tool(ctx.cfg, "adb")
    except Exception:
        return False, "adb not found"
    r = common.run([adb, "devices"], timeout=20)
    for ln in (r.stdout or "").splitlines():
        if ln.startswith(ctx.cfg.get("udid", "")) and ln.strip().endswith("device"):
            return True, "phone connected"
    return False, "phone not connected over USB (or USB debugging not allowed)"


def _phone_today(ctx):
    p = BASE / "posted.csv"
    try:
        p = common.POSTED_CSV
    except Exception:
        pass
    if not Path(p).exists():
        return 0
    today = datetime.now().strftime("%Y-%m-%d")
    with open(p, encoding="utf-8", newline="") as f:
        return sum(1 for r in csv.DictReader(f) if r.get("timestamp", "").startswith(today) and r.get("status") == "posted")


def _appium_up(ctx):
    import urllib.request
    try:
        with urllib.request.urlopen(ctx.cfg["appium_url"].rstrip("/") + "/status", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def t_phone_post(ctx, count=1, dry_run=False, check_only=False):
    count = max(1, min(int(count or 1), 3))
    ok, why = _adb_connected(ctx)
    ready = [v for v in ctx.cfg["paths"]["ready"].glob("*.mp4") if v.with_suffix(".txt").exists()]
    cap = int(ctx.cfg.get("daily_cap", 3))
    today = _phone_today(ctx)
    info = {"phone": why, "phone_queue": len(ready), "posted_today": today, "daily_cap": cap}
    if check_only:
        return info
    if not ok:
        raise ToolError("Posting needs the phone: " + why)
    if not ready:
        raise ToolError("the phone queue (ready folder) is empty; run phone_prefetch first")
    if not dry_run:
        if ctx.no_post:
            raise ToolError("posting is switched off for this run (--no-post).")
        if not ctx.post_asked:
            raise ToolError("Aman did not ask to post in this message, so nothing was posted.")
        if today + count > cap:
            raise ToolError(f"Phone daily cap: {today}/{cap} posted today")
        first = sorted(ready, key=lambda v: v.stat().st_mtime)[:count]
        lines = [f"  Phone: {why}"] + [f"  {v.name}\n    caption: {v.with_suffix('.txt').read_text(encoding='utf-8').strip()}" for v in first]
        if not confirm(ctx, f"CLIP FARMER wants to post {count} clip(s) to the phone", lines):
            return {"posted": False, "note": "Aman said no. Nothing was posted."}
    if not _appium_up(ctx):
        bat = BASE / "start_appium.bat"
        if os.name == "nt" and bat.exists():
            ctx.say("   starting Appium...")
            subprocess.Popen(["cmd", "/c", "start", "Appium", "/min", "cmd", "/c", str(bat)], cwd=str(BASE))
            for _ in range(30):
                time.sleep(2)
                if _appium_up(ctx):
                    break
        if not _appium_up(ctx):
            raise ToolError("Appium is not running; double-click start_appium.bat and try again")
    cmd = [sys.executable, BASE / "post.py", "--count", str(count)] + (["--dry-run"] if dry_run else [])
    code, tail = _stream(ctx, cmd, timeout=1800)
    return {"exit_code": code, "dry_run": dry_run, "last_lines": tail[-8:]}


def t_phone_prefetch(ctx, n=3):
    n = max(1, min(int(n or 3), 10))
    code, tail = _stream(ctx, [sys.executable, BASE / "prefetch.py", str(n)], timeout=3600)
    return {"exit_code": code, "last_lines": tail[-8:]}


def t_trending(ctx, refresh=True):
    import trends
    board = trends.ensure(refresh=bool(refresh), say=ctx.say)
    return {"checked": board.get("checked"), "clips": board.get("clips") or [],
            "history": (board.get("history") or [])[-5:], "text": trends.list_text(board)}


def t_prescribe(ctx):
    import trends
    board = trends.ensure(refresh=True, say=ctx.say)
    top = (board.get("clips") or [None])[0]
    return {"text": trends.prescription_text(board), "top": top}


def t_cleanup_posted(ctx, stem=""):
    return {"deleted_files": 0,
            "note": "Clip Farmer does not delete local clips. If a clip is already uploaded, or it has sat unuploaded for 2 days, the user is asked and they decide."}


# ================================================================== schema
def _fn(name, desc, props, req=()):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": list(req)}}}


S, I, B = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
NUM = {"type": "number"}

TOOLS = [
    _fn("youtube_status", "YouTube login, uploads today, quota left, ready clips. Leave channel empty unless Aman named one.", {"channel": S}),
    _fn("find_clips", "Find a streamer's most-viewed recent clips. Returns clip_ids.",
        {"streamer": S, "game": {"type": "string", "description": "e.g. GTA 6, Fortnite. Optional"},
         "count": I, "period": {"type": "string", "enum": ["24h", "7d", "30d", "all"], "description": "default 7d (use 7d for trending)"},
         "source": {"type": "string", "enum": ["twitch", "youtube"]}, "keyword": S}, ["streamer"]),
    _fn("download_clip", "Download a found clip (optional, render_short downloads by itself).",
        {"clip_id": S, "start": NUM, "duration": NUM}, ["clip_id"]),
    _fn("render_short", "Make a 9:16 Short from a clip_id: gameplay top, facecam bottom. effect villain or horror adds the edit look.",
        {"clip_id": S, "effect": {"type": "string", "enum": ["none", "villain", "horror"]},
         "caption": {"type": "string", "description": "big meme text, optional"}, "start": NUM, "duration": NUM}, ["clip_id"]),
    _fn("transcribe", "Speech-to-text of a ready Short (helps write the title).", {"stem": S}, ["stem"]),
    _fn("write_metadata", "Save title (40-70 chars, hook first), hashtags and description. Credit + #shorts added automatically.",
        {"stem": S, "title": S, "hashtags": {"type": "array", "items": S}, "hook": S}, ["stem", "title"]),
    _fn("preview_sheet", "Make and open a 6-frame preview image of a Short.", {"stem": S}, ["stem"]),
    _fn("list_ready", "List Shorts ready to post.", {}),
    _fn("upload_youtube", "Upload a ready Short to YouTube. Aman must type y to confirm.",
        {"stem": S, "privacy": {"type": "string", "enum": ["public", "unlisted", "private"]}, "channel": S}, ["stem"]),
    _fn("phone_post", "Post the phone queue (check_only=true just checks).",
        {"count": I, "dry_run": B, "check_only": B}),
    _fn("phone_prefetch", "Fill the phone queue with n new clips.", {"n": I}),
    _fn("cleanup_posted", "Does not delete anything. Local copies are removed only after the user says so.", {"stem": S}),
    _fn("trending", "Highest-viewed clips being tracked right now, and the main stream each top clip came from. Costs nothing.",
        {"refresh": B}),
    _fn("prescribe", "One prescription for the user: the single highest-viewed clip, its main source stream, and how to cut it.", {}),
]

FUNCS = {
    "youtube_status": t_youtube_status, "find_clips": t_find_clips, "download_clip": t_download_clip,
    "render_short": t_render_short, "transcribe": t_transcribe, "write_metadata": t_write_metadata,
    "preview_sheet": t_preview_sheet, "list_ready": t_list_ready, "upload_youtube": t_upload_youtube,
    "phone_post": t_phone_post, "phone_prefetch": t_phone_prefetch, "cleanup_posted": t_cleanup_posted,
    "trending": t_trending, "prescribe": t_prescribe,
}
TOOL_NAMES = set(FUNCS)


NEG_POST = re.compile(r"\b(do\s*n[o']?t|dont|don't|never|no|without|not)\s+(\w+\s+){0,2}(post|upload|publish)", re.I)
POS_POST = re.compile(r"\b(post|upload|publish|put (it|them) (up|on youtube)|go live|send (it|them) to youtube)", re.I)


def wants_post(prompt):
    """Deterministic check of Aman's own words: uploads only happen when he asked for them."""
    p = prompt or ""
    if NEG_POST.search(p):
        return False
    if re.fullmatch(r"\s*(y|yes|yeah|yep|ok|okay|do it|go|go ahead|sure)[.! ]*", p, re.I):
        return None          # a bare "yes": keep whatever the previous message decided
    return bool(POS_POST.search(p))


def run_tool(ctx, name, args):
    if name not in FUNCS:
        return {"error": f"unknown tool {name}"}
    if name in OWNER_ONLY_TOOLS and USER is not None and not USER.owner:
        return {"error": "the phone tools belong to the owner profile only"}
    res = _run_tool(ctx, name, args)
    try:
        ctx.trace.append({"tool": name, "ok": not (isinstance(res, dict) and "error" in res),
                          "link": res.get("link") if isinstance(res, dict) else None})
    except Exception:
        pass
    return res


def _run_tool(ctx, name, args):
    fn = FUNCS[name]
    allowed = set(inspect.signature(fn).parameters) - {"ctx"}
    clean = {k: v for k, v in (args or {}).items() if k in allowed and v not in (None, "")}
    try:
        return fn(ctx, **clean)
    except ToolError as ex:
        return {"error": str(ex)}
    except TypeError as ex:
        return {"error": f"bad arguments: {ex}"}
    except Exception as ex:
        return {"error": auth.redact(f"{type(ex).__name__}: {ex}")[:400]}


# ---------------------------------------------------------------- Clip Farmer v2 tools (tools_v2.py)
try:
    import tools_v2 as _v2
    _v2.register(sys.modules[__name__])
except Exception as _ex:          # v2 extras missing: the original 12 tools still work
    print(f"   (Clip Farmer v2 tools unavailable: {_ex})")
