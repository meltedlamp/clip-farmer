#!/bin/sh
cd "$(dirname "$0")" || exit 1
export OLLAMA_CONTEXT_LENGTH="${OLLAMA_CONTEXT_LENGTH:-8192}"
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
"$PY" setup_clipfarmer.py "$@"
echo
echo "Finished."
