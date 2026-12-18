"""Offline checks for selfrate.py: parsing, combining, evidence, sidecar files, judge flow with fake judges. No AI needed."""
import json, pathlib, sys, tempfile, types
HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import selfrate as sr

ok = bad = 0
def check(name, cond, extra=""):
    global ok, bad
    print(("PASS " if cond else "FAIL ") + name, "" if cond else extra); ok += bool(cond); bad += (not cond)

good = '{"quality":{"editing":7,"audio":6,"captions":8,"framing":7,"pacing":6},"viewer_value":{"hook":8,"entertainment":7,"shorts_fit":8},"overall":7,"suggestions":["Cut the first 2 seconds of silence","Make the hook text bigger"]}'
p = sr.parse_rating(good)
check("clean JSON parsed", p and p["overall"] == 7 and p["subs"]["hook"] == 8 and len(p["suggestions"]) == 2, p)
p = sr.parse_rating("Sure! Here is my rating:\n" + chr(96)*3 + "json\n" + good + "\n" + chr(96)*3 + "\nHope it helps")
check("JSON inside prose and a code fence", p and p["overall"] == 7)
p = sr.parse_rating('<think>hmm</think>{"overall": "8/10", "suggestions": "Add a punchier hook. Trim the ending.",}')
check("think tags, '8/10', string suggestions, trailing comma", p and p["overall"] == 8 and len(p["suggestions"]) == 2, p)
p = sr.parse_rating('{"overall": 85, "quality": {"editing": 9}}')
check("0-100 scale is converted", p and p["overall"] == 8.5, p)
p = sr.parse_rating('{"quality":{"editing":4,"audio":6},"viewer_value":{"hook":5}}')
check("overall missing -> mean of sub-scores", p and p["overall"] == 5.0, p)
check("garbage gives None", sr.parse_rating("I think it is great!") is None and sr.parse_rating("") is None and sr.parse_rating('{"overall": "n/a"}') is None)
check("plain 'overall: 6' text rescued", sr.parse_rating("Overall: 6/10 because pacing")["overall"] == 6)
check("scores clamp to 1..10", sr.parse_rating('{"overall": 0}') is None and sr.parse_rating('{"overall": 1000}')["overall"] == 10)

def vote(m, o, sug=(), prov="x"):
    return {"provider": prov, "model": m, "overall": o, "subs": {"hook": o}, "suggestions": list(sug), "vision": False}
c = sr.combine([vote("a", 7, ["Make the hook text bigger"]), vote("b", 8, ["Make the hook text much bigger", "Trim dead air"]), vote("c", 2, ["whatever"])])
check("outlier (2 vs 7,8) dropped, mean of the rest", c["n"] == 2 and c["overall"] == 7.5 and c["score"] == 8 and [m["outlier"] for m in c["models"]] == [False, False, True], c)
check("similar suggestions merged with vote count, ranked first", c["suggestions"][0]["votes"] == 2 and "hook" in c["suggestions"][0]["text"].lower(), c["suggestions"])
check("outlier's suggestions are not used", all("whatever" not in s["text"] for s in c["suggestions"]))
c1 = sr.combine([vote("a", 6)])
check("works with just one model", c1 and c1["n"] == 1 and c1["score"] == 6)
c2 = sr.combine([vote("a", 9), vote("b", 3)])
check("two votes: both kept (can't tell who is the outlier)", c2["n"] == 2 and c2["overall"] == 6.0)
check("no usable votes -> None", sr.combine([]) is None and sr.combine([{"overall": None}]) is None)

clip = {"captions": {"youtube": {"title": "Nick loses it"}}, "hook": "NO WAY", "duration": 31.2, "size_mb": 9.1, "ctype": "stream", "layout": {"mode": "pip"},
        "edits": [{"op": "caption"}, {"op": "zoom"}, {"op": "caption"}], "beats": [{"kind": "freeze"}], "export_check": {"ok": True, "width": 1080, "height": 1920, "mb": 9.1, "lufs": -14.2},
        "quality_gate": {"ok": False, "failed": ["dead air"]}, "self_review": {"ok": True}, "moment": {"streamer": "NickEh30", "platform": "twitch", "title": "WHAT BRO", "views": 407},
        "words": [{"w": "bro", "s": 0.2}, {"w": "what", "s": 0.6}, {"w": "is", "s": 9.5}, {"w": "that", "s": 10}]}
ev = sr.evidence(clip)
check("evidence has title/hook/length/layout/edits/checks/source/transcript", all(x in ev for x in ("Nick loses it", "NO WAY", "31.2", "pip", "caption, zoom", "FAILED: dead air", "NickEh30", "[0:00] bro what", "[0:09] is that")), ev)
msgs = sr.build_messages(ev, "QUJD")
check("image only added when given", isinstance(msgs[1]["content"], list) and isinstance(sr.build_messages(ev)[1]["content"], str))
check("vision name table", sr.is_vision("gemini-2.5-flash") and sr.is_vision("gpt-4.1-mini") and not sr.is_vision("qwen2.5:3b") and not sr.is_vision("llama-3.3-70b-versatile"))

# sidecar + stale state + judge flow with fakes (no network)
tmp = pathlib.Path(tempfile.mkdtemp()); P = types.SimpleNamespace(ready=tmp)
sr._write(sr.rating_file(P, "s1"), {"clip": "s1", "state": "running", "started_ts": 1})
check("stale 'running' becomes failed", sr.load(P, "s1")["state"] == "failed")
class FP:
    def __init__(self, n): self.name = n
def fake_ask(p, models, ev_text, img, timeout=None):
    if p.name == "limited": return {"error": "hit its free limit", "provider": p.name}
    return vote(models[0], 7 if p.name == "g" else 8, ["Trim dead air"], prov=p.name)
votes, skipped = sr.run_judges([(FP("g"), ["m1"]), (FP("limited"), ["m2"]), (FP("o"), ["m3"])], ev, None, fake_ask)
check("limited provider skipped, others vote", len(votes) == 2 and skipped == [{"provider": "limited", "why": "hit its free limit"}], (votes, skipped))
r = sr.combine(votes)
line = sr.chat_line("Nick loses it", dict(r, score=r["score"]))
check("chat line is short and states the score", "8/10" in line and "2 AI models" in line and len(line) < 200, line)
low = sr.chat_line("x", {"score": 3, "n": 1, "suggestions": [{"text": "Fix the audio", "votes": 1}]})
check("low score line is advisory only", "Nothing was removed" in low and "1 AI model" in low and "models" not in low, low)
print(f"{ok} passed, {bad} failed"); sys.exit(1 if bad else 0)
