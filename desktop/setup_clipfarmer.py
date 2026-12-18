"""Clip Farmer setup: Python packages, Ollama (local free AI) and the Qwen models. Safe to run again."""
import importlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCAL = os.environ.get("LOCALAPPDATA", "")
OLLAMA_EXE_CANDS = [Path(LOCAL) / "Programs" / "Ollama" / "ollama.exe", Path(r"C:\Program Files\Ollama\ollama.exe")]
MIN_FREE_AFTER_GB = 8.0
SIZES = {"qwen2.5:7b": 4.7, "qwen2.5:3b": 1.9}


def say(s=""):
    print(s, flush=True)


def pip(*pkgs):
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *pkgs]
    say("   pip install " + " ".join(pkgs))
    return subprocess.call(cmd)


def deps():
    say("[1/4] Python packages")
    pip("openai>=1.40", "python-dotenv>=1.0")
    # only add what the clipper needs if it is missing; never change a working install
    need = {"yt_dlp": "yt-dlp", "numpy": "numpy", "cv2": "opencv-python-headless<5", "faster_whisper": "faster-whisper",
            "googleapiclient": "google-api-python-client", "google_auth_oauthlib": "google-auth-oauthlib",
            "google_auth_httplib2": "google-auth-httplib2"}
    for mod, pkg in need.items():
        try:
            importlib.import_module(mod)
        except Exception:
            pip(pkg)
    env = HERE / ".env"
    if not env.exists():
        shutil.copy(HERE / ".env.example", env)
        say("   made an empty .env (a parent can add free keys later; Ollama needs none)")


def ollama_exe():
    w = shutil.which("ollama")
    if w:
        return w
    for c in OLLAMA_EXE_CANDS:
        if c.exists():
            return str(c)
    return None


def ollama_running():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as r:
            return json.loads(r.read().decode())
    except Exception:
        return None


def install_ollama():
    say("[2/4] Ollama (runs free AI models on this PC)")
    exe = ollama_exe()
    if exe:
        say("   already installed: " + exe)
        return exe
    if os.name != "nt":
        if sys.platform == "darwin" and shutil.which("brew"):
            say("   installing with Homebrew (ollama)...")
            subprocess.call(["brew", "install", "ollama"])
            exe = ollama_exe()
        elif sys.platform.startswith("linux") and shutil.which("curl"):
            say("   installing Ollama from https://ollama.com/install.sh")
            subprocess.call(["sh", "-c", "curl -fsSL https://ollama.com/install.sh | sh"])
            exe = ollama_exe()
        if exe:
            say("   installed: " + exe)
            return exe
        say("   install Ollama from https://ollama.com/download and run this again")
        return None
    if shutil.which("winget"):
        say("   installing with winget (Ollama.Ollama)...")
        subprocess.call(["winget", "install", "-e", "--id", "Ollama.Ollama", "--silent",
                         "--accept-source-agreements", "--accept-package-agreements"])
        exe = ollama_exe()
    if not exe:
        say("   winget did not work, downloading the official installer from ollama.com ...")
        setup = Path(os.environ.get("TEMP", str(HERE))) / "OllamaSetup.exe"
        subprocess.call(["curl.exe", "-L", "-o", str(setup), "https://ollama.com/download/OllamaSetup.exe"])
        if setup.exists():
            subprocess.call([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
        exe = ollama_exe()
    say("   installed: " + exe if exe else "   [!] Ollama install failed. Get it from https://ollama.com/download")
    return exe


def start_ollama(exe):
    if ollama_running() is not None:
        return True
    env = dict(os.environ, OLLAMA_CONTEXT_LENGTH=os.environ.get("OLLAMA_CONTEXT_LENGTH", "8192"))
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    subprocess.Popen([exe, "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs)
    for _ in range(30):
        time.sleep(1)
        if ollama_running() is not None:
            return True
    return False


def free_gb():
    home = Path(os.environ.get("OLLAMA_MODELS") or Path.home())
    return shutil.disk_usage(str(home.anchor or home)).free / 1024 ** 3


def pull_models(exe):
    say("[3/4] Local AI models (Qwen 2.5)")
    if os.name == "nt":
        subprocess.call(["setx", "OLLAMA_CONTEXT_LENGTH", "8192"], stdout=subprocess.DEVNULL)
    if not start_ollama(exe):
        say("   [!] Ollama did not start. Open the Ollama app, then run this setup again.")
        return []
    have = [m["name"] for m in (ollama_running() or {}).get("models", [])]
    want = [m for m in ("qwen2.5:7b", "qwen2.5:3b") if m not in have]
    free = free_gb()
    need_all = sum(SIZES[m] for m in want)
    say(f"   free disk: {free:.1f} GB; to download: {need_all:.1f} GB")
    if "qwen2.5:7b" in want and free - need_all < MIN_FREE_AFTER_GB:
        want.remove("qwen2.5:7b")
        say(f"   not enough space for the 7b model (would leave under {MIN_FREE_AFTER_GB:.0f} GB), getting only 3b")
    if "qwen2.5:3b" in want and free - SIZES["qwen2.5:3b"] < MIN_FREE_AFTER_GB - 3:
        say("   [!] disk is very full; free some space first")
        return have
    for m in want:
        say(f"   ollama pull {m}  (about {SIZES[m]} GB, this can take a while)")
        subprocess.call([exe, "pull", m])
    return [m["name"] for m in (ollama_running() or {}).get("models", [])]


def main():
    say("=== Clip Farmer setup ===")
    deps()
    exe = install_ollama()
    models = pull_models(exe) if exe else []
    say("[4/4] Check")
    say("   models on this PC: " + (", ".join(models) or "none"))
    say(f"   free disk now: {free_gb():.1f} GB")
    subprocess.call([sys.executable, str(HERE / "clipfarmer.py"), "--providers"])
    say("Done. Start it with:  clipfarmer.bat")


if __name__ == "__main__":
    main()
