import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import vm from "node:vm";

function read(name) {
  return readFileSync(new URL("../" + name, import.meta.url), "utf8");
}

function parseHeaders(text) {
  const blocks = [];
  let current = null;
  for (const raw of text.split(/\n/)) {
    if (!raw.trim()) continue;
    if (!/^\s/.test(raw)) {
      current = { path: raw.trim(), headers: {} };
      blocks.push(current);
      continue;
    }
    const line = raw.trim();
    const idx = line.indexOf(":");
    if (idx === -1 || !current) continue;
    current.headers[line.slice(0, idx)] = line.slice(idx + 1).trim();
  }
  return blocks;
}

function cspDirective(csp, name) {
  const match = String(csp || "").match(new RegExp("(?:^|;\\s*)" + name + " ([^;]+)"));
  return match ? match[1].trim() : "";
}

test("page CSP policies allow Cloudflare Web Analytics and admin CSP is not duplicated", () => {
  const blocks = parseHeaders(read("_headers"));
  const pages = ["/", "/index.html", "/app", "/app.html", "/login", "/login.html", "/signup", "/signup.html", "/docs", "/docs.html", "/admin", "/admin.html"];
  for (const path of pages) {
    const block = blocks.find((item) => item.path === path);
    assert.ok(block, path + " is missing from _headers");
    const csp = block.headers["Content-Security-Policy"];
    assert.ok(csp, path + " is missing a CSP");
    assert.match(cspDirective(csp, "script-src"), /https:\/\/static\.cloudflareinsights\.com/);
    assert.match(cspDirective(csp, "connect-src"), /https:\/\/cloudflareinsights\.com/);
    assert.match(cspDirective(csp, "connect-src"), /https:\/\/static\.cloudflareinsights\.com/);
    const ancestors = csp.match(/frame-ancestors 'none'/g) || [];
    assert.equal(ancestors.length, 1, path + " repeats frame-ancestors");
  }
});

test("landing page no longer ships the dead sample Shorts or a Clips nav link", () => {
  const html = read("index.html");
  assert.equal(html.includes("Made with Clip Farmer"), false);
  assert.equal(html.includes('href="#clips"'), false);
  assert.equal(html.includes('id="clips"'), false);
  for (const id of ["vQAW8YUtAx8", "B54DC6KKJE8", "qELNC3E3WVA", "nw7ufUbSJYk", "LZvYx0Donuc", "qmjhuOSBt48"]) {
    assert.equal(html.includes(id), false, id);
  }
  assert.match(html, /id="phone-setup"/);
  assert.match(html, /property="og:image"/);
  assert.match(html, /application\/ld\+json/);
});

function el(id, extra) {
  const node = {
    id,
    hidden: false,
    disabled: false,
    textContent: "",
    value: "",
    checked: false,
    innerHTML: "",
    className: "",
    dataset: {},
    children: [],
    classList: { toggle() {}, add() {}, remove() {} },
    style: {},
    addEventListener(type, fn) {
      this._listeners = this._listeners || {};
      this._listeners[type] = this._listeners[type] || [];
      this._listeners[type].push(fn);
    },
    async dispatch(type, event) {
      const list = (this._listeners && this._listeners[type]) || [];
      for (const fn of list) await fn(event || { preventDefault() {}, target: this });
    },
    setAttribute() {},
    querySelector() { return extra && extra.querySelector ? extra.querySelector() : el(id + "-child"); },
    querySelectorAll() { return []; },
    replaceChildren() { this.children = []; },
    appendChild(child) { this.children.push(child); return child; },
    append() {},
    closest() { return null; }
  };
  return Object.assign(node, extra || {});
}

function createAdminEnv(fetchImpl, storedSession) {
  const ids = [
    "theme", "sign-out", "gate-loading", "gate-login", "login-notice", "google",
    "password-form", "magic-form", "magic-submit", "login-error", "gate-denied",
    "denied-back", "dash", "pause", "refresh", "refresh-status", "dash-error",
    "kpi-active", "kpi-sessions", "kpi-today", "kpi-messages", "kpi-split",
    "kpi-errors", "kpi-errors-card", "tab-live", "tab-sessions", "tab-errors",
    "panel-live", "panel-sessions", "panel-errors", "live-list", "session-q",
    "session-filter", "session-task", "session-list", "thread-pane", "error-q",
    "error-source", "error-severity", "error-groups", "error-list",
    "session-filters", "error-filters"
  ];
  const nodes = {};
  ids.forEach((id) => { nodes[id] = el(id); });
  nodes["gate-login"].hidden = true;
  nodes["gate-denied"].hidden = true;
  nodes.google.hidden = true;
  nodes.dash.hidden = true;
  nodes["sign-out"].hidden = true;
  nodes["login-error"].hidden = true;
  nodes["login-notice"].hidden = true;
  nodes["dash-error"].hidden = true;
  nodes["refresh-status"].textContent = "Updated just now";
  nodes["magic-submit"].textContent = "Email a magic link";
  nodes["session-filter"].value = "all";
  nodes["session-task"].value = "";
  nodes["error-source"].value = "";
  nodes["error-severity"].value = "";
  nodes["password-form"].email = { value: "meltedlamp1@gmail.com" };
  nodes["password-form"].password = { value: "" };
  nodes["magic-form"].querySelector = () => nodes["magic-submit"];

  const store = new Map();
  if (storedSession) store.set("clipfarmer.admin.session.v1", JSON.stringify(storedSession));
  const timers = [];
  const sandbox = {
    console,
    Date,
    JSON,
    URLSearchParams,
    Promise,
    setInterval(fn, ms) {
      const id = timers.length + 1;
      timers.push({ id, fn, ms });
      return id;
    },
    clearInterval(id) {
      const idx = timers.findIndex((item) => item.id === id);
      if (idx >= 0) timers.splice(idx, 1);
    },
    localStorage: {
      getItem(key) { return store.has(key) ? store.get(key) : null; },
      setItem(key, value) { store.set(key, String(value)); },
      removeItem(key) { store.delete(key); }
    },
    location: { hash: "", pathname: "/admin", origin: "https://clipfarmer-epx.pages.dev", reload() {}, href: "" },
    history: { replaceState() {} },
    fetch: fetchImpl,
    document: {
      documentElement: { dataset: {} },
      getElementById(id) { return nodes[id] || el(id); },
      querySelector(sel) {
        if (sel === 'meta[name="theme-color"]') return { setAttribute() {} };
        return null;
      },
      createElement(tag) { return el(tag); }
    }
  };
  sandbox.window = sandbox;
  sandbox.CLIPFARMER_CONFIG = {
    supabaseUrl: "https://example.supabase.co",
    supabaseAnonKey: "anon-test"
  };
  sandbox.globalThis = sandbox;
  vm.runInNewContext(read("admin.js"), sandbox);
  return { nodes, store, timers, sandbox };
}

function jsonResponse(body, status) {
  return {
    ok: status >= 200 && status < 300,
    status,
    async text() { return JSON.stringify(body); },
    async json() { return body; }
  };
}

const ownerSession = {
  accessToken: "owner-token",
  refreshToken: "refresh-token",
  expiresAt: Date.now() + 60 * 60 * 1000,
  email: "meltedlamp1@gmail.com"
};

test("admin boot keeps polling and shows a dashboard error when overview returns 5xx", async () => {
  const env = createAdminEnv(async (url) => {
    const href = String(url);
    if (href.includes("/auth/v1/user")) return jsonResponse({ email: "meltedlamp1@gmail.com" }, 200);
    if (href.includes("/api/admin/")) return jsonResponse({ message: "Admin backend unavailable" }, 503);
    return jsonResponse({}, 200);
  }, ownerSession);

  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal(env.nodes.dash.hidden, false);
  assert.equal(env.nodes["dash-error"].hidden, false);
  assert.match(env.nodes["dash-error"].textContent, /Admin backend unavailable/);
  assert.notEqual(env.nodes["refresh-status"].textContent, "Updated just now");
  assert.equal(env.timers.length, 1);
  assert.equal(env.store.has("clipfarmer.admin.session.v1"), true);
});

test("admin boot keeps the stored session after a transient Supabase 5xx", async () => {
  const env = createAdminEnv(async (url) => {
    if (String(url).includes("/auth/v1/user")) return jsonResponse({ message: "upstream timeout" }, 503);
    return jsonResponse({}, 200);
  }, ownerSession);

  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal(env.nodes["gate-login"].hidden, false);
  assert.equal(env.nodes["login-error"].hidden, false);
  assert.match(env.nodes["login-error"].textContent, /upstream timeout|Sign-in failed/);
  assert.equal(env.store.has("clipfarmer.admin.session.v1"), true);
});

test("admin API 401 asks the owner to sign in again instead of calling them a non-owner", async () => {
  const env = createAdminEnv(async (url) => {
    const href = String(url);
    if (href.includes("/auth/v1/user")) return jsonResponse({ email: "meltedlamp1@gmail.com" }, 200);
    if (href.includes("/api/admin/")) return jsonResponse({ message: "Sign in required." }, 401);
    return jsonResponse({}, 200);
  }, ownerSession);

  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal(env.nodes["gate-login"].hidden, false);
  assert.equal(env.nodes["gate-denied"].hidden, true);
  assert.equal(env.nodes["login-error"].textContent, "Your session expired. Sign in again.");
  assert.equal(env.nodes["login-error"].textContent.includes("not the Clip Farmer owner"), false);
});

test("admin API 403 still shows the owner-only denied gate", async () => {
  const env = createAdminEnv(async (url) => {
    const href = String(url);
    if (href.includes("/auth/v1/user")) return jsonResponse({ email: "meltedlamp1@gmail.com" }, 200);
    if (href.includes("/api/admin/")) return jsonResponse({ message: "Access restricted to meltedlamp1@gmail.com" }, 403);
    return jsonResponse({}, 200);
  }, ownerSession);

  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal(env.nodes["gate-denied"].hidden, false);
  assert.equal(env.nodes.dash.hidden, true);
});

test("magic link button shows a pending label while the request is in flight", async () => {
  let release;
  const pending = new Promise((resolve) => { release = resolve; });
  const env = createAdminEnv(async (url) => {
    if (String(url).includes("/auth/v1/otp")) {
      await pending;
      return jsonResponse({}, 200);
    }
    return jsonResponse({}, 200);
  });

  await new Promise((resolve) => setTimeout(resolve, 10));
  const submit = env.nodes["magic-form"].dispatch("submit", {
    preventDefault() {},
    target: env.nodes["magic-form"]
  });
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.equal(env.nodes["magic-submit"].disabled, true);
  assert.equal(env.nodes["magic-submit"].textContent, "Sending magic link…");
  release();
  await submit;
  assert.equal(env.nodes["magic-submit"].disabled, false);
  assert.equal(env.nodes["magic-submit"].textContent, "Email a magic link");
  assert.equal(env.nodes["login-notice"].hidden, false);
});

test("admin hides Sign in with Google unless Supabase reports the provider enabled", async () => {
  const disabled = createAdminEnv(async (url) => {
    if (String(url).includes("/auth/v1/settings")) {
      return jsonResponse({ external: { google: false, email: true } }, 200);
    }
    return jsonResponse({}, 200);
  });
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal(disabled.nodes["gate-login"].hidden, false);
  assert.equal(disabled.nodes.google.hidden, true);
  assert.match(read("admin.html"), /id="google"[^>]*hidden/);
  assert.match(read("admin.js"), /\/auth\/v1\/settings/);

  const enabled = createAdminEnv(async (url) => {
    if (String(url).includes("/auth/v1/settings")) {
      return jsonResponse({ external: { google: true, email: true } }, 200);
    }
    return jsonResponse({}, 200);
  });
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal(enabled.nodes.google.hidden, false);
});
