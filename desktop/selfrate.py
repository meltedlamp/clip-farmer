r"""Clip Farmer self-rating: every free AI model that is reachable judges a finished clip, we combine their votes.

Advisory only: a rating never deletes, rejects, blocks or re-edits a clip. Shared code for EVERY profile.

  evidence(clip)          facts the judges get: transcript, title/hook, length, layout, edits, checks, source context
  frames_b64(path)        one tiny 4-frame contact sheet (for vision-capable models only)
  parse_rating(raw)       robust JSON reader for whatever a small or big model wrote -> clean dict or None
  combine(votes)          median-based outlier drop, mean score, averaged sub-scores, merged + de-duplicated suggestions
  pick_judges(chain)      one judge per configured provider (up to 2 local Ollama models), unavailable ones are skipped
  rate_clip(user, stem)   the whole thing; result is saved next to the clip as <stem>.rating.json (never touches the clip's own json)
  start_background(...)   run it in a separate process so delivering clips is never slowed down
"""
import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAX_JUDGES = 8
STALE_RUNNING_S = 20 * 60
QUALITY_KEYS = ("editing", "audio", "captions", "framing", "pacing")
VALUE_KEYS = ("hook", "entertainment", "shorts_fit")
_ALIASES = {"entertainment": ("entertainment", "watchability", "fun", "engagement"), "shorts_fit": ("shorts_fit", "shortsfit", "shorts fit", "fit"),
            "hook": ("hook", "hook_strength"), "editing": ("editing", "edit", "cuts"), "audio": ("audio", "sound"),
            "captions": ("captions", "subtitles", "caption"), "framing": ("framing", "layout", "crop"), "pacing": ("pacing", "pace")}
# model names that accept pictures (checked by name; a rejected picture just means that model is asked without it)
_VISION_RE = re.compile(r"gemini|gemma-?[34]|gpt-4o|gpt-4\.1|gpt-5|llama-?4|llama-?3\.2.*vision|pixtral|mistral-(?:small|medium)|"
                        r"qwen.*vl|llava|minicpm-v|moondream|nemotron.*(?:vl|vision)|minimax-m3|^openrouter/free$", re.I)


# --------------------------------------------------------------------------- files
def rating_file(P, stem):
    return Path(P.ready) / f"{stem}.rating.json"


def _read(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _write(p, data):
    p = Path(p)
    tmp = str(p) + f".{os.getpid()}.tmp"
    Path(tmp).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def load(P, stem):
    r = _read(rating_file(P, stem))
    if not isinstance(r, dict):
        return None
    if r.get("state") == "running" and time.time() - float(r.get("started_ts") or 0) > STALE_RUNNING_S:
        r = {"state": "failed", "reason": "the rating took too long and was stopped", "clip": stem}
    return r


def brief(P, stem):
    r = load(P, stem)
    if not r:
        return None
    return {k: v for k, v in r.items() if k not in ("evidence_note",)}


# --------------------------------------------------------------------------- evidence
def _mmss(t):
    t = max(0, int(t))
    return f"{t // 60}:{t % 60:02d}"


def transcript(words, limit=1100):
    out, nxt = [], 0.0
    for w in words or []:
        word = str(w.get("w") or w.get("word") or "").strip()
        if not word:
            continue
        t = w.get("s", w.get("start", 0)) or 0
        if t >= nxt:
            out.append(f"[{_mmss(t)}]")
            nxt = t + 8
        out.append(word)
    txt = " ".join(out)
    return txt[:limit] + (" …" if len(txt) > limit else "")


def _edit_names(edits, n=14):
    names = []
    for e in edits or []:
        if isinstance(e, dict):
            nm = e.get("op") or e.get("kind") or e.get("name") or e.get("type")
        else:
            nm = str(e)
        if nm:
            names.append(str(nm)[:24])
    seen, uniq = set(), []
    for nm in names:
        if nm not in seen:
            seen.add(nm)
            uniq.append(nm)
    return uniq[:n]


def evidence(clip):
    """Plain-text facts about one finished clip, compact enough for a small local model."""
    y = (clip.get("captions") or {}).get("youtube") or {}
    lay = clip.get("layout")
    lay = (lay.get("mode") if isinstance(lay, dict) else lay) or "unknown"
    mom = clip.get("moment") or {}
    chk = clip.get("export_check") or {}
    gate = clip.get("quality_gate") or {}
    sr = clip.get("self_review") or {}
    beats = [b.get("kind") for b in (clip.get("beats") or []) if isinstance(b, dict) and b.get("kind")]
    lines = [
        f"Title: {y.get('title') or '(none)'}",
        f"On-screen hook text: {clip.get('hook') or '(none)'}",
        f"Length: {clip.get('duration')} s, vertical {chk.get('width')}x{chk.get('height')}, {chk.get('mb') or clip.get('size_mb')} MB",
        f"Content type: {clip.get('ctype') or 'unknown'}; layout: {lay}",
        f"Edits applied: {', '.join(_edit_names(clip.get('edits'))) or 'none listed'}; meme beats: {', '.join(beats) or 'none'}",
        f"Loudness: {chk.get('lufs')} LUFS (target about -14); dead air: {clip.get('dead_air_s')} s; captions cover {clip.get('caption_coverage')} of speech",
        f"Automated checks: export {'ok' if chk.get('ok', True) else 'FAILED: ' + '; '.join(chk.get('issues') or [])}; "
        f"quality gate {'passed' if gate.get('ok', True) else 'FAILED: ' + '; '.join(gate.get('failed') or [])}; "
        f"self-review {'clean' if sr.get('ok', True) else 'issues: ' + '; '.join(sr.get('issues') or [])}",
        f"Source: {mom.get('streamer') or 'unknown creator'} on {mom.get('platform') or '?'}, '{(mom.get('title') or '')[:80]}'"
        + (f", {mom.get('views'):,} views" if isinstance(mom.get("views"), int) else ""),
    ]
    if clip.get("trend"):
        lines.append(f"Trend context: {str(clip['trend'])[:140]}")
    tr = transcript(clip.get("words"))
    lines.append("Transcript (captions, with time marks): " + (tr or "(no speech detected)"))
    return "\n".join(lines)


SYSTEM = ("You are a strict, fair editor of YouTube Shorts. Judge ONE finished clip using only the evidence given"
          "{img}. Scoring: 5 = average, 7 = good, 8 = very good, 10 = almost never. Do not be generous. "
          "If the evidence can't show something, score it 5. Reply with ONE JSON object and nothing else, exactly this shape:\n"
          '{"quality":{"editing":N,"audio":N,"captions":N,"framing":N,"pacing":N},'
          '"viewer_value":{"hook":N,"entertainment":N,"shorts_fit":N},"overall":N,'
          '"suggestions":["...","..."]}\n'
          "N is a whole number 1-10. quality = how well it is made. viewer_value = how good it is for a viewer: hook strength in the first "
          "seconds, entertainment/watchability, fit for Shorts. suggestions = 1 to 3 concrete fixes for THIS clip, each under 15 words.")


def build_messages(ev_text, image_b64=None):
    sysm = SYSTEM.replace("{img}", " and the 4 sample frames (left to right through the clip)" if image_b64 else "")
    user_text = "CLIP EVIDENCE\n" + ev_text + "\n\nReturn the JSON now."
    if image_b64:
        content = [{"type": "text", "text": user_text}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image_b64}}]
    else:
        content = user_text
    return [{"role": "system", "content": sysm}, {"role": "user", "content": content}]


def frames_b64(video_path, n=4, work_dir=None):
    """A tiny contact sheet (n frames, 180x320 each) as base64 JPEG, or None. Cheap: one ffmpeg call."""
    import base64
    import editkit
    out = Path(work_dir or Path(video_path).parent) / (Path(video_path).stem + ".rate_frames.jpg")
    try:
        dur = float(editkit.probe(str(video_path))["dur"])
        vf = (f"fps={n / max(dur, 1):.4f},scale=180:320:force_original_aspect_ratio=decrease,"
              f"pad=180:320:(ow-iw)/2:(oh-ih)/2,tile={n}x1")
        subprocess.run([editkit.find_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(video_path), "-vf", vf,
                        "-frames:v", "1", "-q:v", "6", str(out)], capture_output=True, timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        data = out.read_bytes()
        return base64.b64encode(data).decode("ascii") if 0 < len(data) < 400_000 else None
    except Exception:
        return None
    finally:
        try:
            out.unlink()
        except OSError:
            pass


# --------------------------------------------------------------------------- parsing
def _num(v):
    """Any way a model writes a score -> float 1..10, or None."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        x = float(v)
    else:
        s = str(v).strip()
        m = re.search(r"(-?\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)", s)
        if m and float(m.group(2)) > 0:
            x = float(m.group(1)) / float(m.group(2)) * 10
        else:
            m = re.search(r"-?\d+(?:\.\d+)?", s)
            if not m:
                return None
            x = float(m.group(0))
    if x != x or x <= 0:
        return None
    if x > 10:
        x = x / 10 if x <= 100 else 10
    return max(1.0, min(10.0, x))


def _first_json(raw):
    txt = re.sub(r"<think>.*?(?:</think>|$)", "", raw or "", flags=re.S | re.I)
    dec = json.JSONDecoder()
    best = None
    for m in re.finditer(r"\{", txt):
        frag = txt[m.start():]
        for cand in (frag, re.sub(r",\s*([}\]])", r"\1", frag)):
            try:
                obj, _ = dec.raw_decode(cand)
            except ValueError:
                continue
            if isinstance(obj, dict):
                if any(k in obj for k in ("overall", "quality", "viewer_value", "suggestions", "score")):
                    return obj
                best = best or obj
            break
    return best


def _pick(d, key):
    for a in _ALIASES.get(key, (key,)):
        for k, v in d.items():
            if str(k).lower().replace(" ", "_") == a.replace(" ", "_"):
                n = _num(v)
                if n is not None:
                    return n
    return None


def parse_rating(raw):
    """-> {"overall": float, "subs": {key: float}, "suggestions": [str]} or None when there is no usable score."""
    obj = _first_json(raw)
    subs, overall, sugg = {}, None, []
    if obj:
        flat = {}
        for grp in ("quality", "viewer_value", "value", "viewer"):
            if isinstance(obj.get(grp), dict):
                flat.update({str(k).lower(): v for k, v in obj[grp].items()})
        flat.update({str(k).lower(): v for k, v in obj.items() if not isinstance(v, (dict, list))})
        for k in QUALITY_KEYS + VALUE_KEYS:
            v = _pick(flat, k)
            if v is not None:
                subs[k] = round(v, 1)
        overall = _num(obj.get("overall", obj.get("score", obj.get("overall_score", obj.get("rating")))))
        s = obj.get("suggestions", obj.get("suggestion", obj.get("improvements", [])))
        if isinstance(s, str):
            s = re.split(r"\n+|;\s+|(?<=[.!?])\s+(?=[A-Z])", s)
        for item in s if isinstance(s, list) else []:
            if isinstance(item, dict):
                item = item.get("text") or item.get("suggestion") or item.get("fix") or ""
            t = re.sub(r"^\s*(?:[-*\d.)]+\s*)", "", str(item)).strip().strip('"')
            if len(t) >= 6:
                sugg.append(t[:140])
    else:   # not JSON at all: last resort, look for "overall: 7"
        m = re.search(r"overall[^0-9]{0,20}(\d+(?:\.\d+)?)(?:\s*/\s*10)?", raw or "", re.I)
        overall = _num(m.group(1)) if m else None
    if overall is None and subs:
        overall = statistics.mean(subs.values())
    if overall is None:
        return None
    return {"overall": round(float(overall), 1), "subs": subs, "suggestions": sugg[:3]}


# --------------------------------------------------------------------------- combining
def _tokens(s):
    return {w for w in re.findall(r"[a-z0-9']+", s.lower()) if len(w) > 2 and w not in ("the", "and", "for", "with", "your", "that", "this", "more")}


def _same(a, b):
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return a.strip().lower() == b.strip().lower()
    return len(ta & tb) / len(ta | tb) >= 0.5


def combine(votes):
    """votes: [{provider, model, overall, subs, suggestions, vision}] -> one rating dict, or None without a usable vote."""
    valid = [v for v in votes if v.get("overall") is not None]
    if not valid:
        return None
    if len(valid) >= 3:
        med = statistics.median(v["overall"] for v in valid)
        kept = [v for v in valid if abs(v["overall"] - med) <= 3]
    else:
        kept = valid
    overall = round(statistics.mean(v["overall"] for v in kept), 1)
    score = max(1, min(10, int(overall + 0.5)))
    subs = {}
    for k in QUALITY_KEYS + VALUE_KEYS:
        xs = [v["subs"][k] for v in kept if k in (v.get("subs") or {})]
        if xs:
            subs[k] = round(statistics.mean(xs), 1)
    merged = []
    for v in kept:
        who = f"{v.get('provider')}/{v.get('model')}"
        for t in v.get("suggestions") or []:
            for m in merged:
                if _same(m["text"], t):
                    if who not in m["_who"]:
                        m["_who"].append(who)
                    break
            else:
                merged.append({"text": t, "_who": [who]})
    merged.sort(key=lambda m: -len(m["_who"]))
    sugg = [{"text": m["text"], "votes": len(m["_who"])} for m in merged[:5]]
    models = [{"provider": v.get("provider"), "model": v.get("model"), "overall": v["overall"], "vision": bool(v.get("vision")),
               "outlier": not any(v is k for k in kept)} for v in valid]
    return {"overall": overall, "score": score, "n": len(kept), "subscores": subs, "suggestions": sugg, "models": models,
            "spread": round(max(v["overall"] for v in kept) - min(v["overall"] for v in kept), 1)}


# --------------------------------------------------------------------------- judges
def is_vision(model):
    return bool(_VISION_RE.search(model or ""))


def pick_judges(chain, max_judges=MAX_JUDGES):
    """[(provider, [models])]: one judge per usable provider (local Ollama: up to 2 pulled models). Unusable providers are skipped."""
    out, skipped = [], []
    for p in chain.providers:
        ok, why = p.availability()
        if not ok:
            skipped.append({"provider": p.name, "why": why})
            continue
        if time.time() < p.cooldown_until:
            skipped.append({"provider": p.name, "why": "hit its free limit a moment ago"})
            continue
        models = [m for m in p.models if m not in p.dead_models]
        if not models:
            continue
        if p.is_local:
            out += [(p, [m]) for m in models[:2]]
        else:
            models.sort(key=lambda m: not is_vision(m))     # prefer a model that can see the frames
            out.append((p, models[:3]))
    return out[:max_judges], skipped


def ask_judge(p, models, ev_text, image_b64, timeout=None):
    """Ask one provider (trying its next model if one fails). Returns a vote dict or {"error": why}."""
    import openai
    timeout = timeout or (240 if p.is_local else 75)
    why = "no answer"
    for model in models[:3]:
        use_img = bool(image_b64) and is_vision(model)
        json_mode = True
        for _attempt in range(3):
            try:
                kw = dict(model=model, messages=build_messages(ev_text, image_b64 if use_img else None), temperature=0.2,
                          max_tokens=500, timeout=timeout)
                if p.extra_body:
                    kw["extra_body"] = p.extra_body
                if json_mode:
                    kw["response_format"] = {"type": "json_object"}
                t0 = time.time()
                r = p.client().chat.completions.create(**kw)
                raw = (r.choices[0].message.content or "") if r.choices else ""
                got = parse_rating(raw)
                if got:
                    return {"provider": p.name, "model": model, "vision": use_img, "secs": round(time.time() - t0, 1), **got}
                why = f"{model}: unreadable answer"
                if json_mode:
                    json_mode = False
                    continue
                break
            except openai.RateLimitError:
                p.cooldown_until = time.time() + 120
                return {"error": "hit its free limit", "provider": p.name}
            except (openai.AuthenticationError, openai.PermissionDeniedError):
                p.disabled_reason = "key rejected - check .env"
                return {"error": "key rejected", "provider": p.name}
            except (openai.APIConnectionError, openai.APITimeoutError):
                p.cooldown_until = time.time() + 60
                return {"error": "no answer in time", "provider": p.name}
            except (openai.BadRequestError, openai.NotFoundError, openai.UnprocessableEntityError):
                if use_img:
                    use_img = False
                    continue
                if json_mode:
                    json_mode = False
                    continue
                p.dead_models.add(model)
                why = f"{model}: not usable"
                break
            except Exception as ex:
                why = f"{model}: {type(ex).__name__}"
                break
    return {"error": why, "provider": p.name}


def run_judges(judges, ev_text, image_b64, ask=ask_judge):
    votes, skipped = [], []
    if not judges:
        return votes, skipped
    with ThreadPoolExecutor(max_workers=len(judges)) as ex:
        futs = [(p, ex.submit(ask, p, models, ev_text, image_b64)) for p, models in judges]
        for p, f in futs:
            try:
                r = f.result(timeout=330)
            except Exception as e:
                r = {"error": type(e).__name__, "provider": p.name}
            if r.get("error"):
                skipped.append({"provider": r.get("provider") or p.name, "why": r["error"]})
            else:
                votes.append(r)
    return votes, skipped


# --------------------------------------------------------------------------- chat line
def chat_line(title, r):
    """One short, friendly line in Clip Farmer's chat voice. Only states what the rating really says."""
    s, n = r["score"], r["n"]
    who = f"{n} AI model{'s' if n != 1 else ''}"
    t = (title or "that clip").strip()
    t = (t[:42] + "…") if len(t) > 43 else t
    tip = (r.get("suggestions") or [{}])[0].get("text", "").rstrip(" .!")
    if s >= 8:
        return f"Rated “{t}”: **{s}/10** from {who} 🔥" + (f" Small tip: {tip}." if tip else "")
    if s >= 5:
        return f"“{t}” scored **{s}/10** from {who}." + (f" Easiest win: {tip}." if tip else "")
    return (f"“{t}” scored **{s}/10** from {who}, so it may need some work." + (f" {tip[:1].upper() + tip[1:]}." if tip else "") +
            " It's only advice. Nothing was removed, your call.")


# --------------------------------------------------------------------------- the whole rating
def rate_clip(user, stem, chat_id=None, ask=ask_judge, judges=None, image=None):
    import appcore
    P = appcore.paths(user)
    clip = appcore.load_clip(user, stem)
    started = {"clip": stem, "state": "running", "started": datetime.now().isoformat(timespec="seconds"), "started_ts": time.time()}
    _write(rating_file(P, stem), started)
    try:
        ev = evidence(clip)
        skipped = []
        if judges is None:
            import providers
            import worker
            worker.load_user_env(user)
            chain = providers.ProviderChain(log=lambda *a, **k: None)
            judges, skipped = pick_judges(chain)
        if image is None and any(is_vision(m) for _p, ms in judges for m in ms):
            image = frames_b64(clip.get("file") or "", work_dir=P.work)
        votes, sk2 = run_judges(judges, ev, image, ask)
        skipped += sk2
        res = combine(votes)
        if not res:
            out = {"clip": stem, "state": "failed", "rated_at": datetime.now().isoformat(timespec="seconds"), "skipped": skipped,
                   "reason": "no AI model gave a usable rating" + (" (none are set up or reachable right now)" if not judges else "")}
            _write(rating_file(P, stem), out)
            return out
        res.update({"clip": stem, "state": "done", "rated_at": datetime.now().isoformat(timespec="seconds"), "skipped": skipped,
                    "frames": bool(image), "version": 1})
        _write(rating_file(P, stem), res)
        if chat_id:
            try:
                y = (clip.get("captions") or {}).get("youtube") or {}
                appcore.append_chat(user, chat_id, {"role": "assistant", "text": chat_line(y.get("title"), res), "cards": [{"type": "clip", "stem": stem}]})
            except Exception:
                pass
        return res
    except Exception as ex:
        out = {"clip": stem, "state": "failed", "reason": f"{type(ex).__name__}: {str(ex)[:120]}"}
        _write(rating_file(P, stem), out)
        return out


# --------------------------------------------------------------------------- background launcher + CLI
def start_background(user, stems, chat_id=None, force=False):
    """Rate these clips in a separate process. Returns how many were started (skips ones already rated/rating unless force)."""
    import appcore
    P = appcore.paths(user)
    todo = []
    for s in stems:
        cur = load(P, s)
        if cur and cur.get("state") == "running":
            continue
        if cur and cur.get("state") == "done" and not force:
            continue
        todo.append(s)
    if not todo:
        return 0
    for s in todo:
        _write(rating_file(P, s), {"clip": s, "state": "running", "started": datetime.now().isoformat(timespec="seconds"), "started_ts": time.time()})
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    logf = open(P.jobs / f"rate_{int(time.time())}.out.txt", "w", encoding="utf-8")
    subprocess.Popen([sys.executable, str(HERE / "selfrate.py"), "--user", user.name, "--stems", ",".join(todo), "--chat", chat_id or ""],
                     cwd=str(HERE), env=env, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return len(todo)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--stems", required=True)
    ap.add_argument("--chat", default="")
    a = ap.parse_args()
    sys.path.insert(0, str(HERE))
    import profiles
    user = profiles.User(a.user)
    for stem in [s for s in a.stems.split(",") if s]:
        r = rate_clip(user, stem, chat_id=a.chat or None)
        print(stem, r.get("state"), r.get("score"), r.get("n"), r.get("reason") or "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
