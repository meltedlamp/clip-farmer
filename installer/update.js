/* Clip Farmer update banner: on launch (and once a day while open) asks this app's own server whether the website
   has a newer version. "Update now" installs it safely (your profiles, clips and settings are kept) and restarts. */
"use strict";
(function () {
  const SNOOZE = "cf_update_later";
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  let bar = null;

  async function check(force) {
    let j;
    try { j = await (await fetch("/api/update/check" + (force ? "?force=1" : ""), { cache: "no-store" })).json(); } catch (e) { return; }
    if (!j || !j.newer) return;
    let later = {}; try { later = JSON.parse(localStorage.getItem(SNOOZE) || "{}"); } catch (e) {}
    if (later.v === j.latest && Date.now() - later.at < 24 * 3600 * 1000) return;
    show(j);
  }

  function show(j) {
    if (bar) bar.remove();
    bar = el("div", "upd-bar"); bar.setAttribute("role", "status");
    const ic = el("div", "upd-ic"); ic.innerHTML = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12M7 10l5 5 5-5M5 21h14"/></svg>';
    const body = el("div", "upd-body");
    body.append(el("b", null, "A new version of Clip Farmer is ready"), el("span", "upd-v", "Version " + j.latest + (j.released ? " · " + j.released : "") + " (you have " + j.current + ")"));
    if (j.notes && j.notes.length) { const ul = el("ul", "upd-notes"); j.notes.forEach((n) => ul.append(el("li", null, n))); body.append(ul); }
    body.append(el("span", "upd-keep", "Your profiles, clips and settings stay as they are."));
    const msg = el("span", "upd-msg"); body.append(msg);
    const acts = el("div", "upd-acts");
    const go = el("button", "btn primary sm", "Update now");
    const later = el("button", "btn ghost sm", "Later");
    acts.append(go, later);
    bar.append(ic, body, acts);
    document.body.append(bar);
    later.onclick = () => { try { localStorage.setItem(SNOOZE, JSON.stringify({ v: j.latest, at: Date.now() })); } catch (e) {} bar.remove(); bar = null; };
    go.onclick = () => start(go, later, msg);
  }

  async function start(go, later, msg) {
    go.disabled = later.disabled = true; msg.className = "upd-msg"; msg.textContent = "Downloading the new version…";
    let r, j = {};
    try { r = await fetch("/api/update/apply", { method: "POST", headers: { "X-CF": "1" } }); j = await r.json(); } catch (e) { j = { error: "Couldn't start the update." }; }
    if (!r || !r.ok) { fail(go, later, msg, r && r.status === 401 ? "Log in first, then press Update now." : j.error || "Couldn't start the update."); return; }
    const words = { checking: "Checking…", downloading: "Downloading the new version…", installing: "Installing (your files are backed up first)…", setup: "Setting up new parts…", done: "Done. Restarting Clip Farmer…" };
    let restarting = false;
    const t0 = Date.now();
    const poll = async () => {
      let s = null;
      try { s = await (await fetch("/api/update/status", { cache: "no-store" })).json(); } catch (e) { restarting = true; }   // old server stopped
      if (s) {
        if (s.stage === "error") return fail(go, later, msg, s.error || "The update didn't work. Your old version is still here.");
        if (restarting && s.stage === "idle") { location.reload(); return; }                                              // the new version is up
        if (s.stage === "done") restarting = true;
        if (words[s.stage]) msg.textContent = words[s.stage];
      }
      if (restarting) msg.textContent = words.done;
      if (Date.now() - t0 > 30 * 60 * 1000) return fail(go, later, msg, "This is taking too long. Close Clip Farmer and open it again.");
      setTimeout(poll, 1500);
    };
    setTimeout(poll, 800);
  }

  function fail(go, later, msg, text) { msg.className = "upd-msg bad"; msg.textContent = text; go.disabled = later.disabled = false; go.textContent = "Try again"; }

  setTimeout(() => check(false), 1500);
  setInterval(() => check(false), 24 * 3600 * 1000);
})();
