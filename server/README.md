---
title: Clip Farmer Server
emoji: 🎬
colorFrom: purple
colorTo: pink
sdk: docker
app_port: 7860
pinned: false
---

# Clip Farmer server (type-to-clip)

Someone types a request on the Clip Farmer web app, for example *"funniest moments from Kai Cenat's latest stream"*
or *"3 clips from MrBeast's newest video"*. This server:

1. **Reads the request**: who, which video (latest stream / newest upload / search / pasted link), how many clips, what mood.
   It uses built-in rules, plus a free LLM if a key is set (Groq / Cerebras / Gemini / OpenRouter / Hugging Face).
2. **Finds the video** with yt-dlp: Twitch past broadcasts, a YouTube channel's newest upload or stream, or YouTube search.
   Every job says which video it picked and why.
3. **Finds the best moments without downloading the whole thing**, using the first of these that's available:
   YouTube's "most replayed" heatmap, then YouTube captions, then the full audio track (videos up to 20 min),
   then 4-8 short audio samples of a long VOD. Scoring uses words and reactions, loudness, and optionally the LLM.
4. **Downloads only those parts** (yt-dlp `--download-sections` for YouTube; only the needed HLS segments for Twitch).
5. **Edits Shorts**: 1080x1920, 30 fps, H.264/AAC, **under 20 MB**, word-by-word captions (faster-whisper on CPU), and
   automatic layout: facecam split if there's an obvious corner facecam, a face crop for one big face,
   otherwise a sharp video over a blurred background. **No watermark by default, no music added.**
6. **Serves the clips** for about 1 hour, then deletes them.

If YouTube or Twitch blocks the server (bot check, 403, 429, age gate...), the job ends as `blocked` with a
**handoff** so the web app can say *"Open in your Clip Farmer desktop app"* (see HANDOFF.md).

* API contract for the web app: **API.md**
* Desktop handoff design: **HANDOFF.md**
* Limits: all in `app/config.py` (most are env-overridable, see below)

---

## ⚠️ Hosting reality check (December 2026)

As of the Hugging Face docs read on 15 Dec 2026: *"Gradio and Docker Spaces run on compute and require a paid plan to create:
PRO for personal accounts."* The CPU Basic hardware (2 vCPU, 16 GB RAM, 50 GB temporary disk) has no hourly cost, but
**creating a Docker Space now needs HF PRO (about $9/month, so a card)**. Free accounts can only make static Spaces
or up to 2 Gradio ZeroGPU Spaces (account at least 30 days old). This server doesn't fit those.

So the choices are:

| Option | Cost | Card? | Notes |
|---|---|---|---|
| **A. Hugging Face Docker Space** (this README) | PRO ~$9/mo | yes (parent) | 2 vCPU / 16 GB, easy git push deploys, sleeps when idle. Datacenter IP, so YouTube may block downloads. |
| **B. Run it on your own PC + Cloudflare Tunnel** | free | no | Uses your home internet IP, so YouTube blocks it **much less**. The PC has to be on. Section below. |
| C. Render free web service | free | no (at time of writing) | Only 512 MB RAM and a small CPU share, and it spins down after 15 min. Probably too small for whisper + 1080p encoding. Not recommended. |

The same Docker image runs on any of them (it reads `PORT`; it defaults to 7860).

---

## A. Deploy to a Hugging Face Space (a parent does the account steps)

**1. Account (parent):** go to https://huggingface.co/join, sign up with the parent's email, verify it, then
Settings → Billing → subscribe to **PRO** (needed to create Docker Spaces, see above).
Optional: Settings → Access Tokens → **New token**, type **Write** (used for git push). Keep it private and
don't paste it into chats or into the web app.

**2. Create the Space:** https://huggingface.co/new-space
* Owner: the account. Space name: `clipfarmer-server`
* SDK: **Docker** → "Blank". Hardware: **CPU basic** (free).
* Visibility: **Public** (the web app has to reach it; there are no secrets in the code).

**3. Push the code** (from a computer with git):

```bash
git clone https://huggingface.co/spaces/<owner>/clipfarmer-server
cd clipfarmer-server
# copy in everything from this folder EXCEPT .venv/, logs/, samples/
cp -r /path/to/clipfarmer-server/{app,Dockerfile,requirements.txt,README.md,API.md,HANDOFF.md,.dockerignore,.gitignore,scripts,tests} .
git add . && git commit -m "Clip Farmer server" && git push
# username = the HF username, password = the Write token from step 1
```
The Space builds automatically (about 5-10 min the first time; it downloads the whisper model into the image).
The fonts in `app/fonts` (Anton, Montserrat, both SIL Open Font License) are small .ttf files; if git
complains about binaries, run `git lfs install && git lfs track "*.ttf"` before adding.

**4. Optional secrets** (Space → Settings → Variables and secrets → *New secret*). Everything works without them:

| Secret | What it does |
|---|---|
| `GROQ_API_KEY` / `CEREBRAS_API_KEY` / `GEMINI_API_KEY` / `OPENROUTER_API_KEY` / `HF_TOKEN` | Smarter request reading, better moment picks and a short on-screen hook title. The first one that works is used. |
| `YOUTUBE_API_KEY` | YouTube Data API search instead of yt-dlp search (more reliable ranking). |

Optional **variables** (not secret): `CF_DAILY_JOBS_PER_IP` (5), `CF_DAILY_JOBS_TOTAL` (150), `CF_MAX_QUEUE` (8),
`CF_CLIP_TTL` (3600 s), `CF_JOB_TIMEOUT` (900 s), `CF_WHISPER_MODEL` (tiny; `base` is more accurate but slower),
`CF_ALLOWED_ORIGINS` (comma list), `CF_WATERMARK_TEXT` (empty = no watermark), `CF_SIMULATE_BLOCK` (1 = test the blocked UI).

**5. The URL:** `https://<owner>-clipfarmer-server.hf.space` (lowercase; dots and underscores become dashes).
Check `https://<owner>-clipfarmer-server.hf.space/health`. That base URL goes into the web app's one `CF_SERVER` constant.

**Free-tier behaviour:** CPU basic = 2 vCPU, 16 GB RAM, 50 GB disk that is **wiped on every restart** (clips are temporary anyway).
The Space **goes to sleep when nobody uses it** and takes about 30-60 s to wake on the next request, so the web app should call
`/health` early and show "Waking up the clip server…". Jobs and daily counters are in memory, so a restart resets them.
Spaces can only make outgoing connections on ports 80/443/8080, which is all this needs.

---

## B. Run on your own PC (free) and share it with Cloudflare Tunnel

```bash
# Windows: install Python 3.12 + ffmpeg (winget install Gyan.FFmpeg), or use Docker Desktop
./scripts/run_local.sh               # http://127.0.0.1:7860
# or: docker build -t clipfarmer-server . && docker run -p 7860:7860 clipfarmer-server
cloudflared tunnel --url http://127.0.0.1:7860   # prints a https://xxxx.trycloudflare.com address
```
A quick tunnel's address changes every time; a named tunnel on the existing Cloudflare account gives a fixed one.
Your home IP stays hidden behind Cloudflare. Downloads use your home internet, and the PC must stay on.

---

## Run and test locally

```bash
./scripts/run_local.sh
./scripts/try_prompt.sh "funniest moments from Kai Cenat's latest stream"
python tests/test_basic.py        # offline unit checks
CF_SIMULATE_BLOCK=1 ./scripts/run_local.sh   # every download "blocked", to test the fallback UI
```

## Limits built in (app/config.py)

1 job at a time · queue of 8 · 5 jobs per visitor IP per day (blocked/failed jobs don't count) · 150 jobs per day overall ·
1-5 clips per job · 15-58 s clips · source up to 12 h (only parts are downloaded) · at most 6 min of video downloaded per job ·
720p max source · 4-min timeout per download, 5 min per ffmpeg, 15 min per job · clips deleted after 1 h ·
CORS only for clipfarmer-epx.pages.dev (+ previews, localhost).

## Things to know (risks)

* **YouTube blocking:** YouTube often blocks downloads from datacenter IPs (Hugging Face, AWS...) with "Sign in to confirm
  you're not a bot". It didn't block the test box on 15 Dec 2026, but that can change any day. The `blocked` → desktop
  handoff exists for this. **Don't** add cookies from a personal Google account to get around it: it's against YouTube's
  rules and can get that account banned.
* **Terms of Service:** downloading from YouTube with yt-dlp isn't allowed by YouTube's ToS (Twitch is similar). Hugging Face
  can also take down Spaces that mass-download YouTube. Keep the limits low and keep it a personal or small tool.
* **Copyright:** clips come from other creators' videos. Each clip includes `source_link` with a timestamp, and the web app
  should show "Credit: <channel>" and tell users to only post clips they're allowed to (many streamers welcome clips,
  some don't). Clips are deleted after an hour and nothing is posted automatically.
* **Abuse:** per-IP limits can be dodged with VPNs, which is why there's a daily cap for the whole server. Prompts are only used
  as search text and are never run as commands.
