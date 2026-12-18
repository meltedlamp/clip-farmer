#!/bin/sh
# Clip Farmer fast setup for macOS and Linux. Needs no Python and no sudo.
# 1) get uv (a small, fast installer) into .cf/   2) let uv make a private Python 3.12 in .venv/   3) run setup_fast.py
cd "$(dirname "$0")" || exit 1
APP=$(pwd)
CF="$APP/.cf"
mkdir -p "$CF"
echo "=== Clip Farmer setup (fast) ==="

dl() {  # dl URL FILE
  if command -v curl >/dev/null 2>&1; then curl -fL --retry 3 -sS -o "$2" "$1"
  elif command -v wget >/dev/null 2>&1; then wget -q -O "$2" "$1"
  else return 1; fi
}
sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1
  else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

if [ ! -x "$CF/uv" ]; then
  case "$(uname -s)-$(uname -m)" in
    Darwin-arm64)            T=aarch64-apple-darwin ;;
    Darwin-x86_64)           T=x86_64-apple-darwin ;;
    Linux-x86_64)            T=x86_64-unknown-linux-gnu ;;
    Linux-aarch64|Linux-arm64) T=aarch64-unknown-linux-gnu ;;
    *) T="" ;;
  esac
  if [ "$(uname -s)" = "Linux" ] && command -v ldd >/dev/null 2>&1 && ldd --version 2>&1 | grep -qi musl; then
    T=$(echo "$T" | sed 's/-gnu$/-musl/')
  fi
  if [ -n "$T" ]; then
    echo "[prep] Getting the fast installer (uv, about 20 MB)..."
    URL="https://github.com/astral-sh/uv/releases/latest/download/uv-$T.tar.gz"
    if dl "$URL" "$CF/uv.tgz" && dl "$URL.sha256" "$CF/uv.tgz.sha256"; then
      WANT=$(cut -d' ' -f1 "$CF/uv.tgz.sha256" | head -1)
      if [ "$WANT" = "$(sha256_of "$CF/uv.tgz")" ]; then
        rm -rf "$CF/uv_tmp"; mkdir -p "$CF/uv_tmp"
        tar -xzf "$CF/uv.tgz" -C "$CF/uv_tmp" && cp "$(find "$CF/uv_tmp" -name uv -type f | head -1)" "$CF/uv" && chmod +x "$CF/uv"
        rm -rf "$CF/uv_tmp"
      else
        echo "      the download did not match its checksum; using plain Python instead if it is installed."
      fi
    else
      echo "      could not download uv; using plain Python instead if it is installed."
    fi
    rm -f "$CF/uv.tgz" "$CF/uv.tgz.sha256"
  fi
fi

PY="$APP/.venv/bin/python"
if ! "$PY" -c 'import sys' >/dev/null 2>&1; then
  echo "[prep] Setting up a private Python 3.12 inside this folder (nothing is installed system-wide)..."
  export UV_HTTP_TIMEOUT=120
  OK=1
  if [ -x "$CF/uv" ]; then "$CF/uv" venv --seed --python 3.12 --allow-existing "$APP/.venv" && OK=0; fi
  if [ $OK -ne 0 ]; then
    for c in python3.12 python3.11 python3.13 python3; do
      if command -v "$c" >/dev/null 2>&1 && "$c" -m venv "$APP/.venv" >/dev/null 2>&1; then OK=0; break; fi
    done
  fi
  if [ ! -x "$PY" ]; then
    echo
    echo "[!] Could not set up Python automatically. Check your internet connection and run ./setup.sh again."
    echo "    Or install Python 3.12 (Mac: brew install python@3.12  |  Debian/Ubuntu: sudo apt install python3 python3-venv) and run it again."
    exit 1
  fi
fi
[ -x "$CF/uv" ] && export CF_UV="$CF/uv"
"$PY" "$APP/setup_fast.py" "$@"
