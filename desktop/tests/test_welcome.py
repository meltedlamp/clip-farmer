"""First-time setup ask. It does not install anything in this test."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import intent
import welcome

assert welcome.needs_welcome(False, None, 0, 0)
assert not welcome.needs_welcome(True, None, 0, 0)
assert not welcome.needs_welcome(False, None, 1, 0)
assert not welcome.needs_welcome(False, None, 0, 2)
assert not welcome.needs_welcome(False, "asked", 0, 0)
assert not welcome.needs_welcome(False, "done", 0, 0)
msg = welcome.text(5, 100)
assert "Set up Clip Farmer on this PC?" in msg
assert "5 credits" in msg
assert "refills" in msg
assert "unless you press Set up" in msg
assert "Paid plans can come later" in msg
assert intent.is_short_command("set up this pc") == "setup"
print("welcome checks passed")
