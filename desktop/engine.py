r"""Clip Farmer v2 smart clip engine.

  analyze(source)  -> audio loudness curve, motion/scene changes, faces, word-level transcript (faster-whisper),
                      content-type guess, per-second "moment score", meme beats
  pick_windows()   -> best non-overlapping 15-60 s windows (per content type, tuned by lessons + trends)
  make_clip()      -> layout (split facecam / PiP / podcast speaker-switch / face crop / blur fill) -> jump cuts ->
                      meme beats (zoom punch, shake, freeze, replay, stickers, SFX) -> word-by-word captions + hook ->
                      watermark -> export (1080x1920, <20 MB, -14 LUFS) -> self-review + fix loop
Everything runs locally on the CPU with free tools (ffmpeg, OpenCV, faster-whisper).
"""
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

import numpy as np

import editkit as E
import streamlayout as SL

HERE = Path(__file__).resolve().parent
CTYPES = {
    "stream": "Livestream with facecam (gaming / just chatting)",
    "gaming": "Gaming video without facecam",
    "podcast": "Podcast / interview (1-2 speakers)",
    "irl": "IRL stream / vlog",
    "tutorial": "Tutorial / explainer / screen recording",
    "sports": "Sports / commentary / highlights",
    "general": "Long YouTube video (anything else)",
}
# weights: audio loudness, motion/scene, speech/keywords ; clip length (min, target, max)
TYPE_RULES = {
    "stream":   {"w": (0.38, 0.22, 0.40), "len": (18, 32, 50), "layout": "split", "jumpcut": False},
    "gaming":   {"w": (0.35, 0.45, 0.20), "len": (15, 26, 45), "layout": "fill_zoom", "jumpcut": False},
    "podcast":  {"w": (0.25, 0.05, 0.70), "len": (25, 42, 58), "layout": "speaker", "jumpcut": True},
    "irl":      {"w": (0.40, 0.20, 0.40), "len": (18, 30, 50), "layout": "face_crop", "jumpcut": True},
    "tutorial": {"w": (0.10, 0.20, 0.70), "len": (25, 40, 58), "layout": "fill", "jumpcut": True},
    "sports":   {"w": (0.50, 0.35, 0.15), "len": (15, 24, 40), "layout": "fill_zoom", "jumpcut": False},
    "general":  {"w": (0.35, 0.20, 0.45), "len": (20, 35, 55), "layout": "face_crop", "jumpcut": True},
}
HYPE = {
    "oh my god": 3, "no way": 3, "let's go": 3, "lets go": 3, "what the": 2.5, "bro": 1, "yo": 0.7, "insane": 2,
    "crazy": 2, "clutch": 3, "holy": 2, "wait": 1.2, "what": 1, "no no": 2.5, "nah": 1.2, "bruh": 2, "dude": 1,
    "i'm dead": 2.5, "i died": 2.5, "run": 1.2, "help": 1.5, "scream": 2, "laugh": 1, "haha": 1.5, "lmao": 2,
    "chat": 0.6, "goat": 1.5, "gg": 1.5, "yes": 1, "oh": 0.6, "wow": 1.5, "unbelievable": 2.5, "never": 1,
}
STORY = {"the craziest": 3, "i swear": 2, "story": 1.5, "never told": 3, "the truth": 2, "secret": 2.5,
         "here's the thing": 2, "the problem is": 1.5, "honestly": 1, "the reason": 1.5, "nobody": 1.5,
         "biggest mistake": 3, "million": 1.5, "the moment": 1.5, "imagine": 1.5, "plot twist": 2}
TUTOR = {"here's how": 3, "the trick": 3, "step": 1.5, "secret": 2.5, "the best way": 2.5, "most people": 2.5,
         "mistake": 2, "tip": 2, "hack": 2.5, "you need to": 1.5, "make sure": 1.2, "instead of": 1.5, "pro tip": 3}
SPORT = {"goal": 3, "what a": 2.5, "unbelievable": 3, "incredible": 2.5, "he scores": 3, "save": 2, "wow": 2}
PROFANITY = ["fuck", "fucking", "fucked", "motherfucker", "shit", "bitch", "nigga", "nigger", "cunt", "dick", "pussy",
             "asshole", "bastard", "faggot", "retard", "whore", "slut"]
_PROF_RE = re.compile(r"\b(" + "|".join(sorted((re.escape(w) for w in PROFANITY), key=len, reverse=True)) + r")(s|es|ing|ed|er|ers|ty|y|head|heads)?\b", re.I)


def clean_text(text):
    """Star out strong profanity in public text (titles, hooks, descriptions): fuck -> f**k."""
    if not text:
        return text
    def star(m):
        w = m.group(0)
        return w[0] + "*" * max(1, len(w) - 2) + w[-1] if len(w) > 2 else w[0] + "*"
    return _PROF_RE.sub(star, text)


BEATS = {   # meme sense: transcript cue -> beat kind
    "fail": ["no no", "i died", "i'm dead", "oh no", "noo", "why would", "what did i", "i'm so bad", "i'm trash", "it's over"],
    "clutch": ["let's go", "lets go", "clutch", "yes yes", "we won", "i did it", "one hp", "1 hp", "gg"],
    "flex": ["too easy", "easy", "light work", "ez", "i'm the best", "nobody can"],
    "shock": ["what the", "oh my god", "no way", "bro what", "what is that", "are you serious", "holy"],
    "scared": ["jumpscare", "i'm scared", "ahh", "what was that", "get away"],
    "irony": ["plot twist", "turns out", "of course", "classic", "as expected", "obviously not"],
    "cringe": ["awkward", "cringe", "um um", "that's embarrassing"],
    "laugh": ["haha", "hahaha", "lmao", "i can't", "i'm crying", "bro stop"],
    "roast": ["ratio", "you're trash", "you're bad", "skill issue", "get good", "emotional damage"],
}
MEME_RECIPES = {  # beat -> list of (edit, args) ; level 1 uses the first item only
    "impact": [("shake", {"intensity": 18, "dur": 0.45}), ("sfx", {"name": "boom", "gain_db": -9}), ("zoom_punch", {"scale": 1.25, "dur": 1.0})],
    "fail": [("freeze_frame", {"duration": 1.1, "grade": "bw", "text": "BRUH"}), ("sfx", {"name": "sad_trombone", "gain_db": -10})],
    "clutch": [("replay", {"speed": 0.5, "label": "REPLAY"}), ("sticker", {"name": "clutch_text"}), ("sfx", {"name": "air_horn", "gain_db": -14})],
    "flex": [("sticker", {"name": "too_easy"}), ("sfx", {"name": "ding", "gain_db": -12})],
    "shock": [("zoom_punch", {"scale": 1.35, "dur": 1.2}), ("sticker", {"name": "mind_blown"}), ("sfx", {"name": "boom", "gain_db": -10})],
    "scared": [("shake", {"intensity": 24, "dur": 0.6}), ("sticker", {"name": "scream"})],
    "irony": [("sticker", {"name": "plot_twist"}), ("sfx", {"name": "record_scratch", "gain_db": -10})],
    "cringe": [("sticker", {"name": "flushed"}), ("sfx", {"name": "crickets", "gain_db": -12})],
    "laugh": [("sticker", {"name": "skull"}), ("zoom_punch", {"scale": 1.15, "dur": 1.0})],
    "roast": [("sticker", {"name": "emotional_damage"}), ("sfx", {"name": "boom", "gain_db": -10})],
    "pause": [("sticker", {"name": "moai"}), ("sfx", {"name": "crickets", "gain_db": -14})],
}


def say_nothing(*a, **k):
    pass


# ================================================================== analysis
def _pcm(src, sr=8000, a=None, b=None):
    args = [E.find_ffmpeg(), "-v", "error"]
    if a is not None:
        args += ["-ss", f"{a:.2f}"]
    args += ["-i", str(src)]
    if b is not None:
        args += ["-t", f"{b - (a or 0):.2f}"]
    args += ["-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    r = subprocess.run(args, capture_output=True, timeout=3600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return np.frombuffer(r.stdout, dtype=np.float32)


def loudness_curve(src, step=0.5):
    x = _pcm(src)
    n = int(8000 * step)
    if len(x) < n:
        return np.array([-60.0])
    k = len(x) // n
    rms = np.sqrt(np.mean(x[:k * n].reshape(k, n) ** 2, axis=1) + 1e-10)
    return 20 * np.log10(rms + 1e-9)


def motion_curve(src, fps=2):
    r = subprocess.run([E.find_ffmpeg(), "-v", "error", "-i", str(src), "-vf", f"fps={fps},scale=64:36,format=gray",
                        "-f", "rawvideo", "-"], capture_output=True, timeout=3600,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    f = np.frombuffer(r.stdout, dtype=np.uint8)
    n = len(f) // (64 * 36)
    if n < 2:
        return np.zeros(1), []
    fr = f[:n * 64 * 36].reshape(n, 36, 64).astype(np.float32)
    d = np.concatenate([[0], np.mean(np.abs(np.diff(fr, axis=0)), axis=(1, 2))])
    thr = max(18.0, float(np.mean(d) + 3 * np.std(d)))
    cuts = [i / fps for i in range(1, n) if d[i] > thr]
    return d, cuts


def sample_frames(src, times, width=640):
    import cv2
    out = []
    for t in times:
        p = subprocess.run([E.find_ffmpeg(), "-v", "error", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1",
                            "-vf", f"scale={width}:-2", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True,
                           timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if p.stdout:
            img = cv2.imdecode(np.frombuffer(p.stdout, np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                out.append(img)
    return out


_CASC = []


def _faces(img):
    import cv2
    if not _CASC:
        _CASC.extend(cv2.CascadeClassifier(cv2.data.haarcascades + n) for n in
                     ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml"))
    g = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    H0, W0 = g.shape
    found = []
    for cc in _CASC:
        for (x, y, w, h) in cc.detectMultiScale(g, scaleFactor=1.1, minNeighbors=6, minSize=(int(W0 * 0.035),) * 2):
            found.append(((x + w / 2) / W0, (y + h / 2) / H0, w / W0, h / H0))
    return found


def face_clusters(src, dur, n=12):
    """Stable faces across sampled frames -> list of clusters {cx,cy,fw,fh,hits} sorted by hits."""
    frames = sample_frames(src, [max(0.2, dur * (i + 0.5) / n) for i in range(n)])
    dets = []
    for fi, img in enumerate(frames):
        for f in _faces(img):
            dets.append((fi,) + f)
    clusters = []
    for d in dets:
        for c in clusters:
            if abs(c["cx"] - d[1]) < 0.08 and abs(c["cy"] - d[2]) < 0.12:
                c["m"].append(d)
                break
        else:
            clusters.append({"cx": d[1], "cy": d[2], "m": [d]})
    out = []
    for c in clusters:
        m = c["m"]
        hits = len({x[0] for x in m})
        out.append({"cx": float(np.median([x[1] for x in m])), "cy": float(np.median([x[2] for x in m])),
                    "fw": float(np.median([x[3] for x in m])), "fh": float(np.median([x[4] for x in m])),
                    "hits": hits, "of": max(1, len(frames))})
    out.sort(key=lambda c: -c["hits"])
    return [c for c in out if c["hits"] / max(1, len(frames)) >= 0.3]


def find_facecam(src):
    """Facecam box as fractions {x,y,w,h} (a small, stable face = webcam overlay) or None."""
    p = E.probe(src)
    cl = face_clusters(src, p["dur"], n=10)
    for c in cl:
        if c["fw"] <= 0.25:
            bw = min(1.0, c["fw"] * 3.2)
            bh = min(1.0, bw * p["w"] / p["h"] * (768 / 1080))
            x = min(max(0.0, c["cx"] - bw / 2), 1 - bw)
            y = min(max(0.0, c["cy"] - bh / 2 + bh * 0.05), 1 - bh)
            return {"x": x, "y": y, "w": bw, "h": bh}
    return None


_WHISPER = {}


def transcribe_words(src, model="small", a=None, b=None, language=None, say=say_nothing, vad=True):
    """Word timestamps via faster-whisper (CPU int8). Returns (words, segments, language)."""
    try:
        from faster_whisper import WhisperModel
    except Exception:
        say("   (faster-whisper not installed: no transcript)")
        return [], [], None
    audio = _pcm(src, sr=16000, a=a, b=b)          # decode with ffmpeg ourselves (no PyAV dependency issues)
    if len(audio) < 16000:
        return [], [], None
    try:
        if model not in _WHISPER:
            _WHISPER[model] = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=max(2, (os.cpu_count() or 4) - 1))
        segs, info = _WHISPER[model].transcribe(audio, language=language, vad_filter=vad, beam_size=1,
                                                word_timestamps=True, condition_on_previous_text=False)
        words, out_segs = [], []
        off = a or 0.0
        for s in segs:
            out_segs.append({"s": s.start + off, "e": s.end + off, "text": s.text.strip()})
            for w in (s.words or []):
                t = w.word.strip()
                if t:
                    words.append({"w": t, "s": w.start + off, "e": w.end + off, "p": round(w.probability, 2)})
        return words, out_segs, info.language
    except Exception as ex:
        say(f"   (whisper error: {ex})")
        return [], [], None


def detect_type(p, faces, speech_ratio, motion_level, title=""):
    t = (title or "").lower()
    kw = [("podcast", ["podcast", "interview", "episode", " ep ", "ep.", "talks", "conversation", "show #"]),
          ("tutorial", ["tutorial", "how to", "guide", "explained", "tips", "course", "learn", "lesson"]),
          ("sports", ["highlights", "goal", " vs ", "match", "nba", "nfl", "fifa", "ipl", "cricket", "football", "ufc"]),
          ("irl", ["irl", "vlog", "day in", "travel", "walk", "street"]),
          ("stream", ["stream", "live", "twitch", "kick", "vod"])]
    t = " " + re.sub(r"[_\-.]+", " ", t) + " "
    small_cam = [f for f in faces if f["fw"] <= 0.22]
    for ct, words in kw:
        if any((" " + w.strip() + " ") in t if w.strip().isalpha() else w in t for w in words):
            if ct == "irl" and small_cam and not [f for f in faces if f["fw"] > 0.22] and motion_level > 1.5:
                return "stream", "title says irl, but the video is a small facecam over a screen"
            if ct == "stream" and not any(f["fw"] <= 0.25 for f in faces):
                return "gaming" if motion_level > 6 else "irl", f"title says '{ct}' but no small facecam"
            return ct, f"title mentions {ct}"
    small = [f for f in faces if f["fw"] <= 0.22]
    big = [f for f in faces if f["fw"] > 0.22]
    if small and motion_level > 3:
        return "stream", "small stable face over moving gameplay = facecam stream"
    if len(faces) >= 2 and speech_ratio > 0.5 and motion_level < 8:
        return "podcast", "two stable faces + lots of talking"
    if big and speech_ratio > 0.55 and motion_level < 6:
        return "podcast", "one big face, mostly talking"
    if big:
        return "irl", "big face on camera"
    if not faces and speech_ratio > 0.5 and motion_level < 4:
        return "tutorial", "no face, steady screen, lots of talking"
    if not faces and motion_level >= 4:
        return "gaming", "no face, lots of motion"
    return "general", "no strong signal"


def _kw_score(text, table):
    t = " " + text.lower() + " "
    return sum(v * t.count(k) for k, v in table.items())


def analyze(src, ctype="auto", title="", model="small", say=say_nothing, trend_terms=(), weights=None,
            lessons=None, max_transcribe=900, tune=None, meta=None):
    """Score every second of the source. Returns a dict used by pick_windows/make_clip."""
    p = E.probe(src)
    dur = p["dur"]
    say(f"Analyzing {dur / 60:.1f} min of video…")
    db = loudness_curve(src) if p["audio"] else np.full(int(dur * 2) + 1, -60.0)
    mot, cuts = motion_curve(src)
    faces = face_clusters(src, dur)
    say(f"Found {len(faces)} stable face(s), {len(cuts)} scene changes")
    # transcript: whole thing if short, else the loudest/most active regions only
    words, segs, lang = [], [], None
    if dur <= max_transcribe:
        say("Transcribing speech (local whisper)…")
        words, segs, lang = transcribe_words(src, model=model, say=say)
    else:
        prelim = _curve_score(db, mot, dur, (0.6, 0.4, 0.0))
        regions = _top_regions(prelim, dur, n=6, span=90)
        say(f"Long video: transcribing the {len(regions)} most active parts…")
        for a, b in regions:
            w, s, lang = transcribe_words(src, model=model, a=a, b=b, say=say)
            words += w
            segs += s
    talk = sum(w["e"] - w["s"] for w in words)
    speech_ratio = min(1.0, talk / max(dur, 1) * 1.6) if dur <= max_transcribe else 0.6
    motion_level = float(np.median(mot)) if len(mot) else 0
    if ctype in (None, "", "auto"):
        ctype, why = detect_type(p, faces, speech_ratio, motion_level, title)
    else:
        why = "chosen by you"
    say(f"Content type: {ctype} ({why})")
    rules = dict(TYPE_RULES.get(ctype, TYPE_RULES["general"]))
    if tune:                                   # lessons learned from reviews (bounded, 2+ signals each)
        import learn
        tw, tl = learn.apply_to_engine(rules["w"], rules["len"], tune)
        if (tw, tl) != (tuple(rules["w"]), tuple(rules["len"])):
            say(f"Applying what I've learned: weights {tuple(rules['w'])}→{tw}, length {tuple(rules['len'])}→{tuple(round(x) for x in tl)}")
        rules["w"], rules["len"] = tw, tuple(tl)
    # stream layout: gaming (facecam over gameplay -> split) vs single screen (one camera scene -> one tracked crop)
    sl = None
    if ctype in ("stream", "irl", "general", "gaming") and p["w"] >= p["h"]:
        try:
            sl = SL.classify(src, categories=(meta or {}).get("categories"), title=title, ffmpeg=E.find_ffmpeg(), dur=dur)
            fc = sl.get("facecam")
            if fc:
                sl["facecam"] = dict(fc, cx=fc["x"] + fc["w"] / 2, cy=fc["y"] + fc["h"] / 2, fw=fc["w"] / 3.2, fh=fc["h"] / 3.2)
            say(f"Stream layout: {sl['stream_layout']} ({sl['reasons'][-1].replace('verdict: ', '')})")
        except Exception as ex:
            say(f"   (layout classifier failed: {ex})")
            sl = None
    if sl and ctype in ("stream", "irl", "general"):
        if sl["stream_layout"] == "gaming" and sl.get("facecam"):
            rules["layout"] = "split"
            faces = [dict(sl["facecam"], hits=len(faces))] + [f for f in faces if f["fw"] > 0.25]
        else:
            rules["layout"] = "track"
    elif sl and ctype == "gaming" and sl["stream_layout"] == "gaming" and sl.get("facecam"):
        rules["layout"] = "split"
    wts = list(weights or rules["w"])
    # text score per second
    n = int(math.ceil(dur)) + 1
    txt = np.zeros(n)
    table = dict(HYPE)
    if ctype == "podcast" or ctype == "general":
        table.update(STORY)
    if ctype == "tutorial":
        table = dict(TUTOR)
    if ctype == "sports":
        table.update(SPORT)
    for tt in trend_terms or []:
        table[str(tt).lower()] = table.get(str(tt).lower(), 0) + 2.0
    for s in segs:
        sc = _kw_score(s["text"], table)
        sc += s["text"].count("!") * 0.5 + (0.6 if "?" in s["text"] else 0)
        for i in range(int(s["s"]), min(n, int(s["e"]) + 1)):
            txt[i] += sc / max(1.0, s["e"] - s["s"]) * 2
    # words per second (energy of speech)
    wps = np.zeros(n)
    for w in words:
        i = int(w["s"])
        if i < n:
            wps[i] += 1
    txt = txt + 0.25 * np.clip(wps - 2, 0, 4)
    beats = find_beats(words, db, dur)
    for bt in beats:                       # a meme-worthy beat is a strong moment signal too
        i = int(bt["t"])
        if i < n:
            txt[i:min(n, i + 3)] += 2.5 if bt["kind"] != "impact" else 1.5
    score = _curve_score(db, mot, dur, wts, txt)
    return {"src": str(src), "probe": p, "dur": dur, "ctype": ctype, "why": why, "faces": faces,
            "facecam": (sl["facecam"] if sl and sl["stream_layout"] == "gaming" and sl.get("facecam") else next((f for f in faces if f["fw"] <= 0.25), None))
            if not (sl and sl["stream_layout"] == "single" and ctype in ("stream", "irl", "general")) else None,
            "stream_layout": sl, "cuts": cuts, "words": words,
            "segments": segs, "language": lang, "score": score.tolist(), "db": db.tolist(), "weights": wts,
            "rules": rules, "beats": beats, "speech_ratio": round(speech_ratio, 2), "motion": round(motion_level, 2),
            "title": title}


def _z(x):
    x = np.asarray(x, dtype=np.float64)
    if len(x) == 0 or np.std(x) < 1e-6:
        return np.zeros_like(x)
    return (x - np.median(x)) / (np.std(x) + 1e-6)


def _resample(x, n):
    if len(x) == 0:
        return np.zeros(n)
    idx = np.linspace(0, len(x) - 1, n)
    return np.interp(idx, np.arange(len(x)), x)


def _curve_score(db, mot, dur, w, txt=None):
    n = int(math.ceil(dur)) + 1
    a = _resample(db, n)
    # loudness spikes relative to the local level matter more than absolute volume
    k = 15
    local = np.convolve(np.pad(a, (k, k), mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), mode="valid")   # same length even for clips shorter than the window
    spike = np.clip(a - local, 0, None)
    s_audio = 0.6 * _z(a) + 0.8 * _z(spike)
    s_mot = _z(_resample(mot, n))
    s_txt = _z(txt) if txt is not None else np.zeros(n)
    sc = w[0] * s_audio + w[1] * s_mot + w[2] * s_txt
    return np.convolve(sc, np.ones(3) / 3, mode="same")


def _top_regions(score, dur, n=6, span=90):
    sc = np.array(score, dtype=float)
    out = []
    for _ in range(n):
        i = int(np.argmax(sc))
        if sc[i] < -1e8:
            break
        a, b = max(0, i - span // 2), min(dur, i + span // 2)
        out.append((a, b))
        sc[max(0, int(a) - span // 2):int(b) + span // 2] = -1e9
    return sorted(out)


def find_beats(words, db, dur):
    """Meme sense: where a meme-style edit fits (from transcript cues + sudden loud moments + awkward pauses)."""
    beats = []
    text_words = [w["w"].lower().strip(".,!?\"'") for w in words]
    for kind, cues in BEATS.items():
        for cue in cues:
            cw = cue.split()
            for i in range(len(text_words) - len(cw) + 1):
                if text_words[i:i + len(cw)] == cw:
                    beats.append({"t": words[i]["s"], "end": words[i + len(cw) - 1]["e"], "kind": kind, "cue": cue})
    a = np.asarray(db)
    imp = []
    p90 = np.percentile(a, 90) if len(a) else 0
    for i in range(2, len(a)):
        jump = a[i] - min(a[i - 2:i])
        if jump > 12 and a[i] > p90:
            imp.append((jump, i))
    imp.sort(reverse=True)
    for jump, i in imp[:max(2, int(dur / 40))]:          # only the strongest spikes (about 1 per 40 s)
        beats.append({"t": i * 0.5, "end": i * 0.5 + 0.5, "kind": "impact", "cue": f"+{jump:.0f} dB spike"})
    for j in range(1, len(words)):
        gap = words[j]["s"] - words[j - 1]["e"]
        if 1.4 <= gap <= 4 and words[j - 1]["w"].rstrip()[-1:] in "?.":
            beats.append({"t": words[j - 1]["e"] + 0.2, "end": words[j]["s"], "kind": "pause", "cue": f"{gap:.1f}s silence"})
    beats.sort(key=lambda b: b["t"])
    dedup = []
    for b in beats:
        if not dedup or b["t"] - dedup[-1]["t"] > 2.0:
            dedup.append(b)
    return dedup


def pick_windows(an, count=3, min_len=None, max_len=None, target=None, avoid=()):
    """Best non-overlapping windows. Starts at a sentence start, ends after the payoff on a sentence end."""
    r = an["rules"]
    lo, tg, hi = r["len"]
    lo, tg, hi = max(12, min_len or lo), target or tg, min(59, max_len or hi)
    sc = np.array(an["score"], dtype=float)
    dur = an["dur"]
    segs = an["segments"]
    starts = sorted({round(s["s"], 2) for s in segs}) or list(np.arange(0, max(1, dur - lo), 2.0))
    ends = sorted({round(s["e"], 2) for s in segs})
    used = list(avoid)
    out = []
    cands = []
    for st in starts:
        for ln in (lo, (lo + tg) / 2, tg, (tg + hi) / 2, hi):
            en = st + ln
            if en > dur:
                continue
            if ends:
                nxt = [e for e in ends if en - 3 <= e <= min(st + hi, en + 6)]
                if nxt:
                    en = min(nxt, key=lambda e: abs(e - en))
            a, b = int(st), int(min(en, dur))
            if b - a < lo - 1:
                continue
            seg = sc[a:b]
            if not len(seg):
                continue
            peak = float(np.max(seg))
            pk_at = a + int(np.argmax(seg))
            # hook rule: the first 3 s must already be interesting; payoff should be inside, not in the last 1 s
            hook = float(np.mean(sc[a:min(b, a + 3)]))
            qual = 0.45 * peak + 0.35 * float(np.mean(np.sort(seg)[-max(3, len(seg) // 4):])) + 0.2 * hook
            qual -= 0.015 * abs((b - a) - tg)
            if pk_at > b - 1.5:
                qual -= 0.3
            cands.append((qual, st, en, pk_at))
    cands.sort(key=lambda c: -c[0])
    for q, st, en, pk in cands:
        if any(st < b + 3 and en > a - 3 for a, b in used):
            continue
        used.append((st, en))
        out.append({"start": round(float(st), 2), "end": round(float(en), 2), "score": round(float(q), 3), "peak": int(pk)})
        if len(out) >= count:
            break
    if not out and dur >= 8:
        out.append({"start": 0.0, "end": round(min(dur, tg), 2), "score": 0.0, "peak": 0})
    return sorted(out, key=lambda w: -w["score"])


# ================================================================== layouts
def _face_crop_box(face, p, ratio=1080 / 1920):
    ch = p["h"]
    cw = int(ch * ratio) // 2 * 2
    if cw > p["w"]:
        cw = p["w"] // 2 * 2
        ch = int(cw / ratio) // 2 * 2
    cx = face["cx"] * p["w"] if face else p["w"] / 2
    x = int(min(max(0, cx - cw / 2), p["w"] - cw)) // 2 * 2
    return cw, ch, x, (p["h"] - ch) // 2 // 2 * 2


def speaker_segments(src, a, b, faces, fps=4):
    """Active-speaker guess for 2 faces: who moves their mouth more (frame differences in the lower face box)."""
    import cv2
    p = E.probe(src)
    r = subprocess.run([E.find_ffmpeg(), "-v", "error", "-ss", f"{a:.2f}", "-i", str(src), "-t", f"{b - a:.2f}",
                        "-vf", f"fps={fps},scale=320:-2,format=gray", "-f", "rawvideo", "-"], capture_output=True,
                       timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    hh = int(round(320 * p["h"] / p["w"] / 2)) * 2
    fr = np.frombuffer(r.stdout, np.uint8)
    n = len(fr) // (320 * hh)
    if n < 3:
        return [(a, b, 0)]
    fr = fr[:n * 320 * hh].reshape(n, hh, 320).astype(np.float32)
    act = []
    for f in faces[:2]:
        x0 = int(max(0, (f["cx"] - f["fw"] / 2) * 320))
        x1 = int(min(320, (f["cx"] + f["fw"] / 2) * 320))
        y0 = int(max(0, (f["cy"]) * hh))
        y1 = int(min(hh, (f["cy"] + f["fh"] * 0.7) * hh))
        reg = fr[:, y0:max(y1, y0 + 2), x0:max(x1, x0 + 2)]
        d = np.concatenate([[0], np.mean(np.abs(np.diff(reg, axis=0)), axis=(1, 2))])
        act.append(np.convolve(d, np.ones(fps) / fps, mode="same"))
    who = np.argmax(np.stack(act), axis=0)
    segs, cur, st = [], int(who[0]), 0
    hold = int(2.0 * fps)
    for i in range(1, n):
        if who[i] != cur and i - st >= hold and np.all(who[i:i + fps] == who[i]):
            segs.append((a + st / fps, a + i / fps, cur))
            cur, st = int(who[i]), i
    segs.append((a + st / fps, b, cur))
    return segs[:14]


def track_plan(an, a, b, fps=4, say=say_nothing):
    """Single-screen layout: ONE full-height 9:16 crop that follows the main person's face smoothly.
    Returns {"mode": "track"|"fill", "xs": [(t, x_px)], "cw": px, "ch": px, "stats": {...}, "note": str}.
    Several people: the crop follows the group centre while the whole group fits; if a tight crop would cut somebody off, mode='fill'
    (whole frame over a blurred copy)."""
    p = an["probe"]
    cw = int(p["h"] * E.W / E.H) // 2 * 2
    cwf = min(1.0, cw / p["w"])
    ch = p["h"] // 2 * 2
    if cw > p["w"]:
        cw = p["w"] // 2 * 2
        ch = int(cw * E.H / E.W) // 2 * 2
    n = max(6, int((b - a) * fps))
    frames = SL.sample_frames_bgr(an["src"], n=n, width=640, ffmpeg=E.find_ffmpeg(), dur=p["dur"], start=a, end=b)
    stats = {"samples": len(frames)}
    if len(frames) < 4:
        return {"mode": "fill", "xs": [], "cw": cw, "ch": ch, "stats": stats, "note": "too few frames to track a face"}
    ts = [a + (b - a) * (i + 0.5) / len(frames) for i in range(len(frames))]
    groups = [g for g in SL.persistent_faces(frames, min_hit=0.25, relaxed=False, min_frac=0.04) if g["w"] >= 0.04][:3]
    relaxed = False
    if not groups:                                  # side-on / small faces: accept the single most persistent one
        groups = SL.persistent_faces(frames, min_hit=0.25, relaxed=True, min_frac=0.04)[:1]
        relaxed = True
    per = []                                       # per frame: list of (cx, cy, w, h) fractions
    for img in frames:
        H0, W0 = img.shape[:2]
        fs = SL.faces_in(img, min_frac=0.04, relaxed=relaxed)
        per.append([((x + w / 2) / W0, (y + h / 2) / H0, w / W0, h / H0) for x, y, w, h in fs])
    stats["people"] = len(groups)
    if not groups:
        return {"mode": "fill", "xs": [], "cw": cw, "ch": ch, "stats": stats, "note": "no face found to follow -> blurred fill of the whole frame"}
    main = groups[0]
    # group span of everyone who is visible a good part of the time
    people = [g for g in groups if g["hits"] >= 0.4 or g is main]
    lo = min(g["cx"] - g["w"] / 2 for g in people)
    hi = max(g["cx"] + g["w"] / 2 for g in people)
    stats["group_span"] = round(hi - lo, 3)
    stats["crop_frac"] = round(cwf, 3)
    if len(people) > 1 and (hi - lo) > cwf - 0.06:
        return {"mode": "fill", "xs": [], "cw": cw, "ch": ch, "stats": stats,
                "note": f"{len(people)} people are {int((hi - lo) * 100)}% of the frame wide, a tight {int(cwf * 100)}% crop would cut someone off -> blurred fill of the whole frame"}
    # raw target per frame: follow the group centre when several, else the face nearest to the previous position
    cur = main["cx"]
    raw, seen = [], []
    for fs in per:
        if len(people) > 1:
            cs = [f for f in fs if any(abs(f[0] - g["cx"]) < 0.08 for g in people)]
            if cs:
                l2, h2 = min(f[0] - f[2] / 2 for f in cs), max(f[0] + f[2] / 2 for f in cs)
                cur = (l2 + h2) / 2
                raw.append(cur); seen.append(True); continue
        else:
            near = [f for f in fs if abs(f[0] - cur) < 0.12 and abs(f[1] - main["cy"]) < 0.25]
            if near:
                f = max(near, key=lambda q: q[2])
                cur = f[0]
                raw.append(cur); seen.append(True); continue
        raw.append(None); seen.append(False)
    idx = [i for i, v in enumerate(raw) if v is not None]
    if not idx:
        return {"mode": "fill", "xs": [], "cw": cw, "ch": ch, "stats": stats, "note": "lost the face in every frame"}
    xs = np.interp(range(len(raw)), idx, [raw[i] for i in idx])      # hold / interpolate where the detector lost the face
    k = 5                                                           # median filter against detector jumps
    pad = np.pad(xs, (k // 2, k // 2), mode="edge")
    xs = np.array([np.median(pad[i:i + k]) for i in range(len(xs))])
    # smooth follow: dead zone (no movement for small drift) + capped speed + low pass, so the crop glides instead of jittering
    pos = float(xs[0])
    dead, max_step, gain = 0.035, 0.012, 0.28          # fractions of frame width (per 1/fps s)
    sm = []
    for t_i in xs:
        d = float(t_i) - pos
        if abs(d) > dead:
            pos += float(np.clip((abs(d) - dead * 0.5) * gain, 0, max_step)) * (1 if d > 0 else -1)
        sm.append(pos)
    sm = np.convolve(np.pad(sm, (2, 2), mode="edge"), np.ones(5) / 5, mode="valid")
    half = cwf / 2
    ctr = np.clip(sm, half, 1 - half)
    # numbers for the face gate: face box (when seen) or the interpolated position (when lost) vs the crop window
    cut = out = 0
    sizes = [f[2] for fs in per for f in fs if abs(f[0] - main["cx"]) < 0.12] or [main["w"]]
    mw = float(np.median(sizes))
    for i in range(len(raw)):
        c = float(ctr[i])
        fx = float(xs[i])
        fwid = mw
        l_, r_ = fx - fwid / 2, fx + fwid / 2
        if l_ < c - half + 0.005 or r_ > c + half - 0.005 or l_ < 0.0 or r_ > 1.0:
            cut += 1
    stats.update(detected=int(sum(seen)), lost_ratio=round(1 - sum(seen) / len(seen), 2), cut_ratio=round(cut / len(raw), 3),
                 face_w=round(mw, 3))
    stats["out_ratio"] = stats["cut_ratio"]
    step = np.abs(np.diff(ctr)) * p["w"] * fps
    stats["jitter_px_per_s"] = round(float(np.mean(step)), 1) if len(step) else 0.0
    stats["max_speed_px_per_s"] = round(float(np.max(step)), 1) if len(step) else 0.0
    xs_px = [(float(t - a), float(c * p["w"] - cw / 2)) for t, c in zip(ts, ctr)]
    xs_px = [(t, float(min(max(0, x), p["w"] - cw))) for t, x in xs_px]
    return {"mode": "track", "xs": xs_px, "cw": cw, "ch": ch, "stats": stats,
            "note": f"following {'the group' if len(people) > 1 else 'the face'} ({len(people)} person(s)), crop {int(cwf * 100)}% of the frame wide"}


def _x_expr(xs, step=0.5):
    """ffmpeg crop-x expression: piecewise-linear glide through the path (one keyframe per `step` seconds)."""
    if not xs:
        return "0"
    T = xs[-1][0]
    kt = [i * step for i in range(int(T / step) + 2)]
    kx = [float(np.interp(t, [q[0] for q in xs], [q[1] for q in xs])) for t in kt]
    terms = [f"{int(round(kx[0]))}"]
    for i in range(len(kt) - 1):
        d = int(round(kx[i + 1] - kx[i]))
        if d:
            terms.append(f"{d:+d}*clip((t-{kt[i]:.2f})/{step},0,1)")
    return "".join(terms)


def render_layout(an, a, b, out, mode=None, say=say_nothing):
    """Cut a..b out of the source and lay it out as 1080x1920 in one encode."""
    src = an["src"]
    p = an["probe"]
    W, H = E.W, E.H
    mode = mode or an["rules"]["layout"]
    if p["h"] > p["w"] * 1.5:                   # already vertical
        mode = "vertical"
    if mode == "split" and not an.get("facecam"):
        mode = "fill_zoom"
    if mode == "speaker" and len(an["faces"]) < 2:
        mode = "face_crop" if an["faces"] else "fill"
    if mode == "face_crop":
        mode = "track"                           # a face crop always follows the face (smoothly), never a fixed centre
    if mode == "track" and not an["faces"] and not an.get("stream_layout"):
        mode = "fill"
    tp = None
    an["last_layout"] = {"mode": mode}
    if mode == "track":
        tp = track_plan(an, a, b, say=say)
        an["last_layout"] = {"mode": tp["mode"], "track": tp["stats"], "note": tp["note"]}
        say("   " + tp["note"])
        mode = tp["mode"]
    pre = ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}"]
    vtail = f",fps={E.FPS},format=yuv420p,setsar=1"
    if mode == "vertical":
        fc = f"[0:v]scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2{vtail}[v]"
    elif mode == "split":
        fcm = an["facecam"]
        bw = min(1.0, fcm["fw"] * 3.2)
        th, bh = 1152, 768
        fw_px = int(bw * p["w"]) // 2 * 2
        fh_px = int(fw_px * bh / W) // 2 * 2
        if fh_px > p["h"]:
            fh_px = p["h"] // 2 * 2
            fw_px = int(fh_px * W / bh) // 2 * 2
        fx = int(min(max(0, fcm["cx"] * p["w"] - fw_px / 2), p["w"] - fw_px)) // 2 * 2
        fy = int(min(max(0, fcm["cy"] * p["h"] - fh_px / 2 + fh_px * 0.05), p["h"] - fh_px)) // 2 * 2
        gw = min(p["w"], int(p["h"] * W / th) // 2 * 2)
        gh = int(gw * th / W) // 2 * 2
        gx = (p["w"] - gw) // 2
        if fx < gx + gw and fx + fw_px > gx:
            gx = 0 if fcm["cx"] > 0.5 else p["w"] - gw
        gy = (p["h"] - gh) // 2 // 2 * 2
        fc = (f"[0:v]split=2[g][f];[g]crop={gw}:{gh}:{gx // 2 * 2}:{gy},scale={W}:{th}:flags=lanczos,setsar=1[top];"
              f"[f]crop={fw_px}:{fh_px}:{fx}:{fy},scale={W}:{bh}:flags=lanczos,setsar=1[bot];"
              f"[top][bot]vstack=inputs=2{vtail}[v]")
    elif mode == "pip":
        fcm = an["facecam"] or {"cx": 0.85, "cy": 0.8, "fw": 0.1, "fh": 0.15}
        bw = min(1.0, fcm["fw"] * 3.0)
        fw_px = int(bw * p["w"]) // 2 * 2
        fh_px = int(fw_px * 0.75) // 2 * 2
        fx = int(min(max(0, fcm["cx"] * p["w"] - fw_px / 2), p["w"] - fw_px)) // 2 * 2
        fy = int(min(max(0, fcm["cy"] * p["h"] - fh_px / 2), p["h"] - fh_px)) // 2 * 2
        fc = (f"[0:v]split=3[a][b][c];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma=40,eq=brightness=-0.1[bg];"
              f"[b]scale=-2:{int(H * 0.42)},crop='min(iw,{W})':ih[fg];[c]crop={fw_px}:{fh_px}:{fx}:{fy},scale=420:-2,pad=iw+12:ih+12:6:6:color=0x39FFB6[pip];"
              f"[bg][fg]overlay=(W-w)/2:(H-h)/2[m];[m][pip]overlay=W-w-40:H-h-360{vtail}[v]")
    elif mode == "speaker":
        segs = speaker_segments(src, a, b, an["faces"])
        say(f"   podcast layout: {len(segs)} speaker shot(s)")
        parts = []
        for i, (s0, s1, fi) in enumerate(segs):
            cw, ch, x, y = _face_crop_box(an["faces"][fi], p)
            parts.append(f"[0:v]trim=start={s0 - a:.3f}:end={s1 - a:.3f},setpts=PTS-STARTPTS,crop={cw}:{ch}:{x}:{y},"
                         f"scale={W}:{H}:flags=lanczos{vtail}[p{i}]")
        fc = ";".join(parts) + ";" + "".join(f"[p{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0[v]"
    elif mode == "track":
        ex = _x_expr(tp["xs"])
        fc = f"[0:v]crop={tp['cw']}:{tp['ch']}:'{ex}':{(p['h'] - tp['ch']) // 2 // 2 * 2},scale={W}:{H}:flags=lanczos{vtail}[v]"
    else:  # fill / fill_zoom: whole frame over a blurred copy
        z = 1.3 if mode == "fill_zoom" else 1.0
        fc = (f"[0:v]split=2[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma=40,"
              f"eq=brightness=-0.1,setsar=1[bg];[b]scale={int(W * z) // 2 * 2}:-2:flags=lanczos,crop='min(iw,{W})':ih,setsar=1[fg];"
              f"[bg][fg]overlay=(W-w)/2:(H-h)/2{vtail}[v]")
    if p["audio"]:
        fc += ";[0:a]aformat=sample_rates=44100:channel_layouts=stereo[a]"
        ins = []
    else:
        fc += ";[1:a]anull[a]"
        ins = [["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]]
    args = pre + ["-i", src]
    for i in ins:
        args += i
    tmp = str(out) + ".part.mp4"
    E.ff(args + ["-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{b - a:.3f}"] + E.VENC + E.AENC + [tmp])
    os.replace(tmp, out)
    return mode


# ================================================================== the clip recipe
def plan_edits(an, win, opts, lessons_rules=None):
    """Decide which edits to do (the same plan the AI would follow from the playbook)."""
    a, b = win["start"], win["end"]
    rules0 = lessons_rules or {}
    level = max(0, min(3, int(opts.get("meme_level", 2)) + int(round(rules0.get("meme_level_delta", 0)))))
    max_beats = {0: 0, 1: 1, 2: 3, 3: 5}.get(level, 3)
    beats = [dict(x, t=x["t"] - a, end=x["end"] - a) for x in an["beats"] if a + 1.0 <= x["t"] <= b - 1.0]
    rules = lessons_rules or {}
    banned = set(rules.get("avoid_beats", []))
    beats = [x for x in beats if x["kind"] not in banned]
    pri = {"clutch": 5, "fail": 5, "shock": 4, "impact": 4, "laugh": 3, "roast": 3, "scared": 3, "flex": 2,
           "irony": 2, "pause": 2, "cringe": 1}
    beats.sort(key=lambda x: -pri.get(x["kind"], 1))
    chosen, timeline_used = [], False
    for x in beats:
        if len(chosen) >= max_beats:
            break
        if any(abs(x["t"] - c["t"]) < 3 for c in chosen):
            continue
        if level < 3 and any(c["kind"] == x["kind"] for c in chosen):
            continue        # meme sense: the same joke twice in one Short feels spammy
        if x["kind"] == "pause" and x["t"] < 3.0:
            continue        # a silence beat in the first 3 s kills the hook
        recipe = MEME_RECIPES.get(x["kind"], [])
        steps = recipe[: (1 if level == 1 else len(recipe))]
        if any(s[0] in ("freeze_frame", "replay") for s in steps):
            if timeline_used or x["kind"] in rules.get("no_timeline", []):
                steps = [s for s in steps if s[0] not in ("freeze_frame", "replay")] or [("zoom_punch", {"scale": 1.2, "dur": 1.0})]
            else:
                timeline_used = True
        chosen.append(dict(x, steps=steps))
    plan = {"beats": chosen, "jumpcut": bool(opts.get("jumpcut", an["rules"]["jumpcut"])),
            "captions": opts.get("captions", True), "caption_style": opts.get("caption_style", "bold_pop"),
            "hook": opts.get("hook", True) and rules.get("hook_on", 1) >= 0.5, "grade": opts.get("grade") or ("pop" if an["ctype"] in ("gaming", "stream", "sports") else None),
            "watermark": opts.get("watermark"), "end_card": opts.get("end_card"), "censor": opts.get("censor", "beep"),
            "punch_rhythm": an["ctype"] in ("podcast", "tutorial", "irl", "general") and level > 0}
    return plan


HOOKS = {
    "shock": ["{S} CAN'T BELIEVE THIS", "NOBODY EXPECTED THIS", "WAIT… WHAT?!"],
    "fail": ["THIS WENT SO WRONG", "{S} INSTANTLY REGRETTED THIS", "HOW DID THIS HAPPEN?!"],
    "clutch": ["WATCH TILL THE END", "{S} PULLED THIS OFF?!", "THE CLUTCH OF THE YEAR"],
    "impact": ["WAIT FOR IT…", "{S} WASN'T READY", "THIS GOT LOUD"],
    "laugh": ["{S} LOST IT", "I CAN'T STOP LAUGHING", "THIS IS SO FUNNY"],
    "scared": ["{S} GOT JUMPSCARED", "DON'T WATCH THIS ALONE"],
    "flex": ["{S} MADE IT LOOK EASY", "TOO CLEAN"],
    "roast": ["{S} GOT COOKED", "EMOTIONAL DAMAGE"],
    "pause": ["THE SILENCE SAID EVERYTHING", "AWKWARD…"],
    "irony": ["PLOT TWIST…", "OF COURSE THIS HAPPENED"],
    "cringe": ["THIS IS SO AWKWARD", "{S} WANTED TO DISAPPEAR"],
    "podcast": ["HE SAID WHAT?", "THIS TAKE IS INSANE", "NOBODY TALKS ABOUT THIS"],
    "tutorial": ["MOST PEOPLE GET THIS WRONG", "DO THIS INSTEAD", "THE TRICK NOBODY TELLS YOU"],
    "sports": ["UNREAL MOMENT", "WATCH THIS PLAY"],
    "default": ["WAIT FOR IT…", "WATCH TILL THE END"],
}


def hook_text(an, win, streamer=None):
    """Hook for the first 2 s. A real quote if it is short, clear and exciting; else a template that fits the
    biggest beat in the window (no emoji: libass draws them as boxes)."""
    words = [w for w in an["words"] if win["start"] <= w["s"] < min(win["end"], win["start"] + 20)]
    for s in an["segments"]:
        if win["start"] <= s["s"] < win["end"]:
            sc = _kw_score(s["text"], {**HYPE, **STORY, **TUTOR})
            ws = [w for w in words if s["s"] <= w["s"] <= s["e"]]
            conf = (sum(w.get("p", 0.5) for w in ws) / len(ws)) if ws else 0
            nw = len(s["text"].split())
            if sc >= 2.5 and conf >= 0.75 and 3 <= nw <= 7:
                return re.sub(r"\s+", " ", s["text"]).strip(" .,").upper()[:44]
    kinds = [b["kind"] for b in an["beats"] if win["start"] <= b["t"] <= win["end"]]
    key = kinds[0] if kinds else (an["ctype"] if an["ctype"] in HOOKS else "default")
    opts = HOOKS.get(key, HOOKS["default"])
    S = (streamer or "").upper().strip()
    if an.get("ctype") not in ("stream", "gaming", "irl", "sports"):
        S = ""      # "{S} PULLED THIS OFF" reads wrong for tutorials/podcasts; use the neutral hooks there
    pick = [o for o in opts if "{S}" in o] if S else [o for o in opts if "{S}" not in o]
    pick = pick or [o for o in opts if "{S}" not in o] or HOOKS["default"]
    i = int(win["start"]) % len(pick)
    return pick[i].replace("{S}", S)



# ================================================================== privacy + hook payoff (quality gate helpers)
_EMAIL_RE = re.compile(r"[a-z0-9][a-z0-9._%+\-]*\s*(?:@|\bat\b)\s*[a-z0-9\-]+(?:\s*(?:\.|\bdot\b)\s*[a-z]{2,6})+|"
                       r"[a-z0-9][a-z0-9._%+\-]{2,}\s*\.?\s*(?:gmail|yahoo|hotmail|outlook|icloud|proton(?:mail)?)\s*(?:\.|\bdot\b)\s*(?:com|net|in|co|org)",
                       re.I)
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s\-().]{8,}\d)(?!\d)")


def find_pii(text):
    """Email addresses / phone numbers in a transcript or caption text (also whisper's 'name .gmail .com')."""
    t = text or ""
    out = [("email", m.group(0)) for m in _EMAIL_RE.finditer(t)]
    for m in _PHONE_RE.finditer(t):
        if sum(c.isdigit() for c in m.group(0)) >= 9:
            out.append(("phone", m.group(0)))
    return out


def mask_pii_words(words):
    """Replace caption words that are part of an email/phone with "***". Returns number of words masked."""
    if not words:
        return 0
    spans, pos, parts = [], 0, []
    for w in words:
        spans.append((pos, pos + len(w["w"])))
        parts.append(w["w"])
        pos += len(w["w"]) + 1
    joined = " ".join(parts)
    hit = set()
    for rx in (_EMAIL_RE, _PHONE_RE):
        for m in rx.finditer(joined):
            if rx is _PHONE_RE and sum(c.isdigit() for c in m.group(0)) < 9:
                continue
            for i, (a, b) in enumerate(spans):
                if a < m.end() and b > m.start():
                    hit.add(i)
    for i in hit:
        words[i]["w"] = "***"
        words[i]["pii"] = True
    return len(hit)


PAYOFF_HOOK_RE = re.compile(r"WAIT FOR IT|WASN'?T READY|WATCH TILL THE END|PULLED THIS OFF|NOBODY EXPECTED|CAN'?T BELIEVE|"
                            r"THE CLUTCH OF THE YEAR|HOW DID THIS HAPPEN", re.I)
PAYOFF_KINDS = {"impact", "laugh", "shock", "fail", "clutch", "roast", "scared", "flex", "irony"}


def has_payoff(beats, after=2.0):
    """True if a real payoff beat lands after the hook is off screen."""
    return any(b.get("kind") in PAYOFF_KINDS and float(b.get("t", 0)) >= after for b in beats or [])


def dead_air_seconds(an, a, b, min_run=1.6):
    """Seconds of silence (runs of >= min_run s) inside the window a..b, from the loudness curve (0.5 s steps)."""
    db = np.asarray(an.get("db") or [])
    if not len(db):
        return 0.0
    seg = db[int(a * 2):int(b * 2)]
    if not len(seg):
        return 0.0
    thr = max(float(np.percentile(db, 10)) + 6.0, -48.0)
    quiet = seg < thr
    total, run = 0.0, 0
    for q in list(quiet) + [False]:
        if q:
            run += 1
        else:
            if run * 0.5 >= min_run:
                total += run * 0.5
            run = 0
    return total


def ensure_caption_coverage(clip, mwords, say=say_nothing, model="small", step=0.25, tol=0.35):
    """Captions must cover the whole clip wherever somebody speaks. The edited clip's own audio is re-checked: every audible stretch with no
    caption is transcribed again with the voice-activity filter OFF (it drops quiet / overlapped speech) and the missing words are merged in.
    Returns (words, report). Timeline = the edited clip (no mapping errors from cuts)."""
    D = float(E.probe(clip)["dur"])
    db = loudness_curve(clip, step=step)
    n = len(db)
    thr = max(float(np.percentile(db, 10)) + 10.0, -46.0)
    loud = db > thr

    def covered_mask(ws):
        m = np.zeros(n, bool)
        for w in ws:
            m[max(0, int((w["s"] - tol) / step)):min(n, int((w["e"] + tol) / step) + 1)] = True
        return m

    cm = covered_mask(mwords)
    unc0 = float((loud & ~cm).sum() * step)
    rep = {"clip_s": round(D, 2), "audible_s": round(float(loud.sum() * step), 2), "uncovered_audible_before_s": round(unc0, 2),
           "method": "re-check of the edited clip's audio, whisper without VAD" if unc0 >= 0.8 else "audio level vs caption timing", "added_words": 0}
    words = list(mwords)
    spoken_extra = 0.0
    if unc0 >= 0.8:
        w2, _, _ = transcribe_words(clip, model=model, vad=False, say=say)
        add = []
        for w in w2:
            i0, i1 = int(w["s"] / step), int(w["e"] / step) + 1
            if w.get("p", 1) < 0.4 or not loud[max(0, i0):min(n, i1 + 1)].any():
                continue
            mid = (w["s"] + w["e"]) / 2
            if any(x["s"] - 0.1 <= mid <= x["e"] + 0.1 for x in words):
                continue
            add.append(w)
        if add:
            words = sorted(words + add, key=lambda x: x["s"])
            rep["added_words"] = len(add)
            say(f"   caption check: {len(add)} spoken word(s) had no caption -> added")
        spoken_extra = sum(w["e"] - w["s"] for w in w2 if w.get("p", 1) >= 0.4)
    cm = covered_mask(words)
    unc = loud & ~cm
    # audible-but-uncaptioned time counts as missing speech only when whisper (VAD off) heard words there; otherwise it is laughter / game audio
    speech_missing = 0.0
    if unc0 >= 0.8:
        heard = [w for w in w2 if w.get("p", 1) >= 0.3]
        for i in np.where(unc)[0]:
            t0, t1 = i * step, (i + 1) * step
            if any(w["s"] < t1 and w["e"] > t0 for w in heard):
                speech_missing += step
    rep.update(uncovered_audible_s=round(float(unc.sum() * step), 2), uncaptioned_speech_s=round(speech_missing, 2),
               captioned_words=len(words), ok=speech_missing <= 2.0)
    return words, rep


def make_clip(an, win, out_dir, stem, opts=None, say=say_nothing, user_dir=None, lessons_rules=None):
    """Full pipeline for one window. Returns meta dict (file, captions words, plan, review)."""
    opts = dict(opts or {})
    out_dir = Path(out_dir)
    work = out_dir.parent / "work" / stem
    work.mkdir(parents=True, exist_ok=True)
    a, b = float(win["start"]), float(win["end"])
    cur = work / "00_layout.mp4"
    say("Laying out 1080x1920…")
    mode = render_layout(an, a, b, cur, mode=opts.get("layout") if opts.get("layout") not in (None, "", "auto") else None, say=say)
    words = [dict(w, s=w["s"] - a, e=w["e"] - a) for w in an["words"] if a <= w["s"] and w["e"] <= b]
    tm = E.TimeMap.identity(b - a)
    plan = plan_edits(an, win, opts, lessons_rules)
    log = [f"layout={mode}"]
    step = [1]

    def apply(name, args):
        nonlocal cur, tm
        nxt = work / f"{step[0]:02d}_{name}.mp4"
        step[0] += 1
        try:
            r = E.run_op(name, cur, nxt, args, work=work, user_dir=user_dir)
            if r.get("tm"):
                tm = tm.then(r["tm"])
            cur = nxt
            log.append(f"{name}({', '.join(f'{k}={v}' for k, v in args.items() if k != 'words')})")
            return True
        except Exception as ex:
            log.append(f"{name} FAILED: {str(ex)[:160]}")
            return False

    dead_s = dead_air_seconds(an, a, b)
    if plan["jumpcut"]:
        say("Cutting dead air…")
        apply("jumpcut", {"min_silence": 0.55, "keep_pad": 0.12})
    elif dead_s >= 2.0:
        say(f"Cutting {dead_s:.0f}s of dead air (silences over 1.6 s)…")
        if apply("jumpcut", {"min_silence": 1.0, "keep_pad": 0.3}):
            plan["jumpcut"] = True
            log.append(f"dead_air_removed~{dead_s:.1f}s")
    # censor strong profanity (captions get stars too)
    bad = []
    if plan["censor"] in ("beep", "mute"):
        for w in words:
            k = re.sub(r"[^a-z]", "", w["w"].lower())
            if k in PROFANITY:
                w["censor"] = True
                bad.append(w)
        if bad:
            mw = tm.map_words(bad)
            apply("censor", {"words": [{"s": w["s"], "e": w["e"]} for w in mw], "mode": plan["censor"]})
    # meme beats, latest first so earlier timestamps stay valid for timeline edits
    for bt in sorted(plan["beats"], key=lambda x: -x["t"]):
        t = tm.map(bt["t"])
        if t is None:
            continue
        say(f"Meme beat at {t:.1f}s: {bt['kind']} ({bt['cue']})")
        for name, args in bt["steps"]:
            args = dict(args)
            if name in ("zoom_punch", "shake"):
                d = args.pop("dur", 0.8)
                args.update(start=t, end=t + d)
                if name == "zoom_punch":
                    args.update(cx=0.5, cy=0.33 if mode == "split" else 0.45)
            elif name == "sfx":
                args.update(at=max(0, t - 0.05))
            elif name == "sticker":
                args.update(at=t, duration=1.3, y=0.30 if mode == "split" else 0.25, size=0.34)
            elif name == "freeze_frame":
                args.update(at=min(bt["end"] and tm.map(bt["end"]) or t + 0.3, (tm.out_dur or b - a) - 0.5))
            elif name == "replay":
                t_end = tm.map(bt["end"]) or t + 0.5
                args.update(start=max(0, t - 2.0), end=min(t_end + 1.0, (tm.out_dur or (b - a)) - 0.1))
            if name == "sfx" and (lessons_rules or {}).get("sfx_gain_delta"):
                args["gain_db"] = args.get("gain_db", -10) + float(lessons_rules["sfx_gain_delta"])
            apply(name, args)
    # rhythm: subtle alternating punch-ins every ~3.5 s on talking content = "cuts every 2-4 s"
    if plan["punch_rhythm"]:
        D = E.probe(cur)["dur"]
        t = 3.0
        zooms = 0
        while t < D - 2 and zooms < 8:
            if not any(abs(t - (tm.map(x["t"]) or -99)) < 2.0 for x in plan["beats"]):
                apply("zoom_punch", {"start": t, "end": min(D, t + 3.0), "scale": 1.12, "cx": 0.5, "cy": 0.42})
                zooms += 1
            t += 7.0
    if plan["grade"]:
        apply("color_grade", {"preset": plan["grade"]})
    # captions + hook in one pass
    hook = (opts.get("hook_text") or hook_text(an, win, opts.get("streamer"))) if plan["hook"] else None
    hook_note = None
    if hook and PAYOFF_HOOK_RE.search(hook) and not has_payoff(plan["beats"]):
        # a hook that promises a payoff needs a payoff beat after it; otherwise use a plain quote or no hook
        q = None
        for sg in an.get("segments", []):
            if a <= sg["s"] < min(b, a + 12):
                txt = re.sub(r"\s+", " ", sg["text"]).strip(" .,")
                if 3 <= len(txt.split()) <= 7 and not find_pii(txt):
                    q = txt.upper()[:44]
                    break
        hook_note = f"hook '{hook}' dropped: no payoff beat after it" + (f" -> quote '{q}'" if q else "")
        say(hook_note)
        hook = q
    if hook and plan.get("censor") in ("beep", "mute"):
        hook = clean_text(hook)
    pii_masked = mask_pii_words(words)
    if pii_masked:
        say(f"Masked {pii_masked} caption word(s) that looked like an email/phone number")
    mwords = tm.map_words(words)
    coverage = None
    if plan["captions"]:
        try:
            before = {id(x) for x in mwords}
            mwords, coverage = ensure_caption_coverage(cur, mwords, say=say, model=(lessons_rules or {}).get("whisper_model") or an.get("whisper_model") or "small")
            newbad = []
            for w in mwords:
                if id(w) not in before:
                    k = re.sub(r"[^a-z]", "", w["w"].lower())
                    if k in PROFANITY and plan["censor"] in ("beep", "mute"):
                        w["censor"] = True
                        newbad.append(w)
            if newbad:
                apply("censor", {"words": [{"s": w["s"], "e": w["e"]} for w in newbad], "mode": plan["censor"]})
            pm = mask_pii_words(mwords)
            pii_masked += pm
        except Exception as ex:
            coverage = {"ok": False, "error": str(ex)[:160]}
            log.append(f"caption coverage check failed: {str(ex)[:120]}")
    if plan["captions"] or hook:
        say("Burning captions…")
        apply("captions", {"words": mwords if plan["captions"] else [], "style": plan["caption_style"],
                           "words_per_chunk": int((lessons_rules or {}).get("words_per_chunk", 3)), "hook": hook, "position": "middle" if mode == "split" else "lower"})
    if plan["watermark"]:
        apply("watermark", {"text": plan["watermark"], "corner": "tr", "opacity": 0.7})
    if plan["end_card"]:
        apply("end_card", {"text": plan["end_card"], "seconds": 1.5})
    final = out_dir / f"{stem}.mp4"
    say("Exporting + self-review…")
    E.export(cur, final)
    review = E.self_review(final, work=work)
    tries = 0
    while not review["ok"] and review["fixes"] and tries < 2:
        tries += 1
        fx = review["fixes"][0]
        say(f"Self-review found: {review['issues'][0]} → fixing with {fx['op']}")
        tmpf = work / f"fix{tries}.mp4"
        try:
            E.run_op(fx["op"], final, tmpf, fx["args"], work=work, user_dir=user_dir)
            if fx["op"] != "export":
                E.export(tmpf, final)
            else:
                shutil.copyfile(tmpf, final)
        except Exception as ex:
            log.append(f"fix {fx['op']} failed: {ex}")
            break
        review = E.self_review(final, work=work)
    shot = out_dir / f"{stem}.jpg"
    try:
        E.ff(["-ss", "1.2", "-i", final, "-frames:v", "1", "-vf", "scale=540:960", str(shot)])
        E.frame_grabs(final, str(out_dir / f"{stem}.sheet.jpg"))
    except Exception:
        pass
    shutil.rmtree(work, ignore_errors=True)
    return {"file": str(final), "screenshot": str(shot), "sheet": str(out_dir / f"{stem}.sheet.jpg"), "layout": mode,
            "edits": log, "plan": {k: v for k, v in plan.items() if k != "beats"},
            "beats": [{k: bt[k] for k in ("t", "kind", "cue")} | {"edits": [s[0] for s in bt["steps"]]} for bt in plan["beats"]],
            "hook": hook, "self_review": review, "words": mwords[:400], "censored": len(bad),
            "hook_note": hook_note, "pii_masked": pii_masked, "caption_coverage": coverage, "layout_info": an.get("last_layout"),
            "stream_layout": an.get("stream_layout"), "dead_air_s": round(dead_s, 1)}


def source_key(src_path=None, platform=None, video_id=None, start=0):
    if video_id:
        return f"{(platform or 'web').lower()}:{video_id}:{int(start)}"
    h = hashlib.sha1(str(Path(src_path).resolve()).encode()).hexdigest()[:12]
    return f"local:{h}:{int(start)}"
