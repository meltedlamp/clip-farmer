"""Ask before any local clip is deleted. Clip Farmer never decides this itself.

Two cases, both a question:
- already uploaded: ask whether to delete the copy on this PC
- not uploaded for 2 days: ask whether to delete it to free space

A "keep" answer is remembered, so that clip is not asked about again for the same reason.
"""
import json
from datetime import datetime, timedelta

import appcore
import learn

STALE_AFTER = timedelta(days=2)
UPLOADED = "uploaded"
STALE = "stale"
KINDS = (UPLOADED, STALE)
_STALE_STATUS = ("pending", "approved", "rejected", "failed")


def _mem_path(user):
    return appcore.paths(user).udir / "space.json"


def load_mem(user):
    try:
        data = json.loads(_mem_path(user).read_text(encoding="utf-8"))
    except Exception:
        data = {}
    data.setdefault("keep", [])
    data.setdefault("open", {})
    return data


def save_mem(user, mem):
    p = _mem_path(user)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(mem, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def _key(kind, stem):
    return f"{kind}:{stem}"


def _age(created, now):
    try:
        return now - datetime.fromisoformat(created)
    except Exception:
        return None


def classify(rows, now=None, kept=(), stale_after=STALE_AFTER):
    """Split clips into the two ask-lists. Scheduled and in-progress uploads are left alone."""
    now = now or datetime.now()
    kept = set(kept or ())
    uploaded, stale = [], []
    for row in rows or []:
        stem = row.get("stem")
        status = row.get("status")
        if not stem or status in ("uploading", "scheduled"):
            continue
        if status == "uploaded":
            if _key(UPLOADED, stem) not in kept:
                uploaded.append(row)
        elif status in _STALE_STATUS:
            age = _age(row.get("created"), now)
            if age is not None and age >= stale_after and _key(STALE, stem) not in kept:
                stale.append(row)
    return uploaded, stale


def allowed(row, kind):
    """A yes only deletes a clip that is still in the state the question was about."""
    status = (row or {}).get("status")
    if status in ("uploading", "scheduled"):
        return False
    if kind == UPLOADED:
        return status == "uploaded"
    if kind == STALE:
        return status in _STALE_STATUS
    return False


def _blurb(kind, rows):
    lines = []
    for row in rows[:8]:
        title = row.get("title") or row.get("stem")
        mb = row.get("size_mb")
        lines.append(f"• {title}" + (f" ({mb} MB)" if mb else ""))
    extra = len(rows) - len(lines)
    if extra > 0:
        lines.append(f"• and {extra} more")
    body = "\n".join(lines)
    if kind == UPLOADED:
        return ("These clips are already uploaded, and the files are still on this PC.\n\n"
                + body + "\n\nDelete the copies on this PC? I will not delete them unless you press Delete.")
    return ("These clips have been here for at least 2 days and were never uploaded.\n\n"
            + body + "\n\nDelete them to free space? I will not delete them unless you press Delete.")


def _card_pending(user, rec):
    if not rec or not rec.get("chat") or not rec.get("msg"):
        return False
    try:
        chat = appcore.load_chat(user, rec["chat"])
    except Exception:
        return False
    for msg in chat.get("messages") or []:
        if msg.get("id") != rec["msg"]:
            continue
        for card in msg.get("cards") or []:
            if card.get("action") == "delete_local" and card.get("state") == "pending":
                return True
    return False


def _chat(user, mem):
    cid = mem.get("chat")
    if cid:
        try:
            appcore.load_chat(user, cid)
            return cid
        except Exception:
            pass
    cid = appcore.new_chat(user, "Disk space")
    mem["chat"] = cid
    return cid


def offer(user, now=None):
    """Post a question for each case that has clips and no unanswered question. Deletes nothing."""
    mem = load_mem(user)
    uploaded, stale = classify(appcore.list_clips(user), now=now, kept=mem.get("keep"))
    groups = ((UPLOADED, uploaded), (STALE, stale))
    posted = 0
    cid = None
    for kind, rows in groups:
        if not rows:
            mem.get("open", {}).pop(kind, None)
            continue
        if _card_pending(user, (mem.get("open") or {}).get(kind)):
            continue
        cid = cid or _chat(user, mem)
        msg = appcore.append_chat(user, cid, {
            "role": "assistant",
            "text": _blurb(kind, rows),
            "cards": [{
                "type": "confirm",
                "action": "delete_local",
                "state": "pending",
                "spec": {"kind": kind, "stems": [r["stem"] for r in rows]},
            }],
        })
        mem.setdefault("open", {})[kind] = {"chat": cid, "msg": msg["id"], "stems": [r["stem"] for r in rows],
                                            "at": datetime.now().isoformat(timespec="seconds")}
        posted += 1
    save_mem(user, mem)
    return {"asked": posted, "uploaded": len(uploaded), "stale": len(stale)}


def answer(user, spec, yes):
    """The user's button. yes deletes only clips still in that state. no remembers them."""
    kind = (spec or {}).get("kind")
    stems = [s for s in ((spec or {}).get("stems") or []) if isinstance(s, str)]
    mem = load_mem(user)
    if kind not in KINDS or not stems:
        return {"deleted": 0, "text": "That question is out of date, so I left every file where it is."}
    by_stem = {c["stem"]: c for c in appcore.list_clips(user)}
    deleted, skipped = [], []
    if yes:
        for stem in stems:
            row = by_stem.get(stem)
            if row and allowed(row, kind):
                appcore.delete_clip_files(user, stem)
                deleted.append(stem)
            else:
                skipped.append(stem)
        learn.signal(appcore.paths(user), "space_choice", choice="delete", kind=kind, n=len(deleted))
        text = (f"Deleted {len(deleted)} clip(s) from this PC." if deleted else
                "I left them. They are no longer in the state that question was about.")
        if skipped and deleted:
            text += f" Left {len(skipped)} alone because their state changed."
    else:
        keep = set(mem.get("keep") or [])
        for stem in stems:
            keep.add(_key(kind, stem))
        mem["keep"] = sorted(keep)
        learn.signal(appcore.paths(user), "space_choice", choice="keep", kind=kind, n=len(stems))
        text = "Keeping them on this PC. I won't ask about those again."
    mem.get("open", {}).pop(kind, None)
    save_mem(user, mem)
    return {"deleted": len(deleted) if yes else 0, "text": text}
