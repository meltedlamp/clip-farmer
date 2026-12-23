(function () {
  /* ================================================================
     CLIPFARMER_LIMITS - every free-usage limit for the web app lives here.
     Change a number, redeploy, done. 1 credit = 1 clip.
     Note: these are checked in the browser. Guest limits are per browser.
     For signed-in accounts the Supabase functions credit_status /
     spend_credit decide the real daily number when they are installed;
     SIGNED_IN_CLIPS_PER_DAY is used when they are not.
     ================================================================ */
  var CLIPFARMER_LIMITS = {
    GUEST_CLIPS_PER_DAY: 10,        // no account needed
    SIGNED_IN_CLIPS_PER_DAY: 100,   // free account
    MAX_CLIPS_PER_JOB: 5,           // clips made from one video in one go
    MAX_FILE_MB: 500,               // biggest video file accepted
    MAX_VIDEO_MINUTES: 20,          // longest video accepted
    MIN_VIDEO_SECONDS: 5,           // shortest video accepted
    REEXPORT_COST: 0,               // trims / caption fixes / re-exports are free
    GENERATED_CLIPS_PER_DAY: 3      // "Generate a clip" mode, per browser. The server (/api/ai, CLIPFARMER_LIMITS in _worker.js) enforces it per IP too.
  };
  window.CLIPFARMER_LIMITS = CLIPFARMER_LIMITS;

  var DB_KEY = "clipfarmer.accounts.v1";
  var SESSION_KEY = "clipfarmer.session.v1";
  var REMOTE_KEY = "clipfarmer.supabase.session.v1";
  var GUEST_CREDIT_KEY = "clipfarmer.guest.credits.v2";
  var ITERATIONS = 120000;

  function utcDay() {
    return new Date().toISOString().slice(0, 10);
  }

  function readPurse(key, limit) {
    var today = utcDay();
    var raw = null;
    try { raw = JSON.parse(localStorage.getItem(key) || "null"); } catch (error) { raw = null; }
    if (!raw || raw.day !== today || typeof raw.remaining !== "number") {
      raw = { day: today, remaining: limit };
      localStorage.setItem(key, JSON.stringify(raw));
    }
    raw.remaining = Math.max(0, Math.min(limit, raw.remaining));
    return { remaining: raw.remaining, limit: limit, day: today };
  }

  function writePurse(key, day, remaining) {
    localStorage.setItem(key, JSON.stringify({ day: day, remaining: remaining }));
  }

  async function spendLocal(key, limit, cost) {
    var n = Math.floor(Number(cost) || 0);
    if (n < 1) throw new Error("Pick at least one clip.");
    var status = readPurse(key, limit);
    if (status.remaining < n) {
      var error = new Error("Not enough credits today.");
      error.remaining = status.remaining;
      throw error;
    }
    var remaining = status.remaining - n;
    writePurse(key, status.day, remaining);
    return { remaining: remaining, limit: limit, spent: n };
  }

  function config() {
    var raw = window.CLIPFARMER_CONFIG || {};
    return {
      supabaseUrl: String(raw.supabaseUrl || "").trim().replace(/\/$/, ""),
      supabaseAnonKey: String(raw.supabaseAnonKey || "").trim()
    };
  }

  function bytesToHex(buffer) {
    var bytes = new Uint8Array(buffer);
    var out = "";
    for (var i = 0; i < bytes.length; i++) out += bytes[i].toString(16).padStart(2, "0");
    return out;
  }

  function hexToBytes(hex) {
    var out = new Uint8Array(hex.length / 2);
    for (var i = 0; i < out.length; i++) out[i] = parseInt(hex.substr(i * 2, 2), 16);
    return out;
  }

  function randomHex(size) {
    var buf = new Uint8Array(size);
    crypto.getRandomValues(buf);
    return bytesToHex(buf);
  }

  function safeEqual(a, b) {
    if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
    var out = 0;
    for (var i = 0; i < a.length; i++) out |= a.charCodeAt(i) ^ b.charCodeAt(i);
    return out === 0;
  }

  function loadDb() {
    try {
      var parsed = JSON.parse(localStorage.getItem(DB_KEY) || "");
      if (!parsed || !Array.isArray(parsed.users)) throw new Error("empty");
      parsed.sessions = parsed.sessions || {};
      parsed.records = parsed.records || {};
      return parsed;
    } catch (error) {
      return { users: [], sessions: {}, records: {} };
    }
  }

  function saveDb(db) {
    localStorage.setItem(DB_KEY, JSON.stringify(db));
  }

  function publicUser(user) {
    return {
      id: user.id,
      username: user.username,
      email: user.email,
      displayName: user.displayName || user.username
    };
  }

  function blankRecords() {
    return { prompts: [], channels: [], runs: [] };
  }

  function ensureRecords(db, userId) {
    if (!db.records[userId]) db.records[userId] = blankRecords();
    return db.records[userId];
  }

  async function hashPassword(password, saltHex) {
    if (!crypto.subtle) {
      throw new Error("Open this site from localhost so passwords can be hashed on this device.");
    }
    var key = await crypto.subtle.importKey(
      "raw",
      new TextEncoder().encode(password),
      "PBKDF2",
      false,
      ["deriveBits"]
    );
    var bits = await crypto.subtle.deriveBits(
      { name: "PBKDF2", salt: hexToBytes(saltHex), iterations: ITERATIONS, hash: "SHA-256" },
      key,
      256
    );
    return bytesToHex(bits);
  }

  function validateIdentity(input) {
    var username = String(input.username || "").trim();
    var email = String(input.email || "").trim().toLowerCase();
    var password = String(input.password || "");
    if (!/^[a-zA-Z0-9_]{2,24}$/.test(username)) {
      throw new Error("Username is 2 to 24 letters, numbers, or underscores.");
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) || email.length > 254) {
      throw new Error("Enter an email address.");
    }
    if (password.length < 8 || password.length > 200) {
      throw new Error("Password needs at least 8 characters.");
    }
    return { username: username, email: email, password: password };
  }

  function looksSecret(value) {
    return /api[_-]?key|secret|token|BEGIN |sk-|ghp_|AIza|eyJ[a-zA-Z0-9_-]{20,}/i.test(String(value || ""));
  }

  function rejectSecrets(value) {
    if (looksSecret(value)) {
      throw new Error("Don't save keys or tokens here. This desk keeps names, prompts, and notes.");
    }
  }

  function cleanText(value, max, label) {
    var text = String(value || "").replace(/\s+/g, " ").trim();
    if (!text) throw new Error(label + " is required.");
    if (text.length > max) throw new Error(label + " is too long.");
    rejectSecrets(text);
    return text;
  }

  function youtubeUrl(value) {
    var text = String(value || "").trim();
    if (!text) return "";
    rejectSecrets(text);
    var url;
    try {
      url = new URL(text);
    } catch (error) {
      throw new Error("YouTube link needs to be a full https URL.");
    }
    if (url.protocol !== "https:") throw new Error("YouTube link needs to start with https.");
    var host = url.hostname.replace(/^www\./, "");
    if (host !== "youtube.com" && host !== "m.youtube.com" && host !== "youtu.be") {
      throw new Error("Use a youtube.com or youtu.be link.");
    }
    if (url.toString().length > 300) throw new Error("YouTube link is too long.");
    return url.toString();
  }

  function createLocalAdapter() {
    return {
      mode: "local",
      label: "Accounts are saved on this device.",
      async getSession() {
        var token = localStorage.getItem(SESSION_KEY);
        if (!token) return null;
        var db = loadDb();
        var session = db.sessions[token];
        if (!session || session.expiresAt < Date.now()) {
          if (session) delete db.sessions[token];
          saveDb(db);
          localStorage.removeItem(SESSION_KEY);
          return null;
        }
        var user = db.users.find(function (item) { return item.id === session.userId; });
        if (!user) return null;
        return publicUser(user);
      },
      async signUp(input) {
        var identity = validateIdentity(input);
        var db = loadDb();
        if (db.users.some(function (user) { return user.email === identity.email; })) {
          throw new Error("That email is already saved on this device.");
        }
        if (db.users.some(function (user) { return user.username.toLowerCase() === identity.username.toLowerCase(); })) {
          throw new Error("That username is already saved on this device.");
        }
        var salt = randomHex(16);
        var user = {
          id: crypto.randomUUID(),
          username: identity.username,
          email: identity.email,
          displayName: identity.username,
          passwordHash: await hashPassword(identity.password, salt),
          salt: salt,
          iterations: ITERATIONS,
          createdAt: new Date().toISOString()
        };
        db.users.push(user);
        ensureRecords(db, user.id);
        var token = randomHex(32);
        db.sessions[token] = { userId: user.id, expiresAt: Date.now() + 30 * 24 * 60 * 60 * 1000 };
        saveDb(db);
        localStorage.setItem(SESSION_KEY, token);
        return publicUser(user);
      },
      async signIn(input) {
        var email = String(input.email || "").trim().toLowerCase();
        var password = String(input.password || "");
        var db = loadDb();
        var user = db.users.find(function (item) { return item.email === email; });
        var salt = user ? user.salt : randomHex(16);
        var hashed = await hashPassword(password, salt);
        if (!user || !safeEqual(hashed, user.passwordHash)) {
          throw new Error("Email or password does not match.");
        }
        var token = randomHex(32);
        db.sessions[token] = { userId: user.id, expiresAt: Date.now() + 30 * 24 * 60 * 60 * 1000 };
        saveDb(db);
        localStorage.setItem(SESSION_KEY, token);
        return publicUser(user);
      },
      async signOut() {
        var token = localStorage.getItem(SESSION_KEY);
        var db = loadDb();
        if (token && db.sessions[token]) delete db.sessions[token];
        saveDb(db);
        localStorage.removeItem(SESSION_KEY);
      },
      async updateDisplayName(displayName) {
        var session = await this.getSession();
        if (!session) throw new Error("Log in again.");
        var name = cleanText(displayName, 40, "Display name");
        var db = loadDb();
        var user = db.users.find(function (item) { return item.id === session.id; });
        user.displayName = name;
        saveDb(db);
        return publicUser(user);
      },
      async changePassword(currentPassword, nextPassword) {
        var session = await this.getSession();
        if (!session) throw new Error("Log in again.");
        if (String(nextPassword || "").length < 8) throw new Error("New password needs at least 8 characters.");
        var db = loadDb();
        var user = db.users.find(function (item) { return item.id === session.id; });
        var current = await hashPassword(String(currentPassword || ""), user.salt);
        if (!safeEqual(current, user.passwordHash)) throw new Error("Current password does not match.");
        user.salt = randomHex(16);
        user.passwordHash = await hashPassword(String(nextPassword), user.salt);
        user.iterations = ITERATIONS;
        saveDb(db);
      },
      async deleteAccount(password) {
        var session = await this.getSession();
        if (!session) throw new Error("Log in again.");
        var db = loadDb();
        var user = db.users.find(function (item) { return item.id === session.id; });
        var current = await hashPassword(String(password || ""), user.salt);
        if (!safeEqual(current, user.passwordHash)) throw new Error("Password does not match.");
        db.users = db.users.filter(function (item) { return item.id !== user.id; });
        delete db.records[user.id];
        Object.keys(db.sessions).forEach(function (token) {
          if (db.sessions[token].userId === user.id) delete db.sessions[token];
        });
        saveDb(db);
        localStorage.removeItem(SESSION_KEY);
      },
      async listPrompts() {
        var session = await this.getSession();
        return ensureRecords(loadDb(), session.id).prompts.slice().sort(byCreated);
      },
      async createPrompt(body) {
        var session = await this.getSession();
        var db = loadDb();
        var prompt = {
          id: crypto.randomUUID(),
          body: cleanText(body, 500, "Prompt"),
          createdAt: new Date().toISOString(),
          updatedAt: new Date().toISOString()
        };
        ensureRecords(db, session.id).prompts.push(prompt);
        saveDb(db);
        return prompt;
      },
      async updatePrompt(id, body) {
        var session = await this.getSession();
        var db = loadDb();
        var prompt = ensureRecords(db, session.id).prompts.find(function (item) { return item.id === id; });
        if (!prompt) throw new Error("That prompt is not on this account.");
        prompt.body = cleanText(body, 500, "Prompt");
        prompt.updatedAt = new Date().toISOString();
        saveDb(db);
        return prompt;
      },
      async deletePrompt(id) {
        var session = await this.getSession();
        var db = loadDb();
        var records = ensureRecords(db, session.id);
        records.prompts = records.prompts.filter(function (item) { return item.id !== id; });
        saveDb(db);
      },
      async listChannels() {
        var session = await this.getSession();
        return ensureRecords(loadDb(), session.id).channels.slice().sort(byCreated).map(function (channel) {
          var copy = Object.assign({}, channel);
          copy.platform = shownPlatform(copy.platform);
          return copy;
        });
      },
      async createChannel(input) {
        var session = await this.getSession();
        var db = loadDb();
        var channel = channelFrom(input);
        channel.id = crypto.randomUUID();
        channel.createdAt = new Date().toISOString();
        ensureRecords(db, session.id).channels.push(channel);
        saveDb(db);
        return channel;
      },
      async updateChannel(id, input) {
        var session = await this.getSession();
        var db = loadDb();
        var records = ensureRecords(db, session.id);
        var index = records.channels.findIndex(function (item) { return item.id === id; });
        if (index < 0) throw new Error("That channel is not on this account.");
        var next = channelFrom(input);
        next.id = id;
        next.createdAt = records.channels[index].createdAt;
        records.channels[index] = next;
        saveDb(db);
        return next;
      },
      async deleteChannel(id) {
        var session = await this.getSession();
        var db = loadDb();
        var records = ensureRecords(db, session.id);
        records.channels = records.channels.filter(function (item) { return item.id !== id; });
        saveDb(db);
      },
      async listRuns() {
        var session = await this.getSession();
        return ensureRecords(loadDb(), session.id).runs.slice().sort(byCreated);
      },
      async createRun(input) {
        var session = await this.getSession();
        var db = loadDb();
        var run = runFrom(input);
        run.id = crypto.randomUUID();
        run.createdAt = new Date().toISOString();
        ensureRecords(db, session.id).runs.push(run);
        saveDb(db);
        return run;
      },
      async deleteRun(id) {
        var session = await this.getSession();
        var db = loadDb();
        var records = ensureRecords(db, session.id);
        records.runs = records.runs.filter(function (item) { return item.id !== id; });
        saveDb(db);
      },
      async creditStatus() {
        var session = await this.getSession();
        if (!session) return readPurse(GUEST_CREDIT_KEY, CLIPFARMER_LIMITS.GUEST_CLIPS_PER_DAY);
        return readPurse("clipfarmer.local.credits.v1:" + session.id, CLIPFARMER_LIMITS.SIGNED_IN_CLIPS_PER_DAY);
      },
      async spendCredits(cost) {
        var session = await this.getSession();
        if (!session) return spendLocal(GUEST_CREDIT_KEY, CLIPFARMER_LIMITS.GUEST_CLIPS_PER_DAY, cost);
        return spendLocal("clipfarmer.local.credits.v1:" + session.id, CLIPFARMER_LIMITS.SIGNED_IN_CLIPS_PER_DAY, cost);
      }
    };
  }

  function shownPlatform(value) {
    return value === "YouTube" ? "YouTube" : "Phone";
  }

  function channelFrom(input) {
    var platform = input.platform === "Phone" ? "Phone" : "YouTube";
    var notes = String(input.notes || "").trim();
    if (notes.length > 280) throw new Error("Notes are too long.");
    rejectSecrets(notes);
    return {
      name: cleanText(input.name, 80, "Channel name"),
      platform: platform,
      notes: notes
    };
  }

  function runFrom(input) {
    var date = String(input.date || "");
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw new Error("Pick a date.");
    return {
      title: cleanText(input.title, 140, "Title"),
      streamer: cleanText(input.streamer, 80, "Streamer"),
      date: date,
      youtubeUrl: youtubeUrl(input.youtubeUrl)
    };
  }

  function byCreated(a, b) {
    return String(b.createdAt).localeCompare(String(a.createdAt));
  }

  function createSupabaseAdapter(url, anonKey) {
    var parsed;
    try {
      parsed = new URL(url);
    } catch (error) {
      throw new Error("Supabase URL is not a URL.");
    }
    if (parsed.protocol !== "https:") throw new Error("Supabase URL must use https.");
    var origin = parsed.origin;
    var memory = null;

    function readSession() {
      if (memory) return memory;
      try {
        memory = JSON.parse(localStorage.getItem(REMOTE_KEY) || "null");
      } catch (error) {
        memory = null;
      }
      return memory;
    }

    function writeSession(value) {
      memory = value;
      if (!value) localStorage.removeItem(REMOTE_KEY);
      else localStorage.setItem(REMOTE_KEY, JSON.stringify(value));
    }

    function sessionUser(payload) {
      var user = payload.user || {};
      var meta = user.user_metadata || {};
      return {
        accessToken: payload.access_token,
        refreshToken: payload.refresh_token,
        expiresAt: Date.now() + Number(payload.expires_in || 3600) * 1000 - 30000,
        user: {
          id: user.id,
          email: user.email,
          username: meta.username || (user.email || "").split("@")[0],
          displayName: meta.display_name || meta.username || (user.email || "").split("@")[0]
        }
      };
    }

    async function request(path, options) {
      var response = await fetch(origin + path, options);
      var text = await response.text();
      var body = text ? JSON.parse(text) : null;
      if (!response.ok) {
        var message = (body && (body.msg || body.message || body.error_description || body.error)) || "Request failed.";
        var error = new Error(message);
        error.status = response.status;
        throw error;
      }
      return body;
    }

    async function authHeaders() {
      var session = await refreshIfNeeded();
      if (!session) throw new Error("Log in again.");
      return {
        apikey: anonKey,
        Authorization: "Bearer " + session.accessToken,
        "Content-Type": "application/json"
      };
    }

    async function refreshIfNeeded() {
      var session = readSession();
      if (!session) return null;
      if (session.expiresAt > Date.now()) return session;
      var body = await request("/auth/v1/token?grant_type=refresh_token", {
        method: "POST",
        headers: { apikey: anonKey, "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: session.refreshToken })
      });
      var next = sessionUser(body);
      writeSession(next);
      return next;
    }

    async function rest(path, method, payload) {
      var headers = await authHeaders();
      if (method !== "GET" && method !== "DELETE") headers.Prefer = "return=representation";
      var body = await request("/rest/v1/" + path, {
        method: method,
        headers: headers,
        body: payload ? JSON.stringify(payload) : undefined
      });
      return body;
    }

    function mapPrompt(row) {
      return { id: row.id, body: row.body, createdAt: row.created_at, updatedAt: row.updated_at };
    }
    function mapChannel(row) {
      return { id: row.id, name: row.name, platform: shownPlatform(row.platform), notes: row.notes || "", createdAt: row.created_at };
    }
    function mapRun(row) {
      return { id: row.id, title: row.title, streamer: row.streamer, date: row.run_date, youtubeUrl: row.youtube_url || "", createdAt: row.created_at };
    }

    return {
      mode: "supabase",
      label: "",
      async getSession() {
        var session = await refreshIfNeeded();
        return session ? session.user : null;
      },
      async signUp(input) {
        var identity = validateIdentity(input);
        var body = await request("/auth/v1/signup", {
          method: "POST",
          headers: { apikey: anonKey, "Content-Type": "application/json" },
          body: JSON.stringify({
            email: identity.email,
            password: identity.password,
            data: { username: identity.username, display_name: identity.username }
          })
        });
        if (!body || !body.access_token) {
          var pending = new Error("Check your email to confirm the account, then log in.");
          pending.kind = "info";
          throw pending;
        }
        var session = sessionUser(body);
        writeSession(session);
        return session.user;
      },
      async signIn(input) {
        var body = await request("/auth/v1/token?grant_type=password", {
          method: "POST",
          headers: { apikey: anonKey, "Content-Type": "application/json" },
          body: JSON.stringify({
            email: String(input.email || "").trim().toLowerCase(),
            password: String(input.password || "")
          })
        });
        var session = sessionUser(body);
        writeSession(session);
        return session.user;
      },
      async requestPasswordReset(email, redirectTo) {
        var address = String(email || "").trim().toLowerCase();
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(address)) throw new Error("Enter your email address first.");
        var query = redirectTo ? "?redirect_to=" + encodeURIComponent(redirectTo) : "";
        await request("/auth/v1/recover" + query, {
          method: "POST",
          headers: { apikey: anonKey, "Content-Type": "application/json" },
          body: JSON.stringify({ email: address })
        });
      },
      async completePasswordReset(accessToken, nextPassword) {
        if (String(nextPassword || "").length < 8) throw new Error("New password needs at least 8 characters.");
        await request("/auth/v1/user", {
          method: "PUT",
          headers: { apikey: anonKey, Authorization: "Bearer " + accessToken, "Content-Type": "application/json" },
          body: JSON.stringify({ password: String(nextPassword) })
        });
      },
      async signOut() {
        var session = readSession();
        writeSession(null);
        if (!session) return;
        try {
          await request("/auth/v1/logout", {
            method: "POST",
            headers: { apikey: anonKey, Authorization: "Bearer " + session.accessToken }
          });
        } catch (error) {
          /* local session is already cleared */
        }
      },
      async updateDisplayName(displayName) {
        var name = cleanText(displayName, 40, "Display name");
        var session = await refreshIfNeeded();
        var body = await request("/auth/v1/user", {
          method: "PUT",
          headers: await authHeaders(),
          body: JSON.stringify({ data: { username: session.user.username, display_name: name } })
        });
        session.user.displayName = (body.user_metadata && body.user_metadata.display_name) || name;
        writeSession(session);
        return session.user;
      },
      async changePassword(currentPassword, nextPassword) {
        if (String(nextPassword || "").length < 8) throw new Error("New password needs at least 8 characters.");
        var session = await refreshIfNeeded();
        await this.signIn({ email: session.user.email, password: currentPassword });
        await request("/auth/v1/user", {
          method: "PUT",
          headers: await authHeaders(),
          body: JSON.stringify({ password: String(nextPassword) })
        });
      },
      async deleteAccount(password) {
        var session = await refreshIfNeeded();
        await this.signIn({ email: session.user.email, password: password });
        try {
          await rest("rpc/delete_own_account", "POST", {});
        } catch (error) {
          throw new Error("Apply supabase/schema.sql so delete_own_account exists.");
        }
        writeSession(null);
      },
      async listPrompts() {
        var rows = await rest("prompts?select=id,body,created_at,updated_at&order=created_at.desc", "GET");
        return (rows || []).map(mapPrompt);
      },
      async createPrompt(body) {
        var session = await refreshIfNeeded();
        var rows = await rest("prompts", "POST", [{ user_id: session.user.id, body: cleanText(body, 500, "Prompt") }]);
        return mapPrompt(rows[0]);
      },
      async updatePrompt(id, body) {
        var rows = await rest("prompts?id=eq." + encodeURIComponent(id), "PATCH", {
          body: cleanText(body, 500, "Prompt"),
          updated_at: new Date().toISOString()
        });
        return mapPrompt(rows[0]);
      },
      async deletePrompt(id) {
        await rest("prompts?id=eq." + encodeURIComponent(id), "DELETE");
      },
      async listChannels() {
        var rows = await rest("channels?select=id,name,platform,notes,created_at&order=created_at.desc", "GET");
        return (rows || []).map(mapChannel);
      },
      async createChannel(input) {
        var session = await refreshIfNeeded();
        var channel = channelFrom(input);
        var rows = await rest("channels", "POST", [{
          user_id: session.user.id,
          name: channel.name,
          platform: channel.platform,
          notes: channel.notes
        }]);
        return mapChannel(rows[0]);
      },
      async updateChannel(id, input) {
        var channel = channelFrom(input);
        var rows = await rest("channels?id=eq." + encodeURIComponent(id), "PATCH", {
          name: channel.name,
          platform: channel.platform,
          notes: channel.notes
        });
        return mapChannel(rows[0]);
      },
      async deleteChannel(id) {
        await rest("channels?id=eq." + encodeURIComponent(id), "DELETE");
      },
      async listRuns() {
        var rows = await rest("runs?select=id,title,streamer,run_date,youtube_url,created_at&order=created_at.desc", "GET");
        return (rows || []).map(mapRun);
      },
      async createRun(input) {
        var session = await refreshIfNeeded();
        var run = runFrom(input);
        var rows = await rest("runs", "POST", [{
          user_id: session.user.id,
          title: run.title,
          streamer: run.streamer,
          run_date: run.date,
          youtube_url: run.youtubeUrl
        }]);
        return mapRun(rows[0]);
      },
      async deleteRun(id) {
        await rest("runs?id=eq." + encodeURIComponent(id), "DELETE");
      },
      async creditStatus() {
        var session = await this.getSession();
        if (!session) return readPurse(GUEST_CREDIT_KEY, CLIPFARMER_LIMITS.GUEST_CLIPS_PER_DAY);
        try {
          var row = await rest("rpc/credit_status", "POST", {});
          if (!row || row.ok === false) throw new Error("Credits are not ready yet.");
          return { remaining: Number(row.remaining), limit: Number(row.limit) || CLIPFARMER_LIMITS.SIGNED_IN_CLIPS_PER_DAY, day: row.day };
        } catch (error) {
          return readPurse("clipfarmer.local.credits.v1:" + session.id, CLIPFARMER_LIMITS.SIGNED_IN_CLIPS_PER_DAY);
        }
      },
      async spendCredits(cost) {
        var session = await this.getSession();
        if (!session) return spendLocal(GUEST_CREDIT_KEY, CLIPFARMER_LIMITS.GUEST_CLIPS_PER_DAY, cost);
        var row;
        try {
          row = await rest("rpc/spend_credit", "POST", { p_cost: Math.floor(Number(cost) || 0) });
        } catch (error) {
          return spendLocal("clipfarmer.local.credits.v1:" + session.id, CLIPFARMER_LIMITS.SIGNED_IN_CLIPS_PER_DAY, cost);
        }
        if (!row || row.ok === false) {
          var error = new Error(row && row.error === "insufficient" ? "Not enough credits today." : "Could not spend a credit.");
          error.remaining = row ? Number(row.remaining) : 0;
          throw error;
        }
        return { remaining: Number(row.remaining), limit: Number(row.limit) || CLIPFARMER_LIMITS.SIGNED_IN_CLIPS_PER_DAY, spent: Number(row.spent) || cost };
      }
    };
  }

  function updateNav(session) {
    var link = document.getElementById("nav-login");
    if (!link) return;
    if (session) {
      link.textContent = "Dashboard";
      link.setAttribute("href", "/dashboard");
    } else if (document.body && document.body.dataset.page === "login") {
      link.textContent = "Sign up";
      link.setAttribute("href", "/signup");
    } else {
      link.textContent = "Log in";
      link.setAttribute("href", "/login");
    }
  }

  function createAuth() {
    var current = config();
    if (current.supabaseUrl && current.supabaseAnonKey) {
      return createSupabaseAdapter(current.supabaseUrl, current.supabaseAnonKey);
    }
    return createLocalAdapter();
  }

  window.ClipfarmerAuth = {
    create: createAuth,
    updateNav: updateNav,
    commandFor: function (session, prompt) {
      var name = session.displayName || session.username;
      var safeName = /[\s"]/.test(name) ? '"' + name.replace(/"/g, "") + '"' : name;
      var body = String(prompt || "").replace(/"/g, "'");
      return "clipfarmer.bat --user " + safeName + ' "' + body + '"';
    }
  };
})();
