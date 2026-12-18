"""Unit tests for request understanding + quality-gate helpers.  Run:  python tests\\test_intent.py [--live-ai]
Uses the real streamer knowledge base. --live-ai also runs the requests through the configured local/free AI."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import intent      # noqa: E402
import knowledge   # noqa: E402

KAI = "Make me a funny streamer clip from a Kai Cenat livestream. Pick any of his streams you can find and make the most out of it."
PASS, FAIL = [], []


def check(name, cond, got=None):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   got: {json.dumps(got, default=str)[:300]}"))


def U(text, complete=None):
    return intent.understand(text, complete=complete, kb_lookup=lambda n: knowledge.lookup(n, live=False),
                             kb_mentions=knowledge.find_mentions)


def run(complete=None, tag="rules"):
    r = U(KAI, complete)
    e = r.get("streamer_entry") or {}
    check(f"[{tag}] kai: intent make_clip", r["intent"] == "make_clip", r)
    check(f"[{tag}] kai: streamer = Kai Cenat", e.get("name") == "Kai Cenat", {k: r[k] for k in ("streamer_or_channel", "notes")})
    check(f"[{tag}] kai: twitch kaicenat", "twitch.tv/kaicenat" in ((e.get("platforms") or {}).get("twitch") or ""), e.get("platforms"))
    check(f"[{tag}] kai: 1 clip, funny, stream, no url, no watermark",
          (r["clip_count"], r["style"], r["content_type"], r["source_url"], r["watermark"]) == (1, "funny", "stream", None, None), r)
    r = U("make a funny clip", complete)
    check(f"[{tag}] 'make a funny clip': make_clip, no streamer, no url, 1 clip, funny",
          (r["intent"], r["streamer_or_channel"], r["source_url"], r["clip_count"], r["style"]) == ("make_clip", None, None, 1, "funny"), r)
    r = U("clip xQc", complete)
    check(f"[{tag}] 'clip xQc': streamer xQc", (r.get("streamer_entry") or {}).get("name") == "xQc" and r["intent"] == "make_clip", r)
    url = "https://youtube.com/watch?v=abcDEF12345"
    r = U(f"make 3 clips from {url}", complete)
    check(f"[{tag}] 'make 3 clips from <url>': url kept, 3 clips, no streamer",
          (r["source_url"], r["clip_count"], r["streamer_or_channel"]) == (url, 3, None), r)
    r = U("make the most out of it", complete)
    check(f"[{tag}] 'make the most out of it': 'it' is not a streamer", r["streamer_or_channel"] is None, r)
    r = U("no watermark", complete)
    check(f"[{tag}] 'no watermark': watermark False", r["watermark"] is False, r)
    r = U("make a funny clip of xQc with no watermark", complete)
    check(f"[{tag}] clip + 'no watermark': watermark False, streamer xQc", r["watermark"] is False and r["streamer_or_channel"], r)


# ---- deterministic parts
check("short: 'what have you learned'", intent.is_short_command("what have you learned") == "lessons")
check("short: 'what have you learned?'", intent.is_short_command("What have you learned?") == "lessons")
check("short: 'stats'", intent.is_short_command("stats") == "stats")
check("short: 'show queue'", intent.is_short_command("show queue") == "queue")
check("short: Kai request is NOT a shortcut", intent.is_short_command(KAI) is None)
check("short: long sentence with 'learned' is NOT a shortcut",
      intent.is_short_command("Make me a funny clip using all the video editing skills you've learned") is None)
check("short: 'make the most out of it' is NOT a shortcut", intent.is_short_command("make the most out of it") is None)
check("rickroll URL is blocked", intent.blocked_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ"))
for w in ("it", "this", "that", "him", "them", "me", "you", "one", "any"):
    check(f"'{w}' is not a valid name", not intent.valid_name(w))
check("knowledge.lookup('it') is None", knowledge.lookup("it", live=False) is None)
check("knowledge.lookup('Kai Cenat') -> Kai Cenat", (knowledge.lookup("Kai Cenat", live=False) or {}).get("name") == "Kai Cenat")
check("knowledge.lookup('kaicenat') -> Kai Cenat", (knowledge.lookup("kaicenat", live=False) or {}).get("name") == "Kai Cenat")
check("livestream question is not a clip command", intent.livestream_query(KAI) is None)
check("how do different streamers livestream", intent.livestream_query("how do different streamers livestream") == "*")
check("how does Kai Cenat livestream", intent.livestream_query("how does Kai Cenat livestream") == "Kai Cenat")
import craft
kai = craft.for_entry(knowledge.lookup("Kai Cenat", live=False))
speed = craft.for_entry(knowledge.lookup("IShowSpeed", live=False))
nick = craft.for_entry(knowledge.lookup("NickEh30", live=False))
check("kai and speed are different livestreams", kai and speed and kai["format"] != speed["format"], (kai or {}).get("format"))
check("nick is a gaming facecam", nick and nick["format"] == "gaming_facecam" and nick["style"] == "clutch")
check("improve yourself is a free command", intent.is_short_command("improve yourself") == "improve")
check("what's trending is free", intent.is_short_command("what's trending") == "trending")
check("one prescription is free", intent.is_short_command("give me one prescription") == "prescribe")
check("longer prescription ask is free", intent.board_request("Can I get one prescription from you?") == "prescribe")
check("make a clip is not a prescription", intent.board_request("make a clip of whatever is trending") is None)
import trends
src = trends.source_from_meta({"webpage_url": "https://www.twitch.tv/videos/999?t=12s", "start_time": 40}, "kaicenat")
check("clip page points at the main VOD", src["source_kind"] == "vod" and "videos/999" in src["source_url"] and "t=40s" in src["source_url"], src)
ranked = trends.rank([
    {"url": "https://clips.twitch.tv/a", "views": 10, "title": "low"},
    {"url": "https://clips.twitch.tv/b", "views": 5000, "title": "high"},
    {"url": "https://clips.twitch.tv/b", "views": 100, "title": "dup"},
])
check("highest viewed clip is first", ranked[0]["title"] == "high" and len(ranked) == 2, ranked)
text = trends.prescription_text({"checked": "now", "clips": [{
    "title": "he screamed", "views": 5000, "streamer": "IShowSpeed", "source_url": "https://www.twitch.tv/videos/999",
    "source_kind": "vod", "url": "https://clips.twitch.tv/b"}]})
check("prescription names the clip and the source stream", "he screamed" in text and "videos/999" in text and "Prescription" in text)

run(None, "rules")


# ---- a model that gets everything wrong: code must still produce the right answer
def bad_model(msgs):
    return json.dumps({"intent": "make_clip", "streamer_or_channel": "it",
                       "source_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "clip_count": 3,
                       "style": "funny", "content_type": "stream", "watermark": "@Melted"})


r = U(KAI, bad_model)
check("[bad-ai] kai: 'it' rejected -> Kai Cenat", (r.get("streamer_entry") or {}).get("name") == "Kai Cenat", r["notes"])
check("[bad-ai] kai: invented rickroll URL rejected", r["source_url"] is None, r["notes"])
check("[bad-ai] kai: invented count 3 ignored -> 1", r["clip_count"] == 1, r["notes"])
check("[bad-ai] kai: invented watermark ignored", r["watermark"] is None, r)
r = U("make a funny clip", bad_model)
check("[bad-ai] 'make a funny clip': no streamer, no url", r["streamer_or_channel"] is None and r["source_url"] is None, r["notes"])

# ---- quality gate helpers
import engine  # noqa: E402
check("pii: whisper email 'itkfunday .gmail .com'", bool(engine.find_pii("my email which is itkfunday .gmail .com")))
check("pii: phone number", bool(engine.find_pii("call +91 98765 43210")))
check("pii: no false hit on '20 years experience 2026'", not engine.find_pii("20 years experience in 2026"))
check("hook payoff: WAIT FOR IT needs a beat", engine.PAYOFF_HOOK_RE.search("WAIT FOR IT…") and not engine.has_payoff([]))
check("hook payoff: impact beat at 6s counts", engine.has_payoff([{"kind": "impact", "t": 6.0}]))

if "--live-ai" in sys.argv:
    import worker
    import profiles
    u = profiles.User("melted")

    def live(msgs):
        worker.load_user_env(u)
        import providers
        ch = providers.ProviderChain(log=lambda *a, **k: None)
        out = worker.simple_complete(ch, msgs, max_tokens=200, json_mode=True, temperature=0.0) if ch.usable() else None
        print("      ai raw:", (out or "")[:200].replace("\n", " "))
        return out
    run(live, "live-ai")

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
