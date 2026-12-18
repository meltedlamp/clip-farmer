r"""Clip Farmer self-improvement: feedback signals -> short generic lessons -> safe, bounded behaviour changes.

users\NAME\signals.jsonl   raw signals (reject reasons, metadata edits, trims, export/self-review failures, stats)
users\NAME\lessons.jsonl   lessons {id, text, kind, effect, confidence, evidence, scope, enabled, created, updated}
data\shared_lessons.jsonl  install-wide EDITING-CRAFT lessons only (no titles, names, paths or text) - owner can
                           turn sharing off (settings.share_lessons)
Guards: a lesson changes behaviour only with 2+ supporting signals; confidence decays (half-life 30 days); effects
are a whitelist with hard bounds; anything touching posting / approval / copyright / watermarks is refused.
Cloud sync (all Clip Farmer users) needs the website backend: export_for_cloud()/import_from_cloud() exist but
CLOUD_SYNC_ENABLED stays False until it is live."""
import hashlib
import json
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHARED = HERE / "data" / "shared_lessons.jsonl"
CLOUD_SYNC_ENABLED = False
HALF_LIFE_DAYS = 30
MIN_EVIDENCE = 2
REJECT_REASONS = {
    "bad_cut": "Bad cut", "boring": "Boring", "wrong_moment": "Wrong moment", "caption_error": "Caption error",
    "meme_misfit": "Meme didn't fit", "audio_issue": "Audio issue", "too_long": "Too long", "too_short": "Too short",
    "other": "Other",
}
# effect keys the learner may touch, with hard bounds (applied on top of the defaults)
BOUNDS = {
    "len_delta": (-10, 10), "w_audio": (-0.15, 0.15), "w_motion": (-0.15, 0.15), "w_text": (-0.15, 0.15),
    "meme_level_delta": (-2, 1), "words_per_chunk": (2, 4), "sfx_gain_delta": (-8, 0), "title_max": (30, 70),
    "hook_on": (0, 1), "start_earlier": (0, 3), "end_later": (0, 3), "jumpcut_strength": (-0.2, 0.3),
}
LIST_EFFECTS = {"avoid_beats", "title_no_emoji", "title_add_streamer"}
FORBIDDEN = re.compile(r"(without (approval|asking)|auto.?(post|upload)|skip (review|approval)|remove .*watermark|"
                       r"copyright|music from|download (music|song)|bypass|license check|crop out .*logo)", re.I)


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _read_jsonl(p):
    out = []
    try:
        for ln in Path(p).read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if ln:
                try:
                    out.append(json.loads(ln))
                except Exception:
                    pass
    except OSError:
        pass
    return out


def _write_jsonl(p, rows):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(p)


def _append(p, row):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- signals
def signal(P, kind, **data):
    """Record one feedback signal (P = appcore.Paths). Then re-derive lessons."""
    row = {"at": _now(), "kind": kind, **data}
    _append(P.signals, row)
    try:
        derive(P)
    except Exception:
        pass
    return row


def clip_features(clip):
    """Non-personal features of a clip (used for lessons; never titles/paths)."""
    return {"ctype": clip.get("ctype"), "duration": clip.get("duration"), "beats": [b.get("kind") for b in clip.get("beats", [])],
            "caption_style": (clip.get("plan") or {}).get("caption_style"), "meme_level": (clip.get("opts") or {}).get("meme_level"),
            "layout": clip.get("layout") if isinstance(clip.get("layout"), str) else (clip.get("layout") or {}).get("mode")}


def title_diff_features(before, after):
    b, a = before or "", after or ""
    emo = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
    return {"shorter": len(a) < len(b) - 5, "longer": len(a) > len(b) + 5, "len_after": len(a),
            "removed_emoji": bool(emo.search(b)) and not emo.search(a), "added_emoji": not emo.search(b) and bool(emo.search(a)),
            "more_caps": sum(c.isupper() for c in a) > sum(c.isupper() for c in b) + 5,
            "added_question": "?" in a and "?" not in b}


# ---------------------------------------------------------------- lessons
def _lesson(kind, text, effect, evidence, scope="user", conf=None):
    lid = hashlib.sha1((kind + json.dumps(effect, sort_keys=True)).encode()).hexdigest()[:10]
    return {"id": lid, "kind": kind, "text": text, "effect": effect, "evidence": evidence,
            "confidence": round(conf if conf is not None else min(0.95, 0.35 + 0.15 * evidence), 2),
            "scope": scope, "enabled": True, "created": _now(), "updated": _now()}


def _safe(lesson):
    if FORBIDDEN.search(lesson.get("text", "")):
        return False
    for k in (lesson.get("effect") or {}):
        if k not in BOUNDS and k not in LIST_EFFECTS:
            return False
    return True


def _rules(sigs):
    """Rule-based lesson derivation. Returns list of lessons (generic wording, no personal data)."""
    L = []
    rej = [s for s in sigs if s.get("kind") == "reject"]
    rc = Counter()
    for s in rej:                                   # one signal may carry several reasons
        rs = s.get("reasons") or ([s["reason"]] if s.get("reason") else ["other"])
        for r in set(rs):
            rc[r] += 1
    if rc["bad_cut"] >= 1:
        L.append(_lesson("cut", "Rejected clips were cut badly: start 1-2 s earlier (build-up) and end on a finished sentence.",
                         {"start_earlier": min(3, rc["bad_cut"]), "end_later": min(3, rc["bad_cut"])}, rc["bad_cut"]))
    if rc["boring"] >= 1:
        L.append(_lesson("pace", "Clips felt boring: favour louder / faster moments and keep clips shorter.",
                         {"w_audio": 0.08, "w_motion": 0.05, "w_text": -0.05, "len_delta": -4}, rc["boring"]))
    if rc["wrong_moment"] >= 1:
        L.append(_lesson("moment", "Wrong moments were picked: trust what is said more than raw volume.",
                         {"w_text": 0.1, "w_audio": -0.06}, rc["wrong_moment"]))
    if rc["caption_error"] >= 1:
        L.append(_lesson("captions", "Caption mistakes: show fewer words at once so errors are rarer and easier to read.",
                         {"words_per_chunk": 2}, rc["caption_error"]))
    if rc["audio_issue"] >= 1:
        L.append(_lesson("audio", "Audio complaints: keep sound effects quieter under speech.", {"sfx_gain_delta": -4}, rc["audio_issue"]))
    if rc["too_long"] >= 1:
        L.append(_lesson("length", "Clips were too long: aim shorter.", {"len_delta": -6}, rc["too_long"]))
    if rc["too_short"] >= 1:
        L.append(_lesson("length", "Clips were too short: give the moment more context.", {"len_delta": 6}, rc["too_short"]))
    def _feat(s):
        return s.get("features") or s
    def _reasons(s):
        return s.get("reasons") or ([s["reason"]] if s.get("reason") else [])
    mm = Counter(b for s in rej if "meme_misfit" in _reasons(s) for b in set(_feat(s).get("beats") or []))
    for beat, n in mm.items():
        L.append(_lesson(f"meme:{beat}", f"Meme edits for '{beat}' moments didn't fit: skip that meme type.",
                         {"avoid_beats": [beat]}, n))
    if rc["meme_misfit"] >= 1 and not mm:
        L.append(_lesson("meme", "Meme edits didn't fit: use fewer of them.", {"meme_level_delta": -1}, rc["meme_misfit"]))
    # metadata edits
    ed = [s for s in sigs if s["kind"] == "edit_title"]
    f = Counter()
    lens = []
    for s in ed:
        dd = s.get("diff") or s
        for k in ("shorter", "longer", "removed_emoji", "added_emoji", "more_caps", "added_question"):
            if dd.get(k) is True:
                f[k] += 1
        if dd.get("len_after"):
            lens.append(dd["len_after"])
    if f["shorter"]:
        L.append(_lesson("title", "You shorten titles: keep them tighter.", {"title_max": max(30, int(sum(lens) / max(1, len(lens))) + 5)}, f["shorter"]))
    if f["removed_emoji"]:
        L.append(_lesson("title_emoji", "You remove emoji from titles: don't add them.", {"title_no_emoji": [True]}, f["removed_emoji"]))
    # manual trims
    tr = [s for s in sigs if s["kind"] == "trim"]
    starts = [s.get("cut_start", 0) for s in tr if s.get("cut_start", 0) > 1.0]
    ends = [s.get("cut_end", 0) for s in tr if s.get("cut_end", 0) > 1.0]
    if starts:
        L.append(_lesson("trim_start", "You trim the start of clips: begin closer to the action (shorter windows).",
                         {"len_delta": -min(8, round(sum(starts) / len(starts)))}, len(starts)))
    if ends:
        L.append(_lesson("trim_end", "You trim the ending: end right after the payoff.", {"end_later": 0, "len_delta": -min(6, round(sum(ends) / len(ends)))}, len(ends)))
    # our own failures
    fails = Counter(i.split(" ")[0] for s in sigs if s["kind"] in ("export_fail", "self_review_fail") for i in s.get("issues", []))
    if fails.get("file", 0) >= 1:
        L.append(_lesson("export", "Exports were too big: aim for shorter clips.", {"len_delta": -4}, fails["file"]))
    if fails.get("loudness", 0) >= 1:
        L.append(_lesson("export_audio", "Loudness missed the target: keep SFX lower.", {"sfx_gain_delta": -2}, fails["loudness"]))
    # approvals of meme-heavy clips = positive evidence
    ok = [s for s in sigs if s["kind"] == "approve"]
    memes_ok = sum(1 for s in ok if _feat(s).get("beats"))
    if memes_ok >= 3 and rc["meme_misfit"] == 0:
        L.append(_lesson("meme_more", "You approve clips with meme edits: keep using them.", {"meme_level_delta": 1}, memes_ok))
    # performance (views 48h / 7d)
    latest = {}
    for i, s in enumerate(sigs):                    # one vote per video: its newest reading (7d beats 48h)
        if s.get("kind") == "performance" and s.get("views") is not None:
            latest[s.get("video_id") or f"_{i}"] = s
    perf = list(latest.values())
    if len(perf) >= 4:
        short = [s["views"] for s in perf if (s.get("duration") or 99) <= 30]
        long_ = [s["views"] for s in perf if (s.get("duration") or 0) > 30]
        if len(short) >= 2 and len(long_) >= 2:
            a, b = sum(short) / len(short), sum(long_) / len(long_)
            if a > 1.5 * b:
                L.append(_lesson("perf_len", f"Your shorter clips (≤30 s) got {a / max(b, 1):.1f}x the views: aim shorter.",
                                 {"len_delta": -5}, min(len(short), len(long_))))
            elif b > 1.5 * a:
                L.append(_lesson("perf_len", f"Your longer clips (>30 s) got {b / max(a, 1):.1f}x the views: give moments more room.",
                                 {"len_delta": 5}, min(len(short), len(long_))))
    return L


CRAFT_KINDS = {"cut", "pace", "moment", "captions", "audio", "length", "meme", "export", "export_audio"}


def derive(P, share=None):
    sigs = _read_jsonl(P.signals)
    old = {l["id"]: l for l in _read_jsonl(P.lessons)}
    deleted = {}
    for x in sigs:
        if x.get("kind") == "lesson_deleted":
            deleted[x.get("id")] = max(deleted.get(x.get("id"), 0), int(x.get("evidence") or 0))
    new = []
    for l in _rules(sigs):
        if not _safe(l):
            continue
        if l["id"] in deleted and l["evidence"] <= deleted[l["id"]]:
            continue            # the user deleted this lesson; only fresh evidence can bring it back
        o = old.get(l["id"])
        if o:
            l["created"] = o.get("created", l["created"])
            l["enabled"] = o.get("enabled", True)
            if o.get("user_text"):
                l["text"] = o["user_text"]
                l["user_text"] = o["user_text"]
        new.append(l)
    # keep lessons the user wrote by hand
    for o in old.values():
        if o.get("kind") == "manual" and _safe(o):
            new.append(o)
    _write_jsonl(P.lessons, new)
    if share is None:
        share = True
        try:
            import appcore
            share = appcore.get_settings(P.user).get("share_lessons", True)
            owner_s = appcore._read(appcore.users.USERS / appcore.users.OWNER / "settings.json", {}) or {}
            share = share and owner_s.get("share_lessons", True)
        except Exception:
            pass
    if share:
        _share(new)
    return new


def _share(lessons):
    """Generic craft lessons only, no personal data (text is from the fixed templates above, no titles/names)."""
    rows = {r["id"]: r for r in _read_jsonl(SHARED)}
    for l in lessons:
        if l["kind"].split(":")[0] not in CRAFT_KINDS or l.get("user_text") or l["kind"] == "manual":
            continue
        r = rows.get(l["id"])
        if r:
            r["evidence"] = max(r["evidence"], l["evidence"])
            r["updated"] = _now()
        else:
            rows[l["id"]] = {k: l[k] for k in ("id", "kind", "text", "effect", "evidence", "created")} | {"updated": _now(), "scope": "shared"}
    _write_jsonl(SHARED, list(rows.values()))


def add_study_lesson(text, kind, effect, evidence):
    """Study mode adds generic craft lessons to the shared file."""
    l = _lesson("study:" + kind, text, effect, evidence, scope="shared")
    if not _safe(l):
        return None
    rows = {r["id"]: r for r in _read_jsonl(SHARED)}
    r = rows.get(l["id"])
    if r:
        r["evidence"] = max(r["evidence"], evidence)
        r["text"] = text
        r["updated"] = _now()
    else:
        rows[l["id"]] = l
    _write_jsonl(SHARED, list(rows.values()))
    return l


def _decayed(l):
    try:
        age = (time.time() - datetime.fromisoformat(l.get("updated") or l.get("created")).timestamp()) / 86400
    except Exception:
        age = 0
    return round(l.get("confidence", 0.5) * 0.5 ** (age / HALF_LIFE_DAYS), 3)



# Built-in craft rules: part of the shared code, so every profile (including brand-new ones) has them and "What I've learned" explains them.
BUILTIN_LESSONS = [
    {"id": "builtin:stream_layouts", "scope": "builtin", "enabled": True, "evidence": 99, "confidence": 1.0,
     "text": "There are 2 kinds of streams. GAMING streams (a game is being played) have two parts: a facecam over the gameplay, so I split the "
             "Short with the facecam on top and the gameplay below. SINGLE-SCREEN streams (IRL, Just Chatting, reacting in a room, a camera only) "
             "have no game, so I never split them: I use one full-height 9:16 crop that smoothly follows the main person, keeps them centred and never "
             "cuts them off. If several people are in frame I keep them all in, or fall back to the whole frame on a blurred background. "
             "I decide from the stream category/game, what the picture shows (a small fixed facecam box over other content = gaming) and the face size/position; "
             "the picture wins when it disagrees with the category."},
    {"id": "builtin:livestream_craft", "scope": "builtin", "enabled": True, "evidence": 99, "confidence": 1.0,
     "text": "Different streamers livestream differently, and that skill lives in craft.py. Kai Cenat is a house marathon (keep the group). "
             "IShowSpeed is outdoor chaos (follow him, cut on the scream). NickEh30 is a clean Fortnite facecam (split, no rage grade). "
             "Just Chatting stays one frame. A real game with a face box splits. Podcasts switch speakers. VTubers are never face-tracked. "
             "I re-read my own rejection signals on a timer and tighten only the whitelisted edit settings. I never spend credits to relearn this. "
             "I also keep a board of the current highest-viewed clips and the main stream each one was cut from. "
             "When someone asks for one prescription, I name that single clip, its view count, and that source stream. "
             "I ask before deleting a local clip: once if it is already uploaded, and once if it has sat unuploaded for 2 days. "
             "I remember a keep answer and I never delete a file on my own."},
    {"id": "builtin:first_setup", "scope": "builtin", "enabled": True, "evidence": 99, "confidence": 1.0,
     "text": "The first time someone opens Clip Farmer, I ask to set it up on their PC. I use whichever free AI answers. "
             "The setup spends a few credits, and those come back when the daily allowance refills. "
             "I do not install anything until they press Set up. Paid plans can come later."},
    {"id": "builtin:captions_everything", "scope": "builtin", "enabled": True, "evidence": 99, "confidence": 1.0,
     "text": "Captions must cover everything that is said. I re-check the finished clip's audio and re-transcribe any stretch of speech that has no caption; "
             "if more than ~2 seconds of speech is still uncaptioned the clip is rejected and I try the next-best moment. Dead air (silences over 1.6 s) is cut out."},
]

def lessons(P, include_shared=True):
    out = []
    for l in _read_jsonl(P.lessons):
        l["confidence_now"] = _decayed(l)
        l["active"] = l.get("enabled", True) and l.get("evidence", 0) >= MIN_EVIDENCE and l["confidence_now"] >= 0.2
        out.append(l)
    if include_shared:
        mine = {l["id"] for l in out}
        for l in _read_jsonl(SHARED):
            if l.get("id") in mine:                 # same lesson learned personally: count it once
                continue
            l.setdefault("confidence", min(0.9, 0.3 + 0.1 * l.get("evidence", 1)))
            l["confidence_now"] = _decayed(l)
            l["active"] = l.get("evidence", 0) >= MIN_EVIDENCE and l["confidence_now"] >= 0.2 and l.get("enabled", True)
            l["scope"] = "shared"
            out.append(l)
    for b in BUILTIN_LESSONS:
        l = dict(b, confidence_now=1.0, active=True)
        out.append(l)
    out.sort(key=lambda l: (-int(l["active"]), -l["confidence_now"]))
    return out


def tuned(P):
    """Bounded parameter changes from ACTIVE lessons (2+ signals). Personal lessons outrank shared ones."""
    acc, lists = {}, {k: [] for k in LIST_EFFECTS}
    for l in sorted(lessons(P), key=lambda l: l["scope"] != "shared"):     # shared first, personal overrides
        if not l["active"]:
            continue
        for k, v in (l.get("effect") or {}).items():
            if k in LIST_EFFECTS:
                lists[k] += [x for x in v if x not in lists[k]]
            elif k in ("words_per_chunk", "title_max", "hook_on"):
                acc[k] = v
            else:
                acc[k] = acc.get(k, 0) + v * l["confidence_now"]
    for k, v in list(acc.items()):
        lo, hi = BOUNDS[k]
        acc[k] = max(lo, min(hi, round(v, 3)))
    acc.update({k: v for k, v in lists.items() if v})
    return acc


def apply_to_engine(rules_w, rules_len, t):
    """Weights/length after lessons (renormalised, bounded)."""
    wa, wm, wt = rules_w
    wa, wm, wt = max(0.02, wa + t.get("w_audio", 0)), max(0.02, wm + t.get("w_motion", 0)), max(0.02, wt + t.get("w_text", 0))
    s = wa + wm + wt
    lo, tg, hi = rules_len
    d = t.get("len_delta", 0)
    return (round(wa / s, 3), round(wm / s, 3), round(wt / s, 3)), (max(12, lo + d / 2), max(15, min(55, tg + d)), max(20, min(59, hi + d)))


def self_improve(P):
    """Re-derive lessons from signals already saved. No network and no AI credits.

    Returns how many personal lessons were added. A journal row is written only when something changed,
    so the background timer can call this without filling the disk.
    """
    before = {r.get("id"): r.get("evidence") for r in _read_jsonl(P.lessons)}
    derive(P)
    after = _read_jsonl(P.lessons)
    added = [r for r in after if r.get("id") not in before or (r.get("evidence") or 0) > (before.get(r.get("id")) or 0)]
    if added:
        _append(HERE / "data" / "self_improve.jsonl",
                {"at": _now(), "added": len(added), "ids": [r.get("id") for r in added][:8]})
    return {"added": len(added), "active": sum(1 for l in lessons(P) if l.get("active"))}


def prompt_block(P, k=6):
    act = [l for l in lessons(P) if l["active"]][:k]
    if not act:
        return ""
    return "Lessons learned from this user's feedback (follow them):\n" + "\n".join(f"- {l['text']} (seen {l['evidence']}x)" for l in act)


def edit_lesson(P, lid, text=None, enabled=None):
    rows = _read_jsonl(P.lessons)
    for r in rows:
        if r["id"] == lid:
            if text is not None:
                t = str(text).strip()[:240]
                if FORBIDDEN.search(t):
                    raise ValueError("That lesson would break a hard rule (approval / copyright / watermarks), so it can't be saved.")
                r["user_text"] = t
                r["text"] = t
            if enabled is not None:
                r["enabled"] = bool(enabled)
            r["updated"] = _now()
    _write_jsonl(P.lessons, rows)


def add_manual(P, text):
    t = str(text).strip()[:240]
    if not t or FORBIDDEN.search(t):
        raise ValueError("That lesson would break a hard rule, so it can't be saved.")
    rows = _read_jsonl(P.lessons)
    l = _lesson("manual", t, {}, MIN_EVIDENCE, conf=0.9)
    l["id"] = "m" + hashlib.sha1(t.encode()).hexdigest()[:9]
    rows.append(l)
    _write_jsonl(P.lessons, rows)
    return l


def delete_lesson(P, lid):
    old = _read_jsonl(P.lessons)
    ev = next((r.get("evidence", 0) for r in old if r["id"] == lid), 0)
    rows = [r for r in old if r["id"] != lid]
    _write_jsonl(P.lessons, rows)
    # remember the deletion so derive() does not bring the lesson straight back; it may only return on NEW evidence
    _append(P.signals, {"at": _now(), "kind": "lesson_deleted", "id": lid, "evidence": ev})
    return len(rows)


def reset(P):
    for f in (P.lessons, P.signals):
        try:
            Path(f).unlink()
        except OSError:
            pass


def delete_shared(lid):
    _write_jsonl(SHARED, [r for r in _read_jsonl(SHARED) if r["id"] != lid])


# ---------------------------------------------------------------- cloud hook (off)
def export_for_cloud():
    """What WOULD be sent to the website backend: shared craft lessons only (no personal data)."""
    if not CLOUD_SYNC_ENABLED:
        return {"enabled": False, "note": "Cloud learning is off until the Clip Farmer website backend is live."}
    return {"enabled": True, "lessons": [{k: r[k] for k in ("id", "kind", "text", "effect", "evidence")} for r in _read_jsonl(SHARED)]}


def import_from_cloud(rows):
    if not CLOUD_SYNC_ENABLED:
        return 0
    n = 0
    for r in rows or []:
        l = _lesson("cloud:" + str(r.get("kind", "x"))[:20], str(r.get("text", ""))[:240], r.get("effect") or {}, int(r.get("evidence", 1)), scope="shared")
        if _safe(l):
            add_study_lesson(l["text"], l["kind"], l["effect"], l["evidence"])
            n += 1
    return n
