"""Clip Farmer fast setup (cross-platform). Run by setup.bat / setup.sh through the private .venv - you never run it by hand.

What it does, in this order (safe to run again, a re-run only checks things and takes a few seconds):
  1. ffmpeg   - found on this computer, or a small static build is downloaded IN PARALLEL with step 2
  2. packages - one uv install of everything Clip Farmer needs (prebuilt wheels only, shared download cache)
  3. check    - meme library and fonts
  4. icon     - desktop shortcut
  5. self-test
Then the speech model (about 0.5 GB) starts downloading in the background so your first clip does not wait for it.

Options:  --no-shortcut  --no-prefetch  --force-ffmpeg  (also CF_NO_SHORTCUT=1, CF_NO_PREFETCH=1, CF_FORCE_FFMPEG=1)
It never touches .env, users/, data/, tokens, or anything outside this folder, except the desktop shortcut and uv's download cache.
"""
import hashlib
import importlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CF = HERE / ".cf"
IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
EXE = ".exe" if IS_WIN else ""
FF_DIR = CF / "ffmpeg" / "bin"
SEVENZR_URL = "https://github.com/ip7z/7zip/releases/download/26.06/7zr.exe"       # official 7-Zip console tool, pinned
SEVENZR_SHA256 = "e80db2dad715a6c5adabe292d31ed54e11f4e9b99ca349827b50573b175891bc"
T0 = time.time()
TIMINGS = {}
FLAGS = set(a for a in sys.argv[1:] if a.startswith("--"))


def flag(name):
    return ("--" + name) in FLAGS or os.environ.get("CF_" + name.upper().replace("-", "_")) == "1"


def say(s=""):
    print(s, flush=True)


def fmt(sec):
    sec = int(round(sec))
    return f"{sec // 60}m {sec % 60:02d}s" if sec >= 60 else f"{sec}s"


class Step:
    def __init__(self, n, total, title, hint=""):
        self.name = title
        say(f"\n[{n}/{total}] {title}" + (f"   ({hint})" if hint else ""))

    def __enter__(self):
        self.t = time.time()
        return self

    def __exit__(self, *a):
        TIMINGS[self.name] = round(time.time() - self.t, 1)
        say(f"      done in {fmt(TIMINGS[self.name])}   (total so far {fmt(time.time() - T0)})")


# ------------------------------------------------------------------ download helper
def download(url, dest, retries=3):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ClipFarmer-setup/2"})
            with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
                shutil.copyfileobj(r, f, 1024 * 256)
            return dest
        except Exception as ex:
            last = ex
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"download failed: {url}: {last}")


def digest(path, algo):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": "ClipFarmer-setup/2"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


# ------------------------------------------------------------------ ffmpeg
def run_quiet(cmd, timeout=20):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        return None


def ffmpeg_ok(ff):
    """Usable = has ffprobe next to it (or on PATH), the x264 encoder and the 'ass' caption filter."""
    ff = str(ff)
    p = Path(ff)
    probe = p.with_name("ffprobe" + p.suffix)
    if not probe.exists() and not shutil.which("ffprobe"):
        return False
    enc = run_quiet([ff, "-hide_banner", "-encoders"])
    fil = run_quiet([ff, "-hide_banner", "-filters"])
    if not enc or not fil or enc.returncode != 0:
        return False
    return "libx264" in enc.stdout and " ass " in fil.stdout


def find_ffmpeg():
    cands = [FF_DIR / ("ffmpeg" + EXE)]
    if os.environ.get("CLIPFARMER_FFMPEG"):
        cands.append(Path(os.environ["CLIPFARMER_FFMPEG"]))
    w = shutil.which("ffmpeg")
    if w:
        cands.append(Path(w))
    if IS_WIN and os.environ.get("LOCALAPPDATA"):
        cands.append(Path(os.environ["LOCALAPPDATA"]) / "ffmpeg" / "bin" / "ffmpeg.exe")
    for c in cands:
        if c.exists() and ffmpeg_ok(c):
            return c
    return None


def _extract_bins(members, opener, names):
    FF_DIR.mkdir(parents=True, exist_ok=True)
    got = set()
    for m in members:
        base = Path(m if isinstance(m, str) else m.name).name
        if base in names:
            data = opener(m)
            tmp = FF_DIR / (base + ".part")
            with open(tmp, "wb") as f:
                shutil.copyfileobj(data, f, 1024 * 256)
            os.replace(tmp, FF_DIR / base)
            if not IS_WIN:
                (FF_DIR / base).chmod(0o755)
            got.add(base)
    return got


def install_ffmpeg_static():
    """Download a static ffmpeg+ffprobe into .cf/ffmpeg/bin. Returns an error string or None."""
    tmp = CF / "dl"
    tmp.mkdir(parents=True, exist_ok=True)
    mach = platform.machine().lower()
    arm = mach in ("arm64", "aarch64")
    names = {"ffmpeg" + EXE, "ffprobe" + EXE}
    try:
        if IS_WIN:
            got = set()
            base_url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials"
            # 1st choice: the .7z (about 37 MB, a third of the .zip), unpacked with the official 7-Zip console tool 7zr.exe
            # (600 KB, pinned by checksum). Windows' own tar.exe cannot read this .7z. Anything going wrong falls back to the 119 MB .zip.
            try:
                z = download(base_url + ".7z", tmp / "ffmpeg-win.7z")
                if digest(z, "sha256") != fetch_text(base_url + ".7z.sha256").split()[0].lower():
                    raise RuntimeError("checksum")
                sz = download(SEVENZR_URL, tmp / "7zr.exe")
                if digest(sz, "sha256") != SEVENZR_SHA256:
                    raise RuntimeError("7zr checksum")
                ex = tmp / "ffx"
                shutil.rmtree(ex, ignore_errors=True)
                ex.mkdir(parents=True)
                r = run_quiet([str(sz), "x", "-y", "-bso0", "-bsp0", f"-o{ex}", str(z), "-r", "-i!ffmpeg.exe", "-i!ffprobe.exe"], timeout=600)
                if r is None or r.returncode != 0:
                    raise RuntimeError("7zr")
                got = _extract_bins([str(p) for p in ex.rglob("*.exe")], lambda p: open(p, "rb"), names)
                shutil.rmtree(ex, ignore_errors=True)
                z.unlink(missing_ok=True)
                sz.unlink(missing_ok=True)
            except Exception:
                got = set()
            if not names <= got:          # fallback: the full .zip (about 119 MB)
                z = download(base_url + ".zip", tmp / "ffmpeg-win.zip")
                if digest(z, "sha256") != fetch_text(base_url + ".zip.sha256").split()[0].lower():
                    return "ffmpeg download did not match its checksum"
                with zipfile.ZipFile(z) as zf:
                    got = _extract_bins(zf.namelist(), zf.open, names)
                z.unlink(missing_ok=True)
        elif IS_MAC:
            if arm:                                   # evermeet.cx builds are Intel; Apple Silicon runs them through Rosetta
                r = run_quiet(["arch", "-x86_64", "/usr/bin/true"])
                if r is None or r.returncode != 0:
                    return "mac-arm-no-rosetta"
            got = set()
            for tool in ("ffmpeg", "ffprobe"):
                z = download(f"https://evermeet.cx/{tool}/getrelease/zip", tmp / f"{tool}-mac.zip")
                with zipfile.ZipFile(z) as zf:
                    got |= _extract_bins(zf.namelist(), zf.open, {tool})
                z.unlink(missing_ok=True)
        else:
            if mach in ("x86_64", "amd64"):
                a = "amd64"
            elif arm:
                a = "arm64"
            else:
                return f"no static ffmpeg for {mach}"
            url = f"https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-{a}-static.tar.xz"
            z = download(url, tmp / "ffmpeg-linux.tar.xz")
            want = fetch_text(url + ".md5").split()[0].lower()
            if digest(z, "md5") != want:
                return "ffmpeg download did not match its checksum"
            with tarfile.open(z, "r:xz") as tf:
                got = _extract_bins(tf.getmembers(), tf.extractfile, names)
            z.unlink(missing_ok=True)
        if not names <= got:
            return "ffmpeg archive did not contain ffmpeg and ffprobe"
    except Exception as ex:
        return str(ex)
    return None


FF_RESULT = {}


def ffmpeg_worker():
    t = time.time()
    f = None if flag("force-ffmpeg") else find_ffmpeg()
    if f:
        FF_RESULT.update(path=f, how="already on this computer", secs=time.time() - t)
        return
    err = install_ffmpeg_static()
    if err == "mac-arm-no-rosetta" or (err and IS_MAC and shutil.which("brew")):
        if shutil.which("brew"):
            subprocess.call(["brew", "install", "ffmpeg"], stdout=subprocess.DEVNULL)
            f = find_ffmpeg()
            FF_RESULT.update(path=f, how="installed with Homebrew", secs=time.time() - t, err=None if f else err)
            return
    f = find_ffmpeg() if not err else None
    FF_RESULT.update(path=f, how="downloaded (small static build)", secs=time.time() - t, err=err if not f else None)


# ------------------------------------------------------------------ packages
def venv_python():
    return Path(sys.executable)


def uv_path():
    for c in (os.environ.get("CF_UV"), str(CF / ("uv" + EXE)), shutil.which("uv")):
        if c and Path(c).exists():
            return str(c)
    return None


def install_packages():
    req = HERE / "requirements.txt"
    uv = uv_path()
    py = str(venv_python())
    if uv:
        base = [uv, "pip", "install", "--python", py, "-r", str(req), "--upgrade-package", "yt-dlp"]
        cmds = [base + ["--only-binary", ":all:"], base]            # wheels only first (fast); compiling is the last resort
    else:
        base = [py, "-m", "pip", "install", "--disable-pip-version-check", "--prefer-binary", "-r", str(req), "-U", "yt-dlp"]
        cmds = [base]
    for i, cmd in enumerate(cmds):
        if i == 1:
            say("      no prebuilt package for this computer; building one from source (this can take a few minutes)...")
        if subprocess.call(cmd) == 0:
            return True
    return False


# ------------------------------------------------------------------ the rest
def assets():
    mj = HERE / "assets" / "memes" / "memes.json"
    if not mj.exists():
        say("      building the meme library (self-made assets)...")
        subprocess.call([sys.executable, str(HERE / "make_assets.py")])
    (HERE / "assets" / "memes" / "user").mkdir(parents=True, exist_ok=True)
    fonts = list((HERE / "assets" / "fonts").glob("*.ttf"))
    say(f"      memes.json: {'ok' if mj.exists() else 'MISSING'}   fonts: {len(fonts)}")


def shortcut():
    if flag("no-shortcut"):
        say("      (skipped)")
        return
    if IS_MAC:
        desk = Path.home() / "Desktop" / "Clip Farmer.command"
        desk.parent.mkdir(parents=True, exist_ok=True)
        if desk.exists():
            try:
                old = desk.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                old = ""
            if f'cd "{HERE}"' not in old:
                desk = desk.with_name(f"Clip Farmer ({HERE.name}).command")
                say("      a Clip Farmer icon for another folder is already on the desktop; leaving it and adding:")
        desk.write_text(f'#!/bin/sh\ncd "{HERE}" || exit 1\nexec ./ClipFarmerApp.sh\n', encoding="utf-8", newline="\n")
        desk.chmod(0o755)
        say("      created: " + str(desk))
        return
    if sys.platform.startswith("linux"):
        desk = None
        if shutil.which("xdg-user-dir"):
            r = run_quiet(["xdg-user-dir", "DESKTOP"])
            if r and r.stdout.strip():
                desk = Path(r.stdout.strip())
        if desk is None or desk == Path.home():
            desk = Path.home() / "Desktop"
        desk.mkdir(parents=True, exist_ok=True)
        target = desk / "clip-farmer.desktop"
        if target.exists():
            try:
                old = target.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                old = ""
            if f"Path={HERE}\n" not in old:
                target = desk / "clip-farmer-2.desktop"
                say("      a Clip Farmer icon for another folder is already on the desktop; leaving it and adding:")

        def q(p):
            s = str(p)
            for ch in ("\\", '"', "`", "$"):
                s = s.replace(ch, "\\" + ch)
            return '"' + s.replace("\\", "\\\\").replace("%", "%%") + '"'
        ico = HERE / "web" / "logo.svg"
        target.write_text("[Desktop Entry]\nType=Application\nName=Clip Farmer\n" f"Exec={q(HERE / 'ClipFarmerApp.sh')}\n"
                          + (f"Icon={ico}\n" if ico.exists() else "") + f"Path={HERE}\nTerminal=true\n", encoding="utf-8", newline="\n")
        target.chmod(0o755)
        say("      created: " + str(target))
        return
    if IS_WIN:
        tgt, ico = HERE / "ClipFarmerApp.bat", HERE / "web" / "clipfarmer.ico"
        ps = ("$s=(New-Object -ComObject WScript.Shell);$d=[Environment]::GetFolderPath('Desktop');"
              "$p=Join-Path $d 'Clip Farmer.lnk';"
              f"if(Test-Path -LiteralPath $p){{$t=$s.CreateShortcut($p).WorkingDirectory; if($t -and ($t.TrimEnd('\\') -ine '{HERE}'.TrimEnd('\\'))){{$p=Join-Path $d 'Clip Farmer ({HERE.name}).lnk'; Write-Output 'kept the existing Clip Farmer icon for the other folder'}}}};"
              f"$l=$s.CreateShortcut($p);$l.TargetPath='{tgt}';$l.WorkingDirectory='{HERE}';"
              f"$l.IconLocation='{ico},0';$l.WindowStyle=7;$l.Description='Clip Farmer - make Shorts from streams';$l.Save();"
              "Write-Output (Join-Path $d 'Clip Farmer.lnk')")
        r = run_quiet(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], timeout=60)
        say("      created: " + (r.stdout.strip() or "?") if r and r.returncode == 0 else "      [!] could not create the desktop icon; use ClipFarmerApp.bat instead")


def selftest(ff):
    code = ("import importlib,sys\nbad=[]\nfor m in ('flask','waitress','numpy','cv2','faster_whisper','PIL','yt_dlp','openai','requests',"
            "'dotenv','googleapiclient'):\n    try: importlib.import_module(m)\n    except Exception as e: bad.append(m+': '+str(e)[:80])\n"
            "import cv2\nif not hasattr(cv2,'CascadeClassifier'): bad.append('opencv has no face detector')\nprint('\\n'.join(bad))\n")
    r = run_quiet([sys.executable, "-c", code], timeout=120)
    bad = [x for x in (r.stdout.splitlines() if r else ["self-test could not run"]) if x.strip()]
    for f in ("web/index.html", "web/app.js", "web/app.css", "skills/EDITING_PLAYBOOK.md", "knowledge/streamers.json", "webapp.py"):
        if not (HERE / f).exists():
            bad.append("missing " + f)
    if not ff:
        bad.append("ffmpeg not found")
    for b in bad:
        say("      [!] " + b)
    say("      all good" if not bad else "      some checks failed (see above)")
    return not bad


def prefetch_speech_model():
    if flag("no-prefetch"):
        return
    log = open(CF / "prefetch.log", "w")
    code = "from faster_whisper.utils import download_model; download_model('small'); print('speech model ready')"
    kw = {}
    if IS_WIN:
        kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000     # DETACHED_PROCESS | NEW_PROCESS_GROUP | NO_WINDOW
    else:
        kw["start_new_session"] = True
    subprocess.Popen([sys.executable, "-c", code], stdout=log, stderr=log, stdin=subprocess.DEVNULL, **kw)


def main():
    say("=== Clip Farmer setup (fast) ===")
    say("Everything installs inside this folder. Usually 1-3 minutes the first time, a few seconds on a re-run.")
    CF.mkdir(exist_ok=True)
    N = 5
    th = threading.Thread(target=ffmpeg_worker, daemon=True)
    with Step(1, N, "ffmpeg (video tools)", "checks this computer; downloads in the background if missing"):
        th.start()
        say("      working on it while the packages install...")
    ok = True
    with Step(2, N, "Clip Farmer engine and packages", "about 250 MB, downloaded in parallel"):
        ok = install_packages()
        if not ok:
            say("      [!] package install failed. Check your internet connection and run setup again.")
    with Step(3, N, "Meme library and fonts"):
        assets()
    with Step(4, N, "Desktop icon"):
        shortcut()
    th.join(timeout=900)
    ff = FF_RESULT.get("path")
    if ff:
        say(f"\nffmpeg: {FF_RESULT.get('how')} ({fmt(FF_RESULT.get('secs', 0))}, ran in parallel): {ff}")
        TIMINGS["ffmpeg (parallel)"] = round(FF_RESULT.get("secs", 0), 1)
    else:
        err = FF_RESULT.get("err") or "unknown error"
        say(f"\n[!] ffmpeg could not be set up ({err}).")
        if IS_MAC:
            say("    Install it with:  brew install ffmpeg      (then run setup again)")
        elif IS_WIN:
            say("    Download it from https://www.gyan.dev/ffmpeg/builds/ (essentials zip) and unpack ffmpeg.exe and ffprobe.exe into  " + str(FF_DIR))
        else:
            say("    Debian/Ubuntu: sudo apt install ffmpeg      Fedora: sudo dnf install ffmpeg")
    with Step(5, N, "Self-test"):
        good = selftest(ff) and ok
    if good:
        prefetch_speech_model()
    TIMINGS["TOTAL"] = round(time.time() - T0, 1)
    try:
        (CF / "setup_timings.json").write_text(json.dumps({"timings_s": TIMINGS, "platform": platform.platform(), "python": sys.version.split()[0]}, indent=1))
    except Exception:
        pass
    say(f"\n=== Finished in {fmt(time.time() - T0)} ===")
    if good:
        say("Start Clip Farmer with the Clip Farmer icon on your desktop" + (", or double-click ClipFarmerApp.bat." if IS_WIN else ", or run ./ClipFarmerApp.sh"))
        if not flag("no-prefetch"):
            say("The speech-recognition model (about 0.5 GB) is downloading in the background so your first clip is faster.")
        say("Optional free local AI chat: " + ("setup_clipfarmer.bat" if IS_WIN else "./setup_clipfarmer.sh") + "  (a bigger download, can be skipped).")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
