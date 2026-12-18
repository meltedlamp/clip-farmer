r"""Clip Farmer v2 background worker: one process per job, one user per process (profile isolation).

    python worker.py --user NAME --job JOBID

The dashboard (webapp.py) writes users\NAME\jobs\JOBID.json with a "spec" and starts this. Progress, steps and the
result are written back to the same file. The UI polls it. Job kinds:

  chat     answer one chat message (router + optional free AI), may add confirm/question/clip cards
  clip     make Shorts from a link / local file / streamer -> review queue (never uploads)
  upload   upload ONE clip the user approved by pressing a button (checked again here) via tools.t_upload_youtube
  study    a study-mode session (public videos, analysis only)
  style    style study of given channels/URLs
  stats    refresh channel stats (read-only)
  kb       refresh the streamer knowledge base
  trend    trend check for a topic/streamer
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import appcore  # noqa: E402
import credits  # noqa: E402
import learn  # noqa: E402
import profiles as users  # noqa: E402
import intent  # noqa: E402

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)
STYLES = {   # style -> clip options (playbook section 4)
    "auto": {},
    "hype": {"caption_style": "bold_pop", "grade": "pop", "meme_level": 2},
    "funny": {"caption_style": "comic", "meme_level": 3},
    "rage": {"caption_style": "beast", "grade": "villain", "meme_level": 2, "censor": "beep"},
    "clutch": {"caption_style": "bold_pop", "grade": "cinematic", "meme_level": 2},
    "storytime": {"caption_style": "clean", "meme_level": 1, "jumpcut": True},
}
CTYPES = ("auto", "stream", "gaming", "podcast", "irl", "tutorial", "sports", "general")


# ====================================================================== job plumbing
class Cancelled(Exception):
    pass


class Job:
    def __init__(self, user, jid):
        self.user = user
        self.P = appcore.paths(user)
        self.jid = jid
        self.f = appcore.job_file(user, jid)
        self.d = appcore._read(self.f) or {}
        self.spec = self.d.get("spec") or {}
        self.kind = self.d.get("kind")
        self.chat_id = self.d.get("chat_id")
        self.msg_id = None
        self._last = 0

    def save(self, force=True):
        now = time.time()
        if not force and now - self._last < 0.7:
            return
        self._last = now
        self.d["updated"] = datetime.now().isoformat(timespec="seconds")
        appcore._write(self.f, self.d)

    def start(self, steps):
        self.d.update(state="running", started=datetime.now().isoformat(timespec="seconds"), pid=os.getpid(),
                      steps=[{"key": k, "label": l, "state": "pending", "detail": ""} for k, l in steps], log=[])
        self.save()

    def step(self, key, state="active", detail=None, label=None):
        for s in self.d.get("steps", []):
            if s["key"] == key:
                s["state"] = state
                if detail is not None:
                    s["detail"] = str(detail)[:160]
                if label:
                    s["label"] = label
            elif state == "active" and s["state"] == "active":
                s["state"] = "done"
        self.save()
        self.check_cancel()

    def say(self, text, *a, **k):
        text = str(text).strip()
        if not text:
            return
        self.d.setdefault("log", []).append({"t": datetime.now().strftime("%H:%M:%S"), "text": text[:300]})
        self.d["log"] = self.d["log"][-200:]
        for s in self.d.get("steps", []):
            if s["state"] == "active":
                s["detail"] = text[:160]
        self.save(force=False)

    def check_cancel(self):
        if (self.P.jobs / f"{self.jid}.cancel").exists():
            raise Cancelled()

    def finish(self, result=None, state="done", error=None):
        for s in self.d.get("steps", []):
            if s["state"] == "active":
                s["state"] = "done" if state == "done" else ("error" if state == "error" else "skipped")
        self.d.update(state=state, result=result, error=error, finished=datetime.now().isoformat(timespec="seconds"))
        self.save()

    # chat helpers
    def reply(self, text="", cards=None, **extra):
        if not self.chat_id:
            return None
        m = appcore.append_chat(self.user, self.chat_id, {"role": "assistant", "text": text, "cards": cards or [], "job": self.jid, **extra})
        return m["id"]

    def update_reply(self, mid, **changes):
        if self.chat_id and mid:
            appcore.update_chat_msg(self.user, self.chat_id, mid, **changes)


def load_user_env(user):
    """Only this user's AI keys (the owner keeps the original .env). Mirrors clipfarmer.load_user_env."""
    import providers
    if user.legacy:
        try:
            from dotenv import load_dotenv
            load_dotenv(user.env_file, override=False)
        except Exception:
            pass
        return
    for k in providers.KEY_ENVS:
        os.environ.pop(k, None)
    for k, v in user.read_env().items():
        os.environ[k] = v


def _ff():
    import editkit
    return editkit.find_ffmpeg()


def ytdlp(args, timeout=600, say=None):
    cmd = [sys.executable, "-m", "yt_dlp", "--no-warnings", "--ignore-config", "--no-playlist", *args]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r


def ytdlp_json(url, timeout=120):
    if intent.blocked_url(url):
        raise RuntimeError("That link is a placeholder/joke video, not a real source. Paste the video you want clipped.")
    r = ytdlp(["-J", "--skip-download", url], timeout)
    if r.returncode != 0:
        err = (r.stderr or "").strip().splitlines()
        raise RuntimeError("Couldn't read that link: " + (err[-1][:200] if err else "unknown error"))
    return json.loads(r.stdout)


def probe_source(user, src):
    """Cheap look at a link or file before a job: title, minutes, uploader. Used for the cost estimate."""
    if src.get("type") == "file":
        path = resolve_local(user, src["value"])
        import editkit
        p = editkit.probe(path)
        return {"title": Path(path).stem, "minutes": round(p["dur"] / 60, 1), "uploader": None, "path": str(path),
                "is_live": False}
    if src.get("type") == "streamer":
        return {"title": src["value"], "minutes": 4.0, "uploader": src["value"]}
    d = ytdlp_json(src["value"])
    return {"title": d.get("title"), "minutes": round((d.get("duration") or 0) / 60, 1), "uploader": d.get("uploader") or d.get("channel"),
            "is_live": bool(d.get("is_live")), "extractor": d.get("extractor_key"), "id": d.get("id"),
            "has_heatmap": bool(d.get("heatmap")), "thumbnail": d.get("thumbnail"), "categories": d.get("categories") or []}


def resolve_local(user, value):
    """Uploaded files live in the user's own uploads folder. Only the owner may point at other local paths."""
    P = appcore.paths(user)
    v = str(value or "")
    cand = (P.uploads_tmp / Path(v).name)
    if cand.is_file():
        return cand
    if user.owner and Path(v).is_file():
        return Path(v)
    raise RuntimeError("That file isn't available. Drop it into the chat again.")


def analysis_minutes(info):
    m = float(info.get("minutes") or 1)
    return min(m, 15.0) if m > 25 else m          # long sources: only the best regions are downloaded/analysed


def estimate_clip_job(user, info, count):
    w = credits.Wallet(user)
    return w.estimate("clip_job", n=int(count), minutes=analysis_minutes(info))


# ====================================================================== sources
def _dl(url, out_tmpl, sections=None, height=1080, timeout=1800, say=None):
    args = ["-f", f"bv*[height<={height}]+ba/b[height<={height}]/b", "--merge-output-format", "mp4",
            "--ffmpeg-location", _ff(), "-o", out_tmpl, "--no-part", "--retries", "5"]
    if sections:
        args += ["--download-sections", sections]
    r = ytdlp(args + [url], timeout)
    if r.returncode != 0:
        tail = (r.stderr or "").strip().splitlines()
        raise RuntimeError("Download failed: " + (tail[-1][:200] if tail else "unknown error"))


def _found(prefix):
    fs = sorted(Path(prefix).parent.glob(Path(prefix).name + ".*"), key=lambda p: -p.stat().st_size)
    fs = [f for f in fs if f.suffix in (".mp4", ".mkv", ".webm")]
    return fs[0] if fs else None


def acquire(job, src, count):
    """Returns a list of source dicts: {path, offset, title, streamer, link, platform, video_id, kind}."""
    P = job.P
    t = src.get("type")
    if t == "file":
        p = resolve_local(job.user, src["value"])
        return [{"path": str(p), "offset": 0.0, "title": p.stem, "streamer": src.get("streamer"), "link": "", "platform": "local",
                 "video_id": None, "temp": False}]
    if t == "streamer":
        return acquire_streamer(job, src["value"], count, pick=src.get("pick"), style=src.get("style") or "auto")
    url = src["value"]
    job.say("Reading the link…")
    meta = ytdlp_json(url)
    if meta.get("is_live"):
        raise RuntimeError("That stream is live right now. Send the link again when the VOD is up.")
    vid = meta.get("id") or "src"
    plat = (meta.get("extractor_key") or "web").lower().replace("youtube", "youtube").replace("twitchvod", "twitch")
    title = meta.get("title") or ""
    uploader = meta.get("uploader") or meta.get("channel") or ""
    dur = float(meta.get("duration") or 0)
    base = re.sub(r"[^A-Za-z0-9_-]", "_", f"{plat}_{vid}")[:60]
    common = {"title": title, "streamer": src.get("streamer") or uploader, "platform": plat, "video_id": vid,
              "link": meta.get("webpage_url") or url, "uploader": uploader, "temp": True,
              "channel_id": meta.get("channel_id") or meta.get("uploader_id"), "uploader_id": meta.get("uploader_id"),
              "verified": src.get("verified"), "categories": meta.get("categories") or []}
    if dur and dur > 25 * 60:
        regions = []
        hm = meta.get("heatmap") or []
        if hm:
            job.say(f"Long video ({dur / 60:.0f} min): using YouTube's 'most replayed' graph to find the hot parts")
            pts = sorted(hm, key=lambda h: -(h.get("value") or 0))
            for h in pts:
                c = (h["start_time"] + h["end_time"]) / 2
                if all(abs(c - r) > 150 for r in regions):
                    regions.append(c)
                if len(regions) >= max(3, count):
                    break
        else:
            job.say(f"Long video ({dur / 60:.0f} min): scanning the audio for the loudest moments first")
            aud = P.sources / f"{base}_audio"
            r = ytdlp(["-f", "ba[abr<=80]/ba/worst", "-o", str(aud) + ".%(ext)s", "--no-part", url], 1800)
            af = next(iter(sorted(P.sources.glob(aud.name + ".*"))), None)
            if r.returncode != 0 or not af:
                raise RuntimeError("Couldn't download the audio to scan this long video.")
            try:
                import engine
                import numpy as np
                db = np.array(engine.loudness_curve(af))
                sc = (db - np.median(db)) / (np.std(db) + 1e-6)
                k = 60      # 30 s smoothing at 0.5 s steps
                sm = np.convolve(sc, np.ones(k) / k, mode="same")
                order = np.argsort(-sm)
                for i in order:
                    c = i * 0.5
                    if 60 < c < dur - 60 and all(abs(c - r) > 150 for r in regions):
                        regions.append(float(c))
                    if len(regions) >= max(3, count):
                        break
            finally:
                af.unlink(missing_ok=True)
        out = []
        for i, c in enumerate(sorted(regions)):
            a, b = max(0, c - 80), min(dur, c + 80)
            job.say(f"Downloading hot part {i + 1}/{len(regions)} ({int(a // 60)}:{int(a % 60):02d}–{int(b // 60)}:{int(b % 60):02d})")
            pre = P.sources / f"{base}_{int(a)}"
            _dl(url, str(pre) + ".%(ext)s", sections=f"*{int(a)}-{int(b)}")
            f = _found(pre)
            if f:
                out.append(dict(common, path=str(f), offset=float(int(a))))
            job.check_cancel()
        if not out:
            raise RuntimeError("Couldn't download any part of that video.")
        return out
    pre = P.sources / base
    job.say(f"Downloading “{title[:60]}” ({dur / 60:.1f} min)")
    _dl(url, str(pre) + ".%(ext)s")
    f = _found(pre)
    if not f:
        raise RuntimeError("The download finished but no video file was found.")
    return [dict(common, path=str(f), offset=0.0)]


FUNNY_WORDS = re.compile(r"(lmao+|lol+|💀|😭|😂|funny|laugh|crying|confused|bro|wtf|no way|insane|crazy|fail|caught|"
                         r"scared|jumpscare|rage|chat|roast|cooked|what|why|help)", re.I)


def _twitch_login(e):
    tw = ((e or {}).get("platforms") or {}).get("twitch") or ""
    m = re.search(r"twitch\.tv/([A-Za-z0-9_]{3,25})", tw)
    return m.group(1).lower() if m else None


def _yt_channel(e):
    y = (e or {}).get("youtube") or {}
    if y.get("channel_id"):
        return f"https://www.youtube.com/channel/{y['channel_id']}", y["channel_id"]
    u = ((e or {}).get("platforms") or {}).get("youtube")
    return (u.rstrip("/"), None) if u else (None, None)


def _flat(url, n=20, timeout=120):
    r = ytdlp(["--flat-playlist", "-J", "--yes-playlist", "--playlist-end", str(n), url], timeout)
    if r.returncode != 0:
        return []
    try:
        return [x for x in (json.loads(r.stdout).get("entries") or []) if x]
    except ValueError:
        return []


def stream_candidates(e, style="auto", posted=(), say=None, want=3):
    """Real sources for a streamer, best first. Prefers Twitch clips (moments their chat already found worth
    clipping), then Twitch past broadcasts, then the streamer's own YouTube stream uploads. Every candidate comes
    from the streamer's OWN channel listing (verified=True), never from a search that merely contains the words."""
    import math
    say = say or (lambda *a, **k: None)
    out = []
    login = _twitch_login(e)
    if login:
        for rng in ("7d", "30d"):
            ents = _flat(f"https://www.twitch.tv/{login}/clips?filter=clips&range={rng}", 25)
            for x in ents:
                if f"twitch:{x.get('id')}:0" in posted or (x.get("duration") or 0) < 12:
                    continue
                fun = len(FUNNY_WORDS.findall(x.get("title") or "")) if style in ("funny", "auto") else 0
                score = math.log10((x.get("view_count") or 1) + 10) + 0.8 * min(fun, 3)
                out.append({"kind": "twitch_clip", "platform": "twitch", "url": x.get("url") or f"https://clips.twitch.tv/{x.get('id')}",
                            "id": str(x.get("id")), "title": x.get("title") or "", "minutes": round((x.get("duration") or 30) / 60, 1),
                            "views": x.get("view_count"), "thumbnail": x.get("thumbnail"), "channel": f"twitch.tv/{login}",
                            "streamer": e["name"], "verified": True, "score": round(score, 2), "range": rng})
            if len([c for c in out if c["kind"] == "twitch_clip"]) >= want:
                break
        if not out:
            for x in _flat(f"https://www.twitch.tv/{login}/videos?filter=archives&sort=time", 6):
                d = x.get("duration") or 0
                if 600 <= d <= 4 * 3600 and "404_processing" not in (x.get("thumbnail") or ""):
                    out.append({"kind": "twitch_vod", "platform": "twitch", "url": x.get("url"), "id": str(x.get("id")),
                                "title": x.get("title") or "", "minutes": round(d / 60, 1), "views": x.get("view_count"),
                                "thumbnail": x.get("thumbnail"), "channel": f"twitch.tv/{login}", "streamer": e["name"],
                                "verified": True, "score": math.log10((x.get("view_count") or 1) + 10)})
    if not out:
        base, cid = _yt_channel(e)
        if base:
            for tab in ("streams", "videos"):
                ents = [x for x in _flat(base + "/" + tab, 10) if x.get("id") and (x.get("duration") or 0) >= 300]
                for x in ents:
                    out.append({"kind": "youtube_" + tab.rstrip("s"), "platform": "youtube",
                                "url": f"https://www.youtube.com/watch?v={x['id']}", "id": x["id"], "title": x.get("title") or "",
                                "minutes": round((x.get("duration") or 0) / 60, 1), "views": x.get("view_count"),
                                "thumbnail": (x.get("thumbnails") or [{}])[-1].get("url"),
                                "channel": ((e.get("youtube") or {}).get("title") or e["name"]) + " (YouTube)",
                                "channel_id": cid, "streamer": e["name"], "verified": True,
                                "score": math.log10((x.get("view_count") or 1) + 10)})
                if out:
                    break
    out = [c for c in out if not intent.blocked_url(c.get("url"))]
    out.sort(key=lambda c: -c["score"])
    return out


def _dl_candidate(job, c):
    """Download one candidate -> source dict (or None)."""
    if c["kind"] == "twitch_clip":
        pre = job.P.sources / re.sub(r"[^A-Za-z0-9_-]", "_", f"twitch_{c['id']}")[:60]
        try:
            _dl(c["url"], str(pre) + ".%(ext)s", timeout=600)
        except RuntimeError as ex:
            job.say(str(ex))
            return None
        f = _found(pre)
        cats = c.get("categories")
        if cats is None:
            try:
                cats = ytdlp_json(c["url"], timeout=60).get("categories") or []
            except Exception:
                cats = []
        return {"path": str(f), "offset": 0.0, "title": c["title"], "streamer": c["streamer"], "platform": "twitch",
                "video_id": c["id"], "link": c["url"], "temp": True, "views": c.get("views"), "verified": True,
                "channel": c["channel"], "categories": cats} if f else None
    srcs = acquire(job, {"type": "url", "value": c["url"], "streamer": c["streamer"], "verified": True}, 1)
    if c.get("channel_id"):
        for x in srcs:
            if x.get("channel_id") and x["channel_id"] != c["channel_id"]:
                x["verified"] = False
    for x in srcs:
        x["channel"] = c["channel"]
    return srcs


def acquire_streamer(job, name, count, pick=None, style="auto"):
    import knowledge
    e = knowledge.lookup(name, live=False, say=job.say) or knowledge.lookup(name, say=job.say)
    if not e:
        raise RuntimeError(f"I couldn't find a streamer called “{name}”. Paste a link instead.")
    job.say("Streamer: " + knowledge.brief(e))
    posted = appcore._posted_keys(job.user)
    cands = [pick] if pick and pick.get("url") else []
    want = count + 1                      # one spare source so the quality gate can retry on another moment
    out, tried, listed = [], set(), False
    while len(out) < want:
        c = next((x for x in cands if x["url"] not in tried), None)
        if c is None and not listed:
            listed = True
            known = {x["url"] for x in cands}
            cands += [m for m in stream_candidates(e, style, posted, say=job.say, want=want + 2) if m["url"] not in known]
            continue
        if c is None:
            break
        tried.add(c["url"])
        if c["kind"] != "twitch_clip" and out:
            break                         # long sources: one is plenty
        job.say(f"Downloading {c['kind'].replace('_', ' ')}: “{c['title'][:70]}” from {c['channel']}")
        got = _dl_candidate(job, c)
        if isinstance(got, dict):
            out.append(got)
        elif got:
            out.extend(got)
            break
        job.check_cancel()
    if not out:
        raise RuntimeError(f"Couldn't download any stream or clip from {e['name']} right now "
                           f"(tried {len(tried)} source(s)). Paste a VOD link instead.")
    return out


# ====================================================================== titles / descriptions
EMOJI = {"fail": "💀", "clutch": "🔥", "shock": "😱", "laugh": "😭", "roast": "💀", "scared": "😱", "flex": "😮‍💨",
         "irony": "😂", "cringe": "😬", "pause": "😶", "impact": "💥"}


def simple_complete(chain, messages, max_tokens=400, json_mode=False, temperature=0.7):
    """One plain completion (no tools) from the first free provider that answers.
    json_mode asks the provider for a JSON object (Ollama/most OpenAI-compatible APIs support it); if a provider
    rejects that option we retry the same model without it."""
    import providers
    for p in chain.usable():
        for model in [m for m in p.models if m not in p.dead_models][:2]:
            try:
                kw = dict(model=model, messages=providers.prepare_messages(messages, p), temperature=temperature, max_tokens=max_tokens)
                if p.extra_body:
                    kw["extra_body"] = p.extra_body
                if json_mode:
                    try:
                        r = p.client().chat.completions.create(timeout=120, response_format={"type": "json_object"}, **kw)
                        if r.choices and r.choices[0].message.content:
                            return r.choices[0].message.content
                    except Exception:
                        pass
                r = p.client().chat.completions.create(timeout=120, **kw)
                if r.choices and r.choices[0].message.content:
                    return r.choices[0].message.content
                LLM_WHY[0] = f"{p.name}: empty reply"
            except Exception as ex:
                LLM_WHY[0] = f"{p.name}: {type(ex).__name__} {str(ex)[:120]}"
                continue
    return None


LLM_WHY = [""]


def _loose_json(content):
    """Parse the AI's JSON even when a small local model breaks it (missing quote/brace, trailing text).
    Falls back to pulling the "title"/"line"/"hashtags" fields out with regexes. Returns dict or None."""
    if not content:
        return None
    txt = content.strip()
    txt = re.sub(r"^```(?:json)?|```$", "", txt, flags=re.M).strip()
    m = re.search(r"\{.*\}", txt, re.S)
    if m:
        try:
            d = json.loads(m.group(0))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    d = {}
    for key in ("title", "line"):
        mm = re.search(r'"%s"\s*:\s*"((?:[^"\\\n]|\\.)*)' % key, txt)
        if mm:
            d[key] = re.split(r"[}\[\]]", mm.group(1).replace('\\"', '"'))[0].strip(" ,")
    mm = re.search(r'"(?:hashtags|tags)"\s*:\s*\[([^\]]*)', txt) or re.search(r"\[((?:\s*\"#?[\w]+\"\s*,?)+)", txt)
    if mm:
        d["hashtags"] = re.findall(r'"#?([\w]+)"', mm.group(1))
    return d if d.get("title") else None


def _llm_title(user, ctx_text, tuned):
    """Ask the free AI for a title (optional). Returns dict or None."""
    try:
        load_user_env(user)
        import providers
        chain = providers.ProviderChain(log=lambda *a, **k: None)
        if not chain.usable():
            LLM_WHY[0] = "no free AI is set up for this profile"
            return None
        maxc = int(tuned.get("title_max", 70))
        sys_p = ("You write YouTube Shorts titles. Reply ONLY with JSON {\"title\":..., \"line\":..., \"hashtags\":[...]}. "
                 f"title: 35-{maxc} chars, hook first, about THIS moment, no lies, at most 2 emoji"
                 + (" (no emoji)" if tuned.get("title_no_emoji") else "") + ". line: one-sentence description. "
                 "hashtags: 4-6 without #. Never mention uploading or the user.")
        content = simple_complete(chain, [{"role": "system", "content": sys_p}, {"role": "user", "content": ctx_text[:2500]}],
                                  json_mode=True, temperature=0.5)
        d = _loose_json(content)
        if d is None:
            LLM_WHY[0] = LLM_WHY[0] or "the AI didn't reply with JSON"
            return None
        if not isinstance(d.get("title"), str) or len(d["title"].strip()) < 8:
            LLM_WHY[0] = "the AI title was too short"
            return None
        d["hashtags"] = d.get("hashtags") or d.get("tags") or d.get("#") or []
        if isinstance(d["hashtags"], str):
            d["hashtags"] = d["hashtags"].replace("#", " ").split()
        if not isinstance(d["hashtags"], list):
            d["hashtags"] = []
        d["title"] = d["title"].strip().strip('"').strip().rstrip(" ,;:")
        if not isinstance(d.get("line"), str):
            d["line"] = ""
        return d
    except Exception as ex:
        LLM_WHY[0] = f"{type(ex).__name__}: {str(ex)[:120]}"
        return None


GENERIC_HOOKS = {"wait… what?", "wait... what?", "wait what", "insane moment", "this is so funny", "no way", "bro what"}


def _quote_hook(an, win):
    """A short on-topic title from the loudest line actually said in the clip (fallback when no AI)."""
    ws = [w for w in an.get("words", []) if win["start"] <= w["s"] < win["end"]]
    if len(ws) < 3:
        return None
    best, best_sc = None, -1
    for i in range(len(ws)):
        chunk = ws[i:i + 6]
        txt = " ".join(re.sub(r"[^\w'’?!]", "", w["w"]) for w in chunk).strip()
        if len(txt) < 10:
            continue
        sc = sum(len(w["w"]) > 3 for w in chunk) + 3 * ("?" in txt or "!" in txt) + (2 if i < len(ws) / 2 else 0)
        if sc > best_sc:
            best, best_sc = txt, sc
    if not best:
        return None
    best = best.rstrip(".,")
    return f"\"{best[:1].upper() + best[1:]}\""


def make_meta(user, an, win, src, clip_meta, tuned, use_ai=True, used_titles=None):
    used_titles = used_titles if used_titles is not None else set()
    streamer = (src.get("streamer") or "").strip()
    beats = [b["kind"] for b in clip_meta.get("beats", [])]
    hook = (clip_meta.get("hook") or "").strip()
    quote = " ".join(w["w"] for w in an["words"] if win["start"] <= w["s"] < win["end"])[:600]
    d = None
    if use_ai:
        d = _llm_title(user, f"Streamer/creator: {streamer or 'unknown'}\nSource title: {src.get('title')}\n"
                             f"Content type: {an['ctype']}\nMoment beats: {', '.join(beats) or 'none'}\nHook on screen: {hook}\n"
                             f"What was said: {quote}", tuned)
    if d and d["title"].strip().lower() in used_titles:
        d = None
        LLM_WHY[0] = "the AI repeated an earlier title"
    if d:
        title, line, tags = d["title"].strip(), (d.get("line") or "").strip(), [str(x) for x in d.get("hashtags") or []]
        by = "ai"
    else:
        import string
        base = string.capwords(hook.lower()) if hook else (src.get("title") or "Insane moment")[:50]
        if not hook or base.lower().strip(" !?.") in {g.strip(" !?.") for g in GENERIC_HOOKS} or \
                any(base.lower() in t for t in used_titles):
            base = _quote_hook(an, win) or base
        if streamer:
            base = re.sub(re.escape(streamer), streamer, base, flags=re.I)
        if streamer and streamer.upper() not in base.upper():
            base = f"{streamer}: {base}" if len(base) + len(streamer) < 62 else base
        emo = "" if tuned.get("title_no_emoji") else (" " + EMOJI.get(beats[0], "😭") if beats else " 😭")
        title = (base.rstrip(" .!") + emo)
        if streamer:
            line = f"{streamer} {'had a moment' if not beats else 'and the ' + beats[0] + ' moment'} 👀"
        else:
            line = ("That " + beats[0] + " moment" if beats else "Wait for it") + " 👀"
        tags = []
        by = "template"
    if settings_censor_on(user):
        title, line = engine_clean(title), engine_clean(line)
    title = re.sub(r"\s+", " ", title)[: int(tuned.get("title_max", 70)) + 10]
    if title.lower() in used_titles:                       # never two identical titles in one job
        title = f"{title} (part {sum(1 for t in used_titles if t.startswith(title.lower())) + 1})"
    used_titles.add(title.lower())
    game = ""
    tags = [re.sub(r"[^0-9A-Za-z_]", "", t.lstrip("#")) for t in tags]
    base_tags = ["shorts"] + ([re.sub(r"[^0-9A-Za-z_]", "", streamer.lower())] if streamer else []) + \
                {"stream": ["streamer", "twitch"], "gaming": ["gaming"], "podcast": ["podcast"], "irl": ["irl"],
                 "tutorial": ["tutorial", "howto"], "sports": ["sports"], "general": ["viral"]}.get(an["ctype"], [])
    tags = [t for t in dict.fromkeys(base_tags + tags) if t][:8]
    credit = ""
    if src.get("link"):
        credit = f"\n\nClip from {streamer or src.get('uploader') or 'the original creator'}: {src['link']}"
    desc = (line + credit + "\n\n" + " ".join("#" + t for t in tags)).strip()
    return {"title": title, "description": desc, "hashtags": tags, "yt_tags": tags[:15], "by": by, "game": game}


def engine_clean(text):
    import engine
    return engine.clean_text(text)


def settings_censor_on(user):
    """Titles/descriptions are public text: keep them clean unless the user turned censoring off."""
    try:
        return appcore.get_settings(user).get("censor", "beep") in ("beep", "mute")
    except Exception:
        return True



_WM_OFF_RE = re.compile(r"\b(no|without|dont|don't|do not|remove|skip)\s+(a\s+|the\s+|any\s+|my\s+)?watermark", re.I)
_WM_ON_RE = re.compile(
    r"\b(?:add|put|include|use|with|want)\s+(?:a\s+|the\s+|my\s+|our\s+)?(?:watermark|logo)"
    r"(?:\s+(?:that\s+says|saying|of|text|as|:))?\s*[\"'\u201c]?(@?[\w][\w.\-]{0,23})?", re.I)
_WM_TEXT_RE = re.compile(r"\bwatermark\s*(?:text)?\s*[:=]\s*[\"'\u201c]?(@?[\w][\w.\-]{0,23})", re.I)


def _watermark_from_text(text):
    """Watermark request in the user's own message.
    Returns the watermark text they gave, False if they said no watermark, None if not mentioned."""
    t = (text or "").strip()
    if not t:
        return None
    if _WM_OFF_RE.search(t):
        return False
    m = _WM_TEXT_RE.search(t)
    if m:
        return m.group(1)
    m = _WM_ON_RE.search(t)
    if m:
        txt = (m.group(1) or "").strip()
        if txt.lower() in ("", "please", "on", "it", "too", "also", "there"):
            return None          # asked for a watermark but gave no text: fall back to saved settings
        return txt
    return None

# ====================================================================== clip job
def _opts_for(user, spec, settings, tuned, streamer):
    o = {"meme_level": int(spec.get("meme_level", settings["meme_level"])),
         "caption_style": spec.get("caption_style") or settings["caption_style"],
         "hook": bool(spec.get("hook", settings["hook"])), "captions": True,
         "censor": settings["censor"] if settings["censor"] in ("beep", "mute") else None,
         "layout": spec.get("layout") or settings.get("layout") or "auto", "streamer": streamer}
    o.update({k: v for k, v in STYLES.get(spec.get("style") or "auto", {}).items() if k not in spec})
    wm = _watermark_from_text(spec.get("request_text"))
    if wm is False:                                   # the user's message said no watermark
        pass
    elif wm:                                          # the user's message asked for a watermark (with their text)
        o["watermark"] = wm[:24]
    elif settings.get("watermark_on") and settings.get("watermark_text"):   # saved settings ask for one
        o["watermark"] = settings["watermark_text"][:24]
    if settings.get("end_card_on") and settings.get("end_card_text"):
        o["end_card"] = settings["end_card_text"][:40]
    if spec.get("hook_text"):
        o["hook_text"] = str(spec["hook_text"])[:44]
    return o


# ====================================================================== quality gate (before a clip counts as done)
GATE_RETRIES = 2


def _black_freeze(path):
    import editkit as E
    r = subprocess.run([E.find_ffmpeg(), "-hide_banner", "-nostats", "-i", str(path), "-vf",
                        "blackdetect=d=0.3:pix_th=0.10,freezedetect=n=0.003:d=1.0", "-an", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    dur = float(E.probe(path)["dur"])
    blacks = [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d\.]+) black_end:([\d\.]+)", r.stderr)]
    fs = [float(x) for x in re.findall(r"freeze_start: ([\d\.]+)", r.stderr)]
    fe = [float(x) for x in re.findall(r"freeze_end: ([\d\.]+)", r.stderr)]
    freezes = [(a, fe[k] if k < len(fe) else dur) for k, a in enumerate(fs)]
    return dur, blacks, freezes


def quality_gate(job, meta, an, w, s, req_streamer, opts):
    """Checks a finished clip. Fixes what it can in place (trims a dead tail); returns
    {ok, failed[], fixed[], fix (re-render hint), checks{...}}."""
    import editkit as E
    import engine
    f = meta["file"]
    checks, failed, fixed, fix = {}, [], [], None
    # 1) black frames / frozen tail
    dur, blacks, freezes = _black_freeze(f)
    tail = [(a, b) for a, b in blacks + freezes if b >= dur - 0.35 and b - a >= 1.0]
    if tail:
        cut = min(a for a, _ in tail)
        if cut >= 10.0:
            tmp = Path(f).with_suffix(".trim.mp4")
            try:
                E.run_op("trim", f, tmp, {"start": 0, "end": cut})
                E.export(tmp, f)
                fixed.append(f"trimmed {dur - cut:.1f}s black/frozen tail at {cut:.1f}s")
                job.say(f"Quality gate: trimmed a {dur - cut:.1f}s black/frozen tail")
            finally:
                tmp.unlink(missing_ok=True)
            dur, blacks, freezes = _black_freeze(f)
            tail = [(a, b) for a, b in blacks + freezes if b >= dur - 0.35 and b - a >= 1.0]
    mid_black = [(a, b) for a, b in blacks if b - a >= 0.5 and (a, b) not in tail]
    long_freeze = [(a, b) for a, b in freezes if b - a >= 3.0 and (a, b) not in tail]
    ok = not tail and not mid_black and not long_freeze
    checks["black_freeze"] = {"ok": ok, "black": [[round(a, 2), round(b, 2)] for a, b in blacks],
                              "frozen": [[round(a, 2), round(b, 2)] for a, b in freezes], "seconds": round(dur, 2)}
    if not ok:
        failed.append("black/frozen frames" + (" at the end" if tail else ""))
    # 2) captions planned but missing
    plan, edits, words = meta.get("plan") or {}, meta.get("edits") or [], meta.get("words") or []
    ran = any(e.startswith("captions(") for e in edits)
    broke = any(e.startswith("captions FAILED") for e in edits)
    nwords = len([x for x in words if x.get("w") and x["w"] != "***"])
    if plan.get("captions"):
        ok = ran and not broke and nwords >= 3
        checks["captions"] = {"ok": ok, "planned": True, "filter_ran": ran and not broke, "words": nwords}
        if not ok:
            failed.append("captions missing" + ("" if nwords >= 3 else f" (only {nwords} words transcribed)"))
    else:
        checks["captions"] = {"ok": True, "planned": False}
    # 3) email / phone in the spoken words (captions are masked by the engine), hook
    spoken = " ".join(x.get("w", "") for x in an.get("words", []) if w["start"] <= x["s"] < w["end"])
    pii = engine.find_pii(spoken) + engine.find_pii(meta.get("hook") or "")
    checks["pii"] = {"ok": not pii, "found": [k for k, _ in pii], "masked_caption_words": meta.get("pii_masked", 0),
                     "ocr": "skipped: no OCR engine installed (checked transcript, captions, hook, title, description)"}
    if pii:
        failed.append("email/phone number said in this moment")
    # 4) source must be the requested streamer
    if req_streamer:
        ok = bool(s.get("verified")) and (s.get("streamer") or "") == req_streamer
        checks["source"] = {"ok": ok, "requested": req_streamer, "got": s.get("streamer"), "channel": s.get("channel"),
                            "verified_from_own_channel": bool(s.get("verified"))}
        if not ok:
            failed.append(f"source isn't {req_streamer}")
    else:
        checks["source"] = {"ok": True, "requested": None}
    # 5) face in frame. Single-screen (tracked crop): the face may be cut at the edge / out of frame in under 10% of sampled frames.
    #    Other face layouts keep the looser 30% rule.
    layout = meta.get("layout")
    li = meta.get("layout_info") or {}
    if layout == "track" and (li.get("track") or {}).get("samples"):
        tr = li["track"]
        out_ratio = float(tr.get("out_ratio", 0.0))
        ok = out_ratio < 0.10
        checks["face"] = {"ok": ok, "layout": layout, "rule": "single screen: face cut/out of frame in < 10% of sampled frames",
                          "frames": tr.get("samples"), "detected": tr.get("detected"), "lost_ratio": tr.get("lost_ratio"),
                          "cut_ratio": tr.get("cut_ratio"), "out_ratio": out_ratio, "jitter_px_per_s": tr.get("jitter_px_per_s"),
                          "max_speed_px_per_s": tr.get("max_speed_px_per_s")}
        if not ok:
            failed.append(f"face cut/out of frame in {int(out_ratio * 100)}% of frames")
            if opts.get("layout") != "fill":
                fix = "layout"
    elif layout in ("face_crop", "split", "speaker", "pip", "track"):
        n = 10
        frames = engine.sample_frames(f, [dur * (k + 0.5) / n for k in range(n)], width=540)
        inside = 0
        for img in frames:
            fs_ = engine._faces(img)
            if any(fw / 2 <= cx <= 1 - fw / 2 and fh / 2 <= cy <= 1 - fh / 2 for cx, cy, fw, fh in fs_):
                inside += 1
        out_ratio = round(1 - inside / max(1, len(frames)), 2)
        ok = out_ratio <= 0.30
        checks["face"] = {"ok": ok, "layout": layout, "frames": len(frames), "out_ratio": out_ratio}
        if not ok:
            failed.append(f"face out of frame in {int(out_ratio * 100)}% of frames")
            if opts.get("layout") != "fill":
                fix = "layout"
    else:
        checks["face"] = {"ok": True, "layout": layout, "note": li.get("note") or "no face crop in this layout"}
    # 5b) stream layout verdict (information + consistency)
    sl = meta.get("stream_layout")
    if sl:
        want = "split" if sl["stream_layout"] == "gaming" else None
        checks["stream_layout"] = {"ok": True, "verdict": sl["stream_layout"], "confidence": sl.get("confidence"), "layout_used": layout,
                                   "reasons": sl.get("reasons")}
        if sl["stream_layout"] == "single" and layout == "split":
            checks["stream_layout"]["ok"] = False
            failed.append("single-screen stream was split into two parts")
    # 5c) captions cover all speech (the engine re-checks the clip's own audio; >2 s of uncaptioned speech fails)
    cov = meta.get("caption_coverage")
    if plan.get("captions") and cov is not None:
        ok = bool(cov.get("ok")) and float(cov.get("uncaptioned_speech_s", 0)) <= 2.0
        checks["caption_coverage"] = dict(cov, ok=ok)
        if not ok:
            failed.append(f"{cov.get('uncaptioned_speech_s', '?')}s of speech has no caption")
    # 6) hook promises a payoff -> needs a payoff beat after it
    hook = meta.get("hook") or ""
    if engine.PAYOFF_HOOK_RE.search(hook):
        ok = engine.has_payoff(meta.get("beats"))
        checks["hook"] = {"ok": ok, "hook": hook, "payoff_beat": ok}
        if not ok:
            failed.append(f"hook '{hook}' has no payoff")
    else:
        checks["hook"] = {"ok": True, "hook": hook or None, "note": meta.get("hook_note")}
    hard = [x for x in failed if not x.startswith(("face out of frame", "face cut"))] if fix == "layout" else failed
    if fix == "layout" and hard:
        fix = None if any(x.startswith(("captions", "source", "email")) for x in hard) else fix
    return {"ok": not failed, "failed": failed, "fixed": fixed, "fix": fix, "checks": checks,
            "checked": datetime.now().isoformat(timespec="seconds")}


def run_clip(job):
    import editkit as E
    import engine
    spec = job.spec
    user, P = job.user, job.P
    settings = appcore.get_settings(user)
    count = max(1, min(int(spec.get("count") or 1), 10))
    src = spec.get("source") or {}
    wallet = credits.Wallet(user)
    reserved = int(spec.get("estimate") or 0)
    job.start([("credits", "Checking credits"), ("download", "Getting the video"), ("trend", "Checking what's trending"),
               ("analyze", "Finding moments"), ("edit", "Editing clips"), ("review", "Self-review + queue")])
    job.step("credits")
    if reserved:
        wallet.spend(reserved, "clip_job", note=f"job {job.jid} (estimate)")
        job.d["credits"] = {"reserved": reserved}
        job.step("credits", "done", "owner: unlimited" if wallet.unlimited else f"reserved {reserved}")
    else:
        job.step("credits", "done", "free")
    made, temp_files = [], []
    minutes_used = 0.0
    trend = None
    try:
        job.step("download")
        sources = acquire(job, src, count)
        temp_files = [s["path"] for s in sources if s.get("temp")]
        if src.get("type") == "streamer":
            bad = [s for s in sources if not s.get("verified") or (s.get("streamer") or "") != src.get("streamer")]
            if bad:
                job.say(f"Dropped {len(bad)} source(s) that aren't from {src.get('streamer')}'s own channel")
            sources = [s for s in sources if s not in bad]
            if not sources:
                raise RuntimeError(f"The sources I found aren't from {src.get('streamer')}'s own channel, so I stopped.")
        job.step("download", "done", f"{len(sources)} source file(s): " + "; ".join(
            f"{(s.get('title') or '')[:50]} ({s.get('channel') or s.get('platform')})" for s in sources[:3]))
        # trend check (optional, cheap): boost what audiences want right now
        trend_terms = []
        streamer = src.get("streamer") or (sources[0].get("streamer") if sources else None)
        kb_entry = None
        if streamer:
            try:
                import knowledge
                kb_entry = knowledge.lookup(streamer, live=False)
            except Exception:
                kb_entry = None
        local_only = src.get("type") == "file" and not streamer
        if local_only:
            spec["trend"] = False          # a filename is not a topic: don't spend credits on it
        if spec.get("trend", settings.get("trend_check")) and (streamer or sources[0].get("title")):
            job.step("trend")
            try:
                import knowledge
                trend = knowledge.trend_check(streamer or sources[0]["title"][:60], kb_entry, say=job.say)
                trend_terms = trend.get("terms", [])[:12]
                job.step("trend", "done", (trend.get("summary") or "")[:150])
            except Exception as ex:
                job.step("trend", "skipped", f"skipped ({str(ex)[:80]})")
        else:
            job.step("trend", "skipped", "skipped (local file)" if local_only else "off")
        tuned = learn.tuned(P)
        used_titles = set()
        job.step("analyze")
        all_wins = []
        ans = []
        for i, s in enumerate(sources):
            job.say(f"Analysing source {i + 1}/{len(sources)}…")
            ctype = spec.get("ctype") or settings["content_type"]
            if kb_entry and ctype in (None, "", "auto", "general", "stream"):
                try:
                    import craft
                    card = craft.for_entry(kb_entry)
                    if card and card.get("ctype"):
                        ctype = card["ctype"]
                        job.say("Livestream skill: " + card["label"] + " — " + card["clip"])
                except Exception:
                    pass
            an = engine.analyze(s["path"], ctype=ctype, title=s.get("title") or "",
                                model=settings.get("whisper_model") or "small", say=job.say, trend_terms=trend_terms, tune=tuned,
                                meta={"categories": s.get("categories") or []})
            minutes_used += an["dur"] / 60
            if an.get("facecam") and streamer:
                try:
                    import knowledge
                    knowledge.remember_layout(streamer, an["facecam"])
                except Exception:
                    pass
            ans.append(an)
            per = count if len(sources) == 1 else max(1, -(-count // len(sources)))
            lo, hi = (spec.get("min_len") or settings.get("min_len") or None), (spec.get("max_len") or settings.get("max_len") or None)
            wins = engine.pick_windows(an, count=per + GATE_RETRIES, min_len=lo, max_len=hi)
            for w in wins:
                w = dict(w)
                w["start"] = max(0.0, w["start"] - float(tuned.get("start_earlier", 0)))
                w["end"] = min(an["dur"], w["end"] + float(tuned.get("end_later", 0)))
                all_wins.append((w.get("score", 0), i, w))
        all_wins.sort(key=lambda x: -x[0])
        spare = max(0, len(all_wins) - count)
        job.step("analyze", "done", f"{min(count, len(all_wins))} moment(s) picked from {minutes_used:.1f} min"
                 + (f" (+{spare} backup)" if spare else ""))
        if not all_wins:
            raise RuntimeError("I couldn't find a strong enough moment in that video. Try another one or a different content type.")
        job.step("edit")
        if "request_text" not in spec and job.chat_id:
            try:
                _c = appcore.load_chat(user, job.chat_id)
                spec["request_text"] = "\n".join(x.get("text") or "" for x in _c.get("messages", []) if x.get("role") == "user")
            except Exception:
                spec["request_text"] = ""
        req_streamer = src.get("streamer") if src.get("type") == "streamer" else None
        pool = list(all_wins)
        made_windows = []

        def _render(i, w, opts, stem):
            return engine.make_clip(ans[i], w, P.ready, stem, opts, say=job.say, user_dir=str(P.udir), lessons_rules=tuned)

        while len(made) < count and pool:
            slot = len(made) + 1
            attempts, retries = [], 0
            while pool and retries <= GATE_RETRIES:
                _, i, w = pool.pop(0)
                if any(mi == i and w["start"] < mw["end"] + 3 and w["end"] > mw["start"] - 3 for mi, mw in made_windows):
                    continue
                s, an = sources[i], ans[i]
                job.step("edit", "active", label=f"Editing clip {slot}/{count}" + (f" (retry {retries})" if retries else ""))
                opts = _opts_for(user, spec, settings, tuned, s.get("streamer"))
                off = float(s.get("offset") or 0)
                vid = s.get("video_id")
                stem = re.sub(r"[^A-Za-z0-9_-]", "_", f"cf2_{(s.get('platform') or 'local')}_{vid or Path(s['path']).stem}_{int(off + w['start'])}")[:80]
                if appcore.clip_json(user, stem).exists() or any(x["stem"] == stem for x in attempts):
                    stem = stem[:72] + "_" + datetime.now().strftime("%H%M%S")
                meta = _render(i, w, opts, stem)
                gate = quality_gate(job, meta, an, w, s, req_streamer, opts)
                if gate.get("fix") == "layout":
                    job.say("Quality gate: face out of frame too often → re-rendering with a centred fill layout")
                    opts = dict(opts, layout="fill")
                    meta = _render(i, w, opts, stem)
                    g2 = quality_gate(job, meta, an, w, s, req_streamer, opts)
                    g2["fixed"] = gate.get("fixed", []) + ["layout -> centred fill (face out of frame in "
                                                           f"{gate['checks']['face'].get('out_ratio')} of frames)"] + g2.get("fixed", [])
                    g2["first_try"] = {"failed": gate["failed"]}
                    gate = g2
                attempts.append({"gate": gate, "meta": meta, "i": i, "w": w, "opts": opts, "stem": stem})
                if gate["ok"]:
                    break
                more = retries < GATE_RETRIES and bool(pool)
                job.say(f"Quality gate rejected clip {slot}: {'; '.join(gate['failed'])}"
                        + (" → trying the next-best moment" if more else " → no retries left"))
                retries += 1
            if not attempts:
                break
            best = min(attempts, key=lambda x: (not x["gate"]["ok"], len(x["gate"]["failed"]), attempts.index(x)))
            for x in attempts:
                if x is not best:
                    for ext in (".mp4", ".jpg", ".sheet.jpg"):
                        try:
                            (P.ready / f"{x['stem']}{ext}").unlink()
                        except OSError:
                            pass
            meta, i, w, opts, stem, gate = best["meta"], best["i"], best["w"], best["opts"], best["stem"], best["gate"]
            s, an = sources[i], ans[i]
            off = float(s.get("offset") or 0)
            vid = s.get("video_id")
            key = engine.source_key(s["path"], s.get("platform"), vid, off + w["start"])
            chk = E.export_check(meta["file"])
            if not chk["ok"]:
                learn.signal(P, "export_fail", issues=chk["issues"], **learn.clip_features({"ctype": an["ctype"]}))
            if not meta["self_review"].get("ok"):
                learn.signal(P, "self_review_fail", issues=meta["self_review"].get("issues", [])[:5], ctype=an["ctype"])
            LLM_WHY[0] = ""
            y = make_meta(user, an, w, s, meta, tuned, use_ai=spec.get("ai_titles", True), used_titles=used_titles)
            if y["by"] != "ai" and LLM_WHY[0]:
                job.say(f"Title from template (AI title skipped: {LLM_WHY[0]})")
            tp = engine.find_pii(" ".join([y.get("title") or "", y.get("description") or ""]))
            gate["checks"]["pii"]["title_description"] = [x[0] for x in tp]
            if tp:
                y["description"] = re.sub(r"\S+@\S+|\+?\d[\d\s\-().]{8,}\d", "***", y.get("description") or "")
                gate["fixed"].append("masked email/phone in the description")
            link = s.get("link") or ""
            if link and s.get("platform") == "youtube":
                link = f"{link}{'&' if '?' in link else '?'}t={int(off + w['start'])}s"
            size_mb = round(Path(meta["file"]).stat().st_size / 1024 / 1024, 1)
            gate["attempts"] = [{"stem": x["stem"], "window": [round(x["w"]["start"], 1), round(x["w"]["end"], 1)],
                                 "source": sources[x["i"]].get("title"), "ok": x["gate"]["ok"], "failed": x["gate"]["failed"]}
                                for x in attempts]
            d = {"stem": stem, "key": key, "file": meta["file"], "duration": round(chk.get("seconds") or (w["end"] - w["start"]), 1),
                 "size_mb": size_mb, "created": datetime.now().isoformat(timespec="seconds"), "made_by": "clipfarmer-v2",
                 "job": job.jid, "ctype": an["ctype"], "ctype_why": an.get("why"), "layout": meta["layout"], "beats": meta["beats"],
                 "hook": meta["hook"], "hook_note": meta.get("hook_note"), "plan": meta["plan"], "edits": meta["edits"],
                 "self_review": meta["self_review"], "quality_gate": gate,
                 "stream_layout": (meta.get("stream_layout") or {}).get("stream_layout"),
                 "stream_layout_info": ({"confidence": meta["stream_layout"].get("confidence"), "reasons": meta["stream_layout"].get("reasons"),
                                         "signals": meta["stream_layout"].get("signals"), "facecam_box": meta["stream_layout"].get("facecam"),
                                         "categories": s.get("categories") or []} if meta.get("stream_layout") else None),
                 "layout_info": meta.get("layout_info"), "caption_coverage": meta.get("caption_coverage"), "dead_air_s": meta.get("dead_air_s"),
                 "export_check": chk, "opts": {k: v for k, v in opts.items() if k != "streamer"}, "words": meta["words"][:300],
                 "screenshot": meta["screenshot"], "sheet": meta["sheet"], "score": round(float(w.get("score", 0)), 3),
                 "window": {"start": round(off + w["start"], 2), "end": round(off + w["end"], 2)},
                 "moment": {"streamer": s.get("streamer") or "", "handle": s.get("channel") or "", "platform": s.get("platform") or "local",
                            "video_id": vid, "link": link, "title": s.get("title") or "", "start": round(off + w["start"], 1),
                            "end": round(off + w["end"], 1), "kind": an["ctype"], "game": "", "views": s.get("views"),
                            "source_verified": s.get("verified")},
                 "captions": {"youtube": {k2: y[k2] for k2 in ("title", "description", "hashtags", "yt_tags")}},
                 "meta_by": y["by"], "lessons_applied": {k: v for k, v in (tuned or {}).items()} or None, "trend": (trend or {}).get("summary"),
                 "review": {"status": "pending", "created": datetime.now().isoformat(timespec="seconds")}}
            appcore.save_clip(user, d)
            made.append(stem)
            made_windows.append((i, w))
            note = "" if gate["ok"] else f" ⚠️ It didn't pass every quality check ({'; '.join(gate['failed'])}), so look closely."
            job.reply(f"Clip {slot} is ready for review." + note, cards=[{"type": "clip", "stem": stem}])
            job.say(f"Clip {slot}/{count} done: {y['title']} (quality gate: {'passed' if gate['ok'] else 'FAILED'})")
        job.step("edit", "done", f"{len(made)} clip(s) edited", label="Editing clips")
        job.step("review", "done", "in your Clip Queue: nothing is uploaded until you press Approve")
        if made and settings.get("self_rate", True):          # advisory AI rating, runs in its own process
            try:
                import selfrate
                selfrate.start_background(user, made, job.chat_id)
            except Exception:
                pass
    finally:
        for f in temp_files:
            try:
                Path(f).unlink()
            except OSError:
                pass
        if reserved and not wallet.unlimited:
            c = credits.admin()["costs"]
            actual = int(c["analysis_per_min"] * max(1, round(min(minutes_used, 15) if minutes_used else 0)) + c["render_clip"] * len(made)
                         + (c["trend_check"] if spec.get("trend", True) else 0)) if made else 0
            back = max(0, reserved - actual)
            if back:
                wallet.refund(back, "clip_job", note=f"job {job.jid}: unused estimate")
            job.d["credits"] = {"reserved": reserved, "used": reserved - back, "refunded": back}
    return {"clips": made, "minutes": round(minutes_used, 1), "trend": (trend or {}).get("summary")}


# ====================================================================== upload (explicit approval only)
def run_upload(job):
    spec = job.spec
    user = job.user
    stem = spec.get("stem")
    d = appcore.load_clip(user, stem)
    rv = d.get("review") or {}
    job.start([("check", "Checking approval, cap and quota"), ("upload", "Uploading to YouTube"), ("done", "Recording")])
    job.step("check")
    if rv.get("status") not in ("approved", "scheduled") or not rv.get("approved_by_button"):
        raise RuntimeError("This clip wasn't approved with the Approve button, so nothing was uploaded.")
    wallet = credits.Wallet(user)
    cost = credits.admin()["costs"]["upload"]
    wallet.spend(cost, "upload", note=stem)
    appcore.set_review(user, stem, "uploading")
    try:
        import tools
        tools.configure_user(user)
        ctx = tools.Ctx(channel=spec.get("channel"), yes=True, no_post=bool(spec.get("dry_run")), say=job.say, ask=lambda *a: "n")
        ctx.post_asked = True              # the user pressed Approve/Upload in the app (checked above)
        job.step("upload")
        r = tools.t_upload_youtube(ctx, stem, privacy=spec.get("privacy") or rv.get("privacy") or "private", channel=spec.get("channel"))
        if not r.get("uploaded"):
            raise RuntimeError(r.get("note") or "not uploaded")
    except Exception as ex:
        wallet.refund(cost, "upload", note=f"{stem}: failed")
        msg = str(ex)
        appcore.set_review(user, stem, "failed", error=msg[:300])
        raise
    appcore.set_review(user, stem, "uploaded", link=r.get("link"), video_id=r.get("video_id"), channel=r.get("channel"),
                       uploaded_at=datetime.now().isoformat(timespec="seconds"))
    learn.signal(job.P, "uploaded", **learn.clip_features(d))
    try:
        import space
        space.offer(user)
    except Exception:
        pass
    job.step("done", "done", r.get("link"))
    job.reply(f"Uploaded ✅ {r.get('link')} ({r.get('privacy')})", cards=[{"type": "clip", "stem": stem}])
    return r


# ====================================================================== study / style / stats / kb / trend
def run_study(job):
    import study
    s = appcore.get_settings(job.user)
    n = int(job.spec.get("videos") or 5)
    job.start([("study", "Studying public Shorts"), ("guide", "Updating the style guide + lessons")])
    job.step("study")
    rows = study.study_session(max_videos=n, daily_cap=int(s.get("study_daily_cap", 50)),
                               idle_only=bool(job.spec.get("idle_only", False)), say=job.say,
                               force=bool(job.spec.get("force")))
    job.step("study", "done", f"{len(rows)} video(s) studied")
    job.step("guide", "done", "STYLE_GUIDE.md updated" if rows else "nothing new")
    if job.chat_id:
        j = study.read_journal(min(5, len(rows) + 1))
        job.reply(f"Study session done: {len(rows)} video(s). Latest journal entries:\n" +
                  "\n".join("• " + x["text"] for x in j[:5]))
    return {"studied": len(rows)}


def run_style(job):
    import study
    urls = job.spec.get("urls") or []
    job.start([("style", "Style study"), ("guide", "Writing STYLE_GUIDE.md")])
    job.step("style")
    rows = study.study_urls(urls, category=job.spec.get("category") or "style", say=job.say, limit=int(job.spec.get("limit") or 12))
    job.step("style", "done", f"{len(rows)} Shorts analysed")
    job.step("guide", "done")
    return {"studied": len(rows)}


def run_stats(job):
    import stats
    job.start([("stats", "Reading channel stats (read-only)")])
    job.step("stats")
    r = stats.refresh(job.user, channel=job.spec.get("channel"), say=job.say)
    job.step("stats", "done" if r.get("ok") else "error", (r.get("channel") or {}).get("source") or "; ".join(r.get("errors", [])))
    return {"ok": r.get("ok")}


def run_kb(job):
    import knowledge
    job.start([("kb", "Refreshing the streamer knowledge base")])
    job.step("kb")
    knowledge.build(limit=int(job.spec.get("limit") or 40), say=job.say)
    job.step("kb", "done")
    return {"ok": True}


def run_trend(job):
    import knowledge
    topic = job.spec.get("topic") or ""
    job.start([("trend", f"Trend check: {topic[:40]}")])
    job.step("trend")
    credits.Wallet(job.user).spend(credits.admin()["costs"]["trend_check"], "trend_check", note=topic[:40])
    e = knowledge.lookup(topic, live=False)
    r = knowledge.trend_check(topic, e, say=job.say)
    job.step("trend", "done", r.get("summary", "")[:150])
    if job.chat_id:
        job.reply(trend_text(topic, r), cards=[{"type": "trend", "data": {k: r.get(k) for k in ("terms", "moods", "examples", "games")}}])
    return r


def trend_text(topic, r):
    if not r.get("ok", True) and not r.get("terms"):
        return r.get("summary") or "I couldn't reach YouTube/Twitch search right now."
    ex = r.get("examples") or []
    lines = [f"**What audiences want right now for {topic}:**", r.get("summary", "")]
    if ex:
        lines.append("Top examples I looked at:")
        for e in ex[:4]:
            lines.append(f"• “{e.get('title', '')[:70]}” ({(e.get('views') or 0):,} views)")
    if r.get("terms"):
        lines.append("I'll boost moments that mention: " + ", ".join(r["terms"][:10]))
    return "\n".join(l for l in lines if l)


# ====================================================================== chat
HELP_CHIPS = ["Make 3 clips from a YouTube link", "Who is IShowSpeed?", "What's trending for Fortnite?", "Study now",
              "Show my clip queue", "What have you learned?"]



_CLIP_INTENT_RE = re.compile(r"\b(make|create|clip|clips|edit|editing|short|shorts|video|videos|source)\b", re.I)
_LESSONS_Q_RE = re.compile(
    r"\b(what (have|did|has) (you|u) (learn|learned|learnt)|what'?s your lessons?|"
    r"(show|see|list|open|view)( me)? (your |the )?(lessons|what you'?ve learned|learned)|"
    r"^(your )?lessons\??$|learned so far)\b", re.I)


def _is_lessons_question(text):
    """Lessons shortcut only for real, short questions about what Clip Farmer learned.
    Never for clip-making requests that merely mention 'learned'."""
    t = (text or "").strip()
    if not _LESSONS_Q_RE.search(t):
        return False
    if _CLIP_INTENT_RE.search(t):
        return False
    return len(t.split()) <= 12

def _count_in(text, default):
    m = re.search(r"\b(\d{1,2})\s*(clips?|shorts?|videos?)\b", text, re.I) or re.search(r"\bmake\s+(\d{1,2})\b", text, re.I)
    if m:
        return max(1, min(int(m.group(1)), 10))
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
    m = re.search(r"\b(one|two|three|four|five|six)\s+(clips?|shorts?)\b", text, re.I)
    return words[m.group(1).lower()] if m else default


def _style_in(text):
    for s in ("funny", "hype", "rage", "clutch", "storytime"):
        if re.search(rf"\b{s}\b", text, re.I):
            return s
    if re.search(r"\b(story|podcast take)\b", text, re.I):
        return "storytime"
    return "auto"


def _ctype_in(text):
    t = text.lower()
    for c, pats in (("podcast", r"\bpodcast|interview|conversation\b"), ("irl", r"\birl\b|\bvlog"), ("tutorial", r"\btutorial|how to|guide\b"),
                    ("sports", r"\bsports?\b|football|soccer|nba|cricket"), ("gaming", r"\bgameplay|no cam|no facecam\b"),
                    ("stream", r"\bstream|vod|twitch\b")):
        if re.search(pats, t):
            return c
    return "auto"


def layout_preview(job, url, categories, title, minutes):
    """Real picture check for the confirm card: grab the clip (or ~40 s of a long video), run the stream-layout classifier, delete the file.
    Falls back to the category-only prior when the download fails."""
    import streamlayout as SL
    import editkit as E
    pre = job.P.sources / re.sub(r"[^A-Za-z0-9_-]", "_", f"layoutprev_{abs(hash(url)) % 10**8}")
    f = None
    try:
        sec = None
        if minutes and float(minutes) > 6:
            mid = int(float(minutes) * 60 * 0.5)
            sec = f"*{mid}-{mid + 40}"
        _dl(url, str(pre) + ".%(ext)s", sections=sec, height=720, timeout=240)
        f = _found(pre)
        if f:
            res = SL.classify(str(f), categories=categories, title=title, ffmpeg=E.find_ffmpeg())
            return {"verdict": res["stream_layout"], "short": SL.short_reason(res), "reasons": res["reasons"], "confidence": res["confidence"],
                    "preview": True, "categories": categories or []}
    except Exception as ex:
        job.say(f"   (layout preview skipped: {str(ex)[:100]})")
    finally:
        for x in job.P.sources.glob(pre.name + ".*"):
            try:
                x.unlink()
            except OSError:
                pass
    prior, why = SL.meta_prior(categories, title)
    if prior:
        return {"verdict": prior, "short": why, "reasons": [why], "preview": False, "categories": categories or []}
    return None


def clip_confirm_card(user, source, text, settings, info, count=None):
    count = count or intent.count_in(text, 1)          # 1 clip unless the user asked for more
    est = estimate_clip_job(user, info, count)
    st = credits.Wallet(user).status()
    spec = {"source": source, "count": count, "ctype": _ctype_in(text) if _ctype_in(text) != "auto" else settings["content_type"],
            "style": _style_in(text), "estimate": est, "trend": settings.get("trend_check", True)}
    per = credits.admin()["costs"]["render_clip"]
    return {"type": "confirm", "action": "clip_job", "state": "pending", "spec": spec, "estimate": est,
            "cost_base": max(0, est - per * count), "cost_per_clip": per,
            "balance": None if st["unlimited"] else st["balance"], "unlimited": st["unlimited"],
            "source_info": {k: info.get(k) for k in ("title", "minutes", "uploader", "thumbnail", "channel", "platform", "kind",
                                                     "views", "streamer", "url", "stream_layout")},
            "options": {"ctype": list(CTYPES), "style": list(STYLES), "count": list(range(1, 11))}}


def understand_request(user, text):
    """Intent step: the free AI extracts JSON, code validates it against the user's words (see intent.py)."""
    import knowledge

    def complete(msgs):
        load_user_env(user)
        import providers
        chain = providers.ProviderChain(log=lambda *a, **k: None)
        if not chain.usable():
            return None
        return simple_complete(chain, msgs, max_tokens=200, json_mode=True, temperature=0.0)

    return intent.understand(text, complete=complete, kb_lookup=lambda n: knowledge.lookup(n, live=False),
                             kb_mentions=knowledge.find_mentions)


def pick_default_streamer(style, avoid=()):
    """No source named: a real, verified streamer from the knowledge base whose content fits the style."""
    import knowledge
    import random
    want = {"funny": {"Reactions", "Just Chatting", "IRL", "Comedy", "Variety"}, "hype": {"Fortnite", "Valorant", "GTA", "Sports"},
            "rage": {"Valorant", "Fortnite", "League of Legends", "Minecraft"}}.get(style, {"Reactions", "Just Chatting", "IRL"})
    pool = []
    for e in knowledge.load()["streamers"].values():
        if not e.get("verified") or not _twitch_login(e) or e["name"] in avoid:
            continue
        cats = set(e.get("categories") or [])
        fol = ((e.get("youtube") or {}).get("followers") or 0)
        if cats & want and fol >= 1_000_000 and (e.get("language") in (None, "en")):
            pool.append((fol, e))
    pool.sort(key=lambda x: -x[0])
    top = [e for _, e in pool[:12]]
    return random.choice(top) if top else None


def clip_request(job, mid, it, text, settings):
    """A validated make_clip intent -> one confirm card that shows exactly what was picked."""
    user = job.user
    import knowledge
    count = it["clip_count"]
    import converse
    style = converse.default_style(user, it["style"])
    ctype_text = f"{style} {it['content_type']}"
    if it.get("source_url"):
        u = it["source_url"]
        job.step("think", "active", "Reading the link…", label="Reading the link")
        info = probe_source(user, {"type": "url", "value": u})
        if info.get("is_live"):
            job.update_reply(mid, text="That stream is live right now. Send it again when the VOD is up.", streaming=False)
            return {"ok": True}
        info["channel"] = info.get("uploader")
        try:
            info["stream_layout"] = layout_preview(job, u, info.get("categories") or [], info.get("title") or "", info.get("minutes"))
        except Exception:
            info["stream_layout"] = None
        card = clip_confirm_card(user, {"type": "url", "value": u}, text, settings, info, count=count)
        card["spec"]["style"] = style if style != "auto" else card["spec"]["style"]
        msg = (f"Got it: **{info.get('title') or 'your video'}** by {info.get('uploader') or 'unknown'} ({info.get('minutes')} min). "
               f"I'll make {count} clip{'s' if count != 1 else ''} from it. Nothing gets uploaded until you approve it.")
        job.update_reply(mid, text=msg, cards=[card], streaming=False)
        return {"ok": True}
    e = it.get("streamer_entry")
    name = it.get("streamer_or_channel")
    if name and not e:
        job.step("think", "active", f"Looking up {name}…", label="Finding the streamer")
        e = knowledge.lookup(name, say=job.say)
        if not e:
            job.update_reply(mid, text=f"I couldn't find a streamer or channel called “{name}”. Paste a link to the stream instead?",
                             streaming=False)
            return {"ok": True}
    picked_why = None
    if not e:
        import converse
        pref = converse.default_streamer(user)
        e = knowledge.lookup(pref, live=False) if pref else None
        if e:
            picked_why = f"You didn't name anyone, so I went with **{e['name']}**, your usual."
    if not e:
        e = pick_default_streamer(style)
        picked_why = f"You didn't name anyone, so I picked **{e['name']}** (big {', '.join((e.get('categories') or [])[:2])} streamer)." if e else None
        if not e:
            job.update_reply(mid, text="Which streamer or video should I clip? Paste a link or name a streamer.", streaming=False)
            return {"ok": True}
    job.step("think", "active", f"Finding {e['name']}'s streams and clips…", label="Finding a stream")
    cands = stream_candidates(e, style, appcore._posted_keys(user), say=job.say, want=count + 1)
    if not cands:
        job.update_reply(mid, text=f"I found **{e['name']}** but couldn't list any of their streams or clips right now. "
                                   "Paste a VOD link and I'll clip that.", streaming=False)
        return {"ok": True}
    pick = cands[0]
    cats = []
    try:
        cats = ytdlp_json(pick["url"], timeout=60).get("categories") or [] if pick["kind"] == "twitch_clip" else []
    except Exception:
        cats = []
    pick["categories"] = cats
    job.step("think", "active", "Checking the picture (gaming split or single screen)…", label="Checking the layout")
    lay = layout_preview(job, pick["url"], cats, pick["title"], pick["minutes"])
    info = {"title": pick["title"], "stream_layout": lay, "minutes": pick["minutes"], "uploader": e["name"], "thumbnail": pick.get("thumbnail"),
            "channel": pick["channel"], "platform": pick["platform"], "kind": pick["kind"], "views": pick.get("views"),
            "streamer": e["name"], "url": pick["url"]}
    src = {"type": "streamer", "value": e["name"], "streamer": e["name"], "pick": {k: v for k, v in pick.items() if not k.startswith("_")},
           "style": style}
    card = clip_confirm_card(user, src, ctype_text, settings, info, count=count)
    kind = {"twitch_clip": "Twitch clip", "twitch_vod": "Twitch past broadcast", "youtube_stream": "YouTube stream upload",
            "youtube_video": "YouTube video"}.get(pick["kind"], pick["kind"])
    views = f", {pick['views']:,} views" if pick.get("views") else ""
    msg = ((picked_why + "\n\n") if picked_why else "") + \
        (f"**{e['name']}** → {pick['channel']}. I picked this {kind}: **“{pick['title']}”** ({pick['minutes']} min{views}). "
         f"I'll make {count} {style if style != 'auto' else ''} clip{'s' if count != 1 else ''} from it "
         f"(with a backup source in case a moment fails my quality checks). Nothing gets uploaded until you approve it.")
    job.update_reply(mid, text=re.sub(r"  +", " ", msg), cards=[card], streaming=False)
    return {"ok": True}


def run_chat(job):
    user, P = job.user, job.P
    text = (job.spec.get("text") or "").strip()
    files = job.spec.get("files") or []
    settings = appcore.get_settings(user)
    wallet = credits.Wallet(user)
    job.start([("think", "Thinking")])
    job.step("think")
    # each chat message costs 1 credit (owner unlimited); router answers that only show things are free
    mid = job.reply("", streaming=True)
    try:
        if files:
            out_cards = []
            for f in files[:3]:
                info = probe_source(user, {"type": "file", "value": f})
                out_cards.append(clip_confirm_card(user, {"type": "file", "value": f}, text, settings, info))
            c0 = out_cards[0]
            msg = (f"Got it: **{c0['source_info'].get('title') or 'your video'}** ({c0['source_info'].get('minutes')} min). "
                   "I'll find the best moments, edit them and put them in your queue for review (pick how many clips below). "
                   "Nothing gets uploaded until you approve it.")
            if not c0["unlimited"] and c0["balance"] is not None and c0["balance"] < c0["estimate"]:
                msg += f"\n\nHeads up: this needs ~{c0['estimate']} credits and you have {c0['balance']}. Try fewer clips or come back after the refill."
            job.update_reply(mid, text=msg, cards=out_cards, streaming=False)
            return {"ok": True}
        # ---- step 1: short exact commands only
        cmd = intent.is_short_command(text)
        if cmd == "help":
            ans = ai_chat(job, text, mid)
            job.update_reply(mid, text=ans.get("text") or HELP_TEXT, cards=[{"type": "chips", "items": HELP_CHIPS}], streaming=False)
            return {"ok": True}
        if cmd == "study":
            s = appcore.get_settings(user)
            job.update_reply(mid, text="I can study popular public Shorts now (analysis only: I watch, take notes and delete the media). "
                                       "Study mode is free but capped per day.", streaming=False,
                             cards=[{"type": "confirm", "action": "study", "state": "pending", "spec": {"videos": 5},
                                     "estimate": 0, "note": f"Daily cap {s.get('study_daily_cap', 50)} videos"}])
            return {"ok": True}
        if cmd == "upload":
            pend = appcore.list_clips(user, status=["pending", "approved"])[:4]
            job.update_reply(mid, text=("I only upload when you press **Approve → Upload** (or Schedule) on a clip, so nothing goes out by accident. "
                                        + ("Here are your clips waiting:" if pend else "Your queue is empty right now.")),
                             cards=[{"type": "clip", "stem": c["stem"]} for c in pend], streaming=False)
            return {"ok": True}
        if cmd == "queue":
            pend = appcore.list_clips(user, status=["pending", "approved", "scheduled"])[:6]
            job.update_reply(mid, text=f"You have {len(pend)} clip(s) waiting." if pend else "No clips waiting. Paste a link to make some!",
                             cards=[{"type": "clip", "stem": c["stem"]} for c in pend] + [{"type": "nav", "to": "queue", "label": "Open Clip Queue"}],
                             streaming=False)
            return {"ok": True}
        if cmd == "setup":
            import welcome
            note = welcome.ask_again(user)
            job.update_reply(mid, text=note["text"], streaming=False)
            return {"ok": True}
        if cmd == "space":
            import space
            note = space.offer(user)
            if note["asked"]:
                body = "I put the question in Disk space. I will not delete anything unless you press Delete."
            elif note["uploaded"] or note["stale"]:
                body = "I already asked, and I'm waiting for your answer. I will not delete anything until you press Delete or Keep."
            else:
                body = "Nothing to clear. Uploaded clips and clips left unuploaded for 2 days are the only ones I ask about."
            job.update_reply(mid, text=body, streaming=False)
            return {"ok": True}
        if cmd in ("trending", "prescribe") or intent.board_request(text) in ("trending", "prescribe"):
            import trends
            which = cmd or intent.board_request(text)
            job.step("think", "active", "Reading the highest-viewed clips…", label="Trends")
            board = trends.ensure(refresh=True, say=job.say)
            body = trends.prescription_text(board) if which == "prescribe" else trends.list_text(board)
            job.update_reply(mid, text=body, streaming=False)
            return {"ok": True}
        if cmd == "improve":
            note = learn.self_improve(P)
            import craft
            extra = f" I tightened {note['added']} lesson(s) from clips you already rejected." if note["added"] else \
                " Nothing new in your rejections, so the built-in livestream skills stay as they are."
            job.update_reply(mid, text=craft.overview() + extra, cards=[{"type": "nav", "to": "learned", "label": "Open What I've Learned"}],
                             streaming=False)
            return {"ok": True}
        if cmd == "lessons":
            ls = [l for l in learn.lessons(P) if l["active"]][:6]
            txt = ("Here's what I've learned so far:\n" + "\n".join(f"• {l['text']} ({l['evidence']} signals)" for l in ls)) if ls else \
                  "Nothing solid yet: I need at least 2 signals (rejections, edits, performance) before a lesson changes what I do."
            job.update_reply(mid, text=txt, cards=[{"type": "nav", "to": "learned", "label": "Open What I've Learned"}], streaming=False)
            return {"ok": True}
        if cmd == "stats":
            import stats
            s = stats.cached(user)
            if s and s.get("ok"):
                ch = s["channel"]
                txt = f"**{ch.get('title') or 'Your channel'}**: {ch.get('subscribers') or '?'} subscribers, {ch.get('views') or '?'} total views ({ch.get('source')})."
            else:
                txt = "I haven't read your stats yet. Open Stats and press Refresh."
            job.update_reply(mid, text=txt, cards=[{"type": "nav", "to": "stats", "label": "Open Stats"}], streaming=False)
            return {"ok": True}
        if cmd == "credits":
            st = wallet.status()
            txt = "You're the owner: unlimited credits." if st["unlimited"] else \
                f"You have **{st['balance']}** credits. +{st['daily']} refill {st['refill_in']} (max {st['cap']})."
            job.update_reply(mid, text=txt, cards=[{"type": "nav", "to": "credits", "label": "Usage history"}], streaming=False)
            return {"ok": True}
        live_q = intent.livestream_query(text)
        if live_q is not None:
            import knowledge
            import craft
            if live_q == "*":
                body = craft.overview()
            else:
                parts = re.split(r"\s+and\s+|,\s*", live_q, flags=re.I)
                entries = []
                for part in parts:
                    part = part.strip()
                    if not part or not intent.valid_name(part):
                        continue
                    hit = knowledge.lookup(part, live=False)
                    if hit:
                        entries.append(hit)
                body = craft.answer(live_q, entries[:2]) if entries else \
                    f"I don't have a livestream profile for “{live_q}” yet. " + craft.overview()
            job.update_reply(mid, text=body, streaming=False)
            return {"ok": True}
        q = intent.lookup_query(text)
        if q:
            import knowledge
            e = knowledge.lookup(q, say=job.say)
            if not e:
                job.update_reply(mid, text=f"I couldn't find “{q}”.", streaming=False)
            else:
                job.update_reply(mid, text=streamer_text(e), cards=[{"type": "streamer", "data": streamer_card(e)}], streaming=False)
            return {"ok": True}
        topic = intent.trend_query(text)
        if topic:
            wallet.spend(credits.admin()["costs"]["trend_check"], "trend_check", note=topic[:40])
            import knowledge
            job.step("think", "active", "Searching YouTube + Twitch…", label="Checking trends")
            e = knowledge.lookup(topic, live=False)
            r = knowledge.trend_check(topic, e, say=job.say)
            job.update_reply(mid, text=trend_text(topic, r), streaming=False,
                             cards=[{"type": "trend", "data": {k: r.get(k) for k in ("terms", "moods", "examples", "games")}}])
            return {"ok": True}
        # ---- step 2: intent extraction (AI JSON, validated by code)
        wallet.spend(credits.admin()["costs"]["chat_message"], "chat_message")
        import converse
        if converse.is_work_request(text):
            if converse.needs_source(text):
                job.update_reply(mid, text="Sure! Paste the link (or drop the video file here) and I'll get started.", streaming=False)
                return {"ok": True}
            job.step("think", "active", "Understanding your request…", label="Thinking")
            it = understand_request(user, text)
            job.d["intent"] = {k: v for k, v in it.items() if k != "streamer_entry"}
            job.d["intent"]["streamer_entry"] = (it.get("streamer_entry") or {}).get("name")
            job.save()
            if it["intent"] == "make_clip":
                return clip_request(job, mid, it, text, settings)
        job.step("think", "active", label="Thinking")
        ans = ai_chat(job, text, mid)
        job.update_reply(mid, text=ans.get("text") or "(no answer)", cards=ans.get("cards", []), streaming=False)
        return {"ok": True}
    except credits.OutOfCredits as ex:
        job.update_reply(mid, text=out_of_credits_text(ex), cards=[{"type": "nav", "to": "credits", "label": "See usage"}], streaming=False)
        return {"ok": False}
    except Exception as ex:
        job.update_reply(mid, text=f"Hmm, that didn't work: {str(ex)[:240]}", streaming=False, error=True)
        raise


def out_of_credits_text(ex):
    return (f"You're out of credits for now 🙃 (this needs {ex.need}, you have {ex.have}). "
            f"Your credits refill {credits._until(ex.refill_at)}. Meanwhile you can still review, edit and approve clips in your queue: that's free.")


HELP_TEXT = ("I'm **Clip Farmer**. Paste a YouTube/Twitch link or drop a video and I'll find the best moments, "
             "edit them into Shorts (captions, hook, memes, facecam layout) and put them in your queue. "
             "You approve every upload yourself.\n\n"
             "Ask how a streamer livestreams (Kai Cenat, IShowSpeed, and NickEh30 are different shows) and I'll answer from skills in my own code, "
             "without spending credits. I also re-train those lessons by myself from clips you reject. "
             "You can ask about streamers, trends, your stats, or tell me to study. "
             "If a clip is already uploaded, or it has sat here unuploaded for 2 days, I ask before deleting the copy on this PC. You decide.")


def _topics(e):
    import knowledge
    return knowledge.clean_topics(e)


def streamer_card(e):
    return {"name": e["name"], "region": e.get("region"), "language": e.get("language"),
            "followers": (e.get("youtube") or {}).get("followers"), "categories": e.get("categories"),
            "topics": _topics(e)[:6], "platforms": e.get("platforms"), "layout": e.get("layout_hints"),
            "updated": (e.get("sources") or [{}])[-1].get("date")}


def streamer_text(e, short=False):
    f = (e.get("youtube") or {}).get("followers")
    bits = [f"**{e['name']}**" + (f" ({e.get('region')})" if e.get("region") else "")]
    if f:
        bits.append(f"{f:,} YouTube subscribers")
    if e.get("categories"):
        bits.append("makes: " + ", ".join(e["categories"][:4]))
    if not short and _topics(e):
        bits.append("lately: " + ", ".join(_topics(e)[:6]))
    if not short and e.get("layout_hints"):
        bits.append("facecam: " + str(e["layout_hints"].get("facecam")))
    if not short:
        try:
            import craft
            card = craft.for_entry(e)
            if card:
                bits.append(card["label"] + ": " + card["how"])
        except Exception:
            pass
    return " · ".join(bits)


AI_TOOLS = [
    {"type": "function", "function": {"name": "trending", "description": "Current highest-viewed clips Clip Farmer is tracking, each with its main source stream when known. No credits.",
                                      "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "prescribe", "description": "One prescription: the single highest-viewed clip right now, the stream it was cut from, and how to cut that streamer.",
                                      "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "lookup_streamer", "description": "Facts about a streamer/creator from the knowledge base.",
                                      "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}},
    {"type": "function", "function": {"name": "read_playbook", "description": "Read a section of the editing playbook (e.g. 'funny', 'podcast', 'meme', 'pacing').",
                                      "parameters": {"type": "object", "properties": {"section": {"type": "string"}}, "required": ["section"]}}},
    {"type": "function", "function": {"name": "list_queue", "description": "Clips waiting for review.", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "list_memes", "description": "Meme/sticker/sfx library, optional tag filter.",
                                      "parameters": {"type": "object", "properties": {"tag": {"type": "string"}}}}},
    {"type": "function", "function": {"name": "propose_clip_job", "description": "Offer to make clips (shows the user a confirm card with the credit cost; does not start).",
                                      "parameters": {"type": "object", "properties": {"source_url": {"type": "string"}, "streamer": {"type": "string"},
                                                                                     "count": {"type": "integer"}, "style": {"type": "string"}}}}},
    {"type": "function", "function": {"name": "ask_choice", "description": "Ask the user a multiple-choice question (shows buttons).",
                                      "parameters": {"type": "object", "properties": {"question": {"type": "string"}, "options": {"type": "array", "items": {"type": "string"}}},
                                                     "required": ["question", "options"]}}},
]


def _playbook_section(q):
    try:
        txt = (HERE / "skills" / "EDITING_PLAYBOOK.md").read_text(encoding="utf-8")
    except OSError:
        return "playbook missing"
    parts = re.split(r"\n(?=#{2,3} )", txt)
    q = (q or "").lower()
    hits = [p for p in parts if q and q in p.lower()[:200]] or [p for p in parts if q and q in p.lower()]
    return ("\n".join(hits[:2]) or parts[0])[:2500]


def system_prompt(user):
    P = appcore.paths(user)
    name = "Aman" if user.owner else "the user"
    s = (f"You are Clip Farmer, a friendly clip-editing assistant for {name} (a young YouTube Shorts creator). Be short, upbeat, plain-spoken. "
         "You can't upload or post: uploads happen ONLY when the user presses Approve/Upload on a clip card. Never claim you uploaded. "
         "To make clips, call propose_clip_job (the user confirms the credit cost). Never suggest removing watermarks or adding copyrighted music. "
         "Never invent or use example/placeholder links: only links the user pasted. "
         "Use the tools for facts; don't invent stats or links. "
         "How a streamer livestreams is a skill in your code: use the Known streamer line, and don't spend a lookup to repeat it. "
         "You already self-improve from rejections. You do not edit the website or deploy it. "
         "If they ask what is trending or for one prescription, use the tracked highest-viewed clips and name the main stream each clip came from. "
         "Never delete a local clip yourself. Uploaded clips and clips left unuploaded for 2 days get a question, and the user decides.\n")
    try:
        g = (HERE / "skills" / "STYLE_GUIDE.md").read_text(encoding="utf-8")
        s += "\nStyle guide summary (learned from public Shorts):\n" + g[:1400] + "\n"
    except OSError:
        pass
    lb = learn.prompt_block(P)
    if lb:
        s += "\n" + lb + "\n"
    return s


def ai_chat(job, text, mid=None):
    """Conversational reply (persona, multi-turn memory, streaming): see converse.py."""
    import converse
    try:
        return converse.chat_turn(job, text, mid, sys.modules[__name__])
    except Exception:
        return _ai_chat_v1(job, text)


def _ai_chat_v1(job, text):
    user, P = job.user, job.P
    load_user_env(user)
    import providers
    chain = providers.ProviderChain(log=lambda *a, **k: None)
    if not chain.usable():
        return {"text": "My AI brain isn't connected right now (no free provider is set up), but I can still do the main stuff: "
                        "paste a link to make clips, ask “who is …”, “what's trending for …”, or say “study now”.",
                "cards": [{"type": "chips", "items": HELP_CHIPS}]}
    msgs = [{"role": "system", "content": system_prompt(user)}]
    try:
        import knowledge
        for e in knowledge.find_mentions(text):
            msgs[0]["content"] += "\nKnown streamer: " + knowledge.brief(e)
    except Exception:
        pass
    hist = []
    try:
        c = appcore.load_chat(user, job.chat_id)
        for m in c["messages"][-12:-1]:
            if m.get("text"):
                hist.append({"role": "user" if m["role"] == "user" else "assistant", "content": m["text"][:800]})
    except Exception:
        pass
    msgs += hist + [{"role": "user", "content": text}]
    cards = []
    names = [t["function"]["name"] for t in AI_TOOLS]
    for _ in range(5):
        msg, pname, model = chain.chat(msgs, AI_TOOLS, names)
        msg.pop("_took", None)
        calls = msg.get("tool_calls") or []
        msgs.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
        if not calls:
            return {"text": (msg.get("content") or "").strip(), "cards": cards}
        for tc in calls:
            nm = tc["function"]["name"]
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except ValueError:
                args = {}
            res = ai_tool(job, nm, args, cards)
            msgs.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(res, ensure_ascii=False)[:3000]})
    return {"text": "Done.", "cards": cards}


def ai_tool(job, name, args, cards):
    user = job.user
    settings = appcore.get_settings(user)
    try:
        if name in ("trending", "prescribe"):
            import trends
            board = trends.ensure(refresh=True, say=job.say)
            text = trends.prescription_text(board) if name == "prescribe" else trends.list_text(board)
            return {"text": text, "top": (board.get("clips") or [None])[0]}
        if name == "lookup_streamer":
            import knowledge
            e = knowledge.lookup(args.get("name", ""), say=job.say)
            if e:
                cards.append({"type": "streamer", "data": streamer_card(e)})
            return streamer_card(e) if e else {"error": "not found"}
        if name == "read_playbook":
            return {"text": _playbook_section(args.get("section"))}
        if name == "list_queue":
            return {"clips": [{"stem": c["stem"], "title": c["title"], "status": c["status"]} for c in appcore.list_clips(user)[:10]]}
        if name == "list_memes":
            d = appcore._read(HERE / "assets" / "memes" / "memes.json", {}) or {}
            tag = (args.get("tag") or "").lower()
            return {"assets": [{"id": a["id"], "kind": a.get("kind"), "tags": a.get("tags")} for a in d.get("assets", [])
                               if not tag or tag in " ".join(a.get("tags", [])) + " " + a["id"]][:40]}
        if name == "propose_clip_job":
            utext = job.spec.get("text") or ""
            if args.get("source_url") and (intent.blocked_url(args["source_url"]) or args["source_url"] not in utext):
                return {"error": "source_url must be a link the user pasted (never invent or use example links). "
                                 "Use the streamer field with a real streamer name instead."}
            if args.get("streamer") and not intent.valid_name(args["streamer"]):
                return {"error": f"'{args['streamer']}' is not a streamer name"}
            args["count"] = intent.count_in(utext, 1)
            if args.get("source_url"):
                src = {"type": "url", "value": args["source_url"]}
                info = probe_source(user, src)
            elif args.get("streamer"):
                src = {"type": "streamer", "value": args["streamer"], "streamer": args["streamer"]}
                info = {"title": f"{args['streamer']}'s top clips", "minutes": 1.5 * int(args.get("count") or 3)}
            else:
                return {"error": "need source_url or streamer"}
            card = clip_confirm_card(user, src, f"{args.get('count') or ''} clips {args.get('style') or ''}", settings, info)
            cards.append(card)
            return {"ok": True, "shown_to_user": "confirm card with cost", "estimate": card["estimate"]}
        if name == "ask_choice":
            opts = [str(o)[:60] for o in (args.get("options") or [])][:6]
            cards.append({"type": "question", "question": str(args.get("question"))[:200], "options": opts, "answered": None})
            return {"ok": True, "note": "the user will answer with a button"}
    except Exception as ex:
        return {"error": str(ex)[:200]}
    return {"error": "unknown tool"}


# ====================================================================== main
def run_setup(job):
    """Finish PC setup with whichever free AI answers. The user already pressed Set up."""
    import providers
    import welcome
    user = job.user
    spent = int(job.spec.get("estimate") or welcome.cost())
    wallet = credits.Wallet(user)
    job.start([("credits", "Checking credits"), ("ai", "Finding a free AI"), ("done", "Finishing")])
    job.step("credits")
    wallet.spend(spent, "pc_setup", note="first-time PC setup")
    job.d["credits"] = {"reserved": spent}
    job.step("credits", "done", "owner: unlimited" if wallet.unlimited else f"used {spent}")
    try:
        load_user_env(user)
        chain = providers.ProviderChain(log=job.say)
        ready = [(n, label) for n, label, ok, _why in chain.status() if ok]
        if not ready:
            job.say("No free AI is ready yet. Installing what this PC is missing…")
            import setup_clipfarmer as setup
            setup.say = job.say
            setup.deps()
            chain = providers.ProviderChain(log=job.say)
            ready = [(n, label) for n, label, ok, _why in chain.status() if ok]
        if not ready:
            job.say("Still no free AI. Setting up a local one…")
            import setup_clipfarmer as setup
            setup.say = job.say
            exe = setup.install_ollama()
            if exe:
                setup.pull_models(exe)
            chain = providers.ProviderChain(log=job.say)
            ready = [(n, label) for n, label, ok, _why in chain.status() if ok]
        job.step("ai")
        if not ready:
            wallet.refund(spent, "pc_setup", note="no free AI answered")
            welcome.mark(user, "skipped")
            job.step("ai", "skipped", "no free AI")
            job.step("done", "done", "not finished")
            job.reply("I couldn't find a free AI to finish setup, so I put those credits back. "
                      "Add a free key or install Ollama, then say “set up this PC”.")
            return {"ok": False}
        name, label = ready[0]
        line = simple_complete(chain, [
            {"role": "system", "content": "You are Clip Farmer. One short sentence. No tools."},
            {"role": "user", "content": "Tell the user their PC setup is finished and they can paste a link."},
        ], max_tokens=80, temperature=0.2)
        job.step("ai", "done", label)
        welcome.mark(user, "done")
        daily = credits.admin()["daily_refill"]
        body = (line or "This PC is set up.").strip()
        body += f"\n\nI used {label}. The setup used {spent} credits. Your free {daily} a day still refills. Paid plans can come later."
        job.step("done", "done", name)
        job.reply(body)
        return {"ok": True, "provider": name}
    except Exception:
        try:
            wallet.refund(spent, "pc_setup", note="setup failed")
        except Exception:
            pass
        welcome.mark(user, "skipped")
        raise


RUNNERS = {"clip": run_clip, "upload": run_upload, "study": run_study, "style": run_style, "stats": run_stats,
           "kb": run_kb, "trend": run_trend, "chat": run_chat, "setup": run_setup}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--job", required=True)
    a = ap.parse_args()
    user = users.User(a.user)
    if not (user.dir / "profile.json").exists():
        raise SystemExit("no such profile")
    if not user.legacy:                     # isolation: never inherit the owner's YouTube files
        os.environ.pop("YT_TOKEN_FILE", None)
        os.environ.pop("YT_CLIENT_FILE", None)
    job = Job(user, a.job)
    fn = RUNNERS.get(job.kind)
    if not fn:
        job.finish(state="error", error="unknown job kind")
        return 2
    try:
        res = fn(job)
        job.finish(res)
        if job.kind == "clip":
            try:
                import converse
                summary = converse.clips_summary(job, res)
                if summary:
                    job.reply(summary)
            except Exception:
                pass
        return 0
    except Cancelled:
        job.finish(state="cancelled", error="Cancelled")
        if job.kind == "clip":
            job.reply("Stopped. (Unused credits were refunded.)")
        return 1
    except credits.OutOfCredits as ex:
        job.finish(state="error", error=out_of_credits_text(ex))
        job.reply(out_of_credits_text(ex), cards=[{"type": "nav", "to": "credits", "label": "See usage"}])
        return 1
    except Exception as ex:
        tb = traceback.format_exc()
        try:
            (job.P.jobs / f"{a.job}.trace.txt").write_text(tb, encoding="utf-8")
        except OSError:
            pass
        msg = str(ex)[:400] or ex.__class__.__name__
        job.finish(state="error", error=msg)
        if job.kind in ("clip", "upload", "study", "trend", "setup") and job.chat_id:
            job.reply(f"⚠️ {msg}", error=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
