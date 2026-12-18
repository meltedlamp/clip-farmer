"""All tunable limits live here. Most can be overridden with env vars (see README)."""
import os
from pathlib import Path


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


VERSION = "0.1.0"

# --- storage -------------------------------------------------------------
DATA_DIR = Path(os.environ.get("CF_DATA_DIR", "/tmp/clipfarmer"))
CLIPS_DIR = DATA_DIR / "clips"
WORK_DIR = DATA_DIR / "work"
FONTS_DIR = Path(__file__).resolve().parent / "fonts"

# --- queue and abuse limits ---------------------------------------------
MAX_CONCURRENT_JOBS = 1                                   # one job at a time (free CPU)
MAX_QUEUE_LENGTH = _int("CF_MAX_QUEUE", 8)                # waiting jobs before we answer 503
DAILY_JOBS_PER_IP = _int("CF_DAILY_JOBS_PER_IP", 5)       # per visitor IP per UTC day
DAILY_JOBS_TOTAL = _int("CF_DAILY_JOBS_TOTAL", 150)       # whole server per UTC day
PROMPT_MAX_CHARS = 300
DEFAULT_CLIP_COUNT = 3
MAX_CLIPS_PER_JOB = 5
CLIP_TTL_SECONDS = _int("CF_CLIP_TTL", 3600)              # finished clips auto-delete after this
JOB_TIMEOUT_SECONDS = _int("CF_JOB_TIMEOUT", 15 * 60)     # whole job hard deadline
FFMPEG_TIMEOUT_SECONDS = 300

# --- source video limits -------------------------------------------------
MAX_SOURCE_SECONDS = 12 * 3600          # longest VOD we will even look at (only parts are downloaded)
FULL_AUDIO_MAX_SECONDS = 20 * 60        # <= this: download the whole audio track and transcribe it
SAMPLE_WINDOW_SECONDS = 75              # long VODs: listen to N windows of this length
MAX_SAMPLE_WINDOWS = 8
MAX_VIDEO_DOWNLOAD_SECONDS = 6 * 60     # total video seconds downloaded per job
SOURCE_MAX_HEIGHT = 720                 # never download above 720p

# --- clip shape ----------------------------------------------------------
CLIP_MIN_SECONDS = 15
CLIP_TARGET_SECONDS = 35
CLIP_MAX_SECONDS = 58
SECTION_PADDING_SECONDS = 6             # extra seconds downloaded around a moment, for clean cuts
OUTPUT_W, OUTPUT_H, OUTPUT_FPS = 1080, 1920, 30
OUTPUT_MAX_BYTES = int(19.5 * 1024 * 1024)   # stays under 20 MB

# --- models --------------------------------------------------------------
WHISPER_MODEL = os.environ.get("CF_WHISPER_MODEL", "tiny")    # tiny | base | small
WHISPER_THREADS = _int("CF_WHISPER_THREADS", 0)                # 0 = all cores
SOCKET_TIMEOUT = 20
LLM_TIMEOUT = 25

# --- web -----------------------------------------------------------------
ALLOWED_ORIGINS = [o.strip() for o in os.environ.get(
    "CF_ALLOWED_ORIGINS",
    "https://clipfarmer-epx.pages.dev,http://localhost:8080,http://127.0.0.1:8080",
).split(",") if o.strip()]
# preview deploys like https://p1-preview.clipfarmer-epx.pages.dev
ALLOWED_ORIGIN_REGEX = os.environ.get("CF_ALLOWED_ORIGIN_REGEX", r"https://([a-z0-9-]+\.)?clipfarmer-epx\.pages\.dev")
TRUST_PROXY_HEADERS = os.environ.get("CF_TRUST_PROXY", "1") == "1"   # Hugging Face sits behind a proxy

# --- branding (off by default, for every user) ---------------------------
WATERMARK_TEXT = os.environ.get("CF_WATERMARK_TEXT", "")

# --- optional keys (server env secrets only, never in the web app) -------
YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY", "")

# --- relay (Cloudflare Pages /api/clipserver -> tunnel -> this server) ----
# When CF_REQUIRE_RELAY=1, every route except /health needs the X-Relay-Token header that matches the
# token the launcher wrote to RELAY_TOKEN_FILE (a fresh random token each start, shared only with the relay).
REQUIRE_RELAY = os.environ.get("CF_REQUIRE_RELAY", "0") == "1"
RELAY_TOKEN_FILE = Path(os.environ.get("CF_RELAY_TOKEN_FILE", str(DATA_DIR / "relay_token")))

# --- desktop handoff -----------------------------------------------------
DESKTOP_URL_SCHEME = "clipfarmer"
