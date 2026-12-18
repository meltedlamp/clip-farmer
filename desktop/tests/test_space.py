"""Disk-space asks. Clip Farmer classifies and waits; it does not delete in these checks."""
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import space

now = datetime(2026, 12, 11, 12, 0, 0)
old = (now - timedelta(days=3)).isoformat(timespec="seconds")
fresh = (now - timedelta(days=1)).isoformat(timespec="seconds")
rows = [
    {"stem": "up", "status": "uploaded", "created": fresh, "title": "Already up"},
    {"stem": "wait", "status": "pending", "created": old, "title": "Sitting"},
    {"stem": "new", "status": "pending", "created": fresh, "title": "Fresh"},
    {"stem": "soon", "status": "scheduled", "created": old, "title": "Scheduled"},
    {"stem": "busy", "status": "uploading", "created": old, "title": "Uploading"},
    {"stem": "ok", "status": "approved", "created": old, "title": "Approved not uploaded"},
]
uploaded, stale = space.classify(rows, now=now)
got_up = [r["stem"] for r in uploaded]
got_stale = sorted(r["stem"] for r in stale)
assert got_up == ["up"], got_up
assert got_stale == ["ok", "wait"], got_stale
kept_up, kept_stale = space.classify(rows, now=now, kept=["uploaded:up", "stale:wait"])
assert [r["stem"] for r in kept_up] == []
assert [r["stem"] for r in kept_stale] == ["ok"]
assert space.allowed({"status": "uploaded"}, "uploaded")
assert not space.allowed({"status": "scheduled"}, "uploaded")
assert not space.allowed({"status": "uploaded"}, "stale")
assert space.allowed({"status": "pending"}, "stale")
assert "unless you press Delete" in space._blurb("uploaded", rows[:1])
assert "unless you press Delete" in space._blurb("stale", rows[1:2])
print("space checks passed")
