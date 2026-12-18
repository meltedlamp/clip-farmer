r"""Clip Farmer v2 editing toolkit.

Every edit is a safe, whitelisted ffmpeg/Python function: op(src, dst, **json_args) -> dict.
No shell, no arbitrary file paths from the AI: assets are looked up by NAME in assets\ (meme library,
fonts, the user's own SFX folder). Timeline ops (cuts, speed, freeze, replay, reverse, inserts) return a
TimeMap so captions/word timings can follow the edit.

Rules baked in: no music is ever added except a file the user put in their own assets\music folder,
nothing removes watermarks, only self-made / CC0 / user-provided assets are used.
"""
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
FONTS = ASSETS / "fonts"
MEMES = ASSETS / "memes"
W, H = 1080, 1920
FPS = 30
VENC = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "17", "-pix_fmt", "yuv420p", "-r", str(FPS)]
AENC = ["-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2"]
FFMPEG = None
FFPROBE = None


class EditError(Exception):
    pass


# ------------------------------------------------------------------ ffmpeg plumbing
def find_ffmpeg():
    global FFMPEG, FFPROBE
    if FFMPEG:
        return FFMPEG
    local_ff = os.path.join(os.environ["LOCALAPPDATA"], "ffmpeg", "bin", "ffmpeg.exe") if os.environ.get("LOCALAPPDATA") else None
    cands = [os.environ.get("CLIPFARMER_FFMPEG"), shutil.which("ffmpeg"), local_ff]
    for c in cands:
        if c and Path(c).exists():
            FFMPEG = str(c)
            break
    if not FFMPEG:
        raise EditError("ffmpeg not found (run setup.bat)")
    p = Path(FFMPEG)
    fp = p.with_name("ffprobe" + p.suffix)
    FFPROBE = str(fp) if fp.exists() else (shutil.which("ffprobe") or "ffprobe")
    return FFMPEG


def ff(args, cwd=None, timeout=1800):
    cmd = [find_ffmpeg(), "-y", "-hide_banner", "-v", "error"] + [str(a) for a in args]
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise EditError("ffmpeg failed: " + (r.stderr or "")[-600:])
    return r


def probe(path):
    find_ffmpeg()
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries",
                        "stream=codec_type,width,height,r_frame_rate:format=duration,size", "-of", "json", str(path)],
                       capture_output=True, text=True, timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        d = json.loads(r.stdout)
    except Exception:
        raise EditError(f"cannot read video {Path(path).name}")
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not v:
        raise EditError("no video stream")
    try:
        n, dd = v.get("r_frame_rate", "30/1").split("/")
        fps = float(n) / float(dd or 1)
    except Exception:
        fps = 30.0
    return {"w": int(v["width"]), "h": int(v["height"]), "dur": float(d["format"].get("duration") or 0),
            "fps": fps, "audio": a is not None, "size": int(d["format"].get("size") or 0)}


def _f(x):
    return f"{float(x):.3f}"


def _between(a, b):
    return f"between(t\\,{_f(a)}\\,{_f(b)})"


def _encode(src, dst, vf=None, af=None, fc=None, extra_inputs=(), maps=None, cwd=None, pre=(), out_t=None):
    args = list(pre) + ["-i", str(src)]
    for i in extra_inputs:
        args += list(i)
    if fc:
        args += ["-filter_complex", fc]
        args += maps or ["-map", "[v]", "-map", "[a]"]
    else:
        if vf:
            args += ["-vf", vf]
        if af:
            args += ["-af", af]
        args += ["-map", "0:v:0", "-map", "0:a:0?"]
    tmp = str(dst) + ".part.mp4"
    if out_t:
        args += ["-t", _f(out_t)]
    ff(args + VENC + AENC + ["-movflags", "+faststart", tmp], cwd=cwd)
    os.replace(tmp, dst)
    return dst


def ensure_audio(src, dst):
    """Make sure the clip has a stereo audio track (silent if the source had none)."""
    p = probe(src)
    if p["audio"]:
        if str(src) != str(dst):
            shutil.copyfile(src, dst)
        return dst
    tmp = str(dst) + ".part.mp4"
    ff(["-i", src, "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest", "-map", "0:v", "-map", "1:a",
        "-c:v", "copy"] + AENC + [tmp])
    os.replace(tmp, dst)
    return dst


# ------------------------------------------------------------------ time maps
class TimeMap:
    """pieces: (src_a, src_b, out_a, rate, primary). map(t) -> output time of source time t (primary piece)."""

    def __init__(self, pieces=None, out_dur=None):
        self.pieces = pieces or []
        self.out_dur = out_dur

    @staticmethod
    def identity(dur):
        return TimeMap([(0.0, dur, 0.0, 1.0, True)], dur)

    def map(self, t):
        for a, b, o, r, prim in self.pieces:
            if prim and a - 1e-6 <= t <= b + 1e-6:
                return o + (t - a) / r
        return None

    def then(self, other):
        """compose: self first, then other"""
        new = []
        for a, b, o, r, prim in self.pieces:
            for a2, b2, o2, r2, prim2 in other.pieces:
                lo, hi = max(o, a2), min(o + (b - a) / r, b2)
                if hi > lo + 1e-6:
                    sa = a + (lo - o) * r
                    sb = a + (hi - o) * r
                    new.append((sa, sb, o2 + (lo - a2) / r2, r * r2, prim and prim2))
        return TimeMap(new, other.out_dur)

    def map_words(self, words):
        out = []
        for w in words:
            s, e = self.map(w["s"]), self.map(w["e"])
            if s is None or e is None or e <= s:
                continue
            out.append(dict(w, s=s, e=e))
        return out


def _segments_concat(src, dst, segs, dur):
    """segs: list of dicts {a,b, speed=1, reverse=False, freeze=None(sec), vf_extra=None, mute=False}.
    Builds trim/concat filter. Returns TimeMap."""
    v_parts, a_parts, pieces = [], [], []
    out_t = 0.0
    for i, s in enumerate(segs):
        a, b = max(0.0, float(s.get("a", 0))), min(dur, float(s.get("b", dur)))
        if s.get("freeze"):
            fd = float(s["freeze"])
            v_parts.append(f"[0:v]trim=start={_f(a)}:duration=0.05,setpts=PTS-STARTPTS,"
                           f"tpad=stop_mode=clone:stop_duration={_f(fd)},trim=duration={_f(fd)},setpts=PTS-STARTPTS"
                           f"{',' + s['vf_extra'] if s.get('vf_extra') else ''}[v{i}]")
            a_parts.append(f"anullsrc=r=44100:cl=stereo,atrim=duration={_f(fd)},asetpts=PTS-STARTPTS[a{i}]")
            pieces.append((a, a, out_t, 1.0, False))
            out_t += fd
            continue
        if b - a < 0.05:
            continue
        sp = float(s.get("speed", 1.0))
        vf = f"[0:v]trim=start={_f(a)}:end={_f(b)},setpts=PTS-STARTPTS"
        af = f"[0:a]atrim=start={_f(a)}:end={_f(b)},asetpts=PTS-STARTPTS"
        if s.get("reverse"):
            vf += ",reverse"
            af += ",areverse"
        if abs(sp - 1.0) > 1e-3:
            vf += f",setpts=PTS/{sp:.4f}"
            af += "," + _atempo(sp)
        if s.get("vf_extra"):
            vf += "," + s["vf_extra"]
        if s.get("mute"):
            af += ",volume=0"
        vf += f",fps={FPS},format=yuv420p,setsar=1[v{i}]"
        af += ",aformat=sample_rates=44100:channel_layouts=stereo" + f"[a{i}]"
        v_parts.append(vf)
        a_parts.append(af)
        seg_out = (b - a) / sp
        pieces.append((a, b, out_t, sp, not s.get("reverse") and not s.get("replay")))
        out_t += seg_out
    n = len(v_parts)
    if n == 0:
        raise EditError("nothing left after the edit")
    fc = ";".join(v_parts + a_parts) + ";" + "".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][a]"
    _encode(src, dst, fc=fc)
    return TimeMap(pieces, out_t)


def _atempo(sp):
    parts = []
    x = sp
    while x < 0.5:
        parts.append("atempo=0.5")
        x /= 0.5
    while x > 2.0:
        parts.append("atempo=2.0")
        x /= 2.0
    parts.append(f"atempo={x:.4f}")
    return ",".join(parts)


def _windowed(src, dst, chain, start=None, end=None, inputs=(), dur=None):
    """Apply a video filter chain only between start/end (whole clip if None) via split+overlay."""
    if start is None and end is None:
        fc = f"[0:v]{chain}[v];[0:a]anull[a]"
    else:
        dur = dur or probe(src)["dur"]
        a, b = float(start or 0), float(end if end is not None else dur)
        fc = (f"[0:v]split=2[base][fx];[fx]{chain}[fxo];"
              f"[base][fxo]overlay=0:0:enable='{_between(a, b)}',format=yuv420p[v];[0:a]anull[a]")
    return _encode(src, dst, fc=fc, extra_inputs=inputs)


# ------------------------------------------------------------------ assets
def font(name="Anton"):
    m = {"anton": "Anton-Regular.ttf", "luckiest": "LuckiestGuy-Regular.ttf", "bangers": "Bangers-Regular.ttf",
         "archivo": "ArchivoBlack-Regular.ttf"}
    return FONTS / m.get(name.lower().split()[0], "Anton-Regular.ttf")


FONT_FAMILY = {"anton": "Anton", "luckiest": "Luckiest Guy", "bangers": "Bangers", "archivo": "Archivo Black"}


def load_memes(user_dir=None):
    lib = []
    try:
        lib = json.loads((MEMES / "memes.json").read_text(encoding="utf-8")).get("assets", [])
    except Exception:
        pass
    # the user's own drop-in folder: any png/jpg/gif/wav/mp3/mp4 becomes an asset named after the file
    for d in [MEMES / "user"] + ([Path(user_dir) / "memes"] if user_dir else []):
        if d.exists():
            for p in sorted(d.iterdir()):
                ext = p.suffix.lower()
                kind = {".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image", ".wav": "sound",
                        ".mp3": "sound", ".ogg": "sound", ".mp4": "clip", ".mov": "clip"}.get(ext)
                if kind:
                    lib.append({"id": "user_" + re.sub(r"[^a-z0-9]+", "_", p.stem.lower()), "type": kind,
                                "file": str(p), "tags": re.split(r"[_\- ]+", p.stem.lower()), "mood": ["custom"],
                                "when": "your own asset", "license": "user-provided", "source": "user"})
    return lib


def meme_asset(name, user_dir=None):
    n = str(name or "").strip().lower()
    lib = load_memes(user_dir)
    for a in lib:
        if a["id"] == n:
            return a, _asset_path(a)
    for a in lib:
        if n and (n in a["id"] or n in a.get("tags", [])):
            return a, _asset_path(a)
    raise EditError(f"no meme asset called '{name}'. Use list_memes to see the library.")


def _asset_path(a):
    p = Path(a["file"])
    return p if p.is_absolute() else MEMES / p


def sfx_path(name, user_dir=None):
    a, p = meme_asset(name, user_dir)
    if a["type"] != "sound":
        raise EditError(f"'{name}' is not a sound")
    return p


# ------------------------------------------------------------------ ASS subtitles
def _ass_color(hexstr, alpha=0):
    h = hexstr.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _ass_time(t):
    t = max(0.0, t)
    hh = int(t // 3600)
    mm = int(t % 3600 // 60)
    ss = t % 60
    return f"{hh}:{mm:02d}:{ss:05.2f}"


def _ass_esc(s):
    return str(s).replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", "\\N")


def ass_header(styles):
    lines = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 0",
             "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
             "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
             "MarginR, MarginV, Encoding"]
    for s in styles:
        lines.append("Style: " + s)
    lines += ["", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    return "\n".join(lines) + "\n"


def _burn_ass(src, dst, ass_text, work):
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(suffix=".ass", dir=str(work))
    os.close(fd)
    Path(name).write_text(ass_text, encoding="utf-8")
    rel_fonts = os.path.relpath(FONTS, work).replace("\\", "/")
    try:
        _encode(Path(src).resolve(), Path(dst).resolve(), vf=f"ass={Path(name).name}:fontsdir={rel_fonts}", cwd=str(work))
    finally:
        try:
            os.unlink(name)
        except OSError:
            pass
    return dst


CAPTION_STYLES = {
    # name: (font, size, base colour, highlight colour, outline px, y margin)
    "bold_pop": ("Anton", 172, "#FFFFFF", "#FFE600", 7, 560),
    "beast": ("Luckiest Guy", 150, "#FFFFFF", "#22FF88", 8, 560),
    "comic": ("Bangers", 180, "#FFFFFF", "#FF3DA5", 7, 560),
    "clean": ("Archivo Black", 112, "#FFFFFF", "#7CF9FF", 5, 420),
    "neon": ("Anton", 172, "#E9FFFB", "#39FFB6", 6, 560),
}
EMPHASIS = {
    "red": "#FF3B3B", "yellow": "#FFE600", "green": "#22FF88", "cyan": "#38E8FF",
}
HYPE_WORDS = {"no": "red", "what": "red", "insane": "yellow", "crazy": "yellow", "bro": "cyan", "dead": "red",
              "died": "red", "win": "green", "won": "green", "clutch": "green", "lets": "green", "go": "green",
              "money": "green", "never": "red", "why": "red", "wow": "yellow", "huge": "yellow", "omg": "yellow",
              "god": "yellow", "run": "red", "help": "red", "w": "green", "l": "red"}
WORD_EMOJI = {"fire": "🔥", "dead": "💀", "died": "💀", "money": "💰", "cry": "😭", "crying": "😭", "love": "❤️",
              "win": "🏆", "clutch": "🎯", "scared": "😱", "insane": "🤯", "crazy": "🤯", "cold": "🥶", "goat": "🐐",
              "laugh": "😂", "funny": "😂", "car": "🚗", "police": "🚓", "cops": "🚓", "gun": "🔫", "bomb": "💣"}


_EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\u23E9-\u23FA]")


def _burnable(text):
    return re.sub(r"\s{2,}", " ", _EMOJI_RE.sub("", str(text or ""))).strip()


def build_caption_ass(words, style="bold_pop", words_per_chunk=3, emphasis=True, uppercase=True, emoji=False,
                      position="lower", hook=None, hook_end=2.2, overlays=()):
    """Word-by-word animated captions: chunk of 2-4 words on screen, the spoken word highlighted and popped."""
    # caption fonts have no emoji glyphs (they'd burn in as empty boxes): emoji go in as stickers instead
    hook = _burnable(hook) if hook else hook
    words = [dict(w, w=_burnable(w.get("w", ""))) for w in (words or []) if _burnable(w.get("w", ""))]
    overlays = [dict(o, text=_burnable(o.get("text", ""))) for o in (overlays or []) if _burnable(o.get("text", ""))]
    f, size, base, hi, outl, mv = CAPTION_STYLES.get(style, CAPTION_STYLES["bold_pop"])
    if position == "middle":
        mv = 820
    elif position == "upper":
        mv = 1250
    styles = [f"Cap,{f},{size},{_ass_color(base)},{_ass_color(hi)},&H00000000,&H64000000,0,0,0,0,100,100,1,0,1,{outl},3,2,60,60,{mv},1",
              f"Hook,{f},112,&H00FFFFFF,&H00FFFFFF,&H00000000,&HC0101010,0,0,0,0,100,100,1,0,3,18,0,8,70,70,250,1",
              f"Big,{f},250,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,2,0,1,9,4,5,60,60,0,1",
              f"Label,{f},96,&H00FFFFFF,&H00FFFFFF,&H00000000,&HB0000000,0,0,0,0,100,100,2,0,3,14,0,9,60,60,120,1"]
    ev = []
    if hook:
        ev.append(f"Dialogue: 2,{_ass_time(0)},{_ass_time(hook_end)},Hook,,0,0,0,,"
                  r"{\fad(60,160)\fscx70\fscy70\t(0,160,\fscx104\fscy104)\t(160,260,\fscx100\fscy100)}"
                  + _ass_esc(hook.upper() if uppercase else hook))
    chunks, cur = [], []
    for w in words:
        txt = str(w.get("w", "")).strip()
        if not txt:
            continue
        cur.append(dict(w, w=txt))
        end_sentence = txt[-1:] in ".?!,"
        if len(cur) >= words_per_chunk or end_sentence or (len(cur) >= 2 and len("".join(x["w"] for x in cur)) > 16):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    for ci, ch in enumerate(chunks):
        c_end = ch[-1]["e"]
        if ci + 1 < len(chunks):
            c_end = min(max(c_end, ch[-1]["e"] + 0.25), chunks[ci + 1][0]["s"])
        for wi, w in enumerate(ch):
            s = w["s"]
            e = ch[wi + 1]["s"] if wi + 1 < len(ch) else c_end
            if e - s < 0.04:
                continue
            parts = []
            for wj, x in enumerate(ch):
                t = x["w"].upper() if uppercase else x["w"]
                t = _ass_esc(t)
                key = re.sub(r"[^a-z]", "", x["w"].lower())
                if x.get("censor"):
                    t = t[0] + "*" * max(1, len(t) - 1)
                if wj == wi:
                    col = hi
                    if emphasis and key in HYPE_WORDS:
                        col = EMPHASIS[HYPE_WORDS[key]]
                    parts.append(r"{\c" + _ass_color(col) + r"\fscx112\fscy112\t(0,90,\fscx100\fscy100)}" + t + r"{\c" + _ass_color(base) + r"\fscx100\fscy100}")
                else:
                    parts.append(t)
                if emoji and wj == wi and key in WORD_EMOJI:
                    pass  # colour emoji are added as PNG stickers by the engine (libass draws them monochrome)
            pop = r"{\fad(0,0)}" if wi else r"{\fscx80\fscy80\t(0,80,\fscx100\fscy100)}"
            ev.append(f"Dialogue: 1,{_ass_time(s)},{_ass_time(e)},Cap,,0,0,0,,{pop}" + " ".join(parts))
    for o in overlays:
        ev.append(f"Dialogue: 3,{_ass_time(o['start'])},{_ass_time(o['end'])},{o.get('style', 'Big')},,0,0,0,,"
                  + o.get("fx", r"{\fad(80,120)\fscx60\fscy60\t(0,140,\fscx108\fscy108)\t(140,240,\fscx100\fscy100)}")
                  + _ass_esc(o["text"]))
    return ass_header(styles) + "\n".join(ev) + "\n"


# ================================================================== the OPS
OPS = {}


def op(name, doc, schema):
    def deco(fn):
        OPS[name] = {"fn": fn, "doc": doc, "schema": schema}
        return fn
    return deco


N = {"type": "number"}
S = {"type": "string"}
B = {"type": "boolean"}


@op("trim", "Keep only start..end seconds.", {"start": N, "end": N})
def trim(src, dst, start=0, end=None, **_):
    p = probe(src)
    end = p["dur"] if end is None else min(float(end), p["dur"])
    tm = _segments_concat(src, dst, [{"a": start, "b": end}], p["dur"])
    return {"tm": tm}


@op("cut", "Remove the parts listed in remove=[[a,b],...] (seconds).", {"remove": {"type": "array"}})
def cut(src, dst, remove=(), **_):
    p = probe(src)
    keep, t = [], 0.0
    for a, b in sorted((float(a), float(b)) for a, b in remove):
        if a > t:
            keep.append({"a": t, "b": a})
        t = max(t, b)
    if t < p["dur"]:
        keep.append({"a": t, "b": p["dur"]})
    return {"tm": _segments_concat(src, dst, keep, p["dur"])}


def detect_silences(src, threshold_db=-32, min_silence=0.45):
    r = subprocess.run([find_ffmpeg(), "-hide_banner", "-nostats", "-i", str(src), "-vn", "-af",
                        f"silencedetect=noise={threshold_db}dB:d={min_silence}", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out, st = [], None
    for ln in r.stderr.splitlines():
        m = re.search(r"silence_start: ([\d\.]+)", ln)
        if m:
            st = float(m.group(1))
        m = re.search(r"silence_end: ([\d\.]+)", ln)
        if m and st is not None:
            out.append((st, float(m.group(1))))
            st = None
    if st is not None:
        out.append((st, probe(src)["dur"]))
    return out


@op("jumpcut", "Remove dead air: cuts silences longer than min_silence (keeps keep_pad around speech).",
    {"threshold_db": N, "min_silence": N, "keep_pad": N})
def jumpcut(src, dst, threshold_db=-32, min_silence=0.5, keep_pad=0.12, **_):
    p = probe(src)
    if not p["audio"]:
        shutil.copyfile(src, dst)
        return {"tm": TimeMap.identity(p["dur"]), "removed_s": 0}
    sil = detect_silences(src, threshold_db, min_silence)
    remove = [(a + keep_pad, b - keep_pad) for a, b in sil if b - a - 2 * keep_pad > 0.15]
    if not remove:
        shutil.copyfile(src, dst)
        return {"tm": TimeMap.identity(p["dur"]), "removed_s": 0}
    res = cut(src, dst, remove=remove)
    res["removed_s"] = round(sum(b - a for a, b in remove), 2)
    return res


@op("zoom_punch", "Static punch-in zoom (scale 1.1-1.8) between start and end, centred on cx,cy (0-1).",
    {"start": N, "end": N, "scale": N, "cx": N, "cy": N})
def zoom_punch(src, dst, start=0, end=1, scale=1.3, cx=0.5, cy=0.5, **_):
    p = probe(src)
    s = max(1.05, min(float(scale), 2.0))
    cw, ch = int(p["w"] / s) // 2 * 2, int(p["h"] / s) // 2 * 2
    x = int(min(max(0, cx * p["w"] - cw / 2), p["w"] - cw))
    y = int(min(max(0, cy * p["h"] - ch / 2), p["h"] - ch))
    _windowed(src, dst, f"crop={cw}:{ch}:{x}:{y},scale={p['w']}:{p['h']}:flags=lanczos", start, end, dur=p["dur"])
    return {}


@op("dynamic_zoom", "Smooth zoom from zoom_from to zoom_to between start and end around cx,cy (speaker/action).",
    {"start": N, "end": N, "zoom_from": N, "zoom_to": N, "cx": N, "cy": N})
def dynamic_zoom(src, dst, start=0, end=None, zoom_from=1.0, zoom_to=1.3, cx=0.5, cy=0.5, **_):
    p = probe(src)
    end = p["dur"] if end is None else float(end)
    a, b = float(start), max(float(start) + 0.1, end)
    zf, zt = max(1.0, float(zoom_from)), max(1.0, min(float(zoom_to), 2.2))
    z = f"if(between(it,{_f(a)},{_f(b)}),{zf}+({zt}-{zf})*(it-{_f(a)})/{_f(b - a)},1)"
    x = f"max(0,min(iw-iw/zoom,{cx}*iw-iw/zoom/2))"
    y = f"max(0,min(ih-ih/zoom,{cy}*ih-ih/zoom/2))"
    _encode(src, dst, vf=f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={p['w']}x{p['h']}:fps={FPS},format=yuv420p")
    return {}


@op("ken_burns", "Slow pan/zoom over the whole clip (direction in|out|left|right|up|down, amount 0.05-0.3).",
    {"direction": S, "amount": N})
def ken_burns(src, dst, direction="in", amount=0.12, **_):
    p = probe(src)
    d = max(p["dur"], 0.1)
    am = max(0.03, min(float(amount), 0.4))
    prog = f"(it/{_f(d)})"
    z, x, y = f"1+{am}*{prog}", "iw/2-iw/zoom/2", "ih/2-ih/zoom/2"
    if direction == "out":
        z = f"1+{am}*(1-{prog})"
    elif direction in ("left", "right", "up", "down"):
        z = f"{1 + am}"
        if direction == "left":
            x = f"(iw-iw/zoom)*(1-{prog})"
        elif direction == "right":
            x = f"(iw-iw/zoom)*{prog}"
        elif direction == "up":
            y = f"(ih-ih/zoom)*(1-{prog})"
        else:
            y = f"(ih-ih/zoom)*{prog}"
    _encode(src, dst, vf=f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={p['w']}x{p['h']}:fps={FPS},format=yuv420p")
    return {}


@op("speed_ramp", "Change speed between start and end (factor 0.25-4; <1 = slow-mo, >1 = speed-up).",
    {"start": N, "end": N, "factor": N})
def speed_ramp(src, dst, start=0, end=1, factor=0.5, **_):
    p = probe(src)
    f = max(0.25, min(float(factor), 4.0))
    segs = [{"a": 0, "b": start}, {"a": start, "b": end, "speed": f}, {"a": end, "b": p["dur"]}]
    return {"tm": _segments_concat(src, dst, [s for s in segs if s["b"] - s["a"] > 0.05], p["dur"])}


@op("freeze_frame", "Freeze the picture at `at` for duration seconds (optional punchline text and grade bw/none).",
    {"at": N, "duration": N, "text": S, "grade": S})
def freeze_frame(src, dst, at=1, duration=1.2, text="", grade="none", work=None, **_):
    p = probe(src)
    at = min(max(0.0, float(at)), p["dur"] - 0.1)
    extra = "hue=s=0" if grade == "bw" else None
    segs = [{"a": 0, "b": at}, {"a": at, "freeze": max(0.3, min(float(duration), 4)), "vf_extra": extra},
            {"a": at, "b": p["dur"]}]
    tm = _segments_concat(src, dst, [s for s in segs if s.get("freeze") or s["b"] - s["a"] > 0.05], p["dur"])
    if text:
        tmp = str(dst) + ".t.mp4"
        os.replace(dst, tmp)
        text_overlay(tmp, dst, text=text, start=at, end=at + float(duration), style="punch", work=work)
        os.unlink(tmp)
    return {"tm": tm}


@op("replay", "Instant replay: after `end`, replay start..end slowed (speed 0.3-1) with a REPLAY label + flash.",
    {"start": N, "end": N, "speed": N, "label": S})
def replay(src, dst, start=0, end=1, speed=0.5, label="REPLAY", work=None, **_):
    p = probe(src)
    a, b = float(start), min(float(end), p["dur"])
    sp = max(0.25, min(float(speed), 1.0))
    segs = [{"a": 0, "b": b}, {"a": a, "b": b, "speed": sp, "replay": True, "vf_extra": "eq=saturation=1.25:contrast=1.08"},
            {"a": b, "b": p["dur"]}]
    tm = _segments_concat(src, dst, [s for s in segs if s["b"] - s["a"] > 0.05], p["dur"])
    if label:
        tmp = str(dst) + ".t.mp4"
        os.replace(dst, tmp)
        r0 = b
        r1 = b + (b - a) / sp
        text_overlay(tmp, dst, text=label, start=r0, end=r1, style="label", work=work)
        os.unlink(tmp)
        tmp2 = str(dst) + ".f.mp4"
        os.replace(dst, tmp2)
        flash(tmp2, dst, at=r0, duration=0.2)
        os.unlink(tmp2)
    return {"tm": tm}


@op("reverse_replay", "Rewind effect: after `end`, play start..end backwards (with REWIND label), then continue.",
    {"start": N, "end": N, "label": S})
def reverse_replay(src, dst, start=0, end=1, label="⏪ REWIND", work=None, **_):
    p = probe(src)
    a, b = float(start), min(float(end), p["dur"])
    b = min(b, a + 4.0)
    segs = [{"a": 0, "b": b}, {"a": a, "b": b, "reverse": True, "speed": 1.5, "vf_extra": "hue=s=0.4"},
            {"a": a, "b": p["dur"], "replay": True}]
    tm = _segments_concat(src, dst, segs, p["dur"])
    if label:
        tmp = str(dst) + ".t.mp4"
        os.replace(dst, tmp)
        text_overlay(tmp, dst, text=label.replace("⏪", "").strip() or "REWIND", start=b, end=b + (b - a) / 1.5,
                     style="label", work=work)
        os.unlink(tmp)
    return {"tm": tm}


@op("flash", "White (or colour) flash at `at` lasting duration (0.1-0.5).", {"at": N, "duration": N, "strength": N})
def flash(src, dst, at=0, duration=0.18, strength=0.75, **_):
    d = max(0.06, min(float(duration), 0.6))
    s = max(0.2, min(float(strength), 1.0))
    expr = f"{s}*max(0\\,1-abs(t-{_f(float(at) + d / 2)})/{_f(d / 2)})"
    _encode(src, dst, vf=f"eq=brightness='{expr}':eval=frame,format=yuv420p")
    return {}


@op("glitch", "Glitch transition at `at`: RGB split + noise + jitter for duration (0.15-0.6).",
    {"at": N, "duration": N})
def glitch(src, dst, at=0, duration=0.3, **_):
    d = max(0.1, min(float(duration), 0.8))
    a, b = float(at), float(at) + d
    chain = "rgbashift=rh=-18:bh=18:gv=6,noise=alls=45:allf=t,crop=iw-24:ih:'12+12*sin(n*9)':0,scale=iw+24:ih"
    p = probe(src)
    _windowed(src, dst, chain, a, b, dur=p["dur"])
    return {}


@op("transition", "Transition at a cut point: kind whoosh (zoom-blur + whoosh sound), flash, or glitch.",
    {"at": N, "kind": S})
def transition(src, dst, at=0, kind="whoosh", work=None, user_dir=None, **_):
    if kind == "flash":
        return flash(src, dst, at=at, duration=0.2)
    if kind == "glitch":
        tmp = str(dst) + ".g.mp4"
        glitch(src, tmp, at=at, duration=0.3)
        try:
            sfx(tmp, dst, name="glitch", at=at, gain_db=-8, user_dir=user_dir)
        finally:
            os.unlink(tmp)
        return {}
    p = probe(src)
    a, b = max(0.0, float(at) - 0.15), float(at) + 0.15
    tmp = str(dst) + ".w.mp4"
    _windowed(src, tmp, f"gblur=sigma=18,crop=iw/1.12:ih/1.12,scale={p['w']}:{p['h']}", a, b, dur=p["dur"])
    try:
        sfx(tmp, dst, name="whoosh", at=a, gain_db=-6, user_dir=user_dir)
    finally:
        os.unlink(tmp)
    return {}


@op("shake", "Screen shake/impact between start and end (intensity 6-40 px).", {"start": N, "end": N, "intensity": N})
def shake(src, dst, start=0, end=0.5, intensity=18, **_):
    p = probe(src)
    i = int(max(4, min(float(intensity), 50)))
    chain = (f"crop={p['w'] - 2 * i}:{p['h'] - 2 * i}:'{i}+{i}*sin(n*7.3)':'{i}+{i}*cos(n*5.1)',"
             f"scale={p['w']}:{p['h']}")
    _windowed(src, dst, chain, start, end, dur=p["dur"])
    return {}


GRADES = {
    "pop": "eq=saturation=1.35:contrast=1.08:gamma=0.98,unsharp=5:5:0.6",
    "cinematic": "eq=contrast=1.12:saturation=0.9:gamma=0.95,colorbalance=rs=0.05:bs=-0.05:rh=-0.03:bh=0.06,vignette=PI/5",
    "warm": "colorbalance=rs=0.10:gs=0.03:bs=-0.08,eq=saturation=1.15",
    "cold": "colorbalance=rs=-0.08:bs=0.12,eq=saturation=0.95",
    "bw": "hue=s=0,eq=contrast=1.15",
    "sad": "hue=s=0,eq=contrast=1.05:brightness=-0.04,vignette=PI/4",
    "villain": "eq=contrast=1.3:saturation=1.25:brightness=-0.05,colorbalance=rs=0.22:gs=-0.06:bs=-0.08,vignette=PI/3.5",
    "horror": "eq=contrast=1.35:saturation=0.4:brightness=-0.06,colorbalance=gs=0.08,noise=alls=12:allf=t,vignette=PI/3",
    "vignette": "vignette=PI/4",
    "dream": "gblur=sigma=2,eq=brightness=0.05:saturation=1.2",
}


@op("color_grade", "Colour grade: preset pop|cinematic|warm|cold|bw|sad|villain|horror|vignette|dream (optionally only start..end).",
    {"preset": S, "start": N, "end": N})
def color_grade(src, dst, preset="pop", start=None, end=None, **_):
    chain = GRADES.get(str(preset).lower())
    if not chain:
        raise EditError("unknown preset; use " + ", ".join(GRADES))
    _windowed(src, dst, chain, start, end)
    return {}


@op("blur_fill", "Reframe any video to 1080x1920: whole frame centred over a blurred copy (zoom 1.0-1.6 crops the sides).",
    {"zoom": N})
def blur_fill(src, dst, zoom=1.0, **_):
    z = max(1.0, min(float(zoom), 2.0))
    fc = (f"[0:v]fps={FPS},split=2[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
          f"gblur=sigma=40,eq=brightness=-0.08,setsar=1[bg];"
          f"[b]scale={int(W * z)}:-2:flags=lanczos,crop='min(iw,{W})':ih,setsar=1[fg];"
          f"[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p[v];[0:a]anull[a]")
    _encode(src, dst, fc=fc)
    return {}


@op("split_screen", "Gameplay on top, facecam on bottom from boxes given as fractions {x,y,w,h}; facecam=auto detects the face.",
    {"facecam": {"type": "object"}, "gameplay": {"type": "object"}, "top_ratio": N})
def split_screen(src, dst, facecam="auto", gameplay=None, top_ratio=0.6, **_):
    p = probe(src)
    th = int(H * max(0.4, min(float(top_ratio), 0.75))) // 2 * 2
    bh = H - th
    if facecam == "auto" or not facecam:
        import engine
        face = engine.find_facecam(src)
        if not face:
            raise EditError("no facecam found; use blur_fill or give facecam={x,y,w,h}")
        facecam = face
    fx, fy, fw, fh = [int(facecam[k] * (p["w"] if k in "xw" else p["h"])) // 2 * 2 for k in "xywh"]
    fw, fh = _fit_ratio(fw, fh, W / bh, p, fx, fy)
    if gameplay:
        gx, gy, gw, gh = [int(gameplay[k] * (p["w"] if k in "xw" else p["h"])) // 2 * 2 for k in "xywh"]
    else:
        gh = p["h"]
        gw = min(p["w"], int(gh * W / th) // 2 * 2)
        gx, gy = (p["w"] - gw) // 2 // 2 * 2, 0
    fc = (f"[0:v]fps={FPS},split=2[a][b];[a]crop={gw}:{gh}:{gx}:{gy},scale={W}:{th}:force_original_aspect_ratio=increase,"
          f"crop={W}:{th},setsar=1[top];[b]crop={fw}:{fh}:{min(fx, p['w'] - fw)}:{min(fy, p['h'] - fh)},scale={W}:{bh},setsar=1[bot];"
          f"[top][bot]vstack=inputs=2,format=yuv420p[v];[0:a]anull[a]")
    _encode(src, dst, fc=fc)
    return {}


def _fit_ratio(fw, fh, ratio, p, fx, fy):
    if fw / max(fh, 1) > ratio:
        fw = int(fh * ratio) // 2 * 2
    else:
        fh = int(fw / ratio) // 2 * 2
    return max(16, min(fw, p["w"])), max(16, min(fh, p["h"]))


@op("picture_in_picture", "Main video fills 9:16 (blur fill), facecam box shown as a rounded-corner window (corner tl|tr|bl|br).",
    {"facecam": {"type": "object"}, "corner": S, "size": N})
def picture_in_picture(src, dst, facecam="auto", corner="br", size=0.38, **_):
    p = probe(src)
    if facecam == "auto" or not facecam:
        import engine
        facecam = engine.find_facecam(src)
        if not facecam:
            raise EditError("no facecam found")
    fx, fy, fw, fh = [int(facecam[k] * (p["w"] if k in "xw" else p["h"])) // 2 * 2 for k in "xywh"]
    pw = int(W * max(0.2, min(float(size), 0.6))) // 2 * 2
    ph = int(pw * fh / max(fw, 1)) // 2 * 2
    pos = {"tl": "40:220", "tr": f"{W - pw - 40}:220", "bl": f"40:{H - ph - 420}", "br": f"{W - pw - 40}:{H - ph - 420}"}[corner if corner in ("tl", "tr", "bl", "br") else "br"]
    fc = (f"[0:v]fps={FPS},split=3[a][b][c];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma=40,setsar=1[bg];"
          f"[b]scale={W}:-2,setsar=1[fg];[c]crop={fw}:{fh}:{fx}:{fy},scale={pw}:{ph},pad={pw + 12}:{ph + 12}:6:6:color=0x39FFB6,setsar=1[pip];"
          f"[bg][fg]overlay=(W-w)/2:(H-h)/2[m];[m][pip]overlay={pos},format=yuv420p[v];[0:a]anull[a]")
    _encode(src, dst, fc=fc)
    return {}


@op("captions", "Burn animated word-by-word captions (style bold_pop|beast|comic|clean|neon). words=[{w,s,e}] from the transcript.",
    {"words": {"type": "array"}, "style": S, "words_per_chunk": N, "position": S, "hook": S})
def captions(src, dst, words=(), style="bold_pop", words_per_chunk=3, position="lower", hook=None, work=None,
             overlays=(), **_):
    ass = build_caption_ass(list(words or []), style=style, words_per_chunk=int(words_per_chunk or 3),
                            position=position, hook=hook, overlays=overlays)
    _burn_ass(src, dst, ass, work or Path(dst).parent)
    return {"caption_lines": ass.count("Dialogue:")}


@op("text_overlay", "Big text on screen from start to end. style hook (top bar) | punch (centre, huge) | label (corner tag) | top | bottom.",
    {"text": S, "start": N, "end": N, "style": S})
def text_overlay(src, dst, text="", start=0, end=2, style="hook", work=None, **_):
    st = {"hook": "Hook", "punch": "Big", "label": "Label", "top": "Hook", "bottom": "Cap"}.get(style, "Big")
    ass = build_caption_ass([], overlays=[{"text": text.upper(), "start": float(start), "end": float(end), "style": st}])
    _burn_ass(src, dst, ass, work or Path(dst).parent)
    return {}


def _overlay_png(src, dst, png, start, end, x="(W-w)/2", y="(H-h)/2", anim="pop", scale_w=None):
    a, b = float(start), float(end)
    sc = f",scale={int(scale_w)}:-1" if scale_w else ""
    if anim == "bounce" or anim == "pop":
        y = f"({y})-60*exp(-(t-{_f(a)})*9)*abs(cos((t-{_f(a)})*18))"
    elif anim == "slide":
        x = f"if(lt(t-{_f(a)}\\,0.2)\\,-w+((({x})+w)*(t-{_f(a)})/0.2)\\,{x})"
    fc = (f"[1:v]format=rgba{sc},fade=t=in:st={_f(a)}:d=0.12:alpha=1,fade=t=out:st={_f(max(a, b - 0.15))}:d=0.15:alpha=1[st];"
          f"[0:v][st]overlay=x='{x}':y='{y}':enable='{_between(a, b)}':eof_action=pass,format=yuv420p[v];[0:a]anull[a]")
    _encode(src, dst, fc=fc, extra_inputs=[["-loop", "1", "-t", _f(b + 0.5), "-i", str(png)]], out_t=probe(src)["dur"])


@op("sticker", "Emoji / sticker pop-up from the meme library (name e.g. skull, fire, bruh_text) at x,y (0-1) for duration.",
    {"name": S, "at": N, "duration": N, "x": N, "y": N, "size": N, "anim": S})
def sticker(src, dst, name="skull", at=0, duration=1.2, x=0.5, y=0.35, size=0.3, anim="pop", user_dir=None, **_):
    a, pth = meme_asset(name, user_dir)
    if a["type"] != "image":
        raise EditError(f"'{name}' is a {a['type']}, use meme_insert")
    sw = int(W * max(0.08, min(float(size), 0.9)))
    _overlay_png(src, dst, pth, at, float(at) + float(duration), x=f"{x}*W-w/2", y=f"{y}*H-h/2", anim=anim, scale_w=sw)
    return {"asset": a["id"]}


def _callout_png(kind, x, y, w, h, color, out):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    col = tuple(int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
    X, Y, WW, HH = x * W, y * H, w * W, h * H
    if kind == "circle":
        for k in range(10):
            d.ellipse([X - k, Y - k, X + WW + k, Y + HH + k], outline=col, width=3)
    elif kind == "box":
        d.rounded_rectangle([X, Y, X + WW, Y + HH], radius=24, outline=col, width=14)
    elif kind == "highlight":
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 150))
        hole = Image.new("L", (W, H), 255)
        ImageDraw.Draw(hole).rounded_rectangle([X, Y, X + WW, Y + HH], radius=30, fill=0)
        img = Image.composite(ov, img, hole)
        ImageDraw.Draw(img).rounded_rectangle([X, Y, X + WW, Y + HH], radius=30, outline=col, width=10)
    else:  # arrow pointing at the box centre from below-left
        tx, ty = X + WW / 2, Y + HH / 2
        sx, sy = max(60, tx - 330), min(H - 60, ty + 380)
        d.line([sx, sy, tx, ty], fill=col, width=26)
        ang = math.atan2(ty - sy, tx - sx)
        L_ = 80
        p1 = (tx + 10 * math.cos(ang), ty + 10 * math.sin(ang))
        p2 = (tx - L_ * math.cos(ang - 0.5), ty - L_ * math.sin(ang - 0.5))
        p3 = (tx - L_ * math.cos(ang + 0.5), ty - L_ * math.sin(ang + 0.5))
        d.polygon([p1, p2, p3], fill=col)
    img.save(out)
    return out


@op("callout", "Draw attention: kind circle|box|arrow|highlight around box x,y,w,h (0-1 of the 1080x1920 frame).",
    {"kind": S, "x": N, "y": N, "w": N, "h": N, "start": N, "end": N, "color": S})
def callout(src, dst, kind="circle", x=0.35, y=0.25, w=0.3, h=0.15, start=0, end=1.5, color="#FF2D55", work=None, **_):
    work = Path(work or Path(dst).parent)
    png = work / f"callout_{os.getpid()}_{int(float(start) * 1000)}.png"
    _callout_png(kind, float(x), float(y), float(w), float(h), color, png)
    try:
        _overlay_png(src, dst, png, start, end, x="0", y="0", anim="none")
    finally:
        try:
            png.unlink()
        except OSError:
            pass
    return {}


@op("censor", "Bleep (beep|mute) the given word times [{s,e}] and optionally blur boxes [{x,y,w,h,start,end}].",
    {"words": {"type": "array"}, "mode": S, "blur": {"type": "array"}})
def censor(src, dst, words=(), mode="beep", blur=(), **_):
    p = probe(src)
    wins = [(max(0, float(w["s"]) - 0.03), float(w["e"]) + 0.03) for w in words or []]
    if not wins and not blur:
        shutil.copyfile(src, dst)
        return {"bleeped": 0}
    cond = "+".join(f"between(t,{_f(a)},{_f(b)})" for a, b in wins) or "0"
    fc = []
    vlabel = "[0:v]"
    for i, bx in enumerate(blur or []):
        X, Y, WW, HH = [int(float(bx[k]) * (p["w"] if k in "xw" else p["h"])) // 2 * 2 for k in "xywh"]
        fc.append(f"{vlabel}split=2[cb{i}][cs{i}];[cs{i}]crop={max(WW, 16)}:{max(HH, 16)}:{X}:{Y},boxblur=24:4[cr{i}];"
                  f"[cb{i}][cr{i}]overlay={X}:{Y}:enable='{_between(bx.get('start', 0), bx.get('end', p['dur']))}'[vb{i}]")
        vlabel = f"[vb{i}]"
    fc.append(f"{vlabel}format=yuv420p[v]")
    if wins:
        fc.append(f"[0:a]volume=volume='if({cond},0,1)':eval=frame[aq]")
        if mode == "beep":
            fc.append(f"sine=f=1000:r=44100:d={_f(p['dur'])},volume=volume='if({cond},0.35,0)':eval=frame,"
                      f"aformat=channel_layouts=stereo[bp];[aq][bp]amix=inputs=2:duration=first:normalize=0[a]")
        else:
            fc.append("[aq]anull[a]")
    else:
        fc.append("[0:a]anull[a]")
    _encode(src, dst, fc=";".join(fc))
    return {"bleeped": len(wins), "blurred": len(blur or [])}


@op("audio", "Original audio: action normalize (target_lufs, default -14) | gain (gain_db, optional start..end) | duck (start..end, gain_db).",
    {"action": S, "gain_db": N, "start": N, "end": N, "target_lufs": N})
def audio(src, dst, action="normalize", gain_db=0, start=None, end=None, target_lufs=-14, **_):
    if action == "normalize":
        af = f"loudnorm=I={float(target_lufs)}:TP=-1.5:LRA=11,aresample=44100"
    else:
        g = 10 ** (float(gain_db if action == "gain" else (gain_db or -8)) / 20)
        if start is not None:
            af = f"volume=volume='if(between(t,{_f(start)},{_f(end if end is not None else 1e9)}),{g:.4f},1)':eval=frame"
        else:
            af = f"volume={g:.4f}"
    _encode(src, dst, vf="null", af=af)
    return {}


@op("sfx", "Add a sound effect from the library (royalty-free/self-made or the user's own) at `at`, gain_db, ducking the original under it.",
    {"name": S, "at": N, "gain_db": N, "duck": B})
def sfx(src, dst, name="whoosh", at=0, gain_db=-6, duck=True, user_dir=None, **_):
    pth = sfx_path(name, user_dir)
    dur = max(0.1, probe(src)["dur"])
    ms = int(max(0.0, float(at)) * 1000)
    g = 10 ** (float(gain_db) / 20)
    # sidechaincompress stops when its shorter input ends. A 2s sting delayed
    # to 4s used to end the whole soundtrack at ~6s while the picture kept going.
    sting = (f"[1:a]aformat=sample_rates=44100:channel_layouts=stereo,adelay={ms}|{ms},volume={g:.4f},"
             f"apad=whole_dur={_f(dur)},atrim=0:{_f(dur)},asetpts=PTS-STARTPTS")
    main = f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo,atrim=0:{_f(dur)},asetpts=PTS-STARTPTS[o]"
    if duck:
        fc = (f"{sting},asplit=2[s1][s2];{main};"
              f"[o][s1]sidechaincompress=threshold=0.05:ratio=6:attack=5:release=250[od];"
              f"[od][s2]amix=inputs=2:duration=longest:dropout_transition=0:normalize=0[a];[0:v]null[v]")
    else:
        fc = (f"{sting}[s];{main};"
              f"[o][s]amix=inputs=2:duration=longest:dropout_transition=0:normalize=0[a];[0:v]null[v]")
    _encode(src, dst, fc=fc, extra_inputs=[["-i", str(pth)]])
    return {"sound": Path(pth).name}


@op("background_music", "ONLY the user's own music file name from their music folder (never downloaded music), ducked under speech.",
    {"name": S, "gain_db": N})
def background_music(src, dst, name="", gain_db=-20, user_dir=None, **_):
    folders = [Path(user_dir) / "music"] if user_dir else []
    folders.append(ASSETS / "music_user")
    for d in folders:
        for p_ in (d.iterdir() if d.exists() else []):
            if p_.stem.lower() == str(name).lower() or p_.name.lower() == str(name).lower():
                g = 10 ** (float(gain_db) / 20)
                fc = (f"[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={g:.4f}[m];"
                      f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo,asplit=2[o1][o2];"
                      f"[m][o1]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[md];"
                      f"[o2][md]amix=inputs=2:duration=first:normalize=0[a];[0:v]null[v]")
                _encode(src, dst, fc=fc, extra_inputs=[["-stream_loop", "-1", "-i", str(p_)]])
                return {"music": p_.name}
    raise EditError("music is only allowed from your own music folder (no copyrighted downloads). File not found.")


@op("meme_insert", "Insert a meme asset: mode overlay (image pop-up), cutaway (full-screen card/clip for duration), or sound.",
    {"name": S, "at": N, "mode": S, "duration": N})
def meme_insert(src, dst, name="", at=0, mode="overlay", duration=1.2, user_dir=None, work=None, **_):
    a, pth = meme_asset(name, user_dir)
    if mode == "sound" or a["type"] == "sound":
        return sfx(src, dst, name=a["id"], at=at, gain_db=a.get("gain_db", -6), user_dir=user_dir)
    if mode == "overlay" and a["type"] == "image":
        r = sticker(src, dst, name=a["id"], at=at, duration=duration, x=a.get("x", 0.5), y=a.get("y", 0.4),
                    size=a.get("size", 0.45), anim="pop", user_dir=user_dir)
        if a.get("sound"):
            tmp = str(dst) + ".s.mp4"
            os.replace(dst, tmp)
            sfx(tmp, dst, name=a["sound"], at=at, gain_db=-8, user_dir=user_dir)
            os.unlink(tmp)
        return r
    # cutaway: pause the clip and show the card/clip full screen
    p = probe(src)
    at = min(max(0.0, float(at)), p["dur"])
    d = max(0.4, min(float(duration), 4.0))
    work = Path(work or Path(dst).parent)
    card = work / f"cutaway_{os.getpid()}.mp4"
    if a["type"] == "clip":
        ff(["-i", pth, "-t", _f(d), "-vf", f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,fps={FPS},format=yuv420p,setsar=1",
            "-af", "aformat=sample_rates=44100:channel_layouts=stereo"] + VENC + AENC + [str(card)])
        ensure_audio(card, card)
    else:
        snd = a.get("sound")
        ins = ["-loop", "1", "-t", _f(d), "-i", str(pth)]
        if snd:
            ins += ["-i", str(sfx_path(snd, user_dir))]
            amap = ["-map", "1:a", "-af", f"apad,atrim=duration={_f(d)},aformat=sample_rates=44100:channel_layouts=stereo"]
        else:
            ins += ["-f", "lavfi", "-t", _f(d), "-i", "anullsrc=r=44100:cl=stereo"]
            amap = ["-map", "1:a"]
        ff(ins + ["-vf", f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black,fps={FPS},format=yuv420p,setsar=1",
                  "-map", "0:v"] + amap + VENC + AENC + ["-t", _f(d), str(card)])
    try:
        fc = (f"[0:v]trim=end={_f(at)},setpts=PTS-STARTPTS,fps={FPS},format=yuv420p,setsar=1[v0];"
              f"[0:a]atrim=end={_f(at)},asetpts=PTS-STARTPTS,aformat=sample_rates=44100:channel_layouts=stereo[a0];"
              f"[1:v]setpts=PTS-STARTPTS,fps={FPS},format=yuv420p,setsar=1,scale={p['w']}:{p['h']}[v1];"
              f"[1:a]asetpts=PTS-STARTPTS,aformat=sample_rates=44100:channel_layouts=stereo[a1];"
              f"[0:v]trim=start={_f(at)},setpts=PTS-STARTPTS,fps={FPS},format=yuv420p,setsar=1[v2];"
              f"[0:a]atrim=start={_f(at)},asetpts=PTS-STARTPTS,aformat=sample_rates=44100:channel_layouts=stereo[a2];"
              f"[v0][a0][v1][a1][v2][a2]concat=n=3:v=1:a=1[v][a]")
        _encode(src, dst, fc=fc, extra_inputs=[["-i", str(card)]])
    finally:
        try:
            card.unlink()
        except OSError:
            pass
    cd = probe(dst)["dur"] - p["dur"]
    tm = TimeMap([(0.0, at, 0.0, 1.0, True), (at, p["dur"], at + cd, 1.0, True)], p["dur"] + cd)
    return {"tm": tm, "asset": a["id"]}


def _make_watermark_png(text, out):
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.truetype(str(font("anton")), 54)
    tw = int(f.getlength(text)) + 60
    img = Image.new("RGBA", (tw, 90), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, tw - 1, 89], radius=45, fill=(10, 10, 14, 120))
    d.text((30, 10), text, font=f, fill=(57, 255, 182, 235), stroke_width=2, stroke_fill=(0, 0, 0, 200))
    img.save(out)
    return out


@op("watermark", "Your own transparent channel watermark text (e.g. @Melted) at corner tl|tr|bl|br, opacity 0.2-1.",
    {"text": S, "corner": S, "opacity": N})
def watermark(src, dst, text="", corner="tr", opacity=0.7, work=None, **_):
    if not str(text or "").strip():            # no text asked for = no watermark (never stamp a default handle)
        import shutil
        shutil.copyfile(src, dst)
        return {}
    work = Path(work or Path(dst).parent)
    png = work / f"wm_{os.getpid()}.png"
    _make_watermark_png(text, png)
    pos = {"tl": "40:140", "tr": "W-w-40:140", "bl": "40:H-h-260", "br": "W-w-40:H-h-260"}.get(corner, "W-w-40:140")
    o = max(0.15, min(float(opacity), 1.0))
    fc = f"[1:v]format=rgba,colorchannelmixer=aa={o:.2f}[wm];[0:v][wm]overlay={pos},format=yuv420p[v];[0:a]anull[a]"
    try:
        d = probe(src)["dur"]
        _encode(src, dst, fc=fc.replace("overlay={pos}", f"overlay={pos}:eof_action=pass"),
                extra_inputs=[["-loop", "1", "-t", _f(d + 0.2), "-i", str(png)]], out_t=d)
    finally:
        try:
            png.unlink()
        except OSError:
            pass
    return {}


@op("end_card", "Append an end card (seconds 1-3): blurred last frame + your text (e.g. FOLLOW @MELTED FOR MORE).",
    {"text": S, "seconds": N})
def end_card(src, dst, text="FOLLOW FOR MORE", seconds=1.5, work=None, **_):
    p = probe(src)
    d = max(0.8, min(float(seconds), 3.0))
    segs = [{"a": 0, "b": p["dur"]}, {"a": max(0, p["dur"] - 0.1), "freeze": d, "vf_extra": "gblur=sigma=25,eq=brightness=-0.15"}]
    tm = _segments_concat(src, dst, segs, p["dur"])
    tmp = str(dst) + ".e.mp4"
    os.replace(dst, tmp)
    text_overlay(tmp, dst, text=text, start=p["dur"], end=p["dur"] + d, style="punch", work=work)
    os.unlink(tmp)
    return {"tm": tm}


@op("export", "Final export: 1080x1920, 30 fps, loudness -14 LUFS, under max_mb (default 19.5).", {"max_mb": N})
def export(src, dst, max_mb=19.5, **_):
    p = probe(src)
    dur = max(p["dur"], 1)
    akbps = 128
    vk = int(max(900, min(9000, (max_mb * 8 * 1024 * 0.94) / dur - akbps)))
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,fps={FPS},format=yuv420p,setsar=1")
    for attempt in range(3):
        tmp = str(dst) + ".part.mp4"
        ff(["-i", src, "-vf", vf, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100", "-map", "0:v:0", "-map", "0:a:0?",
            "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-maxrate", f"{vk}k", "-bufsize", f"{vk * 2}k",
            "-c:a", "aac", "-b:a", f"{akbps}k", "-ar", "44100", "-ac", "2", "-movflags", "+faststart", tmp])
        os.replace(tmp, dst)
        if Path(dst).stat().st_size <= max_mb * 1024 * 1024:
            break
        vk = int(vk * 0.75)
    # one-pass loudnorm can overshoot on short clips with lots of quiet parts (seen: -10 LUFS on a tutorial).
    # Measure the result and fix it with a plain gain change on the audio only (video is copied, no re-encode).
    try:
        lu = loudness(dst) if p.get("audio") else None
        if lu is not None and abs(lu - (-14.0)) > 1.0:
            gain = max(-12.0, min(12.0, -14.0 - lu))
            tmp = str(dst) + ".gain.mp4"
            ff(["-i", dst, "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy", "-af",
                f"volume={gain:.2f}dB,alimiter=limit=0.89:level=false", "-c:a", "aac", "-b:a", f"{akbps}k",
                "-ar", "44100", "-ac", "2", "-movflags", "+faststart", tmp])
            os.replace(tmp, dst)
    except EditError:
        pass
    return {"video_kbps": vk}


def loudness(path):
    r = subprocess.run([find_ffmpeg(), "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    m = re.findall(r"I:\s+(-?[\d\.]+) LUFS", r.stderr)
    return float(m[-1]) if m else None


def export_check(path, max_mb=20.0):
    """Hard checks before a clip may enter the review queue."""
    p = probe(path)
    issues = []
    if (p["w"], p["h"]) != (W, H):
        issues.append(f"resolution {p['w']}x{p['h']} (needs 1080x1920)")
    mb = p["size"] / 1024 / 1024
    if mb > max_mb:
        issues.append(f"file {mb:.1f} MB (max {max_mb})")
    if not (5 <= p["dur"] <= 61):
        issues.append(f"length {p['dur']:.1f}s (Shorts need 5-60s)")
    if not p["audio"]:
        issues.append("no audio track")
    lu = loudness(path) if p["audio"] else None
    if lu is not None and not (-17.5 <= lu <= -11):
        issues.append(f"loudness {lu:.1f} LUFS (target -14)")
    return {"ok": not issues, "issues": issues, "width": p["w"], "height": p["h"], "mb": round(mb, 2),
            "seconds": round(p["dur"], 1), "lufs": lu}


def frame_grabs(path, out_png, n=6):
    """Contact sheet for self-review / previews."""
    p = probe(path)
    fps = n / max(p["dur"], 1)
    ff(["-i", path, "-vf", f"fps={fps:.4f},scale=270:480,tile={n}x1", "-frames:v", "1", out_png])
    return out_png


def self_review(path, words_expected=True, work=None):
    """Look at our own output: export rules + black frames + long silences + frozen video. Returns issues + fixes."""
    chk = export_check(path)
    issues = list(chk["issues"])
    fixes = []
    r = subprocess.run([find_ffmpeg(), "-hide_banner", "-nostats", "-i", str(path), "-vf",
                        "blackdetect=d=0.4:pix_th=0.08,freezedetect=n=0.002:d=2.5", "-af", "silencedetect=n=-45dB:d=3",
                        "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    blacks = re.findall(r"black_start:([\d\.]+) black_end:([\d\.]+)", r.stderr)
    for a, b in blacks:
        if float(a) < 0.5:
            issues.append(f"starts with black ({a}-{b}s)")
            fixes.append({"op": "trim", "args": {"start": float(b)}})
        else:
            issues.append(f"black frames {a}-{b}s")
    if "freeze_start" in r.stderr and r.stderr.count("freeze_start") > 2:
        issues.append("video looks frozen in several places (check the source)")
    sil = re.findall(r"silence_start: ([\d\.]+)", r.stderr)
    if sil:
        issues.append(f"{len(sil)} long silence(s) > 3s")
        fixes.append({"op": "jumpcut", "args": {"min_silence": 0.6}})
    if any("loudness" in i for i in issues):
        fixes.append({"op": "export", "args": {}})
    if any("MB" in i or "resolution" in i for i in issues):
        fixes.append({"op": "export", "args": {"max_mb": 18}})
    return {"ok": not issues, "issues": issues, "fixes": fixes, "check": chk}


def run_op(name, src, dst, args=None, work=None, user_dir=None):
    if name not in OPS:
        raise EditError(f"unknown edit '{name}'. Edits: " + ", ".join(sorted(OPS)))
    allowed = set(OPS[name]["schema"]) | {"work", "user_dir"}
    clean = {k: v for k, v in (args or {}).items() if k in allowed and v is not None}
    clean["work"] = str(work or Path(dst).parent)
    clean["user_dir"] = user_dir
    res = OPS[name]["fn"](str(src), str(dst), **clean) or {}
    return res


def tool_schema():
    """Compact JSON description of every edit, for the AI."""
    return {k: {"doc": v["doc"], "args": sorted(v["schema"])} for k, v in OPS.items()}
