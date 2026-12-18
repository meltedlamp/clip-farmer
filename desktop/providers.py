"""Clip Farmer provider layer: one OpenAI-compatible chat + tool-calling interface over every free option.

Providers come from providers.json (order + models). A provider is used only when its key is in .env
(Ollama: only when it is running on this PC). On 429 / quota / auth / network / server errors the chain
moves to the next model or provider automatically. Keys are never printed: every error text is redacted."""
import json
import os
import random
import re
import string
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent

KEY_ENVS = ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "CEREBRAS_API_KEY", "GITHUB_TOKEN",
            "MISTRAL_API_KEY", "SAMBANOVA_API_KEY", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID")


def redact(text):
    s = str(text)
    for k in KEY_ENVS:
        v = os.environ.get(k, "")
        if v and len(v) > 6:
            s = s.replace(v, "***")
    s = re.sub(r"(AIza[0-9A-Za-z_\-]{10,}|gsk_[0-9A-Za-z]{10,}|sk-or-[0-9A-Za-z\-_]{10,}|sk-[0-9A-Za-z\-_]{16,}|"
               r"csk-[0-9A-Za-z]{10,}|github_pat_[0-9A-Za-z_]{10,}|gh[pousr]_[0-9A-Za-z]{10,})", "***", s)
    s = re.sub(r"(Bearer |api[_-]?key[=:]\s*)[A-Za-z0-9_\-\.]{10,}", r"\1***", s, flags=re.I)
    return s


def new_call_id():
    """9 alphanumeric chars: accepted by every provider (Mistral requires exactly this shape)."""
    return "".join(random.choice(string.ascii_letters + string.digits) for _ in range(9))


class AllProvidersFailed(Exception):
    pass


def load_config(path=None):
    p = Path(path or HERE / "providers.json")
    return json.loads(p.read_text(encoding="utf-8"))


def ollama_models(base_url):
    """Installed Ollama model names, or None when Ollama is not running."""
    root = base_url.split("/v1")[0].rstrip("/")
    try:
        with urllib.request.urlopen(root + "/api/tags", timeout=3) as r:
            d = json.loads(r.read().decode("utf-8"))
        return [m.get("name", "") for m in d.get("models", [])]
    except Exception:
        return None


def _ollama_has(installed, model):
    names = set(installed)
    return model in names or (":" not in model and model + ":latest" in names)


class Provider:
    def __init__(self, name, spec):
        self.name = name
        self.label = spec.get("label", name)
        self.base_url_template = spec["base_url"]
        self.needs_env = list(spec.get("needs_env") or [])
        self.key_env = spec.get("key_env") or ""
        self.models = list(spec.get("models") or [])
        self.timeout = float(spec.get("timeout", 120))
        self.max_history_chars = int(spec.get("max_history_chars", 40000))
        self.enabled = spec.get("enabled", True)
        self.extra_body = spec.get("extra_body") or {}
        self._client = None
        self.dead_models = set()
        self.cooldown_until = 0.0
        self.disabled_reason = ""

    @property
    def base_url(self):
        """base_url with {ENV_NAME} filled in from .env (e.g. the Cloudflare account id)."""
        return re.sub(r"\{([A-Z][A-Z0-9_]*)\}", lambda m: os.environ.get(m.group(1), "").strip(), self.base_url_template)

    @property
    def is_local(self):
        return self.name == "ollama"

    def key(self):
        return os.environ.get(self.key_env, "").strip() if self.key_env else "ollama"

    def availability(self):
        """(ok, reason). Never includes the key."""
        if not self.enabled:
            return False, "turned off in providers.json"
        if self.disabled_reason:
            return False, self.disabled_reason
        if self.is_local:
            inst = ollama_models(self.base_url)
            if inst is None:
                return False, "Ollama is not running (start the Ollama app)"
            have = [m for m in self.models if _ollama_has(inst, m)]
            if not have:
                return False, "no model pulled yet (run setup_clipfarmer.bat)"
            self.models = have
            return True, "running, models: " + ", ".join(have)
        if not self.key():
            return False, f"no {self.key_env} in .env"
        missing = [e for e in self.needs_env if not os.environ.get(e, "").strip()]
        if missing:
            return False, f"no {', '.join(missing)} in .env"
        return True, f"key found ({self.key_env})"

    def client(self):
        if self._client is None:
            from openai import OpenAI
            headers = {}
            if self.name == "openrouter":
                headers = {"HTTP-Referer": "https://localhost/clipfarmer", "X-Title": "Clip Farmer"}
            self._client = OpenAI(base_url=self.base_url, api_key=self.key(), timeout=self.timeout, max_retries=0,
                                  default_headers=headers or None)
        return self._client


def _msg_chars(m):
    n = len(m.get("content") or "")
    for tc in m.get("tool_calls") or []:
        n += len(tc["function"].get("arguments") or "") + 30
    return n


def prepare_messages(messages, provider):
    """Copy the history in a shape this provider accepts, trimmed to its size budget.
    Provider-specific extras on tool calls (e.g. Gemini thought signatures) are only sent back to the
    provider that produced them."""
    out = []
    for m in messages:
        mm = {"role": m["role"], "content": m.get("content") if m.get("content") is not None else ""}
        if m.get("tool_calls"):
            tcs = []
            for tc in m["tool_calls"]:
                t = {"id": tc["id"], "type": "function",
                     "function": {"name": tc["function"]["name"], "arguments": tc["function"].get("arguments") or "{}"}}
                if tc.get("_origin") == provider.name and tc.get("_extra"):
                    t.update(tc["_extra"])
                tcs.append(t)
            mm["tool_calls"] = tcs
        if m["role"] == "tool":
            mm["tool_call_id"] = m["tool_call_id"]
            if m.get("name"):
                mm["name"] = m["name"]
        out.append(mm)
    budget = provider.max_history_chars
    sys_msgs = [m for m in out[:1] if m["role"] == "system"]
    rest = out[len(sys_msgs):]
    total = sum(_msg_chars(m) for m in out)
    # drop the oldest turns (whole user->assistant->tool groups) until it fits; keep the latest user turn
    while total > budget and len(rest) > 2:
        cut = 1
        while cut < len(rest) and rest[cut]["role"] != "user":
            cut += 1
        if cut >= len(rest):
            break
        total -= sum(_msg_chars(m) for m in rest[:cut])
        rest = rest[cut:]
    # shrink very long tool results if still too big
    if total > budget:
        for m in rest:
            if m["role"] == "tool" and len(m["content"]) > 1500:
                m["content"] = m["content"][:1500] + " ...(cut)"
    return sys_msgs + rest


TEXT_CALL_RES = [
    re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S),
    re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S),
    re.compile(r"^\s*(\{\s*\"name\"\s*:.*\})\s*$", re.S),
]


def parse_text_tool_calls(content, tool_names):
    """Small local models sometimes write the tool call as JSON text instead of a real tool call."""
    if not content or "{" not in content:
        return []
    found = []
    for rx in TEXT_CALL_RES:
        for blob in rx.findall(content):
            try:
                d = json.loads(blob)
            except Exception:
                continue
            name = d.get("name") or d.get("tool") or d.get("function")
            args = d.get("arguments", d.get("parameters", d.get("args", {})))
            if isinstance(name, dict):
                args = name.get("arguments", args)
                name = name.get("name")
            if name in tool_names:
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except Exception:
                        args = {}
                found.append({"name": name, "arguments": json.dumps(args or {})})
        if found:
            break
    return found


class ProviderChain:
    def __init__(self, config_path=None, force=None, log=print):
        cfg = load_config(config_path)
        self.log = log
        specs = cfg.get("providers", {})
        order = [n for n in cfg.get("order", list(specs)) if n in specs]
        order += [n for n in specs if n not in order]
        if force:
            if force not in specs:
                raise SystemExit(f"Unknown provider '{force}'. Choose one of: {', '.join(order)}")
            order = [force]
        self.providers = [Provider(n, specs[n]) for n in order]
        self.current = None          # sticky: keep using what worked
        self.last_model = None

    def status(self):
        rows = []
        for p in self.providers:
            ok, why = p.availability()
            rows.append((p.name, p.label, ok, why))
        return rows

    def usable(self):
        out = []
        for p in self.providers:
            ok, _ = p.availability()
            if ok and time.time() >= p.cooldown_until:
                out.append(p)
        return out

    def chat(self, messages, tools, tool_names):
        """Returns (assistant_message_dict, provider_name, model)."""
        import openai
        cands = self.usable()
        if self.current and self.current in cands:
            cands.remove(self.current)
            cands.insert(0, self.current)
        if not cands:
            raise AllProvidersFailed("No AI provider is available. Start the Ollama app (or run setup_clipfarmer.bat), "
                                     "or ask a parent to add a free key to clipfarmer\\.env (see CLIPFARMER_README.txt).")
        errors = []
        for p in cands:
            for model in [m for m in p.models if m not in p.dead_models]:
                try:
                    kw = dict(model=model, messages=prepare_messages(messages, p), tools=tools,
                              tool_choice="auto", temperature=0.2)
                    if p.is_local:
                        kw["max_tokens"] = 700
                    else:
                        kw["max_tokens"] = 2000
                    if p.extra_body:
                        kw["extra_body"] = p.extra_body
                    t0 = time.time()
                    resp = p.client().chat.completions.create(**kw)
                    took = time.time() - t0
                    if not resp.choices:
                        raise RuntimeError("empty response")
                    msg = resp.choices[0].message
                    out = {"role": "assistant", "content": msg.content or ""}
                    tcs = []
                    for tc in msg.tool_calls or []:
                        raw = tc.model_dump(exclude_none=True) if hasattr(tc, "model_dump") else {}
                        extra = {k: v for k, v in raw.items() if k not in ("id", "type", "function", "index")}
                        tcs.append({"id": new_call_id(), "type": "function",
                                    "function": {"name": tc.function.name, "arguments": tc.function.arguments or "{}"},
                                    "_origin": p.name, "_extra": extra})
                    if not tcs:
                        for t in parse_text_tool_calls(out["content"], tool_names):
                            tcs.append({"id": new_call_id(), "type": "function", "function": t, "_origin": p.name})
                        if tcs:
                            out["content"] = ""
                    if tcs:
                        out["tool_calls"] = tcs
                    if self.current is not p or self.last_model != model:
                        self.log(f"   [AI] using {p.label} - {model}")
                    self.current, self.last_model = p, model
                    out["_took"] = took
                    return out, p.name, model
                except openai.RateLimitError as ex:
                    errors.append(f"{p.name}/{model}: rate limit or quota used up")
                    p.cooldown_until = time.time() + 120
                    self.log(f"   [AI] {p.name} hit its free limit, switching...")
                    break
                except (openai.AuthenticationError, openai.PermissionDeniedError) as ex:
                    errors.append(f"{p.name}: key rejected ({getattr(ex, 'status_code', '')})")
                    p.disabled_reason = "key rejected - check .env"
                    self.log(f"   [AI] {p.name} key was rejected, switching...")
                    break
                except (openai.NotFoundError, openai.BadRequestError, openai.UnprocessableEntityError) as ex:
                    body = redact(getattr(ex, "message", ex))[:160]
                    if re.search(r"credit|billing|quota|payment|insufficient", body, re.I):
                        errors.append(f"{p.name}: {body}")
                        p.cooldown_until = time.time() + 3600
                        break
                    errors.append(f"{p.name}/{model}: {body}")
                    p.dead_models.add(model)
                    self.log(f"   [AI] {p.name} model {model} not usable, trying next...")
                    continue
                except (openai.APIConnectionError, openai.APITimeoutError) as ex:
                    errors.append(f"{p.name}: network/timeout")
                    p.cooldown_until = time.time() + 60
                    self.log(f"   [AI] {p.name} did not answer in time, switching...")
                    break
                except openai.APIStatusError as ex:
                    code = getattr(ex, "status_code", 0)
                    errors.append(f"{p.name}/{model}: HTTP {code} {redact(getattr(ex, 'message', ''))[:120]}")
                    if code == 402:
                        p.cooldown_until = time.time() + 3600
                    else:
                        p.cooldown_until = time.time() + 60
                    self.log(f"   [AI] {p.name} error {code}, switching...")
                    break
                except Exception as ex:
                    errors.append(f"{p.name}/{model}: {type(ex).__name__}: {redact(ex)[:120]}")
                    p.cooldown_until = time.time() + 30
                    break
        if self.current and self.current.cooldown_until > time.time():
            self.current = None
        raise AllProvidersFailed("Every AI provider failed this time:\n  - " + "\n  - ".join(errors))
