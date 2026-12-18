# Clip Farmer fast setup - notes (Dec 15, 2026)
Builds: ClipFarmer-Windows.zip, ClipFarmer-Mac.zip, ClipFarmer-Linux.zip (same names as the live site downloads, NOT deployed).
Source of the new installer + build script: /workspace/clipfarmer_desktop_src/installer-fast-src/ (python3 build.py rebuilds the zips from the live zips).

Measured (cold = nothing cached, like a new user):
- Windows PC (home connection, ~19 Mbps; Python 3.12 already installed there for the old path):
  old: packages 143 s (13 sequential pip calls) + ffmpeg 51 s (119 MB zip, only if not already installed; winget path not timed) + the user installing Python by hand
  new: 58 s total cold, including downloading uv, a private Python, all packages and ffmpeg (37 MB). 15 s with warm caches, 4 s on a re-run.
- Linux box (very fast network): old 27 s (pip, Python + ffmpeg already present) -> new 20 s cold incl. Python + static ffmpeg download; 8 s warm; 1.2 s re-run.
- macOS: not measured (no Mac). Package set resolves with wheels only for both Apple Silicon and Intel (checked with uv pip compile).
