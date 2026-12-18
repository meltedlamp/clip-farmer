"""Builds dist-installer-fast/ClipFarmer-{Windows,Mac,Linux}.zip from the live zips + the fast installer files.
Run:  python3 build.py   (reads the live zips from LIVE, writes OUT)"""
import hashlib, json, os, re, shutil, sys, zipfile
from pathlib import Path

SRC = Path(__file__).resolve().parent
LIVE = Path("/workspace/clipfarmer-deploy/dist-cf-p1/download")
OUT = Path("/workspace/clipfarmer_desktop_src/dist-installer-fast")
WORK = Path("/workspace/cf-setup-fast/work")
SITE = "https://clipfarmer-epx.pages.dev"
DOLLAR = chr(36)
EXCLUDE_DIRS = {"users", "data", "logs", "media", "__pycache__", "v2_test", "solo_test", "tmp_fix4", ".git", ".venv", ".cf", "tests"}
EXCLUDE_FILES = {".env", ".cf_install_secret", ".cfdemo_pw", "cookies.txt", "pack_windows.py", "website_credits.sql", "V2_PROGRESS.md"}
EXCLUDE_PAT = re.compile(r"(^client_secret.*|^token.*|.*\.bak.*|.*\.zip$|.*\.pyc$|^solo_test.*|.*cookies.*)", re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


def rep(path, old, new, count=1):
    s = path.read_text(encoding="utf-8")
    assert old in s, f"patch target not found in {path.name}: {old[:60]!r}"
    path.write_text(s.replace(old, new, count), encoding="utf-8", newline="")


def keep(rel):
    parts = rel.parts
    if any(p in EXCLUDE_DIRS for p in parts):
        return False
    n = parts[-1]
    return n not in EXCLUDE_FILES and not EXCLUDE_PAT.match(n)


START = {
"Windows": """Clip Farmer for Windows

1. Unzip this folder somewhere you can keep it (right-click the zip, Extract All).
2. Double-click setup.bat.
   You do NOT need to install Python or anything else first. It sets up everything inside
   this folder (a private Python, the packages and ffmpeg), puts a Clip Farmer icon on your
   desktop, and prints how long each step took. About 1-3 minutes the first time.
   If Windows says "Windows protected your PC", click More info, then Run anyway.
3. Double-click the Clip Farmer icon, or ClipFarmerApp.bat. It opens in your browser on this PC.
   The website is %SITE%
4. Sign up. That profile's clips, lessons and credits stay on this PC.

Optional: double-click setup_clipfarmer.bat if you want the free local AI chat.
That is a bigger download (a few GB); the small model is ready first, the bigger one keeps
downloading in the background. A free online AI key works too.

To remove Clip Farmer: delete this folder. (Downloaded packages are cached in %LOCALAPPDATA%\\uv.)
""",
"Mac": """Clip Farmer for Mac

1. Unzip this folder somewhere you can keep it.
2. Double-click setup.command. If macOS blocks it, right-click it and choose Open.
   (Or open Terminal in this folder and run:  ./setup.sh )
   You do NOT need to install Python or Homebrew first. It sets up everything inside this
   folder (a private Python, the packages and ffmpeg), puts a Clip Farmer icon on your
   desktop, and prints how long each step took. About 1-3 minutes the first time.
3. Double-click the Clip Farmer icon, or run ./ClipFarmerApp.sh. It opens in your browser.
   The website is %SITE%
4. Sign up. That profile's clips, lessons and credits stay on this Mac.

Optional: run ./setup_clipfarmer.sh if you want the free local AI chat (a bigger download).

Apple Silicon note: ffmpeg is a small Intel build that runs through Rosetta. If setup says it
could not set up ffmpeg, run:  brew install ffmpeg   and then ./setup.sh again.
To remove Clip Farmer: delete this folder. (Downloaded packages are cached in ~/.cache/uv.)
""",
"Linux": """Clip Farmer for Linux

1. Unzip this folder somewhere you can keep it.
2. Open a terminal in the folder and run:  ./setup.sh
   (If it says permission denied: chmod +x *.sh   first.)
   You do NOT need to install Python, pip or ffmpeg first, and no sudo is used. It sets up
   everything inside this folder (a private Python, the packages and a static ffmpeg, or the
   one you already have), puts a Clip Farmer icon on your desktop, and prints how long each
   step took. About 1-3 minutes the first time.
3. Run ./ClipFarmerApp.sh or open the Clip Farmer icon. It opens in your browser.
   The website is %SITE%
4. Sign up. That profile's clips, lessons and credits stay on this computer.

Optional: run ./setup_clipfarmer.sh if you want the free local AI chat (a bigger download).
To remove Clip Farmer: delete this folder. (Downloaded packages are cached in ~/.cache/uv.)
""",
}

README = """CLIP FARMER  -  read this first
==================================================================
Clip Farmer turns stream and video moments into YouTube Shorts. It runs ONLY on your own
computer (http://127.0.0.1:8765). Nothing goes online except the pages it reads and the uploads
YOU approve. Website and web version: %SITE%

SET UP (once)
  Windows: double-click setup.bat       Mac: double-click setup.command       Linux: ./setup.sh
  Nothing to install first. About 1-3 minutes. See START_HERE.txt.

USE IT
  Open the Clip Farmer icon (or ClipFarmerApp.bat / ./ClipFarmerApp.sh). It opens in your browser.
  The first time, create a profile (your own name and password). The first clip also loads a speech
  model if setup has not finished downloading it yet.

FREE LOCAL AI (optional)
  Run setup_clipfarmer.bat / ./setup_clipfarmer.sh. It installs Ollama and the free Qwen models.
  A free online AI key (put it in the .env file) works too. If you are under 18, ask a parent to
  create any account that needs a key.

UPDATES
  When a new version is out, Clip Farmer shows "A new version of Clip Farmer is ready" when it opens.
  Press Update now: it checks the download, backs up the old files, and keeps your profiles, clips and
  settings. If anything goes wrong it puts the old version back.

IF SOMETHING GOES WRONG
  Run the setup again; it is safe to repeat and only fixes what is missing.
  The page does not open: go to http://127.0.0.1:8765 in your browser.
  Setup timings and the speech-model download log are in the .cf folder.
"""


def patch_launchers(root, osname):
    if osname == "Windows":
        for f in ("ClipFarmerApp.bat", "clipfarmer.bat", "setup_clipfarmer.bat"):
            p = root / f
            s = p.read_text(encoding="utf-8")
            nl = "\r\n" if "\r\n" in s else "\n"
            old = 'set "PY=%LOCALAPPDATA%\\Programs\\Python\\Python312\\python.exe"' + nl + 'if not exist "%PY%" set "PY=python"'
            new = ('set "PY=%~dp0.venv\\Scripts\\python.exe"' + nl +
                   'if not exist "%PY%" set "PY=%LOCALAPPDATA%\\Programs\\Python\\Python312\\python.exe"' + nl +
                   'if not exist "%PY%" set "PY=python"' + nl +
                   'set "PATH=%~dp0.cf\\ffmpeg\\bin;%PATH%"')
            rep(p, old, new)
        p = root / "ClipFarmerApp.bat"
        s = p.read_text(encoding="utf-8")
        nl = "\r\n" if "\r\n" in s else "\n"
        s = s.replace("http://127.0.0.1:8765/", "http://127.0.0.1:%CLIPFARMER_PORT%/")
        assert "rem already running?" in s
        s = s.replace("rem already running?", 'if not defined CLIPFARMER_PORT set "CLIPFARMER_PORT=8765"' + nl + "rem already running?", 1)
        p.write_text(s, encoding="utf-8", newline="")
    else:
        loop = 'PY=""\nfor c in python3.12 python3 python; do\n  if command -v "$c" >/dev/null 2>&1; then\n    PY="$c"\n    break\n  fi\ndone\nif [ -z "$PY" ]; then\n  echo "Install Python 3.12, then run ./setup.sh"\n  exit 1\nfi\n'
        newloop = ('PY=""\nif [ -x "./.venv/bin/python" ]; then\n  PY="./.venv/bin/python"\nelse\n  for c in python3.12 python3 python; do\n'
                   '    if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi\n  done\nfi\n'
                   'if [ -z "$PY" ]; then\n  echo "Run ./setup.sh first."\n  exit 1\nfi\n'
                   'export PATH="$PWD/.cf/ffmpeg/bin:$PATH"\n')
        for f in ("ClipFarmerApp.sh", "clipfarmer.sh", "setup_clipfarmer.sh"):
            rep(root / f, loop, newloop)
        p = root / "ClipFarmerApp.sh"
        s = p.read_text(encoding="utf-8")
        s = s.replace("http://127.0.0.1:8765/", "http://127.0.0.1:" + DOLLAR + "{CLIPFARMER_PORT:-8765}/")
        p.write_text(s, encoding="utf-8", newline="")


def patch_setup_clipfarmer(root):
    p = root / "setup_clipfarmer.py"
    rep(p, '''def pip(*pkgs):
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *pkgs]
''', '''def _uv():
    for c in (os.environ.get("CF_UV"), str(HERE / ".cf" / ("uv.exe" if os.name == "nt" else "uv"))):
        if c and Path(c).exists():
            return c
    return None


def pip(*pkgs):
    uv = _uv()          # the fast installer (also works in the private .venv, which may have no pip)
    cmd = [uv, "pip", "install", "--python", sys.executable, *pkgs] if uv else \\
          [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--prefer-binary", *pkgs]
''')
    rep(p, '''    pip("openai>=1.40", "python-dotenv>=1.0")
''', '''    try:                                    # setup.bat / setup.sh already installed these; skip the slow no-op pip call
        importlib.import_module("openai")
        importlib.import_module("dotenv")
    except Exception:
        pip("openai>=1.40", "python-dotenv>=1.0")
''')
    rep(p, '''    if shutil.which("winget"):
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
''', '''    say("   downloading the official installer from ollama.com ...")
    setup = Path(os.environ.get("TEMP", str(HERE))) / "OllamaSetup.exe"
    subprocess.call(["curl.exe", "-L", "--fail", "--retry", "3", "-o", str(setup), "https://ollama.com/download/OllamaSetup.exe"])
    if setup.exists():
        subprocess.call([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
        exe = ollama_exe()
    if not exe and shutil.which("winget"):
        say("   trying winget (Ollama.Ollama)...")
        subprocess.call(["winget", "install", "-e", "--id", "Ollama.Ollama", "--silent",
                         "--accept-source-agreements", "--accept-package-agreements"])
        exe = ollama_exe()
''')
    rep(p, '''    for m in want:
        say(f"   ollama pull {m}  (about {SIZES[m]} GB, this can take a while)")
        subprocess.call([exe, "pull", m])
''', '''    want.sort(key=lambda m: SIZES[m])       # smallest first: Clip Farmer is usable as soon as the small model is in
    for i, m in enumerate(want):
        if i == 0:
            say(f"   ollama pull {m}  (about {SIZES[m]} GB)")
            subprocess.call([exe, "pull", m])
        else:
            say(f"   {m} (about {SIZES[m]} GB) keeps downloading in the background; Clip Farmer already works with the small model.")
            kw = {"creationflags": 0x00000008 | 0x00000200 | 0x08000000} if os.name == "nt" else {"start_new_session": True}
            subprocess.Popen([exe, "pull", m], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, **kw)
''')


def sanitize_streamers(root):
    p = root / "knowledge" / "streamers.json"
    raw = p.read_text(encoding="utf-8")
    d = json.loads(raw)
    n = [0]

    def walk(x):
        if isinstance(x, dict):
            return {k: walk(v) for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v) for v in x]
        if isinstance(x, str) and EMAIL.search(x):
            n[0] += len(EMAIL.findall(x))
            return re.sub(r"[ \t]{2,}", " ", EMAIL.sub("", x)).strip()
        return x
    d = walk(d)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="")
    return n[0]

APP_VERSION = "2.1"
RELEASED = "2026-12-15"
NOTES = ["Setup is much faster: about a minute, and you don't need to install Python first.",
         "Clip Farmer now tells you when a new version is ready and updates in one click."]
UPDATE_ROUTES = "# ====================================================================== updates (updater.py, banner in web/update.js)\nimport updater  # noqa: E402\n\n\n@app.get(\"/api/update/check\")\ndef update_check():\n    return jsonify(updater.check(force=request.args.get(\"force\") == \"1\"))\n\n\n@app.get(\"/api/update/status\")\ndef update_status():\n    return jsonify(updater.STATE)\n\n\n@app.post(\"/api/update/apply\")\n@need_user\n@need_owner\ndef update_apply(u):\n    with _lock:\n        if updater.STATE[\"stage\"] in (\"checking\", \"downloading\", \"installing\", \"setup\", \"done\"):\n            return err(\"An update is already running.\", 409)\n        if any(appcore.list_jobs(x, active_only=True) for x in _all_users()):\n            return err(\"A job is still running. Update when it has finished.\", 409)\n        updater.STATE.update(stage=\"checking\", error=\"\")\n\n    def run():\n        try:\n            updater.apply()\n            updater.relaunch_later(PORT)\n            threading.Timer(1.5, lambda: os._exit(0)).start()\n        except Exception as ex:\n            updater.STATE.update(stage=\"error\", error=str(ex)[:300])\n    threading.Thread(target=run, daemon=True).start()\n    return jsonify(ok=True)\n\n\n"


def patch_updater(root):
    """Version bump + the update checker (updater.py, /api/update/*, banner)."""
    rep(root / "webapp.py", 'VERSION = "2.0"', 'VERSION = "' + APP_VERSION + '"')
    rep(root / "webapp.py", "# ====================================================================== static SPA", UPDATE_ROUTES + "# ====================================================================== static SPA")
    shutil.copy2(SRC / "updater.py", root / "updater.py")
    shutil.copy2(SRC / "update.js", root / "web" / "update.js")
    with open(root / "web" / "app.css", "a", encoding="utf-8", newline="") as f:
        f.write((SRC / "update.css").read_text(encoding="utf-8"))
    rep(root / "web" / "index.html", '<script src="/static/app.js"></' + 'script>', '<script src="/static/app.js"></' + 'script>\n<script src="/static/update.js"></' + 'script>')


def write_version_json(hashes):
    d = {"version": APP_VERSION, "released": RELEASED, "notes": NOTES,
         "downloads": {o: f"/download/ClipFarmer-{o}.zip" for o in hashes},   # relative: the updater downloads from the site that served version.json
         "sha256": hashes}
    (OUT / "version.json").write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")


def build(osname):
    root_name = f"ClipFarmer-{osname}"
    dst = WORK / root_name
    if dst.exists():
        shutil.rmtree(dst)
    with zipfile.ZipFile(LIVE / f"{root_name}.zip") as z:
        for info in z.infolist():
            rel = Path(info.filename).relative_to(root_name)
            if info.is_dir() or not keep(rel):
                continue
            out = dst / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(z.read(info))
    drop = {"Windows": ("*.sh", "*.command"), "Mac": ("*.bat", "*.ps1"), "Linux": ("*.bat", "*.ps1", "*.command")}[osname]
    for pat in drop:
        for f in dst.glob(pat):
            f.unlink()
    for f in ("setup_fast.py", "requirements.txt"):
        shutil.copy2(SRC / f, dst / f)
    if osname == "Windows":
        shutil.copy2(SRC / "setup.ps1", dst / "setup.ps1")
        (dst / "setup.bat").write_bytes((SRC / "setup.bat").read_bytes())
    else:
        shutil.copy2(SRC / "setup.sh", dst / "setup.sh")
        if osname == "Mac":
            shutil.copy2(SRC / "setup.command", dst / "setup.command")
    (dst / "setup_v2.py").unlink(missing_ok=True)
    patch_launchers(dst, osname)
    patch_setup_clipfarmer(dst)
    patch_updater(dst)
    nl = "\r\n" if osname == "Windows" else "\n"
    (dst / "START_HERE.txt").write_text(START[osname].replace("%SITE%", SITE), encoding="utf-8", newline=nl)
    (dst / "CLIPFARMER_README.txt").write_text(README.replace("%SITE%", SITE), encoding="utf-8", newline=nl)
    n = sanitize_streamers(dst)
    OUT.mkdir(parents=True, exist_ok=True)
    zp = OUT / f"{root_name}.zip"
    zp.unlink(missing_ok=True)
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(dst.rglob("*")):
            if f.is_file():
                rel = f"{root_name}/{f.relative_to(dst).as_posix()}"
                zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 15, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_DEFLATED
                ex = f.suffix in (".sh", ".command")
                zi.external_attr = ((0o755 if ex else 0o644) | 0o100000) << 16
                z.writestr(zi, f.read_bytes())
    return zp, n


if __name__ == "__main__":
    hashes = {}
    for o in ("Windows", "Mac", "Linux"):
        zp, n = build(o)
        hashes[o] = hashlib.sha256(zp.read_bytes()).hexdigest()
        print(o, zp, zp.stat().st_size, hashes[o], "emails stripped:", n)
    write_version_json(hashes)
