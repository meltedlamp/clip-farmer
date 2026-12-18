"""Clip Farmer updater: checks the website for a newer version and installs it safely. Standard library only.

check()  -> reads https://clipfarmer-epx.pages.dev/version.json (at most every few hours; no telemetry, no keys, nothing sent).
apply()  -> downloads the zip for this OS, checks its sha256, backs up the program files it will replace, replaces program
            files only, re-runs the fast setup only if requirements.txt changed, and puts everything back if any step fails.
Never touched: users/, data/, logs/, media/, .cf/, .venv/, .env, tokens, client_secret*, cookies, your own memes, and the files
Clip Farmer learns into (channels.json, providers.json, skills/STYLE_GUIDE.md, knowledge/streamers.json).
Restart: python updater.py --relaunch PID waits for the old server to stop and starts webapp.py again.
"""
import hashlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
CF = HERE / ".cf"
UPD = CF / "update"
SITE = "https://clipfarmer-epx.pages.dev"
VERSION_URL = os.environ.get("CLIPFARMER_UPDATE_URL") or SITE + "/version.json"
CHECK_EVERY = 6 * 3600
MAX_ZIP = 300 * 1024 * 1024
OS_KEY = "Windows" if os.name == "nt" else ("Mac" if sys.platform == "darwin" else "Linux")
PROTECTED_DIRS = {"users", "data", "logs", "media", ".cf", ".venv", ".git", "__pycache__"}
PROTECTED_RE = re.compile(r"(^\.env$|^\.cf_install_secret$|^\.session\.json$|^client_secret.*|^token.*|.*cookies.*|.*\.bak.*)", re.I)
KEEP_IF_EXISTS = {"channels.json", "providers.json", "skills/STYLE_GUIDE.md", "knowledge/streamers.json"}
STATE = {"stage": "idle", "error": "", "version": ""}


def current_version():
    m = re.search(r'^VERSION = "([^"]+)"', (HERE / "webapp.py").read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else "0"


def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4]) or (0,)


def _get(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": "ClipFarmer-Updater", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("too big")
    return data


def _allowed(url):
    """Downloads only over https from the same site as version.json (or http://127.0.0.1 for local tests)."""
    base = urllib.request.urlparse(VERSION_URL)
    u = urllib.request.urlparse(url)
    return u.netloc == base.netloc and (u.scheme == "https" or (u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost")))


def fetch_info():
    d = json.loads(_get(VERSION_URL, 64 * 1024).decode("utf-8"))
    url = urllib.request.urljoin(VERSION_URL, str(d["downloads"][OS_KEY]))
    sha = str(d["sha256"][OS_KEY]).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", sha) or not _allowed(url):
        raise ValueError("bad version.json")
    notes = d.get("notes") or []
    notes = [str(n)[:200] for n in (notes if isinstance(notes, list) else [notes])][:8]
    return {"latest": str(d["version"])[:20], "released": str(d.get("released", ""))[:20], "notes": notes, "url": url, "sha256": sha}


def check(force=False):
    """{current, latest, newer, notes, released}. Never raises: offline or a bad file just means no update."""
    cur = current_version()
    cache = CF / "update_check.json"
    info = None
    try:
        c = json.loads(cache.read_text(encoding="utf-8"))
        if not force and time.time() - c["at"] < CHECK_EVERY and c.get("url") == VERSION_URL:
            info = c["info"]
    except Exception:
        pass
    if info is None:
        try:
            info = fetch_info()
            CF.mkdir(exist_ok=True)
            cache.write_text(json.dumps({"at": time.time(), "url": VERSION_URL, "info": info}), encoding="utf-8")
        except Exception:
            return {"current": cur, "latest": cur, "newer": False, "notes": [], "released": ""}
    return {"current": cur, "latest": info["latest"], "newer": vtuple(info["latest"]) > vtuple(cur),
            "notes": info["notes"], "released": info["released"]}


def _program_file(rel):
    p = PurePosixPath(rel)
    if p.is_absolute() or ".." in p.parts or not p.parts:
        return False
    return p.parts[0] not in PROTECTED_DIRS and not any(PROTECTED_RE.match(x) for x in p.parts) \
        and p.as_posix() not in KEEP_IF_EXISTS and not p.as_posix().startswith("assets/memes/user/")


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _rollback(backup, files, created, log):
    for rel, _ in files:
        try:
            (HERE / rel).with_name(PurePosixPath(rel).name + ".cfupd").unlink()
        except FileNotFoundError:
            pass
    for rel in created:
        try:
            (HERE / rel).unlink()
        except FileNotFoundError:
            pass
    for f in sorted(p for p in backup.rglob("*") if p.is_file()):
        rel = f.relative_to(backup)
        (HERE / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, HERE / rel)
    log("rolled back: restored %d file(s), removed %d new file(s)" % (sum(1 for p in backup.rglob("*") if p.is_file()), len(created)))


def apply(log=print):
    """Installs the newer version. Returns the new version string, or raises (after rolling back) with a short reason."""
    cur = current_version()
    STATE.update(stage="checking", error="", version="")
    info = fetch_info()
    if vtuple(info["latest"]) <= vtuple(cur):
        raise RuntimeError("You already have the newest version.")
    UPD.mkdir(parents=True, exist_ok=True)
    STATE.update(stage="downloading", version=info["latest"])
    log("downloading " + info["url"])
    data = _get(info["url"], MAX_ZIP)
    if hashlib.sha256(data).hexdigest() != info["sha256"]:
        raise RuntimeError("The download didn't match its checksum, so nothing was changed.")
    STATE.update(stage="installing")
    z = zipfile.ZipFile(io.BytesIO(data))
    files = []
    for zi in z.infolist():
        parts = PurePosixPath(zi.filename).parts
        if zi.is_dir() or len(parts) < 2:
            continue
        rel = PurePosixPath(*parts[1:]).as_posix()          # strip the ClipFarmer-OS/ folder
        if not _program_file(rel):
            continue
        files.append((rel, zi))
    names = {r for r, _ in files}
    if "webapp.py" not in names or "updater.py" not in names:
        raise RuntimeError("That download is not a Clip Farmer app, so nothing was changed.")
    m = re.search(r'^VERSION = "([^"]+)"', z.read(dict(files)["webapp.py"]).decode("utf-8"), re.M)
    if not m or m.group(1) != info["latest"]:
        raise RuntimeError("That download has the wrong version inside, so nothing was changed.")
    old_req = _sha(HERE / "requirements.txt") if (HERE / "requirements.txt").exists() else ""
    backup = UPD / ("backup-" + cur)
    shutil.rmtree(backup, ignore_errors=True)
    created = []
    try:
        for rel, zi in files:                               # 1) back up everything we are about to replace
            dst = HERE / rel
            if dst.exists():
                (backup / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, backup / rel)
            else:
                created.append(rel)
        for rel, zi in files:                               # 2) replace, one file at a time (write next to it, then swap)
            dst = HERE / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".cfupd")
            tmp.write_bytes(z.read(zi))
            mode = (zi.external_attr >> 16) & 0o777
            if mode and os.name != "nt":
                os.chmod(tmp, mode)
            os.replace(tmp, dst)
        for rel, _ in files:                                # 3) every Python file must still compile
            if rel.endswith(".py"):
                compile((HERE / rel).read_bytes(), rel, "exec")
        if current_version() != info["latest"]:
            raise RuntimeError("version check after install failed")
        new_req = _sha(HERE / "requirements.txt") if (HERE / "requirements.txt").exists() else ""
        if new_req != old_req:                              # 4) only when the package list changed
            STATE.update(stage="setup")
            log("requirements changed: running the fast setup")
            r = subprocess.run([sys.executable, str(HERE / "setup_fast.py"), "--no-shortcut", "--no-prefetch"], cwd=str(HERE), timeout=1800)
            if r.returncode != 0:
                raise RuntimeError("setup after the update failed")
    except Exception as ex:
        STATE.update(stage="error", error=str(ex)[:200])
        _rollback(backup, files, created, log)
        raise RuntimeError("The update didn't work, so your old version was put back. (" + str(ex)[:120] + ")")
    for old in UPD.glob("backup-*"):                        # keep only this backup
        if old != backup:
            shutil.rmtree(old, ignore_errors=True)
    try:
        (CF / "update_check.json").unlink()
    except FileNotFoundError:
        pass
    STATE.update(stage="done")
    log("updated %s -> %s (%d files; backup in %s)" % (cur, info["latest"], len(files), backup))
    return info["latest"]


def relaunch_later(port):
    """Starts a helper that waits for this server to stop, then starts the new version."""
    kw = {"creationflags": 0x00000010 | 0x00000200} if os.name == "nt" else {"start_new_session": True}   # new console window on Windows
    subprocess.Popen([sys.executable, str(HERE / "updater.py"), "--relaunch", str(port)], cwd=str(HERE), **kw)


def _port_busy(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--relaunch":
        port = int(sys.argv[2])
        for _ in range(60):
            if not _port_busy(port):
                break
            time.sleep(0.5)
        sys.exit(subprocess.call([sys.executable, str(HERE / "webapp.py"), "--no-browser"], cwd=str(HERE)))
    elif len(sys.argv) >= 2 and sys.argv[1] == "--check":
        print(json.dumps(check(force=True)))
    elif len(sys.argv) >= 2 and sys.argv[1] == "--apply":
        try:
            print("OK", apply())
        except Exception as e:
            print("FAILED", e)
            sys.exit(1)
