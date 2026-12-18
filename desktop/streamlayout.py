"""Stream-layout classifier: is this a GAMING-style stream (facecam overlaid on different content -> split layout)
or a SINGLE-screen stream (one continuous camera scene: IRL / just chatting / room reaction -> one tracked 9:16 crop)?

Three signals, combined (visual evidence decides; metadata is only a prior):
  1. metadata   Twitch/YouTube category or game title (+ stream title keywords)
  2. visual     a small, persistent, rectangular facecam overlay (a box with straight borders that stay put for the
                whole clip, holding a person) sitting on content that is not the same camera scene
  3. face       size and position of the persistent face (a big, central face = one camera scene)
'gaming' (split) is returned only with real facecam-plus-content evidence. Everything else is 'single'.
"""
import re
import subprocess

import numpy as np

_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

SINGLE_CATS = {"just chatting", "irl", "talk shows & podcasts", "talk shows and podcasts", "travel & outdoors",
               "travel and outdoors", "music", "art", "asmr", "pools, hot tubs, and beaches", "food & drink",
               "special events", "fitness & health", "makers & crafting", "science & technology", "politics",
               "i'm only sleeping"}
SINGLE_TITLE_WORDS = ["just chatting", "irl", "vlog", "podcast", "q&a", "storytime", "chatting", "cooking", "travel"]
GAME_TITLE_WORDS = ["fortnite", "valorant", "minecraft", "gta", "warzone", "cs2", "counter-strike", "apex", "league of legends",
                    "roblox", "elden ring", "call of duty", "world of warcraft", "rust", "dota", "overwatch", "fifa",
                    "madden", "nba 2k", "speedrun", "gameplay", "ranked"]


GENERIC_CATS = {"entertainment", "people & blogs", "comedy", "education", "news & politics", "howto & style", "film & animation",
                "science & technology", "nonprofits & activism", "travel & events", "pets & animals", "autos & vehicles", "shows", "trailers"}


def meta_prior(categories=None, title=""):
    """-> (prior, reason) with prior in {'single','gaming',None}."""
    cats = [str(c).strip() for c in (categories or []) if str(c).strip() and str(c).strip().lower() not in GENERIC_CATS]
    for c in cats:
        if c.lower() in SINGLE_CATS:
            return "single", f"category '{c}' is a no-game category"
    if cats:
        return "gaming", f"category '{cats[0]}' is a game title"
    t = (title or "").lower()
    if any(w in t for w in GAME_TITLE_WORDS):
        return "gaming", "title names a game"
    if any(w in t for w in SINGLE_TITLE_WORDS):
        return "single", "title says chatting/IRL"
    return None, "no category/title information"


def _probe(src, ffmpeg="ffmpeg"):
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(src)], capture_output=True, text=True, creationflags=_NOWIN)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 10.0
    return dur


def sample_frames_bgr(src, n=10, width=640, ffmpeg="ffmpeg", dur=None, start=None, end=None):
    """n evenly spaced BGR frames (width px wide) from one ffmpeg pass."""
    dur = dur or _probe(src, ffmpeg)
    a = start if start is not None else 0.0
    b = end if end is not None else dur
    span = max(0.5, b - a)
    p = subprocess.run([ffmpeg, "-v", "error", "-ss", f"{a:.2f}", "-t", f"{span:.2f}", "-i", str(src),
                        "-vf", f"fps={n / span:.5f},scale={width}:-2", "-frames:v", str(n), "-f", "image2pipe", "-vcodec", "bmp", "-"],
                       capture_output=True, timeout=300, creationflags=_NOWIN)
    import cv2
    data, frames, i = p.stdout, [], 0
    while i + 6 < len(data):
        if data[i:i + 2] != b"BM":
            break
        size = int.from_bytes(data[i + 2:i + 6], "little")
        img = cv2.imdecode(np.frombuffer(data[i:i + size], np.uint8), cv2.IMREAD_COLOR)
        if img is not None:
            frames.append(img)
        i += size
    return frames


_CASC = []
_PROFILE = []


def _load_cascades():
    import cv2
    if not _CASC:
        _CASC.extend(cv2.CascadeClassifier(cv2.data.haarcascades + n) for n in
                     ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml"))
        _PROFILE.append(cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_profileface.xml"))


def faces_in(img, min_frac=0.03, relaxed=True):
    """Face boxes (x,y,w,h px): front-facing, plus side-on (both directions) when relaxed -- facecams often look at the game."""
    import cv2
    _load_cascades()
    g = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    H, W = g.shape
    ms = (max(14, int(W * min_frac)),) * 2
    out = []
    for cc in _CASC:
        for (x, y, w, h) in cc.detectMultiScale(g, scaleFactor=1.08, minNeighbors=3 if relaxed else 5, minSize=ms):
            out.append((x, y, w, h))
    if relaxed:
        for (x, y, w, h) in _PROFILE[0].detectMultiScale(g, 1.08, 4, minSize=ms):
            out.append((x, y, w, h))
        for (x, y, w, h) in _PROFILE[0].detectMultiScale(cv2.flip(g, 1), 1.08, 4, minSize=ms):
            out.append((W - x - w, y, w, h))
    return out


def persistent_faces(frames, min_hit=0.3, relaxed=True, min_frac=0.03):
    """Cluster face detections across frames -> [{cx,cy,w,h (fractions), hits (fraction of frames)}]. Moving false hits
    (game scenery) never repeat at the same place, so they drop out."""
    H, W = frames[0].shape[:2]
    cl = []
    for fi, img in enumerate(frames):
        for (x, y, w, h) in faces_in(img, min_frac=min_frac, relaxed=relaxed):
            d = ((x + w / 2) / W, (y + h / 2) / H, w / W, h / H)
            for c in cl:
                if abs(c["cx"] - d[0]) < 0.05 and abs(c["cy"] - d[1]) < 0.08:
                    c["m"].append((fi,) + d)
                    break
            else:
                cl.append({"cx": d[0], "cy": d[1], "m": [(fi,) + d]})
    out = []
    for c in cl:
        m = c["m"]
        hits = len({x[0] for x in m}) / max(1, len(frames))
        if hits >= min_hit:
            out.append({"cx": float(np.median([x[1] for x in m])), "cy": float(np.median([x[2] for x in m])),
                        "w": float(np.median([x[3] for x in m])), "h": float(np.median([x[4] for x in m])),
                        "hits": round(hits, 2)})
    out.sort(key=lambda c: -c["hits"] * c["w"] ** 0.5)
    return out


def temporal_activity(frames):
    """Per-pixel temporal standard deviation of brightness (blurred): static picture parts ~0, moving content high."""
    import cv2
    g = np.stack([cv2.GaussianBlur(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (5, 5), 0).astype(np.float32) for f in frames])
    return g.std(axis=0)


def _integral(a):
    return np.pad(a.cumsum(0).cumsum(1), ((1, 0), (1, 0)))


def _sum(I, x0, y0, x1, y1):
    return float(I[y1, x1] - I[y0, x1] - I[y1, x0] + I[y0, x0])


def find_overlay_rects(frames, faces, max_rects=3):
    """For each persistent face, look for the box (3-45% of the frame width) around it whose inside is steady while the ring just
    outside keeps changing. That is what a webcam overlay on top of gameplay / a shared screen looks like. A single continuous camera
    scene has no such box: the surroundings of the face are as calm as the face. Returns [{x,y,w,h,ratio,ring,inside,face}]."""
    H, W = frames[0].shape[:2]
    T = temporal_activity(frames)
    I = _integral(T)
    out = []
    for f in faces[:4]:
        if f["w"] > 0.2:
            continue
        fx, fy, fw = f["cx"] * W, f["cy"] * H, f["w"] * W
        best = None
        for k in (2.0, 2.5, 3.0, 3.6, 4.4, 5.4):
            bw = k * fw
            if bw > 0.45 * W or bw < 0.07 * W:
                continue
            for asp in (0.75, 0.5625, 1.0):
                bh = bw * asp
                if bh > 0.62 * H:
                    continue
                for u in (0.3, 0.5, 0.7):
                    for v in (0.35, 0.5, 0.65):
                        x0 = fx - u * bw
                        y0 = fy - v * bh
                        # a webcam usually touches the frame edge or a corner: snap when close
                        if x0 < 0.06 * W:
                            x0 = 0
                        if y0 < 0.06 * H:
                            y0 = 0
                        if x0 + bw > 0.94 * W:
                            x0 = W - bw
                        if y0 + bh > 0.94 * H:
                            y0 = H - bh
                        x0, y0 = int(max(0, x0)), int(max(0, y0))
                        x1, y1 = int(min(W, x0 + bw)), int(min(H, y0 + bh))
                        if not (x0 < fx < x1 and y0 < fy < y1):
                            continue
                        pad = int(0.18 * bw)
                        X0, Y0, X1, Y1 = max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)
                        a_in = (x1 - x0) * (y1 - y0)
                        a_ring = (X1 - X0) * (Y1 - Y0) - a_in
                        if a_ring < 0.5 * a_in:
                            continue
                        s_in = _sum(I, x0, y0, x1, y1)
                        s_ring = _sum(I, X0, Y0, X1, Y1) - s_in
                        m_in, m_ring = s_in / a_in, s_ring / a_ring
                        ratio = m_ring / (m_in + 4.0)
                        if best is None or ratio > best["ratio"]:
                            best = {"x": x0 / W, "y": y0 / H, "w": (x1 - x0) / W, "h": (y1 - y0) / H, "ratio": round(ratio, 2),
                                    "ring": round(m_ring, 1), "inside": round(m_in, 1), "face": f}
        if best:
            out.append(best)
    out.sort(key=lambda d: -d["ratio"])
    return out[:max_rects]


def persistent_edges(frames, frac=0.6):
    """Boolean map of pixels that are an edge in >= frac of the sampled frames (static overlay structure survives, gameplay moves)."""
    import cv2
    acc = np.zeros(frames[0].shape[:2], np.float32)
    for img in frames:
        g = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (3, 3), 0).astype(np.float32)
        mag = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)) + np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3))
        acc += cv2.dilate((mag > 90).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.float32)
    return (acc / len(frames)) >= frac


def find_static_blobs(frames, max_rects=4):
    """Face-free candidate boxes: compact blobs of persistent edge structure that are much busier than their surroundings."""
    import cv2
    H, W = frames[0].shape[:2]
    P = persistent_edges(frames).astype(np.float32)
    m = (cv2.boxFilter(P, -1, (9, 9)) >= 0.10).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, 8)
    T = temporal_activity(frames)
    I = _integral(T)
    out = []
    for i in range(1, n):
        x, y, w, h, area = [int(v) for v in stats[i]]
        if not (0.09 * W <= w <= 0.45 * W and 0.12 * H <= h <= 0.62 * H):
            continue
        if not (0.8 <= w / h <= 2.8) or w * h > 0.30 * W * H or area < 0.45 * w * h:
            continue
        pad = int(0.2 * max(w, h))
        X0, Y0, X1, Y1 = max(0, x - pad), max(0, y - pad), min(W, x + w + pad), min(H, y + h + pad)
        a_in, a_ring = w * h, (X1 - X0) * (Y1 - Y0) - w * h
        if a_ring <= 0:
            continue
        s_in = _sum(I, x, y, x + w, y + h)
        m_in, m_ring = s_in / a_in, (_sum(I, X0, Y0, X1, Y1) - s_in) / a_ring
        e_in = float(P[y:y + h, x:x + w].mean())
        e_out = float((P[Y0:Y1, X0:X1].sum() - P[y:y + h, x:x + w].sum()) / a_ring)
        out.append({"x": x / W, "y": y / H, "w": w / W, "h": h / H, "ratio": round(m_ring / (m_in + 4.0), 2),
                    "ring": round(m_ring, 1), "inside": round(m_in, 1), "edge_ratio": round(e_in / max(e_out, 0.004), 1),
                    "edge_in": round(e_in, 3)})
    out.sort(key=lambda d: -d["edge_ratio"])
    return out[:max_rects]


def persistent_lines(frames, frac=0.6):
    """Persistent vertical / horizontal straight edges (a drawn border or a hard picture seam that never moves)."""
    import cv2
    vx = np.zeros(frames[0].shape[:2], np.float32)
    hy = np.zeros_like(vx)
    for img in frames:
        g = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (3, 3), 0).astype(np.float32)
        gx = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3))
        gy = np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3))
        vx += cv2.dilate(((gx > 70) & (gx > 1.6 * gy)).astype(np.uint8), np.ones((1, 3), np.uint8)).astype(np.float32)
        hy += cv2.dilate(((gy > 70) & (gy > 1.6 * gx)).astype(np.uint8), np.ones((3, 1), np.uint8)).astype(np.float32)
    n = float(len(frames))
    return (vx / n) >= frac, (hy / n) >= frac


def _runs(mask1d, min_len, max_gap=8):
    out, st, gap = [], None, 0
    for i, v in enumerate(list(mask1d) + [False] * (max_gap + 2)):
        if v:
            if st is None:
                st = i
            gap = 0
        elif st is not None:
            gap += 1
            if gap > max_gap:
                en = i - gap + 1
                if en - st >= min_len:
                    out.append((st, en))
                st, gap = None, 0
    return out


def _vsup(pv, x, y0, y1):
    col = pv[y0:y1, max(0, x - 1):x + 2].any(axis=1)
    return float(col.mean()) if len(col) else 0.0


def _hsup(ph, y, x0, x1):
    row = ph[max(0, y - 1):y + 2, x0:x1].any(axis=0)
    return float(row.mean()) if len(row) else 0.0


def find_line_rects(frames, max_rects=4):
    """Boxes whose borders are long straight lines that never move (drawn webcam frame / hard seam). A side may be the frame edge."""
    H, W = frames[0].shape[:2]
    pv, ph = persistent_lines(frames)
    minw, minh = int(0.09 * W), int(0.11 * H)
    vs, hs = [], []
    cs, rs = pv.sum(axis=0), ph.sum(axis=1)
    for x in np.argsort(-cs)[:50]:
        if cs[x] < minh:
            break
        vs += [(int(x), a, b) for a, b in _runs(pv[:, max(0, x - 1):x + 2].any(axis=1), minh)]
    for y in np.argsort(-rs)[:50]:
        if rs[y] < minw:
            break
        hs += [(int(y), a, b) for a, b in _runs(ph[max(0, y - 1):y + 2, :].any(axis=0), minw)]
    vs = sorted(set(vs), key=lambda t: -(t[2] - t[1]))[:20]
    hs = sorted(set(hs), key=lambda t: -(t[2] - t[1]))[:20]
    found = []
    for l, la, lb in vs + [(0, 0, H)]:
        for r, ra, rb in vs + [(W - 1, 0, H)]:
            wpx = r - l
            if not (minw <= wpx <= 0.62 * W):
                continue
            for t, ta, tb in hs + [(0, 0, W)]:
                if t > 2 and not (ta <= l + 0.04 * W and tb >= r - 0.04 * W):
                    continue
                for bt, ba, bb in hs + [(H - 1, 0, W)]:
                    hpx = bt - t
                    if not (minh <= hpx <= 0.8 * H) or wpx * hpx > 0.34 * W * H or not (0.8 <= wpx / hpx <= 2.6):
                        continue
                    if bt < H - 3 and not (ba <= l + 0.04 * W and bb >= r - 0.04 * W):
                        continue
                    sup = [_vsup(pv, l, t, bt) if l > 2 else 1.0, _vsup(pv, r, t, bt) if r < W - 3 else 1.0,
                           _hsup(ph, t, l, r) if t > 2 else 1.0, _hsup(ph, bt, l, r) if bt < H - 3 else 1.0]
                    real = [q for q, e in zip(sup, (l <= 2, r >= W - 3, t <= 2, bt >= H - 3)) if not e]
                    if len(real) < 2 or min(real) < 0.65:
                        continue
                    found.append({"x": l / W, "y": t / H, "w": wpx / W, "h": hpx / H, "sides": len(real), "support": [round(q, 2) for q in sup],
                                  "score": float(np.mean(real)) + 0.1 * len(real)})
    found.sort(key=lambda d: -d["score"])
    out = []
    for d in found:
        if all(abs(d["x"] - o["x"]) > 0.03 or abs(d["y"] - o["y"]) > 0.03 or abs(d["w"] - o["w"]) > 0.05 for o in out):
            out.append(d)
        if len(out) >= max_rects:
            break
    return out


def person_in_rect(frames, rect):
    """Does the rectangle hold a person/webcam (face, side-on face, or lots of skin tone)? -> (ok, how, share_of_frames)."""
    import cv2
    _load_cascades()
    H, W = frames[0].shape[:2]
    x0, y0 = int(rect["x"] * W), int(rect["y"] * H)
    x1, y1 = int((rect["x"] + rect["w"]) * W), int((rect["y"] + rect["h"]) * H)
    face_hits = prof_hits = skin_hits = 0
    for img in frames:
        crop = img[y0:y1, x0:x1]
        if crop.size == 0:
            continue
        sc = max(1.0, 260.0 / crop.shape[0])
        crop = cv2.resize(crop, None, fx=sc, fy=sc, interpolation=cv2.INTER_CUBIC)
        g = cv2.equalizeHist(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY))
        ms = int(min(g.shape) * 0.14)
        if any(len(c.detectMultiScale(g, 1.1, 3, minSize=(ms, ms))) for c in _CASC):
            face_hits += 1
        elif len(_PROFILE[0].detectMultiScale(g, 1.1, 4, minSize=(ms, ms))):
            prof_hits += 1
        ycc = cv2.cvtColor(crop, cv2.COLOR_BGR2YCrCb)
        sk = ((ycc[..., 1] > 135) & (ycc[..., 1] < 175) & (ycc[..., 2] > 85) & (ycc[..., 2] < 130) & (ycc[..., 0] > 50))
        if sk.mean() > 0.07:
            skin_hits += 1
    n = max(1, len(frames))
    if face_hits / n >= 0.25:
        return True, "face", round(face_hits / n, 2)
    if (face_hits + prof_hits) / n >= 0.25:
        return True, "side-on face", round((face_hits + prof_hits) / n, 2)
    return False, "no person", round(max(face_hits, prof_hits, skin_hits) / n, 2)


def region_decoupling(frames, rect):
    """Mean colour step across the box border vs. the normal step between neighbouring pixels. A facecam sits on unrelated
    content -> big step."""
    H, W = frames[0].shape[:2]
    x0, y0 = int(rect["x"] * W), int(rect["y"] * H)
    x1, y1 = int((rect["x"] + rect["w"]) * W), int((rect["y"] + rect["h"]) * H)
    steps = []
    for img in frames:
        im = img.astype(np.float32)
        parts = []
        if x0 > 6:
            parts.append(np.abs(im[y0:y1, x0 + 3] - im[y0:y1, x0 - 4]).mean())
        if x1 < W - 6:
            parts.append(np.abs(im[y0:y1, x1 - 4] - im[y0:y1, x1 + 3]).mean())
        if y0 > 6:
            parts.append(np.abs(im[y0 + 3, x0:x1] - im[y0 - 4, x0:x1]).mean())
        if y1 < H - 6:
            parts.append(np.abs(im[y1 - 4, x0:x1] - im[y1 + 3, x0:x1]).mean())
        if parts:
            steps.append(float(np.mean(parts)))
    ref = float(np.mean([np.abs(f.astype(np.float32)[:, 3:] - f.astype(np.float32)[:, :-3]).mean() for f in frames[:3]]))
    return (float(np.median(steps)) if steps else 0.0), ref


def classify(src=None, categories=None, title="", n=10, ffmpeg="ffmpeg", dur=None, frames=None, start=None, end=None):
    """-> {'stream_layout': 'gaming'|'single', 'confidence', 'reasons': [...], 'signals': {...}, 'facecam': rect|None, 'face': {...}|None}"""
    prior, prior_why = meta_prior(categories, title)
    reasons = [f"metadata: {prior_why}" + (f" -> prior {prior}" if prior else "")]
    if frames is None:
        frames = sample_frames_bgr(src, n=n, ffmpeg=ffmpeg, dur=dur, start=start, end=end)
    sig = {"prior": prior, "frames": len(frames)}

    def done(layout, conf, rect=None, face=None):
        return {"stream_layout": layout, "confidence": round(float(conf), 2), "reasons": reasons, "signals": sig,
                "facecam": rect, "face": face}

    if len(frames) < 3:
        reasons.append("too few frames to look at -> single screen (safe default)")
        return done("single", 0.5)
    H, W = frames[0].shape[:2]
    if H > W * 1.2:
        reasons.append("source is already vertical -> single screen")
        return done("single", 0.9)
    faces = persistent_faces(frames)
    main = faces[0] if faces else None
    sig["faces"] = [{k: round(v, 3) for k, v in f.items()} for f in faces[:3]]
    if main:
        pos = "centre" if 0.25 < main["cx"] < 0.75 and 0.25 < main["cy"] < 0.85 else "corner/edge"
        reasons.append(f"face: {main['w'] * 100:.0f}% of frame width at ({main['cx']:.2f},{main['cy']:.2f}) ({pos}), seen in {main['hits'] * 100:.0f}% of frames")
    else:
        reasons.append("face: no front-facing face held steady for 30% of frames")
    rect = None
    cands = find_overlay_rects(frames, faces)
    sig["rect_candidates"] = [{k: v for k, v in c.items() if k != "face"} for c in cands]
    for r in cands:
        if r["ratio"] >= 1.8 and r["ring"] >= 12.0:
            rect = dict(r, person="face")
            rect.pop("face", None)
            break
    if rect is None:                         # faces too small / side-on for the detector: look for the box itself
        blobs = find_static_blobs(frames)
        sig["blob_candidates"] = blobs
        for r in blobs:
            if (r["ratio"] >= 1.6 and r["ring"] >= 12.0) or (r["edge_ratio"] >= 8 and r["edge_in"] >= 0.15):
                ok, how, share = person_in_rect(frames, r)
                if ok and (r["ratio"] >= 1.6 or share >= 0.5):
                    rect = dict(r, person=how, person_share=share)
                    break
    if rect is None:                         # drawn border / hard seam around a webcam
        lines = find_line_rects(frames)
        sig["line_candidates"] = len(lines)
        for r in lines:
            ok, how, share = person_in_rect(frames, r)
            if ok and share >= 0.3:
                rect = dict(r, person=how, person_share=share, ratio=0.0, line_support=r["support"])
                break
    sig["overlay_rect"] = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in rect.items()} if rect else None
    evidence = 0.0
    if rect:
        step, ref = region_decoupling(frames, rect)
        sig["border_step"], sig["ref_step"] = round(step, 1), round(ref, 1)
        edge = (rect["x"] < 0.05 or rect["x"] + rect["w"] > 0.95 or rect["y"] < 0.05 or rect["y"] + rect["h"] > 0.95)
        evidence = 0.45 + (0.2 if rect["ratio"] >= 3.0 else 0.1)
        if rect.get("line_support"):
            evidence += 0.1
        if step > max(14.0, 3.0 * ref):
            evidence += 0.2
        if rect["person"] == "face":
            evidence += 0.1
        if edge:
            evidence += 0.1
        if prior == "gaming":
            evidence += 0.1
        elif prior == "single":
            evidence -= 0.1
        if rect.get("line_support"):
            how = f"its borders are straight lines that never move (support {rect['line_support']})"
        elif rect.get("edge_ratio") is not None and rect["ratio"] < 1.6:
            how = f"its edge structure is {rect['edge_ratio']:.0f}x busier than its surroundings and fixed in place"
        else:
            how = (f"it stays steady while the ring around it keeps changing (activity {rect['inside']:.0f} inside "
                   f"vs {rect['ring']:.0f} outside, x{rect['ratio']:.1f})")
        reasons.append(f"visual: static {rect['w'] * 100:.0f}%x{rect['h'] * 100:.0f}% overlay box at ({rect['x']:.2f},{rect['y']:.2f}) "
                       f"holding a {rect['person']}; {how}; border step {step:.0f} vs normal {ref:.0f}")
    else:
        reasons.append("visual: no persistent rectangular overlay holding a person (one continuous camera scene)")
        if main and main["w"] > 0.12:
            reasons.append("face is large/central -> the camera itself is the scene")
    sig["evidence"] = round(evidence, 2)
    if rect and evidence >= 0.7:
        reasons.append("verdict: facecam overlay on separate content -> gaming split")
        return done("gaming", min(0.99, evidence), rect, main)
    if prior == "gaming":
        reasons.append("metadata says a game category, but there is no facecam-plus-gameplay evidence in the picture -> single screen")
    reasons.append("verdict: single screen -> one tracked full-height crop")
    return done("single", 0.6 + (0.3 if (not rect and main) else 0.0) + (0.05 if prior == "single" else 0.0), None, main)


def short_reason(res):
    """One short human line for the confirm card / logs."""
    r = res.get("facecam")
    if res.get("stream_layout") == "gaming" and r:
        return f"facecam box ({int(r['w'] * 100)}% wide) over separate content"
    f = res.get("face")
    if f:
        return f"one continuous camera scene, face {int(f['w'] * 100)}% wide near the {'centre' if 0.25 < f['cx'] < 0.75 else 'side'}"
    return "no facecam box over separate content"
