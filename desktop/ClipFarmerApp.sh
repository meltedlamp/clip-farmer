#!/bin/sh
cd "$(dirname "$0")" || exit 1
export OLLAMA_CONTEXT_LENGTH="${OLLAMA_CONTEXT_LENGTH:-8192}"
export PYTHONIOENCODING=utf-8
PY=""
for c in python3.12 python3 python; do
  if command -v "$c" >/dev/null 2>&1; then
    PY="$c"
    break
  fi
done
if [ -z "$PY" ]; then
  echo "Install Python 3.12, then run ./setup.sh"
  exit 1
fi
# Is this local URL answering? Uses curl, then wget, then Python, so it also works without curl.
url_up() {
  if command -v curl >/dev/null 2>&1; then
    curl -fsS -o /dev/null "$1" 2>/dev/null
  elif command -v wget >/dev/null 2>&1; then
    wget -q -O /dev/null "$1" 2>/dev/null
  else
    "$PY" -c 'import sys, urllib.request
try:
    urllib.request.urlopen(sys.argv[1], timeout=3)
except Exception:
    sys.exit(1)
' "$1" 2>/dev/null
  fi
}
if url_up "http://127.0.0.1:8765/"; then
  if command -v open >/dev/null 2>&1; then open "http://127.0.0.1:8765/"
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open "http://127.0.0.1:8765/"
  fi
  exit 0
fi
if ! url_up "http://127.0.0.1:11434/api/tags"; then
  if command -v ollama >/dev/null 2>&1; then
    ollama serve >/dev/null 2>&1 &
  fi
fi
exec "$PY" webapp.py
