r"""Clip Farmer v2 agent tools, added to tools.TOOLS by tools.py (one import line at the end).

The AI can only call these whitelisted functions: the v2 clip engine, the editing toolkit (editkit ops),
meme library, self-review, streamer knowledge, trend check, playbook, study. None of them upload or post.
Uploading stays in tools.upload_youtube (typed y/n confirmation) or the dashboard's Approve button."""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _user():
    import tools
    if tools.USER is not None:
        return tools.USER
    import profiles
    profiles.ensure_owner()
    return profiles.User(profiles.OWNER)


class _CliJob:
    """Minimal stand-in for worker.Job so the v2 pipeline can run inside the CLI agent."""
    def __init__(self, user, ctx, spec):
        import appcore
        self.user, self.P, self.spec, self.kind = user, appcore.paths(user), spec, "clip"
        self.jid = appcore.new_job_id()
        self.chat_id = None
        self.d = {"id": self.jid, "kind": "clip", "spec": spec, "steps": [], "log": []}
        self._say = ctx.say

    def start(self, steps):
        self.d["steps"] = [{"key": k, "label": l, "state": "pending"} for k, l in steps]

    def step(self, key, state="active", detail=None, label=None):
        if state == "active" and (label or detail):
            self._say(f"   [{label or key}] {detail or ''}".rstrip())
        elif state in ("done", "skipped") and detail:
            self._say(f"   [{key}] {detail}")

    def say(self, text, *a, **k):
        self._say("   " + str(text))

    def check_cancel(self):
        pass

    def reply(self, *a, **k):
        return None

    def update_reply(self, *a, **k):
        pass

    def save(self, *a, **k):
        pass


def t_make_clips(ctx, source, count=3, content_type="auto", style="auto"):
    """source = a YouTube/Twitch link, a local file path, or 'streamer:NAME'."""
    import worker
    from tools import ToolError
    user = _user()
    src = str(source or "").strip()
    if not src:
        raise ToolError("give a link, a local file path, or streamer:NAME")
    if src.lower().startswith("streamer:"):
        spec_src = {"type": "streamer", "value": src.split(":", 1)[1].strip(), "streamer": src.split(":", 1)[1].strip()}
    elif re.match(r"https?://", src):
        spec_src = {"type": "url", "value": src}
    else:
        spec_src = {"type": "file", "value": src}
    count = max(1, min(int(count or 3), 6))
    try:
        info = worker.probe_source(user, spec_src)
    except Exception as ex:
        raise ToolError(str(ex)[:200])
    est = worker.estimate_clip_job(user, info, count)
    spec = {"source": spec_src, "count": count, "ctype": content_type if content_type in worker.CTYPES else "auto",
            "style": style if style in worker.STYLES else "auto", "estimate": est}
    job = _CliJob(user, ctx, spec)
    try:
        res = worker.run_clip(job)
    except Exception as ex:
        raise ToolError(str(ex)[:300])
    import appcore
    out = []
    for stem in res["clips"]:
        d = appcore.load_clip(user, stem)
        out.append({"stem": stem, "title": d["captions"]["youtube"]["title"], "duration": d["duration"], "layout": d["layout"],
                    "beats": [b["kind"] for b in d.get("beats", [])], "self_review_ok": d["self_review"].get("ok")})
    return {"clips": out, "note": "in the review queue (pending). They upload only after Aman approves them "
                                  "(dashboard Approve button, or upload_youtube with his typed y)."}


def _ready_mp4(stem):
    import appcore
    from tools import ToolError
    try:
        d = appcore.load_clip(_user(), stem)
    except ValueError:
        raise ToolError(f"no clip '{stem}' in the queue")
    if (d.get("review") or {}).get("status") in ("uploaded", "uploading", "scheduled"):
        raise ToolError("that clip is already uploaded/scheduled; edits are locked")
    return d, Path(d["file"])


def t_edit_clip(ctx, stem, op, args=None):
    """Apply ONE whitelisted editkit op to a queued clip, re-export and re-check it."""
    import appcore
    import editkit as E
    import shutil
    from tools import ToolError
    if op not in E.OPS or op in ("export",):
        raise ToolError(f"unknown op '{op}'. Use one of: " + ", ".join(k for k in E.OPS if k != "export"))
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            raise ToolError("args must be a JSON object")
    d, mp4 = _ready_mp4(stem)
    user = _user()
    P = appcore.paths(user)
    work = P.work / f"edit_{stem[:30]}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        tmp = work / "op.mp4"
        E.run_op(op, mp4, tmp, args or {}, work=work, user_dir=str(P.udir))
        E.export(tmp, work / "out.mp4")
        chk = E.export_check(work / "out.mp4")
        if not chk["ok"]:
            raise ToolError("the edit broke the export rules: " + "; ".join(chk["issues"]) + " (original kept)")
        shutil.copyfile(work / "out.mp4", mp4)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    d.setdefault("edits", []).append(f"agent: {op} {json.dumps(args or {})[:120]}")
    d["export_check"] = chk
    d["duration"] = round(chk.get("dur") or d.get("duration") or 0, 1)
    d["size_mb"] = round(mp4.stat().st_size / 1024 / 1024, 1)
    appcore.save_clip(user, d)
    return {"ok": True, "stem": stem, "op": op, "duration": d["duration"], "size_mb": d["size_mb"]}


def t_self_review(ctx, stem):
    import editkit as E
    d, mp4 = _ready_mp4(stem)
    r = E.self_review(mp4)
    return {"ok": r["ok"], "issues": r["issues"], "suggested_fixes": r["fixes"][:4]}


def t_list_memes(ctx, tag=""):
    d = json.loads((HERE / "assets" / "memes" / "memes.json").read_text(encoding="utf-8"))
    tag = (tag or "").lower()
    rows = [{"name": a["id"], "kind": a.get("type") or a.get("kind"), "mood": a.get("mood"), "when": a.get("when")} for a in d.get("assets", [])
            if not tag or tag in (" ".join(a.get("tags", [])) + " " + a["id"] + " " + str(a.get("mood", ""))).lower()]
    user_dir = HERE / "assets" / "memes" / "user"
    own = [p.stem for p in user_dir.glob("*") if p.suffix.lower() in (".png", ".wav", ".mp3", ".mp4", ".gif")] if user_dir.exists() else []
    return {"assets": rows[:60], "your_own": own[:40], "use": "edit_clip(stem, op='meme_insert'|'sticker'|'sfx', args={name, at, ...})"}


def t_lookup_streamer(ctx, name):
    import knowledge
    import worker
    from tools import ToolError
    e = knowledge.lookup(name, say=ctx.say)
    if not e:
        raise ToolError(f"no streamer found for '{name}'")
    return worker.streamer_card(e) | {"brief": knowledge.brief(e)}


def t_trend_check(ctx, topic):
    import credits
    import knowledge
    credits.Wallet(_user()).spend(credits.admin()["costs"]["trend_check"], "trend_check", note=str(topic)[:40])
    e = knowledge.lookup(topic, live=False)
    r = knowledge.trend_check(topic, e, say=ctx.say)
    return {k: r.get(k) for k in ("summary", "terms", "moods", "games")} | {"examples": (r.get("examples") or [])[:5]}


def t_read_playbook(ctx, section=""):
    import worker
    return {"text": worker._playbook_section(section)}


def t_study_now(ctx, videos=3):
    import study
    rows = study.study_session(max_videos=max(1, min(int(videos or 3), 10)), daily_cap=50, idle_only=False, say=ctx.say)
    return {"studied": len(rows), "journal": [j["text"] for j in study.read_journal(min(5, len(rows) + 1))]}


def t_queue(ctx, status="pending"):
    import appcore
    return {"clips": [{"stem": c["stem"], "title": c["title"], "status": c["status"], "duration": c["duration"]}
                      for c in appcore.list_clips(_user(), status=status or None)[:20]]}


def register(tools_mod):
    S, I = {"type": "string"}, {"type": "integer"}
    import editkit
    fn = tools_mod._fn
    new = [
        fn("make_clips", "v2 engine: find the best moments in a link / local file / 'streamer:NAME', edit them (captions, hook, memes, "
                         "facecam layout) and put them in the review queue. Does NOT upload.",
           {"source": S, "count": I, "content_type": {"type": "string", "enum": ["auto", "stream", "gaming", "podcast", "irl", "tutorial", "sports", "general"]},
            "style": {"type": "string", "enum": ["auto", "hype", "funny", "rage", "clutch", "storytime"]}}, ["source"]),
        fn("edit_clip", "Apply one editing-toolkit op to a queued clip. ops: " + ", ".join(k for k in editkit.OPS if k != "export")
           + ". args is a JSON object (see read_playbook).", {"stem": S, "op": S, "args": {"type": "object"}}, ["stem", "op"]),
        fn("self_review", "Check a queued clip for black/frozen frames, silence, size, loudness and resolution.", {"stem": S}, ["stem"]),
        fn("list_memes", "Meme/sticker/sound library (self-made or CC0) plus the user's own drop-ins. Optional tag filter.", {"tag": S}),
        fn("lookup_streamer", "Facts about a streamer from the knowledge base (live lookup on a miss).", {"name": S}, ["name"]),
        fn("trend_check", "What audiences want right now for a topic or streamer (public YouTube + Twitch).", {"topic": S}, ["topic"]),
        fn("read_playbook", "Read the editing playbook section (e.g. funny, clutch, podcast, meme, pacing, examples).", {"section": S}),
        fn("study_now", "Study a few popular public Shorts (analysis only) to improve the style guide.", {"videos": I}),
        fn("review_queue", "List clips in the v2 review queue (status pending/approved/scheduled/uploaded/rejected).", {"status": S}),
    ]
    funcs = {"make_clips": t_make_clips, "edit_clip": t_edit_clip, "self_review": t_self_review, "list_memes": t_list_memes,
             "lookup_streamer": t_lookup_streamer, "trend_check": t_trend_check, "read_playbook": t_read_playbook,
             "study_now": t_study_now, "review_queue": t_queue}
    have = {t["function"]["name"] for t in tools_mod.TOOLS}
    tools_mod.TOOLS.extend(t for t in new if t["function"]["name"] not in have)
    tools_mod.FUNCS.update(funcs)
    tools_mod.TOOL_NAMES.update(funcs)
    # never upload a clip the user rejected in the review queue; mark v2 queue state after a CLI upload
    orig = tools_mod.FUNCS["upload_youtube"]

    def upload_guarded(ctx, stem, privacy="public", channel=None):
        import appcore
        try:
            d = appcore.load_clip(_user(), stem)
            st = (d.get("review") or {}).get("status")
        except Exception:
            d, st = None, None
        if st == "rejected":
            raise tools_mod.ToolError("that clip was rejected in the review queue; restore it first")
        r = orig(ctx, stem, privacy=privacy, channel=channel)
        if d is not None and isinstance(r, dict) and r.get("uploaded"):
            try:
                appcore.set_review(_user(), stem, "uploaded", link=r.get("link"), video_id=r.get("video_id"), via="cli",
                                   approved_by_button=False, approved_by_cli=True)
            except Exception:
                pass
        return r
    upload_guarded.__signature__ = __import__("inspect").signature(orig)
    tools_mod.FUNCS["upload_youtube"] = upload_guarded


SYSTEM_V2 = """
Clip Farmer v2 (preferred for new clips): make_clips(source, count, content_type, style) finds moments with audio/motion/speech
scoring, picks a layout (split facecam, active speaker, face crop, blur fill), adds animated captions, a hook and meme edits, then
self-reviews and puts the clips in the REVIEW QUEUE. Polish one with edit_clip(stem, op, args): plan -> edit -> self_review -> fix.
Follow the editing playbook (read_playbook) and the style guide. Never upload a clip unless Aman asked to post in this message."""


def system_extra(user):
    """Extra system prompt: v2 tools, style guide summary, top lessons."""
    import appcore
    import learn
    s = SYSTEM_V2
    try:
        g = (HERE / "skills" / "STYLE_GUIDE.md").read_text(encoding="utf-8")
        s += "\nStyle guide (auto-learned from public Shorts):\n" + g[:1200]
    except OSError:
        pass
    try:
        lb = learn.prompt_block(appcore.paths(user))
        if lb:
            s += "\n" + lb
    except Exception:
        pass
    return s
