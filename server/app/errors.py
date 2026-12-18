"""Error types and yt-dlp error classification."""
import re


class ClipFarmerError(Exception):
    code = "error"

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class UserFacingError(ClipFarmerError):
    """Something about the request we can explain (nothing found, live stream, too long...)."""
    code = "not_found"


class UnavailableError(ClipFarmerError):
    code = "unavailable"


class BlockedError(ClipFarmerError):
    """The platform refused this server (bot check, 403, 429...). The desktop app may still work."""
    code = "blocked"

    def __init__(self, message: str, reason_code: str, raw: str = ""):
        super().__init__(message, "blocked")
        self.reason_code = reason_code
        self.raw = raw[:500]
        self.video = None      # filled by the pipeline
        self.moments = []      # moment hints found before the block, if any


class JobCancelled(ClipFarmerError):
    code = "cancelled"


class JobTimeout(ClipFarmerError):
    code = "timeout"


_BLOCK_RULES = [
    (r"sign in to confirm you.?re not a bot|not a bot|confirm you are not a robot", "bot_check",
     "YouTube asked this server to prove it is not a bot."),
    (r"sign in to confirm your age|age.?restricted|inappropriate for some users", "age_restricted",
     "This video is age-restricted and needs a signed-in account."),
    (r"http error 429|too many requests", "rate_limited",
     "The video site is rate-limiting this server right now."),
    (r"http error 403|403: forbidden|forbidden", "forbidden",
     "The video site refused the download from this server (403)."),
    (r"po.?token|requested format is not available|only images are available|unable to download video data",
     "format_blocked",
     "The video site did not give this server a downloadable copy."),
    (r"not available in your country|geo.?restrict|blocked it in your country", "geo_blocked",
     "This video is not available in the server's region."),
]

_UNAVAILABLE_RULES = [
    (r"private video", "This video is private."),
    (r"members.?only|join this channel", "This video is for channel members only."),
    (r"video unavailable|has been removed|does not exist|account associated with this video has been terminated",
     "This video is unavailable."),
    (r"subscriber.?only|subscribers only", "This VOD is for subscribers only."),
]


def classify_ytdlp_error(raw: str) -> ClipFarmerError:
    low = (raw or "").lower()
    for pat, msg in _UNAVAILABLE_RULES:
        if re.search(pat, low):
            return UnavailableError(msg)
    for pat, code, msg in _BLOCK_RULES:
        if re.search(pat, low):
            return BlockedError(msg, code, raw)
    return ClipFarmerError("The video site returned an error: " + re.sub(r"\s+", " ", raw)[:200], "download_error")
