"""First visit: ask once to set Clip Farmer up on this PC.

The setup uses whichever free AI answers. It spends a few credits. Those come back
when the daily allowance refills. Nothing is installed until the user presses Set up.
"""
import json
from datetime import datetime

import appcore
import credits

ASKED, DONE, SKIPPED, RUNNING = "asked", "done", "skipped", "running"


def cost():
    return int(credits.admin()["costs"].get("pc_setup", 5))


def _path(user):
    return appcore.paths(user).udir / "welcome.json"


def load(user):
    try:
        return json.loads(_path(user).read_text(encoding="utf-8"))
    except Exception:
        return {}


def save(user, data):
    p = _path(user)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def needs_welcome(owner, state, n_chats, n_clips):
    """A brand-new profile only. Someone who already has chats, clips, or an answer is left alone."""
    if owner:
        return False
    if state in (ASKED, DONE, SKIPPED, RUNNING):
        return False
    if n_chats or n_clips:
        return False
    return True


def text(setup_cost=None, daily=None):
    setup_cost = cost() if setup_cost is None else int(setup_cost)
    daily = credits.admin()["daily_refill"] if daily is None else int(daily)
    return (
        "Set up Clip Farmer on this PC?\n\n"
        "I'll use whichever free AI is available, online or on this PC, and finish the setup for you. "
        f"This uses {setup_cost} credits. Your free allowance is {daily} a day and it refills, so this usage comes back. "
        "Paid plans can come later.\n\n"
        "I won't install or change anything unless you press Set up."
    )


def _card(setup_cost):
    return {"type": "confirm", "action": "pc_setup", "state": "pending",
            "estimate": setup_cost, "spec": {"estimate": setup_cost}}


def ensure(user):
    """Post the one-time question. Returns the chat id while it is still waiting, else None."""
    mem = load(user)
    if needs_welcome(user.owner, mem.get("state"), len(appcore.list_chats(user)), len(appcore.list_clips(user))):
        cid = appcore.new_chat(user, "Set up Clip Farmer")
        msg = appcore.append_chat(user, cid, {"role": "assistant", "text": text(), "cards": [_card(cost())]})
        mem = {"state": ASKED, "chat": cid, "msg": msg["id"], "at": datetime.now().isoformat(timespec="seconds")}
        save(user, mem)
    if mem.get("state") == ASKED and mem.get("chat"):
        return mem["chat"]
    return None


def mark(user, state):
    mem = load(user)
    mem["state"] = state
    mem["at"] = datetime.now().isoformat(timespec="seconds")
    save(user, mem)
    return mem


def ask_again(user):
    """A later 'set up this PC'. Does not repeat a finished setup or an open question."""
    mem = load(user)
    if mem.get("state") == DONE:
        return {"text": "This PC is already set up. Paste a link whenever you want a clip.", "chat": mem.get("chat")}
    if mem.get("state") in (ASKED, RUNNING) and mem.get("chat"):
        return {"text": "The setup question is already in your chat. I won't install anything until you press Set up.",
                "chat": mem["chat"]}
    cid = mem.get("chat")
    try:
        if cid:
            appcore.load_chat(user, cid)
        else:
            raise ValueError("no chat")
    except Exception:
        cid = appcore.new_chat(user, "Set up Clip Farmer")
    msg = appcore.append_chat(user, cid, {"role": "assistant", "text": text(), "cards": [_card(cost())]})
    mem.update(state=ASKED, chat=cid, msg=msg["id"], at=datetime.now().isoformat(timespec="seconds"))
    save(user, mem)
    return {"text": "I asked again in the setup chat. Nothing is installed until you press Set up.", "chat": cid}
