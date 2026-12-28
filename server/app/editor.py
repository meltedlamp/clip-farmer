"""Vertical 1080x1920 edit with ffmpeg: layout detection, ASS captions, size-capped encode."""
import logging
import math
import shutil
import re
import statistics
import subprocess
from pathlib import Path

from . import config

log = logging.getLogger("clipfarmer.editor")


# ---------------------------------------------------------------- layout
def detect_layout(video: Path) -> dict:
    """fill (one big face), split (small face in a corner = facecam), else fit (blurred background)."""
    try:
        return _detect_layout(video)
    except Exception as e:  # never fail a clip over layout detection
        log.warning("layout detection failed: %s", e)
        return {"mode": "fit", "why": "layout detection unavailable"}


def _detect_layout(video: Path) -> dict:
    try:
        import cv2
    except Exception:
        return {"mode": "fit", "why": "opencv missing"}
    cap = cv2.VideoCapture(str(video))
    W, H = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    if not W or not H:
        return {"mode": "fit", "why": "unknown size"}
    if H >= W * 1.2:
        return {"mode": "fit", "why": "already vertical"}
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    faces = []
    samples = 7
    for k in range(samples):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * (k + 1) / (samples + 1)))
        ok, frame = cap.read()
        if not ok:
            continue
        scale = 640 / W
        g = cv2.cvtColor(cv2.resize(frame, (640, int(H * scale))), cv2.COLOR_BGR2GRAY)
        det = cascade.detectMultiScale(g, scaleFactor=1.1, minNeighbors=6, minSize=(22, 22))
        if len(det):
            x, y, w, h = max(det, key=lambda d: d[2] * d[3])
            faces.append(((x + w / 2) / 640, (y + h / 2) / g.shape[0], w / 640, h / g.shape[0]))
    cap.release()
    if len(faces) < 4:
        return {"mode": "fit", "why": f"no steady face ({len(faces)}/{samples} frames)"}
    cx = statistics.median(f[0] for f in faces)
    cy = statistics.median(f[1] for f in faces)
    fw = statistics.median(f[2] for f in faces)
    fh = statistics.median(f[3] for f in faces)
    spread = max(statistics.pstdev([f[0] for f in faces]), statistics.pstdev([f[1] for f in faces]))
    if fw >= 0.12 and spread < 0.12:
        return {"mode": "fill", "cx": cx, "why": "one big face, cropped around it"}
    if spread < 0.04 and fw < 0.12 and (cx < 0.36 or cx > 0.64):
        # facecam: box around the face, aspect of the top panel (1080x640)
        cam_w = min(fw * 3.6, 0.45) * W
        cam_h = cam_w * 640 / 1080
        x0 = min(max(cx * W - cam_w / 2, 0), W - cam_w)
        y0 = min(max(cy * H + fh * H * 0.15 - cam_h / 2, 0), H - cam_h)
        return {"mode": "split", "cam": [int(x0), int(y0), int(cam_w), int(cam_h)],
                "why": "small steady face in a corner (facecam)"}
    return {"mode": "fit", "why": "face not steady enough for a crop"}


def _even(v: float) -> int:
    return int(v) // 2 * 2


def video_filter(layout: dict, W: int, H: int) -> str:
    OW, OH = config.OUTPUT_W, config.OUTPUT_H
    mode = layout.get("mode", "fit")
    if mode == "fill":
        cw = _even(min(W, H * OW / OH))
        x = int(min(max(layout.get("cx", 0.5) * W - cw / 2, 0), W - cw))
        return f"[0:v]crop={cw}:{_even(H)}:{x}:0,scale={OW}:{OH},setsar=1[vb]"
    if mode == "split":
        x, y, w, h = layout["cam"]
        top_h, bot_h = 640, OH - 640
        mw = _even(min(W, H * OW / bot_h))
        mx = (W - mw) // 2
        return (f"[0:v]split[a][b];"
                f"[a]crop={_even(w)}:{_even(h)}:{x}:{y},scale={OW}:{top_h}:force_original_aspect_ratio=increase,crop={OW}:{top_h}[top];"
                f"[b]crop={mw}:{_even(H)}:{mx}:0,scale={OW}:{bot_h}:force_original_aspect_ratio=increase,crop={OW}:{bot_h}[bot];"
                f"[top][bot]vstack,setsar=1[vb]")
    # fit: sharp video centred over a blurred, darkened copy
    return (f"[0:v]split[a][b];"
            f"[a]scale={OW // 4}:{OH // 4}:force_original_aspect_ratio=increase,crop={OW // 4}:{OH // 4},"
            f"boxblur=10:2,eq=brightness=-0.12,scale={OW}:{OH}[bg];"
            f"[b]scale={OW}:{OH}:force_original_aspect_ratio=decrease[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[vb]")


# ---------------------------------------------------------------- captions
def _ts(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _esc(s: str) -> str:
    return s.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def _groups(words: list[dict]) -> list[list[dict]]:
    out, cur = [], []
    for w in words:
        if cur and (len(cur) >= 3 or len(" ".join(x["word"] for x in cur + [w])) > 18
                    or w["start"] - cur[-1]["end"] > 0.6 or re.search(r"[.!?]$", cur[-1]["word"])):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    return out


PRESETS = {
    "bold": {"font": "Anton", "size": 96, "active": "&H0000E6FF&", "upper": True, "words": 3},
    "hype": {"font": "Anton", "size": 100, "active": "&H0000E6FF&", "upper": True, "words": 3},
    "hormozi": {"font": "Anton", "size": 92, "active": "&H0066FF00&", "upper": True, "words": 3},
    "neon": {"font": "Montserrat", "size": 72, "active": "&H00D84FFF&", "upper": True, "words": 3},
    "clean": {"font": "Montserrat", "size": 64, "active": "&H00FFFFFF&", "upper": False, "words": 4},
}


def build_ass(words: list[dict], style: str, layout_mode: str, hook: str | None, duration: float) -> str:
    # Shared safe box on 1080x1920: top 288, bottom 672, left 120, right 192.
    margin_v = 640 if layout_mode == "split" else 652
    preset = PRESETS.get(style, PRESETS["bold"])
    head = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Bold,{preset['font']},{preset['size']},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,7,3,2,120,192,{margin_v},1\n"
        f"Style: Clean,Montserrat,64,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,2,120,192,{margin_v},1\n"
        "Style: Hook,Montserrat,58,&H00FFFFFF,&H00FFFFFF,&H28000000,&H00000000,-1,0,0,0,100,100,0,0,3,16,0,8,120,192,300,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    ev = []
    if hook and layout_mode != "split":
        ev.append(f"Dialogue: 1,{_ts(0)},{_ts(min(duration, 4.0))},Hook,,0,0,0,,{{\\fad(150,250)}}{_esc(hook)}")
    if style != "none" and words:
        groups = _groups(words)
        for gi, g in enumerate(groups):
            g_end = g[-1]["end"]
            if gi + 1 < len(groups) and groups[gi + 1][0]["start"] - g_end < 0.35:
                g_end = groups[gi + 1][0]["start"]
            g_end = min(g_end, duration)
            if style == "clean":
                txt = _esc(" ".join(w["word"] for w in g))
                ev.append(f"Dialogue: 0,{_ts(g[0]['start'])},{_ts(g_end)},Clean,,0,0,0,,{txt}")
                continue
            for wi, w in enumerate(g):
                st = w["start"]
                en = g[wi + 1]["start"] if wi + 1 < len(g) else g_end
                if en <= st:
                    continue
                parts = []
                for k, x in enumerate(g):
                    raw = _esc(x["word"])
                    t = raw.upper() if preset["upper"] else raw
                    parts.append("{\\c" + preset["active"] + "}" + t + "{\\c&HFFFFFF&}" if k == wi else t)
                ev.append(f"Dialogue: 0,{_ts(st)},{_ts(en)},Bold,,0,0,0,,{' '.join(parts)}")
    return head + "\n".join(ev) + "\n"


# ---------------------------------------------------------------- render
def probe(path: Path) -> dict:
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration", "-of", "default=nw=1", str(path)],
                       capture_output=True, text=True, timeout=60)
    d = {}
    for line in p.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            try:
                d[k] = float(v)
            except ValueError:
                pass
    return d


def render(src: Path, out: Path, start: float, end: float, layout: dict, ass_text: str, workdir: Path) -> dict:
    meta = probe(src)
    W, H = int(meta.get("width", 1280)), int(meta.get("height", 720))
    dur = max(1.0, end - start)
    (workdir / "subs.ass").write_text(ass_text, encoding="utf-8")
    vf = video_filter(layout, W, H)
    # fonts copied next to the job files so the filter graph only needs a relative path (no drive-letter escaping)
    shutil.copytree(config.FONTS_DIR, workdir / "fonts", dirs_exist_ok=True)
    fonts = "fonts"
    chain = f"{vf};[vb]ass=subs.ass:fontsdir={fonts}"
    if config.WATERMARK_TEXT:
        wm = config.WATERMARK_TEXT.replace(":", "\\:").replace("'", "")
        chain += f",drawtext=text='{wm}':fontfile={fonts}/Montserrat-VariableFont_wght.ttf:fontsize=40:fontcolor=white@0.35:x=w-tw-40:y=60"
    chain += "[v]"
    total_kbps = config.OUTPUT_MAX_BYTES * 8 / 1000 / dur * 0.9
    attempt = 0
    factor = 1.0
    while True:
        vk = int(max(700, min(5500, (total_kbps - 140) * factor)))
        cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{dur:.3f}",
               "-filter_complex", chain, "-map", "[v]", "-map", "0:a?",
               "-c:v", "libx264", "-preset", "veryfast", "-profile:v", "high", "-pix_fmt", "yuv420p",
               "-r", str(config.OUTPUT_FPS), "-b:v", f"{vk}k", "-maxrate", f"{int(vk * 1.3)}k", "-bufsize", f"{vk * 2}k",
               "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
               "-movflags", "+faststart", str(out)]
        p = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True, timeout=config.FFMPEG_TIMEOUT_SECONDS)
        if p.returncode != 0:
            raise RuntimeError("ffmpeg failed: " + p.stderr[-600:])
        size = out.stat().st_size
        if size <= config.OUTPUT_MAX_BYTES or attempt >= 2:
            break
        attempt += 1
        factor *= 0.7 * config.OUTPUT_MAX_BYTES / size
    thumb = out.with_suffix(".jpg")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{min(1.5, dur / 2):.2f}", "-i", str(out), "-frames:v", "1",
                    "-vf", "scale=360:-2", "-q:v", "4", str(thumb)], capture_output=True, timeout=60)
    return {"size_bytes": out.stat().st_size, "duration": round(dur, 2), "video_kbps": vk,
            "thumbnail": thumb.name if thumb.exists() else None}
