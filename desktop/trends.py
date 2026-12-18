"""Highest-viewed clips right now, and the stream each one was cut from.

Public Twitch clip pages only (yt-dlp). No AI call and no credits.
data/trending_board.json keeps the latest board plus a short history, so Clip Farmer
can answer "what's trending" and "one prescription" from the last check when the
network is quiet.
"""
import json
import re
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
BOARD = HERE / "data" / "trending_board.json"
MAX_AGE_S = 6 * 3600
# Streamers Clip Farmer already knows how to edit. One clips page each, then sort by views.
WATCH = (
    ("Kai Cenat", "kaicenat"),
    ("IShowSpeed", "ishowspeed"),
    ("xQc", "xqc"),
    ("NickEh30", "nickeh30"),
    ("CaseOh", "caseoh_"),
    ("Jynxzi", "jynxzi"),
    ("HasanAbi", "hasanabi"),
    ("PlaqueBoyMax", "plaqueboymax"),
    ("ExtraEmily", "extraemily"),
    ("Ironmouse", "ironmouse"),
    ("Shroud", "shroud"),
    ("Tyler1", "loltyler1"),
)


def _now():
    return datetime.now().isoformat(timespec="seconds")


def load():
    try:
        return json.loads(BOARD.read_text(encoding="utf-8"))
    except Exception:
        return {"checked": None, "clips": [], "history": []}


def save(board):
    BOARD.parent.mkdir(parents=True, exist_ok=True)
    tmp = BOARD.with_suffix(".tmp")
    tmp.write_text(json.dumps(board, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(BOARD)
    return board


def source_from_meta(meta, login="", vods=()):
    """The main stream a clip was cut from, if the page or the VOD list says so."""
    meta = meta or {}
    blob = json.dumps(meta, default=str)
    offset = None
    for key in ("start_time", "section_start", "video_offset", "offset"):
        if isinstance(meta.get(key), (int, float)) and meta.get(key) >= 0:
            offset = int(meta[key])
            break
    found = re.search(r"twitch\.tv/videos/(\d+)", blob)
    if found:
        url = f"https://www.twitch.tv/videos/{found.group(1)}"
        if offset:
            url += f"?t={offset}s"
        title = meta.get("vod_title") or meta.get("track") or "the stream this clip was cut from"
        return {"source_url": url, "source_kind": "vod", "source_title": title}
    stamp = meta.get("timestamp")
    if isinstance(stamp, (int, float)) and vods:
        for vod in vods:
            start = vod.get("timestamp") or 0
            dur = vod.get("duration") or 0
            if start and dur and start <= stamp <= start + dur and vod.get("url"):
                url = vod["url"]
                if offset:
                    url += ("&" if "?" in url else "?") + f"t={offset}s"
                return {"source_url": url, "source_kind": "vod", "source_title": vod.get("title") or "past broadcast"}
    if login:
        return {"source_url": f"https://www.twitch.tv/{login}/videos", "source_kind": "channel_vods",
                "source_title": f"{login}'s past broadcasts"}
    return {"source_url": None, "source_kind": "unknown", "source_title": ""}


def rank(rows, limit=8):
    best = {}
    for row in rows:
        url = row.get("url")
        views = int(row.get("views") or 0)
        if not url or views <= 0:
            continue
        prev = best.get(url)
        if prev is None or views > int(prev.get("views") or 0):
            best[url] = row
    ordered = sorted(best.values(), key=lambda r: -int(r.get("views") or 0))
    return ordered[:limit]


def _clip_row(name, login, entry):
    slug = entry.get("id") or ""
    return {
        "streamer": name,
        "login": login,
        "title": entry.get("title") or "Untitled clip",
        "views": int(entry.get("view_count") or entry.get("views") or 0),
        "seconds": int(float(entry.get("duration") or 0)),
        "url": entry.get("url") or (f"https://clips.twitch.tv/{slug}" if slug else ""),
        "id": str(slug),
        "timestamp": entry.get("timestamp"),
        "source_url": None,
        "source_kind": None,
        "source_title": None,
    }


def pull(say=print, lister=None, detailer=None, vods_for=None, watch=WATCH):
    """Refresh the board. lister(login) and detailer(url) are injectable so tests stay offline."""
    if lister is None or detailer is None:
        import worker
        def lister(login):
            return worker._flat(f"https://www.twitch.tv/{login}/clips?filter=clips&range=24hr", 8)
        def detailer(url):
            return worker.ytdlp_json(url, timeout=60)
        def vods_for(login):
            return worker._flat(f"https://www.twitch.tv/{login}/videos?filter=archives&sort=time", 6)
    say = say or (lambda *a, **k: None)
    rows = []
    for name, login in watch:
        say(f"   trending clips: {name}")
        try:
            entries = lister(login) or []
        except Exception as ex:
            say(f"   skipped {name}: {ex}")
            continue
        for entry in entries:
            row = _clip_row(name, login, entry)
            if row["url"] and row["views"] and row["seconds"] >= 8:
                rows.append(row)
    top = rank(rows)
    if top:
        try:
            meta = detailer(top[0]["url"]) or {}
        except Exception:
            meta = {}
        vods = []
        if vods_for and not re.search(r"twitch\.tv/videos/\d+", json.dumps(meta, default=str)):
            try:
                vods = vods_for(top[0]["login"]) or []
            except Exception:
                vods = []
        top[0].update(source_from_meta(meta, top[0]["login"], vods))
    board = load()
    history = list(board.get("history") or [])
    if top:
        history.append({"at": _now(), "streamer": top[0]["streamer"], "title": top[0]["title"],
                        "views": top[0]["views"], "url": top[0]["url"], "source_url": top[0].get("source_url")})
    board.update({"checked": _now(), "clips": top, "history": history[-30:]})
    return save(board)


def _age_s(board):
    try:
        return (datetime.now() - datetime.fromisoformat(board.get("checked"))).total_seconds()
    except Exception:
        return 1e12


def ensure(refresh=True, say=print, max_age_s=MAX_AGE_S):
    board = load()
    if refresh and (not board.get("clips") or _age_s(board) > max_age_s):
        try:
            return pull(say=say)
        except Exception as ex:
            say(f"   could not refresh trends: {ex}")
            board["error"] = str(ex)[:200]
    return board


def _craft_line(name):
    try:
        import craft
        import knowledge
        card = craft.for_entry(knowledge.lookup(name, live=False))
        if card:
            return card["clip"]
    except Exception:
        return ""
    return ""


def list_text(board):
    clips = board.get("clips") or []
    if not clips:
        return "I don't have a trending board yet. Ask again and I'll check the highest-viewed clips from the last day."
    lines = [f"Highest-viewed clips I'm tracking (checked {board.get('checked') or 'just now'}):"]
    for i, clip in enumerate(clips, 1):
        src = clip.get("source_url")
        tail = f" Main stream: {src}" if src else ""
        lines.append(f"{i}. **{clip['title']}** — {clip['streamer']}, {int(clip['views']):,} views.{tail}")
    lines.append(f"I've kept {len(board.get('history') or [])} earlier checks, so this isn't only today's list.")
    return "\n".join(lines)


def prescription_text(board):
    clips = board.get("clips") or []
    if not clips:
        return ("I can't write a prescription yet: I haven't been able to read today's highest-viewed clips. "
                "Ask again in a minute, or name a streamer and I'll clip from their channel.")
    top = clips[0]
    views = int(top.get("views") or 0)
    src = top.get("source_url") or "their channel's past broadcasts"
    kind = "the VOD this clip was cut from" if top.get("source_kind") == "vod" else "their past broadcasts, which is the main source"
    how = _craft_line(top.get("streamer"))
    text = (f"**Prescription:** make one Short from **{top['title']}** "
            f"({views:,} views, {top['streamer']}).\n\n"
            f"That clip comes from {kind}: {src}\n\n"
            f"Clip page: {top.get('url')}")
    if how:
        text += f"\n\nHow I'd cut {top['streamer']}: {how}"
    text += "\n\nNothing is downloaded until you say to make it. I only picked the current highest-viewed clip I'm tracking."
    return text
