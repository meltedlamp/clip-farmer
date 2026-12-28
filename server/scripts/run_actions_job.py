#!/usr/bin/env python3
"""One-shot clip job for GitHub Actions. Reads CF_JOB_* env vars; never uses a shell."""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.errors import BlockedError, ClipFarmerError, JobCancelled, JobTimeout  # noqa: E402
from app.jobs import Job, _now, handoff_payload  # noqa: E402
from app import pipeline  # noqa: E402

JOB_ID_RE = re.compile(r"^[a-f0-9]{12}$")
STYLES = {"bold", "clean", "none", "hype", "hormozi", "neon"}
LAYOUTS = {"auto", "fit", "fill", "split"}
ALLOWED_HOST = re.compile(
    r"^https://((www|m)\.)?(youtube\.com|youtu\.be|twitch\.tv)(/|$)",
    re.I,
)
URL_RE = re.compile(r"https?://[^\s]+", re.I)


def fail_status(job_id: str, message: str, code: str = "internal") -> dict:
    return {
        "job_id": job_id,
        "status": "failed",
        "progress": 0,
        "message": message,
        "queue_position": None,
        "steps": [{"at": None, "text": message}],
        "request": None,
        "video": None,
        "moments": [],
        "clips": [],
        "blocked": None,
        "error": {"code": code, "message": message},
        "created_at": None,
        "started_at": None,
        "finished_at": None,
        "backend": "github-actions",
    }


def validate() -> tuple[str, str, int | None, str, str]:
    job_id = (os.environ.get("CF_JOB_ID") or "").strip()
    prompt = (os.environ.get("CF_JOB_PROMPT") or "").replace("\x00", " ").strip()
    style = (os.environ.get("CF_JOB_STYLE") or "bold").strip() or "bold"
    layout = (os.environ.get("CF_JOB_LAYOUT") or "auto").strip() or "auto"
    raw_count = (os.environ.get("CF_JOB_COUNT") or "").strip()
    count = int(raw_count) if raw_count.isdigit() else None
    if not JOB_ID_RE.match(job_id):
        raise ValueError("bad job id")
    if not (3 <= len(prompt) <= config.PROMPT_MAX_CHARS):
        raise ValueError("prompt must be 3-300 characters")
    if style not in STYLES:
        raise ValueError("bad style")
    if layout not in LAYOUTS:
        raise ValueError("bad layout")
    if count is not None and not (1 <= count <= config.MAX_CLIPS_PER_JOB):
        raise ValueError("bad count")
    for url in URL_RE.findall(prompt):
        cleaned = url.rstrip(").,]}>\"'")
        if not ALLOWED_HOST.match(cleaned):
            raise ValueError("only YouTube and Twitch https links are allowed")
    return job_id, prompt, count, style, layout


def write_out(out_dir: Path, payload: dict, clips_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    clips_out = out_dir / "clips"
    clips_out.mkdir(exist_ok=True)
    for clip in payload.get("clips") or []:
        for key in ("file", "thumbnail_file"):
            name = clip.get(key)
            if not name or "/" in name or "\\" in name or ".." in name:
                continue
            src = clips_dir / name
            if src.is_file():
                shutil.copy2(src, clips_out / name)
    (out_dir / "status.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    out_dir = Path(os.environ.get("CF_JOB_OUT") or "/tmp/clipfarmer-out")
    job_id = (os.environ.get("CF_JOB_ID") or "unknown").strip()
    try:
        job_id, prompt, count, style, layout = validate()
    except Exception as e:
        write_out(out_dir, fail_status(job_id if JOB_ID_RE.match(job_id) else "000000000000", str(e), "invalid"), config.CLIPS_DIR)
        print("invalid job inputs:", e, file=sys.stderr)
        return 2

    config.CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    job = Job(id=job_id, prompt=prompt, count_requested=count, style=style, layout=layout, ip="github-actions")
    job.status, job.started_at = "running", _now()
    job.step("Cloud runner started. Finding the video and making clips…", 4)
    try:
        pipeline.run(job)
        job.status = "done" if job.clips else "failed"
        if not job.clips:
            job.error = {"code": "no_clips", "message": "No clips could be made."}
    except BlockedError as e:
        job.status = "blocked"
        job.blocked = handoff_payload(job, e)
        job.step("The video site blocked this server. You can finish it in the Clip Farmer desktop app.", None)
    except JobCancelled:
        job.status = "cancelled"
    except ClipFarmerError as e:
        job.status = "failed"
        job.error = {"code": e.code, "message": e.message}
        job.step(e.message, None)
        if job.clips:
            job.status = "done"
    except Exception:
        traceback.print_exc()
        job.status = "failed" if not job.clips else "done"
        job.error = {"code": "internal", "message": "Something went wrong on the server while making clips."}
        job.step(job.error["message"], None)
    finally:
        job.finished_at = _now()

    payload = job.public("", None)
    payload["backend"] = "github-actions"
    payload["queue_position"] = None
    write_out(out_dir, payload, config.CLIPS_DIR)
    print(json.dumps({"job_id": job.id, "status": job.status, "clips": len(job.clips)}))
    return 0 if job.status in ("done", "blocked") else 1


if __name__ == "__main__":
    raise SystemExit(main())
