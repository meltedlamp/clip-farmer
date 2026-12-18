# Clip Farmer server on a Windows PC (free) + website relay

Installed at C:\Users\Admin\gamehok\clipfarmer-server (own .venv, Python 3.12, portable bin\ffmpeg.exe, bin\ffprobe.exe and bin\cloudflared.exe).

How it fits together:

    browser -> https://<site>/api/clipserver/*  (Pages _worker.js relay, same origin)
            -> current https://<random>.trycloudflare.com   (address kept in KV "CLIPSERVER_KV", key "target")
            -> cloudflared on the PC -> uvicorn on 127.0.0.1:7860 (only reachable on this PC)

- supervisor.ps1 starts the server and a quick tunnel hidden, waits until the tunnel answers, then registers
  {url, token} with POST <relay>/_register (Authorization: Bearer <secret from .env>). It re-registers every 10 min
  (the KV entry expires after 30 min), restarts the server if it exits or stops answering, and restarts the tunnel
  if it dies or can't be reached (new address, registered again). On stop it unregisters, so the site shows "offline" right away.
- The relay stores only the SHA-256 of the secret (Pages secret RELAY_SECRET_SHA256). The secret itself is only in .env on the PC.
- Each tunnel start makes a new random relay token (data\relay_token). The relay sends it as X-Relay-Token, and the server
  (CF_REQUIRE_RELAY=1) refuses everything except /health without it, so nobody can use the tunnel address directly.
- The relay only forwards /health, POST /jobs, GET|DELETE /jobs/<id> and GET /clips/<file>. POST bodies are limited to 4 KB and
  cleaned, POSTs from other websites are refused, files over 25 MB are refused, and it answers {"error":"server_offline"} (503)
  when the PC or tunnel is down.

Files: start.bat, stop.bat (stays stopped until start.bat, even after a reboot), status.bat, uninstall.bat,
install-autostart.ps1 (per-user Scheduled Task "ClipFarmerServer": at logon + every 10 min, no admin; falls back to a Startup shortcut),
launcher.vbs (starts supervisor.ps1 with no window), setup-secret.ps1 (makes .env and prints only the hash), logs\ (supervisor/server/tunnel logs).

Moving hosts later: run the same server anywhere and either register its https address (add its suffix to RELAY_EXTRA_HOST_SUFFIXES,
e.g. ".hf.space") or change the relay. The web app keeps calling /api/clipserver.

Uninstall: uninstall.bat (stops it and removes autostart), then delete the folder. Cloudflare side: remove the KV binding/secret from the
Pages project settings and delete the KV namespace "clipfarmer-clipserver-relay".
