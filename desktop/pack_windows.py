"""Build the Windows, Mac, and Linux downloads. No profiles, keys, sessions, or this PC's paths."""
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEST = HERE.parent / "site-theme" / "mirror" / "download"
SKIP_DIRS = {
    "users", "data", "__pycache__", "solo_test", "solo_test2", "solo_test3",
    "v2_test", "tests", "tmp_fix4", ".git", ".netlify",
}
SKIP_NAMES = {".env", ".cf_install_secret", ".session.json", "channels.json"}
SCRIPTS = {".sh", ".command"}
PACKS = {
    "ClipFarmer-Windows": """Clip Farmer for Windows

1. Install Python 3.12 from https://www.python.org/downloads/
   Tick "Add python.exe to PATH".
2. Unzip this folder somewhere you can keep it.
3. Double-click setup.bat.
   It installs the Python packages, ffmpeg, and a Clip Farmer icon on the desktop.
4. Double-click the Clip Farmer icon, or ClipFarmerApp.bat.
   It opens in your browser on this PC. The website is https://clipfarmer-app.netlify.app
5. Sign up. That profile's clips, lessons, and credits stay on this PC.

Optional: double-click setup_clipfarmer.bat if you want the free local AI.
That download is a few GB. A free online AI key works too.

Android and iOS are not in this download.
""",
    "ClipFarmer-Mac": """Clip Farmer for Mac

1. Install Python 3.12.
   If you use Homebrew: brew install python@3.12
   Or install it from https://www.python.org/downloads/
2. Unzip this folder somewhere you can keep it.
3. Open Terminal in that folder and run:
   chmod +x setup.sh ClipFarmerApp.sh setup_clipfarmer.sh clipfarmer.sh *.command
   ./setup.sh
   It installs the Python packages and ffmpeg, and puts a Clip Farmer icon on the desktop.
   You can also double-click setup.command. If macOS blocks it, right-click and choose Open.
4. Double-click the Clip Farmer icon, or run ./ClipFarmerApp.sh
   It opens in your browser on this Mac. The website is https://clipfarmer-app.netlify.app
5. Sign up. That profile's clips, lessons, and credits stay on this Mac.

Optional: run ./setup_clipfarmer.sh if you want the free local AI.
That download is a few GB. A free online AI key works too.

Android and iOS are not in this download.
""",
    "ClipFarmer-Linux": """Clip Farmer for Linux

1. Install Python 3.12 and ffmpeg.
   Debian/Ubuntu: sudo apt install python3 python3-pip ffmpeg
   Fedora: sudo dnf install python3 python3-pip ffmpeg
2. Unzip this folder somewhere you can keep it.
3. Open a terminal in that folder and run:
   chmod +x setup.sh ClipFarmerApp.sh setup_clipfarmer.sh clipfarmer.sh
   ./setup.sh
   It installs the Python packages, checks ffmpeg, and puts a Clip Farmer icon on the desktop.
4. Run ./ClipFarmerApp.sh or open the Clip Farmer icon.
   It opens in your browser on this computer. The website is https://clipfarmer-app.netlify.app
5. Sign up. That profile's clips, lessons, and credits stay on this computer.

Optional: run ./setup_clipfarmer.sh if you want the free local AI.
That download is a few GB. A free online AI key works too.

Android and iOS are not in this download.
""",
}


def keep(path: Path) -> bool:
    rel = path.relative_to(HERE)
    if any(part in SKIP_DIRS or (part.startswith(".") and part != rel.name) for part in rel.parts):
        return False
    name = path.name
    if name == ".env.example":
        return True
    if name in SKIP_NAMES or name.startswith(".env") or name.startswith("."):
        return False
    if ".bak" in name or name.endswith((".pyc", ".log", ".tmp")):
        return False
    return True


def payload(path: Path) -> bytes:
    data = path.read_bytes()
    if path.suffix in SCRIPTS:
        data = data.replace(b"\r\n", b"\n")
    return data


def add(zf: zipfile.ZipFile, name: str, data: bytes, executable: bool):
    info = zipfile.ZipInfo(name)
    info.compress_type = zipfile.ZIP_DEFLATED
    # Unix permission bits so Mac and Linux can run the scripts after unzip.
    mode = 0o755 if executable else 0o644
    info.external_attr = mode << 16
    zf.writestr(info, data)


def main():
    files = [p for p in HERE.rglob("*") if p.is_file() and keep(p)]
    DEST.mkdir(parents=True, exist_ok=True)
    for root, start in PACKS.items():
        out = DEST / f"{root}.zip"
        if out.exists():
            out.unlink()
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            add(zf, f"{root}/START_HERE.txt", start.encode("utf-8"), False)
            for path in files:
                rel = f"{root}/{path.relative_to(HERE).as_posix()}"
                add(zf, rel, payload(path), path.suffix in SCRIPTS)
        print(f"{out}  {out.stat().st_size / 1024 / 1024:.1f} MB  {len(files) + 1} files")


if __name__ == "__main__":
    main()
