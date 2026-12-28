"""Turn a typed request into a structured one. LLM if a key is set, rules otherwise (and as a safety net)."""
import re
from dataclasses import asdict, dataclass, field

from . import config, llm

MOODS = ("funny", "hype", "rage", "scary", "emotional", "best")
STYLES = ("bold", "clean", "none", "hype", "hormozi", "neon")
LAYOUTS = ("auto", "fit", "fill", "split")

_NUM_WORDS = {"one": 1, "a": 1, "an": 1, "single": 1, "two": 2, "couple": 2, "three": 3, "few": 3,
              "four": 4, "five": 5, "several": 4}
_URL_RE = re.compile(r"https?://[^\s]+", re.I)
_LATEST_RE = re.compile(r"\b(latest|newest|last|recent|most recent|new|today'?s|yesterday'?s|tonight'?s)\b", re.I)
_STREAM_RE = re.compile(r"\b(stream|streams|livestream|live stream|vod|vods|broadcast|twitch)\b", re.I)
_VIDEO_RE = re.compile(r"\b(video|videos|upload|vlog|episode|youtube)\b", re.I)
_MOOD_RULES = [
    ("funny", r"funn(y|iest)|hilarious|laugh|lol|comedy|meme"),
    ("rage", r"rage|raging|angry|mad|tilt"),
    ("scary", r"scar(y|iest)|jump ?scares?|horror|creepy"),
    ("emotional", r"emotional|wholesome|sad|cry|crying|heartwarming"),
    ("hype", r"hype|clutch|insane|crazy|epic|wild|craziest|best plays?|highlights?"),
]
_FILLER = re.compile(
    r"\b(give me|make( me)?|create|generate|find|get|cut|clip|clips|shorts?|moments?|highlights?|please|pls|"
    r"the|from|of|in|on|a|an|some|best|top|funniest|funny|craziest|latest|newest|last|recent|most recent|new|"
    r"stream|video|vod|livestream|upload|youtube|twitch|one|two|three|four|five|few|couple|his|her|their|"
    r"part|parts|bits?|i want|can you|could you|for me|out|with)\b", re.I)


@dataclass
class ClipRequest:
    prompt: str
    count: int = config.DEFAULT_CLIP_COUNT
    style: str = "bold"
    layout: str = "auto"
    creator: str | None = None
    platform: str = "any"          # twitch | youtube | any
    content: str = "any"           # stream | video | any
    latest: bool = False
    mood: str = "best"
    search_query: str = ""
    url: str | None = None
    parsed_by: str = "rules"
    notes: list[str] = field(default_factory=list)

    def public(self) -> dict:
        d = asdict(self)
        d.pop("notes", None)
        return d

    def describe(self) -> str:
        what = f"{self.count} {self.mood if self.mood != 'best' else 'best'} clip" + ("s" if self.count != 1 else "")
        if self.url:
            return f"{what} from the link you gave"
        src = self.creator or f"“{self.search_query}”"
        which = "latest " if self.latest else ""
        kind = {"stream": "stream", "video": "video"}.get(self.content, "video or stream")
        plat = {"twitch": " on Twitch", "youtube": " on YouTube"}.get(self.platform, "")
        return f"{what} from {src}'s {which}{kind}{plat}"


def _count_from(prompt: str) -> int | None:
    m = re.search(r"\b(\d{1,2})\s*(?:x\s*)?(?:[a-z]+\s+){0,2}?(?:clips?|shorts?|moments?|highlights?|videos?|parts?)\b", prompt, re.I)
    if m:
        return int(m.group(1))
    m = re.search(r"\b(one|two|three|four|five|a|an|single|couple|few|several)\s+(?:of\s+)?(?:[a-z]+\s+){0,2}?"
                  r"(?:clips?|shorts?|moments?|highlights?)\b", prompt, re.I)
    if m:
        return _NUM_WORDS.get(m.group(1).lower())
    return None


def _creator_from(prompt: str) -> str | None:
    p = prompt.strip().rstrip("?.!")
    # "... from Kai Cenat's latest stream" / "MrBeast's newest video"
    m = re.search(r"([@\w][\w .@-]{0,60}?)\s*(?:'s|’s|s')\s+(?:(?:latest|newest|last|recent|most recent|new|"
                  r"today'?s|yesterday'?s|tonight'?s|best|funniest|biggest)\s+)*"
                  r"(?:stream|livestream|vod|video|upload|broadcast|episode|clip)", p, re.I)
    if m:
        cand = re.split(r"\b(?:from|of|by|in|on|for)\b", m.group(1), flags=re.I)[-1]
        cand = cand.strip(" -@")
        if cand:
            return cand
    # "... from Kai Cenat" / "clips of IShowSpeed" / "by xQc"
    m = re.search(r"\b(?:from|of|by)\s+(?!(?:the|a|an|this|that|my|his|her|their)\b)(@?[\w][\w.]*(?:\s+[A-Z0-9][\w.]*){0,3})", p, re.I)
    if m:
        cand = m.group(1).strip(" @")
        if cand.lower() not in {"the", "a", "his", "her", "their", "my", "this", "that"}:
            # drop trailing generic words
            cand = re.sub(r"(\s+(latest|newest|stream|streams|video|videos|vod|vods|today|yesterday|twitch|youtube|clips?|moments?|highlights?|channel))+$", "", cand, flags=re.I)
            return cand
    return None


def parse_rules(prompt: str, count: int | None, style: str, layout: str) -> ClipRequest:
    req = ClipRequest(prompt=prompt, style=style, layout=layout)
    url = _URL_RE.search(prompt)
    if url:
        req.url = url.group(0).rstrip(").,")
    c = count or _count_from(prompt) or config.DEFAULT_CLIP_COUNT
    req.count = max(1, min(config.MAX_CLIPS_PER_JOB, int(c)))
    req.latest = bool(_LATEST_RE.search(prompt))
    low = prompt.lower()
    if "twitch" in low:
        req.platform = "twitch"
    elif "youtube" in low or "yt " in low:
        req.platform = "youtube"
    if _STREAM_RE.search(prompt):
        req.content = "stream"
    elif _VIDEO_RE.search(prompt):
        req.content = "video"
    for mood, pat in _MOOD_RULES:
        if re.search(pat, low):
            req.mood = mood
            break
    if not req.url:
        req.creator = _creator_from(prompt)
        if req.creator:
            req.search_query = req.creator
        else:
            q = re.sub(r"\b\d{1,2}\s*(clips?|shorts?|moments?|highlights?)\b", " ", prompt, flags=re.I)
            q = _FILLER.sub(" ", q)
            q = re.sub(r"[^\w\s'&-]", " ", q)
            req.search_query = re.sub(r"\s+", " ", q).strip() or prompt.strip()
    return req


_SYSTEM = (
    "You read requests for a short-video clipping tool and return ONLY JSON with keys: "
    "creator (streamer/YouTuber name or null), platform ('twitch'|'youtube'|'any'), "
    "content ('stream'|'video'|'any'), latest (true if they want the newest/latest/last one), "
    "count (1-5 or null), mood ('funny'|'hype'|'rage'|'scary'|'emotional'|'best'), "
    "search_query (what to type into a video search to find the source video). No prose."
)


def parse_request(prompt: str, count: int | None = None, style: str = "bold", layout: str = "auto") -> ClipRequest:
    style = style if style in STYLES else "bold"
    layout = layout if layout in LAYOUTS else "auto"
    req = parse_rules(prompt, count, style, layout)
    if req.url or not llm.available():
        return req
    data, provider = llm.chat_json(_SYSTEM, prompt[: config.PROMPT_MAX_CHARS], max_tokens=200)
    if not isinstance(data, dict):
        return req
    try:
        if isinstance(data.get("creator"), str) and data["creator"].strip():
            req.creator = data["creator"].strip()[:60]
        if data.get("platform") in ("twitch", "youtube", "any"):
            req.platform = data["platform"]
        if data.get("content") in ("stream", "video", "any"):
            req.content = data["content"]
        if isinstance(data.get("latest"), bool):
            req.latest = data["latest"]
        if count is None and isinstance(data.get("count"), int):
            req.count = max(1, min(config.MAX_CLIPS_PER_JOB, data["count"]))
        if data.get("mood") in MOODS:
            req.mood = data["mood"]
        if isinstance(data.get("search_query"), str) and data["search_query"].strip():
            req.search_query = data["search_query"].strip()[:120]
        elif req.creator:
            req.search_query = req.creator
        req.parsed_by = provider or "llm"
    except Exception:
        pass
    return req
