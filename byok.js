/* Optional Bring-Your-Own-Key adapters for Clip Farmer.
   Pure JS + Web fetch so Cloudflare Pages Workers and Node tests share this file.
   Keys arrive only on request headers, are never stored, and are never copied into responses. */

export const BYOK_PROVIDER_HEADER = "x-cf-ai-provider";
export const BYOK_KEY_HEADER = "x-cf-ai-key";
export const BYOK_PROVIDERS = ["claude", "chatgpt", "gemini", "perplexity", "grok"];
export const BYOK_MODELS = {
  claude: "claude-haiku-4-5",
  chatgpt: "gpt-6-luna",
  gemini: "gemini-3.5-flash-lite",
  perplexity: "fast",
  grok: "grok-4.7"
};
export const BYOK_LABELS = {
  cloudflare: "Free (Cloudflare AI)",
  claude: "Claude",
  chatgpt: "ChatGPT",
  gemini: "Gemini",
  perplexity: "Perplexity",
  grok: "Grok"
};

const KEY_RE = /^[\x21-\x7e]{8,512}$/;
const TASK_BUCKET = {
  chat: "chat",
  rate: "rate",
  write: "swarm",
  gen_plan: "swarm",
  discover: "swarm",
  byok_test: "chat"
};

export function normalizeProvider(value) {
  const raw = String(value || "").trim().toLowerCase();
  if (raw === "openai" || raw === "gpt") return "chatgpt";
  if (raw === "anthropic") return "claude";
  if (raw === "google") return "gemini";
  if (raw === "xai" || raw === "x-ai") return "grok";
  if (raw === "cloudflare" || raw === "cf" || raw === "workers" || raw === "free") return "cloudflare";
  return BYOK_PROVIDERS.indexOf(raw) >= 0 ? raw : "";
}

export function taskBucket(task) {
  return TASK_BUCKET[task] || "swarm";
}

export function sanitizeKey(value) {
  const key = String(value || "").trim();
  return KEY_RE.test(key) ? key : "";
}

export function redactSecrets(value) {
  let text = String(value == null ? "" : value);
  text = text.replace(/(bearer\s+)[a-z0-9._\-+=\/]+/gi, "$1[redacted]");
  text = text.replace(/\b(sk-ant-|sk-proj-|sk-|xai-|pplx-|AIza)[A-Za-z0-9._\-]+/g, "[redacted-key]");
  text = text.replace(/(x-cf-ai-key|x-api-key|api[_-]?key|authorization)\s*[:=]\s*["']?[^"'&\s]+/gi, "$1=[redacted]");
  return text;
}

export function fallbackNote(provider) {
  const label = BYOK_LABELS[provider] || "your AI provider";
  return label + " didn't respond, so this used free Cloudflare AI.";
}

export function readByok(headers, task) {
  const get = (name) => {
    if (!headers) return "";
    if (typeof headers.get === "function") return headers.get(name) || "";
    return headers[name] || headers[name.toLowerCase()] || "";
  };
  const provider = normalizeProvider(get(BYOK_PROVIDER_HEADER));
  const key = sanitizeKey(get(BYOK_KEY_HEADER));
  if (!provider || provider === "cloudflare" || !key) {
    return { provider: "cloudflare", key: "", active: false, bucket: taskBucket(task) };
  }
  return { provider, key, active: true, bucket: taskBucket(task), failed: false };
}

function systemAndRest(messages) {
  const list = Array.isArray(messages) ? messages : [];
  const system = list.filter((m) => m && m.role === "system").map((m) => String(m.content || "")).join("\n");
  const rest = list.filter((m) => m && m.role !== "system").map((m) => ({
    role: m.role === "assistant" ? "assistant" : "user",
    content: String(m.content || "")
  }));
  return { system, rest };
}

function openaiText(data) {
  const choice = data && data.choices && data.choices[0];
  const content = choice && choice.message && choice.message.content;
  if (typeof content === "string") return content;
  if (Array.isArray(content)) return content.map((part) => (part && (part.text || part.content)) || "").join("");
  return "";
}

function claudeText(data) {
  const blocks = data && Array.isArray(data.content) ? data.content : [];
  return blocks.map((block) => (block && block.type === "text" ? block.text : "")).join("");
}

function geminiText(data) {
  const parts = data && data.candidates && data.candidates[0] && data.candidates[0].content && data.candidates[0].content.parts;
  if (!Array.isArray(parts)) return "";
  return parts.map((part) => (part && part.text) || "").join("");
}

function perplexityAgentText(data) {
  if (!data) return "";
  if (typeof data.output_text === "string") return data.output_text;
  const output = Array.isArray(data.output) ? data.output : [];
  return output.map((item) => {
    if (!item) return "";
    if (typeof item.text === "string") return item.text;
    if (typeof item.content === "string") return item.content;
    if (Array.isArray(item.content)) return item.content.map((part) => (part && (part.text || part.output_text)) || "").join("");
    return "";
  }).join("");
}

export function buildProviderRequest(provider, key, messages, maxTokens, temperature) {
  const model = BYOK_MODELS[provider];
  const split = systemAndRest(messages);
  const tokens = Math.max(16, Math.min(2048, Number(maxTokens) || 256));
  const temp = typeof temperature === "number" ? temperature : 0.4;
  if (provider === "claude") {
    return {
      url: "https://api.anthropic.com/v1/messages",
      headers: {
        "content-type": "application/json",
        "x-api-key": key,
        "anthropic-version": "2023-06-01"
      },
      body: {
        model,
        max_tokens: tokens,
        temperature: temp,
        system: split.system || undefined,
        messages: split.rest.length ? split.rest : [{ role: "user", content: "OK" }]
      }
    };
  }
  if (provider === "gemini") {
    const contents = split.rest.map((m) => ({
      role: m.role === "assistant" ? "model" : "user",
      parts: [{ text: m.content }]
    }));
    return {
      url: "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent",
      headers: {
        "content-type": "application/json",
        "x-goog-api-key": key
      },
      body: {
        systemInstruction: split.system ? { parts: [{ text: split.system }] } : undefined,
        contents: contents.length ? contents : [{ role: "user", parts: [{ text: "OK" }] }],
        generationConfig: {
          maxOutputTokens: Math.max(tokens, 64),
          thinkingConfig: { thinkingLevel: "minimal" }
        }
      }
    };
  }
  const openaiMessages = [];
  if (split.system) openaiMessages.push({ role: "system", content: split.system });
  split.rest.forEach((m) => openaiMessages.push(m));
  if (!openaiMessages.length) openaiMessages.push({ role: "user", content: "OK" });
  if (provider === "chatgpt") {
    const body = {
      model,
      messages: openaiMessages,
      max_completion_tokens: tokens,
      reasoning_effort: "none"
    };
    if (temp !== 0) body.temperature = temp;
    return {
      url: "https://api.openai.com/v1/chat/completions",
      headers: { "content-type": "application/json", authorization: "Bearer " + key },
      body
    };
  }
  if (provider === "perplexity") {
    return {
      url: "https://api.perplexity.ai/v1/agent",
      headers: { "content-type": "application/json", authorization: "Bearer " + key },
      body: {
        effort: "fast",
        input: openaiMessages.map((m) => ({ type: "message", role: m.role, content: m.content }))
      }
    };
  }
  if (provider === "grok") {
    return {
      url: "https://api.x.ai/v1/chat/completions",
      headers: { "content-type": "application/json", authorization: "Bearer " + key },
      body: { model, messages: openaiMessages, max_tokens: tokens, temperature: temp }
    };
  }
  return null;
}

export function parseProviderResponse(provider, data) {
  if (provider === "claude") return claudeText(data);
  if (provider === "gemini") return geminiText(data);
  if (provider === "perplexity") return openaiText(data) || perplexityAgentText(data);
  return openaiText(data);
}

export function requestLeaksKey(built, key) {
  if (!built || !key) return false;
  if (String(built.url || "").indexOf(key) >= 0) return true;
  if (String(built.url || "").indexOf("?") >= 0) return true;
  return false;
}

export async function callProvider(byok, messages, maxTokens, temperature, fetchImpl) {
  const fetcher = fetchImpl || fetch;
  const built = buildProviderRequest(byok.provider, byok.key, messages, maxTokens, temperature);
  if (!built) {
    const err = new Error("unknown provider");
    err.code = "byok";
    throw err;
  }
  if (requestLeaksKey(built, byok.key)) {
    const err = new Error("key in url");
    err.code = "byok";
    throw err;
  }
  const resp = await fetcher(built.url, {
    method: "POST",
    headers: built.headers,
    body: JSON.stringify(built.body),
    signal: typeof AbortSignal !== "undefined" && AbortSignal.timeout ? AbortSignal.timeout(20000) : undefined
  });
  const raw = await resp.text();
  let data = null;
  try { data = raw ? JSON.parse(raw) : null; } catch (e) { data = null; }
  if (!resp.ok) {
    const err = new Error("provider " + resp.status);
    err.code = "byok";
    err.status = resp.status;
    throw err;
  }
  const text = String(parseProviderResponse(byok.provider, data) || "").trim();
  if (!text) {
    const err = new Error("empty provider output");
    err.code = "byok";
    throw err;
  }
  return { text, model: BYOK_MODELS[byok.provider], provider: byok.provider };
}

export async function testProvider(byok, fetchImpl) {
  if (!byok || !byok.active) return { ok: false, error: "missing_key", message: "Paste a key first." };
  try {
    const got = await callProvider(byok, [
      { role: "system", content: "Reply with the single word OK." },
      { role: "user", content: "ping" }
    ], 16, 0, fetchImpl);
    return { ok: true, provider: byok.provider, model: got.model, message: BYOK_LABELS[byok.provider] + " key works." };
  } catch (e) {
    return { ok: false, provider: byok.provider, error: "byok_failed", message: BYOK_LABELS[byok.provider] + " didn't accept that key." };
  }
}

export function publicByokState(session) {
  if (!session) return {};
  const out = {};
  if (session.used) out.provider = session.used;
  if (session.fallbackNote) out.note = session.fallbackNote;
  return out;
}
