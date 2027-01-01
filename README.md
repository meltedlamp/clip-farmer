# Clip Farmer

Clip Farmer is a free tool that turns long streams and videos into 9:16 Shorts, Reels, and TikToks.

Live site: [https://clipfarmer-epx.pages.dev](https://clipfarmer-epx.pages.dev)  
App: [https://clipfarmer-epx.pages.dev/app](https://clipfarmer-epx.pages.dev/app)

![Clip Farmer landing preview](og-image.png)

The product is a chat-style editor. You paste a YouTube or Twitch link, drop a local video, or type an idea. Clip Farmer finds moments, crops them to vertical, adds captions, and lets you review the result before anything is posted. In the browser editor, a file you attach stays on your device.

The original Clip Farmer look uses purple and pink accents. Those colors still show up in the type-to-clip module, generate-mode styles, and project notes. The current site chrome is a light desk with a single orange action color.

## Screenshots

| New chat | Finished clips |
| --- | --- |
| ![Clip Farmer new chat](screens/02_newchat_light.webp) | ![Clip Farmer clip cards](screens/03b_chat_clipcards_light.webp) |

| Clip queue | Phone layout |
| --- | --- |
| ![Clip Farmer queue](screens/04_queue_light.webp) | ![Clip Farmer mobile queue](screens/09_mobile_queue_light.webp) |

More desktop-app screens are in [`screens/`](screens/).

## Features

- Loud-moment detection from audio spikes, scene changes, captions, and YouTube most-replayed data when it is available
- Clip scoring for hook, pacing, and usefulness, plus optional 1–10 AI ratings
- Fit, Fill, and Split layouts for blurred edges, face crop, or gameplay-plus-facecam
- Caption presets, including Clean, Hype, Hormozi, and Neon
- Trim editor for start, end, caption text, hook, and layout, then a free re-export
- ZIP export of finished clips
- Chat assistant with self-learning memory: rejects, title edits, and trims become lessons after they repeat
- AI Generate-a-clip mode with free image and video models, plus public reference lookup when a prompt names characters or a style
- PC clip server for type-to-clip jobs, with a GitHub Actions cloud fallback when that PC is offline

Browser clipping runs on-device with ffmpeg and Whisper. Chat, ratings, and generate-mode planning use Clip Farmer's own `/api/ai` route. Optional bring-your-own keys stay in the browser.

## Architecture

```
Browser / phone
    |  static site + /app
    v
Cloudflare Pages  ----  Pages Functions worker (_worker.js)
    |                         |-- Workers AI  (chat, swarm, ratings, generate)
    |                         |-- KV          (clip-server relay target, fallback jobs)
    |                         |-- Supabase    (auth, credits, chat logs, admin errors)
    |
    +-- PC clip server  <---- Cloudflare Tunnel / relay
    |
    +-- GitHub Actions clip-job.yml   (workflow_dispatch fallback)
```

- **Cloudflare Pages** hosts the public site and the browser app.
- **Pages Functions** (`_worker.js`) serve `/api/*`, bundle the swarm planner, and relay clip-server jobs.
- **KV** stores the current PC tunnel address and GitHub Actions fallback job records.
- **Workers AI** is the default model backend. Claude, ChatGPT, Gemini, Perplexity, and Grok keys are optional and never stored on the server.
- **Supabase** handles optional accounts. The committed `auth-config.js` is an empty placeholder; the live site fills the public URL and anon key at deploy time.
- **Desktop / PC clip server** does heavier download-and-edit work on a home machine.
- **GitHub Actions** runs `clip-job.yml` when the PC server is offline. The Pages worker starts that workflow through the GitHub API with `workflow_dispatch`.

## Tech stack

- Frontend: HTML, CSS, JavaScript, WebAssembly (ffmpeg, ONNX Runtime, Whisper, Kokoro TTS)
- Edge: Cloudflare Pages, Pages Functions, KV, Workers AI
- Auth and data: Supabase
- Desktop and server: Python, faster-whisper, ffmpeg, yt-dlp
- Cloud fallback: GitHub Actions
- Tests: Node's built-in test runner (`npm test`)

## Repository layout

| Path | What it is |
| --- | --- |
| `/` | Live website and browser app |
| `desktop/` | Desktop app source |
| `installer/` | Fast installer and updater |
| `server/` | Type-to-clip server, relay notes, and PC setup |
| `supabase/migrations/` | Chat-log and error-event schema |
| `download/parts/` | Split desktop installer zips |
| `.github/workflows/` | Pages deploy and clip-job fallback |

`BUNDLE_README.txt` lists what a clone includes and what still has to be set up on a new machine.

## Run locally

This repository is published for viewing. Running a private copy still needs the owner's services and keys.

1. Clone the repo and run the web tests:

```bash
npm test
```

2. Preview the static pages:

```bash
python3 -m http.server 8080
```

Open `http://127.0.0.1:8080`. Chat, generate mode, login, and type-to-clip need the Pages worker, Supabase config, and the other production bindings. A plain static server will not provide those.

3. Desktop app: follow `desktop/CLIPFARMER_README.txt` and `installer/`. Copy `desktop/.env.example` to `desktop/.env` only on a machine you control, and fill in keys you own.

4. PC clip server: see `server/README.md` and `server/PC-SETUP.md`.

Do not commit `.env` files, OAuth client secrets, YouTube tokens, cookies, or service-role keys.

## Author

Built by Aman Dogra / Melted.

- GitHub: [@meltedlamp](https://github.com/meltedlamp)
- X: [@melted_lam](https://x.com/melted_lam)
- Support: [meltedlamp1@gmail.com](mailto:meltedlamp1@gmail.com)

## License

Copyright (c) 2026-2027 Aman Dogra. All rights reserved.

This source is published for viewing and portfolio purposes only. No permission is granted to copy, modify, distribute, host, or use Clip Farmer, commercially or otherwise, without written permission. Contact [meltedlamp1@gmail.com](mailto:meltedlamp1@gmail.com).

Third-party fonts and vendored libraries keep their own licenses in `fonts/`, `desktop/assets/fonts/`, and `vendor/kokoro/NOTICE.txt`.
