"""In-memory job queue: 1 worker, per-IP daily limit, janitor that deletes old clips."""
import datetime as dt
import logging
import queue
import threading
import time
import traceback
import urllib.parse
import uuid
from dataclasses import dataclass, field

from . import config, pipeline
from .errors import BlockedError, ClipFarmerError, JobCancelled, JobTimeout

log = logging.getLogger("clipfarmer.jobs")


def _now() -> float:
    return time.time()


def _iso(t: float | None) -> str | None:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat().replace("+00:00", "Z") if t else None


@dataclass
class Job:
    id: str
    prompt: str
    count_requested: int | None
    style: str
    layout: str
    ip: str
    status: str = "queued"      # queued | running | done | blocked | failed | cancelled | expired
    progress: int = 0
    steps: list = field(default_factory=list)
    request: dict | None = None
    video: dict | None = None
    moments: list = field(default_factory=list)
    clips: list = field(default_factory=list)
    blocked: dict | None = None
    error: dict | None = None
    created_at: float = field(default_factory=_now)
    started_at: float | None = None
    finished_at: float | None = None
    cancel_requested: bool = False

    # called from the pipeline
    def step(self, text: str, progress: int | None = None):
        self.steps.append({"at": _iso(_now()), "text": text})
        if progress is not None:
            self.progress = max(self.progress, min(100, progress))
        log.info("[%s] %s", self.id, text)

    def check(self):
        if self.cancel_requested:
            raise JobCancelled("Cancelled.")
        if self.started_at and _now() - self.started_at > config.JOB_TIMEOUT_SECONDS:
            raise JobTimeout(f"This took longer than {config.JOB_TIMEOUT_SECONDS // 60} minutes, so I stopped.")

    def add_clip(self, clip: dict):
        clip["created_at"] = _iso(_now())
        clip["expires_at"] = _iso(_now() + config.CLIP_TTL_SECONDS)
        self.clips.append(clip)

    def public(self, base_url: str = "", position: int | None = None) -> dict:
        def abs_url(name):
            return f"{base_url}/clips/{name}" if name else None
        return {
            "job_id": self.id, "status": self.status, "progress": self.progress,
            "message": self.steps[-1]["text"] if self.steps else "Waiting in line",
            "queue_position": position, "steps": self.steps, "request": self.request, "video": self.video,
            "moments": self.moments,
            "clips": [{**c, "url": abs_url(c["file"]), "thumbnail_url": abs_url(c.get("thumbnail_file"))} for c in self.clips],
            "blocked": self.blocked, "error": self.error,
            "created_at": _iso(self.created_at), "started_at": _iso(self.started_at), "finished_at": _iso(self.finished_at),
        }


def handoff_payload(job: Job, e: BlockedError) -> dict:
    v = e.video
    video_url = v.url if v else ""
    params = {"v": "1", "url": video_url, "count": str((job.request or {}).get("count") or job.count_requested or 3),
              "style": job.style}
    if e.moments:
        params["moments"] = ",".join(f"{m['start']:.0f}-{m['end']:.0f}" for m in e.moments)
    deep_link = f"{config.DESKTOP_URL_SCHEME}://clip?" + urllib.parse.urlencode(params)
    return {
        "video_url": video_url, "title": v.title if v else None, "channel": v.channel if v else None,
        "platform": v.platform if v else None, "duration": v.duration if v else None,
        "thumbnail": v.thumbnail if v else None,
        "reason": e.message, "reason_code": e.reason_code,
        "handoff": {
            "version": 1, "action": "clip", "video_url": video_url, "prompt": job.prompt,
            "count": int(params["count"]), "style": job.style, "layout": job.layout,
            "moments": e.moments, "deep_link": deep_link,
        },
    }


class JobManager:
    def __init__(self):
        self.jobs: dict[str, Job] = {}
        self.q: "queue.Queue[str]" = queue.Queue()
        self.waiting: list[str] = []
        self.lock = threading.Lock()
        self.ip_counts: dict[tuple[str, str], int] = {}
        self.day_total: dict[str, int] = {}
        self._started = False

    # ---------------------------------------------------------- limits
    @staticmethod
    def _day() -> str:
        return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    def remaining_for(self, ip: str) -> int:
        return max(0, config.DAILY_JOBS_PER_IP - self.ip_counts.get((self._day(), ip), 0))

    def submit(self, prompt: str, count: int | None, style: str, layout: str, ip: str) -> Job:
        with self.lock:
            day = self._day()
            if self.ip_counts.get((day, ip), 0) >= config.DAILY_JOBS_PER_IP:
                raise ClipFarmerError(f"You've used all {config.DAILY_JOBS_PER_IP} cloud clips for today. "
                                      "Try again tomorrow, or use the Clip Farmer desktop app.", "daily_limit")
            if self.day_total.get(day, 0) >= config.DAILY_JOBS_TOTAL:
                raise ClipFarmerError("The free server has hit today's limit. Try again tomorrow.", "server_daily_limit")
            if len(self.waiting) >= config.MAX_QUEUE_LENGTH:
                raise ClipFarmerError("The server is busy. Try again in a few minutes.", "queue_full")
            job = Job(id=uuid.uuid4().hex[:12], prompt=prompt, count_requested=count, style=style, layout=layout, ip=ip)
            self.jobs[job.id] = job
            self.ip_counts[(day, ip)] = self.ip_counts.get((day, ip), 0) + 1
            self.day_total[day] = self.day_total.get(day, 0) + 1
            self.waiting.append(job.id)
            self.q.put(job.id)
            return job

    def _refund(self, job: Job):
        with self.lock:
            key = (self._day(), job.ip)
            if self.ip_counts.get(key, 0) > 0:
                self.ip_counts[key] -= 1

    def position(self, job_id: str) -> int | None:
        with self.lock:
            return self.waiting.index(job_id) + 1 if job_id in self.waiting else None

    def cancel(self, job_id: str, ip: str) -> bool:
        job = self.jobs.get(job_id)
        if not job or job.ip != ip:
            return False
        job.cancel_requested = True
        return True

    # ---------------------------------------------------------- threads
    def start(self):
        if self._started:
            return
        self._started = True
        config.CLIPS_DIR.mkdir(parents=True, exist_ok=True)
        config.WORK_DIR.mkdir(parents=True, exist_ok=True)
        for _ in range(config.MAX_CONCURRENT_JOBS):
            threading.Thread(target=self._worker, daemon=True, name="clip-worker").start()
        threading.Thread(target=self._janitor, daemon=True, name="janitor").start()

    def _worker(self):
        while True:
            job_id = self.q.get()
            with self.lock:
                if job_id in self.waiting:
                    self.waiting.remove(job_id)
            job = self.jobs.get(job_id)
            if not job:
                continue
            if job.cancel_requested:
                job.status, job.finished_at = "cancelled", _now()
                continue
            job.status, job.started_at = "running", _now()
            try:
                pipeline.run(job)
                job.status = "done" if job.clips else "failed"
                if not job.clips:
                    job.error = {"code": "no_clips", "message": "No clips could be made."}
            except BlockedError as e:
                job.status = "blocked"
                job.blocked = handoff_payload(job, e)
                job.step("The video site blocked this server. You can finish it in the Clip Farmer desktop app.", None)
                self._refund(job)
            except JobCancelled:
                job.status = "cancelled"
                self._refund(job)
            except ClipFarmerError as e:
                job.status = "failed"
                job.error = {"code": e.code, "message": e.message}
                job.step(e.message, None)
                if job.clips:            # partial success still counts as done
                    job.status = "done"
                else:
                    self._refund(job)
            except Exception as e:
                log.error("job %s crashed: %s", job.id, traceback.format_exc())
                job.status = "failed" if not job.clips else "done"
                job.error = {"code": "internal", "message": "Something went wrong on the server while making clips."}
                job.step(job.error["message"], None)
                self._refund(job)
            finally:
                job.finished_at = _now()

    def _janitor(self):
        while True:
            try:
                cutoff = _now() - config.CLIP_TTL_SECONDS
                for p in config.CLIPS_DIR.glob("*"):
                    if p.stat().st_mtime < cutoff:
                        p.unlink(missing_ok=True)
                for job in list(self.jobs.values()):
                    if job.finished_at and job.finished_at < cutoff:
                        if job.status == "done":
                            job.status = "expired"
                            job.clips = []
                    if job.finished_at and job.finished_at < _now() - 6 * 3600:
                        self.jobs.pop(job.id, None)
                with self.lock:
                    today = self._day()
                    for k in [k for k in self.ip_counts if k[0] != today]:
                        self.ip_counts.pop(k, None)
            except Exception as e:
                log.warning("janitor: %s", e)
            time.sleep(120)


manager = JobManager()
