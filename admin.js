(function () {
  var OWNER = "meltedlamp1@gmail.com";
  var SESSION_KEY = "clipfarmer.admin.session.v1";
  var POLL_MS = 8000;
  var state = {
    session: null,
    tab: "live",
    selectedId: null,
    paused: false,
    timer: null,
    lastRefresh: 0
  };

  function $(id) { return document.getElementById(id); }
  function config() {
    var raw = window.CLIPFARMER_CONFIG || {};
    return {
      url: String(raw.supabaseUrl || "").replace(/\/$/, ""),
      key: String(raw.supabaseAnonKey || "")
    };
  }
  function show(id, on) { $(id).hidden = !on; }
  function setError(text) {
    var el = $("login-error");
    el.hidden = !text;
    el.textContent = text || "";
  }
  function setDashError(text) {
    var el = $("dash-error");
    if (!el) return;
    el.hidden = !text;
    el.textContent = text || "";
  }
  function httpError(message, status) {
    var err = new Error(message);
    err.status = status || 0;
    return err;
  }
  function isAuthFailure(err) {
    return !!(err && (err.status === 401 || err.status === 403));
  }
  function applyTheme(theme) {
    if (theme === "dark") document.documentElement.dataset.theme = "dark";
    else delete document.documentElement.dataset.theme;
    try { localStorage.setItem("cf-theme", theme); } catch (e) {}
    $("theme").textContent = theme === "dark" ? "Light theme" : "Dark theme";
    document.querySelector('meta[name="theme-color"]').setAttribute("content", theme === "dark" ? "#161210" : "#ffffff");
  }
  function currentTheme() {
    return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  }
  function readSession() {
    try { return JSON.parse(localStorage.getItem(SESSION_KEY) || "null"); } catch (e) { return null; }
  }
  function writeSession(value) {
    state.session = value;
    if (!value) localStorage.removeItem(SESSION_KEY);
    else localStorage.setItem(SESSION_KEY, JSON.stringify(value));
  }
  function sessionFromAuth(payload) {
    var user = payload.user || {};
    return {
      accessToken: payload.access_token,
      refreshToken: payload.refresh_token,
      expiresAt: Date.now() + Number(payload.expires_in || 3600) * 1000 - 30000,
      email: String(user.email || "").toLowerCase()
    };
  }
  async function authRequest(path, options) {
    var cfg = config();
    if (!cfg.url || !cfg.key) throw new Error("Supabase sign-in is not configured on this site.");
    var response;
    try {
      response = await fetch(cfg.url + path, options);
    } catch (e) {
      throw httpError("Could not reach sign-in. Check your connection and try again.", 0);
    }
    var text = await response.text();
    var body = null;
    if (text) {
      try { body = JSON.parse(text); } catch (e) { body = null; }
    }
    if (!response.ok) {
      throw httpError((body && (body.msg || body.message || body.error_description || body.error)) || "Sign-in failed.", response.status);
    }
    return body;
  }
  async function refreshIfNeeded() {
    var session = state.session || readSession();
    if (!session) return null;
    if (session.expiresAt > Date.now()) {
      state.session = session;
      return session;
    }
    var cfg = config();
    try {
      var body = await authRequest("/auth/v1/token?grant_type=refresh_token", {
        method: "POST",
        headers: { apikey: cfg.key, "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: session.refreshToken })
      });
      var next = sessionFromAuth(body);
      writeSession(next);
      return next;
    } catch (err) {
      if (isAuthFailure(err) && $("dash") && !$("dash").hidden) {
        await returnToLogin("Your session expired. Sign in again.");
      }
      throw err;
    }
  }
  async function signOut() {
    var session = state.session || readSession();
    writeSession(null);
    if (!session) return;
    var cfg = config();
    try {
      await fetch(cfg.url + "/auth/v1/logout", {
        method: "POST",
        headers: { apikey: cfg.key, Authorization: "Bearer " + session.accessToken }
      });
    } catch (e) {}
  }
  function ownerEmail(email) {
    return String(email || "").trim().toLowerCase() === OWNER;
  }
  async function consumeHash() {
    var hash = String(location.hash || "").replace(/^#/, "");
    if (!hash) return null;
    var params = new URLSearchParams(hash);
    var access = params.get("access_token");
    if (!access) return null;
    history.replaceState(null, "", location.pathname);
    return sessionFromAuth({
      access_token: access,
      refresh_token: params.get("refresh_token"),
      expires_in: params.get("expires_in"),
      user: { email: "" }
    });
  }
  async function fillEmail(session) {
    var cfg = config();
    var body = await authRequest("/auth/v1/user", {
      headers: { apikey: cfg.key, Authorization: "Bearer " + session.accessToken }
    });
    session.email = String((body && body.email) || "").toLowerCase();
    return session;
  }
  function stopPoll() {
    if (state.timer) clearInterval(state.timer);
    state.timer = null;
  }
  async function returnToLogin(message) {
    stopPoll();
    await signOut();
    show("gate-loading", false);
    show("gate-denied", false);
    show("dash", false);
    show("gate-login", true);
    $("sign-out").hidden = true;
    setDashError("");
    setError(message || "Your session expired. Sign in again.");
  }
  async function denyIfNeeded(session) {
    if (session && ownerEmail(session.email)) return session;
    stopPoll();
    await signOut();
    show("gate-loading", false);
    show("gate-login", false);
    show("dash", false);
    show("gate-denied", true);
    $("sign-out").hidden = true;
    return null;
  }
  async function api(path) {
    var session = await refreshIfNeeded();
    if (!session) throw httpError("Sign in again.", 401);
    var response;
    try {
      response = await fetch(path, { headers: { Authorization: "Bearer " + session.accessToken } });
    } catch (e) {
      throw httpError("Could not reach the admin API. Check your connection and try again.", 0);
    }
    var data = await response.json().catch(function () { return {}; });
    if (response.status === 401) {
      await returnToLogin("Your session expired. Sign in again.");
      throw httpError("Your session expired. Sign in again.", 401);
    }
    if (response.status === 403) {
      await denyIfNeeded({ email: "denied" });
      throw httpError(data.message || "Access restricted to meltedlamp1@gmail.com", 403);
    }
    if (!response.ok) throw httpError(data.message || data.error || "Admin request failed.", response.status);
    return data;
  }
  function relTime(iso) {
    var ms = Date.now() - Date.parse(iso || 0);
    if (!isFinite(ms) || ms < 0) return "just now";
    var sec = Math.round(ms / 1000);
    if (sec < 60) return sec + "s ago";
    var min = Math.round(sec / 60);
    if (min < 60) return min + "m ago";
    var hr = Math.round(min / 60);
    if (hr < 48) return hr + "h ago";
    return Math.round(hr / 24) + "d ago";
  }
  function isLive(iso) {
    return Date.now() - Date.parse(iso || 0) <= 5 * 60 * 1000;
  }
  function who(row) {
    if (row.user_email) return row.user_email;
    return row.visitor_label || "Guest";
  }
  function badges(row) {
    var html = "";
    if (isLive(row.last_seen_at)) html += '<span class="badge live">Live</span>';
    html += row.user_email ? '<span class="badge signed">Signed-in</span>' : '<span class="badge guest">Guest</span>';
    return html;
  }
  function setTab(tab) {
    state.tab = tab;
    ["live", "sessions", "errors"].forEach(function (name) {
      $("tab-" + name).setAttribute("aria-selected", name === tab ? "true" : "false");
      $("panel-" + name).hidden = name !== tab;
    });
  }
  function renderKpis(data) {
    $("kpi-active").textContent = String(data.activeNow || 0);
    $("kpi-sessions").textContent = String(data.totalSessions || 0);
    $("kpi-today").textContent = String(data.messagesToday || 0);
    $("kpi-messages").textContent = String(data.totalMessages || 0);
    $("kpi-split").textContent = String(data.signedIn || 0) + " / " + String(data.guests || 0);
    $("kpi-errors").textContent = String(data.errors24h || 0);
    $("kpi-errors-card").classList.toggle("alert", Number(data.errors24h) > 0);
  }
  function renderLive(sessions) {
    var host = $("live-list");
    host.replaceChildren();
    var live = (sessions || []).filter(function (row) { return isLive(row.last_seen_at); });
    if (!live.length) {
      host.innerHTML = '<p class="empty">No one is active in the last 5 minutes.</p>';
      return;
    }
    live.forEach(function (row) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "live-row";
      btn.innerHTML = '<div class="row-top"><strong></strong><span></span></div><div class="muted"></div>';
      btn.querySelector("strong").textContent = who(row);
      btn.querySelector(".row-top span").innerHTML = badges(row);
      btn.querySelector(".muted").textContent = (row.title || "New chat") + " · " + (row.last_task || "presence") + " · " + relTime(row.last_seen_at);
      btn.addEventListener("click", function () { openSession(row.id); });
      host.appendChild(btn);
    });
  }
  function renderSessions(sessions) {
    var host = $("session-list");
    host.replaceChildren();
    if (!sessions.length) {
      host.innerHTML = '<p class="empty">No sessions match these filters.</p>';
      return;
    }
    sessions.forEach(function (row) {
      var btn = document.createElement("button");
      btn.type = "button";
      if (row.id === state.selectedId) btn.setAttribute("aria-current", "true");
      btn.innerHTML = '<div class="row-top"><strong></strong><span></span></div><div class="muted"></div>';
      btn.querySelector("strong").textContent = who(row);
      btn.querySelector(".row-top span").innerHTML = badges(row);
      btn.querySelector(".muted").textContent = (row.title || "New chat") + " · " + (row.message_count || 0) + " msgs · " + relTime(row.last_seen_at);
      btn.addEventListener("click", function () { openSession(row.id); });
      host.appendChild(btn);
    });
  }
  async function openSession(id) {
    state.selectedId = id;
    setTab("sessions");
    var data = await api("/api/admin/sessions/" + encodeURIComponent(id));
    var pane = $("thread-pane");
    var session = data.session || {};
    pane.replaceChildren();
    var head = document.createElement("div");
    head.innerHTML = '<div class="row-top"><h2></h2><span></span></div><p class="muted"></p>';
    head.querySelector("h2").textContent = session.title || "Conversation";
    head.querySelector(".row-top span").innerHTML = badges(session);
    head.querySelector(".muted").textContent = who(session) + " · " + (session.page_path || "/app") + " · " + relTime(session.last_seen_at);
    pane.appendChild(head);
    var thread = document.createElement("div");
    thread.className = "thread";
    (data.messages || []).forEach(function (msg) {
      var bubble = document.createElement("article");
      bubble.className = "bubble " + (msg.role || "");
      var meta = document.createElement("div");
      meta.className = "meta";
      meta.textContent = [msg.role, msg.task, msg.model, msg.created_at, msg.swarm_meta].filter(Boolean).join(" · ");
      var body = document.createElement("p");
      body.textContent = msg.content || "";
      bubble.append(meta, body);
      thread.appendChild(bubble);
    });
    if (!(data.messages || []).length) {
      var empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = "This visitor is present, but has not sent an AI message yet.";
      thread.appendChild(empty);
    }
    pane.appendChild(thread);
  }
  function renderErrors(data) {
    var groups = $("error-groups");
    var list = $("error-list");
    groups.replaceChildren();
    list.replaceChildren();
    (data.groups || []).slice(0, 8).forEach(function (group) {
      var card = document.createElement("article");
      card.className = "error-card";
      card.innerHTML = '<div class="row-top"><strong></strong><span></span></div><p class="muted"></p>';
      card.querySelector("strong").textContent = group.message;
      card.querySelector(".row-top span").innerHTML = '<span class="badge ' + group.severity + '">' + group.severity + '</span> <span class="badge">' + group.source + "</span>";
      card.querySelector(".muted").textContent = (group.count || 1) + " similar · " + (group.code || "no code");
      groups.appendChild(card);
    });
    if (!(data.errors || []).length) {
      list.innerHTML = '<p class="empty">No issues match these filters.</p>';
      return;
    }
    (data.errors || []).forEach(function (row) {
      var card = document.createElement("article");
      card.className = "error-card";
      card.innerHTML = '<div class="row-top"><strong></strong><span></span></div><p></p><p class="muted"></p><div></div>';
      card.querySelector("strong").textContent = row.message;
      card.querySelector(".row-top span").innerHTML = '<span class="badge ' + row.severity + '">' + row.severity + '</span> <span class="badge">' + row.source + "</span>";
      card.querySelector("p").textContent = (row.route || "") + (row.code ? " · " + row.code : "");
      card.querySelector(".muted").textContent = [row.user_email || "Guest", row.page_path, row.user_agent, relTime(row.created_at)].filter(Boolean).join(" · ");
      if (row.session_id) {
        var jump = document.createElement("button");
        jump.type = "button";
        jump.className = "btn";
        jump.textContent = "Open chat transcript";
        jump.addEventListener("click", function () { openSession(row.session_id); });
        card.lastElementChild.appendChild(jump);
      }
      list.appendChild(card);
    });
  }
  function reportDashFailure(err) {
    if ($("dash").hidden) return;
    var message = (err && err.message) || "Admin request failed.";
    setDashError(message);
    $("refresh-status").textContent = message;
  }
  function safeRefresh() {
    return refresh().catch(reportDashFailure);
  }
  async function refresh() {
    if (state.paused && state.lastRefresh) return;
    try {
      var overview = await api("/api/admin/overview");
      renderKpis(overview);
      var live = await api("/api/admin/sessions?filter=active");
      renderLive(live.sessions || []);
      var q = encodeURIComponent($("session-q").value || "");
      var sessions = await api("/api/admin/sessions?filter=" + encodeURIComponent($("session-filter").value) + "&task=" + encodeURIComponent($("session-task").value) + "&q=" + q);
      renderSessions(sessions.sessions || []);
      var errors = await api("/api/admin/errors?source=" + encodeURIComponent($("error-source").value) + "&severity=" + encodeURIComponent($("error-severity").value) + "&q=" + encodeURIComponent($("error-q").value || ""));
      renderErrors(errors);
      if (state.selectedId && state.tab === "sessions") await openSession(state.selectedId);
      state.lastRefresh = Date.now();
      $("refresh-status").textContent = "Updated just now";
      setDashError("");
    } catch (err) {
      reportDashFailure(err);
      throw err;
    }
  }
  function startPoll() {
    stopPoll();
    state.timer = setInterval(function () {
      if (!state.paused) safeRefresh();
      else $("refresh-status").textContent = "Auto-refresh paused";
    }, POLL_MS);
  }
  async function enterDash(session) {
    writeSession(session);
    show("gate-loading", false);
    show("gate-login", false);
    show("gate-denied", false);
    show("dash", true);
    $("sign-out").hidden = false;
    try {
      await refresh();
    } catch (e) {}
    if (!$("dash").hidden) startPoll();
  }
  async function googleProviderEnabled() {
    var cfg = config();
    if (!cfg.url || !cfg.key) return false;
    try {
      var settings = await authRequest("/auth/v1/settings", {
        headers: { apikey: cfg.key }
      });
      return !!(settings && settings.external && settings.external.google === true);
    } catch (e) {
      return false;
    }
  }
  async function syncGoogleButton() {
    var button = $("google");
    if (!button) return;
    button.hidden = true;
    var enabled = await googleProviderEnabled();
    button.hidden = !enabled;
    if (enabled) button.classList.add("primary");
    else button.classList.remove("primary");
  }
  async function boot() {
    try {
      if (localStorage.getItem("cf-theme") === "dark") applyTheme("dark");
      else applyTheme("light");
    } catch (e) { applyTheme("light"); }
    await syncGoogleButton();
    var hashed = await consumeHash();
    var session = hashed || readSession();
    if (session) {
      try {
        session = await fillEmail(await refreshIfNeeded() || session);
        session = await denyIfNeeded(session);
        if (session) {
          await enterDash(session);
          return;
        }
        return;
      } catch (e) {
        if (isAuthFailure(e)) writeSession(null);
        show("gate-loading", false);
        show("gate-denied", false);
        show("dash", false);
        show("gate-login", true);
        $("sign-out").hidden = true;
        setError((e && e.message) || "Sign-in failed.");
        return;
      }
    }
    show("gate-loading", false);
    show("gate-login", true);
  }

  $("theme").addEventListener("click", function () {
    applyTheme(currentTheme() === "light" ? "dark" : "light");
  });
  $("sign-out").addEventListener("click", async function () {
    await signOut();
    location.reload();
  });
  $("denied-back").addEventListener("click", function () {
    show("gate-denied", false);
    show("gate-login", true);
  });
  $("google").addEventListener("click", async function () {
    var cfg = config();
    if (!cfg.url || !cfg.key) { setError("Supabase sign-in is not configured on this site."); return; }
    if ($("google").hidden || !(await googleProviderEnabled())) {
      $("google").hidden = true;
      setError("Google sign-in is not enabled. Use email and password, or a magic link.");
      return;
    }
    var redirect = encodeURIComponent(location.origin + "/admin");
    location.href = cfg.url + "/auth/v1/authorize?provider=google&redirect_to=" + redirect + "&apikey=" + encodeURIComponent(cfg.key);
  });
  $("password-form").addEventListener("submit", async function (event) {
    event.preventDefault();
    setError("");
    var email = String(event.target.email.value || "").trim().toLowerCase();
    var password = String(event.target.password.value || "");
    if (!ownerEmail(email)) { setError("Access restricted to meltedlamp1@gmail.com"); return; }
    try {
      var cfg = config();
      var body = await authRequest("/auth/v1/token?grant_type=password", {
        method: "POST",
        headers: { apikey: cfg.key, "Content-Type": "application/json" },
        body: JSON.stringify({ email: email, password: password })
      });
      var session = await fillEmail(sessionFromAuth(body));
      session = await denyIfNeeded(session);
      if (session) await enterDash(session);
    } catch (err) { setError(err.message); }
  });
  $("magic-form").addEventListener("submit", async function (event) {
    event.preventDefault();
    setError("");
    var button = $("magic-submit") || event.target.querySelector('button[type="submit"]');
    var original = button ? button.textContent : "Email a magic link";
    if (button) {
      button.disabled = true;
      button.textContent = "Sending magic link…";
    }
    try {
      var cfg = config();
      await authRequest("/auth/v1/otp?redirect_to=" + encodeURIComponent(location.origin + "/admin"), {
        method: "POST",
        headers: { apikey: cfg.key, "Content-Type": "application/json" },
        body: JSON.stringify({
          email: OWNER,
          create_user: false
        })
      });
      $("login-notice").hidden = false;
      $("login-notice").textContent = "Check meltedlamp1@gmail.com for the magic link.";
    } catch (err) { setError(err.message); }
    finally {
      if (button) {
        button.disabled = false;
        button.textContent = original;
      }
    }
  });
  $("refresh").addEventListener("click", function () {
    state.paused = false;
    $("pause").checked = false;
    safeRefresh();
  });
  $("pause").addEventListener("change", function () {
    state.paused = $("pause").checked;
  });
  ["tab-live", "tab-sessions", "tab-errors"].forEach(function (id) {
    $(id).addEventListener("click", function () { setTab(id.replace("tab-", "")); });
  });
  $("session-filters").addEventListener("submit", function (event) { event.preventDefault(); safeRefresh(); });
  $("session-q").addEventListener("change", function () { safeRefresh(); });
  $("session-filter").addEventListener("change", function () { safeRefresh(); });
  $("session-task").addEventListener("change", function () { safeRefresh(); });
  $("error-q").addEventListener("change", function () { safeRefresh(); });
  $("error-source").addEventListener("change", function () { safeRefresh(); });
  $("error-severity").addEventListener("change", function () { safeRefresh(); });

  boot();
})();
