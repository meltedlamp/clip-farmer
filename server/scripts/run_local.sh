#!/usr/bin/env bash
# Run without Docker: ./scripts/run_local.sh   (needs python3.11+, ffmpeg)
set -e
cd "$(dirname "$0")/.."
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
exec uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-7860}" --proxy-headers --forwarded-allow-ips='*'
