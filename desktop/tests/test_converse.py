"""Offline checks for converse.py (chat vs work gate, reply cleanup, preferences, history). No AI or network needed."""
import pathlib, sys, tempfile
HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import converse as c

ok = bad = 0
def check(name, cond):
    global ok, bad
    print(("PASS " if cond else "FAIL ") + name); ok += bool(cond); bad += (not cond)

WORK = ["make 3 NickEh30 villain Shorts", "can you make me a funny short from NickEh30", "make a short from https://youtu.be/abc123xyz00",
        "3 funny shorts of Kai Cenat", "clip NickEh30", "make me 2 clips", "https://youtu.be/abc123xyz00", "farm kai cenat"]
CHAT = ["hey", "what can you do?", "lol that clip was fire", "make it shorter", "make it funnier", "that short was so good", "how do I make clips?",
        "do you make shorts?", "thanks!", "is this a good video? https://youtu.be/abc123xyz00", "the video was too long", "do the second one"]
for t in WORK: check("work: " + t, c.is_work_request(t))
for t in CHAT: check("chat: " + t, not c.is_work_request(t))
check("dropped file = work", c.is_work_request("", True))
check("'this video' without link asks for the source", c.needs_source("make a short from this video") and not c.needs_source("make 3 shorts of kai"))
check("raw tool JSON is blocked", c.clean_reply('{"name":"propose_clip_job","arguments":{}}') == "")
check("filler stripped", "Let me know" not in c.clean_reply("Nice pick. Let me know if you need anything else!"))
check("think tags stripped", c.clean_reply("<think>x</think>Hey!") == "Hey!")
class U: pass
u = U(); u.dir = pathlib.Path(tempfile.mkdtemp())
check("prefs saved", c.learn_from(u, "call me Sam, I like funny clips, my favorite streamer is NickEh30") and c.default_style(u, "auto") == "funny" and c.default_streamer(u) == "NickEh30")
check("secrets are never saved", c.learn_from(u, "my password is x call me Bob") == [] and c.prefs(u)["name"] == "Sam")
check("forget works", c.learn_from(u, "forget my preferences") and c.prefs(u) == {})
msgs = [{"id": "1", "role": "user", "text": "hey"}, {"id": "2", "role": "assistant", "text": "hi"},
        {"id": "3", "role": "assistant", "text": "ready", "cards": [{"type": "clip", "stem": "s1"}]}, {"id": "4", "role": "user", "text": "make it shorter"}]
h = c.build_history(msgs, "4")
check("history ends before the current message and starts with the user", h[0]["role"] == "user" and "make it shorter" not in str(h))
check("activity notes mention the finished clip", "Villain" in c.activity_notes(msgs, "4", lambda s: {"title": "Villain moment", "duration": 31})[0])
big = [{"id": str(i), "role": "user" if i % 2 == 0 else "assistant", "text": "x" * 600} for i in range(40)]
check("history respects the budget", sum(len(m["content"]) for m in c.build_history(big, None, budget=3000)) <= 3700)
print(f"{ok} passed, {bad} failed"); sys.exit(1 if bad else 0)
