"""Optional free LLMs. Every provider is OpenAI-compatible; none is required.

Set any of these server secrets to turn one on (first one that works wins):
  GROQ_API_KEY, CEREBRAS_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY, HF_TOKEN
Models can be overridden with <PROVIDER>_MODEL, e.g. GROQ_MODEL.
"""
import json
import logging
import os
import re

import httpx

from . import config

log = logging.getLogger("clipfarmer.llm")

PROVIDERS = [
    ("groq", "GROQ_API_KEY", "https://api.groq.com/openai/v1/chat/completions", "llama-3.1-8b-instant"),
    ("cerebras", "CEREBRAS_API_KEY", "https://api.cerebras.ai/v1/chat/completions", "llama3.1-8b"),
    ("gemini", "GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "gemini-2.0-flash"),
    ("openrouter", "OPENROUTER_API_KEY", "https://openrouter.ai/api/v1/chat/completions", "meta-llama/llama-3.3-70b-instruct:free"),
    ("huggingface", "HF_TOKEN", "https://router.huggingface.co/v1/chat/completions", "meta-llama/Llama-3.1-8B-Instruct"),
]


def configured() -> list[str]:
    return [name for name, env, _, _ in PROVIDERS if os.environ.get(env)]


def available() -> bool:
    return bool(configured())


def _extract_json(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, flags=re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                return None
    return None


def chat_json(system: str, user: str, max_tokens: int = 400):
    """Return (parsed_json, provider_name) or (None, None). Never raises."""
    for name, env, url, default_model in PROVIDERS:
        key = os.environ.get(env)
        if not key:
            continue
        model = os.environ.get(f"{name.upper()}_MODEL", default_model)
        try:
            r = httpx.post(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "temperature": 0.2,
                    "max_tokens": max_tokens,
                },
                timeout=config.LLM_TIMEOUT,
            )
            if r.status_code != 200:
                log.warning("llm %s http %s: %s", name, r.status_code, r.text[:200])
                continue
            content = r.json()["choices"][0]["message"]["content"]
            data = _extract_json(content or "")
            if data is not None:
                return data, name
        except Exception as e:  # network, quota, bad json: just try the next one
            log.warning("llm %s failed: %s", name, e)
    return None, None
