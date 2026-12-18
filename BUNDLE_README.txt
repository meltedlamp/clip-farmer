Clip Farmer source bundle (prepared 16 Dec 2026, IST; repo layout updated for a complete clone)

This repository is meant to be cloned on any laptop or device. Secrets, OAuth tokens, personal emails, and local user data are not included.

Layout
  Repository root   Live website files (Cloudflare Pages project "clipfarmer"), including index.html, app.html, _worker.js, _routes.json, version.json, and vendor/kokoro/.
  desktop/          Desktop app source.
  installer/        Fast installer and updater source, including the 16 Dec desktop-shortcut fix in setup_fast.py.
  server/           Clip server source (type-to-clip relay backend), docs, tests, and scripts.

Included so a clone is complete
  download/parts/          Split installer zips for Linux, Mac, and Windows (ClipFarmer-*.zip.part00 through part02).
  vendor/ffmpeg/           In-browser ffmpeg runtime (ffmpeg-core.js and the wasm parts).
  vendor/onnx/             ONNX Runtime Web files (mjs and wasm).
  desktop/tests/samples/   Five desktop test fixtures: chatting_s6.mp4, gaming_s1.mp4, gaming_s3.mp4, gaming_s4.mp4, kai_single.mp4.
  desktop/.env.example     Blank template listing which API keys the desktop app reads. No values are filled in.

Set up locally on each new laptop or device
  .env                     Copy desktop/.env.example to desktop/.env. The server can also create server/windows/.env via setup-secret.ps1. Do not commit either file.
  API keys                 Fill only the providers you use (Gemini, Groq, OpenRouter, SambaNova, Cloudflare, Cerebras, GitHub, Mistral, and any others named in the example). Keys stay in .env.
  OAuth tokens             YouTube and Google sign-in files stay on the machine: client_secret*.json, token_youtube*.json, .session.json, .cf_install_secret, and channels.json.
  auth-config.js           Supabase values. The committed file is an empty placeholder:
                           window.CLIPFARMER_CONFIG = { supabaseUrl: "", supabaseAnonKey: "" };
                           Put the project URL and anon key in on the machine that should talk to Supabase.
  Support email            privacy.html and terms.html no longer contain a personal address. Add the address you want published before deploying the site.
  users/ and data/         Per-user profiles, history, and local app data. Create these by using the app; they are gitignored.
  server/samples/          Generated test clips, about 112 MB (mrbeast-heatmap, kaicenat-twitch, zoo-link, blocked-simulated). server/samples/README.md describes them; the media files are not in git.
  Ollama GGUF models       Local models, about 6.2 GB. Install Ollama on the machine and pull the models there. They are not in this repo.

Also left out
  .venv/, logs/, __pycache__/, *.pyc, and *.bak* backups.

Notes
  desktop/knowledge/streamers.json has streamer contact emails removed, including obfuscated forms such as "[@]" and truncated "@gm" fragments.
  installer/version.json matches the live site version.json (2.1). Its sha256 values match the published zips in download/parts/. Those zips do not yet contain the shortcut fix in installer/setup_fast.py.
