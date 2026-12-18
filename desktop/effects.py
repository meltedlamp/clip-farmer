"""Optional 'villain arc' / 'horror meme' looks for a finished 1080x1920 Short (pure ffmpeg, no outside media,
no music). Done as a second pass on the rendered Short so the existing clipper render is untouched.

Each style: colour grade + vignette, a punch-in zoom with camera shake around the loudest moment, a short
flash, and a big meme caption. All built only from ffmpeg filters, so there is nothing copyrighted added."""
import os
import subprocess
from pathlib import Path

W, H = 1080, 1920

STYLES = {
    "villain": {
        "grade": "eq=contrast=1.18:saturation=1.35:brightness=-0.05,colorbalance=rs=0.28:gs=-0.10:bs=-0.12:rm=0.15:gm=-0.05:bm=-0.08,vignette=PI/4",
        "flash": "red@0.38",
        "caption": "VILLAIN ARC ACTIVATED",
        "end_caption": "NO MERCY",
        "text_color": "white",
        "border": "red",
        "zoom": 0.22,
        "shake": 14,
    },
    "horror": {
        "grade": "eq=contrast=1.25:saturation=0.45:brightness=-0.08:gamma=0.9,colorbalance=rs=-0.05:gs=0.08:bs=0.12,noise=alls=18:allf=t,vignette=PI/3.5",
        "flash": "white@0.55",
        "caption": "HE IS NOT OKAY",
        "end_caption": "RUN.",
        "text_color": "white",
        "border": "black",
        "zoom": 0.28,
        "shake": 18,
    },
}


def font_file():
    cands = [r"C:\Windows\Fonts\impact.ttf", r"C:\Windows\Fonts\arialbd.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
             "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
    for c in cands:
        if os.path.exists(c):
            return c
    return None


def _ff_path(p):
    # ffmpeg filter args: forward slashes, escape the drive colon
    return p.replace("\\", "/").replace(":", "\\:")


def _txt(s):
    s = "".join(ch for ch in s if ord(ch) < 0x2000)       # drawtext fonts have no emoji
    for a, b in (("\\", "\\\\"), (":", "\\:"), ("'", "\u2019"), ("%", "\\%"), (",", "\\,")):
        s = s.replace(a, b)
    return s.strip()[:40]


def _fs(text, biggest):
    # keep the caption inside the 1080 px width (bold fonts are about 0.68 x size per letter)
    n = max(1, len(text.replace("\\", "")))
    return max(44, min(biggest, int(980 / (0.68 * n))))


def build_filter(style, dur, peak, caption=None, end_caption=None):
    st = STYLES[style]
    z = 1.0 + st["zoom"]
    cw, ch = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    a = max(0.0, min(peak - 0.4, dur - 2.0))
    b = min(dur, a + 2.2)
    sh = st["shake"]
    x = f"(iw-{cw})/2+{sh}*sin(t*55)"
    y = f"(ih-{ch})/2+{sh}*cos(t*43)"
    font = font_file()
    fa = f":fontfile='{_ff_path(font)}'" if font else ""
    cap = _txt(caption or st["caption"])
    endc = _txt(end_caption or st["end_caption"])
    g = (f"[0:v]{st['grade']},split=2[base][zin];"
         f"[zin]crop={cw}:{ch}:x='{x}':y='{y}',scale={W}:{H}:flags=bicubic,setsar=1[zoom];"
         f"[base][zoom]overlay=0:0:enable='between(t,{a:.2f},{b:.2f})'[ov];"
         f"[ov]drawbox=x=0:y=0:w=iw:h=ih:color={st['flash']}:t=fill:enable='between(t,{a:.2f},{a + 0.18:.2f})'")
    if cap:
        g += (f",drawtext=text='{cap}'{fa}:fontsize={_fs(cap, 92)}:fontcolor={st['text_color']}:borderw=7:bordercolor={st['border']}"
              f":x=(w-text_w)/2:y=h*0.08:enable='between(t,{a:.2f},{b + 1.2:.2f})'")
    if endc and dur > 6:
        e0 = max(b + 1.3, dur - 2.2)
        g += (f",drawtext=text='{endc}'{fa}:fontsize={_fs(endc, 110)}:fontcolor={st['text_color']}:borderw=8:bordercolor={st['border']}"
              f":x=(w-text_w)/2:y=h*0.42:enable='gte(t,{e0:.2f})'")
    g += ",format=yuv420p[v]"
    return g, a


def loudest_second(ffmpeg, path, dur):
    try:
        import numpy as np
        p = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                           capture_output=True, timeout=300)
        pcm = np.frombuffer(p.stdout, dtype=np.int16).astype(np.float32) / 32768.0
        sec = len(pcm) // 8000
        if sec < 3:
            return dur * 0.4
        x = pcm[: sec * 8000].reshape(sec, 8000)
        rms = np.sqrt((x ** 2).mean(axis=1) + 1e-10)
        lo = 1 if sec > 4 else 0
        hi = max(lo + 1, sec - 2)
        return float(lo + int(np.argmax(rms[lo:hi])))
    except Exception:
        return dur * 0.4


def apply(ffmpeg, src, dst, style, dur, peak=None, caption=None, end_caption=None, crf=23):
    if style not in STYLES:
        raise ValueError(f"unknown effect '{style}' (use villain, horror or none)")
    if peak is None:
        peak = loudest_second(ffmpeg, src, dur)
    graph, at = build_filter(style, dur, peak, caption, end_caption)
    tmp = Path(str(dst) + ".fx.mp4")
    cmd = [ffmpeg, "-y", "-v", "error", "-i", str(src), "-filter_complex", graph, "-map", "[v]", "-map", "0:a?",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-c:a", "copy", "-movflags", "+faststart", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    if r.returncode != 0 or not tmp.exists():
        raise RuntimeError("effect render failed: " + (r.stderr or "")[-400:])
    tmp.replace(dst)
    return {"style": style, "punch_in_at": round(at, 1)}
