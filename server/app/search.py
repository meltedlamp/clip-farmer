"""Find the source video for a request: Twitch VODs or YouTube (yt-dlp search, optional Data API)."""
import difflib
import logging
import math
import re
from dataclasses import dataclass, field

import httpx

from . import config, ytdl
from .errors import BlockedError, UnavailableError, UserFacingError
from .parser import ClipRequest

log = logging.getLogger("clipfarmer.search")


@dataclass
class Video:
    url: str
    id: str
    title: str
    channel: str
    platform: str
    duration: float
    upload_date: str | None = None
    thumbnail: str | None = None
    is_live: bool = False
    picked_because: str = ""
    info: dict = field(default_factory=dict, repr=False)

    def public(self) -> dict:
        return {"url": self.url, "id": self.id, "title": self.title, "channel": self.channel,
                "platform": self.platform, "duration": self.duration, "upload_date": self.upload_date,
                "thumbnail": self.thumbnail, "picked_because": self.picked_because}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _sim(a: str, b: str) -> float:
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 0.95
    return difflib.SequenceMatcher(None, a, b).ratio()


def _platform_of(url: str) -> str:
    return "twitch" if "twitch.tv" in url else "youtube"


def _full(url: str, because: str) -> Video:
    d = ytdl.info(url)
    if not d:
        raise UserFacingError("I couldn't read that video.")
    plat = "twitch" if "twitch" in (d.get("extractor_key") or "").lower() else _platform_of(d.get("webpage_url") or url)
    v = Video(
        url=d.get("webpage_url") or url, id=str(d.get("id")), title=d.get("title") or "Untitled",
        channel=d.get("channel") or d.get("uploader") or d.get("uploader_id") or "", platform=plat,
        duration=float(d.get("duration") or 0), upload_date=d.get("upload_date"), thumbnail=d.get("thumbnail"),
        is_live=bool(d.get("is_live")) or d.get("live_status") in ("is_live", "is_upcoming"),
        picked_because=because, info=d,
    )
    return v


def _twitch_latest(creator: str, say) -> str | None:
    handle = re.sub(r"[^a-z0-9_]", "", creator.lower().replace(" ", ""))
    if len(handle) < 3:
        return None
    say(f"Looking for {creator}'s past broadcasts on Twitch")
    try:
        entries = ytdl.flat(f"https://www.twitch.tv/{handle}/videos?filter=archives&sort=time", limit=5)
    except (UnavailableError, BlockedError):
        return None
    except Exception as e:
        log.info("twitch listing failed: %s", e)
        return None
    for e in entries:
        if (e.get("duration") or 0) >= 120 and e.get("url"):
            return e["url"]
    return None


def _yt_api_search(q: str, latest: bool) -> list[dict]:
    if not config.YOUTUBE_API_KEY:
        return []
    try:
        r = httpx.get("https://www.googleapis.com/youtube/v3/search", params={
            "part": "snippet", "type": "video", "maxResults": 8, "q": q,
            "order": "date" if latest else "relevance", "key": config.YOUTUBE_API_KEY}, timeout=15)
        r.raise_for_status()
        out = []
        for it in r.json().get("items", []):
            vid = it["id"]["videoId"]
            sn = it["snippet"]
            if sn.get("liveBroadcastContent") in ("live", "upcoming"):
                continue
            out.append({"id": vid, "url": f"https://www.youtube.com/watch?v={vid}", "title": sn.get("title"),
                        "channel": sn.get("channelTitle"), "channel_id": sn.get("channelId"), "duration": None,
                        "view_count": None})
        return out
    except Exception as e:
        log.warning("YouTube Data API search failed: %s", e)
        return []


def _yt_search(q: str, n: int = 8) -> list[dict]:
    return ytdl.flat(f"ytsearch{n}:{q}", limit=n)


def _yt_channel_latest(creator: str, content: str, say) -> tuple[str, str] | None:
    say(f"Finding {creator}'s YouTube channel")
    results = _yt_search(creator, 8)
    best, best_s = None, 0.0
    for e in results:
        s = _sim(creator, e.get("channel") or e.get("uploader") or "")
        if s > best_s:
            best, best_s = e, s
    if not best or best_s < 0.6:
        return None
    ch_url = best.get("channel_url") or (f"https://www.youtube.com/channel/{best['channel_id']}" if best.get("channel_id") else None)
    if not ch_url:
        return None
    tabs = ["/streams", "/videos"] if content == "stream" else ["/videos", "/streams"]
    for tab in tabs:
        try:
            entries = ytdl.flat(ch_url.rstrip("/") + tab, limit=8)
        except Exception:
            continue
        for e in entries:
            if e.get("live_status") in ("is_live", "is_upcoming"):
                continue
            dur = e.get("duration") or 0
            if dur and dur < 61:      # skip Shorts
                continue
            vid_url = e.get("url") or (f"https://www.youtube.com/watch?v={e['id']}" if e.get("id") else None)
            if vid_url:
                return vid_url, best.get("channel") or creator
    return None


def _rank(entries: list[dict], req: ClipRequest) -> dict | None:
    qtok = set(_norm(t) for t in req.search_query.split() if len(t) > 2)
    best, best_s = None, -1e9
    for e in entries:
        dur = e.get("duration") or 0
        if e.get("live_status") in ("is_live", "is_upcoming"):
            continue
        if dur and (dur < 45 or dur > config.MAX_SOURCE_SECONDS):
            continue
        title = e.get("title") or ""
        ttok = set(_norm(t) for t in title.split())
        s = len(qtok & ttok) * 1.5
        if req.creator:
            s += 4 * _sim(req.creator, e.get("channel") or e.get("uploader") or "")
        s += 0.3 * math.log10((e.get("view_count") or 0) + 10)
        if req.content == "stream" and re.search(r"stream|live|vod", title, re.I):
            s += 1
        if s > best_s:
            best, best_s = e, s
    return best


def resolve(req: ClipRequest, say) -> Video:
    """Find the single best source video. `say` posts a plain-language progress line."""
    if req.url:
        say("Opening the link you gave")
        return _full(req.url, "you pasted this link")

    want_twitch = req.platform == "twitch" or (req.platform == "any" and req.content == "stream")
    if req.creator and want_twitch:
        url = _twitch_latest(req.creator, say)
        if url:
            return _full(url, f"newest Twitch broadcast from {req.creator}")
        if req.platform == "twitch":
            say("Couldn't find that channel's Twitch VODs, trying YouTube instead")

    if req.creator and (req.latest or req.content in ("stream", "video")):
        try:
            hit = _yt_channel_latest(req.creator, req.content, say)
        except BlockedError:
            raise
        except Exception as e:
            log.info("channel lookup failed: %s", e)
            hit = None
        if hit:
            url, ch = hit
            kind = "stream" if req.content == "stream" else "upload"
            return _full(url, f"newest {kind} on {ch}'s YouTube channel")

    say(f"Searching YouTube for “{req.search_query}”")
    entries = _yt_api_search(req.search_query, req.latest) or _yt_search(req.search_query, 8)
    pick = _rank(entries, req)
    if not pick:
        raise UserFacingError("I couldn't find a matching video. Try naming the creator or pasting a link.")
    url = pick.get("url") or f"https://www.youtube.com/watch?v={pick['id']}"
    if not url.startswith("http"):
        url = f"https://www.youtube.com/watch?v={pick['id']}"
    return _full(url, "best match in YouTube search")
