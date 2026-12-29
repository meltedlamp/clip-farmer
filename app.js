(function () {
  /* All free-usage numbers live in CLIPFARMER_LIMITS at the top of auth.js. */
  var LIMITS = window.CLIPFARMER_LIMITS || { GENERATED_CLIPS_PER_DAY: 3, GUEST_CLIPS_PER_DAY: 10, SIGNED_IN_CLIPS_PER_DAY: 100, MAX_CLIPS_PER_JOB: 5, MAX_FILE_MB: 500, MAX_VIDEO_MINUTES: 20, MIN_VIDEO_SECONDS: 5 };
  var MAX_BYTES = LIMITS.MAX_FILE_MB * 1024 * 1024;
  var auth = window.ClipfarmerAuth.create();
  var dbPromise = null;
  var worker = null;
  var session = null;
  var credit = { remaining: LIMITS.GUEST_CLIPS_PER_DAY, limit: LIMITS.GUEST_CLIPS_PER_DAY };
  var sources = new Map();
  var workerSource = null;
  var edit = null;
  var warmed = false;
  var chats = [];
  var activeId = null;
  var file = null;
  var busy = false;
  var urls = new Map();
  var job = null;
  var cloudPolls = new Map();

  /* ---------- chat feel: think first, then type like a person. Tune everything here. ---------- */
  var CHAT_FEEL = {
    minThinkMs: 800,          /* shortest "thinking" time, even when the answer is ready */
    maxThinkMs: 2000,         /* random extra up to this for short replies */
    thinkPerCharMs: 3,        /* longer replies think a little longer */
    thinkCapMs: 3200,         /* never think longer than this */
    minCharsPerSec: 30,       /* typing speed range, picked at random per reply */
    maxCharsPerSec: 60,
    typeCapMs: 7000,          /* long replies speed up so typing never takes longer than this */
    pauseMs: { ",": 90, ";": 120, ":": 120, ".": 220, "!": 220, "?": 220, "\n": 260 }
  };
  var typingCtl = null;
  function reducedMotion() {
    return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }
  function finishTyping() {
    if (typingCtl) typingCtl.finish();
  }
  function thinkTime(length) {
    var base = CHAT_FEEL.minThinkMs + Math.random() * Math.max(0, CHAT_FEEL.maxThinkMs - CHAT_FEEL.minThinkMs);
    return Math.min(CHAT_FEEL.thinkCapMs, base + length * CHAT_FEEL.thinkPerCharMs);
  }
  function sleep(ms) {
    return new Promise(function (resolve) { window.setTimeout(resolve, Math.max(0, ms)); });
  }
  function typeInto(node, text) {
    return new Promise(function (resolve) {
      if (!node) { resolve(); return; }
      var done = false;
      var timer = null;
      function finish() {
        if (done) return;
        done = true;
        if (timer) window.clearTimeout(timer);
        node.textContent = text;
        node.classList.remove("typing-out");
        node.removeEventListener("click", finish);
        if (typingCtl && typingCtl.node === node) typingCtl = null;
        resolve();
      }
      if (reducedMotion() || !text) { node.textContent = text; resolve(); return; }
      var cps = CHAT_FEEL.minCharsPerSec + Math.random() * (CHAT_FEEL.maxCharsPerSec - CHAT_FEEL.minCharsPerSec);
      var pauses = 0;
      for (var p = 0; p < text.length; p += 1) pauses += CHAT_FEEL.pauseMs[text[p]] || 0;
      var planned = text.length / cps * 1000 + pauses;
      var speed = planned > CHAT_FEEL.typeCapMs ? planned / CHAT_FEEL.typeCapMs : 1;
      var i = 0;
      node.textContent = "";
      node.classList.add("typing-out");
      node.addEventListener("click", finish);
      typingCtl = { node: node, finish: finish };
      function step() {
        if (done) return;
        var chars = Math.max(1, Math.round(cps * speed * 0.033));
        var next = Math.min(text.length, i + chars);
        var wait = 33;
        for (var k = i; k < next; k += 1) {
          var pause = CHAT_FEEL.pauseMs[text[k]];
          if (pause) { next = k + 1; wait += pause / speed; break; }
        }
        i = next;
        node.textContent = text.slice(0, i);
        thread.scrollTop = thread.scrollHeight;
        if (i >= text.length) { finish(); return; }
        timer = window.setTimeout(step, wait);
      }
      step();
    });
  }
  /* user message -> thinking bubble -> reply typed out. produce() returns the reply text (may be async). */
  async function converse(userText, produce) {
    finishTyping();
    var chat = activeChat();
    if (!chat) {
      chat = { id: crypto.randomUUID(), title: userText.slice(0, 48) || "New chat", createdAt: new Date().toISOString(), updatedAt: new Date().toISOString(), messages: [] };
      chats.unshift(chat);
      activeId = chat.id;
    }
    if (userText) chat.messages.push({ id: crypto.randomUUID(), role: "user", text: userText });
    var out = { id: crypto.randomUUID(), role: "assistant", kind: "note", text: "", typing: true };
    chat.messages.push(out);
    await saveChat(chat);
    paintChatList();
    await paintThread();
    var started = Date.now();
    var text = "";
    try { text = await produce(); } catch (error) { text = ""; }
    text = String(text || "Sorry, I lost my train of thought there. Try that again?");
    await sleep(thinkTime(text.length) - (Date.now() - started));
    out.text = text;
    delete out.typing;
    await saveChat(chat);
    if (activeId !== chat.id) return;
    await paintThread();
    var node = thread.querySelector('.note[data-id="' + out.id + '"]');
    await typeInto(node, text);
  }

  /* ---------- free AI helpers (Settings > AI helpers). Same defaults for everyone. ---------- */
  var AI_DEFAULTS = { writer: true, rate: true, chat: true, frame: true, hype: false, sharp: false };
  var AI_INFO = {
    writer: { name: "AI writer", size: "no download", about: "Writes the hook, title and caption with free AI models. Sends only the clip's words, never the video." },
    rate: { name: "AI rating", size: "no download", about: "Three free AI models score each clip 1 to 10 and give tips. Sends only the clip's words and settings." },
    chat: { name: "Smart chat", size: "no download", about: "Lets me chat properly instead of fixed replies. Your messages go to a free AI model." },
    frame: { name: "Auto-frame", size: "about 10 MB once", about: "When one person is the focus, crops to fill the screen and keeps them in frame. Runs on this device." },
    hype: { name: "Hype detector", size: "about 90 MB once", about: "Listens for laughs, cheers, screams and explosions to find better moments. Runs on this device. Adds a little time." },
    sharp: { name: "Sharper captions", size: "about 80 MB once", about: "A bigger speech model with fewer caption mistakes. Runs on this device. Slower on phones." }
  };
  function phoneEnv() {
    return window.CFPhone ? window.CFPhone.readEnv(window) : {
      ua: navigator.userAgent || "",
      deviceMemory: navigator.deviceMemory,
      hardwareConcurrency: navigator.hardwareConcurrency,
      isolated: !!window.crossOriginIsolated
    };
  }
  function phoneMode() {
    return window.CFPhone ? window.CFPhone.phoneMode(phoneEnv()) : { on: false, weak: false, disableHeavyHelpers: false, recommendMinutes: 20 };
  }
  function weakDevice() {
    if (window.CFPhone) return window.CFPhone.weakDevice(phoneEnv());
    var mem = navigator.deviceMemory;
    var cores = navigator.hardwareConcurrency || 4;
    return (typeof mem === "number" && mem < 4) || cores < 4;
  }
  function aiPrefs() {
    var saved = {};
    try { saved = JSON.parse(localStorage.getItem("cf-ai") || "{}") || {}; } catch (error) { saved = {}; }
    var out = {};
    Object.keys(AI_DEFAULTS).forEach(function (key) { out[key] = typeof saved[key] === "boolean" ? saved[key] : AI_DEFAULTS[key]; });
    return out;
  }
  function setAiPref(key, value) {
    var next = aiPrefs();
    next[key] = !!value;
    try { localStorage.setItem("cf-ai", JSON.stringify(next)); } catch (error) { /* ignore */ }
  }
  function aiForJob() {
    var p = aiPrefs();
    var heavyOff = phoneMode().disableHeavyHelpers || weakDevice();
    return { writer: p.writer, frame: p.frame, hype: p.hype && !heavyOff, sharp: p.sharp && !heavyOff };
  }
  function visitorId() {
    try {
      var id = localStorage.getItem("cf-visitor-id");
      if (!id) {
        id = crypto.randomUUID();
        localStorage.setItem("cf-visitor-id", id);
      }
      return id;
    } catch (error) {
      return "anonvisitor";
    }
  }
  function guestLabel() {
    var hex = visitorId().replace(/[^a-fA-F0-9]/g, "").toLowerCase();
    return "Guest #" + (hex.slice(0, 4) || "0000");
  }
  function visitSessionId() {
    var chat = activeChat();
    if (chat && chat.id) return chat.id;
    try {
      var id = localStorage.getItem("cf-visit-session");
      if (!id) {
        id = "visit-" + visitorId();
        localStorage.setItem("cf-visit-session", id);
      }
      return id;
    } catch (error) {
      return "visit-" + visitorId();
    }
  }
  function accessToken() {
    try {
      var saved = JSON.parse(localStorage.getItem("clipfarmer.supabase.session.v1") || "null");
      return saved && saved.accessToken ? String(saved.accessToken) : "";
    } catch (error) {
      return "";
    }
  }
  function logMeta() {
    var chat = activeChat();
    return {
      sessionId: visitSessionId(),
      visitorId: visitorId(),
      visitorLabel: session ? (session.email || guestLabel()) : guestLabel(),
      title: chat && chat.title ? chat.title : "New chat",
      pagePath: location.pathname || "/app"
    };
  }
  var BYOK_STORE = "cf-byok";
  var BYOK_PROVIDERS = [
    { id: "cloudflare", name: "Free (Cloudflare AI)", hint: "Default. No key needed." },
    { id: "claude", name: "Claude", hint: "Anthropic Messages API" },
    { id: "chatgpt", name: "ChatGPT", hint: "OpenAI Chat Completions API" },
    { id: "gemini", name: "Gemini", hint: "Google AI Studio, free or paid key" },
    { id: "perplexity", name: "Perplexity", hint: "Perplexity Agent API" },
    { id: "grok", name: "Grok", hint: "xAI Chat Completions API" }
  ];
  function byokState() {
    var saved = {};
    try { saved = JSON.parse(localStorage.getItem(BYOK_STORE) || "{}") || {}; } catch (error) { saved = {}; }
    var keys = saved.keys && typeof saved.keys === "object" ? saved.keys : {};
    var tasks = saved.tasks && typeof saved.tasks === "object" ? saved.tasks : {};
    return {
      active: typeof saved.active === "string" ? saved.active : "cloudflare",
      mode: saved.mode === "per-task" ? "per-task" : "all",
      keys: keys,
      tasks: {
        chat: tasks.chat || saved.active || "cloudflare",
        swarm: tasks.swarm || saved.active || "cloudflare",
        rate: tasks.rate || saved.active || "cloudflare"
      }
    };
  }
  function saveByok(next) {
    try { localStorage.setItem(BYOK_STORE, JSON.stringify(next)); } catch (error) { /* ignore */ }
  }
  function byokBucket(task) {
    if (task === "chat" || task === "byok_test") return "chat";
    if (task === "rate") return "rate";
    return "swarm";
  }
  function byokForTask(task) {
    var state = byokState();
    var provider = state.mode === "per-task" ? state.tasks[byokBucket(task)] : state.active;
    if (!provider || provider === "cloudflare") return { provider: "cloudflare", key: "" };
    var key = String(state.keys[provider] || "").trim();
    if (!key) return { provider: "cloudflare", key: "" };
    return { provider: provider, key: key };
  }
  function apiHeaders(task) {
    var headers = { "content-type": "application/json", "x-clipfarmer": "1" };
    var token = accessToken();
    if (token) headers.Authorization = "Bearer " + token;
    if (task) {
      var byok = byokForTask(task);
      if (byok.key) {
        headers["x-cf-ai-provider"] = byok.provider;
        headers["x-cf-ai-key"] = byok.key;
      }
    }
    return headers;
  }
  function sanitizeClientText(value) {
    return String(value == null ? "" : value)
      .replace(/(bearer\s+)[a-z0-9._\-+=\/]+/gi, "$1[redacted]")
      .replace(/\beyJ[a-zA-Z0-9_-]{10,}\.[a-zA-Z0-9._-]+\b/g, "[redacted-jwt]")
      .replace(/\b(sb_secret_|sk-ant-|sk-proj-|sk-|ghp_|xai-|pplx-|AIza)[A-Za-z0-9._-]+/g, "[redacted-key]")
      .slice(0, 400);
  }
  function reportError(info) {
    var payload = Object.assign(logMeta(), {
      message: sanitizeClientText(info && info.message || "Client error"),
      code: sanitizeClientText(info && info.code || ""),
      route: (info && info.route) || "/app",
      kind: (info && info.kind) || "client",
      severity: (info && info.severity) || "error",
      stack: sanitizeClientText(info && info.stack || ""),
      pagePath: location.pathname || "/app"
    });
    try {
      fetch("/api/telemetry/error", {
        method: "POST",
        headers: apiHeaders(),
        body: JSON.stringify(payload),
        keepalive: true
      }).catch(function () {});
    } catch (error) { /* ignore */ }
  }
  function sendPing() {
    if (document.visibilityState && document.visibilityState !== "visible") return;
    try {
      fetch("/api/telemetry/ping", {
        method: "POST",
        headers: apiHeaders(),
        body: JSON.stringify(logMeta()),
        keepalive: true
      }).catch(function () {});
    } catch (error) { /* ignore */ }
  }
  async function askAi(body, ms) {
    var ctrl = new AbortController();
    var wait = ms || 12000;
    if (byokForTask(body && body.task).key) wait = Math.max(wait, 40000);
    var timer = window.setTimeout(function () { ctrl.abort(); }, wait);
    try {
      var payload = Object.assign({}, body, logMeta());
      var response = await fetch("/api/ai", {
        method: "POST",
        headers: apiHeaders(body && body.task),
        body: JSON.stringify(payload),
        signal: ctrl.signal
      });
      if (!response.ok) {
        reportError({ message: "AI helper failed (" + response.status + ")", code: String(response.status), route: "/api/ai", kind: "ai" });
        return null;
      }
      return await response.json();
    } catch (error) {
      reportError({ message: error && error.name === "AbortError" ? "AI helper timed out" : "AI helper network error", code: error && error.name || "network", route: "/api/ai", kind: "ai" });
      return null;
    } finally {
      window.clearTimeout(timer);
    }
  }

  var shell = document.getElementById("shell");
  var thread = document.getElementById("thread");
  var empty = document.getElementById("empty");
  var prompt = document.getElementById("prompt");
  var fileInput = document.getElementById("file");
  var fileRow = document.getElementById("file-row");
  var composer = document.getElementById("composer");
  var sendButton = document.getElementById("send");

  function openDb() {
    if (dbPromise) return dbPromise;
    dbPromise = new Promise(function (resolve, reject) {
      var request = indexedDB.open("clipfarmer-app", 1);
      request.onupgradeneeded = function () {
        var db = request.result;
        if (!db.objectStoreNames.contains("chats")) db.createObjectStore("chats", { keyPath: "id" });
        if (!db.objectStoreNames.contains("clips")) db.createObjectStore("clips", { keyPath: "id" });
      };
      request.onsuccess = function () { resolve(request.result); };
      request.onerror = function () { reject(request.error); };
    });
    return dbPromise;
  }

  function store(name, mode, run) {
    return openDb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var tx = db.transaction(name, mode);
        var result = run(tx.objectStore(name));
        tx.oncomplete = function () { resolve(result); };
        tx.onerror = function () { reject(tx.error); };
      });
    });
  }

  function put(name, value) {
    return store(name, "readwrite", function (item) { item.put(value); });
  }

  function remove(name, id) {
    return store(name, "readwrite", function (item) { item.delete(id); });
  }

  function all(name) {
    return openDb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var request = db.transaction(name, "readonly").objectStore(name).getAll();
        request.onsuccess = function () { resolve(request.result || []); };
        request.onerror = function () { reject(request.error); };
      });
    });
  }

  function getClip(id) {
    return openDb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var request = db.transaction("clips", "readonly").objectStore("clips").get(id);
        request.onsuccess = function () { resolve(request.result || null); };
        request.onerror = function () { reject(request.error); };
      });
    });
  }

  function resetLeft() {
    var now = new Date();
    var next = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1);
    var ms = Math.max(0, next - now.getTime());
    var hours = Math.floor(ms / 3600000);
    var minutes = Math.floor((ms % 3600000) / 60000);
    return hours + "h " + minutes + "m";
  }

  function paintCredits() {
    var count = document.getElementById("credit-count");
    var fill = document.getElementById("credit-fill");
    var reset = document.getElementById("credit-reset");
    var why = document.getElementById("credit-why");
    var left = Math.max(0, credit.remaining);
    count.textContent = String(left);
    fill.style.width = Math.max(0, Math.min(100, (left / credit.limit) * 100)) + "%";
    reset.textContent = "Refills to " + Math.max(1, credit.limit) + " in " + resetLeft();
    if (why) why.textContent = left < 1 ? "Come back when credits refill." : "";
  }

  async function refreshCredits() {
    try {
      credit = await auth.creditStatus();
    } catch (error) {
      credit = { remaining: 0, limit: session ? LIMITS.SIGNED_IN_CLIPS_PER_DAY : LIMITS.GUEST_CLIPS_PER_DAY, error: error.message };
    }
    paintCredits();
  }

  function initials(name) {
    var parts = String(name || "G").trim().split(/\s+/);
    return (parts[0][0] || "G").toUpperCase();
  }

  function paintProfile() {
    var name = session ? (session.displayName || session.username || "You") : "Guest";
    document.getElementById("who-name").textContent = name;
    document.getElementById("avatar").textContent = initials(name);
    var link = document.getElementById("account-link");
    if (session) {
      link.href = "settings.html";
      link.setAttribute("aria-label", "Account settings");
    } else {
      link.href = "login.html";
      link.setAttribute("aria-label", "Log in");
    }
  }

  function applyTheme(theme) {
    if (theme === "dark") document.documentElement.dataset.theme = "dark";
    else delete document.documentElement.dataset.theme;
    try { localStorage.setItem("cf-theme", theme); } catch (error) { /* private mode */ }
    document.querySelector('meta[name="theme-color"]').setAttribute("content", theme === "dark" ? "#161210" : "#ffffff");
  }

  function currentTheme() {
    return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  }

  function activeChat() {
    return chats.find(function (chat) { return chat.id === activeId; }) || null;
  }

  function saveChat(chat) {
    chat.updatedAt = new Date().toISOString();
    return put("chats", chat);
  }

  function paintChatList() {
    var list = document.getElementById("chat-list");
    var ordered = chats.slice().sort(function (a, b) { return String(b.updatedAt).localeCompare(String(a.updatedAt)); });
    list.replaceChildren();
    if (!ordered.length) {
      var emptyItem = document.createElement("p");
      emptyItem.className = "empty-queue";
      emptyItem.textContent = "No chats yet";
      emptyItem.style.padding = "8px 10px";
      list.appendChild(emptyItem);
      return;
    }
    ordered.forEach(function (chat) {
      var button = document.createElement("button");
      button.type = "button";
      if (chat.id === activeId) button.setAttribute("aria-current", "true");
      var icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      icon.setAttribute("viewBox", "0 0 24 24");
      icon.setAttribute("aria-hidden", "true");
      icon.innerHTML = '<path d="M8 7h8M8 12h8M8 17h5" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/>';
      icon.style.width = "16px";
      icon.style.height = "16px";
      var label = document.createElement("span");
      label.textContent = chat.title || "New chat";
      button.append(icon, label);
      button.addEventListener("click", function () {
        activeId = chat.id;
        showView("chat");
        paintChatList();
        paintThread();
        syncBusy();
        shell.classList.remove("nav-open");
      });
      list.appendChild(button);
    });
  }

  function showView(name) {
    ["chat", "queue", "stats", "learned", "settings"].forEach(function (view) {
      document.getElementById("view-" + view).hidden = view !== name;
    });
    document.querySelectorAll(".side-nav button").forEach(function (button) {
      if (button.dataset.view === name) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
    if (name === "queue") paintQueue();
    if (name === "stats") paintStats();
    if (name === "learned") paintLearned();
    if (name === "settings") paintSettings();
    shell.classList.remove("nav-open");
  }

  function clipUrl(record) {
    if (urls.has(record.id)) return urls.get(record.id);
    var url = URL.createObjectURL(record.blob);
    urls.set(record.id, url);
    return url;
  }

  function clipCard(record) {
    var card = document.createElement("article");
    card.className = "clip-card";
    var video = document.createElement("video");
    video.controls = true;
    video.playsInline = true;
    video.preload = "metadata";
    video.src = clipUrl(record);
    var title = document.createElement("h3");
    title.textContent = record.title;
    var description = document.createElement("p");
    description.textContent = record.description;
    var actions = document.createElement("div");
    actions.className = "clip-actions";
    video.setAttribute("aria-label", "Preview of " + record.title);
    var share = document.createElement("button");
    share.type = "button";
    share.className = "share";
    share.textContent = window.CFPhone ? window.CFPhone.shareLabel(phoneEnv()) : "Share";
    share.addEventListener("click", function () {
      saveRecordClip(record, share);
    });
    var download = document.createElement("button");
    download.type = "button";
    download.className = "download";
    download.textContent = "Download";
    download.addEventListener("click", function () {
      var link = document.createElement("a");
      link.href = video.src;
      link.download = fileName(record.title);
      link.click();
    });
    var copyTitle = document.createElement("button");
    copyTitle.type = "button";
    copyTitle.textContent = "Copy title";
    copyTitle.addEventListener("click", function () { copyText(record.title, copyTitle, "Copy title"); });
    var copyCaption = document.createElement("button");
    copyCaption.type = "button";
    copyCaption.textContent = "Copy caption";
    copyCaption.addEventListener("click", function () { copyText(record.description, copyCaption, "Copy caption"); });
    var copyPack = window.ClipCraft ? window.ClipCraft.platformCopy(record) : null;
    var copyShorts = document.createElement("button");
    copyShorts.type = "button";
    copyShorts.textContent = "Copy Shorts";
    copyShorts.addEventListener("click", function () { copyText((copyPack && copyPack.shorts) || record.title, copyShorts, "Copy Shorts"); });
    var copyReels = document.createElement("button");
    copyReels.type = "button";
    copyReels.textContent = "Copy Reels";
    copyReels.addEventListener("click", function () { copyText((copyPack && copyPack.reels) || record.description, copyReels, "Copy Reels"); });
    var copyTiktok = document.createElement("button");
    copyTiktok.type = "button";
    copyTiktok.textContent = "Copy TikTok";
    copyTiktok.addEventListener("click", function () { copyText((copyPack && copyPack.tiktok) || record.hook || record.title, copyTiktok, "Copy TikTok"); });
    var safeBtn = document.createElement("button");
    safeBtn.type = "button";
    safeBtn.textContent = "Safe zone";
    safeBtn.setAttribute("aria-pressed", "false");
    safeBtn.addEventListener("click", function () {
      var on = overlay.hidden;
      overlay.hidden = !on;
      overlay.dataset.zone = "all";
      safeBtn.setAttribute("aria-pressed", String(on));
      safeBtn.textContent = on ? "Hide safe zone" : "Safe zone";
    });
    var up = document.createElement("button");
    up.type = "button";
    up.textContent = "Helpful";
    up.addEventListener("click", function () { rateClipFeedback(record, "up", up); });
    var down = document.createElement("button");
    down.type = "button";
    down.textContent = "Not this";
    down.addEventListener("click", function () { rateClipFeedback(record, "down", down); });
    var editButton = document.createElement("button");
    editButton.type = "button";
    editButton.className = "edit-toggle";
    editButton.textContent = "Edit";
    editButton.setAttribute("aria-expanded", "false");
    editButton.addEventListener("click", function () {
      if (record.kind === "generated" && window.CFGen) window.CFGen.openEditor(record, card, video, editButton);
      else openEditor(record, card, video, editButton);
    });
    var again = document.createElement("button");
    again.type = "button";
    again.textContent = "Make another";
    again.addEventListener("click", newChat);
    var del = document.createElement("button");
    del.type = "button";
    del.className = "danger";
    del.textContent = "Delete";
    del.addEventListener("click", function () { deleteClip(record.id); });
    actions.append(share, download, editButton, copyTitle, copyCaption, copyShorts, copyReels, copyTiktok, safeBtn, up, down, again, del);
    var preview = document.createElement("div");
    preview.className = "clip-preview";
    preview.appendChild(video);
    var overlay = document.createElement("div");
    overlay.className = "safe-overlay";
    overlay.hidden = true;
    overlay.setAttribute("aria-hidden", "true");
    preview.appendChild(overlay);
    card.append(preview, title);
    if (record.why) {
      var why = document.createElement("p");
      why.className = "clip-why";
      why.textContent = record.why;
      card.appendChild(why);
    }
    if (record.scores) {
      var scores = document.createElement("div");
      scores.className = "score-row";
      [["Hook", record.scores.hook], ["Pacing", record.scores.pacing], ["Value", record.scores.value], ["Share", record.scores.share]].forEach(function (item) {
        if (typeof item[1] !== "number") return;
        var chip = document.createElement("span");
        chip.textContent = item[0] + " " + item[1];
        scores.appendChild(chip);
      });
      card.appendChild(scores);
    }
    if (record.editedAt && Date.now() - Date.parse(record.editedAt) < 15000) {
      var badge = document.createElement("p");
      badge.className = "updated-badge";
      badge.textContent = "Updated. The new version replaced the old one.";
      card.appendChild(badge);
    }
    card.append(description);
    var rated = ratingBlock(record);
    if (rated) card.appendChild(rated);
    card.append(actions);
    return card;
  }

  function memoryState() {
    return window.ClipMemory ? window.ClipMemory.loadMemory() : { prefs: {}, facts: [], rules: [] };
  }

  function rememberText(text, source) {
    if (!window.ClipMemory) return;
    window.ClipMemory.saveMemory(window.ClipMemory.learnFromText(window.ClipMemory.loadMemory(), text, source));
  }

  function rateClipFeedback(record, vote, button) {
    if (!window.ClipMemory) return;
    var next = window.ClipMemory.learnFromClip(window.ClipMemory.loadMemory(), {
      title: record.title,
      layout: record.layout,
      captionStyle: record.captionStyle,
      duration: record.duration,
      feedback: vote
    }, "thumbs");
    window.ClipMemory.saveMemory(next);
    record.feedback = vote;
    put("clips", record);
    button.textContent = vote === "up" ? "Saved" : "Noted";
    syncMemory();
  }

  function syncMemory() {
    if (!window.ClipMemory) return;
    var memory = window.ClipMemory.loadMemory();
    fetch("/api/ai", {
      method: "POST",
      headers: apiHeaders("chat"),
      body: JSON.stringify(Object.assign({ task: "memory", memory: memory }, logMeta()))
    }).catch(function () {});
  }

  function copyText(value, button, label) {
    var done = function () {
      button.textContent = "Copied";
      window.setTimeout(function () { button.textContent = label; }, 1200);
    };
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(value).then(done).catch(function () { done(); });
      return;
    }
    done();
  }

  function fileName(title) {
    var safe = String(title || "clip").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    return (safe || "clip") + ".mp4";
  }

  async function deleteClip(id) {
    await remove("clips", id);
    if (urls.has(id)) {
      URL.revokeObjectURL(urls.get(id));
      urls.delete(id);
    }
    chats.forEach(function (chat) {
      (chat.messages || []).forEach(function (message) {
        if (message.clipIds) message.clipIds = message.clipIds.filter(function (clipId) { return clipId !== id; });
      });
    });
    await Promise.all(chats.map(saveChat));
    paintQueueBadge(await all("clips"));
    paintThread();
    if (!document.getElementById("view-queue").hidden) paintQueue();
  }

  function paintQueueBadge(records) {
    var badge = document.getElementById("queue-count");
    badge.hidden = records.length === 0;
    badge.textContent = String(records.length);
  }

  async function paintQueue() {
    var host = document.getElementById("queue-list");
    var records = await all("clips");
    records.sort(function (a, b) { return String(b.createdAt).localeCompare(String(a.createdAt)); });
    paintQueueBadge(records);
    host.replaceChildren();
    if (!records.length) {
      var note = document.createElement("p");
      note.className = "empty-queue";
      note.textContent = "No clips yet. Drop a video in a new chat.";
      host.appendChild(note);
      return;
    }
    records.forEach(function (record) { host.appendChild(clipCard(record)); });
    if (records.length > 1 && window.ClipCraft) {
      var zip = document.createElement("button");
      zip.type = "button";
      zip.className = "download";
      zip.textContent = "Download all as ZIP";
      zip.addEventListener("click", async function () {
        var files = [];
        for (var i = 0; i < records.length; i += 1) {
          var buf = await records[i].blob.arrayBuffer();
          files.push({ name: fileName(records[i].title), data: new Uint8Array(buf) });
        }
        var blob = new Blob([window.ClipCraft.zipStore(files)], { type: "application/zip" });
        var link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = "clip-farmer-clips.zip";
        link.click();
      });
      host.appendChild(zip);
    }
  }

  async function paintStats() {
    var records = await all("clips");
    var host = document.getElementById("stats");
    host.replaceChildren();
    [
      [String(records.length), "Clips made"],
      [String(chats.length), "Chats"],
      [String(Math.max(0, credit.remaining)), "Credits left today"]
    ].forEach(function (item) {
      var article = document.createElement("article");
      var strong = document.createElement("strong");
      strong.textContent = item[0];
      article.append(strong, document.createTextNode(item[1]));
      host.appendChild(article);
    });
  }

  function paintLearned() {
    var host = document.getElementById("learned");
    host.replaceChildren();
    var intro = document.createElement("p");
    intro.textContent = "Clip Farmer keeps a private style profile in this browser. It learns from chat, clip edits, reference lookups, and Helpful / Not this. You can forget any item.";
    host.appendChild(intro);
    var memory = memoryState();
    var prefs = memory.prefs || {};
    var prefLine = document.createElement("p");
    prefLine.textContent = "Current defaults: " + [
      prefs.clipLength ? prefs.clipLength + " clips" : "clip length not set",
      prefs.layout ? prefs.layout + " layout" : "layout not set",
      prefs.captionStyle ? prefs.captionStyle + " captions" : "neon captions",
      prefs.tone ? prefs.tone + " tone" : "tone not set"
    ].join(" · ");
    host.appendChild(prefLine);
    var list = document.createElement("div");
    list.className = "memory-list";
    var items = (memory.facts || []).concat(memory.rules || []);
    if (!items.length) {
      var emptyMem = document.createElement("p");
      emptyMem.textContent = "Nothing saved yet. Chat about your game or niche, edit a clip, or rate a reply.";
      host.appendChild(emptyMem);
    }
    items.forEach(function (item) {
      var row = document.createElement("div");
      row.className = "memory-item";
      var text = document.createElement("span");
      text.textContent = (item.kind ? item.kind + ": " : "") + item.text;
      var forget = document.createElement("button");
      forget.type = "button";
      forget.textContent = "Forget";
      forget.addEventListener("click", function () {
        if (!window.ClipMemory) return;
        window.ClipMemory.saveMemory(window.ClipMemory.forgetItem(window.ClipMemory.loadMemory(), item.id));
        paintLearned();
        syncMemory();
      });
      row.append(text, forget);
      list.appendChild(row);
    });
    host.appendChild(list);
    if (items.length) {
      var clear = document.createElement("button");
      clear.type = "button";
      clear.className = "text-link";
      clear.textContent = "Forget everything";
      clear.addEventListener("click", function () {
        if (!window.ClipMemory) return;
        window.ClipMemory.saveMemory(window.ClipMemory.clearMemory());
        paintLearned();
        syncMemory();
      });
      host.appendChild(clear);
    }
  }

  function paintSettings() {
    var host = document.getElementById("settings");
    host.replaceChildren();
    var limits = document.createElement("p");
    limits.textContent = "Files can be mp4, mov, or webm, up to " + LIMITS.MAX_VIDEO_MINUTES + " minutes and " + LIMITS.MAX_FILE_MB + " MB. Guests get " + LIMITS.GUEST_CLIPS_PER_DAY + " free clips a day, no account needed. A free account gets " + LIMITS.SIGNED_IN_CLIPS_PER_DAY + " a day. Trims, caption fixes and re-exports are free. A file you attach is processed on this device and is not uploaded. A YouTube or Twitch link is sent to the clip server.";
    var theme = document.createElement("p");
    var toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "phone-setup-btn";
    toggle.textContent = currentTheme() === "light" ? "Use dark theme" : "Use light theme";
    toggle.addEventListener("click", function () {
      applyTheme(currentTheme() === "light" ? "dark" : "light");
      toggle.textContent = currentTheme() === "light" ? "Use dark theme" : "Use light theme";
    });
    theme.appendChild(toggle);
    var account = document.createElement("p");
    var link = document.createElement("a");
    link.className = "text-link";
    if (session) {
      link.href = "dashboard.html";
      link.textContent = "Open your desk";
    } else {
      link.href = "login.html";
      link.textContent = "Free account: " + LIMITS.SIGNED_IN_CLIPS_PER_DAY + " clips a day";
    }
    link.style.minHeight = "44px";
    link.style.display = "inline-flex";
    link.style.alignItems = "center";
    account.appendChild(link);
    var desktop = document.createElement("p");
    var desktopLink = document.createElement("a");
    desktopLink.className = "text-link";
    desktopLink.href = "index.html#download";
    desktopLink.textContent = "Desktop app (Pro)";
    desktopLink.style.minHeight = "44px";
    desktopLink.style.display = "inline-flex";
    desktopLink.style.alignItems = "center";
    desktop.appendChild(desktopLink);
    var helpersHead = document.createElement("h3");
    helpersHead.textContent = "AI helpers (all free)";
    var helpersNote = document.createElement("p");
    helpersNote.textContent = "Big models download once and stay in this browser. Your video never leaves this device." + (phoneMode().disableHeavyHelpers ? " Phone Mode is on, so the hype detector and sharper captions stay off to keep this device from running out of memory." : "");
    var list = document.createElement("div");
    list.className = "ai-helpers";
    var prefs = aiPrefs();
    Object.keys(AI_INFO).forEach(function (key) {
      var info = AI_INFO[key];
      var row = document.createElement("label");
      row.className = "ai-helper";
      var box = document.createElement("input");
      box.type = "checkbox";
      box.checked = !!prefs[key];
      box.dataset.helper = key;
      if ((key === "hype" || key === "sharp") && phoneMode().disableHeavyHelpers) box.disabled = true;
      box.addEventListener("change", function () { setAiPref(key, box.checked); });
      var text = document.createElement("span");
      var strong = document.createElement("strong");
      strong.textContent = info.name;
      var size = document.createElement("small");
      size.textContent = " · " + info.size;
      var about = document.createElement("span");
      about.className = "ai-about";
      about.textContent = info.about;
      text.append(strong, size, about);
      row.append(box, text);
      list.appendChild(row);
    });
    var rolesHead = document.createElement("h3");
    rolesHead.textContent = "Clip planning roles";
    var rolesNote = document.createElement("p");
    rolesNote.className = "roles-note";
    rolesNote.textContent = "When you generate or package a clip, Analyst, Researcher, and Trend Scout help with the story, facts, and hook. They run on free Cloudflare AI unless you add a key below, and they skip extra work when it is not needed.";
    var phoneHead = document.createElement("h3");
    phoneHead.textContent = "Use on Phone / Install App";
    var phoneNote = document.createElement("p");
    phoneNote.textContent = "Add Clip Farmer to your Home Screen, pick videos from Camera Roll or paste a link, then save finished clips with Save to Phone / Share.";
    var phoneBtn = document.createElement("button");
    phoneBtn.type = "button";
    phoneBtn.className = "phone-setup-btn";
    phoneBtn.textContent = "Phone setup";
    phoneBtn.addEventListener("click", openPhoneSetup);
    var phoneWrap = document.createElement("p");
    phoneWrap.appendChild(phoneBtn);
    host.append(limits, phoneHead, phoneNote, phoneWrap, helpersHead, helpersNote, list, rolesHead, rolesNote, byokPanel(), theme, account, desktop);
  }

  function openPhoneSetup() {
    var modal = document.getElementById("phone-setup-modal");
    if (!modal) return;
    if (window.CFPhoneUI) window.CFPhoneUI.fillGuide(modal);
    if (typeof modal.showModal === "function") modal.showModal();
    else modal.setAttribute("open", "");
  }

  function byokPanel() {
    var wrap = document.createElement("div");
    wrap.className = "byok-panel";
    var head = document.createElement("h3");
    head.textContent = "AI Providers / BYOK";
    var note = document.createElement("p");
    note.textContent = "Free Cloudflare AI stays the default. Keys stay in this browser only. They are sent on a private request header when you use chat, clip planning, or ratings, and they are never stored on the server.";
    var state = byokState();
    var modeRow = document.createElement("div");
    modeRow.className = "byok-mode";
    [["all", "Use one provider for everything"], ["per-task", "Pick a provider per task"]].forEach(function (item) {
      var label = document.createElement("label");
      var radio = document.createElement("input");
      radio.type = "radio";
      radio.name = "byok-mode";
      radio.checked = state.mode === item[0];
      radio.addEventListener("change", function () {
        var next = byokState();
        next.mode = item[0];
        saveByok(next);
        paintSettings();
      });
      label.append(radio, document.createTextNode(" " + item[1]));
      modeRow.appendChild(label);
    });
    wrap.append(head, note, modeRow);
    if (state.mode === "all") wrap.appendChild(providerSelect("Active provider", state.active, function (value) {
      var next = byokState();
      next.active = value;
      saveByok(next);
      paintSettings();
    }));
    else {
      wrap.appendChild(providerSelect("Chat", state.tasks.chat, function (value) {
        var next = byokState();
        next.tasks.chat = value;
        saveByok(next);
      }));
      wrap.appendChild(providerSelect("Clip planning", state.tasks.swarm, function (value) {
        var next = byokState();
        next.tasks.swarm = value;
        saveByok(next);
      }));
      wrap.appendChild(providerSelect("Ratings", state.tasks.rate, function (value) {
        var next = byokState();
        next.tasks.rate = value;
        saveByok(next);
      }));
    }
    BYOK_PROVIDERS.filter(function (item) { return item.id !== "cloudflare"; }).forEach(function (item) {
      wrap.appendChild(providerKeyRow(item, state));
    });
    return wrap;
  }

  function providerSelect(labelText, value, onChange) {
    var row = document.createElement("label");
    row.className = "byok-select";
    var span = document.createElement("span");
    span.textContent = labelText;
    var select = document.createElement("select");
    BYOK_PROVIDERS.forEach(function (item) {
      var option = document.createElement("option");
      option.value = item.id;
      option.textContent = item.name;
      if (item.id === value) option.selected = true;
      select.appendChild(option);
    });
    select.addEventListener("change", function () { onChange(select.value); });
    row.append(span, select);
    return row;
  }

  function providerKeyRow(item, state) {
    var row = document.createElement("div");
    row.className = "byok-key";
    var title = document.createElement("strong");
    title.textContent = item.name;
    var hint = document.createElement("small");
    hint.textContent = item.hint + (state.keys[item.id] ? " · saved in this browser" : "");
    var input = document.createElement("input");
    input.type = "password";
    input.autocomplete = "off";
    input.spellcheck = false;
    input.placeholder = state.keys[item.id] ? "Saved key hidden" : "Paste API key";
    input.setAttribute("aria-label", item.name + " API key");
    var actions = document.createElement("div");
    actions.className = "byok-actions";
    var save = document.createElement("button");
    save.type = "button";
    save.textContent = "Save";
    save.addEventListener("click", function () {
      var next = byokState();
      var value = input.value.trim();
      if (!value) return;
      next.keys[item.id] = value;
      saveByok(next);
      paintSettings();
    });
    var clear = document.createElement("button");
    clear.type = "button";
    clear.textContent = "Clear";
    clear.addEventListener("click", function () {
      var next = byokState();
      delete next.keys[item.id];
      if (next.active === item.id) next.active = "cloudflare";
      ["chat", "swarm", "rate"].forEach(function (task) {
        if (next.tasks[task] === item.id) next.tasks[task] = "cloudflare";
      });
      saveByok(next);
      paintSettings();
    });
    var test = document.createElement("button");
    test.type = "button";
    test.textContent = "Test";
    var status = document.createElement("p");
    status.className = "byok-status";
    status.setAttribute("role", "status");
    test.addEventListener("click", async function () {
      var key = input.value.trim() || String(byokState().keys[item.id] || "");
      if (!key) {
        status.textContent = "Paste a key first.";
        return;
      }
      status.textContent = "Testing…";
      test.disabled = true;
      try {
        var headers = { "content-type": "application/json", "x-clipfarmer": "1", "x-cf-ai-provider": item.id, "x-cf-ai-key": key };
        var response = await fetch("/api/ai", {
          method: "POST",
          headers: headers,
          body: JSON.stringify(Object.assign({ task: "byok_test" }, logMeta()))
        });
        var data = {};
        try { data = await response.json(); } catch (error) { data = {}; }
        status.textContent = data.message || (response.ok ? item.name + " key works." : item.name + " didn't accept that key.");
      } catch (error) {
        status.textContent = "Couldn't reach the tester. Try again.";
      }
      test.disabled = false;
    });
    actions.append(save, clear, test);
    row.append(title, hint, input, actions, status);
    return row;
  }

  var STEP_ORDER = ["read", "audio", "model", "transcribe", "moments", "edit"];

  function progressList(steps) {
    var card = document.createElement("article");
    card.className = "progress-card";
    card.setAttribute("aria-live", "polite");
    var done = (steps || []).filter(function (step) { return step.state === "done"; }).length;
    var running = (steps || []).find(function (step) { return step.state === "run"; });
    var order = job && job.stepOrder ? job.stepOrder : STEP_ORDER;
    var slot = running ? order.indexOf(running.id) : done;
    if (slot < 0) slot = done;
    var ratio = running && typeof running.ratio === "number" ? running.ratio : (running ? 0.4 : 1);
    var overall = Math.max(0.05, Math.min(1, (slot + ratio) / order.length));
    var bar = document.createElement("div");
    bar.className = "bar";
    bar.setAttribute("role", "progressbar");
    bar.setAttribute("aria-valuemin", "0");
    bar.setAttribute("aria-valuemax", "100");
    bar.setAttribute("aria-valuenow", String(Math.round(overall * 100)));
    var fill = document.createElement("span");
    fill.style.width = Math.round(overall * 100) + "%";
    bar.appendChild(fill);
    var estimate = document.createElement("p");
    estimate.className = "estimate";
    var guess = job && job.estimateSec ? job.estimateSec : 45;
    var elapsed = job && job.startedAt ? (Date.now() - job.startedAt) / 1000 : 0;
    var left = Math.max(5, Math.round(guess - elapsed));
    var downloading = running && /^Downloading/.test(running.label || "") && running.ratio != null && running.ratio < 1;
    estimate.textContent = overall > 0.95 ? "Almost done" : (downloading
      ? "Step " + (slot + 1) + " of " + order.length + ". One-time download, after this it's instant."
      : "Step " + Math.min(order.length, slot + 1) + " of " + order.length + " · about " + left + " s left · " + Math.round(elapsed) + " s so far");
    var list = document.createElement("ol");
    (steps || []).forEach(function (step) {
      var item = document.createElement("li");
      item.dataset.state = step.state || "wait";
      var dot = document.createElement("span");
      dot.className = "dot";
      var label = document.createElement("span");
      label.textContent = step.label;
      item.append(dot, label);
      list.appendChild(item);
    });
    var foot = document.createElement("div");
    foot.className = "progress-foot";
    var tip = document.createElement("p");
    tip.textContent = "Keep this tab open. Your video stays on this device.";
    foot.appendChild(tip);
    if (job) {
      var stop = document.createElement("button");
      stop.type = "button";
      stop.className = "stop-job";
      stop.textContent = "Cancel";
      stop.addEventListener("click", cancelJob);
      foot.appendChild(stop);
    }
    card.append(bar, estimate, list, foot);
    return card;
  }

  function thinkingBubble() {
    var wrap = document.createElement("div");
    wrap.className = "thinking";
    wrap.setAttribute("role", "status");
    wrap.setAttribute("aria-label", "Clip Farmer is thinking");
    var avatar = document.createElement("img");
    avatar.className = "cf-avatar";
    avatar.src = "favicon.svg";
    avatar.alt = "";
    var bubble = document.createElement("span");
    bubble.className = "dots";
    for (var d = 0; d < 3; d += 1) bubble.appendChild(document.createElement("i"));
    wrap.append(avatar, bubble);
    return wrap;
  }

  async function paintThread() {
    var chat = activeChat();
    var nodes = [empty];
    empty.hidden = !!(chat && chat.messages && chat.messages.length);
    if (!chat) {
      thread.replaceChildren(empty);
      return;
    }
    var records = await all("clips");
    var byId = new Map(records.map(function (record) { return [record.id, record]; }));
    var fragment = document.createDocumentFragment();
    fragment.appendChild(empty);
    chat.messages.forEach(function (message) {
      var block = document.createElement("div");
      block.className = "message";
      if (message.role === "user") {
        var bubble = document.createElement("div");
        bubble.className = "user-bubble";
        bubble.textContent = message.fileName ? message.text + "\n" + message.fileName : message.text;
        bubble.style.whiteSpace = "pre-wrap";
        block.appendChild(bubble);
      } else if (message.kind === "progress") {
        block.appendChild(progressList(message.steps));
        if (message.clipIds && message.clipIds.length) {
          var early = document.createElement("div");
          early.className = "clip-grid";
          message.clipIds.forEach(function (id) {
            var record = byId.get(id);
            if (record) early.appendChild(clipCard(record));
          });
          block.appendChild(early);
        }
      } else if (message.kind === "cloud") {
        block.appendChild(cloudCard(message));
      } else if ((message.kind === "gen" || message.kind === "refs") && window.CFGen) {
        block.appendChild(window.CFGen.renderMessage(message, byId));
      } else if (message.kind === "nudge") {
        block.appendChild(nudgeCard(message));
      } else if (message.kind === "clips") {
        var grid = document.createElement("div");
        grid.className = "clip-grid";
        (message.clipIds || []).forEach(function (id) {
          var record = byId.get(id);
          if (record) grid.appendChild(clipCard(record));
        });
        if (!grid.childElementCount) {
          var gone = document.createElement("p");
          gone.className = "note";
          gone.textContent = "Those clips were deleted from this browser.";
          block.appendChild(gone);
        } else {
          block.appendChild(grid);
        }
      } else {
        if (message.typing) {
          block.appendChild(thinkingBubble());
        } else {
          var note = document.createElement("div");
          note.className = "note";
          note.dataset.id = message.id;
          note.textContent = message.text;
          block.appendChild(note);
          if (!message.typing && message.text) {
            var react = document.createElement("div");
            react.className = "reply-react";
            var good = document.createElement("button");
            good.type = "button";
            good.textContent = "Helpful";
            good.addEventListener("click", function () { rememberText("liked that reply", "thumbs"); good.textContent = "Saved"; });
            var bad = document.createElement("button");
            bad.type = "button";
            bad.textContent = "Not this";
            bad.addEventListener("click", function () { rememberText("that reply missed, be more direct", "thumbs"); bad.textContent = "Noted"; });
            react.append(good, bad);
            block.appendChild(react);
          }
        }
      }
      fragment.appendChild(block);
    });
    thread.replaceChildren(fragment);
    thread.scrollTop = thread.scrollHeight;
  }

  function requestedClips(text) {
    var match = String(text || "").match(/\b(\d+)\s+clips?\b/i);
    var count = match ? Number(match[1]) : 1;
    if (!isFinite(count) || count < 1) count = 3;
    return Math.min(LIMITS.MAX_CLIPS_PER_JOB, Math.round(count));
  }


  /* ---------- quick fixes: trim, caption text, hook, layout, re-export ---------- */
  function fmtTime(sec) {
    sec = Math.max(0, Number(sec) || 0);
    var m = Math.floor(sec / 60);
    var s = sec - m * 60;
    return m + ":" + (s < 10 ? "0" : "") + s.toFixed(1);
  }

  function wordsBetween(words, a, b) {
    return (words || []).filter(function (w) { return w && w.text && w.end > a + 0.05 && w.start < b - 0.05; });
  }

  function retime(old, text, a, b) {
    var tokens = String(text || "").trim().split(/\s+/).filter(Boolean);
    if (!tokens.length) return [];
    if (tokens.length === old.length) {
      return tokens.map(function (t, i) { return { text: t, start: old[i].start, end: old[i].end }; });
    }
    var from = old.length ? Math.max(a, old[0].start) : a;
    var to = old.length ? Math.min(b, old[old.length - 1].end) : b;
    if (to - from < 0.3 * tokens.length) { from = a; to = b; }
    var step = (to - from) / tokens.length;
    return tokens.map(function (t, i) { return { text: t, start: from + step * i, end: from + step * (i + 1) }; });
  }

  function sourceInfo(record) {
    var chat = chats.find(function (c) { return c.id === record.chatId; });
    return chat && chat.sources && record.sourceId ? chat.sources[record.sourceId] : null;
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function openEditor(record, card, video, toggle) {
    var existing = card.querySelector(".editor");
    if (existing) {
      existing.remove();
      card.classList.remove("editing");
      toggle.setAttribute("aria-expanded", "false");
      toggle.textContent = "Edit";
      return;
    }
    toggle.setAttribute("aria-expanded", "true");
    toggle.textContent = "Close editor";
    card.classList.add("editing");
    var src = sourceInfo(record);
    var clipEnd = record.start + record.duration;
    var maxEnd = src && src.duration ? src.duration : clipEnd;
    var baseWords = src && src.words ? src.words : (record.words || []);
    var state = { start: record.start, end: clipEnd, layout: record.layout || "fit", captionStyle: record.captionStyle || (memoryState().prefs && memoryState().prefs.captionStyle) || "neon", corner: record.corner || "br", dirty: false };
    var panel = el("div", "editor");
    panel.appendChild(el("h4", "", "Quick fixes"));

    var captionBox = document.createElement("textarea");
    function refreshCaptions() {
      if (state.dirty) return;
      captionBox.value = wordsBetween(baseWords, state.start, state.end).map(function (w) { return w.text; }).join(" ");
    }

    function trimRow(label, key) {
      var row = el("div", "trim-row");
      var name = el("span", "trim-label", label);
      var value = el("output", "trim-value");
      function paint() {
        value.textContent = fmtTime(state[key]);
        lengthNote.textContent = "Clip length " + (state.end - state.start).toFixed(1) + " s";
      }
      function nudge(delta) {
        var next = Math.round((state[key] + delta) * 10) / 10;
        if (key === "start") next = Math.max(0, Math.min(next, state.end - 1));
        else next = Math.min(maxEnd, Math.max(next, state.start + 1));
        if (window.ClipCraft && baseWords.length) {
          var snapped = window.ClipCraft.snapToWords({ start: key === "start" ? next : state.start, end: key === "end" ? next : state.end }, baseWords, maxEnd, { minLen: 1, maxLen: 58 });
          next = key === "start" ? snapped.start : snapped.end;
        }
        state[key] = next;
        paint();
        refreshCaptions();
      }
      var minus = el("button", "", "-0.5 s");
      minus.type = "button";
      minus.setAttribute("aria-label", label + " half a second earlier");
      minus.addEventListener("click", function () { nudge(-0.5); });
      var plus = el("button", "", "+0.5 s");
      plus.type = "button";
      plus.setAttribute("aria-label", label + " half a second later");
      plus.addEventListener("click", function () { nudge(0.5); });
      var here = el("button", "", key === "start" ? "Start here" : "End here");
      here.type = "button";
      here.title = "Use the current spot in the preview";
      here.addEventListener("click", function () {
        var at = record.start + (video.currentTime || 0);
        nudge(at - state[key]);
      });
      row.append(name, minus, value, plus, here);
      row.paint = paint;
      return row;
    }
    var lengthNote = el("p", "editor-note");
    var startRow = trimRow("Start", "start");
    var endRow = trimRow("End", "end");
    panel.append(startRow, endRow, lengthNote);
    startRow.paint();
    endRow.paint();

    var hookLabel = el("label", "editor-field");
    hookLabel.appendChild(el("span", "", "Hook (big text in the first 2 seconds, leave empty for none)"));
    var hookInput = document.createElement("input");
    hookInput.type = "text";
    hookInput.maxLength = 60;
    hookInput.value = record.hook || "";
    hookLabel.appendChild(hookInput);
    panel.appendChild(hookLabel);

    var capLabel = el("label", "editor-field");
    capLabel.appendChild(el("span", "", baseWords.length ? "Captions (fix any wrong words, timing stays matched)" : "Captions (type the words to show)"));
    captionBox.rows = 3;
    captionBox.addEventListener("input", function () { state.dirty = true; });
    capLabel.appendChild(captionBox);
    panel.appendChild(capLabel);
    refreshCaptions();

    var layoutRow = el("div", "layout-row");
    layoutRow.setAttribute("role", "group");
    layoutRow.setAttribute("aria-label", "Layout");
    layoutRow.appendChild(el("span", "trim-label", "Layout"));
    [["fit", "Fit (blurred edges)"], ["fill", typeof record.frameX === "number" ? "Fill (follows the main person)" : "Fill (crop to 9:16)"], ["split", "Split (game + facecam)"]].forEach(function (opt) {
      var b = el("button", "", opt[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", String(state.layout === opt[0]));
      b.addEventListener("click", function () {
        state.layout = opt[0];
        layoutRow.querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
        b.setAttribute("aria-pressed", "true");
      });
      layoutRow.appendChild(b);
    });
    panel.appendChild(layoutRow);

    var cornerRow = el("div", "layout-row");
    cornerRow.setAttribute("role", "group");
    cornerRow.setAttribute("aria-label", "Facecam corner");
    cornerRow.appendChild(el("span", "trim-label", "Cam"));
    [["tl", "Top left"], ["tr", "Top right"], ["bl", "Bottom left"], ["br", "Bottom right"]].forEach(function (opt) {
      var b = el("button", "", opt[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", String(state.corner === opt[0]));
      b.addEventListener("click", function () {
        state.corner = opt[0];
        state.layout = "split";
        cornerRow.querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
        b.setAttribute("aria-pressed", "true");
      });
      cornerRow.appendChild(b);
    });
    panel.appendChild(cornerRow);

    var capRow = el("div", "layout-row");
    capRow.setAttribute("role", "group");
    capRow.setAttribute("aria-label", "Caption style");
    capRow.appendChild(el("span", "trim-label", "Captions"));
    [["clean", "Clean"], ["hype", "Hype"], ["hormozi", "Hormozi"], ["neon", "Neon"]].forEach(function (opt) {
      var b = el("button", "", opt[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", String(state.captionStyle === opt[0]));
      b.addEventListener("click", function () {
        state.captionStyle = opt[0];
        capRow.querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
        b.setAttribute("aria-pressed", "true");
      });
      capRow.appendChild(b);
    });
    panel.appendChild(capRow);

    var status = el("p", "editor-status");
    status.setAttribute("aria-live", "polite");
    var go = el("button", "editor-go", "Re-export clip (free)");
    go.type = "button";
    go.addEventListener("click", function () {
      var inRange = wordsBetween(baseWords, state.start, state.end);
      var words = state.dirty ? retime(inRange, captionBox.value, state.start, state.end) : inRange;
      runEdit(record, {
        start: state.start,
        end: state.end,
        words: words,
        hook: hookInput.value,
        layout: state.layout,
        captionStyle: state.captionStyle,
        corner: state.corner
      }, status, panel);
    });
    panel.append(go, status);
    card.appendChild(panel);
    panel.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  function setPanelBusy(panel, on) {
    if (!panel) return;
    panel.querySelectorAll("button, input, textarea").forEach(function (node) { node.disabled = on; });
  }

  async function fetchSample() {
    var response = await fetch("media/sample-clip.mp4");
    if (!response.ok) throw new Error("missing");
    var blob = await response.blob();
    return new File([blob], "sample-clip.mp4", { type: "video/mp4" });
  }

  function askForSource(record, params, status, panel) {
    status.replaceChildren();
    status.appendChild(document.createTextNode("To re-export after a refresh I need the original video once more (" + (record.sourceName || "the same file") + "). It still never leaves your device. "));
    var pick = el("button", "text-link", "Pick the original video");
    pick.type = "button";
    var input = document.createElement("input");
    input.type = "file";
    input.accept = "video/*,.mp4,.mov,.webm";
    input.hidden = true;
    input.addEventListener("change", function () {
      var f = input.files && input.files[0];
      if (!f) return;
      sources.set(record.sourceId, f);
      runEdit(record, params, status, panel);
    });
    pick.addEventListener("click", function () { input.click(); });
    status.append(pick, input);
  }

  async function runEdit(record, params, status, panel) {
    if (busy || edit) {
      status.textContent = "Another clip is still being made. This will be free to re-export as soon as it finishes.";
      return;
    }
    if (!record.sourceId) {
      status.textContent = "This clip was made before quick fixes existed, so I can't re-export it. Make it again and the editor will work.";
      return;
    }
    var needBuffer = workerSource !== record.sourceId;
    var source = sources.get(record.sourceId);
    if (needBuffer && !source && record.sourceName === "sample-clip.mp4") {
      try { source = await fetchSample(); sources.set(record.sourceId, source); } catch (error) { source = null; }
    }
    if (needBuffer && !source) {
      askForSource(record, params, status, panel);
      return;
    }
    edit = { id: crypto.randomUUID(), record: record, params: params, status: status, panel: panel, startedAt: Date.now() };
    setPanelBusy(panel, true);
    status.textContent = "Re-exporting... 0%";
    var msg = {
      type: "rerender",
      jobId: edit.id,
      sourceId: record.sourceId,
      start: params.start,
      end: params.end,
      words: params.words,
      hook: params.hook,
      layout: params.layout,
      frameX: params.layout === "fill" && typeof record.frameX === "number" ? record.frameX : undefined,
      captionStyle: params.captionStyle,
      corner: params.corner
    };
    var transfer = [];
    if (needBuffer) {
      var buffer = await source.arrayBuffer();
      msg.buffer = buffer;
      transfer = [buffer];
    }
    ensureWorker().postMessage(msg, transfer);
  }

  async function finishEdit(clip) {
    var current = edit;
    edit = null;
    var record = await getClip(current.record.id);
    if (!record) return;
    workerSource = record.sourceId;
    record.blob = new Blob([clip.data], { type: "video/mp4" });
    record.start = clip.start;
    record.duration = clip.duration;
    record.hook = clip.hook;
    record.layout = clip.layout || current.params.layout;
    record.captionStyle = clip.captionStyle || current.params.captionStyle;
    record.corner = clip.corner || current.params.corner;
    if (clip.layout === "fill") record.frameX = typeof clip.frameX === "number" ? clip.frameX : null;
    if (window.ClipMemory) window.ClipMemory.saveMemory(window.ClipMemory.learnFromClip(window.ClipMemory.loadMemory(), record, "edit"));
    if (record.rating && record.rating.state === "done") record.rating.stale = true;
    record.words = current.params.words;
    record.editedAt = new Date().toISOString();
    await put("clips", record);
    if (urls.has(record.id)) {
      URL.revokeObjectURL(urls.get(record.id));
      urls.delete(record.id);
    }
    await paintThread();
    if (!document.getElementById("view-queue").hidden) paintQueue();
  }

  function cancelJob() {
    if (!job) return;
    if (worker) worker.terminate();
    worker = null;
    workerSource = null;
    warmed = false;
    failJob("Stopped. Press Pick a video or Try a sample to start again.");
  }

  /* ---------- account nudge + upgrade path (shown only after the first clip) ---------- */
  function nudgeCard(message) {
    var card = el("article", "nudge-card");
    var left = Math.max(0, credit.remaining);
    if (session) {
      card.appendChild(el("h3", "", "Want to go bigger?"));
      card.appendChild(el("p", "", "You have " + left + " clips left today. For long streams, YouTube and Twitch links, and posting after you approve, get the desktop app."));
    } else {
      card.appendChild(el("h3", "", "Your first clip is ready"));
      card.appendChild(el("p", "", "You still have " + left + " free clips today, no account needed. If you want more:"));
      var list = el("ul");
      list.appendChild(el("li", "", "Free account: " + LIMITS.SIGNED_IN_CLIPS_PER_DAY + " clips a day instead of " + LIMITS.GUEST_CLIPS_PER_DAY + "."));
      list.appendChild(el("li", "", "Desktop app: long streams, YouTube and Twitch links, posting after you approve."));
      card.appendChild(list);
    }
    var row = el("div", "nudge-actions");
    if (!session) {
      var account = el("a", "nudge-primary", "Create a free account");
      account.href = "signup.html";
      row.appendChild(account);
    }
    var desktop = el("a", "nudge-secondary", "Get the desktop app");
    desktop.href = "index.html#download";
    row.appendChild(desktop);
    var later = el("button", "nudge-secondary", "Not now");
    later.type = "button";
    later.addEventListener("click", async function () {
      var chat = activeChat();
      if (chat) {
        chat.messages = chat.messages.filter(function (m) { return m.id !== message.id; });
        await saveChat(chat);
      }
      paintThread();
    });
    row.appendChild(later);
    card.appendChild(row);
    return card;
  }

  /* ---------- warm-up: fetch the video engine + speech model before the first job ---------- */
  function warmUp() {
    if (warmed || !window.crossOriginIsolated) return;
    var connection = navigator.connection;
    if (connection && connection.saveData) return;
    warmed = true;
    ensureWorker().postMessage({ type: "warm", sharp: aiForJob().sharp });
  }

  /* ---------- replies for the browser version ---------- */
  function chatReply(text) {
    var t = String(text || "").toLowerCase();
    var left = Math.max(0, credit.remaining);
    if (/https?:\/\/|youtu\.be|youtube\.com|twitch\.tv/.test(t)) {
      return "Paste a full YouTube or Twitch link in this chat and say how many clips, for example “make 2 clips”. Other links still need the desktop app. A video saved on your device works with Pick a video.";
    }
    if (/\byoutube\b|\btwitch\b/.test(t)) {
      return "Paste the YouTube or Twitch link in this chat and say how many clips, for example “make 2 clips”. A video saved on your device still works with Pick a video.";
    }
    if (/\b(upload|uploaded|privacy|private|safe|server|stored|store|data)\b/.test(t)) {
      return "No, your video isn't uploaded. Everything happens inside this browser tab on your device. Finished clips are saved only in this browser until you delete them. The first run downloads the free video engine and speech model once, and that's all that comes over the network. Details are on the Privacy page (link at the bottom).";
    }
    if (/\b(credit|credits|limit|limits|how many|free|price|cost|pay|plan)\b/.test(t)) {
      return "Guests get " + LIMITS.GUEST_CLIPS_PER_DAY + " free clips a day and a free account gets " + LIMITS.SIGNED_IN_CLIPS_PER_DAY + ". They refill every day. Trims, caption fixes and re-exports are always free, and there's no watermark. You have " + left + " left today.";
    }
    if (/watermark/.test(t)) return "There's no watermark on clips you make here.";
    if (/\b(how (?:do|can) i|where (?:do|can) i).{0,40}\b(caption|captions|trim|edit|hook|layout)\b/.test(t) || /\b(caption|captions|subtitle|subtitles|trim|layout)\b/.test(t) && /\b(edit|change|fix|re-export)\b/.test(t)) {
      return "After a clip is made, press Edit under it. Move the start or end, fix caption words, change the hook, caption style, or layout, then press Re-export. It's free and stays on your device.";
    }
    if (/\b(hook idea|title idea|brainstorm|stream idea)\b/.test(t)) {
      return "A strong hook is a short promise in the first second, like a question or a surprise. Tell me the game or moment and I can sketch a few options. Drop a video when you want the clip itself.";
    }
    if (/\b(phone|mobile|iphone|android|ipad)\b/.test(t)) {
      return window.CFPhone ? window.CFPhone.phoneChatReply() : "It works on phones. Videos under 5 minutes are quickest on a phone, and keep this tab open while it works.";
    }
    if (/what can you do|\bhelp\b|how does|how do|what is this|what are you/.test(t)) {
      return "I can chat about clips, hooks, and growth, then turn a video into vertical Shorts with captions. Drop a file or paste a YouTube or Twitch link. You can trim, restyle captions, switch layout, and download. No signup and no watermark.";
    }
    if (/^(hi|hey|hello|yo|sup|hola|namaste)\b/.test(t)) {
      return "Hey. We can talk through a clip idea, or you can drop a video and I'll cut the best moments.";
    }
    if (/\b(thanks|thank you|thx|ty)\b/.test(t)) return "Anytime! Make another whenever you like.";
    if (/\b(generate|from scratch|ai video|make (me )?a (clip|short|video))\b/.test(t)) return "Switch to \u201cGenerate a clip\u201d above the message box and type an idea, like \u201ca funny short about cats hating Mondays\u201d. I\u2019ll write the script, paint the scenes, add a voice and captions.";
    return "In the browser version I make clips: press Pick a video or Try a sample, or attach a video and say \u201cmake 3 clips\u201d. Research, links and posting are in the desktop app.";
  }

  function creditEmptyMessage() {
    return session
      ? "That's all " + credit.limit + " clips for today. They refill tomorrow (midnight UTC, in " + resetLeft() + ")."
      : "You've used today's " + LIMITS.GUEST_CLIPS_PER_DAY + " free clips. Make a free account for " + LIMITS.SIGNED_IN_CLIPS_PER_DAY + " a day, or come back in " + resetLeft() + ".";
  }

  function fileProblem(next) {
    var name = String(next.name || "").toLowerCase();
    var type = next.type || "";
    var ok = /^video\//.test(type) || /mp4|webm|quicktime/.test(type) || /\.(mp4|mov|webm|m4v)$/.test(name);
    if (!ok) return "That file isn’t a video I can open. Try an mp4, mov, or webm.";
    if (next.size > MAX_BYTES) return "That file is over " + LIMITS.MAX_FILE_MB + " MB. Try a shorter video, paste a YouTube or Twitch link, or use the desktop app for the long ones.";
    return "";
  }

  async function saveRecordClip(record, button) {
    var name = fileName(record.title);
    var label = button ? button.textContent : "";
    try {
      if (window.CFPhoneUI && record.blob) {
        var result = await window.CFPhoneUI.saveClip(record.blob, name, record.title);
        if (button && result === "shared") {
          button.textContent = "Shared";
          window.setTimeout(function () { button.textContent = label; }, 1200);
        }
        return;
      }
    } catch (error) { /* fall through to download */ }
    var link = document.createElement("a");
    link.href = clipUrl(record);
    link.download = name;
    link.click();
  }

  function probeDuration(next) {
    return new Promise(function (resolve) {
      var url = URL.createObjectURL(next);
      var video = document.createElement("video");
      video.preload = "metadata";
      video.onloadedmetadata = function () {
        var duration = video.duration;
        video.removeAttribute("src");
        video.load();
        URL.revokeObjectURL(url);
        resolve(duration);
      };
      video.onerror = function () {
        URL.revokeObjectURL(url);
        resolve(NaN);
      };
      video.src = url;
    });
  }

  function paintFile() {
    fileRow.replaceChildren();
    fileRow.hidden = !file;
    if (!file) return;
    var chip = document.createElement("div");
    chip.className = "file-chip";
    var name = document.createElement("span");
    name.textContent = file.name;
    var removeButton = document.createElement("button");
    removeButton.type = "button";
    removeButton.setAttribute("aria-label", "Remove video");
    removeButton.textContent = "×";
    removeButton.addEventListener("click", function () {
      file = null;
      fileInput.value = "";
      paintFile();
    });
    chip.append(name, removeButton);
    fileRow.appendChild(chip);
  }

  function ensureWorker() {
    if (worker) return worker;
    worker = new Worker("app-worker.js?v=15", { type: "module" });
    workerSource = null;
    worker.onmessage = onWorker;
    worker.onerror = function () {
      var failText = window.CFPhone ? window.CFPhone.editorFailMessage(phoneEnv()) : "The editor hit a browser error. Reload the page and try a shorter video. Chrome or Edge work best.";
      if (job) failJob(failText);
      if (edit) {
        edit.status.textContent = failText;
        setPanelBusy(edit.panel, false);
        edit = null;
      }
    };
    return worker;
  }

  function keywordsFrom(text) {
    var interesting = ["wow", "insane", "clutch", "best", "huge", "holy", "finally", "record", "never", "shot", "win", "crazy", "amazing"];
    var found = [];
    String(text || "").toLowerCase().split(/\W+/).forEach(function (word) {
      if (interesting.indexOf(word) >= 0 && found.indexOf(word) < 0) found.push(word);
    });
    return found.slice(0, 6);
  }

  function onWorker(event) {
    var message = event.data || {};
    if (window.CFGen && window.CFGen.onWorker(message)) return;
    if (edit && message.jobId === edit.id) {
      if (message.type === "rerender-progress") {
        edit.status.textContent = "Re-exporting... " + Math.round(Math.max(0, Math.min(1, message.ratio || 0)) * 100) + "%";
      } else if (message.type === "need-source") {
        var retry = edit;
        edit = null;
        workerSource = null;
        setPanelBusy(retry.panel, false);
        runEdit(retry.record, retry.params, retry.status, retry.panel);
      } else if (message.type === "rerendered") {
        finishEdit(message.clip);
      } else if (message.type === "rerender-error") {
        edit.status.textContent = message.message || "That re-export didn't work. Try again.";
        setPanelBusy(edit.panel, false);
        edit = null;
      }
      return;
    }
    if (!job || message.jobId !== job.id) return;
    if (message.type === "clip") {
      var current = job;
      var made = message.clip;
      current.savePromise = current.savePromise.then(async function () {
        var id = crypto.randomUUID();
        await put("clips", {
          id: id,
          chatId: current.chatId,
          title: made.title,
          description: made.description,
          hook: made.hook,
          start: made.start,
          duration: made.duration,
          layout: made.layout || "fit",
          frameX: typeof made.frameX === "number" ? made.frameX : null,
          captionStyle: made.captionStyle || "neon",
          corner: made.corner || null,
          scores: made.scores || null,
          why: made.why || "",
          events: made.events || [],
          ai: made.ai || {},
          sourceId: current.sourceId,
          sourceName: current.sourceName,
          createdAt: new Date().toISOString(),
          blob: new Blob([made.data], { type: "video/mp4" })
        });
        current.clipIds.push(id);
        current.message.clipIds = current.clipIds.slice();
        var owner = chats.find(function (c) { return c.id === current.chatId; });
        if (owner) await saveChat(owner);
        paintQueueBadge(await all("clips"));
        if (job === current) await paintThread();
      });
      return;
    }
    if (message.type === "progress") {
      var steps = job.steps;
      var existing = steps.find(function (step) { return step.id === message.id; });
      steps.forEach(function (step) {
        if (step !== existing && step.state === "run") step.state = "done";
      });
      if (!existing) {
        existing = { id: message.id, label: message.label, state: "run", ratio: message.ratio };
        steps.push(existing);
      }
      existing.label = message.label;
      existing.ratio = message.ratio;
      existing.state = message.ratio === 1 ? "done" : "run";
      job.message.steps = steps.map(function (step) { return { id: step.id, label: step.label, state: step.state, ratio: step.ratio }; });
      var liveCard = thread.querySelector(".progress-card");
      if (liveCard) liveCard.replaceWith(progressList(job.message.steps));
      else paintThread();
      return;
    }
    if (message.type === "plan") {
      job.plan = message.count;
      auth.spendCredits(message.count).then(function (next) {
        credit.remaining = next.remaining;
        paintCredits();
        ensureWorker().postMessage({ type: "go", jobId: job.id });
      }).catch(function (error) {
        ensureWorker().postMessage({ type: "cancel", jobId: job.id });
        failJob(error.message || "Not enough credits today.");
      });
      return;
    }
    if (message.type === "done") finishJob(message);
    if (message.type === "error") failJob(message.message);
  }

  async function finishJob(message) {
    var current = job;
    if (!current) return;
    if (current.ticker) window.clearInterval(current.ticker);
    await current.savePromise;
    job = null;
    busy = false;
    sendButton.disabled = false;
    workerSource = current.sourceId;
    var chat = chats.find(function (c) { return c.id === current.chatId; });
    if (!chat) return;
    chat.sources = chat.sources || {};
    chat.sources[current.sourceId] = { name: current.sourceName, duration: message.audioSeconds, words: message.words || [] };
    for (var index = 0; index < current.clipIds.length; index += 1) {
      var record = await getClip(current.clipIds[index]);
      if (!record) continue;
      record.words = wordsBetween(message.words || [], record.start, record.start + record.duration);
      await put("clips", record);
    }
    current.message.kind = "clips";
    current.message.clipIds = current.clipIds.slice();
    delete current.message.steps;
    var seconds = Math.max(1, Math.round((message.ms || 0) / 1000));
    chat.messages.push({
      id: crypto.randomUUID(),
      role: "assistant",
      kind: "note",
      text: "Done in " + seconds + " s." + helperSummary(message.helpers, message.events) + " Press Edit under a clip to trim it, fix caption words, change the hook or switch layout, then re-export for free. Download saves it to your device."
    });
    var flag = session ? "cf-upgrade-shown" : "cf-nudge-shown";
    var shown = false;
    try { shown = localStorage.getItem(flag) === "1"; } catch (error) { shown = false; }
    if (!shown) {
      chat.messages.push({ id: crypto.randomUUID(), role: "assistant", kind: "nudge" });
      try { localStorage.setItem(flag, "1"); } catch (error) { /* ignore */ }
    }
    var words = (message.words || []).map(function (w) { return w.text; }).join(" ");
    try {
      localStorage.setItem("cf-learned", JSON.stringify({ keywords: keywordsFrom(words), at: new Date().toISOString() }));
    } catch (error) { /* ignore */ }
    await saveChat(chat);
    paintChatList();
    paintQueueBadge(await all("clips"));
    await paintThread();
    if (aiPrefs().rate) current.clipIds.forEach(function (id) { rateClip(id); });
    window.__cfTiming = {
      helpers: message.helpers || {},
      ms: message.ms,
      audioSeconds: message.audioSeconds,
      clips: current.clipIds.length
    };
    console.info("[cf] job " + JSON.stringify(window.__cfTiming));
  }

  function helperSummary(h, events) {
    if (!h) return "";
    var bits = [];
    if (h.writer) bits.push("free AI wrote the hooks and titles");
    if (h.frame) bits.push("auto-frame kept the main person in view");
    if (h.hype) {
      var heard = Array.from(new Set((events || []).map(function (e) { return e.label; }))).slice(0, 3);
      bits.push(heard.length ? "the hype detector heard " + heard.join(", ") : "the hype detector checked for laughs and cheers");
    }
    if (h.sharp) bits.push("sharper captions were on");
    if (!bits.length) return "";
    var text = bits.join(", ");
    return " " + text.charAt(0).toUpperCase() + text.slice(1) + ".";
  }

  var rating = new Set();
  async function rateClip(id) {
    if (rating.has(id)) return;
    var record = await getClip(id);
    if (!record) return;
    rating.add(id);
    record.rating = { state: "running" };
    await put("clips", record);
    refreshCards();
    var words = record.words || [];
    var transcript = words.map(function (w) { return w.text; }).join(" ");
    var got = await askAi({
      task: "rate",
      clip: {
        title: record.title,
        hook: record.hook,
        duration: record.duration,
        layout: record.layout,
        wordsPerSecond: record.duration ? words.length / record.duration : 0,
        events: record.events || [],
        transcript: transcript.slice(0, 1400)
      }
    }, 25000);
    rating.delete(id);
    record = await getClip(id);
    if (!record) return;
    record.rating = got && typeof got.score === "number" ? Object.assign({ state: "done", at: new Date().toISOString() }, got) : { state: "failed" };
    if (!(got && typeof got.score === "number")) reportError({ message: "Clip rating failed", code: "rate_failed", route: "/api/ai", kind: "ai", severity: "warn" });
    await put("clips", record);
    refreshCards();
  }
  var refreshTimer = null;
  function refreshCards() {
    if (refreshTimer) return;
    refreshTimer = window.setTimeout(async function () {
      refreshTimer = null;
      if (job || edit || typingCtl || document.querySelector(".thinking") || document.querySelector(".clip-card.editing")) { window.setTimeout(refreshCards, 900); return; }
      await paintThread();
      var queueView = document.getElementById("view-queue");
      if (queueView && !queueView.hidden) paintQueue();
    }, 250);
  }

  function ratingBlock(record) {
    var r = record.rating;
    if (!r) return null;
    var box = document.createElement("div");
    box.className = "rating";
    if (r.state === "running") {
      box.textContent = "Free AI models are rating this clip…";
      return box;
    }
    if (r.state !== "done") {
      var retry = document.createElement("button");
      retry.type = "button";
      retry.className = "text-link";
      retry.textContent = "Rating unavailable right now. Try again";
      retry.addEventListener("click", function () { rateClip(record.id); });
      box.appendChild(retry);
      return box;
    }
    var badge = document.createElement("span");
    badge.className = "rating-badge" + (r.score >= 8 ? " hot" : (r.score < 5 ? " low" : ""));
    badge.textContent = "★ " + r.score + "/10";
    var who = document.createElement("span");
    who.className = "rating-who";
    who.textContent = "from " + r.n + " free AI model" + (r.n === 1 ? "" : "s");
    box.append(badge, who);
    var tip = r.suggestions && r.suggestions[0] ? r.suggestions[0].text : "";
    if (tip) {
      var line = document.createElement("p");
      line.className = "rating-tip";
      line.textContent = "Tip: " + tip;
      box.appendChild(line);
    }
    var more = document.createElement("details");
    var sum = document.createElement("summary");
    sum.textContent = "Details";
    more.appendChild(sum);
    var names = { captions: "Captions", framing: "Framing", pacing: "Pacing", audio: "Audio", hook: "Hook", entertainment: "Fun to watch", shorts_fit: "Shorts fit" };
    var ul = document.createElement("ul");
    Object.keys(names).forEach(function (k) {
      if (r.subscores && typeof r.subscores[k] === "number") {
        var li = document.createElement("li");
        li.textContent = names[k] + ": " + r.subscores[k] + "/10";
        ul.appendChild(li);
      }
    });
    (r.suggestions || []).slice(1).forEach(function (s) {
      var li = document.createElement("li");
      li.textContent = "Tip: " + s.text;
      ul.appendChild(li);
    });
    (r.models || []).forEach(function (m) {
      var li = document.createElement("li");
      li.className = "rating-model";
      li.textContent = m.model + ": " + m.overall + (m.outlier ? " (left out, too far from the others)" : "");
      ul.appendChild(li);
    });
    more.appendChild(ul);
    var again = document.createElement("button");
    again.type = "button";
    again.className = "text-link";
    again.textContent = "Rate again";
    again.addEventListener("click", function () { rateClip(record.id); });
    more.appendChild(again);
    box.appendChild(more);
    return box;
  }

  async function failJob(text) {
    if (window.CFPhone && /out of memory|allocation|memory access out of bounds|ran out of memory/i.test(String(text || ""))) {
      text = window.CFPhone.memoryFailMessage(phoneEnv());
    }
    reportError({ message: text || "Clip job failed", code: "clip_job", route: "/app", kind: "clip", severity: "error" });
    var current = job;
    if (current && current.ticker) window.clearInterval(current.ticker);
    job = null;
    busy = false;
    sendButton.disabled = false;
    var chat = current ? chats.find(function (c) { return c.id === current.chatId; }) : null;
    if (!chat || !current) return;
    if (current.clipIds && current.clipIds.length) {
      current.message.kind = "clips";
      current.message.clipIds = current.clipIds.slice();
      chat.messages.push({ id: crypto.randomUUID(), role: "assistant", kind: "note", text: text });
    } else {
      current.message.kind = "note";
      current.message.text = text;
    }
    delete current.message.steps;
    await saveChat(chat);
    paintThread();
  }

  /* A pasted YouTube link often breaks after "?" when the box wraps it. Join that back. */
  function normalizeClipPrompt(text) {
    var lines = String(text || "").replace(/\r\n/g, "\n").split("\n");
    var out = [];
    for (var i = 0; i < lines.length; i += 1) {
      var line = lines[i].trim();
      if (!line) continue;
      var prev = out.length ? out[out.length - 1] : "";
      if (prev && /^https?:\/\//i.test(prev) && /^[A-Za-z0-9._~%=&+-]+$/.test(line) && !/^(make|clip|cut|give|please|pls)\b/i.test(line)) {
        if (/[?&=]$/.test(prev)) {
          out[out.length - 1] = prev + line;
          continue;
        }
        if (prev.indexOf("?") >= 0 && /^[A-Za-z0-9_]+=/.test(line)) {
          out[out.length - 1] = prev + "&" + line;
          continue;
        }
      }
      out.push(line);
    }
    return out.join("\n");
  }

  function hasSourceLink(text) {
    return /https?:\/\/(?:[\w-]+\.)?(?:youtube\.com|youtu\.be|twitch\.tv)\//i.test(text);
  }

  function explicitClipCount(text) {
    var match = String(text || "").match(/\b(\d+)\s+clips?\b/i);
    if (!match) return null;
    var n = Number(match[1]);
    if (!isFinite(n) || n < 1) return null;
    return Math.min(5, Math.round(n));
  }

  function sameOriginUrl(u) {
    try { return new URL(u, location.href).origin === location.origin; } catch (e) { return false; }
  }

  function cloudClipNode(clip, message) {
    var card = el("article", "clip-card");
    card.dataset.file = clip.file || "";
    var video = document.createElement("video");
    video.controls = true;
    video.playsInline = true;
    video.preload = "metadata";
    if (clip.url && sameOriginUrl(clip.url)) video.src = clip.url;
    if (clip.thumbnail_url && sameOriginUrl(clip.thumbnail_url)) video.poster = clip.thumbnail_url;
    card.appendChild(video);
    card.appendChild(el("h3", "", clip.title || ("Clip " + (clip.index || ""))));
    if (clip.why) card.appendChild(el("p", "clip-why", clip.why));
    if (clip.scores) {
      var cloudScores = el("div", "score-row");
      [["Hook", clip.scores.hook], ["Pacing", clip.scores.pacing], ["Value", clip.scores.value], ["Share", clip.scores.share]].forEach(function (item) {
        if (typeof item[1] === "number") cloudScores.appendChild(el("span", "", item[0] + " " + item[1]));
      });
      card.appendChild(cloudScores);
    }
    var credit = el("p", "");
    var who = (message.video && message.video.channel) || "the original creator";
    credit.appendChild(document.createTextNode("Credit: " + who));
    if (clip.source_link && /^https:\/\/(www\.|m\.)?(youtube\.com|youtu\.be|twitch\.tv)\//.test(clip.source_link)) {
      credit.appendChild(document.createTextNode(" · "));
      var link = el("a", "", "Watch original");
      link.href = clip.source_link;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      credit.appendChild(link);
    }
    card.appendChild(credit);
    var actions = el("div", "clip-actions");
    if (clip.url && sameOriginUrl(clip.url)) {
      var share = el("button", "share", window.CFPhone ? window.CFPhone.shareLabel(phoneEnv()) : "Share");
      share.type = "button";
      share.addEventListener("click", async function () {
        try {
          var response = await fetch(clip.url);
          var blob = await response.blob();
          if (window.CFPhoneUI) await window.CFPhoneUI.saveClip(blob, "clipfarmer-" + (clip.file || "clip.mp4"), clip.title || "Clip Farmer clip");
        } catch (error) {
          var fallback = document.createElement("a");
          fallback.href = clip.url;
          fallback.setAttribute("download", "clipfarmer-" + (clip.file || "clip.mp4"));
          fallback.click();
        }
      });
      var download = el("a", "text-link", "Download");
      download.href = clip.url;
      download.setAttribute("download", "clipfarmer-" + (clip.file || "clip.mp4"));
      actions.append(share, download);
    }
    if (window.ClipCraft) {
      var pack = window.ClipCraft.platformCopy(clip);
      [["Copy Shorts", pack.shorts], ["Copy Reels", pack.reels], ["Copy TikTok", pack.tiktok]].forEach(function (pair) {
        var btn = el("button", "", pair[0]);
        btn.type = "button";
        btn.addEventListener("click", function () { copyText(pair[1], btn, pair[0]); });
        actions.appendChild(btn);
      });
    }
    actions.appendChild(el("span", "", Math.round(clip.duration || 0) + "s · deleted in 1 hour"));
    card.appendChild(actions);
    return card;
  }

  function fillCloudExtra(extra, message) {
    extra.replaceChildren();
    var blocked = message.blocked;
    if (message.status === "blocked" && blocked) {
      var box = el("div", "cloud-blocked");
      box.appendChild(el("p", "", "The video site blocked the cloud clipper for this one."));
      if (blocked.reason) box.appendChild(el("p", "", blocked.reason));
      var acts = el("div", "clip-actions");
      var deep = blocked.handoff && blocked.handoff.deep_link;
      if (deep && /^clipfarmer:\/\/clip\?/.test(deep)) {
        var open = el("a", "text-link", "Open in desktop app");
        open.href = deep;
        acts.appendChild(open);
      }
      var get = el("a", "text-link", "Get the desktop app");
      get.href = "/#download";
      acts.appendChild(get);
      box.appendChild(acts);
      extra.appendChild(box);
    } else if (message.errorText) {
      extra.appendChild(el("p", "cloud-error", message.errorText));
    }
  }

  function cloudCard(message) {
    var card = el("div", "cloud-card");
    card.dataset.cloudId = message.id;
    var bar = el("div", "cloud-bar");
    var fill = el("div", "cloud-bar-fill");
    fill.style.width = Math.max(2, message.progress || 0) + "%";
    bar.appendChild(fill);
    var msg = el("p", "cloud-msg", message.text || "Starting…");
    var picked = el("p", "cloud-picked");
    if (message.video && message.video.title) {
      picked.textContent = "Picked " + message.video.title + (message.video.channel ? " · " + message.video.channel : "");
    } else {
      picked.hidden = true;
    }
    var clips = el("div", "clip-grid cloud-clips");
    (message.clips || []).forEach(function (clip) { clips.appendChild(cloudClipNode(clip, message)); });
    var extra = el("div", "cloud-extra");
    fillCloudExtra(extra, message);
    card.append(bar, msg, picked, clips, extra);
    return card;
  }

  function updateCloudCard(message) {
    var card = thread.querySelector('[data-cloud-id="' + message.id + '"]');
    if (!card) {
      paintThread();
      return;
    }
    var fill = card.querySelector(".cloud-bar-fill");
    if (fill) fill.style.width = Math.max(2, message.progress || 0) + "%";
    var msg = card.querySelector(".cloud-msg");
    if (msg) msg.textContent = message.text || "";
    var picked = card.querySelector(".cloud-picked");
    if (picked) {
      if (message.video && message.video.title) {
        picked.hidden = false;
        picked.textContent = "Picked " + message.video.title + (message.video.channel ? " · " + message.video.channel : "");
      } else {
        picked.hidden = true;
      }
    }
    var clips = card.querySelector(".cloud-clips");
    if (clips) {
      (message.clips || []).forEach(function (clip) {
        if (!clip.file || clips.querySelector('[data-file="' + clip.file + '"]')) return;
        clips.appendChild(cloudClipNode(clip, message));
      });
    }
    var extra = card.querySelector(".cloud-extra");
    if (extra) fillCloudExtra(extra, message);
    if (activeChat() && message.chatId === activeChat().id) thread.scrollTop = thread.scrollHeight;
  }

  function cloudMessage(chat, id) {
    return chat && chat.messages.find(function (m) { return m.id === id; });
  }

  function applyCloudJob(message, job) {
    message.status = job.status || message.status;
    message.progress = Math.max(message.progress || 0, job.progress || 0);
    message.text = job.message || message.text;
    if (job.backend) message.backend = job.backend;
    if (job.status === "queued" && job.backend === "github-actions") {
      message.text = job.message || "Starting a free cloud clip runner. This usually takes 1–2 minutes…";
    } else if (job.status === "queued" && job.queue_position) {
      message.text = "Waiting in line (" + job.queue_position + " ahead, including this one)…";
    }
    if (job.video) message.video = job.video;
    if (Array.isArray(job.clips) && job.clips.length) message.clips = job.clips;
    if (job.blocked) message.blocked = job.blocked;
    if (job.error && job.error.message) message.errorText = job.error.message;
    if (job.status === "expired") message.errorText = "These clips were deleted after an hour. Send the link again to make them.";
  }

  function cloudFinished(status) {
    return status && status !== "queued" && status !== "running" && status !== "starting";
  }

  function syncBusy() {
    var local = !!(job && job.chatId === activeId);
    var chat = activeChat();
    var cloud = !!(chat && (chat.messages || []).some(function (message) {
      return message.kind === "cloud" && !cloudFinished(message.status);
    }));
    busy = local || cloud;
    sendButton.disabled = busy;
  }

  function pollCloud(chatId, messageId) {
    var key = chatId + ":" + messageId;
    if (cloudPolls.has(key)) return;
    function tick() {
      var chat = chats.find(function (c) { return c.id === chatId; });
      var message = cloudMessage(chat, messageId);
      if (!chat || !message || !message.jobId) {
        cloudPolls.delete(key);
        return;
      }
      fetch("/api/clipserver/jobs/" + message.jobId, { cache: "no-store" })
        .then(function (response) { return response.json().then(function (body) { return { response: response, body: body }; }); })
        .then(function (got) {
          if (!got.response.ok) {
            message.text = (got.body && (got.body.message || (got.body.detail && got.body.detail.message))) || "Lost track of that request.";
            message.status = "failed";
            reportError({
              message: message.text,
              code: (got.body && got.body.error) || String(got.response.status || "clipserver"),
              route: "/api/clipserver/jobs/" + message.jobId,
              kind: "clipserver",
              severity: "error"
            });
          } else {
            applyCloudJob(message, got.body);
            if (got.body && got.body.status === "failed") {
              reportError({
                message: (got.body.error && got.body.error.message) || got.body.message || "Cloud clip job failed",
                code: (got.body.error && got.body.error.code) || "job_failed",
                route: "/api/clipserver/jobs/" + message.jobId,
                kind: "clipserver",
                severity: "error"
              });
            }
          }
          saveChat(chat);
          if (activeId === chatId) updateCloudCard(message);
          if (cloudFinished(message.status)) {
            cloudPolls.delete(key);
            syncBusy();
            return;
          }
          var timer = window.setTimeout(tick, 3000);
          cloudPolls.set(key, timer);
        })
        .catch(function () {
          message.text = "Connection hiccup, retrying…";
          if (activeId === chatId) updateCloudCard(message);
          var timer = window.setTimeout(tick, 5000);
          cloudPolls.set(key, timer);
        });
    }
    cloudPolls.set(key, window.setTimeout(tick, 400));
  }

  async function startCloudClip(promptText) {
    var chat = activeChat();
    if (!chat) {
      chat = {
        id: crypto.randomUUID(),
        title: promptText.slice(0, 48) || "New chat",
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
        messages: []
      };
      chats.unshift(chat);
      activeId = chat.id;
    }
    chat.messages.push({ id: crypto.randomUUID(), role: "user", text: promptText });
    var message = {
      id: crypto.randomUUID(),
      role: "assistant",
      kind: "cloud",
      chatId: chat.id,
      text: "Sending that link to the clip server…",
      status: "starting",
      progress: 2,
      clips: []
    };
    chat.messages.push(message);
    await saveChat(chat);
    paintChatList();
    await paintThread();
    busy = true;
    sendButton.disabled = true;
    var body = { prompt: promptText.slice(0, 300) };
    var count = explicitClipCount(promptText);
    if (count) body.count = count;
    var got;
    try {
      var response = await fetch("/api/clipserver/jobs", {
        method: "POST",
        headers: apiHeaders("discover"),
        body: JSON.stringify(body)
      });
      var payload = {};
      try { payload = await response.json(); } catch (error) { payload = {}; }
      got = { response: response, payload: payload };
    } catch (error) {
      got = { response: { ok: false, status: 0 }, payload: {} };
    }
    if (!got.response.ok || got.response.status !== 202 || !got.payload.job_id) {
      message.status = "failed";
      message.text = (got.payload && got.payload.message) || (got.response.status === 422
        ? "Paste the full link and say how many clips, like “make 2 clips”."
        : "The clip server is offline right now. Try again in a few minutes, or save the video and press Pick a video. The desktop app can take the link too.");
      message.errorText = "";
      reportError({
        message: message.text,
        code: (got.payload && got.payload.error) || String(got.response.status || "clipserver"),
        route: "/api/clipserver/jobs",
        kind: "clipserver",
        severity: "error"
      });
      await saveChat(chat);
      updateCloudCard(message);
      syncBusy();
      return;
    }
    message.jobId = got.payload.job_id;
    message.status = "queued";
    message.backend = got.payload.backend || "";
    message.text = got.payload.backend === "github-actions"
      ? "Starting a free cloud clip runner. This usually takes 1–2 minutes…"
      : "Got it. Finding the video and making the clips…";
    if (typeof got.payload.remaining_today === "number") {
      message.text += " " + got.payload.remaining_today + " cloud requests left today.";
    }
    await saveChat(chat);
    updateCloudCard(message);
    pollCloud(chat.id, message.id);
  }

  function resumeCloudJobs() {
    chats.forEach(function (chat) {
      (chat.messages || []).forEach(function (message) {
        if (message.kind === "cloud" && message.jobId && !cloudFinished(message.status)) {
          pollCloud(chat.id, message.id);
        }
      });
    });
  }

  async function send(text) {
    finishTyping();
    var trimmed = text.trim();
    if (!trimmed && !file) return;
    if (busy) {
      await say(trimmed || "Working", "A clip is already rendering. It will show up in this chat and in the queue.");
      return;
    }
    if (!file) {
      var linked = normalizeClipPrompt(trimmed);
      if (hasSourceLink(linked)) {
        prompt.value = "";
        prompt.style.height = "auto";
        await startCloudClip(linked);
        return;
      }
    }
    if (!file && window.CFGen && trimmed && (window.CFGen.mode() === "generate" || window.CFGen.wants(trimmed))) {
      prompt.value = "";
      await window.CFGen.start(trimmed);
      return;
    }
    if (!file) {
      prompt.value = "";
      await converse(trimmed, async function () {
        rememberText(trimmed, "chat");
        if (!aiPrefs().chat || /https?:\/\/|youtu\.be|twitch\.tv/i.test(trimmed)) return chatReply(trimmed);
        var chatNow = activeChat();
        var history = (chatNow ? chatNow.messages : []).filter(function (m) { return (m.role === "user" || m.kind === "note") && m.text && !m.typing; }).slice(-16).map(function (m) { return { role: m.role === "user" ? "user" : "assistant", text: m.text }; });
        var memory = memoryState();
        var got = await askAi({
          task: "chat",
          messages: history,
          memory: window.ClipMemory ? window.ClipMemory.memoryPrompt(memory) : "",
          facts: { guest: LIMITS.GUEST_CLIPS_PER_DAY, signedIn: LIMITS.SIGNED_IN_CLIPS_PER_DAY, left: Math.max(0, credit.remaining), maxMinutes: LIMITS.MAX_VIDEO_MINUTES, maxMb: LIMITS.MAX_FILE_MB }
        }, 18000);
        if (got && got.reply) return got.note ? got.reply + " (" + got.note + ")" : got.reply;
        return chatReply(trimmed);
      });
      return;
    }
    if (credit.error) {
      await say(trimmed || "Credits", credit.error);
      return;
    }
    var problem = fileProblem(file);
    if (problem) {
      await say(trimmed || file.name, problem);
      return;
    }
    var duration = await probeDuration(file);
    if (Number.isFinite(duration) && duration > LIMITS.MAX_VIDEO_MINUTES * 60) {
      await say(trimmed || file.name, "That video is longer than " + LIMITS.MAX_VIDEO_MINUTES + " minutes. Trim it first, paste a YouTube or Twitch link, or use the desktop app for the long ones.");
      return;
    }
    var phoneNote = window.CFPhone ? window.CFPhone.phoneFileNote(file, duration, phoneEnv()) : "";
    if (phoneNote) {
      var banner = document.getElementById("phone-banner");
      if (banner) {
        banner.hidden = false;
        banner.textContent = phoneNote;
      }
    }
    if (Number.isFinite(duration) && duration < LIMITS.MIN_VIDEO_SECONDS) {
      await say(trimmed || file.name, "That video is too short. Try one that’s at least a few seconds long.");
      return;
    }
    var count = requestedClips(trimmed);
    if (credit.remaining < 1) {
      await say(trimmed || file.name, creditEmptyMessage());
      return;
    }
    if (count > credit.remaining) count = credit.remaining;
    var note = "";
    var asked = requestedClips(trimmed);
    if (asked > count) note = "You have " + count + " credit" + (count === 1 ? "" : "s") + " left today, so I’m making " + count + ".";
    var chosen = file;
    var chat = activeChat();
    if (!chat) {
      chat = {
        id: crypto.randomUUID(),
        title: chosen.name || trimmed.slice(0, 48) || "New chat",
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
        messages: []
      };
      chats.unshift(chat);
      activeId = chat.id;
    }
    chat.messages.push({
      id: crypto.randomUUID(),
      role: "user",
      text: trimmed || "Make " + count + " clips",
      fileName: chosen.name
    });
    var progress = {
      id: crypto.randomUUID(),
      role: "assistant",
      kind: "progress",
      steps: [{ id: "read", label: "Opening your video", state: "run", ratio: 0 }]
    };
    chat.messages.push(progress);
    if (note) {
      chat.messages.splice(chat.messages.length - 1, 0, {
        id: crypto.randomUUID(),
        role: "assistant",
        kind: "note",
        text: note
      });
    }
    await saveChat(chat);
    paintChatList();
    await paintThread();
    prompt.value = "";
    file = null;
    fileInput.value = "";
    paintFile();
    busy = true;
    sendButton.disabled = true;
    var sourceId = crypto.randomUUID();
    sources.set(sourceId, chosen);
    var buffer = await chosen.arrayBuffer();
    job = {
      id: crypto.randomUUID(),
      chatId: chat.id,
      sourceId: sourceId,
      sourceName: chosen.name,
      clipIds: [],
      savePromise: Promise.resolve(),
      steps: progress.steps.slice(),
      message: progress,
      startedAt: Date.now(),
      estimateSec: 0,
      ai: aiForJob()
    };
    var mins = Number.isFinite(duration) ? duration : 120;
    job.estimateSec = Math.round((warmed ? 12 : 30) + mins * (job.ai.sharp ? 0.6 : 0.28) + (count - 1) * 8 + (job.ai.hype ? 10 + Math.min(240, mins) * 0.25 : 0) + (job.ai.frame ? 3 * count : 0) + (job.ai.writer ? 3 : 0));
    job.stepOrder = ["read", "audio", "model", "transcribe"].concat(job.ai.hype && mins >= 15 ? ["hype"] : [], ["moments"], job.ai.frame ? ["frame"] : [], job.ai.writer ? ["write"] : [], ["edit"]);
    ensureWorker().postMessage({
      type: "run",
      jobId: job.id,
      sourceId: sourceId,
      buffer: buffer,
      count: count,
      name: chosen.name,
      ai: job.ai,
      captionStyle: (memoryState().prefs && memoryState().prefs.captionStyle) || "neon",
      log: Object.assign(logMeta(), { accessToken: accessToken(), byok: byokForTask("write") })
    }, [buffer]);
    job.ticker = window.setInterval(function () {
      if (!job || !job.ticker) return;
      var est = thread.querySelector(".progress-card .estimate");
      if (est && !/download|Almost/.test(est.textContent)) {
        var elapsed = (Date.now() - job.startedAt) / 1000;
        est.textContent = est.textContent.replace(/\d+ s so far/, Math.round(elapsed) + " s so far");
      }
    }, 1000);
  }

  async function say(userText, reply) {
    var chat = activeChat();
    if (!chat) {
      chat = {
        id: crypto.randomUUID(),
        title: userText.slice(0, 48) || "New chat",
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
        messages: []
      };
      chats.unshift(chat);
      activeId = chat.id;
    }
    if (userText) {
      chat.messages.push({ id: crypto.randomUUID(), role: "user", text: userText });
    }
    chat.messages.push({ id: crypto.randomUUID(), role: "assistant", kind: "note", text: reply });
    await saveChat(chat);
    paintChatList();
    await paintThread();
  }

  function newChat() {
    if (busy) return;
    activeId = null;
    showView("chat");
    paintChatList();
    paintThread();
    prompt.focus();
  }

  document.getElementById("new-chat").addEventListener("click", newChat);
  document.querySelectorAll(".side-nav button").forEach(function (button) {
    button.addEventListener("click", function () { showView(button.dataset.view); });
  });
  document.getElementById("menu").addEventListener("click", function () { shell.classList.toggle("nav-open"); });
  document.getElementById("backdrop").addEventListener("click", function () { shell.classList.remove("nav-open"); });
  document.getElementById("theme").addEventListener("click", function () {
    applyTheme(currentTheme() === "light" ? "dark" : "light");
  });
  var pendingCount = 1;
  var autoStart = false;
  var pickVideo = document.getElementById("pick-video");
  if (pickVideo) pickVideo.addEventListener("click", function () {
    pendingCount = 1;
    autoStart = true;
    warmUp();
    fileInput.click();
  });
  document.querySelectorAll(".chips button").forEach(function (button) {
    button.addEventListener("click", function () {
      if (button.dataset.prompt) {
        send(button.dataset.prompt);
        return;
      }
      warmUp();
      pendingCount = Number(button.dataset.count) || 1;
      prompt.value = "make " + pendingCount + " clips";
      if (file) send(prompt.value);
      else {
        autoStart = true;
        fileInput.click();
      }
    });
  });
  var trySample = document.getElementById("try-sample");
  if (trySample) trySample.addEventListener("click", async function () {
    var button = document.getElementById("try-sample");
    button.disabled = true;
    button.textContent = "Loading the sample…";
    try {
      warmUp();
      file = await fetchSample();
      paintFile();
      prompt.value = "make 1 clip";
      await send(prompt.value);
    } catch (error) {
      await say("Sample", "The sample video didn’t load. Press Pick a video and choose one from your device.");
    }
    button.disabled = false;
    button.textContent = "No video? Try a sample (about a minute)";
  });
  fileInput.addEventListener("change", function () {
    file = fileInput.files && fileInput.files[0] ? fileInput.files[0] : null;
    var problem = file ? fileProblem(file) : "";
    if (problem) {
      say(file.name, problem);
      file = null;
      fileInput.value = "";
      autoStart = false;
    }
    paintFile();
    if (file && autoStart) {
      autoStart = false;
      prompt.value = "make " + pendingCount + " clips";
      send(prompt.value);
    }
  });
  composer.addEventListener("dragover", function (event) {
    event.preventDefault();
    composer.classList.add("over");
  });
  composer.addEventListener("dragleave", function () { composer.classList.remove("over"); });
  composer.addEventListener("drop", function (event) {
    event.preventDefault();
    composer.classList.remove("over");
    var dropped = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
    if (!dropped) return;
    var problem = fileProblem(dropped);
    if (problem) {
      say(dropped.name, problem);
      return;
    }
    file = dropped;
    paintFile();
  });
  prompt.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      composer.requestSubmit();
    }
  });
  prompt.addEventListener("input", function () {
    prompt.style.height = "auto";
    prompt.style.height = Math.min(160, prompt.scrollHeight) + "px";
  });
  composer.addEventListener("submit", function (event) {
    event.preventDefault();
    send(prompt.value);
  });

  try {
    if (localStorage.getItem("cf-theme") === "dark") applyTheme("dark");
  } catch (error) { /* ignore */ }

  if (!window.crossOriginIsolated) {
    var browserNote = document.getElementById("browser-note");
    if (browserNote) {
      browserNote.hidden = false;
      browserNote.textContent = window.CFPhone ? window.CFPhone.isolationMessage(phoneEnv()) : "This browser can’t run the editor. Open Clip Farmer in Chrome or Edge. A private window can block it too.";
    }
  }
  (function showPhoneMode() {
    var mode = phoneMode();
    var banner = document.getElementById("phone-banner");
    if (banner && mode.on) {
      banner.hidden = false;
      banner.textContent = "Phone Mode is on. Videos under 5 minutes work best. Keep this tab open, then use Save to Phone / Share.";
    }
    var openBtn = document.getElementById("phone-setup-open");
    var topBtn = document.getElementById("phone-setup-top");
    var closeBtn = document.getElementById("phone-setup-close");
    var modal = document.getElementById("phone-setup-modal");
    if (openBtn) openBtn.addEventListener("click", openPhoneSetup);
    if (topBtn) topBtn.addEventListener("click", openPhoneSetup);
    if (closeBtn && modal) closeBtn.addEventListener("click", function () { if (modal.close) modal.close(); else modal.removeAttribute("open"); });
  })();
  var tips = document.getElementById("tips");
  if (tips) {
    function dismissTips() {
      try { localStorage.setItem("cf-tips", "1"); } catch (error) { /* ignore */ }
      if (tips.open) tips.close();
    }
    var tipsGo = document.getElementById("tips-go");
    var tipsSkip = document.getElementById("tips-skip");
    if (tipsGo) tipsGo.addEventListener("click", dismissTips);
    if (tipsSkip) tipsSkip.addEventListener("click", dismissTips);
  }

  ["pointerenter", "focusin", "touchstart"].forEach(function (type) {
    var zone = document.querySelector(".start-actions");
    if (zone) zone.addEventListener(type, warmUp, { once: true, passive: true });
    composer.addEventListener(type, warmUp, { once: true, passive: true });
  });
  if (window.matchMedia && window.matchMedia("(min-width: 801px) and (pointer: fine)").matches) {
    window.setTimeout(warmUp, 2500);
  }

  /* used by gen.js ("Generate a clip" mode) */
  window.CFApp = {
    LIMITS: LIMITS,
    converse: converse,
    say: say,
    activeChat: activeChat,
    saveChat: saveChat,
    paintThread: paintThread,
    paintQueueBadge: paintQueueBadge,
    put: put,
    all: all,
    getClip: getClip,
    clipCard: clipCard,
    ensureWorker: ensureWorker,
    workerUrl: "app-worker.js?v=15",
    byokForTask: byokForTask,
    logMeta: logMeta,
    apiHeaders: apiHeaders,
    reportError: reportError,
    isBusy: function () { return busy; },
    setBusy: function (on) { busy = !!on; sendButton.disabled = !!on; },
    forgetUrl: function (id) { if (urls.has(id)) { URL.revokeObjectURL(urls.get(id)); urls.delete(id); } },
    refreshQueue: function () { if (!document.getElementById("view-queue").hidden) paintQueue(); },
    syncMemory: syncMemory
  };

  window.addEventListener("error", function (event) {
    reportError({
      message: (event && event.message) || "Script error",
      code: "window_error",
      kind: "error",
      stack: event && event.error && event.error.stack
    });
  });
  window.addEventListener("unhandledrejection", function (event) {
    var reason = event && event.reason;
    reportError({
      message: (reason && reason.message) || String(reason || "Unhandled promise rejection"),
      code: "unhandledrejection",
      kind: "rejection",
      stack: reason && reason.stack
    });
  });
  sendPing();
  window.setInterval(sendPing, 60000);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") sendPing();
  });

  auth.getSession().then(async function (next) {
    session = next;
    paintProfile();
    sendPing();
    await refreshCredits();
    chats = await all("chats");
    paintChatList();
    paintQueueBadge(await all("clips"));
    paintThread();
    resumeCloudJobs();
  }).catch(function (error) {
    reportError({ message: error.message || "Clip Farmer could not open", code: "boot", kind: "boot" });
    var note = document.createElement("p");
    note.className = "note";
    note.textContent = error.message || "Clip Farmer could not open on this browser.";
    thread.appendChild(note);
  });
})();
