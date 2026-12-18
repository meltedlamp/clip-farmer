r"""Clip Farmer v2 channel stats: views / likes / comments for your channel and for the Shorts Clip Farmer uploaded.

Read-only. The first choice is the YouTube Data API with the channel's existing sign-in (videos.list / channels.list /
playlistItems.list, about 3-6 quota units per refresh, no writes). If the channel is not signed in or the call fails,
it falls back to public numbers read with yt-dlp (no login, no quota).
Each refresh also feeds the learning loop with performance at about 48 h and 7 days after upload."""
import csv
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import appcore
import learn

HERE = Path(__file__).resolve().parent


def _uploads(P):
    rows = []
    try:
        with open(P.data / "uploads.csv", encoding="utf-8", newline="") as f:
            rows = [r for r in csv.DictReader(f) if r.get("video_id")]
    except OSError:
        pass
    return rows


def _api(user, channel):
    """Returns (channel_stats, {video_id: stats}) using the saved YouTube sign-in, or raises."""
    import tools
    from clipper import auth
    tools.configure_user(user)
    ctx = tools.Ctx(channel=channel, no_post=True, say=lambda *a, **k: None)
    if not ctx.channel:
        raise RuntimeError("no channel set up")
    creds = auth.yt_credentials(ctx.c)
    from googleapiclient.discovery import build
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    ch = yt.channels().list(part="snippet,statistics,contentDetails", mine=True).execute()
    item = (ch.get("items") or [{}])[0]
    st = item.get("statistics", {})
    up_pl = item.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
    chan = {"source": "YouTube Data API (read-only)", "channel": ctx.channel, "title": item.get("snippet", {}).get("title"),
            "id": item.get("id"), "subscribers": _int(st.get("subscriberCount")), "views": _int(st.get("viewCount")),
            "videos": _int(st.get("videoCount"))}
    ids = []
    if up_pl:
        pl = yt.playlistItems().list(part="contentDetails", playlistId=up_pl, maxResults=50).execute()
        ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
    vids = {}
    for k in range(0, len(ids), 50):
        r = yt.videos().list(part="snippet,statistics,contentDetails", id=",".join(ids[k:k + 50])).execute()
        for v in r.get("items", []):
            s = v.get("statistics", {})
            vids[v["id"]] = {"id": v["id"], "title": v["snippet"].get("title"), "published": v["snippet"].get("publishedAt"),
                             "views": _int(s.get("viewCount")), "likes": _int(s.get("likeCount")),
                             "comments": _int(s.get("commentCount")), "duration": _iso_dur(v["contentDetails"].get("duration"))}
    return chan, vids


def _public(channel_url):
    """Public numbers via yt-dlp (no login, no quota)."""
    if not channel_url:
        raise RuntimeError("no channel URL in Settings")
    url = channel_url.rstrip("/")
    out = {}
    chan = {"source": "public page (yt-dlp, no login)", "url": url}
    for tab in ("shorts", "videos"):
        r = subprocess.run([sys.executable, "-m", "yt_dlp", "--no-warnings", "--ignore-config", "--flat-playlist", "-J",
                            "--playlist-end", "50", url + "/" + tab], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            continue
        try:
            d = json.loads(r.stdout)
        except ValueError:
            continue
        chan.setdefault("title", d.get("channel") or d.get("uploader") or d.get("title"))
        chan.setdefault("subscribers", d.get("channel_follower_count"))
        chan.setdefault("id", d.get("channel_id"))
        for e in d.get("entries") or []:
            if e and e.get("id") and e["id"] not in out:
                out[e["id"]] = {"id": e["id"], "title": e.get("title"), "views": e.get("view_count"), "likes": None,
                                "comments": None, "duration": e.get("duration"), "published": None, "kind": tab}
    if not out and not chan.get("title"):
        raise RuntimeError("could not read the public channel page")
    chan["videos"] = len(out)
    chan["views"] = sum(v["views"] or 0 for v in out.values()) or None
    return chan, out


def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def _iso_dur(s):
    import re
    m = re.fullmatch(r"P(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", s or "")
    if not m:
        return None
    h, mi, se = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + se


def refresh(user, channel=None, prefer_api=True, say=print):
    P = appcore.paths(user)
    s = appcore.get_settings(user)
    errors = []
    chan = vids = None
    if prefer_api:
        try:
            chan, vids = _api(user, channel or s.get("channel"))
        except Exception as ex:
            errors.append(f"API: {str(ex)[:160]}")
    if chan is None:
        try:
            chan, vids = _public(s.get("channel_url"))
        except Exception as ex:
            errors.append(f"public: {str(ex)[:160]}")
    if chan is None:
        out = {"ok": False, "errors": errors, "at": datetime.now().isoformat(timespec="seconds")}
        appcore._write(P.data / "stats.json", out)
        return out
    ups = _uploads(P)
    mine = []
    now = datetime.now()
    seen = {sig.get("video_id") + ":" + sig.get("window", "") for sig in learn._read_jsonl(P.signals)
            if sig.get("kind") == "performance" and sig.get("video_id")}
    for u in ups:
        v = vids.get(u["video_id"]) or {}
        try:
            at = datetime.fromisoformat(u["timestamp"])
        except ValueError:
            continue
        age_h = (now - at).total_seconds() / 3600
        row = {"stem": u.get("stem"), "video_id": u["video_id"], "title": v.get("title") or u.get("title"),
               "uploaded": u["timestamp"], "age_h": round(age_h, 1), "views": v.get("views"), "likes": v.get("likes"),
               "comments": v.get("comments"), "privacy": u.get("privacy"), "link": f"https://www.youtube.com/shorts/{u['video_id']}"}
        mine.append(row)
        # performance signals for the learning loop: once at ~48 h, once at ~7 d
        for window, lo, hi in (("48h", 40, 96), ("7d", 160, 400)):
            if lo <= age_h <= hi and v.get("views") is not None and f"{u['video_id']}:{window}" not in seen:
                feats = {}
                try:
                    feats = learn.clip_features(appcore.load_clip(user, u.get("stem")))
                except Exception:
                    pass
                learn.signal(P, "performance", video_id=u["video_id"], window=window, views=v.get("views"),
                             likes=v.get("likes"), stem=u.get("stem"), **{k: feats.get(k) for k in ("duration", "ctype", "meme_level",
                                                                                                        "caption_style", "beats")})
    vlist = sorted(vids.values(), key=lambda x: -(x.get("views") or 0))
    avg = None
    vv = [x["views"] for x in vlist if x.get("views") is not None]
    if vv:
        avg = round(sum(vv) / len(vv))
    out = {"ok": True, "at": now.isoformat(timespec="seconds"), "channel": chan, "avg_views": avg, "top": vlist[:12],
           "clipfarmer_uploads": mine, "errors": errors}
    appcore._write(P.data / "stats.json", out)
    if any(sig for sig in mine):
        learn.derive(P)
    return out


def cached(user):
    return appcore._read(appcore.paths(user).data / "stats.json", None)


if __name__ == "__main__":
    import argparse
    import profiles
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default="melted")
    ap.add_argument("--public", action="store_true", help="skip the API, use public numbers only")
    a = ap.parse_args()
    u = profiles.User(a.user)
    print(json.dumps(refresh(u, prefer_api=not a.public), indent=1, ensure_ascii=False)[:3000])
