"""Clip Farmer v2 setup (run by setup.bat). Safe to run again; never touches tokens, .env values, or the phone uploader.

1. Python packages (requirements.txt)   2. ffmpeg (found, or installed with winget / the official build zip)
3. meme assets + fonts check             4. desktop shortcut "Clip Farmer" -> ClipFarmerApp.bat
5. quick self-test (imports, ffmpeg, dashboard files)"""
import importlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCAL = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
FFMPEG_DIRS = [LOCAL / "ffmpeg" / "bin"]
NEED = {"flask": "flask>=3", "waitress": "waitress", "yt_dlp": "yt-dlp", "numpy": "numpy", "cv2": "opencv-python-headless<5",
        "faster_whisper": "faster-whisper", "PIL": "pillow", "openai": "openai>=1.40", "dotenv": "python-dotenv>=1.0",
        "requests": "requests", "googleapiclient": "google-api-python-client", "google_auth_oauthlib": "google-auth-oauthlib",
        "google_auth_httplib2": "google-auth-httplib2"}


def say(s=""):
    print(s, flush=True)


def pip(*pkgs):
    say("   pip install " + " ".join(pkgs))
    return subprocess.call([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *pkgs])


def deps():
    say("[1/5] Python packages")
    for mod, pkg in NEED.items():
        try:
            importlib.import_module(mod)
        except Exception:
            pip(pkg)
    pip("-U", "yt-dlp")            # sites change often; a fresh yt-dlp avoids most download errors


def find_ffmpeg():
    if os.name == "nt":
        for d in FFMPEG_DIRS:
            if (d / "ffmpeg.exe").exists() and (d / "ffprobe.exe").exists():
                return d / "ffmpeg.exe"
    w = shutil.which("ffmpeg")
    return Path(w) if w else None


def ffmpeg():
    say("[2/5] ffmpeg")
    f = find_ffmpeg()
    if f:
        say(f"   found: {f}")
        return f
    if os.name != "nt":
        if sys.platform == "darwin" and shutil.which("brew"):
            say("   installing with Homebrew (ffmpeg)...")
            subprocess.call(["brew", "install", "ffmpeg"])
            f = find_ffmpeg()
        if f:
            say(f"   ffmpeg: {f}")
            return f
        if sys.platform == "darwin":
            say("   [!] ffmpeg not found. Install it with: brew install ffmpeg")
        else:
            say("   [!] ffmpeg not found. Install it, then run setup again.")
            say("   Debian/Ubuntu: sudo apt install ffmpeg")
            say("   Fedora: sudo dnf install ffmpeg")
        return None
    if os.name == "nt" and shutil.which("winget"):
        say("   installing with winget (Gyan.FFmpeg)...")
        subprocess.call(["winget", "install", "-e", "--id", "Gyan.FFmpeg", "--silent", "--accept-source-agreements",
                         "--accept-package-agreements"])
        f = find_ffmpeg()
        if not f:
            for p in (LOCAL / "Microsoft" / "WinGet" / "Packages").glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"):
                f = p
                break
    if not f and os.name == "nt":
        say("   downloading the official ffmpeg build (gyan.dev, ~100 MB)...")
        z = Path(os.environ.get("TEMP", str(HERE))) / "ffmpeg-release-essentials.zip"
        subprocess.call(["curl.exe", "-L", "-o", str(z), "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"])
        if z.exists():
            dst = LOCAL / "ffmpeg"
            with zipfile.ZipFile(z) as zf:
                for n in zf.namelist():
                    if "/bin/" in n and n.endswith((".exe",)):
                        (dst / "bin").mkdir(parents=True, exist_ok=True)
                        (dst / "bin" / Path(n).name).write_bytes(zf.read(n))
            z.unlink(missing_ok=True)
            f = find_ffmpeg()
    say(f"   ffmpeg: {f}" if f else "   [!] ffmpeg not found. Install it from https://www.gyan.dev/ffmpeg/builds/ and run setup again.")
    return f


def assets():
    say("[3/5] Meme library + fonts")
    mj = HERE / "assets" / "memes" / "memes.json"
    if not mj.exists():
        say("   building the meme library (self-made assets)...")
        subprocess.call([sys.executable, str(HERE / "make_assets.py")])
    (HERE / "assets" / "memes" / "user").mkdir(parents=True, exist_ok=True)
    fonts = list((HERE / "assets" / "fonts").glob("*.ttf"))
    say(f"   memes.json: {'ok' if mj.exists() else 'MISSING'}  fonts: {len(fonts)}")


def shortcut():
    say("[4/5] Desktop shortcut")
    if sys.platform == "darwin":
        desk = Path.home() / "Desktop" / "Clip Farmer.command"
        desk.write_text(f'#!/bin/sh\ncd "{HERE}" || exit 1\nexec ./ClipFarmerApp.sh\n', encoding="utf-8", newline="\n")
        desk.chmod(0o755)
        say("   created: " + str(desk))
        return
    if sys.platform.startswith("linux"):
        desk = None
        if shutil.which("xdg-user-dir"):
            try:
                d = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True).stdout.strip()
                if d:
                    desk = Path(d)
            except Exception:
                desk = None
        if desk is None:
            desk = Path.home() / "Desktop"
        if desk == Path.home():          # no desktop folder configured: don't drop the icon in the home folder
            desk = Path.home() / "Desktop"
        desk.mkdir(parents=True, exist_ok=True)
        target = desk / "clip-farmer.desktop"
        launch = HERE / "ClipFarmerApp.sh"

        def de_quote(p):
            # Desktop Entry spec: the Exec argument is double-quoted; ", `, $ and \ are backslash-escaped.
            s = str(p)
            for ch in ("\\", '"', "`", "$"):
                s = s.replace(ch, "\\" + ch)
            return '"' + s.replace("\\", "\\\\").replace("%", "%%") + '"'
        icon_line = ""
        ico = HERE / "web" / "logo.svg"
        if ico.exists():
            icon_line = f"Icon={ico}\n"
        target.write_text(
            "[Desktop Entry]\nType=Application\nName=Clip Farmer\n"
            f"Exec={de_quote(launch)}\n{icon_line}Path={HERE}\nTerminal=true\n",
            encoding="utf-8", newline="\n")
        target.chmod(0o755)
        say("   created: " + str(target))
        return
    if os.name != "nt":
        say("   (no desktop shortcut on this system)")
        return
    target = HERE / "ClipFarmerApp.bat"
    ico = HERE / "web" / "clipfarmer.ico"
    ps = ("$s=(New-Object -ComObject WScript.Shell);$d=[Environment]::GetFolderPath('Desktop');"
          f"$l=$s.CreateShortcut((Join-Path $d 'Clip Farmer.lnk'));$l.TargetPath='{target}';$l.WorkingDirectory='{HERE}';"
          f"$l.IconLocation='{ico},0';$l.WindowStyle=7;$l.Description='Clip Farmer - make Shorts from streams';$l.Save();"
          "Write-Output (Join-Path $d 'Clip Farmer.lnk')")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], capture_output=True, text=True)
    say("   created: " + (r.stdout.strip() or "?") if r.returncode == 0 else "   [!] could not create the shortcut: " + r.stderr[:200])


def selftest(ff):
    say("[5/5] Self-test")
    ok = True
    sys.path.insert(0, str(HERE))
    for m in ("flask", "waitress", "numpy", "cv2", "faster_whisper", "PIL", "yt_dlp"):
        try:
            importlib.import_module(m)
        except Exception as ex:
            ok = False
            say(f"   [!] {m}: {ex}")
    try:
        import cv2
        if not hasattr(cv2, "CascadeClassifier"):
            ok = False
            say("   [!] opencv has no face detector: run  pip install \"opencv-python-headless<5\"")
    except Exception:
        pass
    for f in ("web/index.html", "web/app.js", "web/app.css", "skills/EDITING_PLAYBOOK.md", "knowledge/streamers.json"):
        if not (HERE / f).exists():
            ok = False
            say(f"   [!] missing {f}")
    if ff:
        os.environ["CLIPFARMER_FFMPEG"] = str(ff)
    say("   all good" if ok and ff else "   some checks failed (see above)")
    if os.name == "nt":
        ollama = LOCAL / "Programs" / "Ollama" / "ollama.exe"
        missing = not ollama.exists()
        tip = "setup_clipfarmer.bat"
    else:
        missing = shutil.which("ollama") is None
        tip = "./setup_clipfarmer.sh"
    if missing:
        say(f"   tip: for the free local AI chat, run {tip} once (installs Ollama + models).")


def main():
    say("=== Clip Farmer v2 setup ===")
    deps()
    ff = ffmpeg()
    assets()
    shortcut()
    selftest(ff)
    if os.name == "nt":
        say("\nStart it with the 'Clip Farmer' icon on your desktop (or ClipFarmerApp.bat).")
    else:
        say("\nStart it with the Clip Farmer icon on your desktop, or run ./ClipFarmerApp.sh")


if __name__ == "__main__":
    main()
