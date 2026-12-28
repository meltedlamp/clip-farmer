"""HTTP API. Run: uvicorn app.main:app --host 0.0.0.0 --port 7860 --proxy-headers --forwarded-allow-ips='*'"""
import hmac
import logging
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import config, llm
from .errors import ClipFarmerError
from .jobs import manager

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    manager.start()
    yield


app = FastAPI(title="Clip Farmer server", version=config.VERSION, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_origin_regex=config.ALLOWED_ORIGIN_REGEX or None,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
    max_age=600,
)


class JobIn(BaseModel):
    prompt: str = Field(..., min_length=3, max_length=config.PROMPT_MAX_CHARS)
    count: int | None = Field(None, ge=1, le=config.MAX_CLIPS_PER_JOB)
    style: str = Field("bold", pattern="^(bold|clean|none|hype|hormozi|neon)$")
    layout: str = Field("auto", pattern="^(auto|fit|fill|split)$")


_relay_cache = {"mtime": None, "token": ""}


def _relay_token() -> str:
    try:
        m = config.RELAY_TOKEN_FILE.stat().st_mtime
    except OSError:
        return ""
    if _relay_cache["mtime"] != m:
        _relay_cache["token"] = config.RELAY_TOKEN_FILE.read_text(encoding="utf-8").strip()
        _relay_cache["mtime"] = m
    return _relay_cache["token"]


def from_relay(request: Request) -> bool:
    got = request.headers.get("x-relay-token", "")
    want = _relay_token()
    return bool(got and want and hmac.compare_digest(got, want))


@app.middleware("http")
async def relay_guard(request: Request, call_next):
    if config.REQUIRE_RELAY and request.url.path not in ("/", "/health") and not from_relay(request):
        return JSONResponse(status_code=403, content={"error": "forbidden", "message": "Use the Clip Farmer website."})
    return await call_next(request)


def client_ip(request: Request) -> str:
    if from_relay(request) and request.headers.get("x-client-ip"):
        return request.headers["x-client-ip"].strip()[:64]
    if config.TRUST_PROXY_HEADERS and not config.REQUIRE_RELAY:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def base_url(request: Request) -> str:
    pub = request.headers.get("x-public-base", "")
    if pub.startswith("https://") and from_relay(request):
        return pub.rstrip("/")
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}"


@app.get("/")
@app.get("/health")
def health():
    return {"ok": True, "name": "clipfarmer-server", "version": config.VERSION,
            "queue_length": len(manager.waiting), "llm": llm.configured() or ["rules"],
            "whisper_model": config.WHISPER_MODEL,
            "limits": {"clips_per_job": config.MAX_CLIPS_PER_JOB, "jobs_per_ip_per_day": config.DAILY_JOBS_PER_IP,
                       "clip_ttl_seconds": config.CLIP_TTL_SECONDS, "max_clip_seconds": config.CLIP_MAX_SECONDS}}


@app.post("/jobs", status_code=202)
def create_job(body: JobIn, request: Request):
    ip = client_ip(request)
    try:
        job = manager.submit(body.prompt.strip(), body.count, body.style, body.layout, ip)
    except ClipFarmerError as e:
        code = 429 if e.code.endswith("daily_limit") else 503
        return JSONResponse(status_code=code, content={"error": e.code, "message": e.message,
                                                       "remaining_today": manager.remaining_for(ip)})
    b = base_url(request)
    return {"job_id": job.id, "status": job.status, "queue_position": manager.position(job.id),
            "status_url": f"{b}/jobs/{job.id}", "remaining_today": manager.remaining_for(ip),
            "poll_every_seconds": 3}


@app.get("/jobs/{job_id}")
def get_job(job_id: str, request: Request):
    job = manager.jobs.get(job_id)
    if not job:
        raise HTTPException(404, detail={"error": "not_found", "message": "That job doesn't exist or has expired."})
    return job.public(base_url(request), manager.position(job.id))


@app.delete("/jobs/{job_id}")
def cancel_job(job_id: str, request: Request):
    if not manager.cancel(job_id, client_ip(request)):
        raise HTTPException(404, detail={"error": "not_found", "message": "No such job for you."})
    return {"ok": True}


_FILE_RE = re.compile(r"^[a-f0-9]{12}_\d{1,2}\.(mp4|jpg)$")


@app.get("/clips/{name}")
def get_clip(name: str):
    if not _FILE_RE.match(name):
        raise HTTPException(404, detail={"error": "not_found", "message": "No such clip."})
    path = config.CLIPS_DIR / name
    if not path.exists():
        raise HTTPException(410, detail={"error": "expired", "message": "This clip was deleted after an hour. Make it again."})
    media = "video/mp4" if name.endswith(".mp4") else "image/jpeg"
    return FileResponse(path, media_type=media, filename=f"clipfarmer-{name}", content_disposition_type="inline",
                        headers={"Cache-Control": "private, max-age=3600"})
