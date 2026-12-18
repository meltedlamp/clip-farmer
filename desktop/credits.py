r"""Clip Farmer credits ("tokens"): a daily free allowance per profile.

users\NAME\credits.json   {"balance", "last_refill", "last_seen", "sig"}   (HMAC-signed)
users\NAME\ledger.jsonl   append-only, each line HMAC-chained to the previous one
data\admin_config.json    owner-only: daily refill, cap, cost table, study cap, server mode flag
.cf_install_secret        per-install HMAC key (next to this file, outside users\; never printed)

Local-only = bypassable by someone who edits files AND the secret. The server-backed mode (Supabase table +
RPC, see website_credits.sql) is implemented client-side below but switched off until the website is live.
No payments: 'plans' is a placeholder only."""
import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
SECRET_FILE = HERE / ".cf_install_secret"
ADMIN_FILE = HERE / "data" / "admin_config.json"
DEFAULT_ADMIN = {
    "daily_refill": 100, "cap": 150,
    "costs": {"chat_message": 1, "analysis_per_min": 2, "render_clip": 10, "upload": 5, "style_study": 5,
              "trend_check": 1, "edit": 2, "pc_setup": 5},
    "study_free_daily": 50, "server_mode": False, "server_url": "", "server_anon_key": "",
    "plans": [{"name": "Free", "daily": 100, "price": None, "note": "placeholder - no payments"}],
}


class OutOfCredits(Exception):
    def __init__(self, need, have, refill_at):
        self.need, self.have, self.refill_at = need, have, refill_at
        super().__init__(f"Not enough credits: this needs {need}, you have {have}. Free refill at {refill_at:%H:%M} ({_until(refill_at)}).")


def _until(t):
    s = max(0, int((t - datetime.now()).total_seconds()))
    return f"in {s // 3600}h {s % 3600 // 60}m"


def _secret():
    if not SECRET_FILE.exists():
        SECRET_FILE.write_bytes(secrets.token_bytes(32))
        try:
            os.chmod(SECRET_FILE, 0o600)
        except OSError:
            pass
    return SECRET_FILE.read_bytes()


def _sig(obj):
    body = json.dumps({k: v for k, v in obj.items() if k != "sig"}, sort_keys=True).encode()
    return hmac.new(_secret(), body, hashlib.sha256).hexdigest()


def admin():
    try:
        a = json.loads(ADMIN_FILE.read_text(encoding="utf-8"))
    except Exception:
        a = {}
    out = json.loads(json.dumps(DEFAULT_ADMIN))
    for k, v in a.items():
        if k == "costs" and isinstance(v, dict):
            out["costs"].update({ck: int(cv) for ck, cv in v.items() if ck in out["costs"]})
        elif k in out:
            out[k] = v
    return out


def set_admin(user, changes):
    if not user.owner:
        raise PermissionError("only the owner can change credit settings")
    a = admin()
    for k, v in (changes or {}).items():
        if k in ("daily_refill", "cap", "study_free_daily"):
            a[k] = max(0, min(int(v), 100000))
        elif k == "costs" and isinstance(v, dict):
            for ck, cv in v.items():
                if ck in a["costs"]:
                    a["costs"][ck] = max(0, min(int(cv), 1000))
    a["cap"] = max(a["cap"], a["daily_refill"])
    ADMIN_FILE.parent.mkdir(parents=True, exist_ok=True)
    ADMIN_FILE.write_text(json.dumps(a, indent=1), encoding="utf-8")
    return a


REGISTRY = HERE / "data" / ".credits_registry.json"      # outside users\ : which profiles already got a welcome refill


def _registry():
    try:
        r = json.loads(REGISTRY.read_text(encoding="utf-8"))
        if hmac.compare_digest(r.get("sig", ""), _sig(r)):
            return r
    except Exception:
        pass
    return {"users": []}


def _registry_has(name):
    return name.lower() in _registry().get("users", [])


def _registry_add(name):
    r = _registry()
    if name.lower() not in r["users"]:
        r["users"].append(name.lower())
    r = {"users": r["users"]}
    r["sig"] = _sig(r)
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY.write_text(json.dumps(r), encoding="utf-8")


class Wallet:
    def __init__(self, user):
        self.user = user
        self.file = user.dir / "credits.json"
        self.ledger = user.dir / "ledger.jsonl"

    @property
    def unlimited(self):
        return bool(self.user.owner)

    def _load(self):
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
        except Exception:
            d = None
        a = admin()
        if not d:
            rows = self._ledger_rows()
            if rows and self._ledger_ok():
                # credits.json was deleted: rebuild it from the signed ledger instead of giving a new welcome refill
                last = rows[-1]
                refills = [r for r in rows if r.get("what") in ("refill", "welcome")]
                d = {"balance": int(last.get("balance") or 0), "last_seen": time.time(),
                     "last_refill": (refills[-1]["at"][:10] if refills else datetime.now().strftime("%Y-%m-%d"))}
                self._save(d, note="credits file was missing - restored from the ledger", delta=0)
                return d
            if rows or _registry_has(self.user.name):
                d = {"balance": 0, "last_refill": datetime.now().strftime("%Y-%m-%d"), "last_seen": time.time(), "tampered": True}
                self._save(d, note="credits files were removed - balance reset (refills again tomorrow)", delta=0)
                return d
            d = {"balance": a["daily_refill"], "last_refill": datetime.now().strftime("%Y-%m-%d"), "last_seen": time.time()}
            self._save(d, note="welcome refill", delta=a["daily_refill"], what="welcome")
            _registry_add(self.user.name)
            return d
        if not hmac.compare_digest(d.get("sig", ""), _sig(d)) or not self._ledger_ok():
            if not self._ledger_ok():               # keep the broken ledger for the owner to look at, start a clean one
                try:
                    self.ledger.replace(self.ledger.with_name(f"ledger.tampered.{int(time.time())}.jsonl"))
                except OSError:
                    pass
            d = {"balance": 0, "last_refill": datetime.now().strftime("%Y-%m-%d"), "last_seen": time.time(), "tampered": True}
            self._save(d, note="credits file or ledger was edited by hand - balance reset (refills again tomorrow)", delta=0)
        if not _registry_has(self.user.name):
            _registry_add(self.user.name)
        return d

    def _ledger_rows(self):
        rows = []
        try:
            for ln in self.ledger.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    rows.append(json.loads(ln))
        except OSError:
            pass
        return rows

    def _ledger_ok(self):
        prev = ""
        for r in self._ledger_rows():
            body = {k: v for k, v in r.items() if k != "h"}
            want = hmac.new(_secret(), (prev + json.dumps(body, sort_keys=True)).encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(r.get("h", ""), want):
                return False
            prev = r["h"]
        return True

    def _append_ledger(self, row):
        rows = self._ledger_rows()
        prev = rows[-1]["h"] if rows else ""
        row = dict(row)
        row["h"] = hmac.new(_secret(), (prev + json.dumps(row, sort_keys=True)).encode(), hashlib.sha256).hexdigest()
        with open(self.ledger, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")

    def _save(self, d, note=None, delta=0, what=None):
        d = {k: v for k, v in d.items() if k != "sig"}
        if note is not None:
            self._append_ledger({"at": datetime.now().isoformat(timespec="seconds"), "delta": delta, "what": what or "info",
                                 "note": note, "balance": d["balance"]})
        d["sig"] = _sig(d)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        tmp.replace(self.file)

    def _refill(self, d):
        a = admin()
        now = time.time()
        today = datetime.now().strftime("%Y-%m-%d")
        if now + 120 < float(d.get("last_seen", 0)):
            d["clock_rollback"] = True              # clock moved backwards: no refill until time catches up
            self._save(d)
            return d
        d["last_seen"] = max(now, float(d.get("last_seen", 0)))
        if d.get("last_refill", "") < today and not d.get("clock_rollback_hold"):
            add = max(0, min(a["daily_refill"], a["cap"] - d["balance"]))
            d["balance"] += add
            d["last_refill"] = today
            d.pop("tampered", None)
            d.pop("clock_rollback", None)
            self._save(d, note=f"daily refill (+{add}, cap {a['cap']})", delta=add, what="refill")
        else:
            self._save(d)
        return d

    def refill_at(self):
        return datetime.combine(datetime.now().date() + timedelta(days=1), datetime.min.time())

    def status(self):
        if self.unlimited:
            return {"unlimited": True, "balance": None, "daily": admin()["daily_refill"], "refill_at": None,
                    "refill_in": None, "role": "owner/admin"}
        d = self._refill(self._load())
        r = self.refill_at()
        return {"unlimited": False, "balance": d["balance"], "daily": admin()["daily_refill"], "cap": admin()["cap"],
                "refill_at": r.isoformat(timespec="minutes"), "refill_in": _until(r), "tampered": d.get("tampered", False),
                "clock_rollback": d.get("clock_rollback", False)}

    def estimate(self, kind, n=1, minutes=0):
        c = admin()["costs"]
        if kind == "clip_job":
            return int(c["analysis_per_min"] * max(1, round(minutes)) + c["render_clip"] * n + c["trend_check"])
        return int(c.get(kind, 1) * n)

    def can(self, amount):
        if self.unlimited:
            return True
        return self.status()["balance"] >= amount

    def spend(self, amount, what, note=""):
        amount = int(amount)
        if self.unlimited or amount <= 0:
            if self.unlimited:
                self._append_ledger({"at": datetime.now().isoformat(timespec="seconds"), "delta": 0, "what": what,
                                     "note": (note + " (owner: unlimited)").strip(), "balance": None, "would_cost": amount})
            return True
        if SERVER.enabled():
            return SERVER.spend(self.user, amount, what)
        d = self._refill(self._load())
        if d["balance"] < amount:
            raise OutOfCredits(amount, d["balance"], self.refill_at())
        d["balance"] -= amount
        self._save(d, note=note or what, delta=-amount, what=what)
        return True

    def refund(self, amount, what, note=""):
        if self.unlimited or amount <= 0:
            return
        d = self._refill(self._load())
        d["balance"] += int(amount)
        self._save(d, note=note or f"refund: {what}", delta=int(amount), what="refund")

    def grant(self, by_user, amount, note="admin grant"):
        if not by_user.owner:
            raise PermissionError("only the owner/admin can grant credits")
        d = self._refill(self._load())
        d["balance"] = max(0, d["balance"] + int(amount))
        self._save(d, note=f"{note} by {by_user.name}", delta=int(amount), what="grant")
        return d["balance"]

    def history(self, n=60):
        rows = self._ledger_rows()[-n:]
        return [{k: r.get(k) for k in ("at", "delta", "what", "note", "balance", "would_cost")} for r in reversed(rows)]


class ServerCredits:
    """Website-backed credits (Supabase RPC). Off until admin_config server_mode=true AND the website is live."""

    def enabled(self):
        a = admin()
        return bool(a.get("server_mode") and a.get("server_url") and a.get("server_anon_key"))

    def _rpc(self, fn, body, token):
        import urllib.request
        a = admin()
        req = urllib.request.Request(a["server_url"].rstrip("/") + f"/rest/v1/rpc/{fn}", data=json.dumps(body).encode(),
                                     headers={"apikey": a["server_anon_key"], "Authorization": f"Bearer {token}",
                                              "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode() or "null")

    def spend(self, user, amount, what):
        tok = (getattr(user, "web_token", None) or "")
        if not tok:
            raise PermissionError("log in with your Clip Farmer website account to use server credits")
        res = self._rpc("cf_spend_credits", {"p_amount": int(amount), "p_what": str(what)[:40]}, tok)
        if not res or not res.get("ok"):
            raise OutOfCredits(amount, (res or {}).get("balance", 0), datetime.now() + timedelta(hours=1))
        return True


SERVER = ServerCredits()
