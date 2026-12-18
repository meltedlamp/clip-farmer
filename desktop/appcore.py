r"""Clip Farmer v2 per-user storage: folders, settings, the review queue, chats and jobs.
Pure file operations, no global state, so the dashboard can serve several profiles safely.

Owner 'melted' keeps the original folders (uploader\clipper_data\ready, clipfarmer\data) so the old CLI
upload path (tools.t_upload_youtube) still finds the clips. Other profiles live in users\NAME\ only."""
import json
import os
import re
import secrets
import time
from datetime import datetime
from pathlib import Path

import profiles as users

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
DEFAULTS = {
    "content_type": "auto", "clips_per_job": 3, "min_len": 0, "max_len": 0, "caption_style": "bold_pop",
    "hook": True, "meme_level": 2, "censor": "beep", "watermark_on": False, "watermark_text": "",
    "end_card_on": False, "end_card_text": "", "privacy": "private", "whisper_model": "small",
    "provider": "auto", "channel": None, "channel_url": None, "trend_check": True, "theme": "dark",
    "study_mode": False, "study_daily_cap": 50, "study_idle_only": True, "share_lessons": True,
    "layout": "auto", "self_rate": True,
}
OWNER_DEFAULTS = {"channel_url":
                  "https://www.youtube.com/channel/UC_wTqDCMGAXm8TgK4KzmqIQ"}
REVIEW_STATES = ("pending", "approved", "scheduled", "uploading", "uploaded", "rejected", "failed")


def _read(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _write(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(p) + f".{os.getpid()}.tmp"
    Path(tmp).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


class Paths:
    def __init__(self, user):
        self.user = user
        self.name = user.name
        self.owner = user.owner
        self.udir = user.dir
        if user.legacy:
            self.clip_root = BASE / "clipper_data"
            self.data = HERE / "data"
        else:
            self.clip_root = user.dir / "clipper_data"
            self.data = user.dir / "data"
        self.ready = self.clip_root / "ready"
        self.work = self.clip_root / "work"
        self.sources = self.clip_root / "sources"
        self.chats = user.dir / "chats"
        self.jobs = user.dir / "jobs"
        self.uploads_tmp = user.dir / "uploads"
        self.settings = user.dir / "settings.json"
        self.lessons = user.dir / "lessons.jsonl"
        self.signals = user.dir / "signals.jsonl"
        self.memes = user.dir / "memes"
        self.music = user.dir / "music"
        for d in (self.ready, self.work, self.sources, self.chats, self.jobs, self.uploads_tmp, self.data):
            d.mkdir(parents=True, exist_ok=True)


def paths(user):
    return Paths(user)


# ---------------------------------------------------------------- settings
def get_settings(user):
    s = dict(DEFAULTS)
    if user.owner:
        s.update(OWNER_DEFAULTS)
    s.update(_read(paths(user).settings, {}) or {})
    return s


ALLOWED_SETTINGS = {k: type(v) for k, v in DEFAULTS.items()}


def set_settings(user, changes):
    s = _read(paths(user).settings, {}) or {}
    for k, v in (changes or {}).items():
        if k not in DEFAULTS:
            continue
        if k in ("clips_per_job", "meme_level", "min_len", "max_len", "study_daily_cap"):
            try:
                v = int(v)
            except Exception:
                continue
            v = {"clips_per_job": max(1, min(v, 10)), "meme_level": max(0, min(v, 3)), "min_len": max(0, min(v, 60)),
                 "max_len": max(0, min(v, 60)), "study_daily_cap": max(0, min(v, 300))}[k]
        elif isinstance(DEFAULTS[k], bool):
            v = bool(v) if not isinstance(v, str) else v.lower() in ("1", "true", "on", "yes")
        elif k == "privacy" and v not in ("private", "unlisted", "public"):
            continue
        elif k == "caption_style" and v not in ("bold_pop", "beast", "comic", "clean", "neon"):
            continue
        elif isinstance(v, str):
            v = v.strip()[:200]
        if k == "share_lessons" and not user.owner:
            continue                       # only the owner switches install-wide sharing
        s[k] = v
    _write(paths(user).settings, s)
    return get_settings(user)


def channels(user):
    cj = _read(user.channels_file, {"default": None, "channels": {}}) or {}
    out = []
    for name, ch in (cj.get("channels") or {}).items():
        tf = BASE / ch.get("token_file", "")
        cf = BASE / ch.get("client_file", "")
        out.append({"name": name, "default": name == cj.get("default"), "signed_in": tf.is_file(),
                    "client_file_present": cf.is_file(), "daily_cap": ch.get("daily_cap", 3)})
    return out


# ---------------------------------------------------------------- review queue (clip JSON next to the mp4)
def _safe_stem(stem):
    if not re.fullmatch(r"[A-Za-z0-9_\-\.]{1,90}", str(stem or "")):
        raise ValueError("bad clip id")
    return stem


def clip_json(user, stem):
    return paths(user).ready / f"{_safe_stem(stem)}.json"


def load_clip(user, stem):
    d = _read(clip_json(user, stem))
    if not d:
        raise ValueError("no such clip")
    d.setdefault("review", {"status": "uploaded" if d.get("uploaded") else "pending"})
    return d


def save_clip(user, d):
    _write(clip_json(user, d["stem"]), d)
    y = (d.get("captions") or {}).get("youtube") or {}
    try:
        (paths(user).ready / f"{d['stem']}.captions.txt").write_text(
            "=== YOUTUBE SHORT ===\nTITLE: " + y.get("title", "") + "\n\nDESCRIPTION:\n" + y.get("description", "") + "\n",
            encoding="utf-8")
    except OSError:
        pass


def rating_brief(user, stem):
    """Self-rating saved next to the clip (selfrate.py), or None. Never raises."""
    try:
        import selfrate
        return selfrate.brief(paths(user), stem)
    except Exception:
        return None


def list_clips(user, status=None):
    out = []
    posted = _posted_keys(user)
    for jf in sorted(paths(user).ready.glob("*.json"), key=lambda p: -p.stat().st_mtime):
        if jf.name.endswith((".dry_payload.json",)):
            continue
        d = _read(jf)
        if not d or not d.get("stem") or not d.get("file"):
            continue
        mp4 = Path(d["file"])
        if not mp4.is_file():
            alt = paths(user).ready / mp4.name
            if alt.is_file():
                d["file"] = str(alt)
            else:
                continue
        rv = d.get("review") or {}
        if not rv:
            rv = {"status": "uploaded" if d.get("key") in posted else "pending", "legacy": True}
        d["review"] = rv
        if status and rv.get("status") not in (status if isinstance(status, (list, tuple)) else [status]):
            continue
        y = (d.get("captions") or {}).get("youtube") or {}
        out.append({"stem": d["stem"], "title": y.get("title", ""), "description": y.get("description", ""),
                    "hashtags": y.get("hashtags", []), "duration": d.get("duration"), "size_mb": d.get("size_mb"),
                    "created": d.get("created"), "status": rv.get("status"), "scheduled_at": rv.get("scheduled_at"),
                    "privacy": rv.get("privacy"), "link": rv.get("link"), "reason": rv.get("reason"),
                    "streamer": (d.get("moment") or {}).get("streamer"), "ctype": d.get("ctype"),
                    "layout": (d.get("layout") or {}).get("mode") if isinstance(d.get("layout"), dict) else d.get("layout"),
                    "beats": d.get("beats", []), "made_by": d.get("made_by", "clipper"), "hook": d.get("hook"),
                    "self_review": (d.get("self_review") or {}).get("issues", []), "error": rv.get("error"),
                    "rating": rating_brief(user, d["stem"])})
    return out


def _posted_keys(user):
    p = paths(user).clip_root / "posted_platforms.csv"
    keys = set()
    try:
        import csv
        with open(p, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("platform") == "youtube" and r.get("status") in ("posted", "scheduled"):
                    keys.add(r.get("key"))
    except OSError:
        pass
    return keys


def set_review(user, stem, status, **extra):
    if status not in REVIEW_STATES:
        raise ValueError("bad status")
    d = load_clip(user, stem)
    rv = dict(d.get("review") or {})
    rv.update(status=status, updated=datetime.now().isoformat(timespec="seconds"), **extra)
    rv.setdefault("history", []).append({"status": status, "at": rv["updated"]})
    d["review"] = rv
    save_clip(user, d)
    return d


def edit_meta(user, stem, title=None, description=None, hashtags=None):
    """Returns (clip, diff) - the diff is a learning signal."""
    d = load_clip(user, stem)
    y = d.setdefault("captions", {}).setdefault("youtube", {})
    before = {"title": y.get("title", ""), "description": y.get("description", ""), "hashtags": list(y.get("hashtags", []))}
    if title is not None:
        t = re.sub(r"\s+", " ", str(title)).strip()[:100]
        if not t:
            raise ValueError("title can't be empty")
        y["title"] = t
    if description is not None:
        y["description"] = str(description)[:4900]
    if hashtags is not None:
        if isinstance(hashtags, str):
            hashtags = re.split(r"[\s,]+", hashtags)
        y["hashtags"] = [re.sub(r"[^0-9A-Za-z_]", "", h.lstrip("#")) for h in hashtags if re.sub(r"[^0-9A-Za-z_]", "", h.lstrip("#"))][:15]
        tags = list(dict.fromkeys(y.get("yt_tags", []) + y["hashtags"]))
        y["yt_tags"] = tags[:15]
    after = {"title": y.get("title", ""), "description": y.get("description", ""), "hashtags": list(y.get("hashtags", []))}
    save_clip(user, d)
    return d, {"before": before, "after": after}


def delete_clip_files(user, stem):
    for p in paths(user).ready.glob(_safe_stem(stem) + ".*"):
        try:
            p.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------- chats (conversation history for the UI)
def new_chat(user, title="New chat"):
    cid = datetime.now().strftime("%Y%m%d%H%M%S") + "_" + secrets.token_hex(3)
    _write(paths(user).chats / f"{cid}.json", {"id": cid, "title": title, "created": datetime.now().isoformat(timespec="seconds"),
                                               "messages": []})
    return cid


def _chat_file(user, cid):
    if not re.fullmatch(r"[0-9]{14}_[0-9a-f]{6}", str(cid or "")):
        raise ValueError("bad chat id")
    return paths(user).chats / f"{cid}.json"


def load_chat(user, cid):
    c = _read(_chat_file(user, cid))
    if not c:
        raise ValueError("no such chat")
    return c


def append_chat(user, cid, msg):
    f = _chat_file(user, cid)
    c = _read(f) or {"id": cid, "title": "New chat", "messages": []}
    msg = dict(msg)
    msg.setdefault("id", secrets.token_hex(5))
    msg.setdefault("at", datetime.now().isoformat(timespec="seconds"))
    c["messages"].append(msg)
    if c.get("title") in (None, "New chat") and msg.get("role") == "user":
        if msg.get("text"):
            c["title"] = msg["text"][:48]
        elif msg.get("files"):
            c["title"] = "Clip " + str(msg["files"][0])[:42]
    _write(f, c)
    return msg


def update_chat_msg(user, cid, mid, **changes):
    f = _chat_file(user, cid)
    c = _read(f)
    for m in c.get("messages", []):
        if m.get("id") == mid:
            m.update(changes)
    _write(f, c)


def list_chats(user):
    out = []
    for f in sorted(paths(user).chats.glob("*.json"), key=lambda p: -p.stat().st_mtime)[:60]:
        c = _read(f) or {}
        out.append({"id": c.get("id"), "title": c.get("title") or "Chat", "updated": datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="minutes"),
                    "n": len(c.get("messages", []))})
    return out


def delete_chat(user, cid):
    try:
        _chat_file(user, cid).unlink()
    except OSError:
        pass


# ---------------------------------------------------------------- jobs (written by worker.py, read by the UI)
def job_file(user, jid):
    if not re.fullmatch(r"j[0-9]{14}_[0-9a-f]{6}", str(jid or "")):
        raise ValueError("bad job id")
    return paths(user).jobs / f"{jid}.json"


def new_job_id():
    return "j" + datetime.now().strftime("%Y%m%d%H%M%S") + "_" + secrets.token_hex(3)


def read_job(user, jid):
    return _read(job_file(user, jid))


def list_jobs(user, active_only=False):
    out = []
    for f in sorted(paths(user).jobs.glob("j*.json"), key=lambda p: -p.stat().st_mtime)[:40]:
        j = _read(f)
        if j and (not active_only or j.get("state") in ("queued", "running")):
            out.append(j)
    return out


def any_job_running():
    """True while any profile has a clip job running (study mode pauses)."""
    for d in users.USERS.glob("*/jobs/j*.json"):
        try:
            if time.time() - d.stat().st_mtime < 120:
                j = _read(d) or {}
                if j.get("state") == "running" and j.get("kind") in ("clip", "agent", "upload"):
                    return True
        except OSError:
            pass
    return False
