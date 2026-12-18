# Clip Farmer server: API contract (v1)

The web app (clipfarmer-epx.pages.dev/app) talks to this server over plain HTTPS + JSON.
No keys or tokens are sent from the browser. CORS allows https://clipfarmer-epx.pages.dev,
its preview subdomains (\*.clipfarmer-epx.pages.dev) and localhost:8080 (change with `CF_ALLOWED_ORIGINS`).

Base URL: `https://<owner>-<space-name>.hf.space` on Hugging Face (or wherever it is hosted).
Put it in one constant in the web app, e.g. `const CF_SERVER = "https://..."`.

---

## GET /health

Wake-up + capability check. Call it when the "Type a request" box gets focus, because a sleeping
free server can take ~30-60 s to start.

```json
{ "ok": true, "name": "clipfarmer-server", "version": "0.1.0", "queue_length": 0,
  "llm": ["rules"], "whisper_model": "tiny",
  "limits": { "clips_per_job": 5, "jobs_per_ip_per_day": 5, "clip_ttl_seconds": 3600, "max_clip_seconds": 58 } }
```

## POST /jobs

Request body:

| field  | type   | required | notes |
|--------|--------|----------|-------|
| prompt | string | yes | 3-300 chars. e.g. "funniest moments from Kai Cenat's latest stream", or a YouTube/Twitch link |
| count  | int    | no  | 1-5. If missing, read from the prompt ("3 clips ..."), default 3 |
| style  | string | no  | caption style: "bold" (default, word-by-word yellow highlight), "clean" (white), "none" |
| layout | string | no  | "auto" (default: facecam split / face crop / blurred fit), "fit", "fill", "split" |

Responses:

* **202** `{ "job_id": "8b62d6c49102", "status": "queued", "queue_position": 1, "status_url": "https://.../jobs/8b62d6c49102", "remaining_today": 4, "poll_every_seconds": 3 }`
* **422**: validation error (FastAPI format, `detail[]`). Show "Please type a longer request".
* **429** `{ "error": "daily_limit" | "server_daily_limit", "message": "...", "remaining_today": 0 }`: show `message` and offer the in-browser clipper / desktop app.
* **503** `{ "error": "queue_full", "message": "..." }`: retry later.

## GET /jobs/{job_id}

Poll every 3 s while `status` is `queued` or `running`.

```jsonc
{
  "job_id": "8b62d6c49102",
  "status": "queued | running | done | blocked | failed | cancelled | expired",
  "progress": 0,                 // 0-100, only goes up
  "message": "Downloading moment 1 of 2 (19:51–20:26), only that part",   // latest step, show this line
  "queue_position": null,        // 1 = next; null when running/finished
  "steps": [ { "at": "2026-12-14T23:46:11Z", "text": "Got it: 2 funny clips from MrBeast's latest video" }, ... ],
  "request": { "creator": "MrBeast", "platform": "any", "content": "video", "latest": true, "count": 2,
               "mood": "funny", "search_query": "MrBeast", "url": null, "parsed_by": "rules", ... },
  "video": { "url": "https://www.youtube.com/watch?v=6C-xmYnZ_Rc", "id": "6C-xmYnZ_Rc",
             "title": "Drive Around Earth In Lamborghini, Keep It!", "channel": "MrBeast",
             "platform": "youtube | twitch", "duration": 2979, "upload_date": "20261128",
             "thumbnail": "https://i.ytimg.com/...", "picked_because": "newest upload on MrBeast's YouTube channel" },
  "moments": [ { "start": 1191.5, "end": 1226.5, "why": "most-replayed peak at 19:59" } ],
  "clips": [ {
      "index": 1,
      "url": "https://.../clips/8b62d6c49102_1.mp4",          // 1080x1920 H.264/AAC mp4, < 20 MB
      "thumbnail_url": "https://.../clips/8b62d6c49102_1.jpg",
      "file": "8b62d6c49102_1.mp4", "thumbnail_file": "8b62d6c49102_1.jpg",
      "title": "MrBeast – 19:48", "hook": null,               // hook only when an LLM key is set
      "source_start": 1188.52, "source_end": 1226.89,
      "source_link": "https://www.youtube.com/watch?v=6C-xmYnZ_Rc&t=1188",   // credit the creator with this
      "duration": 38.37, "size_bytes": 17623592, "width": 1080, "height": 1920,
      "layout": "fit | fill | split", "layout_why": "no steady face (3/7 frames)",
      "why": "most-replayed peak at 19:59", "transcript": "Do they drive on the same side ...",
      "created_at": "...Z", "expires_at": "...Z"                // file is deleted after ~1 hour
  } ],
  "blocked": null,              // see below
  "error": null,                // { "code": "...", "message": "plain-language reason" } when failed
  "created_at": "...Z", "started_at": "...Z", "finished_at": "...Z"
}
```

Clips appear one by one in `clips` while the job is still `running`, so the UI can show each as soon as it's ready.
A job can end `done` with an `error` too (partial success, e.g. 2 of 3 clips).

`error.code` values: `not_found` (no matching video), `live` (stream still live), `too_long`,
`unavailable` (private/members-only/removed), `timeout`, `download_error`, `internal`, `no_clips`.
Failed, blocked and cancelled jobs don't use up the visitor's daily allowance.

### status = "blocked" (cloud download refused, hand off to the desktop app)

```json
"blocked": {
  "video_url": "https://www.youtube.com/watch?v=...", "title": "...", "channel": "...",
  "platform": "youtube", "duration": 2979, "thumbnail": "https://...",
  "reason": "YouTube asked this server to prove it is not a bot.",
  "reason_code": "bot_check | age_restricted | rate_limited | forbidden | format_blocked | geo_blocked",
  "handoff": {
    "version": 1, "action": "clip", "video_url": "https://www.youtube.com/watch?v=...",
    "prompt": "2 funny clips from MrBeast's newest video", "count": 2, "style": "bold", "layout": "auto",
    "moments": [ { "start": 1191.5, "end": 1226.5 } ],
    "deep_link": "clipfarmer://clip?v=1&url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3D...&count=2&style=bold&moments=1192-1226"
  }
}
```

Web UI for blocked: show the picked video (title + thumbnail) and the plain `reason`, then three buttons:
1. **Open in Clip Farmer desktop**: `location.href = blocked.handoff.deep_link` (browser asks "Open Clip Farmer?").
2. **Copy link**: copies `video_url` so they can paste it in the desktop app.
3. **Get the desktop app**: download page.
`moments` may be empty (when the block came before moments were found).

## DELETE /jobs/{job_id}

Cancels a queued/running job (only from the same IP that made it). `{ "ok": true }` or 404.

## GET /clips/{file}

Serves `<job>_<n>.mp4` (video/mp4, inline, supports range requests for `<video>` seeking) and `<job>_<n>.jpg`.
**410** once the file has been auto-deleted (~1 hour). The web app should offer "Download" right away and
can also hand the mp4 to the existing in-browser editor (fetch → Blob).

## Testing the blocked UI without a real block

Start the server with `CF_SIMULATE_BLOCK=1`: every download fails like a YouTube bot check, so the web app
gets a real `blocked` payload.
