"""The whole type-to-clip job: understand -> find video -> find moments -> download parts -> edit."""
import logging
import os
import shutil
import time
from pathlib import Path

from . import config, editor, moments, parser, search, ytdl
from .errors import BlockedError, UserFacingError
from .transcribe import loudness, transcribe

log = logging.getLogger("clipfarmer.pipeline")
_fmt = moments._fmt


FILLER = {"um", "uh", "erm", "ah", "like", "so", "and", "but", "well", "okay", "ok"}


def _snap(segs: list[dict], ds: float, de: float, limit: float) -> tuple[float, float]:
    """Move clip edges to word/sentence boundaries with a short breath of padding."""
    lo, hi = config.CLIP_MIN_SECONDS, config.CLIP_MAX_SECONDS
    words = [w for s in segs for w in (s.get("words") or []) if w.get("word")]
    if words:
        inside = [w for w in words if w["end"] > ds and w["start"] < de]
        if inside:
            cs, ce = inside[0]["start"], inside[-1]["end"]
        else:
            cs, ce = ds, de
        # skip a filler opening when the clip stays long enough
        idx = next((i for i, w in enumerate(words) if w["end"] > cs), 0)
        while idx < len(words) - 1 and words[idx]["word"].lower().strip(".,!?") in FILLER:
            if words[-1]["end"] - words[idx + 1]["start"] >= lo:
                idx += 1
                cs = words[idx]["start"]
            else:
                break
        prev = next((w for w in reversed(words) if w["end"] <= cs), None)
        nxt = next((w for w in words if w["start"] >= ce), None)
        cs = max(0.0, cs - 0.15)
        if prev:
            cs = max(cs, prev["end"] + 0.05)
        ce = min(limit, ce + 0.35)
        if nxt:
            ce = min(ce, nxt["start"] - 0.05)
    else:
        starts = [s["start"] for s in segs if abs(s["start"] - ds) <= 4]
        cs = min(starts, key=lambda t: abs(t - ds)) if starts else ds
        ends = [s["end"] for s in segs if lo <= s["end"] - cs <= hi and abs(s["end"] - de) <= 6]
        ce = min(ends, key=lambda t: abs(t - de)) if ends else min(de, cs + hi)
        cs = max(0.0, cs - 0.15)
        ce = min(limit, ce + 0.35)
    if ce - cs < lo:
        ce = min(limit, cs + lo)
    if ce - cs > hi:
        ce = cs + hi
    return cs, ce


def _clip_scores(text: str, duration: float, loud_peak: float = 0.0) -> dict:
    words = [w for w in text.split() if w]
    first = (words[0].lower().strip(".,!?") if words else "")
    hook = 48 + (12 if first and first not in FILLER else 0) + (10 if any(k in text.lower() for k in ("why", "never", "secret", "?")) else 0)
    pacing = 46 + min(24, (len(words) / max(duration, 1)) * 8)
    value = 44 + min(20, len(words) // 3) + (8 if text.strip().endswith((".", "!", "?")) else 0)
    share = 42 + min(28, max(0.0, loud_peak) * 8)
    scores = {k: int(max(1, min(99, v))) for k, v in {"hook": hook, "pacing": pacing, "value": value, "share": share}.items()}
    scores["overall"] = int(scores["hook"] * 0.3 + scores["pacing"] * 0.2 + scores["value"] * 0.25 + scores["share"] * 0.25)
    return scores


def run(job) -> None:
    say = job.step
    req = parser.parse_request(job.prompt, job.count_requested, job.style, job.layout)
    job.request = req.public()
    say(f"Got it: {req.describe()}", 5)
    job.check()

    video = search.resolve(req, lambda t: say(t, None))
    job.video = video.public()
    if video.is_live:
        raise UserFacingError("That stream is live right now. Try again after it ends and the VOD is up.", "live")
    if video.duration and video.duration > config.MAX_SOURCE_SECONDS:
        raise UserFacingError(f"That video is longer than {config.MAX_SOURCE_SECONDS // 3600} hours, which is too long for me.", "too_long")
    plat = "Twitch" if video.platform == "twitch" else "YouTube"
    say(f"Picked “{video.title}” by {video.channel or 'unknown'} ({_fmt(video.duration)}) on {plat}: {video.picked_because}", 15)
    job.check()

    work = config.WORK_DIR / job.id
    work.mkdir(parents=True, exist_ok=True)
    n = req.count
    dur = video.duration or 0
    picks: list[dict] = []
    try:
        heat = video.info.get("heatmap")
        if heat:
            say("Using YouTube's “most replayed” graph to find the best parts", 22)
            cands = moments.from_heatmap(heat, dur, max(n * 2, n + 2))
            segs = moments.fetch_captions(video.info) if moments.llm.available() else None
            if segs:
                for c in cands:
                    c["text"] = " ".join(s["text"] for s in segs if c["start"] <= s["start"] < c["end"])
            picks, _ = moments.llm_choose(cands, n, req.mood, video.title) if segs else (cands[:n], None)
        else:
            segs, loud = None, None
            if video.platform == "youtube":
                segs = moments.fetch_captions(video.info)
                if segs:
                    say("Reading the video's captions to find the best moments", 22)
            if not segs and dur and dur <= config.FULL_AUDIO_MAX_SECONDS:
                say("Listening to the whole video (audio only, to stay fast)", 20)
                audio = ytdl.download_audio(video.url, work / "full", video.platform)
                job.check()
                say("Transcribing what's said", 28)
                segs, _ = transcribe(audio, words=False)
                loud = loudness(audio)
            elif not segs:
                k = min(config.MAX_SAMPLE_WINDOWS, max(4, n * 2 + 2))
                say(f"Long video, so I'm listening to {k} parts of it to find the loudest, funniest bits", 20)
                segs, loud = [], []
                span0, span1 = dur * 0.05, dur * 0.95 - config.SAMPLE_WINDOW_SECONDS
                for i in range(k):
                    job.check()
                    s0 = span0 + (span1 - span0) * i / max(k - 1, 1)
                    a = ytdl.download_section(video.url, s0, s0 + config.SAMPLE_WINDOW_SECONDS, work / f"sample{i}",
                                              video.platform, audio_only=True, info=video.info)
                    sg, _ = transcribe(a, words=False, offset=s0)
                    segs += sg
                    loud += loudness(a, offset=s0)
                    say(f"Listened to part {i + 1} of {k}", 20 + int(15 * (i + 1) / k))
            job.check()
            cands = moments.from_segments(segs or [], req.mood, max(n * 3, 6), loud=loud, duration=dur)
            if not cands:
                cands = moments.fallback_even(dur, n)
            picks, _ = moments.llm_choose(cands, n, req.mood, video.title)
        picks = sorted(picks[:n], key=lambda p: p["start"])
        if not picks:
            raise UserFacingError("I couldn't find any good moments in that video.")
        job.moments = [{"start": round(p["start"], 2), "end": round(p["end"], 2), "why": p.get("why", "")} for p in picks]
        say(f"Found {len(picks)} moment(s): " + ", ".join(f"{_fmt(p['start'])}–{_fmt(p['end'])}" for p in picks), 40)

        budget = config.MAX_VIDEO_DOWNLOAD_SECONDS
        for k, p in enumerate(picks):
            job.check()
            base_pct = 40 + int(55 * k / len(picks))
            s0 = max(0.0, p["start"] - config.SECTION_PADDING_SECONDS)
            s1 = min(dur or p["end"] + 10, p["end"] + config.SECTION_PADDING_SECONDS)
            if s1 - s0 > budget:
                say("Hit the download limit for one request, stopping here", None)
                break
            budget -= s1 - s0
            say(f"Downloading moment {k + 1} of {len(picks)} ({_fmt(p['start'])}–{_fmt(p['end'])}), only that part", base_pct)
            t0 = time.time()
            sec = ytdl.download_section(video.url, s0, s1, work / f"sec{k}", video.platform, info=video.info)
            log.info("section %s downloaded in %.1fs", k, time.time() - t0)
            job.check()
            say(f"Editing clip {k + 1} of {len(picks)}: captions and vertical layout", base_pct + int(25 / len(picks)))
            real_len = editor.probe(sec).get("duration", s1 - s0)
            segs_w, _ = transcribe(sec, words=True)
            cs, ce = _snap(segs_w, p["start"] - s0, p["end"] - s0, real_len)
            words = [{"start": w["start"] - cs, "end": w["end"] - cs, "word": w["word"]}
                     for s in segs_w for w in s["words"] if cs <= w["start"] < ce]
            layout = {"mode": job.layout} if job.layout in ("fit",) else editor.detect_layout(sec)
            if job.layout == "fill" and layout["mode"] != "fill":
                layout = {"mode": "fill", "cx": 0.5, "why": "you asked for fill"}
            if job.layout == "split" and layout["mode"] != "split":
                layout = {"mode": "fit", "why": "no facecam found, used fit"}
            ass = editor.build_ass(words, req.style, layout["mode"], p.get("hook"), ce - cs)
            out = config.CLIPS_DIR / f"{job.id}_{k + 1}.mp4"
            cwork = work / f"edit{k}"
            cwork.mkdir(exist_ok=True)
            info = editor.render(sec, out, cs, ce, layout, ass, cwork)
            src_start = s0 + cs
            caption_text = " ".join(w["word"] for w in words)
            job.add_clip({
                "index": k + 1, "file": out.name, "thumbnail_file": info["thumbnail"],
                "title": p.get("hook") or f"{video.channel or 'Clip'} – {_fmt(src_start)}",
                "hook": p.get("hook"),
                "source_start": round(src_start, 2), "source_end": round(s0 + ce, 2),
                "source_link": video.url + (("&" if "?" in video.url else "?") + f"t={int(src_start)}" if video.platform == "youtube" else ""),
                "duration": info["duration"], "size_bytes": info["size_bytes"],
                "width": config.OUTPUT_W, "height": config.OUTPUT_H,
                "layout": layout["mode"], "layout_why": layout.get("why"),
                "why": p.get("why"), "transcript": caption_text[:600],
                "scores": _clip_scores(caption_text, ce - cs, 1.6 if p.get("loud") else 0.4),
            })
        say(f"Done: {len(job.clips)} clip(s) ready", 100)
    except BlockedError as e:
        e.video = video
        e.moments = [{"start": round(p["start"], 2), "end": round(p["end"], 2)} for p in picks]
        raise
    finally:
        if not os.environ.get("CF_KEEP_WORK"):
            shutil.rmtree(work, ignore_errors=True)
