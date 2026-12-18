#!/bin/sh
cd "$(dirname "$0")" || exit 1
PY=""
for c in python3.12 python3 python; do
  if command -v "$c" >/dev/null 2>&1; then
    PY="$c"
    break
  fi
done
if [ -z "$PY" ]; then
  echo "Install Python 3.12 first."
  echo "Mac: brew install python@3.12"
  echo "Linux: sudo apt install python3 python3-pip    or    sudo dnf install python3 python3-pip"
  exit 1
fi
"$PY" setup_v2.py "$@"
echo
echo "Finished."
