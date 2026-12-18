(function () {
  var page = document.body.getAttribute("data-page");
  var auth;
  try {
    auth = ClipfarmerAuth.create();
  } catch (error) {
    var gate = document.getElementById("auth-gate");
    if (gate) gate.textContent = error.message;
    var formError = document.getElementById("form-error");
    if (formError) {
      formError.hidden = false;
      formError.textContent = error.message;
    }
    return;
  }

  function setError(id, message) {
    var el = document.getElementById(id || "form-error");
    if (!el) return;
    if (!message) {
      el.hidden = true;
      el.textContent = "";
      el.classList.remove("is-info");
      return;
    }
    el.hidden = false;
    el.textContent = message;
  }

  function setNotice(message) {
    var el = document.getElementById("auth-notice");
    if (!el) return;
    el.hidden = !message;
    el.textContent = message || "";
  }

  function friendly(error) {
    var message = (error && error.message) || "Something went wrong. Try again.";
    if (/invalid login credentials/i.test(message)) {
      return "That email and password don't match. Check them and try again, or use Forgot password.";
    }
    if (/email not confirmed/i.test(message)) {
      return "That email isn't confirmed yet. Open the confirmation email we sent, then log in.";
    }
    if (/failed to fetch|networkerror|load failed/i.test(message)) {
      return "Can't reach the server. Check your connection and try again.";
    }
    return message;
  }

  function nextPage() {
    var next = new URLSearchParams(location.search).get("next");
    if (next === "dashboard.html" || next === "settings.html") return next;
    return "dashboard.html";
  }

  function requireSession(session) {
    if (session) return true;
    var file = page + ".html";
    location.replace("login.html?next=" + encodeURIComponent(file) + "&need=1");
    return false;
  }

  function field(form, name) {
    return form.elements[name];
  }

  function buttonBusy(button, busy, label) {
    button.disabled = busy;
    if (label) button.textContent = label;
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (error) {
      /* fall through */
    }
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.left = "-9999px";
    document.body.appendChild(area);
    area.select();
    var ok = document.execCommand("copy");
    area.remove();
    return ok;
  }

  function emptyNote(text) {
    var p = document.createElement("p");
    p.className = "empty";
    p.textContent = text;
    return p;
  }

  function rowActions(spec) {
    var wrap = document.createElement("div");
    wrap.className = "row-actions";
    spec.forEach(function (item) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = item.className || "text-button";
      button.textContent = item.label;
      button.addEventListener("click", item.onClick);
      wrap.appendChild(button);
    });
    return wrap;
  }

  function renderPrompts(session, prompts) {
    var list = document.getElementById("prompt-list");
    list.replaceChildren();
    if (!prompts.length) {
      list.appendChild(emptyNote("No saved prompts yet. A new account starts empty."));
      return;
    }
    prompts.forEach(function (prompt) {
      var article = document.createElement("article");
      article.className = "entry";
      var body = document.createElement("p");
      body.className = "entry-title";
      body.textContent = prompt.body;
      var code = document.createElement("code");
      code.textContent = ClipfarmerAuth.commandFor(session, prompt.body);
      var copy = { label: "Copy command", onClick: async function (event) {
        var button = event.currentTarget;
        var ok = await copyText(code.textContent);
        button.textContent = ok ? "Copied" : "Copy failed";
        window.setTimeout(function () { button.textContent = "Copy command"; }, 1400);
      }};
      var edit = { label: "Edit", onClick: function () {
        var form = document.getElementById("prompt-form");
        field(form, "body").value = prompt.body;
        form.dataset.editing = prompt.id;
        form.querySelector("[type=submit]").textContent = "Update prompt";
        field(form, "body").focus();
      }};
      var remove = { label: "Delete", onClick: async function (event) {
        if (event.currentTarget.dataset.confirm !== "yes") {
          event.currentTarget.dataset.confirm = "yes";
          event.currentTarget.textContent = "Confirm";
          return;
        }
        await auth.deletePrompt(prompt.id);
        renderPrompts(session, await auth.listPrompts());
      }};
      article.append(body, code, rowActions([copy, edit, remove]));
      list.appendChild(article);
    });
  }

  function renderChannels(channels) {
    var list = document.getElementById("channel-list");
    list.replaceChildren();
    if (!channels.length) {
      list.appendChild(emptyNote("No channels yet."));
      return;
    }
    channels.forEach(function (channel) {
      var article = document.createElement("article");
      article.className = "entry";
      var title = document.createElement("p");
      title.className = "entry-title";
      title.textContent = channel.name;
      var meta = document.createElement("p");
      meta.className = "entry-meta";
      meta.textContent = channel.platform + (channel.notes ? " · " + channel.notes : "");
      var edit = { label: "Edit", onClick: function () {
        var form = document.getElementById("channel-form");
        field(form, "name").value = channel.name;
        field(form, "platform").value = channel.platform;
        field(form, "notes").value = channel.notes;
        form.dataset.editing = channel.id;
        form.querySelector("[type=submit]").textContent = "Update channel";
      }};
      var remove = { label: "Delete", onClick: async function (event) {
        if (event.currentTarget.dataset.confirm !== "yes") {
          event.currentTarget.dataset.confirm = "yes";
          event.currentTarget.textContent = "Confirm";
          return;
        }
        await auth.deleteChannel(channel.id);
        renderChannels(await auth.listChannels());
      }};
      article.append(title, meta, rowActions([edit, remove]));
      list.appendChild(article);
    });
  }

  function renderRuns(runs) {
    var list = document.getElementById("run-list");
    list.replaceChildren();
    if (!runs.length) {
      list.appendChild(emptyNote("No runs yet."));
      return;
    }
    runs.forEach(function (run) {
      var article = document.createElement("article");
      article.className = "entry";
      var title = document.createElement("p");
      title.className = "entry-title";
      title.textContent = run.title;
      var meta = document.createElement("p");
      meta.className = "entry-meta";
      meta.textContent = run.streamer + " · " + run.date;
      article.append(title, meta);
      if (run.youtubeUrl) {
        var link = document.createElement("a");
        link.href = run.youtubeUrl;
        link.textContent = run.youtubeUrl;
        link.rel = "noopener noreferrer";
        link.target = "_blank";
        article.appendChild(link);
      }
      article.appendChild(rowActions([{
        label: "Delete",
        onClick: async function (event) {
          if (event.currentTarget.dataset.confirm !== "yes") {
            event.currentTarget.dataset.confirm = "yes";
            event.currentTarget.textContent = "Confirm";
            return;
          }
          await auth.deleteRun(run.id);
          renderRuns(await auth.listRuns());
        }
      }]));
      list.appendChild(article);
    });
  }

  function greet(session) {
    var heading = document.getElementById("greet");
    if (heading) heading.textContent = "Hello, " + (session.displayName || session.username) + ".";
    var mode = document.getElementById("account-mode");
    if (mode) mode.textContent = auth.label;
  }

  function recoveryParams() {
    var raw = String(location.hash || "").replace(/^#/, "");
    if (!raw) return null;
    var params = new URLSearchParams(raw);
    if (params.get("error_description") || params.get("error_code")) {
      return { error: (params.get("error_description") || "").replace(/\+/g, " ") };
    }
    if (params.get("type") === "recovery" && params.get("access_token")) {
      return { token: params.get("access_token") };
    }
    return null;
  }

  function bindLogin() {
    var form = document.getElementById("login-form");
    var mode = document.getElementById("account-mode");
    mode.textContent = auth.label;
    var query = new URLSearchParams(location.search);
    var wanted = query.get("next");
    if (query.get("need") === "1" || wanted) {
      setNotice(wanted === "settings.html"
        ? "Log in to see your settings."
        : "Log in to see your dashboard.");
    }

    var forgot = document.getElementById("forgot-link");
    if (forgot) {
      if (typeof auth.requestPasswordReset !== "function") {
        forgot.parentElement.hidden = true;
      } else {
        forgot.addEventListener("click", async function () {
          setError("form-error", "");
          setNotice("");
          var address = field(form, "email").value;
          if (!String(address).trim()) {
            setError("form-error", "Type your email above, then press Forgot password.");
            field(form, "email").focus();
            return;
          }
          forgot.disabled = true;
          try {
            await auth.requestPasswordReset(address, location.origin + "/login");
            setNotice("If that email has an account, a reset link is on its way. Check your inbox and spam folder.");
          } catch (error) {
            setError("form-error", friendly(error));
          }
          forgot.disabled = false;
        });
      }
    }

    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      setError("form-error", "");
      var button = form.querySelector("[type=submit]");
      buttonBusy(button, true, "Logging in…");
      try {
        await auth.signIn({
          email: field(form, "email").value,
          password: field(form, "password").value
        });
        field(form, "password").value = "";
        location.replace(nextPage());
      } catch (error) {
        setError("form-error", friendly(error));
        buttonBusy(button, false, "Log in");
      }
    });
  }

  function bindRecovery(recovery) {
    var form = document.getElementById("reset-form");
    var login = document.getElementById("login-form");
    if (!form || !login) return false;
    login.hidden = true;
    form.hidden = false;
    document.title = "Choose a new password · Clip Farmer";
    if (recovery.error || typeof auth.completePasswordReset !== "function") {
      form.querySelector("[type=submit]").hidden = true;
      form.querySelector("label").hidden = true;
      setError("reset-error", recovery.error
        ? "That reset link has expired or was already used. Go back and press Forgot password for a new one."
        : "Password reset isn't available here.");
      return true;
    }
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      setError("reset-error", "");
      var button = form.querySelector("[type=submit]");
      buttonBusy(button, true, "Saving…");
      try {
        await auth.completePasswordReset(recovery.token, field(form, "password").value);
        field(form, "password").value = "";
        history.replaceState(null, "", location.pathname);
        form.hidden = true;
        login.hidden = false;
        bindLogin();
        setNotice("Password updated. Log in with your new password.");
      } catch (error) {
        setError("reset-error", friendly(error));
        buttonBusy(button, false, "Save new password");
      }
    });
    return true;
  }

  function bindSignup() {
    var form = document.getElementById("signup-form");
    document.getElementById("account-mode").textContent = auth.label;
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      setError("form-error", "");
      var button = form.querySelector("[type=submit]");
      buttonBusy(button, true, "Creating…");
      try {
        await auth.signUp({
          username: field(form, "username").value,
          email: field(form, "email").value,
          password: field(form, "password").value
        });
        field(form, "password").value = "";
        location.replace("dashboard.html");
      } catch (error) {
        setError("form-error", friendly(error));
        if (error && error.kind === "info") document.getElementById("form-error").classList.add("is-info");
        buttonBusy(button, false, "Create account");
      }
    });
  }

  async function bindDashboard(session) {
    greet(session);
    document.getElementById("app").hidden = false;
    document.getElementById("auth-gate").hidden = true;
    renderPrompts(session, await auth.listPrompts());
    renderChannels(await auth.listChannels());
    renderRuns(await auth.listRuns());

    document.getElementById("prompt-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      setError("prompt-error", "");
      var form = event.currentTarget;
      try {
        if (form.dataset.editing) {
          await auth.updatePrompt(form.dataset.editing, field(form, "body").value);
          delete form.dataset.editing;
          form.querySelector("[type=submit]").textContent = "Save prompt";
        } else {
          await auth.createPrompt(field(form, "body").value);
        }
        form.reset();
        renderPrompts(await auth.getSession(), await auth.listPrompts());
      } catch (error) {
        setError("prompt-error", error.message);
      }
    });

    document.getElementById("channel-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      setError("channel-error", "");
      var form = event.currentTarget;
      var input = {
        name: field(form, "name").value,
        platform: field(form, "platform").value,
        notes: field(form, "notes").value
      };
      try {
        if (form.dataset.editing) {
          await auth.updateChannel(form.dataset.editing, input);
          delete form.dataset.editing;
          form.querySelector("[type=submit]").textContent = "Add channel";
        } else {
          await auth.createChannel(input);
        }
        form.reset();
        renderChannels(await auth.listChannels());
      } catch (error) {
        setError("channel-error", error.message);
      }
    });

    document.getElementById("run-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      setError("run-error", "");
      var form = event.currentTarget;
      try {
        await auth.createRun({
          title: field(form, "title").value,
          streamer: field(form, "streamer").value,
          date: field(form, "date").value,
          youtubeUrl: field(form, "youtube").value
        });
        form.reset();
        renderRuns(await auth.listRuns());
      } catch (error) {
        setError("run-error", error.message);
      }
    });

    document.getElementById("logout").addEventListener("click", async function () {
      await auth.signOut();
      location.replace("index.html");
    });
  }

  function bindSettings(session) {
    greet(session);
    document.getElementById("app").hidden = false;
    document.getElementById("auth-gate").hidden = true;
    field(document.getElementById("display-form"), "displayName").value = session.displayName || session.username;

    document.getElementById("display-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      setError("display-error", "");
      try {
        var next = await auth.updateDisplayName(field(event.currentTarget, "displayName").value);
        greet(next);
        setError("display-note", "Display name saved.");
        document.getElementById("display-note").hidden = false;
      } catch (error) {
        setError("display-error", error.message);
      }
    });

    document.getElementById("password-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      setError("password-error", "");
      var form = event.currentTarget;
      var next = field(form, "next").value;
      if (next !== field(form, "confirm").value) {
        setError("password-error", "New passwords do not match.");
        return;
      }
      var button = form.querySelector("[type=submit]");
      buttonBusy(button, true, "Updating…");
      try {
        await auth.changePassword(field(form, "current").value, next);
        form.reset();
        setError("password-note", "Password updated.");
        document.getElementById("password-note").hidden = false;
      } catch (error) {
        setError("password-error", error.message);
      }
      buttonBusy(button, false, "Change password");
    });

    document.getElementById("delete-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      setError("delete-error", "");
      var form = event.currentTarget;
      if (!field(form, "confirm").checked) {
        setError("delete-error", "Confirm that you want to delete this account.");
        return;
      }
      try {
        await auth.deleteAccount(field(form, "password").value);
        field(form, "password").value = "";
        location.replace("index.html");
      } catch (error) {
        setError("delete-error", error.message);
      }
    });

    document.getElementById("logout").addEventListener("click", async function () {
      await auth.signOut();
      location.replace("index.html");
    });
  }

  function mountParticles() {
    var canvas = document.getElementById("auth-particles");
    if (!canvas || !window.ClipParticles) return;
    ClipParticles.mount(canvas, {
      host: document.body,
      anchor: document.querySelector(".auth-card")
    });
    ClipParticles.attachTilt(".auth-card, .panel");
  }

  auth.getSession().then(function (session) {
    ClipfarmerAuth.updateNav(session);
    if (page === "login") {
      window.addEventListener("hashchange", function () { if (recoveryParams()) location.reload(); });
      var recovery = recoveryParams();
      if (recovery && bindRecovery(recovery)) {
        mountParticles();
        return;
      }
      if (session) location.replace("dashboard.html");
      else {
        bindLogin();
        mountParticles();
      }
      return;
    }
    if (page === "signup") {
      if (session) location.replace("dashboard.html");
      else {
        bindSignup();
        mountParticles();
      }
      return;
    }
    if (page === "dashboard") {
      if (!requireSession(session)) return;
      bindDashboard(session);
      if (window.ClipParticles) ClipParticles.attachTilt(".panel");
      return;
    }
    if (page === "settings") {
      if (!requireSession(session)) return;
      bindSettings(session);
      if (window.ClipParticles) ClipParticles.attachTilt(".panel");
    }
  }).catch(function (error) {
    setError("form-error", error.message || "This page could not open the account store.");
    var gate = document.getElementById("auth-gate");
    if (gate) gate.textContent = error.message;
  });
})();
