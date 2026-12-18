r"""Clip Farmer v2 dashboard: a local, chat-first web app (http://127.0.0.1:8765, never exposed to the network).

    ClipFarmerApp.bat           (desktop shortcut "Clip Farmer")
    clipfarmer.bat --app        (same thing from the command line)

Heavy work runs in worker.py subprocesses (one per job, one user per process). This server only serves the UI,
stores chats and starts jobs. Uploads start ONLY from an explicit button press (Approve -> Upload now / Schedule),
which is checked again by the worker. The scheduler thread uploads scheduled clips while the app is open."""
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from flask import Flask, Response, abort, jsonify, request, send_file, send_from_directory  # noqa: E402

import appcore  # noqa: E402
import credits  # noqa: E402
import learn  # noqa: E402
import profiles as users  # noqa: E402

VERSION = "2.0"
PORT = int(os.environ.get("CLIPFARMER_PORT", "8765"))
WEB = HERE / "web"
SESS_FILE = HERE / "data" / "web_sessions.json"
SESSION_DAYS = 7
COOKIE = "cf_sid"
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi")
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 ** 3
_lock = threading.RLock()


# ====================================================================== sessions (separate from the CLI session)
def _sessions():
    return appcore._read(SESS_FILE, {}) or {}


def _new_session(name):
    tok = secrets.token_urlsafe(32)
    with _lock:
        s = {k: v for k, v in _sessions().items() if v.get("exp", 0) > time.time()}
        s[hashlib.sha256(tok.encode()).hexdigest()] = {"user": name, "exp": time.time() + SESSION_DAYS * 86400,
                                                      "created": datetime.now().isoformat(timespec="seconds")}
        appcore._write(SESS_FILE, s)
    return tok


def _end_session(tok):
    with _lock:
        s = _sessions()
        s.pop(hashlib.sha256((tok or "").encode()).hexdigest(), None)
        appcore._write(SESS_FILE, s)


def current_user():
    tok = request.cookies.get(COOKIE)
    if not tok:
        return None
    v = _sessions().get(hashlib.sha256(tok.encode()).hexdigest())
    if not v or v.get("exp", 0) < time.time():
        return None
    try:
        u = users.User(v["user"])
        return u if (u.dir / "profile.json").exists() else None
    except Exception:
        return None


def need_user(fn):
    @wraps(fn)
    def w(*a, **k):
        u = current_user()
        if not u:
            return jsonify(error="Please log in again.", login=True), 401
        return fn(u, *a, **k)
    return w


def need_owner(fn):
    @wraps(fn)
    def w(u, *a, **k):
        if not u.owner:
            return jsonify(error="Only the owner can do that."), 403
        return fn(u, *a, **k)
    return w


@app.before_request
def _csrf():
    """Same-origin only for state changes (custom header forces a CORS preflight that we never allow)."""
    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        if request.headers.get("X-CF") != "1":
            abort(403)
        o = request.headers.get("Origin")
        if o and not re.match(r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$", o):
            abort(403)


@app.after_request
def _headers(r):
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data: blob: https://i.ytimg.com; media-src 'self' blob:; "
                                            "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'")
    return r


def body():
    return request.get_json(silent=True) or {}


def err(msg, code=400):
    return jsonify(error=str(msg)), code


# ====================================================================== auth
@app.post("/api/login")
def api_login():
    b = body()
    name, pw, new_pw = (b.get("user") or "").strip().lower(), b.get("password") or "", b.get("new_password")
    try:
        users.ensure_owner()
        n = users.valid_name(name)
        pf, prof = users._prof(n)
        if prof.get("password") is None:
            if not new_pw:
                return jsonify(first_password=True, user=n)
            if new_pw != b.get("new_password2"):
                return err("The two passwords don't match.")
            users.check_new_password(new_pw)
            prof["password"] = users.hash_password(new_pw)
            users._write_json(pf, prof)
        else:
            if time.time() < float(prof.get("locked_until", 0)):
                return err(f"Too many wrong passwords. Wait {int(prof['locked_until'] - time.time()) + 1}s.", 429)
            if not users.verify_password(pw, prof["password"]):
                prof["fails"] = int(prof.get("fails", 0)) + 1
                if prof["fails"] >= users.MAX_FAILS:
                    prof["locked_until"] = time.time() + users.LOCK_SECONDS
                    prof["fails"] = 0
                users._write_json(pf, prof)
                return err("Wrong username or password.", 401)
            prof["fails"] = 0
            prof["last_login"] = datetime.now().isoformat(timespec="seconds")
            users._write_json(pf, prof)
    except users.UserError as ex:
        return err("Wrong username or password." if "no such user" in str(ex) else str(ex), 401)
    tok = _new_session(n)
    r = jsonify(ok=True, user=n)
    r.set_cookie(COOKIE, tok, max_age=SESSION_DAYS * 86400, httponly=True, samesite="Strict")
    return r


@app.post("/api/signup")
def api_signup():
    b = body()
    if b.get("password") != b.get("password2"):
        return err("The two passwords don't match.")
    try:
        n = users.create_user(b.get("user") or "", b.get("password") or "")
    except users.UserError as ex:
        return err(str(ex))
    tok = _new_session(n)
    r = jsonify(ok=True, user=n)
    r.set_cookie(COOKIE, tok, max_age=SESSION_DAYS * 86400, httponly=True, samesite="Strict")
    return r


@app.post("/api/logout")
def api_logout():
    _end_session(request.cookies.get(COOKIE))
    r = jsonify(ok=True)
    r.delete_cookie(COOKIE)
    return r


@app.get("/api/me")
@need_user
def api_me(u):
    s = appcore.get_settings(u)
    welcome_chat = None
    try:
        import welcome
        welcome_chat = welcome.ensure(u)
    except Exception:
        welcome_chat = None
    return jsonify(user=u.name, owner=u.owner, credits=credits.Wallet(u).status(), settings=s, version=VERSION,
                   welcome_chat=welcome_chat,
                   active_jobs=[_job_brief(j) for j in appcore.list_jobs(u, active_only=True)])


# ====================================================================== jobs
def _job_brief(j):
    return {k: j.get(k) for k in ("id", "kind", "state", "steps", "error", "chat_id", "created", "updated", "result", "credits")} | \
        {"log": (j.get("log") or [])[-3:]}


def start_job(u, kind, spec, chat_id=None):
    jid = appcore.new_job_id()
    appcore._write(appcore.job_file(u, jid), {"id": jid, "kind": kind, "state": "queued", "spec": spec, "chat_id": chat_id,
                                             "created": datetime.now().isoformat(timespec="seconds"), "steps": [], "log": []})
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    logf = open(appcore.paths(u).jobs / f"{jid}.out.txt", "w", encoding="utf-8")
    p = subprocess.Popen([sys.executable, str(HERE / "worker.py"), "--user", u.name, "--job", jid], cwd=str(HERE), env=env,
                         stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    RUNNING[jid] = (u.name, p)
    return jid


RUNNING = {}


@app.get("/api/jobs")
@need_user
def api_jobs(u):
    return jsonify(jobs=[_job_brief(j) for j in appcore.list_jobs(u, active_only=request.args.get("active") == "1")])


@app.get("/api/jobs/<jid>")
@need_user
def api_job(u, jid):
    try:
        j = appcore.read_job(u, jid)
    except ValueError:
        return err("bad job id")
    if not j:
        return err("no such job", 404)
    return jsonify(job=_job_brief(j) | {"log": (j.get("log") or [])[-40:]})


@app.post("/api/jobs/<jid>/cancel")
@need_user
def api_job_cancel(u, jid):
    try:
        f = appcore.job_file(u, jid)
    except ValueError:
        return err("bad job id")
    (f.parent / f"{jid}.cancel").write_text("cancel", encoding="utf-8")
    return jsonify(ok=True)


# ====================================================================== chats
@app.get("/api/chats")
@need_user
def api_chats(u):
    return jsonify(chats=appcore.list_chats(u))


@app.post("/api/chats")
@need_user
def api_chat_new(u):
    return jsonify(id=appcore.new_chat(u))


@app.get("/api/chats/<cid>")
@need_user
def api_chat(u, cid):
    try:
        c = appcore.load_chat(u, cid)
    except ValueError:
        return err("no such chat", 404)
    jobs = {}
    for m in c.get("messages", []):
        if m.get("job") and m["job"] not in jobs:
            try:
                j = appcore.read_job(u, m["job"])
                if j:
                    jobs[m["job"]] = _job_brief(j)
            except ValueError:
                pass
    return jsonify(chat=c, jobs=jobs)


@app.delete("/api/chats/<cid>")
@need_user
def api_chat_del(u, cid):
    try:
        appcore.delete_chat(u, cid)
    except ValueError:
        return err("bad chat id")
    return jsonify(ok=True)


@app.post("/api/chats/<cid>/rename")
@need_user
def api_chat_rename(u, cid):
    t = (body().get("title") or "").strip()[:60]
    try:
        f = appcore._chat_file(u, cid)
        c = appcore._read(f)
        c["title"] = t or c.get("title")
        appcore._write(f, c)
    except Exception:
        return err("no such chat", 404)
    return jsonify(ok=True)


@app.post("/api/chats/<cid>/message")
@need_user
def api_chat_msg(u, cid):
    b = body()
    text = (b.get("text") or "").strip()[:4000]
    files = [Path(f).name for f in (b.get("files") or [])][:3]
    if not text and not files:
        return err("Type something or attach a video.")
    try:
        appcore.load_chat(u, cid)
    except ValueError:
        return err("no such chat", 404)
    m = appcore.append_chat(u, cid, {"role": "user", "text": text, "files": files})
    jid = start_job(u, "chat", {"text": text, "files": files, "msg": m["id"]}, chat_id=cid)
    return jsonify(ok=True, job=jid, msg=m)


def _find_card(u, cid, mid, idx):
    c = appcore.load_chat(u, cid)
    for m in c["messages"]:
        if m.get("id") == mid:
            cards = m.get("cards") or []
            if 0 <= idx < len(cards):
                return c, m, cards
    raise ValueError("card not found")


@app.post("/api/chats/<cid>/card")
@need_user
def api_card(u, cid):
    """Answer a card: confirm/cancel a job, or pick a multiple-choice answer. This is the explicit button press."""
    b = body()
    try:
        c, m, cards = _find_card(u, cid, b.get("msg"), int(b.get("index", -1)))
    except (ValueError, TypeError):
        return err("That card is gone. Ask again?")
    card = cards[int(b["index"])]
    act = b.get("action")
    if card.get("type") == "question":
        if card.get("answered"):
            return err("Already answered.")
        ans = str(b.get("answer") or "")[:80]
        card["answered"] = ans
        appcore.update_chat_msg(u, cid, m["id"], cards=cards)
        um = appcore.append_chat(u, cid, {"role": "user", "text": ans})
        jid = start_job(u, "chat", {"text": ans, "msg": um["id"]}, chat_id=cid)
        return jsonify(ok=True, job=jid)
    if card.get("type") != "confirm" or card.get("state") != "pending":
        return err("This was already handled.")
    if act == "cancel":
        card["state"] = "cancelled"
        appcore.update_chat_msg(u, cid, m["id"], cards=cards)
        if card.get("action") == "delete_local":
            import space
            note = space.answer(u, card.get("spec") or {}, False)
            appcore.append_chat(u, cid, {"role": "assistant", "text": note["text"]})
        elif card.get("action") == "pc_setup":
            import welcome
            welcome.mark(u, "skipped")
            appcore.append_chat(u, cid, {"role": "assistant", "text": "Left the PC as it is. Say “set up this PC” whenever you want me to try."})
        return jsonify(ok=True)
    if act != "confirm":
        return err("bad action")
    spec = dict(card.get("spec") or {})
    over = b.get("options") or {}
    if card["action"] == "clip_job":
        import worker
        if over.get("ctype") in worker.CTYPES:
            spec["ctype"] = over["ctype"]
        if over.get("style") in worker.STYLES:
            spec["style"] = over["style"]
        if str(over.get("count", "")).isdigit():
            spec["count"] = max(1, min(int(over["count"]), 10))
        info = card.get("source_info") or {}
        spec["estimate"] = worker.estimate_clip_job(u, info, spec.get("count", 3))
        w = credits.Wallet(u)
        if not w.can(spec["estimate"]):
            st = w.status()
            return err(f"This needs ~{spec['estimate']} credits and you have {st['balance']}. Credits refill {st['refill_in']}. "
                       "Try fewer clips.", 402)
        jid = start_job(u, "clip", spec, chat_id=cid)
    elif card["action"] == "study":
        jid = start_job(u, "study", {"videos": int(spec.get("videos", 5)), "idle_only": False}, chat_id=cid)
    elif card["action"] == "pc_setup":
        import welcome
        setup_cost = welcome.cost()
        w = credits.Wallet(u)
        if not w.can(setup_cost):
            st = w.status()
            return err(f"Setup uses {setup_cost} credits and you have {st['balance']}. They refill {st['refill_in']}.", 402)
        jid = start_job(u, "setup", {"estimate": setup_cost}, chat_id=cid)
        welcome.mark(u, "running")
        card["state"] = "confirmed"
        card["job"] = jid
        card["spec"] = spec
        appcore.update_chat_msg(u, cid, m["id"], cards=cards)
        appcore.append_chat(u, cid, {"role": "assistant", "text": "Setting this PC up with a free AI…",
                                     "cards": [{"type": "progress", "job": jid}], "job": jid})
        return jsonify(ok=True, job=jid)
    elif card["action"] == "delete_local":
        import space
        note = space.answer(u, spec, True)
        card["state"] = "confirmed"
        card["spec"] = spec
        appcore.update_chat_msg(u, cid, m["id"], cards=cards)
        appcore.append_chat(u, cid, {"role": "assistant", "text": note["text"]})
        return jsonify(ok=True, deleted=note["deleted"])
    else:
        return err("unknown action")
    card["state"] = "confirmed"
    card["job"] = jid
    card["spec"] = spec
    upd = {"cards": cards}
    if card["action"] == "clip_job" and m.get("text"):
        n = int(spec.get("count", 3))
        txt = m["text"].replace(" (pick how many clips below)", "")
        txt = re.sub(r"the best (\d+ )?moments?(\(s\))?", f"the best {n} moment{'s' if n != 1 else ''}", txt, count=1)
        upd["text"] = txt
    appcore.update_chat_msg(u, cid, m["id"], **upd)
    import converse
    appcore.append_chat(u, cid, {"role": "assistant", "text": converse.ack_text(card["action"], spec), "cards": [{"type": "progress", "job": jid}], "job": jid})
    return jsonify(ok=True, job=jid)


# ====================================================================== uploads of source files (drag-drop / attach)
@app.post("/api/upload")
@need_user
def api_upload(u):
    f = request.files.get("file")
    if not f or not f.filename:
        return err("No file.")
    name = re.sub(r"[^A-Za-z0-9_.\-]", "_", Path(f.filename).name)[-80:]
    if not name.lower().endswith(VIDEO_EXT):
        return err("That isn't a video file (mp4, mov, mkv, webm).")
    dst = appcore.paths(u).uploads_tmp / name
    f.save(str(dst))
    return jsonify(ok=True, name=name, mb=round(dst.stat().st_size / 1024 / 1024, 1))


# ====================================================================== queue
@app.get("/api/clips")
@need_user
def api_clips(u):
    st = request.args.get("status")
    clips = appcore.list_clips(u, status=st.split(",") if st else None)
    return jsonify(clips=clips, counts=_counts(u), limits=_limits(u))


def _counts(u):
    from collections import Counter
    return dict(Counter(c["status"] for c in appcore.list_clips(u)))


def _limits(u):
    """Uploads today / cap and quota for the default channel (read-only, never fails)."""
    try:
        import csv
        P = appcore.paths(u)
        today = datetime.now().strftime("%Y-%m-%d")
        n = 0
        try:
            with open(P.data / "uploads.csv", encoding="utf-8", newline="") as f:
                n = sum(1 for r in csv.DictReader(f) if r.get("timestamp", "").startswith(today))
        except OSError:
            pass
        chs = appcore.channels(u)
        cap = next((c["daily_cap"] for c in chs if c["default"]), 3)
        return {"uploads_today": n, "daily_cap": cap, "units_per_upload": 1600, "daily_units": 10000,
                "channels": chs}
    except Exception:
        return {}


@app.get("/api/clips/<stem>")
@need_user
def api_clip(u, stem):
    try:
        d = appcore.load_clip(u, stem)
    except ValueError:
        return err("no such clip", 404)
    y = (d.get("captions") or {}).get("youtube") or {}
    return jsonify(clip={"stem": d["stem"], "title": y.get("title", ""), "description": y.get("description", ""),
                         "hashtags": y.get("hashtags", []), "duration": d.get("duration"), "size_mb": d.get("size_mb"),
                         "status": (d.get("review") or {}).get("status", "pending"), "review": d.get("review"),
                         "ctype": d.get("ctype"), "layout": d.get("layout"), "beats": d.get("beats", []), "hook": d.get("hook"),
                         "edits": d.get("edits", [])[:40], "self_review": d.get("self_review"), "export_check": d.get("export_check"),
                         "moment": d.get("moment"), "made_by": d.get("made_by", "clipper"), "trend": d.get("trend"),
                         "meta_by": d.get("meta_by"), "created": d.get("created"), "window": d.get("window"),
                         "lessons_applied": d.get("lessons_applied"), "rating": appcore.rating_brief(u, d["stem"])})


@app.post("/api/clips/<stem>/rate")
@need_user
def api_clip_rate(u, stem):
    """Ask every reachable free AI model to rate this clip (background; advisory only)."""
    try:
        appcore.load_clip(u, stem)
    except ValueError:
        return err("no such clip", 404)
    import selfrate
    return jsonify(ok=True, started=selfrate.start_background(u, [stem], None, force=True))


@app.post("/api/clips/<stem>/edit")
@need_user
def api_clip_edit(u, stem):
    b = body()
    try:
        d, diff = appcore.edit_meta(u, stem, b.get("title"), b.get("description"), b.get("hashtags"))
    except ValueError as ex:
        return err(ex)
    P = appcore.paths(u)
    if diff["before"]["title"] != diff["after"]["title"]:
        learn.signal(P, "edit_title", **learn.title_diff_features(diff["before"]["title"], diff["after"]["title"]),
                     **learn.clip_features(d))
    if diff["before"]["hashtags"] != diff["after"]["hashtags"] or diff["before"]["description"] != diff["after"]["description"]:
        learn.signal(P, "edit_meta", fields=[k for k in ("description", "hashtags") if diff["before"][k] != diff["after"][k]])
    return jsonify(ok=True, diff=diff)


@app.post("/api/clips/<stem>/reject")
@need_user
def api_clip_reject(u, stem):
    b = body()
    reasons = [r for r in (b.get("reasons") or []) if r in learn.REJECT_REASONS][:4] or ["other"]
    try:
        d = appcore.load_clip(u, stem)
        if (d.get("review") or {}).get("status") in ("uploaded", "uploading"):
            return err("That clip is already uploaded.")
        appcore.set_review(u, stem, "rejected", reasons=reasons, note=str(b.get("note") or "")[:200])
    except ValueError as ex:
        return err(ex)
    learn.signal(appcore.paths(u), "reject", reasons=reasons, **learn.clip_features(d))
    return jsonify(ok=True, lessons=[l["text"] for l in learn.lessons(appcore.paths(u)) if l["active"]][:5])


@app.post("/api/clips/<stem>/restore")
@need_user
def api_clip_restore(u, stem):
    try:
        appcore.set_review(u, stem, "pending")
    except ValueError as ex:
        return err(ex)
    return jsonify(ok=True)


@app.post("/api/clips/<stem>/approve")
@need_user
def api_clip_approve(u, stem):
    """The ONLY way a clip gets released for upload: the user presses a button in the confirmation dialog."""
    b = body()
    mode = b.get("mode")                    # upload_now | schedule | approve
    privacy = b.get("privacy") if b.get("privacy") in ("private", "unlisted", "public") else appcore.get_settings(u)["privacy"]
    if b.get("confirm") is not True:
        return err("Confirm in the dialog first.")
    try:
        d = appcore.load_clip(u, stem)
    except ValueError as ex:
        return err(ex)
    st = (d.get("review") or {}).get("status", "pending")
    if st in ("uploaded", "uploading"):
        return err("Already uploaded.")
    chk = d.get("export_check") or {}
    if chk and not chk.get("ok", True):
        return err("This clip failed the export check (" + "; ".join(chk.get("issues", [])[:2]) + "). Re-make it first.")
    if mode not in ("upload_now", "schedule", "approve"):
        return err("Pick Upload now, Schedule or Approve only.")
    w = credits.Wallet(u)
    cost = credits.admin()["costs"]["upload"]
    if mode != "approve" and not appcore.channels(u):
        return err("No YouTube channel is connected to this profile yet. You can still use Approve only; "
                   "a parent can connect a channel with  clipfarmer.bat --channel NAME --auth")
    if mode != "approve" and not w.can(cost):
        return err(f"Uploading costs {cost} credits and you're out. Refill {w.status()['refill_in']}.", 402)
    extra = {"approved_by_button": True, "approved_at": datetime.now().isoformat(timespec="seconds"), "privacy": privacy,
             "channel": b.get("channel")}
    learn.signal(appcore.paths(u), "approve", **learn.clip_features(d))
    if mode == "schedule":
        try:
            when = datetime.fromisoformat(str(b.get("when")))
        except ValueError:
            return err("Pick a date and time.")
        if when < datetime.now() - timedelta(minutes=1):
            return err("That time is in the past.")
        appcore.set_review(u, stem, "scheduled", scheduled_at=when.isoformat(timespec="minutes"), **extra)
        return jsonify(ok=True, status="scheduled")
    if mode == "upload_now":
        appcore.set_review(u, stem, "approved", **extra)
        jid = start_job(u, "upload", {"stem": stem, "privacy": privacy, "channel": b.get("channel"), "dry_run": bool(b.get("dry_run"))},
                        chat_id=b.get("chat_id"))
        return jsonify(ok=True, status="uploading", job=jid)
    appcore.set_review(u, stem, "approved", **extra)
    return jsonify(ok=True, status="approved")


@app.post("/api/clips/<stem>/unschedule")
@need_user
def api_clip_unschedule(u, stem):
    try:
        d = appcore.load_clip(u, stem)
        if (d.get("review") or {}).get("status") not in ("scheduled", "approved", "failed"):
            return err("Not scheduled.")
        appcore.set_review(u, stem, "pending", scheduled_at=None, approved_by_button=False)
    except ValueError as ex:
        return err(ex)
    return jsonify(ok=True)


@app.post("/api/clips/<stem>/trim")
@need_user
def api_clip_trim(u, stem):
    """Manual trim: cut seconds from the start/end of the finished clip (a learning signal too)."""
    b = body()
    try:
        cs, ce = float(b.get("cut_start") or 0), float(b.get("cut_end") or 0)
    except ValueError:
        return err("bad numbers")
    try:
        d = appcore.load_clip(u, stem)
    except ValueError as ex:
        return err(ex)
    if (d.get("review") or {}).get("status") in ("uploaded", "uploading", "scheduled"):
        return err("Unschedule it first.")
    import editkit as E
    src = Path(d["file"])
    dur = E.probe(src)["dur"]
    a, z = max(0.0, cs), max(0.5, dur - max(0.0, ce))
    if z - a < 5:
        return err("That would leave less than 5 seconds.")
    work = appcore.paths(u).work / f"trim_{secrets.token_hex(3)}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        tmp = work / "t.mp4"
        E.run_op("trim", src, tmp, {"start": a, "end": z}, work=work)
        E.export(tmp, work / "o.mp4")
        os.replace(work / "o.mp4", src)
        chk = E.export_check(src)
        d["export_check"] = chk
        d["duration"] = round(chk.get("dur") or (z - a), 1)
        d["size_mb"] = round(src.stat().st_size / 1024 / 1024, 1)
        d.setdefault("trims", []).append({"cut_start": a, "cut_end": round(dur - z, 2)})
        try:
            E.ff(["-ss", "1.0", "-i", src, "-frames:v", "1", "-vf", "scale=540:960", str(src.with_suffix(".jpg"))])
        except Exception:
            pass
        appcore.save_clip(u, d)
    finally:
        import shutil
        shutil.rmtree(work, ignore_errors=True)
    learn.signal(appcore.paths(u), "trim", cut_start=round(a, 2), cut_end=round(dur - z, 2), **learn.clip_features(d))
    return jsonify(ok=True, duration=d["duration"])


@app.delete("/api/clips/<stem>")
@need_user
def api_clip_delete(u, stem):
    try:
        d = appcore.load_clip(u, stem)
    except ValueError as ex:
        return err(ex)
    if (d.get("review") or {}).get("status") in ("uploading", "scheduled"):
        return err("Unschedule it first.")
    appcore.delete_clip_files(u, stem)
    return jsonify(ok=True)


@app.get("/media/<kind>/<stem>")
@need_user
def media(u, kind, stem):
    try:
        d = appcore.load_clip(u, stem)
    except ValueError:
        abort(404)
    ready = appcore.paths(u).ready.resolve()
    mp4 = Path(d["file"])
    if not mp4.is_file():
        mp4 = ready / mp4.name
    p = {"video": mp4, "thumb": Path(d.get("screenshot") or mp4.with_suffix(".jpg")),
         "sheet": Path(d.get("sheet") or str(mp4.with_suffix("")) + ".sheet.jpg")}.get(kind)
    if not p:
        abort(404)
    if not p.is_file() and kind == "thumb":
        alt = [ready / f"{stem}.jpg", ready / "screens" / f"{stem}.jpg", appcore.paths(u).clip_root / "screens" / f"{stem}.jpg"]
        p = next((a for a in alt if a.is_file()), None)
        if p is None:
            return _thumb_from_video(mp4, ready / f"{stem}.jpg")
    try:
        rp = p.resolve()
        if ready not in rp.parents and appcore.paths(u).clip_root.resolve() not in rp.parents:
            abort(403)
    except OSError:
        abort(404)
    if not rp.is_file():
        abort(404)
    return send_file(str(rp), conditional=True, max_age=0)


def _thumb_from_video(mp4, out):
    try:
        import editkit as E
        E.ff(["-ss", "1.0", "-i", mp4, "-frames:v", "1", "-vf", "scale=540:960", str(out)])
        return send_file(str(out), conditional=True)
    except Exception:
        abort(404)


# ====================================================================== stats / learned / credits / settings
@app.get("/api/stats")
@need_user
def api_stats(u):
    import stats
    return jsonify(stats=stats.cached(u))


@app.post("/api/stats/refresh")
@need_user
def api_stats_refresh(u):
    return jsonify(job=start_job(u, "stats", {}))


@app.get("/api/lessons")
@need_user
def api_lessons(u):
    import study
    P = appcore.paths(u)
    sigs = learn._read_jsonl(P.signals)
    from collections import Counter
    return jsonify(lessons=learn.lessons(P), tuned=learn.tuned(P), signals=dict(Counter(s["kind"] for s in sigs)),
                   recent_signals=[{k: v for k, v in s.items() if k in ("at", "kind", "reasons", "before", "after", "issues", "views", "cut_start", "cut_end")}
                                   for s in sigs[-12:]][::-1],
                   journal=study.read_journal(40), share=appcore.get_settings(u).get("share_lessons"), owner=u.owner,
                   cloud_sync=learn.CLOUD_SYNC_ENABLED)


@app.post("/api/lessons")
@need_user
def api_lesson_add(u):
    try:
        l = learn.add_manual(appcore.paths(u), str(body().get("text") or "")[:200])
    except ValueError as ex:
        return err(ex)
    return jsonify(ok=True, lesson=l)


@app.post("/api/lessons/<lid>")
@need_user
def api_lesson_edit(u, lid):
    b = body()
    try:
        learn.edit_lesson(appcore.paths(u), lid, text=b.get("text"), enabled=b.get("enabled"))
    except ValueError as ex:
        return err(ex)
    return jsonify(ok=True)


@app.delete("/api/lessons/<lid>")
@need_user
def api_lesson_del(u, lid):
    if lid.startswith("shared:") and u.owner:
        learn.delete_shared(lid.split(":", 1)[1])
    else:
        learn.delete_lesson(appcore.paths(u), lid)
    return jsonify(ok=True)


@app.post("/api/lessons/reset")
@need_user
def api_lesson_reset(u):
    if body().get("confirm") is not True:
        return err("confirm first")
    learn.reset(appcore.paths(u))
    return jsonify(ok=True)


@app.get("/api/style_guide")
@need_user
def api_style_guide(u):
    try:
        g = (HERE / "skills" / "STYLE_GUIDE.md").read_text(encoding="utf-8")
    except OSError:
        g = ""
    return jsonify(text=g)


@app.post("/api/study/now")
@need_user
def api_study_now(u):
    if any(j.get("kind") == "study" for j in appcore.list_jobs(u, active_only=True)):
        return err("A study session is already running.")
    return jsonify(job=start_job(u, "study", {"videos": int(body().get("videos") or 5), "idle_only": False}))


@app.get("/api/credits")
@need_user
def api_credits(u):
    w = credits.Wallet(u)
    a = credits.admin()
    return jsonify(status=w.status(), history=w.history(80), costs=a["costs"], plans=a.get("plans"), study_free_daily=a["study_free_daily"])


@app.get("/api/settings")
@need_user
def api_settings(u):
    out = {"settings": appcore.get_settings(u), "channels": appcore.channels(u), "owner": u.owner}
    try:
        import worker
        worker.load_user_env(u)
        import providers
        ch = providers.ProviderChain(log=lambda *a, **k: None)
        out["providers"] = [{"name": n, "label": l, "ok": ok, "why": why} for n, l, ok, why in ch.status()]
    except Exception as ex:
        out["providers"] = [{"name": "?", "label": "AI providers", "ok": False, "why": str(ex)[:120]}]
    if u.owner:
        out["admin"] = credits.admin()
        out["users"] = [{"name": n, "credits": credits.Wallet(users.User(n)).status()} for n in users.list_users()]
    try:
        import knowledge
        kb = knowledge.load()
        out["kb"] = {"streamers": len(kb.get("streamers", {})), "updated": kb.get("updated")}
    except Exception:
        out["kb"] = {}
    return jsonify(out)


@app.post("/api/settings")
@need_user
def api_settings_save(u):
    return jsonify(settings=appcore.set_settings(u, body()))


@app.post("/api/admin")
@need_user
@need_owner
def api_admin(u):
    try:
        return jsonify(admin=credits.set_admin(u, body()))
    except (ValueError, PermissionError) as ex:
        return err(ex)


@app.post("/api/admin/grant")
@need_user
@need_owner
def api_grant(u):
    b = body()
    try:
        target = users.User(b.get("user") or "")
        if not (target.dir / "profile.json").exists():
            return err("no such user")
        bal = credits.Wallet(target).grant(u, int(b.get("amount") or 0), note=str(b.get("note") or "admin grant")[:60])
    except (ValueError, PermissionError, users.UserError) as ex:
        return err(ex)
    return jsonify(ok=True, balance=bal)


@app.post("/api/kb/refresh")
@need_user
@need_owner
def api_kb_refresh(u):
    return jsonify(job=start_job(u, "kb", {"limit": int(body().get("limit") or 40)}))


@app.get("/api/kb/search")
@need_user
def api_kb_search(u):
    import knowledge
    q = (request.args.get("q") or "").strip()
    e = knowledge.lookup(q, live=False) if q else None
    import worker
    return jsonify(result=worker.streamer_card(e) if e else None)


# ====================================================================== static SPA
@app.get("/")
def index():
    return send_from_directory(WEB, "index.html", max_age=0)


@app.get("/static/<path:p>")
def static_files(p):
    return send_from_directory(WEB, p, max_age=0)


@app.get("/favicon.ico")
def favicon():
    return send_from_directory(WEB, "logo.svg", mimetype="image/svg+xml")


# ====================================================================== background: scheduler, study loop, reaper
def _all_users():
    out = []
    for n in users.list_users():
        try:
            out.append(users.User(n))
        except Exception:
            pass
    return out


def scheduler_tick():
    now = datetime.now()
    for u in _all_users():
        for c in appcore.list_clips(u, status="scheduled"):
            try:
                when = datetime.fromisoformat(c.get("scheduled_at") or "")
            except ValueError:
                continue
            if when <= now:
                d = appcore.load_clip(u, c["stem"])
                rv = d.get("review") or {}
                if not rv.get("approved_by_button"):
                    continue
                if any(j.get("kind") == "upload" and (j.get("spec") or {}).get("stem") == c["stem"]
                       for j in appcore.list_jobs(u, active_only=True)):
                    continue
                start_job(u, "upload", {"stem": c["stem"], "privacy": rv.get("privacy"), "channel": rv.get("channel")})


_last_study = {}
_last_improve = {}


def study_tick():
    for u in _all_users():
        s = appcore.get_settings(u)
        if not s.get("study_mode"):
            continue
        if time.time() - _last_study.get(u.name, 0) < 30 * 60:
            continue
        if any(j.get("kind") == "study" for j in appcore.list_jobs(u, active_only=True)):
            continue
        _last_study[u.name] = time.time()
        start_job(u, "study", {"videos": 3, "idle_only": bool(s.get("study_idle_only", True))})


def improve_tick():
    """Re-read saved rejection signals and tighten lessons. No downloads and no AI credits."""
    import learn
    for u in _all_users():
        if time.time() - _last_improve.get(u.name, 0) < 6 * 3600:
            continue
        if any(j.get("kind") in ("clip", "chat") for j in appcore.list_jobs(u, active_only=True)):
            continue
        _last_improve[u.name] = time.time()
        try:
            learn.self_improve(appcore.paths(u))
        except Exception:
            pass


def space_tick():
    """Ask about local copies. Never deletes; the user answers the card."""
    import space
    for u in _all_users():
        if any(j.get("kind") == "clip" for j in appcore.list_jobs(u, active_only=True)):
            continue
        try:
            space.offer(u)
        except Exception:
            pass


def reaper_tick():
    for jid, (name, p) in list(RUNNING.items()):
        if p.poll() is not None:
            RUNNING.pop(jid, None)
            try:
                u = users.User(name)
                j = appcore.read_job(u, jid)
                if j and j.get("state") in ("queued", "running"):
                    j.update(state="error", error="The worker stopped unexpectedly (see the job log).")
                    appcore._write(appcore.job_file(u, jid), j)
            except Exception:
                pass


def background():
    n = 0
    while True:
        try:
            reaper_tick()
            if n % 6 == 0:
                scheduler_tick()
            if n % 30 == 5:
                study_tick()
            if n % 60 == 15:
                improve_tick()
            if n == 2 or n % 360 == 20:
                space_tick()
        except Exception as ex:
            print("background:", ex)
        n += 1
        time.sleep(5)


def mark_stale_jobs():
    """Jobs left 'running' by a crash/reboot are marked as stopped on start."""
    for u in _all_users():
        for j in appcore.list_jobs(u, active_only=True):
            j.update(state="error", error="Clip Farmer was closed while this was running.")
            appcore._write(appcore.job_file(u, j["id"]), j)


def main(open_browser=True):
    users.ensure_owner()
    mark_stale_jobs()
    threading.Thread(target=background, daemon=True).start()
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Clip Farmer {VERSION} running at {url}  (close this window to stop)")
    if open_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    try:
        from waitress import serve
        serve(app, host="127.0.0.1", port=PORT, threads=12, channel_timeout=600)
    except ImportError:
        app.run(host="127.0.0.1", port=PORT, threaded=True)


if __name__ == "__main__":
    main(open_browser="--no-browser" not in sys.argv)
