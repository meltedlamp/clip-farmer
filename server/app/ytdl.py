"""Thin wrapper around yt-dlp's Python API: metadata, flat listings, audio and section downloads."""
import logging
import os
import re
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin

import httpx
from pathlib import Path

import yt_dlp
from yt_dlp.utils import DownloadError, download_range_func

from . import config
from .errors import ClipFarmerError, classify_ytdlp_error

log = logging.getLogger("clipfarmer.ytdl")


class _QuietLogger:
    def __init__(self):
        self.errors: list[str] = []

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        log.debug("yt-dlp warning: %s", msg)

    def error(self, msg):
        self.errors.append(str(msg))


def _opts(**extra) -> dict:
    o = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "socket_timeout": config.SOCKET_TIMEOUT,
        "retries": 2,
        "fragment_retries": 3,
        "extractor_retries": 1,
        "js_runtimes": {"deno": {}, "node": {}},
        "logger": _QuietLogger(),
        "overwrites": True,
        "cachedir": str(config.DATA_DIR / "ytdlp-cache"),
    }
    o.update(extra)
    return o


def _run(opts: dict, url: str, download: bool):
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=download)
            return y.sanitize_info(info) if info else None
    except DownloadError as e:
        raise classify_ytdlp_error(str(e)) from None
    except ClipFarmerError:
        raise
    except Exception as e:  # extractor crash etc.
        raise classify_ytdlp_error(f"{type(e).__name__}: {e}") from None


def info(url: str) -> dict:
    return _run(_opts(skip_download=True), url, False)


def flat(url: str, limit: int = 8) -> list[dict]:
    data = _run(_opts(extract_flat="in_playlist", playlistend=limit, noplaylist=False, skip_download=True), url, False)
    return list((data or {}).get("entries") or [])[:limit]


def _video_format(platform: str) -> str:
    h = config.SOURCE_MAX_HEIGHT
    if platform == "twitch":
        return f"best[height<={h}]/best"
    return (f"bv*[height<={h}][vcodec^=avc1]+ba[ext=m4a]/bv*[height<={h}]+ba/"
            f"b[height<={h}]/b")


def _audio_format(platform: str) -> str:
    if platform == "twitch":
        return "audio_only/worst"
    return "ba[ext=m4a]/ba/worst"


def _find_output(base: Path) -> Path:
    files = [p for p in base.parent.glob(base.name + ".*") if not p.name.endswith((".part", ".ytdl", ".json", ".ts", "_raw.mp4"))]
    files = [p for p in files if p.stat().st_size > 1024]
    if not files:
        raise ClipFarmerError("The download came back empty.", "download_error")
    return max(files, key=lambda p: p.stat().st_size)


def _maybe_simulate_block():
    """CF_SIMULATE_BLOCK=1 makes every download fail like a YouTube bot check (for testing the web fallback UI)."""
    if os.environ.get("CF_SIMULATE_BLOCK") == "1":
        raise classify_ytdlp_error("ERROR: [youtube] xyz: Sign in to confirm you're not a bot. (simulated)")


def _kill_tree(p: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            os.killpg(p.pid, signal.SIGKILL)
    except Exception:
        p.kill()


def _cli(args: list[str], timeout: int) -> None:
    """Run the yt-dlp CLI in its own process group so a stuck download can be killed."""
    cmd = [sys.executable, "-m", "yt_dlp", "--no-progress", "--no-warnings", "--no-playlist", "--force-overwrites",
           "--socket-timeout", str(config.SOCKET_TIMEOUT), "--retries", "2", "--fragment-retries", "3",
           "--js-runtimes", "deno", "--js-runtimes", "node",
           "--cache-dir", str(config.DATA_DIR / "ytdlp-cache")] + args
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         encoding="utf-8", errors="replace", **kw)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(p)
        p.communicate()
        raise ClipFarmerError("The download got stuck, so I stopped it.", "download_timeout")
    if p.returncode != 0:
        raise classify_ytdlp_error((err or out or "")[-2000:])


def _hls_section(info: dict, start: float, end: float, out_base: Path, audio_only: bool, timeout: int) -> Path:
    """Twitch VODs: fetch only the HLS segments that cover [start, end] (ffmpeg seeking in HLS can hang)."""
    fmts = [f for f in info.get("formats") or [] if str(f.get("protocol", "")).startswith("m3u8") and f.get("url")]
    if audio_only:
        cand = [f for f in fmts if f.get("vcodec") == "none"] or sorted(fmts, key=lambda f: f.get("tbr") or 1e9)[:1]
    else:
        cand = [f for f in fmts if f.get("vcodec") != "none" and (f.get("height") or 0) <= config.SOURCE_MAX_HEIGHT]
        cand = sorted(cand, key=lambda f: ((f.get("height") or 0), (f.get("tbr") or 0)), reverse=True)[:1]
    if not cand:
        raise ClipFarmerError("No downloadable stream format found.", "download_error")
    f = cand[0]
    headers = f.get("http_headers") or {}
    with httpx.Client(headers=headers, timeout=config.SOCKET_TIMEOUT, follow_redirects=True) as c:
        r = c.get(f["url"])
        if r.status_code in (401, 403, 429):
            raise classify_ytdlp_error(f"HTTP Error {r.status_code}")
        r.raise_for_status()
        segs, t, dur, init = [], 0.0, None, None
        for line in r.text.splitlines():
            line = line.strip()
            if line.startswith("#EXT-X-MAP:"):
                m = re.search(r'URI="([^"]+)"', line)
                init = urljoin(f["url"], m.group(1)) if m else None
            elif line.startswith("#EXTINF:"):
                dur = float(line[8:].split(",")[0])
            elif line and not line.startswith("#") and dur is not None:
                segs.append((t, dur, urljoin(f["url"], line), init))
                t += dur
                dur = None
        need = [x for x in segs if x[0] + x[1] > start and x[0] < end]
        if not need:
            raise ClipFarmerError("That part of the stream isn't available.", "download_error")

        def get(u):
            rr = c.get(u)
            if rr.status_code in (401, 403, 429):
                raise classify_ytdlp_error(f"HTTP Error {rr.status_code}")
            rr.raise_for_status()
            return rr.content

        with ThreadPoolExecutor(6) as ex:
            parts = list(ex.map(get, [x[2] for x in need], timeout=timeout))
        init_url = need[0][3]
        if init_url:                       # fragmented MP4 (newer Twitch VODs): needs its init segment first
            parts.insert(0, get(init_url))
    ts = out_base.with_name(out_base.name + ("_raw.mp4" if init_url else "_raw.ts"))
    with open(ts, "wb") as fh:
        for b in parts:
            fh.write(b)
    first = need[0][0]
    out = out_base.with_suffix(".m4a" if audio_only else ".mp4")
    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, start - first):.3f}", "-i", str(ts), "-t", f"{end - start:.3f}"]
    cmd += (["-vn", "-c:a", "copy"] if audio_only else ["-c", "copy"])
    if not init_url:
        cmd += ["-bsf:a", "aac_adtstoasc"]
    cmd += [str(out)]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    ts.unlink(missing_ok=True)
    if p.returncode != 0:
        raise ClipFarmerError("Couldn't cut the stream part: " + p.stderr[-200:], "download_error")
    return out


def download_section(url: str, start: float, end: float, out_base: Path, platform: str,
                     audio_only: bool = False, info: dict | None = None, timeout: int = 240) -> Path:
    _maybe_simulate_block()
    if platform == "twitch" and info and info.get("formats"):
        return _hls_section(info, start, end, out_base, audio_only, timeout)
    args = ["-f", _audio_format(platform) if audio_only else _video_format(platform),
            "-o", str(out_base) + ".%(ext)s", "--download-sections", f"*{max(0.0, start):.2f}-{end:.2f}"]
    if not audio_only:
        args += ["--merge-output-format", "mp4"]
    _cli(args + [url], timeout)
    return _find_output(out_base)


def download_audio(url: str, out_base: Path, platform: str, timeout: int = 300) -> Path:
    _maybe_simulate_block()
    _cli(["-f", _audio_format(platform), "-o", str(out_base) + ".%(ext)s", "--max-filesize", "200M", url], timeout)
    return _find_output(out_base)
