r"""Clip Farmer: understand a chat request before acting on it.

Step 1  short exact commands ("stats", "show queue", "what have you learned?") -> router shortcut (is_short_command)
Step 2  everything else -> intent extraction: the local/free AI returns JSON
        {intent, streamer_or_channel, source_url, clip_count, style, content_type, watermark}
        and code validates every field against the user's own words (validate). If no AI answers, a rule-based
        parser fills the same fields (rule_parse), so the app still works offline.

Hard rules enforced here (not left to the model):
  * clip_count is 1 unless the user typed a number of clips
  * a streamer/channel name must appear in the user's text and may never be a pronoun/filler (it, this, him, ...)
  * a source URL must be one the user pasted; known placeholder/joke URLs (the rickroll) are blocked everywhere
"""
import json
import re

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)
BLOCKED_VIDEO_IDS = {"dQw4w9WgXcQ"}          # the rickroll: small models love to invent it as an "example" link
NAME_STOP = set(
    "it its it's this that these those him her hers them they me you u ur he she we us one ones any anyone anything "
    "some someone something all everyone everything nothing none the a an his my your our their there here what "
    "which who whom whose stream streams livestream livestreams live clip clips video videos channel streamer "
    "streamers vod vods short shorts funny best most more out of from make made me myself yourself whatever "
    "source sources moment moments content memes meme".split())
STYLES = ("auto", "hype", "funny", "rage", "clutch", "storytime")
CTYPES = ("auto", "stream", "gaming", "podcast", "irl", "tutorial", "sports", "general")
INTENTS = ("make_clip", "question", "chat")
CLIP_INTENT_RE = re.compile(r"\b(make|create|clip|clips|cut|edit|farm|short|shorts|tiktok|reel|highlight|highlights)\b", re.I)

# --------------------------------------------------------------------------- short exact commands
SHORT_COMMANDS = {
    "help": r"(help|\?|what can you do\??)",
    "study": r"(study now|start study|start studying|run study|study session|go study)",
    "lessons": r"(what (have|did) (you|u) (learn|learned|learnt)( so far)?\??|show (me )?(your )?lessons|lessons|my lessons)",
    "queue": r"(show (me )?(my )?(clip )?queue|queue|my clips|pending clips|show clips|show my clips)",
    "stats": r"(stats|my stats|show (my )?stats|how (is|are) my (channel|videos)( doing)?\??|views)",
    "credits": r"(credits|my credits|balance|how many credits( do i have)?\??)",
    "upload": r"(post|upload|publish) (it|them|this|all|now|the clips?|my clips?)( now)?",
    "improve": r"(improve yourself|teach yourself|get better|self[- ]?improve|train yourself|learn on your own)",
    "trending": r"(what'?s trending( right now)?|trending( now)?|highest viewed clips|top clips( right now)?|show (me )?(the )?trends)",
    "prescribe": r"((give me )?(a|one) prescription|one prescription|a prescription|prescribe( one)?|what should i clip)",
    "space": r"(free up space|clean up( my)? clips|delete old clips|disk space)",
    "setup": r"(set up( clip farmer)?( on)?( this| my)? pc|setup( this)? pc)",
}


def is_short_command(text):
    """Name of the shortcut when the WHOLE message is one short exact command, else None."""
    t = re.sub(r"\s+", " ", (text or "").strip().lower()).strip(" .!")
    if not t or len(t.split()) > 7:
        return None
    for name, pat in SHORT_COMMANDS.items():
        if re.fullmatch(pat, t):
            return name
    return None


def lookup_query(text):
    """'who is X' / 'tell me about X' as a short command -> X (validated), else None."""
    t = (text or "").strip()
    if len(t.split()) > 8 or CLIP_INTENT_RE.search(t):
        return None
    m = re.fullmatch(r"(?:who is|who's|tell me about|look ?up)\s+@?([A-Za-z0-9_ .\-]{2,40}?)\??", t, re.I)
    return m.group(1).strip() if m and valid_name(m.group(1)) else None


def board_request(text):
    """'trending' or 'prescribe' inside a longer question. None when the user is asking for a clip to be made."""
    t = re.sub(r"\s+", " ", (text or "").strip().lower())
    if re.search(r"\b(make|create|edit|farm|cut)\b", t):
        return None
    if re.search(r"\b(prescription|prescribe)\b|what should i clip", t):
        return "prescribe"
    if re.search(r"\b(trending|highest viewed)\b", t):
        return "trending"
    return None


def livestream_query(text):
    """A how-they-stream question, or '*' for the general one. None if the user wants a clip made."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    if re.search(r"\b(make|create|edit|farm|cut)\b", t, re.I):
        return None
    if re.fullmatch(r"how do different streamers (?:do )?(?:different )?(?:live ?streams?|livestreams?)\??", t, re.I) or \
       re.fullmatch(r"how do streamers livestream differently\??", t, re.I) or \
       re.fullmatch(r"how do different streamers livestream\??", t, re.I):
        return "*"
    m = re.fullmatch(r"how (?:does|do) (.+?) (?:livestream|live stream|stream)s?\??", t, re.I) or \
        re.fullmatch(r"how is (.+?)(?:'s)? (?:livestream|live stream|stream) different\??", t, re.I)
    if not m:
        return None
    name = m.group(1).strip(" ?.")
    name = re.sub(r"^(a |an |the )", "", name, flags=re.I)
    return name if name else None


def trend_query(text):
    t = (text or "").strip()
    if len(t.split()) > 10 or CLIP_INTENT_RE.search(t):
        return None
    m = re.fullmatch(r"(?:what'?s )?(?:trend(?:s|ing)?(?: check)?)(?: for| on)?\s+(.{2,60}?)\??", t, re.I) or \
        re.fullmatch(r"what (?:do|does) (?:people|audiences|viewers) want(?: for| from)?\s+(.{2,60}?)\??", t, re.I)
    return m.group(1).strip() if m else None


# --------------------------------------------------------------------------- field validation
def valid_name(name):
    n = re.sub(r"\s+", " ", (name or "").strip().strip("@").strip(" .,!?'\"").lower())
    if len(n) < 2 or len(n) > 40 or not re.search(r"[a-z]", n):
        return False
    toks = re.findall(r"[a-z0-9_']+", n)
    return bool(toks) and not all(t in NAME_STOP for t in toks)


def name_in_text(name, text):
    """The name (or its no-space form, e.g. 'kaicenat') appears as whole words in the user's text."""
    n = re.sub(r"\s+", " ", (name or "").strip().strip("@").lower())
    t = (text or "").lower()
    if not n:
        return False
    if re.search(r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])", t):
        return True
    squashed = re.sub(r"[^a-z0-9]", "", n)
    return len(squashed) >= 3 and squashed in re.sub(r"[^a-z0-9 ]", "", t).split()


def blocked_url(url):
    return any(b in (url or "") for b in BLOCKED_VIDEO_IDS)


def count_in(text, default=1):
    m = re.search(r"\b(\d{1,2})\s*(clips?|shorts?|videos?|moments?)\b", text, re.I) or re.search(r"\bmake\s+(\d{1,2})\b", text, re.I)
    if m:
        return max(1, min(int(m.group(1)), 10))
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "a couple of": 2, "a few": 3}
    m = re.search(r"\b(one|two|three|four|five|six|a couple of|a few)\s+(clips?|shorts?|moments?)\b", text, re.I)
    return words[m.group(1).lower()] if m else default


def style_in(text):
    t = text.lower()
    for s, pat in (("funny", r"\b(funny|funniest|hilarious|lol|lmao|comedy|meme)\b"), ("hype", r"\bhype\b"),
                   ("rage", r"\b(rage|raging|angry)\b"), ("clutch", r"\bclutch\b"), ("storytime", r"\b(story|storytime)\b")):
        if re.search(pat, t):
            return s
    return "auto"


def ctype_in(text):
    t = text.lower()
    for c, pats in (("podcast", r"\b(podcast|interview|conversation)\b"), ("irl", r"\birl\b|\bvlog"),
                    ("tutorial", r"\b(tutorial|how to|guide)\b"), ("sports", r"\bsports?\b|football|soccer|nba|cricket"),
                    ("gaming", r"\b(gameplay|no cam|no facecam)\b"), ("stream", r"\b(stream|streamer|livestream|vod|twitch)\b")):
        if re.search(pats, t):
            return c
    return "auto"


def watermark_in(text):
    """Watermark text the user asked for; False if they said no watermark; None if not mentioned."""
    t = (text or "").strip()
    if re.search(r"\b(no|without|dont|don't|do not|remove|skip)\s+(a\s+|the\s+|any\s+|my\s+)?watermark", t, re.I):
        return False
    m = re.search(r"\bwatermark\s*(?:text)?\s*[:=]\s*[\"'\u201c]?(@?[\w][\w.\-]{0,23})", t, re.I) or \
        re.search(r"\b(?:add|put|include|use|with|want)\s+(?:a\s+|the\s+|my\s+|our\s+)?(?:watermark|logo)"
                  r"(?:\s+(?:that\s+says|saying|of|text|as|:))?\s*[\"'\u201c]?(@[\w][\w.\-]{0,23}|[A-Z][\w.\-]{1,23})", t)
    return m.group(1) if m else None


def _name_candidates(text):
    """Rule-based streamer name guesses from the user's words (each still validated)."""
    out = []
    pats = [r"\b(?:from|of|by)\s+(?:a\s+|an\s+|the\s+)?@?([A-Za-z0-9_][A-Za-z0-9_ .\-]{1,30}?)(?:'s)?\s+(?:live ?streams?|streams?|vods?|clips?|videos?|channel|twitch|youtube)\b",
            r"\bclip\s+@?([A-Za-z0-9_][A-Za-z0-9_.\-]{1,24})\b",
            r"\b(?:from|of|by)\s+@?([A-Za-z0-9_][A-Za-z0-9_ .\-]{1,30}?)\s*(?:[.!?,]|$)",
            r"@([A-Za-z0-9_]{2,25})"]
    for p in pats:
        for m in re.finditer(p, text, re.I):
            c = m.group(1).strip(" .,")
            c = re.sub(r"^(?:a|an|the)\s+", "", c, flags=re.I)
            if valid_name(c) and c.lower() not in {x.lower() for x in out}:
                out.append(c)
    return out


def rule_parse(text):
    t = text or ""
    urls = [u.rstrip(").,") for u in URL_RE.findall(t)]
    intent = "make_clip" if (CLIP_INTENT_RE.search(t) or urls) else ("question" if t.strip().endswith("?") else "chat")
    names = _name_candidates(t)
    return {"intent": intent, "streamer_or_channel": names[0] if names else None, "source_url": urls[0] if urls else None,
            "clip_count": count_in(t, 1), "style": style_in(t), "content_type": ctype_in(t), "watermark": watermark_in(t),
            "_candidates": names}


# --------------------------------------------------------------------------- AI extraction
INTENT_PROMPT = (
    "You extract a clip-editing request into JSON. Reply ONLY with one JSON object with exactly these keys:\n"
    '{"intent": "make_clip"|"question"|"chat", "streamer_or_channel": string or null, "source_url": string or null, '
    '"clip_count": integer or null, "style": "auto"|"hype"|"funny"|"rage"|"clutch"|"storytime", '
    '"content_type": "auto"|"stream"|"gaming"|"podcast"|"irl"|"tutorial"|"sports"|"general", "watermark": string or null}\n'
    "Rules: streamer_or_channel is a person's or channel's proper name copied exactly from the message, or null. "
    "Words like it, this, that, him, them, one, any are NEVER a name. source_url only if the message contains a link; "
    "never invent links. clip_count only if the message says a number of clips, else null. watermark only if the "
    "message asks for a watermark, else null.")


def llm_extract(text, complete):
    """complete(messages) -> str|None (the app's free AI). Returns a dict or None."""
    if not complete:
        return None
    try:
        raw = complete([{"role": "system", "content": INTENT_PROMPT}, {"role": "user", "content": text[:1500]}])
    except Exception:
        return None
    if not raw:
        return None
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def validate(d, text, kb_lookup=None, kb_mentions=None):
    """Check every AI field against the user's own text; fill gaps with the rule parser. Returns (intent, notes)."""
    rp = rule_parse(text)
    d = d if isinstance(d, dict) else {}
    notes = []
    out = {"by": "ai" if d else "rules"}
    it = str(d.get("intent") or "").lower()
    out["intent"] = it if it in INTENTS else rp["intent"]
    if rp["intent"] == "make_clip" and out["intent"] != "make_clip" and CLIP_INTENT_RE.search(text):
        out["intent"] = "make_clip"
        notes.append("intent: clip words in the message -> make_clip")
    # source url: must be pasted by the user, never blocked
    urls = [u.rstrip(").,") for u in URL_RE.findall(text)]
    su = d.get("source_url")
    if su and su not in urls:
        notes.append(f"source_url {su!r} rejected: not in the message")
        su = None
    su = su or (urls[0] if urls else None)
    if su and blocked_url(su):
        notes.append("source_url rejected: blocked placeholder video")
        su = None
    out["source_url"] = su
    # streamer: proper name that appears in the message; KB alias mentions are the strongest signal
    cands = []
    for c in [d.get("streamer_or_channel")] + rp["_candidates"]:
        if isinstance(c, str) and c.strip() and c not in cands:
            cands.append(c.strip())
    name = None
    for c in cands:
        if not valid_name(c):
            notes.append(f"name {c!r} rejected: not a name")
            continue
        if not name_in_text(c, text):
            notes.append(f"name {c!r} rejected: not in the message")
            continue
        name = c
        break
    mentions = (kb_mentions(text) if kb_mentions else []) or []
    entry = kb_lookup(name) if (name and kb_lookup) else None
    if mentions and not entry:
        m0 = mentions[0]
        notes.append(f"name -> {m0['name']} (known streamer mentioned in the message)")
        name, entry = m0["name"], m0
    out["streamer_or_channel"] = name
    out["streamer_entry"] = entry
    # count: only what the user typed
    out["clip_count"] = count_in(text, 1)
    if d.get("clip_count") not in (None, out["clip_count"]):
        notes.append(f"clip_count {d.get('clip_count')!r} ignored: the message says {out['clip_count']}")
    st = str(d.get("style") or "").lower()
    out["style"] = rp["style"] if rp["style"] != "auto" else (st if st in STYLES else "auto")
    ct = str(d.get("content_type") or "").lower()
    out["content_type"] = rp["content_type"] if rp["content_type"] != "auto" else (ct if ct in CTYPES else "auto")
    out["watermark"] = rp["watermark"]          # only what the user literally asked for
    return out, notes


def understand(text, complete=None, kb_lookup=None, kb_mentions=None):
    raw = llm_extract(text, complete) if complete else None
    res, notes = validate(raw, text, kb_lookup, kb_mentions)
    res["raw"] = {k: v for k, v in (raw or {}).items()} if raw else None
    res["notes"] = notes
    return res
