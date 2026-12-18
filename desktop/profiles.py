r"""Clip Farmer user profiles: sign up / log in / log out, and a private folder per person.

  users\<name>\profile.json       salted password hash (never the password), session hash, lock info
  users\<name>\channels.json      that user's YouTube channels (empty for a new user)
  users\<name>\.env               that user's own AI keys (empty template)
  users\<name>\history.jsonl      one line per prompt this user ran
  users\<name>\data\              log, candidates, uploads list
  users\<name>\clipper_data\      ready / work / preview / screens (their clips and Shorts)
  users\<name>\token_youtube_<channel>.json , client_secret_<channel>.json   that user's YouTube sign-ins

The user "melted" is the owner. Their files stay exactly where they were (channels.json, .env, data\,
uploader\clipper_data, token_youtube.json); only users\melted\profile.json + history.jsonl are new.

Passwords: scrypt (or PBKDF2-SHA256 600k if scrypt is missing) with a random salt. Passwords are read with
getpass, never printed, logged, or stored. Nothing here reads, copies, moves or prints client_secret*.json
or token*.json - it only builds their paths.
"""
import base64
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent                      # ...\uploader
USERS = HERE / "users"
SESSION = HERE / ".session.json"
SESSION_DAYS = 7
OWNER = "melted"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,23}$")
CH_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,23}$")
RESERVED = {"con", "prn", "aux", "nul", "com1", "com2", "com3", "com4", "com5", "com6", "com7", "com8", "com9",
            "lpt1", "lpt2", "lpt3", "lpt4", "lpt5", "lpt6", "lpt7", "lpt8", "lpt9", "admin", "root", "system", "guest"}
MIN_PW = 8
MAX_FAILS = 5
LOCK_SECONDS = 60
SCRYPT = dict(n=2 ** 15, r=8, p=1)
PBKDF2_ITERS = 600_000

ENV_FALLBACK = ["GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "SAMBANOVA_API_KEY", "CLOUDFLARE_API_TOKEN",
                "CLOUDFLARE_ACCOUNT_ID", "CEREBRAS_API_KEY", "GITHUB_TOKEN", "MISTRAL_API_KEY"]


class UserError(Exception):
    pass


# ---------------------------------------------------------------- password hashing
def _b64(b):
    return base64.b64encode(b).decode("ascii")


def _unb64(s):
    return base64.b64decode(s.encode("ascii"))


def hash_password(password, salt=None, algo=None, params=None):
    salt = salt or secrets.token_bytes(16)
    if algo is None:
        algo = "scrypt" if hasattr(hashlib, "scrypt") else "pbkdf2"
    if algo == "scrypt":
        p = params or SCRYPT
        try:
            h = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=p["n"], r=p["r"], p=p["p"],
                               maxmem=256 * 1024 * 1024, dklen=32)
            return {"algo": "scrypt", "n": p["n"], "r": p["r"], "p": p["p"], "salt": _b64(salt), "hash": _b64(h)}
        except (ValueError, AttributeError, MemoryError):
            if params:
                raise
            algo = "pbkdf2"
    iters = (params or {}).get("iters", PBKDF2_ITERS)
    h = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters, dklen=32)
    return {"algo": "pbkdf2", "iters": iters, "salt": _b64(salt), "hash": _b64(h)}


def verify_password(password, rec):
    try:
        got = hash_password(password, salt=_unb64(rec["salt"]), algo=rec["algo"], params=rec)
        return hmac.compare_digest(_unb64(got["hash"]), _unb64(rec["hash"]))
    except Exception:
        return False


def check_new_password(pw):
    if len(pw) < MIN_PW:
        raise UserError(f"password must be at least {MIN_PW} characters")
    if pw.strip() != pw or pw.lower() in ("password", "12345678", "123456789", "qwertyui", "melted123"):
        raise UserError("pick a stronger password (no spaces at the ends, not a common one)")


# ---------------------------------------------------------------- files
def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(path) + ".tmp"
    Path(tmp).write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def valid_name(name):
    n = (name or "").strip().lower()
    if not NAME_RE.match(n):
        raise UserError("username: 2-24 characters, letters/numbers/_/- only, start with a letter or number")
    if n in RESERVED and n != OWNER:
        raise UserError("that username is reserved, pick another")
    return n


def valid_channel(name):
    n = (name or "").strip().lower()
    if not CH_RE.match(n):
        raise UserError("channel name: 1-24 characters, letters/numbers/_/- only")
    return n


def user_dir(name):
    return USERS / valid_name(name)


def exists(name):
    try:
        return (user_dir(name) / "profile.json").exists()
    except UserError:
        return False


def list_users():
    out = []
    if USERS.exists():
        for d in sorted(USERS.iterdir()):
            if d.is_dir() and (d / "profile.json").exists():
                out.append(d.name)
    return out


def _env_template():
    keys, lines = [], []
    ex = HERE / ".env.example"
    try:
        for ln in ex.read_text(encoding="utf-8-sig").splitlines():
            m = re.match(r"^\s*([A-Z][A-Z0-9_]*)\s*=", ln)
            if m:
                lines.append(m.group(1) + "=")          # never copy a value, only the name
            else:
                lines.append(ln)
        keys = lines
    except Exception:
        pass
    if not any("=" in ln for ln in keys):
        keys = ["# Your own Clip Farmer AI keys. Paste a key after the = sign. Never share this file."] + [k + "=" for k in ENV_FALLBACK]
    return "\n".join(keys) + "\n"


def ensure_owner():
    """Create the 'melted' profile for the existing setup. Moves/copies/reads nothing."""
    d = USERS / OWNER
    pf = d / "profile.json"
    if pf.exists():
        return
    d.mkdir(parents=True, exist_ok=True)
    _write_json(pf, {"username": OWNER, "created": datetime.now().isoformat(timespec="seconds"), "owner": True,
                     "legacy": True, "password": None, "session_hash": None, "fails": 0, "locked_until": 0})
    (d / "history.jsonl").touch()


def create_user(name, password):
    n = valid_name(name)
    if n == OWNER:
        raise UserError("'melted' is the owner profile; log in to it instead")
    if exists(n):
        raise UserError(f"user '{n}' already exists")
    check_new_password(password)
    d = USERS / n
    d.mkdir(parents=True, exist_ok=True)
    for sub in ("data", "clipper_data/ready", "clipper_data/work", "clipper_data/preview", "clipper_data/screens"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    _write_json(d / "channels.json", {"default": None, "channels": {}})
    (d / ".env").write_text(_env_template(), encoding="utf-8")
    (d / "history.jsonl").touch()
    _write_json(d / "profile.json", {"username": n, "created": datetime.now().isoformat(timespec="seconds"), "owner": False,
                                     "legacy": False, "password": hash_password(password), "session_hash": None,
                                     "fails": 0, "locked_until": 0})
    return n


def delete_user(name, password):
    n = valid_name(name)
    if n == OWNER:
        raise UserError("the owner profile 'melted' cannot be deleted")
    prof = _read_json(user_dir(n) / "profile.json")
    if not prof:
        raise UserError("no such user")
    if not verify_password(password, prof.get("password") or {}):
        raise UserError("wrong password")
    root = USERS.resolve()
    target = (USERS / n).resolve()
    if target.parent != root:
        raise UserError("refusing to delete outside the users folder")
    shutil.rmtree(target)
    s = _read_json(SESSION, {})
    if s.get("user") == n:
        _clear_session()
    return n


# ---------------------------------------------------------------- the User object
class User:
    def __init__(self, name):
        self.name = valid_name(name)
        self.dir = USERS / self.name
        prof = _read_json(self.dir / "profile.json", {}) or {}
        self.owner = bool(prof.get("owner"))
        self.legacy = bool(prof.get("legacy"))

    # where this user's things live. The owner keeps the original places.
    @property
    def channels_file(self):
        return HERE / "channels.json" if self.legacy else self.dir / "channels.json"

    @property
    def env_file(self):
        return HERE / ".env" if self.legacy else self.dir / ".env"

    @property
    def data_dir(self):
        return HERE / "data" if self.legacy else self.dir / "data"

    @property
    def clip_dir(self):
        """None = keep the uploader's own clipper_data (owner)."""
        return None if self.legacy else self.dir / "clipper_data"

    @property
    def history_file(self):
        return self.dir / "history.jsonl"

    def rel_to_uploader(self, filename):
        """Path string relative to the uploader folder, the form YT_TOKEN_FILE / YT_CLIENT_FILE expect."""
        p = (self.dir / filename).resolve()
        try:
            return str(p.relative_to(BASE.resolve()))
        except ValueError:
            return str(p)

    def add_channel(self, name):
        """Add (or return) a channel in THIS user's channels.json using their own token/client file names."""
        if self.legacy:
            raise UserError("the owner profile uses channels.json")
        n = valid_channel(name)
        cj = _read_json(self.channels_file, {"default": None, "channels": {}})
        chs = cj.setdefault("channels", {})
        if n not in chs:
            chs[n] = {"token_file": self.rel_to_uploader(f"token_youtube_{n}.json"),
                      "client_file": self.rel_to_uploader(f"client_secret_{n}.json"),
                      "daily_cap": 3, "uses_main_project": False}
        if not cj.get("default"):
            cj["default"] = n
        _write_json(self.channels_file, cj)
        return n

    def log_history(self, entry):
        entry = dict(entry)
        entry["ts"] = datetime.now().isoformat(timespec="seconds")
        try:
            with open(self.history_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def read_env(self):
        out = {}
        try:
            for ln in self.env_file.read_text(encoding="utf-8-sig").splitlines():
                m = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", ln)
                if m and not ln.lstrip().startswith("#"):
                    v = m.group(2)
                    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                        v = v[1:-1]
                    if v:
                        out[m.group(1)] = v
        except OSError:
            pass
        return out


# ---------------------------------------------------------------- login / session
def _prof(name):
    pf = USERS / valid_name(name) / "profile.json"
    p = _read_json(pf)
    if p is None:
        raise UserError("no such user (sign up with  --signup )")
    return pf, p


def _clear_session():
    try:
        SESSION.unlink()
    except OSError:
        pass


def _start_session(name, prof_path, prof):
    tok = secrets.token_urlsafe(32)
    prof["session_hash"] = hashlib.sha256(tok.encode()).hexdigest()
    prof["fails"] = 0
    prof["locked_until"] = 0
    prof["last_login"] = datetime.now().isoformat(timespec="seconds")
    _write_json(prof_path, prof)
    _write_json(SESSION, {"user": name, "token": tok, "created": time.time(),
                          "expires": time.time() + SESSION_DAYS * 86400})


def current_user():
    """The logged-in User, or None (no session, expired, or tampered)."""
    s = _read_json(SESSION)
    if not isinstance(s, dict):
        return None
    try:
        if float(s.get("expires", 0)) < time.time():
            _clear_session()
            return None
        pf, prof = _prof(s.get("user", ""))
        want = prof.get("session_hash")
        have = hashlib.sha256(str(s.get("token", "")).encode()).hexdigest()
        if not want or not hmac.compare_digest(want, have):
            return None
        return User(prof["username"])
    except Exception:
        return None


def session_expiry():
    s = _read_json(SESSION) or {}
    try:
        return datetime.fromtimestamp(float(s["expires"]))
    except Exception:
        return None


def login(name, password, new_password=None):
    """Check the password and start a session. For an owner profile with no password yet, `password` is
    ignored and new_password becomes the password (first login, no default password)."""
    ensure_owner()
    n = valid_name(name)
    pf, prof = _prof(n)
    if prof.get("password") is None:
        if new_password is None:
            raise UserError("NEEDS_FIRST_PASSWORD")
        check_new_password(new_password)
        prof["password"] = hash_password(new_password)
        _start_session(n, pf, prof)
        return User(n)
    if time.time() < float(prof.get("locked_until", 0)):
        raise UserError(f"too many wrong passwords; wait {int(prof['locked_until'] - time.time()) + 1}s and try again")
    if not verify_password(password, prof["password"]):
        prof["fails"] = int(prof.get("fails", 0)) + 1
        if prof["fails"] >= MAX_FAILS:
            prof["locked_until"] = time.time() + LOCK_SECONDS
            prof["fails"] = 0
        _write_json(pf, prof)
        raise UserError("wrong username or password")
    _start_session(n, pf, prof)
    return User(n)


def needs_first_password(name):
    ensure_owner()
    try:
        return _prof(valid_name(name))[1].get("password") is None
    except UserError:
        return False


def logout():
    s = _read_json(SESSION) or {}
    who = s.get("user")
    if who:
        try:
            pf, prof = _prof(who)
            prof["session_hash"] = None
            _write_json(pf, prof)
        except Exception:
            pass
    _clear_session()
    return who


# ---------------------------------------------------------------- prompts
def read_password(prompt, stdin_mode=False, _lines=[]):
    """getpass normally. With stdin_mode (testing / scripts) read the next line of stdin instead."""
    if stdin_mode:
        if not _lines:
            _lines.extend(sys.stdin.read().splitlines())
        if not _lines:
            raise UserError("no password supplied on stdin")
        return _lines.pop(0)
    return getpass.getpass(prompt)


def ask_new_password(label, stdin_mode=False):
    p1 = read_password(f"  New password for {label} (min {MIN_PW} characters, hidden): ", stdin_mode)
    check_new_password(p1)
    if not stdin_mode:
        if read_password("  Type it again: ") != p1:
            raise UserError("the two passwords did not match")
    return p1


def interactive_signup(name=None, stdin_mode=False):
    name = name or input("  Choose a username: ").strip()
    n = valid_name(name)
    if n == OWNER:
        raise UserError("'melted' is the owner profile; use  --login --user melted")
    if exists(n):
        raise UserError(f"user '{n}' already exists - use --login")
    pw = ask_new_password(n, stdin_mode)
    create_user(n, pw)
    return login(n, pw)


def interactive_login(name=None, stdin_mode=False):
    ensure_owner()
    name = name or input("  Username: ").strip()
    n = valid_name(name)
    if not exists(n):
        raise UserError("no such user (sign up with  --signup )")
    if needs_first_password(n):
        print(f"  First login for '{n}': there is no default password. Choose one now.")
        pw = ask_new_password(n, stdin_mode)
        return login(n, "", new_password=pw)
    pw = read_password(f"  Password for {n} (hidden): ", stdin_mode)
    return login(n, pw)


def prompt_login_or_signup():
    ensure_owner()
    print("  Nobody is logged in.   1) log in    2) sign up (new profile)    q) quit")
    while True:
        c = input("  Choose 1, 2 or q: ").strip().lower()
        if c in ("1", "l", "login", "log in"):
            return interactive_login()
        if c in ("2", "s", "signup", "sign up"):
            return interactive_signup()
        if c in ("q", "quit", "exit"):
            return None
