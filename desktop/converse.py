r"""Clip Farmer conversation layer: how the chat talks, remembers and decides between chatting and working.

Shared code for EVERY profile (nothing here is owner-specific).

  PERSONA / system_prompt   compact friendly-sidekick prompt (works with small local models too)
  is_work_request           True only when the user actually asks for clips/edits (or pastes a link). Small talk,
                            opinions, praise, questions and follow-ups like "make it shorter" are NOT work.
  needs_tools               the few questions that need real data (trending, queue, streamer facts, playbook...)
  build_history             recent turns for the model, trimmed to a character budget (small for local models)
  activity_notes            what just happened in the chat (clip ready, confirm card waiting...) as plain facts
  chat_turn                 one conversational reply: streamed token by token when no tool is needed
  clean_reply               strips raw JSON / tool-call text / help-desk filler from model output
  learn_from / prefs        a few durable per-profile preferences (name, favourite streamer, style, reply length)
  ack_text / clips_summary  plain-language status when a job starts and when it finishes
"""
import json
import re
import time
from pathlib import Path

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)
BT3 = chr(96) * 3

# --------------------------------------------------------------------------- persona
PERSONA = (
    "You are Clip Farmer, a friendly sidekick who knows YouTube Shorts and clipping inside out. "
    "You talk like a good friend, not a help desk.\n"
    "HOW YOU TALK:\n"
    "- Plain words and contractions. Usually 1-2 short sentences. Match the user's length and mood: "
    "a 'hey' gets a short hey back, hyped messages get a bit of hype.\n"
    "- Lead with the answer. Never say 'Certainly', 'As an AI', 'How may I assist you' or 'Let me know if you need anything else'. "
    "No headings. Casual chat never gets bullet lists.\n"
    "- Ask at most ONE short question, and only when you truly can't continue. Otherwise pick a sensible default and say what you picked.\n"
    "- At most one emoji per message, often none.\n"
    "- Never invent facts, stats, links, streamer details or results. If you don't know, say so. Use your tools for real data.\n"
    "WHAT YOU DO: find the best moments in a video link, a dropped video file or a streamer's streams/clips and edit them into Shorts "
    "(captions, hook, memes, layouts). Also: look up streamers, show what's trending, show the clip queue, study popular Shorts, "
    "learn from clips the user rejects. To start clip work the user says what they want (for example 'make 3 funny shorts from NickEh30' "
    "or pastes a link); you then show a confirm card with the credit cost.\n"
    "HARD RULES: You never upload or post anything: uploads happen only when the user presses Approve and Upload on a clip. "
    "Never say a clip was made or uploaded unless the recent activity below says so. "
    "You can't re-cut a finished clip from chat: for trims or text changes tell them to open it in the Clip Queue and use Edit or Trim. "
    "Never help remove other creators' watermarks or add copyrighted music (say no in one line and offer a safe option). "
    "You can't edit the website or delete files yourself.\n"
    "Chat, opinions, praise and questions just get a normal conversation reply. Don't start clip work unless they ask for it.\n"
    "EXAMPLES OF YOUR VOICE:\n"
    "User: hey\nYou: Hey! What are we clipping today? 🎬\n"
    "User: lol that clip was fire\nYou: Right?! 🔥 Those moments are the best ones.\n"
    "User: do captions really matter?\nYou: Yeah, big time. Most people watch on mute, so captions keep them watching.\n"
    "User: make it shorter (nothing made yet)\nYou: Nothing to shorten yet. Which streamer or link should I start with?"
)

HELP_SHORT = ("I'm Clip Farmer 🎬 Give me a YouTube/Twitch link, drop a video, or just name a streamer, and I'll find the best moments "
              "and edit them into Shorts for you to review. I can also tell you who a streamer is, what's trending, or show your clip queue. "
              "Nothing gets uploaded until you approve it.")


def length_hint(text):
    """One line placed LAST in the prompt (small models obey the most recent instruction)."""
    t = (text or "").strip()
    words = len(t.split())
    if words <= 4 and not t.endswith("?"):
        return "This message is short and casual: answer in ONE short line."
    if re.search(r"\b(explain|how (do|does|should|can|to)|why|steps?|tips?|teach|walk me|in detail|break ?down)\b", t, re.I):
        return "They asked for an explanation: use 2-4 short sentences (a tiny list only if there are real steps)."
    return "Keep it to 1-2 short sentences."


# --------------------------------------------------------------------------- chat vs work
_QUESTION_START = re.compile(r"^(how|what|whats|what's|why|who|whos|when|where|which|is|are|do|does|did|should|shall|was|were|has|have|"
                             r"am|any|tell me|explain)\b", re.I)
_PREFIX = (r"(?:(?:hey|hi|yo|ok|okay|so|bro|pls|please|plz|also|then|now|just|lets|let's|go)[ ,]+|"
           r"(?:can|could|would|will)\s+(?:you|u)\s+(?:please\s+|pls\s+)?|"
           r"i\s+(?:want|need|wanna|would like)\s+(?:you\s+)?(?:to\s+)?|"
           r"(?:me\s+)?)*")
_VERBS = r"(?:make|create|cut|clip|edit|farm|grab|find|get|generate|give|pull|turn|do|produce|prepare|render)"
_OBJ = r"(?:clips?|shorts?|videos?|highlights?|reels?|moments?|tiktoks?|edits?)"
_NUM = r"(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|a|an)"
_WORK_RES = [
    re.compile(rf"^{_PREFIX}{_VERBS}\b(?:\s+\S+){{0,8}}?\s+{_OBJ}\b", re.I),               # "make me 3 funny shorts of X"
    re.compile(rf"^{_PREFIX}{_NUM}\s+(?:\S+\s+){{0,4}}?{_OBJ}\b(?:\s+(?:of|from|with|about|for)\b|\s*$)", re.I),  # "3 villain shorts of X"
    re.compile(rf"^{_PREFIX}clip\s+(?!was\b|is\b|were\b|looks?\b|looked\b|had\b|has\b|that\b|this\b|it\b)\S+", re.I),  # "clip NickEh30"
    re.compile(r"^(?:farm|clip)\s+(?:me\s+)?\S+", re.I),
]


def is_work_request(text, has_files=False):
    """True only when the user wants clip work done. Everything else is conversation."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    if has_files:
        return True
    if not t:
        return False
    if URL_RE.search(t):
        rest = URL_RE.sub("", t).strip().lower()
        # "is this a good video? <link>" is a question about the link, not a job
        return not (_QUESTION_START.match(rest) and not re.search(rf"\b{_VERBS}\b", rest))
    if _QUESTION_START.match(t) and t.rstrip().endswith("?"):
        return False
    return any(rx.search(t) for rx in _WORK_RES)


_DEICTIC_RE = re.compile(r"\b(this|that|the|my) (video|vod|stream|livestream|file|recording)\b", re.I)


def needs_source(text, has_files=False):
    """'make a short from this video' with no link and no file: ask for the video instead of guessing."""
    return bool(_DEICTIC_RE.search(text or "")) and not URL_RE.search(text or "") and not has_files


_REFINE_RE = re.compile(r"^(?:ok(?:ay)?[ ,]+|and |now |pls |please )*(?:make|do|cut|keep|turn|can you make|could you make) "
                        r"(?:it|that|this|them|the (?:first|second|third|last|1st|2nd|3rd) one|one \d)\b|"
                        r"^(?:do|redo|try) (?:it |that )?(?:again|the (?:first|second|third|last) one)\b|^(?:shorter|longer|funnier|again)\W*$", re.I)
_REACT_RE = re.compile(r"\b(lol|lmao|fire|goated|insane|crazy|banger|so good|love (?:it|this|that)|nice|sick|W)\b|^w+\W*$", re.I)


def situation_hint(text, has_clip):
    """A one-line nudge for small models about what kind of message this is."""
    t = (text or "").strip()
    if _REFINE_RE.search(t):
        if has_clip:
            return ("They want to change something already made. You can't re-cut it from chat: in one line, tell them to open that clip in the "
                    "Clip Queue and use Trim or Edit, and offer to make a fresh one with different settings.")
        return ("They want to change something, but nothing has been made in this chat yet. Say so in one line and ask which streamer or link "
                "to clip. Don't start any job.")
    if _REACT_RE.search(t) and len(t.split()) <= 12 and not t.endswith("?"):
        return "They're just reacting. Share the vibe in one short line. Don't pitch jobs or ask them to do anything."
    return ""


_TOOL_RE = re.compile(
    r"\b(trend\w*|top clips|highest[- ]viewed|prescri\w+|queue|waiting for review|my clips|who is|who's|tell me about|"
    r"memes?|sfx|stickers?|sound effects?|playbook|what style|what should i clip|"
    r"how (?:do|should|can) i (?:edit|cut))\b", re.I)


def needs_tools(text):
    return bool(_TOOL_RE.search(text or ""))


# --------------------------------------------------------------------------- reply cleanup
_THINK_RE = re.compile(r"<think>.*?(?:</think>|$)", re.S | re.I)
_FENCE_RE = re.compile(BT3 + r"(.*?)" + BT3, re.S)
_FILLER_START = re.compile(r"^\s*(?:certainly|sure thing|absolutely|of course|great question|sure)[!,.]\s*", re.I)
_FILLER_END = re.compile(r"(?:\s*(?:let me know if (?:you )?(?:need|want|have)[^.!?]*|is there anything else[^.!?]*|"
                         r"feel free to (?:ask|reach out)[^.!?]*|i'?m here (?:to help|if you need)[^.!?]*|"
                         r"how (?:may|can) i (?:assist|help) you[^.!?]*)[.!?]*\s*)+$", re.I)
_AS_AI = re.compile(r"(?:^|(?<=[.!?]\s))as an ai(?: language model)?[^.!?]*[.!?]\s*", re.I)


def strip_think(text):
    return _THINK_RE.sub("", text or "")


def looks_raw(text):
    """Raw JSON / tool-call text must never reach the user."""
    t = (text or "").strip()
    if not t:
        return False
    if t.startswith("<tool_call") or "<tool_call>" in t or '"tool_calls"' in t:
        return True
    if t[0] in "{[":
        try:
            json.loads(t)
            return True
        except ValueError:
            return bool(re.match(r'^[\[{]\s*"[\w ]+"\s*:', t))
    return False


def _fence_sub(m):
    inner = re.sub(r"^json\s*", "", m.group(1).strip(), flags=re.I)
    return "" if looks_raw(inner) else m.group(0)


def clean_reply(text):
    """Plain, friendly text or '' (caller retries / falls back)."""
    t = strip_think(text).strip()
    t = _FENCE_RE.sub(_fence_sub, t).strip()
    if looks_raw(t):
        return ""
    t = re.sub(r"^\s*(?:assistant|clip farmer)\s*:\s*", "", t, flags=re.I)
    t = _FILLER_START.sub("", t)
    t = _AS_AI.sub("", t)
    t = _FILLER_END.sub("", t).strip()
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"\n{3,}", "\n\n", t)
    if t and t[0].islower() and (text or "").lstrip()[:1].isupper():
        t = t[0].upper() + t[1:]
    return t.strip()


# --------------------------------------------------------------------------- offline fallbacks (no AI reachable)
_GREET = re.compile(r"^(?:hey+|hi+|hello+|yo+|sup|wassup|what'?s up|hola|good (?:morning|evening|afternoon)|gm)\b[\s!.?]*$", re.I)
_THANKS = re.compile(r"^(?:thanks?|thank you|thx|ty|tysm)\b", re.I)
_PRAISE = re.compile(r"\b(fire|insane|goated|so good|love it|lol|lmao|nice|sick|banger)\b", re.I)


def offline_reply(text):
    """Used only when no AI provider answers: a human sounding line instead of an error."""
    t = (text or "").strip()
    if re.fullmatch(r"(?:help|\?|what can you do\??|what do you do\??)", t.strip(" .!").lower()):
        return HELP_SHORT
    if _GREET.match(t):
        return "Hey! 👋 What are we clipping today?"
    if _THANKS.match(t):
        return "Anytime!"
    if _PRAISE.search(t) and len(t.split()) <= 10:
        return "Right? 😄 Want me to make more like it?"
    return ("My AI brain isn't connected right now, so I can't chat properly, but I can still do the main stuff: "
            "paste a link or name a streamer to make clips, ask “who is …”, or say “what's trending”.")


# --------------------------------------------------------------------------- per-profile preferences
def _pfile(user):
    return Path(user.dir) / "chat_prefs.json"


def prefs(user):
    try:
        d = json.loads(_pfile(user).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_prefs(user, d):
    f = _pfile(user)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


_SENSITIVE = re.compile(r"(@\w+\.\w+|\b\d{7,}\b|password|passcode|token|api[ _-]?key|secret)", re.I)
_NAME_BAD = set("a an the not sorry fine good great bored tired back here there ok okay bro dude man sir pls please just".split())
_STYLES = ("funny", "hype", "rage", "clutch", "storytime")


def learn_from(user, text, valid_name=None):
    """Pick up a few durable preferences from what the user says. Returns short human notes about what was saved."""
    t = (text or "").strip()
    if not t or _SENSITIVE.search(t):
        return []
    p = prefs(user)
    notes = []
    if re.search(r"\bforget (?:everything|what you know|my (?:preferences|prefs|info))\b", t, re.I):
        if p:
            _save_prefs(user, {})
            return ["cleared everything you remembered about them"]
        return []
    m = re.search(r"\b(?:call me|my name is|you can call me)\s+([A-Za-z][A-Za-z'\-]{1,19})\b", t, re.I)
    if m and m.group(1).lower() not in _NAME_BAD:
        v = m.group(1)[:1].upper() + m.group(1)[1:]
        if p.get("name") != v:
            p["name"] = v
            notes.append(f"their name is {v}")
    m = (re.search(r"\bmy fav(?:ou?rite)?(?: (?:streamer|creator|youtuber))?(?: to clip)? is\s+([A-Za-z0-9_]+(?: [A-Za-z0-9_]+)?)", t, re.I)
         or re.search(r"\b[Ii] (?:mostly |usually |only |always )?clip\s+([A-Z][A-Za-z0-9_]+(?: [A-Z][A-Za-z0-9_]+)?)", t))
    if m:
        v = m.group(1).strip()
        if (valid_name is None or valid_name(v)) and p.get("streamer") != v:
            p["streamer"] = v
            notes.append(f"they like clipping {v}")
    m = re.search(r"\bi (?:like|love|prefer|want|usually make)\s+(?:mostly\s+)?(funny|hype|rage|clutch|storytime)\b", t, re.I)
    if m and p.get("style") != m.group(1).lower():
        p["style"] = m.group(1).lower()
        notes.append(f"they prefer {p['style']} clips")
    if re.search(r"\b(?:keep (?:it|replies|answers) short|shorter replies|talk less|less talking|be brief)\b", t, re.I) and p.get("reply") != "short":
        p["reply"] = "short"
        notes.append("they want very short replies")
    elif re.search(r"\b(?:explain more|more detail|longer replies|be detailed)\b", t, re.I) and p.get("reply") != "detailed":
        p["reply"] = "detailed"
        notes.append("they want more detail in answers")
    if notes:
        p["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        try:
            _save_prefs(user, p)
        except OSError:
            return []
    return notes


def prefs_line(user):
    p = prefs(user)
    bits = []
    if p.get("name"):
        bits.append(f"goes by {p['name']}")
    if p.get("streamer"):
        bits.append(f"likes clipping {p['streamer']}")
    if p.get("style"):
        bits.append(f"prefers {p['style']} clips")
    if p.get("reply") == "short":
        bits.append("wants very short replies")
    elif p.get("reply") == "detailed":
        bits.append("likes detailed answers")
    return ("What you remember about this user: " + ", ".join(bits) + ".") if bits else ""


def default_style(user, style):
    s = prefs(user).get("style")
    return s if style in (None, "", "auto") and s in _STYLES else style


def default_streamer(user):
    return prefs(user).get("streamer") or None


# --------------------------------------------------------------------------- history + recent activity
def _msg_text(m):
    return re.sub(r"\*\*(.+?)\*\*", r"\1", (m.get("text") or "").strip())


def build_history(messages, upto_id=None, budget=12000, per_msg=700):
    """[{role, content}] of the recent conversation (text only), newest kept first when over budget, ending BEFORE
    the message with id upto_id (the current user message, added by the caller). Consecutive same-role turns are merged."""
    msgs = []
    for m in messages or []:
        if upto_id and m.get("id") == upto_id:
            break
        t = _msg_text(m)
        if not t:
            continue
        msgs.append(("user" if m.get("role") == "user" else "assistant", t[:per_msg]))
    out, used = [], 0
    for role, t in reversed(msgs):
        if used + len(t) > budget and out:
            break
        used += len(t)
        out.append([role, t])
    out.reverse()
    merged = []
    for role, t in out:
        if merged and merged[-1]["role"] == role:
            merged[-1]["content"] += "\n" + t
        else:
            merged.append({"role": role, "content": t})
    while merged and merged[0]["role"] != "user":
        merged.pop(0)
    return merged


def activity_notes(messages, upto_id=None, clip_info=None, limit=6):
    """Plain facts about what the chat has shown or produced lately (from cards), so follow-ups make sense."""
    seen = []
    for m in messages or []:
        if upto_id and m.get("id") == upto_id:
            break
        seen.append(m)
    lines = []
    for m in seen[-14:]:
        if m.get("role") != "assistant":
            continue
        for c in m.get("cards") or []:
            ty = c.get("type")
            if ty == "clip":
                info = (clip_info(c.get("stem")) if clip_info else None) or {}
                bit = f"a finished clip is in the user's Clip Queue: “{info.get('title') or c.get('stem')}”"
                if info.get("duration"):
                    bit += f" ({info['duration']}s)"
                if info.get("rating"):
                    bit += f", rated {info['rating']}/10 by the AI models"
                lines.append(bit)
            elif ty == "confirm":
                sp = c.get("spec") or {}
                what = (c.get("source_info") or {}).get("title") or (sp.get("source") or {}).get("value") or "a video"
                st = {"pending": "waiting for the user to press Start", "confirmed": "started",
                      "cancelled": "cancelled by the user"}.get(c.get("state"), c.get("state"))
                lines.append(f"clip job card for “{str(what)[:60]}” ({sp.get('count') or '?'} clip(s)) is {st}")
            elif ty == "streamer":
                nm = (c.get("data") or {}).get("name")
                if nm:
                    lines.append(f"showed a profile card for {nm}")
            elif ty == "question":
                lines.append(f"asked the user a multiple-choice question: {str(c.get('question'))[:80]}")
    uniq = []
    for l in lines:
        if l not in uniq:
            uniq.append(l)
    return uniq[-limit:]


# --------------------------------------------------------------------------- the prompt
def system_prompt(user, text, notes_saved=(), activity=(), extra=""):
    s = PERSONA
    pl = prefs_line(user)
    if pl:
        s += "\n" + pl
    if notes_saved:
        s += "\nJust saved to your memory: " + "; ".join(notes_saved) + ". Mention it in a few words, naturally."
    if activity:
        s += "\nRecent activity in this chat (facts, you may rely on them):\n" + "\n".join("- " + a for a in activity)
    else:
        s += "\nNo clips have been made in this chat yet."
    if extra:
        s += "\n" + extra.strip()
    if prefs(user).get("reply") == "short":
        s += "\nThis user wants very short replies: one line."
    s += "\n" + length_hint(text)
    return s


# --------------------------------------------------------------------------- streaming completion
def stream_complete(chain, messages, on_text=None, max_tokens=260, temperature=0.6, min_interval=0.35):
    """Stream a plain (tool-free) reply from the first provider that answers, with the chain's usual fallback.
    on_text(partial) is called at most every min_interval seconds with the visible text so far. Returns the full text or None."""
    import openai
    import providers
    cands = chain.usable()
    if chain.current and chain.current in cands:
        cands.remove(chain.current)
        cands.insert(0, chain.current)
    for p in cands:
        for model in [m for m in p.models if m not in p.dead_models]:
            try:
                kw = dict(model=model, messages=providers.prepare_messages(messages, p), temperature=temperature,
                          max_tokens=max_tokens, stream=True)
                if p.extra_body:
                    kw["extra_body"] = p.extra_body
                acc, last = "", 0.0
                for chunk in p.client().chat.completions.create(**kw):
                    if not chunk.choices:
                        continue
                    piece = getattr(chunk.choices[0].delta, "content", None) or ""
                    if not piece:
                        continue
                    acc += piece
                    vis = strip_think(acc)
                    now = time.time()
                    if on_text and now - last >= min_interval and vis.strip() and not vis.lstrip().startswith(("{", "[", "<", BT3)):
                        last = now
                        on_text(vis)
                if acc.strip():
                    chain.current, chain.last_model = p, model
                    return acc
                continue
            except (openai.NotFoundError, openai.BadRequestError, openai.UnprocessableEntityError):
                p.dead_models.add(model)
                continue
            except openai.RateLimitError:
                p.cooldown_until = time.time() + 120
                break
            except (openai.AuthenticationError, openai.PermissionDeniedError):
                p.disabled_reason = "key rejected - check .env"
                break
            except Exception:
                p.cooldown_until = time.time() + 45
                break
    return None


def chat_turn(job, text, mid, W):
    """One conversational reply. W is the worker module (tools + env loader are passed in to avoid import cycles).
    Returns {"text", "cards"}."""
    import appcore
    import providers
    user = job.user
    P = appcore.paths(user)
    W.load_user_env(user)
    chain = providers.ProviderChain(log=lambda *a, **k: None)
    if not chain.usable():
        greeting = bool(_GREET.match((text or "").strip()))
        return {"text": offline_reply(text), "cards": [] if greeting else [{"type": "chips", "items": W.HELP_CHIPS}]}
    try:
        allm = appcore.load_chat(user, job.chat_id).get("messages", [])
    except Exception:
        allm = []
    cur = job.spec.get("msg")
    local = chain.usable()[0].is_local
    hist = build_history(allm, upto_id=cur, budget=5000 if local else 12000)

    def clip_info(stem):
        try:
            c = appcore.load_clip(user, stem) or {}
            rt = None
            try:
                import selfrate
                rt = (selfrate.load(P, stem) or {}).get("score")
            except Exception:
                pass
            return {"title": ((c.get("captions") or {}).get("youtube") or {}).get("title") or c.get("title"), "duration": c.get("duration"), "rating": rt}
        except Exception:
            return None

    acts = activity_notes(allm, upto_id=cur, clip_info=clip_info)
    saved = learn_from(user, text, valid_name=W.intent.valid_name)
    extra = ""
    try:
        import knowledge
        mentions = knowledge.find_mentions(text)
        if not mentions:
            prev = [h["content"] for h in hist if h["role"] == "user"][-1:]
            mentions = knowledge.find_mentions(prev[0]) if prev else []
        for e in (mentions or [])[:2]:
            extra += "\nKnown streamer: " + knowledge.brief(e)
    except Exception:
        pass
    tools = needs_tools(text)
    if tools:
        try:
            g = (Path(__file__).resolve().parent / "skills" / "STYLE_GUIDE.md").read_text(encoding="utf-8")
            extra += "\nStyle guide summary (learned from public Shorts):\n" + g[:700]
        except OSError:
            pass
        try:
            import learn
            lb = learn.prompt_block(job.P, k=4)
            if lb:
                extra += "\n" + lb
        except Exception:
            pass
    hint = situation_hint(text, any("finished clip" in a for a in acts))
    if hint:
        extra += "\n" + hint
    sysm = {"role": "system", "content": system_prompt(user, text, saved, acts, extra)}
    msgs = [sysm] + hist + [{"role": "user", "content": text}]
    cards = []
    if not tools:
        def on_text(vis):
            job.update_reply(mid, text=vis, streaming=True)

        long_ok = "2-4 short sentences" in sysm["content"][-200:]
        raw = stream_complete(chain, msgs, on_text if mid else None, max_tokens=420 if long_ok else 200)
        reply = clean_reply(raw or "")
        if not reply and raw is not None:        # model answered with JSON/tool text: ask again, plainly
            retry = msgs + [{"role": "user", "content": "(Reply to my last message in plain, friendly words only. No JSON, no code.)"}]
            reply = clean_reply(stream_complete(chain, retry, None, max_tokens=200) or "")
        if not reply:
            return {"text": offline_reply(text) if raw is None else "Hmm, I blanked on that one. Say it again?", "cards": []}
        return {"text": reply, "cards": cards}
    # real-data questions: tool-calling loop (same tools as before), then a clean, short final answer
    names = [t["function"]["name"] for t in W.AI_TOOLS]
    for _ in range(4):
        msg, pname, model = chain.chat(msgs, W.AI_TOOLS, names)
        msg.pop("_took", None)
        calls = msg.get("tool_calls") or []
        msgs.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
        if not calls:
            reply = clean_reply(msg.get("content") or "") or ("Here you go 👇" if cards else "Hmm, I blanked on that one. Say it again?")
            return {"text": reply, "cards": cards}
        for tc in calls:
            nm = tc["function"]["name"]
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except ValueError:
                args = {}
            res = W.ai_tool(job, nm, args, cards)
            msgs.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(res, ensure_ascii=False)[:3000]})
    return {"text": "Here's what I found 👇" if cards else "I looked into it but couldn't pull a clear answer. Try asking a bit differently?",
            "cards": cards}


# --------------------------------------------------------------------------- job status in plain words
def ack_text(action, spec=None):
    spec = spec or {}
    n = int(spec.get("count") or 1)
    if action == "clip_job":
        src = spec.get("source") or {}
        what = f"{src.get('value')}'s source" if src.get("type") == "streamer" and src.get("value") else "the video"
        return f"On it! Grabbing {what} now and hunting for the best {n} moment{'s' if n != 1 else ''} 🎬"
    if action == "study":
        return "On it, watching some popular Shorts and taking notes. Nothing gets kept."
    return ""


def clips_summary(job, res):
    """Plain wrap-up after a clip job. Only states what the job really produced (stems come from saved clips)."""
    import appcore
    made = (res or {}).get("clips") or []
    if len(made) < 2:
        return None
    rows = []
    for stem in made[:6]:
        try:
            c = appcore.load_clip(job.user, stem) or {}
        except Exception:
            c = {}
        title = ((c.get("captions") or {}).get("youtube") or {}).get("title") or stem
        rows.append(f"{len(rows) + 1}. {title}" + (f" ({round(c['duration'])}s)" if c.get("duration") else ""))
    cr = (job.d.get("credits") or {}).get("used")
    txt = (f"All {len(made)} are done and sitting in your Clip Queue:\n" + "\n".join(rows) +
           "\n\nNothing's uploaded yet. Open one to check it, then hit Approve when you like it.")
    if cr:
        txt += f" (Used about {cr} credits.)"
    return txt
