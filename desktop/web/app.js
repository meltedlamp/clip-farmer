/* Clip Farmer v2: chat-first single-page app (vanilla JS, no build, works offline). */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const ICON = {
  plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
  chat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>',
  queue: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="7" height="16" rx="2"/><path d="M14 6h7M14 12h7M14 18h5"/></svg>',
  stats: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/></svg>',
  brain: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5a3 3 0 0 0-5.9-.8A3 3 0 0 0 4 9.6a3.5 3.5 0 0 0 1 6.3A3 3 0 0 0 9 20a3 3 0 0 0 3-2.4M12 5a3 3 0 0 1 5.9-.8A3 3 0 0 1 20 9.6a3.5 3.5 0 0 1-1 6.3A3 3 0 0 1 15 20a3 3 0 0 1-3-2.4M12 5v12.6"/></svg>',
  gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 0 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 0 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 0 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 0 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
  coin: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M14.5 9a2.5 2.5 0 0 0-2.5-1.5c-1.4 0-2.5.8-2.5 2s1.1 1.7 2.5 2 2.5.8 2.5 2-1.1 2-2.5 2A2.5 2.5 0 0 1 9.5 15M12 6v1.5M12 16.5V18"/></svg>',
  send: '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M5 12l7-7 7 7"/></svg>',
  clip: '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21.4 11.1l-9.2 9.2a6 6 0 0 1-8.5-8.5l9.2-9.2a4 4 0 0 1 5.7 5.7l-9.2 9.2a2 2 0 0 1-2.8-2.8l8.5-8.5"/></svg>',
  out: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/></svg>',
  sun: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
  moon: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>',
  check: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6L9 17l-5-5"/></svg>',
  x: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><path d="M18 6L6 18M6 6l12 12"/></svg>',
  play: '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>',
  menu: '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 6h18M3 12h18M3 18h18"/></svg>',
  trash: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/></svg>',
};
const LOGO = "/static/logo.svg";
const S = { me: null, chats: [], route: "", polls: {}, typed: {}, uploads: [], lastChatJson: "", pendingSend: false };
const REASONS = { bad_cut: "✂️ Bad cut", boring: "😴 Boring", wrong_moment: "🎯 Wrong moment", caption_error: "🔤 Caption error",
  meme_misfit: "🤡 Meme didn't fit", audio_issue: "🔊 Audio issue", too_long: "⏱️ Too long", too_short: "⚡ Too short", other: "🤷 Other" };
const CTYPE_LABEL = { auto: "Auto-detect", stream: "Stream (facecam + game)", gaming: "Gaming (no cam)", podcast: "Podcast / interview", irl: "IRL / vlog", tutorial: "Tutorial", sports: "Sports", general: "Other / long video" };
const STYLE_LABEL = { auto: "Auto", hype: "🔥 Hype", funny: "😂 Funny", rage: "😡 Rage", clutch: "🎯 Clutch", storytime: "📖 Storytime" };

/* ---------- helpers ---------- */
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;            // only used with static, trusted strings (icons)
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "style") el.style.cssText = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat(9)) { if (c == null || c === false) continue; add(el, c instanceof Node ? c : document.createTextNode(String(c))); }
  return el;
}
function add(el, ...kids) { el.append(...kids.flat(9).filter((x) => x != null && x !== false)); return el; }
const icon = (name) => h("span", { html: ICON[name], style: "display:inline-flex" });
function esc(s) { return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function mdLite(s) {  // safe: escape first, then a few markdown bits
  let t = esc(s);
  t = t.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");
  t = t.replace(/(https?:\/\/[^\s<]+)/g, (u) => `<a href="${u}" target="_blank" rel="noopener noreferrer">${u}</a>`);
  return t;
}
function mdBlock(s) {  // STYLE_GUIDE.md -> safe html
  const lines = esc(s).split("\n"); let out = "", inList = false;
  for (const ln of lines) {
    const l = ln.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>").replace(/_([^_]+)_/g, "<i>$1</i>");
    if (/^\s*- /.test(ln)) { if (!inList) { out += "<ul>"; inList = true; } out += "<li>" + l.replace(/^\s*- /, "") + "</li>"; continue; }
    if (inList) { out += "</ul>"; inList = false; }
    if (/^### /.test(ln)) out += "<h3>" + l.slice(4) + "</h3>"; else if (/^## /.test(ln)) out += "<h2>" + l.slice(3) + "</h2>";
    else if (/^# /.test(ln)) out += "<h1>" + l.slice(2) + "</h1>"; else if (l.trim()) out += "<p>" + l + "</p>";
  }
  return out + (inList ? "</ul>" : "");
}
async function api(method, url, data) {
  const opt = { method, headers: { "X-CF": "1" } };
  if (data instanceof FormData) opt.body = data; else if (data !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(data); }
  const r = await fetch(url, opt);
  let j = {}; try { j = await r.json(); } catch (e) { j = { error: "Server error (" + r.status + ")" }; }
  if (r.status === 401 && j.login) { S.me = null; renderAuth(); throw new Error(j.error); }
  if (!r.ok) throw new Error(j.error || ("Error " + r.status));
  return j;
}
let toastT;
function toast(msg, bad) { const t = $("#toast"); t.textContent = msg; t.className = "toast show" + (bad ? " bad" : ""); clearTimeout(toastT); toastT = setTimeout(() => (t.className = "toast"), 3400); }
function fmtNum(n) { if (n == null) return "–"; if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + "M"; if (n >= 1e3) return (n / 1e3).toFixed(n >= 1e4 ? 0 : 1) + "K"; return String(n); }
function fmtDur(s) { s = Math.round(s || 0); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); }
function timeAgo(iso) { if (!iso) return ""; const d = (Date.now() - new Date(iso).getTime()) / 1000; if (d < 60) return "just now"; if (d < 3600) return Math.floor(d / 60) + "m ago"; if (d < 86400) return Math.floor(d / 3600) + "h ago"; return Math.floor(d / 86400) + "d ago"; }
function setTheme(t) { document.documentElement.setAttribute("data-theme", t); localStorage.setItem("cf_theme", t); }
setTheme(localStorage.getItem("cf_theme") || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"));
function stopPolls() { for (const k in S.polls) { clearTimeout(S.polls[k]); delete S.polls[k]; } }

/* ---------- modal ---------- */
function openModal(build, wide) {
  const m = $("#modal"), c = $("#modal-card"); c.className = "modal-card" + (wide ? " wide" : ""); c.innerHTML = ""; c.append(build(closeModal)); m.classList.remove("hidden");
  m.onclick = (e) => { if (e.target === m) closeModal(); };
  document.onkeydown = (e) => { if (e.key === "Escape") closeModal(); };
}
function closeModal() { $("#modal").classList.add("hidden"); $("#modal-card").innerHTML = ""; document.onkeydown = null; }

/* ---------- auth ---------- */
function renderAuth(mode = "login", pre = {}) {
  stopPolls();
  const app = $("#app"); app.className = ""; app.innerHTML = "";
  const err = h("div", { class: "err" });
  const f = h("form", { autocomplete: "on" });
  const userIn = h("input", { type: "text", name: "username", placeholder: "Username", autocomplete: "username", value: pre.user || "", required: true });
  const pw = h("input", { type: "password", placeholder: "Password", autocomplete: mode === "login" ? "current-password" : "new-password", required: true });
  const pw2 = h("input", { type: "password", placeholder: "Type it again", autocomplete: "new-password" });
  let title = "Welcome back", sub = "Log in to your Clip Farmer profile", btn = "Log in";
  if (mode === "signup") { title = "Create a profile"; sub = "Your own private clips, channels and history"; btn = "Create profile"; }
  if (mode === "first") { title = "Set your password"; sub = `First login for “${pre.user}”: choose a password (8+ characters).`; btn = "Set password & log in"; }
  add(f, h("label", { class: "field" }, "Username", userIn), h("label", { class: "field" }, mode === "first" ? "New password" : "Password", pw));
  if (mode !== "login") add(f, h("label", { class: "field" }, "Confirm password", pw2));
  if (mode === "first") userIn.readOnly = true;
  const b = h("button", { class: "btn primary", type: "submit" }, btn);
  add(f, err, b);
  f.onsubmit = async (e) => {
    e.preventDefault(); err.textContent = ""; b.disabled = true;
    try {
      let r;
      if (mode === "signup") r = await api("POST", "/api/signup", { user: userIn.value, password: pw.value, password2: pw2.value });
      else if (mode === "first") r = await api("POST", "/api/login", { user: userIn.value, new_password: pw.value, new_password2: pw2.value });
      else r = await api("POST", "/api/login", { user: userIn.value, password: pw.value });
      if (r.first_password) return renderAuth("first", { user: r.user });
      await boot();
    } catch (ex) { err.textContent = ex.message; b.disabled = false; }
  };
  const sw = mode === "login" ? h("div", { class: "switchlink" }, "New here? ", h("a", { onclick: () => renderAuth("signup") }, "Create a profile"))
    : h("div", { class: "switchlink" }, "Have a profile? ", h("a", { onclick: () => renderAuth("login") }, "Log in"));
  add(app, h("div", { class: "auth" }, h("div", { class: "box" }, h("img", { class: "logo", src: LOGO, alt: "" }), h("h1", {}, mode === "login" ? "Clip Farmer" : title),
    h("div", { class: "sub" }, mode === "login" ? sub : ""), mode === "login" ? h("div") : h("div", { class: "sub" }, sub), f, sw,
    h("div", { class: "note" }, "Runs only on this PC. Nothing is uploaded without you pressing Approve."))));
  (mode === "first" ? pw : userIn).focus();
}

/* ---------- shell ---------- */
async function boot() {
  try { S.me = await api("GET", "/api/me"); } catch (e) { return renderAuth(); }
  if (S.me.settings && S.me.settings.theme && !localStorage.getItem("cf_theme")) setTheme(S.me.settings.theme);
  renderShell(); route();
}
function renderShell() {
  const app = $("#app"); app.className = ""; app.innerHTML = "";
  const navItem = (href, ic, label, id) => h("a", { href, "data-nav": id }, icon(ic), label, h("span", { class: "count hidden", id: "count-" + id }));
  const side = h("aside", { class: "side" },
    h("div", { class: "sbrand" }, h("img", { src: LOGO, alt: "" }), h("b", {}, "Clip Farmer"), h("span", { class: "v" }, "v" + (S.me.version || "2"))),
    h("button", { class: "btn primary newchat", onclick: () => newChat() }, icon("plus"), "New chat"),
    h("nav", { class: "nav" }, navItem("#/queue", "queue", "Clip Queue", "queue"), navItem("#/stats", "stats", "Stats", "stats"),
      navItem("#/learned", "brain", "What I've Learned", "learned"), navItem("#/settings", "gear", "Settings", "settings")),
    h("div", { class: "section-label" }, "Chats & jobs"),
    h("div", { class: "chatlist", id: "chatlist" }),
    h("div", { class: "meter", id: "meter", onclick: () => (location.hash = "#/credits") }),
    h("div", { class: "me" }, h("div", { class: "avatar" }, S.me.user[0].toUpperCase()),
      h("div", { class: "who" }, h("b", {}, S.me.user), h("span", {}, S.me.owner ? "Owner · admin" : "Profile")),
      h("button", { class: "btn ghost icon", title: "Light / dark", onclick: () => { setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"); renderMeter(); } }, icon("sun")),
      h("button", { class: "btn ghost icon", title: "Log out", onclick: logout }, icon("out"))));
  const top = h("div", { class: "topbar" }, h("button", { class: "btn ghost icon", onclick: () => $(".shell").classList.toggle("open") }, icon("menu")),
    h("img", { src: LOGO, style: "width:26px" }), h("b", { style: "font-family:CFBrand" }, "Clip Farmer"), h("div", { class: "grow" }),
    h("button", { class: "btn ghost icon", onclick: () => newChat() }, icon("plus")));
  const main = h("main", { class: "main" }, top, h("div", { class: "page", id: "page" }));
  const shell = h("div", { class: "shell" }, side, main);
  shell.addEventListener("click", (e) => { if (e.target.closest(".side a") || e.target === shell) shell.classList.remove("open"); });
  add(app, shell);
  renderMeter(); refreshSide();
  clearInterval(S.sideT); S.sideT = setInterval(refreshSide, 8000);
}
async function logout() { try { await api("POST", "/api/logout"); } catch (e) {} S.me = null; renderAuth(); }
function renderMeter() {
  const m = $("#meter"); if (!m || !S.me) return; const c = S.me.credits || {}; m.innerHTML = "";
  if (c.unlimited) {
    add(m, h("div", { class: "row" }, icon("coin"), h("b", { class: "grow" }, "Credits"), h("span", { class: "chip brand" }, "∞ Unlimited")),
      h("div", { class: "bar" }, h("i", { style: "width:100%" })), h("div", { class: "tiny faint" }, "Owner/admin: nothing is charged"));
  } else {
    const pct = Math.max(2, Math.min(100, Math.round(100 * (c.balance || 0) / (c.cap || 150))));
    add(m, h("div", { class: "row" }, icon("coin"), h("b", { class: "grow" }, "Credits"), h("b", {}, String(c.balance ?? "–"))),
      h("div", { class: "bar" }, h("i", { style: `width:${pct}%` })), h("div", { class: "tiny faint" }, `+${c.daily} ${c.refill_in || ""}`));
  }
}
async function refreshSide() {
  if (!S.me) return;
  try {
    const [me, ch, cl] = await Promise.all([api("GET", "/api/me"), api("GET", "/api/chats"), api("GET", "/api/clips?status=pending")]);
    S.me = me; S.chats = ch.chats; renderMeter();
    const cq = $("#count-queue"); if (cq) { const n = cl.clips.length; cq.textContent = n; cq.classList.toggle("hidden", !n); }
    renderChatList();
  } catch (e) {}
}
function renderChatList() {
  const el = $("#chatlist"); if (!el) return; el.innerHTML = "";
  const active = new Set((S.me.active_jobs || []).map((j) => j.chat_id));
  if (!S.chats.length) add(el, h("div", { class: "tiny faint", style: "padding:8px 10px" }, "No chats yet"));
  for (const c of S.chats.filter((x) => x.n > 0 || S.route === "chat/" + x.id)) {
    const on = S.route === "chat/" + c.id;
    add(el, h("a", { href: "#/chat/" + c.id, class: on ? "on" : "" }, active.has(c.id) ? h("span", { class: "dot" }) : icon("chat"), h("span", { class: "t" }, c.title || "Chat"),
      h("button", { class: "x", title: "Delete chat", onclick: async (e) => { e.preventDefault(); e.stopPropagation(); if (!confirm("Delete this chat? (Clips stay in your queue.)")) return; await api("DELETE", "/api/chats/" + c.id); if (on) location.hash = "#/new"; refreshSide(); } }, icon("x"))));
  }
  document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("on", S.route.startsWith(a.dataset.nav)));
}
async function newChat() { S.skipWelcome = true; location.hash = "#/new"; }
window.addEventListener("hashchange", route);
function route() {
  if (!S.me) return;
  stopPolls(); closeModal();
  const r = location.hash.replace(/^#\/?/, "") || "new"; S.route = r; renderChatList();
  const page = $("#page"); page.innerHTML = ""; page.scrollTop = 0;
  if (r === "new" && S.me.welcome_chat && !S.skipWelcome) {
    S.skipWelcome = true;
    location.hash = "#/chat/" + S.me.welcome_chat;
    return;
  }
  if (r === "new") return viewChat(null);
  if (r.startsWith("chat/")) return viewChat(r.slice(5));
  if (r === "queue" || r.startsWith("queue")) return viewQueue();
  if (r === "stats") return viewStats();
  if (r === "learned") return viewLearned();
  if (r === "settings") return viewSettings();
  if (r === "credits") return viewCredits();
  viewChat(null);
}

/* ---------- chat ---------- */
const SUGGEST = [["🎬", "Make 3 clips from a YouTube link", "Make 3 hype clips from "], ["🔥", "Make clips of IShowSpeed", "Make 3 clips of IShowSpeed"],
  ["📈", "What's trending for Fortnite?", "What's trending for Fortnite?"], ["🎙️", "Clip a podcast (2 speakers)", "Make 2 storytime clips from this podcast: "],
  ["🧠", "Who is Kai Cenat?", "Who is Kai Cenat?"], ["📚", "Study now", "Study now"]];
async function viewChat(cid) {
  const page = $("#page");
  const wrap = h("div", { class: "chat" });
  const msgs = h("div", { class: "msgs", id: "msgs" }, h("div", { class: "msgs-inner", id: "msgs-inner" }));
  const composer = buildComposer(cid);
  wrap.append(msgs, composer);
  page.append(wrap);
  if (!cid) {
    msgs.replaceWith(h("div", { class: "empty" }, h("img", { class: "logo", src: LOGO, alt: "" }),
      h("h1", {}, "What are we ", h("span", {}, "clipping"), " today?"),
      h("p", {}, "Paste a YouTube or Twitch link, drop a video, or name a streamer. I'll find the best moments, edit them into Shorts and put them in your queue. You approve every upload."),
      h("div", { class: "chips" }, SUGGEST.map(([e, label, fill]) => h("button", { onclick: () => { const ta = $("#composer-ta"); ta.value = fill; ta.focus(); ta.dispatchEvent(new Event("input")); if (!fill.endsWith(" ")) sendMsg(null); } }, h("span", { class: "e" }, e), label)))));
    $("#composer-ta").focus();
    return;
  }
  S.lastChatJson = ""; S.typed = {};
  await loadChat(cid, true);
  $("#composer-ta").focus();
}
function buildComposer(cid) {
  const ta = h("textarea", { id: "composer-ta", rows: 1, placeholder: "Paste a link, drop a video, or ask anything…" });
  const att = h("div", { class: "att", id: "att" });
  const file = h("input", { type: "file", accept: "video/*,.mkv,.mov,.mp4,.webm", class: "hidden", multiple: true });
  const send = h("button", { class: "send", id: "send-btn", title: "Send (Enter)", html: ICON.send, disabled: true });
  const box = h("div", { class: "composer" }, att, ta, h("div", { class: "bar" },
    h("button", { class: "btn ghost icon", title: "Attach a video", onclick: () => file.click() }, icon("clip")),
    h("span", { class: "tiny faint" }, "Drop a video here · Shift+Enter for a new line"), h("div", { class: "grow" }), send));
  const upd = () => { ta.style.height = "auto"; ta.style.height = Math.min(200, ta.scrollHeight) + "px"; send.disabled = S.pendingSend || (!ta.value.trim() && !S.uploads.length) || S.uploads.some((u) => u.busy); };
  ta.addEventListener("input", upd);
  ta.addEventListener("focus", () => box.classList.add("focus")); ta.addEventListener("blur", () => box.classList.remove("focus"));
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); if (!send.disabled) sendMsg(cid); } });
  send.onclick = () => sendMsg(cid);
  file.onchange = () => { [...file.files].forEach(uploadFile); file.value = ""; };
  ["dragenter", "dragover"].forEach((ev) => box.addEventListener(ev, (e) => { e.preventDefault(); box.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((ev) => box.addEventListener(ev, (e) => { e.preventDefault(); box.classList.remove("drag"); }));
  box.addEventListener("drop", (e) => { [...e.dataTransfer.files].forEach(uploadFile); const t = e.dataTransfer.getData("text"); if (t && /^https?:/.test(t)) { ta.value += (ta.value ? " " : "") + t; upd(); } });
  S.uploads = []; renderAtt();
  return h("div", { class: "composer-wrap" }, box, h("div", { class: "hint" }, "Clip Farmer can make mistakes: check clips before you approve them."), file);
}
function renderAtt() {
  const att = $("#att"); if (!att) return; att.innerHTML = "";
  for (const u of S.uploads) add(att, h("span", { class: "chip" }, u.busy ? h("span", { class: "spin" }) : "🎞️", `${u.name}${u.mb ? " · " + u.mb + " MB" : ""}`,
    h("button", { onclick: () => { S.uploads = S.uploads.filter((x) => x !== u); renderAtt(); $("#composer-ta").dispatchEvent(new Event("input")); } }, "✕")));
  $("#composer-ta")?.dispatchEvent(new Event("input"));
}
async function uploadFile(f) {
  if (!/\.(mp4|mov|mkv|webm|m4v|avi)$/i.test(f.name)) return toast("That isn't a video file.", true);
  const u = { name: f.name, busy: true }; S.uploads.push(u); renderAtt();
  const fd = new FormData(); fd.append("file", f);
  try { const r = await api("POST", "/api/upload", fd); u.name = r.name; u.mb = r.mb; u.busy = false; }
  catch (e) { toast(e.message, true); S.uploads = S.uploads.filter((x) => x !== u); }
  renderAtt();
}
async function sendMsg(cid) {
  const ta = $("#composer-ta"); const text = ta.value.trim(); const files = S.uploads.filter((u) => !u.busy).map((u) => u.name);
  if (!text && !files.length) return;
  finishAllTyping(); S.lastSendAt = Date.now();
  S.pendingSend = true; $("#send-btn").disabled = true;
  try {
    if (!cid) { const r = await api("POST", "/api/chats"); cid = r.id; }
    await api("POST", `/api/chats/${cid}/message`, { text, files });
    ta.value = ""; S.uploads = []; renderAtt();
    S.pendingSend = false;
    if (S.route !== "chat/" + cid) { history.replaceState(null, "", "#/chat/" + cid); S.route = "chat/" + cid; route(); } else loadChat(cid, true);
    refreshSide();
  } catch (e) { toast(e.message, true); S.pendingSend = false; $("#composer-ta").dispatchEvent(new Event("input")); }
}
async function loadChat(cid, scroll) {
  let r; try { r = await api("GET", "/api/chats/" + cid); } catch (e) { $("#page").innerHTML = ""; $("#page").append(h("div", { class: "empty-state" }, h("div", { class: "big" }, "🤔"), "That chat is gone.")); return; }
  if (S.route !== "chat/" + cid) return;
  const js = JSON.stringify(r);
  const inner = $("#msgs-inner"); const box = $("#msgs");
  const live = Object.values(r.jobs || {}).some((j) => ["queued", "running"].includes(j.state)) || r.chat.messages.some((m) => m.streaming);
  if (js !== S.lastChatJson) {
    S.lastChatJson = js;
    const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 140;
    renderMessages(inner, r.chat, r.jobs || {});
    if (scroll || nearBottom) requestAnimationFrame(() => (box.scrollTop = box.scrollHeight));
  }
  S.polls.chat = setTimeout(() => loadChat(cid), live ? 1200 : 4000);
}
const MSG_CACHE = new Map();
function renderMessages(inner, chat, jobs) {
  const keep = new Set();
  let prev = null;
  for (const m of chat.messages) {
    if (m.role === "assistant" && !m.text && !(m.cards || []).length && !m.streaming) continue;
    const key = m.id + ":" + JSON.stringify([m.text, m.cards, m.streaming, m.error]) + ":" + JSON.stringify((m.cards || []).filter((c) => c.type === "progress" || c.job).map((c) => jobs[c.job]));
    keep.add(m.id);
    let el = MSG_CACHE.get(m.id);
    if (!el || el.dataset.key !== key) {
      const nel = renderMsg(m, chat, jobs); nel.dataset.key = key; nel.dataset.id = m.id;
      if (el && el.parentNode === inner) el.replaceWith(nel); else if (prev && prev.nextSibling) inner.insertBefore(nel, prev.nextSibling); else if (prev) add(inner, nel); else inner.prepend(nel);
      el = nel; MSG_CACHE.set(m.id, el);
    } else if (el.parentNode !== inner) add(inner, el);
    prev = el;
  }
  [...inner.children].forEach((c) => { if (!keep.has(c.dataset.id)) c.remove(); });
}
function renderMsg(m, chat, jobs) {
  if (m.role === "user") return h("div", { class: "msg user" }, h("div", {},
    (m.files || []).length ? h("div", { class: "files" }, m.files.map((f) => h("span", { class: "chip" }, "🎞️ " + f))) : null,
    m.text ? h("div", { class: "bubble" }, m.text) : null));
  const body = h("div", { class: "body" });
  const av = h("div", { class: "av" + (m.streaming && !m.text ? " thinking" : "") }, h("img", { src: LOGO, alt: "" }));
  if (m.streaming && !m.text) {
    const j = jobs[m.job]; const st = j && (j.steps || []).find((s) => s.state === "active");
    add(body, h("div", { class: "row" }, h("div", { class: "typing" }, h("i"), h("i"), h("i")), st && st.label !== "Thinking" ? h("span", { class: "small muted" }, st.label + (st.detail ? " · " + st.detail : "")) : null));
  }
  if (m.text) {
    const t = h("div", { class: "text" + (m.error ? " err" : "") });
    const already = S.typed[m.id];
    if (already === undefined && Date.now() - new Date(m.at).getTime() < 15000) humanReply(t, m.text, av); else t.innerHTML = mdLite(m.text);
    S.typed[m.id] = true; add(body, t);
  }
  (m.cards || []).forEach((c, i) => { const el = renderCard(c, { chat, msg: m, index: i, jobs }); if (el) add(body, el); });
  return h("div", { class: "msg bot" }, av, body);
}
/* Chat feel: think first, then type like a person. Tune everything here. */
const CHAT_FEEL = {
  minThinkMs: 800,        // shortest "thinking" time, even when the answer is already ready
  maxThinkMs: 2000,       // random extra up to this for short replies
  thinkPerCharMs: 3,      // longer replies think a little longer
  thinkCapMs: 3200,       // never think longer than this
  minCharsPerSec: 30,     // typing speed range, picked at random per reply
  maxCharsPerSec: 60,
  typeCapMs: 7000,        // long replies speed up so typing never takes longer than this
  pauseMs: { ",": 90, ";": 120, ":": 120, ".": 220, "!": 220, "?": 220, "\n": 260 },
};
const TYPERS = new Set();
function reducedMotion() { return !!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches); }
function finishAllTyping() { [...TYPERS].forEach((f) => f()); }
function thinkTime(len) {
  const base = CHAT_FEEL.minThinkMs + Math.random() * Math.max(0, CHAT_FEEL.maxThinkMs - CHAT_FEEL.minThinkMs);
  return Math.min(CHAT_FEEL.thinkCapMs, base + len * CHAT_FEEL.thinkPerCharMs);
}
function humanReply(el, text, av) {
  if (reducedMotion()) { el.innerHTML = mdLite(text); return; }
  const wait = thinkTime(text.length) - (Date.now() - (S.lastSendAt || 0));
  if (wait <= 0) { typewrite(el, text); return; }
  let cancelled = false;
  if (av) av.classList.add("thinking");
  el.append(h("div", { class: "typing" }, h("i"), h("i"), h("i")));
  const jump = () => { if (cancelled) return; cancelled = true; TYPERS.delete(jump); clearTimeout(timer); if (av) av.classList.remove("thinking"); el.innerHTML = mdLite(text); };
  TYPERS.add(jump);
  const timer = setTimeout(() => { if (cancelled) return; cancelled = true; TYPERS.delete(jump); if (av) av.classList.remove("thinking"); typewrite(el, text); }, wait);
}
function typewrite(el, text) {
  if (reducedMotion() || !text) { el.innerHTML = mdLite(text); return; }
  const cps = CHAT_FEEL.minCharsPerSec + Math.random() * (CHAT_FEEL.maxCharsPerSec - CHAT_FEEL.minCharsPerSec);
  let pauses = 0; for (const ch of text) pauses += CHAT_FEEL.pauseMs[ch] || 0;
  const planned = text.length / cps * 1000 + pauses;
  const speed = planned > CHAT_FEEL.typeCapMs ? planned / CHAT_FEEL.typeCapMs : 1;
  let i = 0, done = false, timer = null;
  const finish = () => { if (done) return; done = true; clearTimeout(timer); TYPERS.delete(finish); el.removeEventListener("click", finish); el.classList.remove("caret"); el.innerHTML = mdLite(text); };
  TYPERS.add(finish); el.addEventListener("click", finish); el.classList.add("caret"); el.style.cursor = "pointer";
  const step = () => {
    if (done) return;
    let next = Math.min(text.length, i + Math.max(1, Math.round(cps * speed * 0.033)));
    let wait = 33;
    for (let k = i; k < next; k++) { const p = CHAT_FEEL.pauseMs[text[k]]; if (p) { next = k + 1; wait += p / speed; break; } }
    i = next; el.innerHTML = mdLite(text.slice(0, i));
    const box = $("#msgs"); if (box && box.scrollHeight - box.scrollTop - box.clientHeight < 200) box.scrollTop = box.scrollHeight;
    if (i >= text.length) { finish(); el.style.cursor = ""; return; }
    timer = setTimeout(step, wait);
  };
  step();
}

/* ---------- inline cards ---------- */
function renderCard(c, ctx) {
  switch (c.type) {
    case "clip": return clipCard(c.stem, ctx);
    case "confirm": return confirmCard(c, ctx);
    case "question": return questionCard(c, ctx);
    case "progress": return progressCard(ctx.jobs[c.job], c.job);
    case "chips": return h("div", { class: "chips", style: "justify-content:flex-start" }, (c.items || []).map((t) => h("button", { onclick: () => { $("#composer-ta").value = t; sendMsg(ctx.chat.id); } }, t)));
    case "nav": return h("div", {}, h("a", { class: "btn sm", href: "#/" + c.to }, c.label + " →"));
    case "streamer": return streamerCard(c.data);
    case "trend": return trendCard(c.data);
  }
  return null;
}
function progressCard(j, jid) {
  if (!j) return h("div", { class: "icard" }, h("div", { class: "hd" }, h("span", { class: "spin" }), "Starting…"));
  const steps = j.steps || []; const done = steps.filter((s) => ["done", "skipped"].includes(s.state)).length;
  const live = ["queued", "running"].includes(j.state);
  const title = { clip: "Making your clips", upload: "Uploading", study: "Study session", stats: "Reading stats", trend: "Trend check", kb: "Knowledge refresh" }[j.kind] || "Working";
  const card = h("div", { class: "icard" }, h("div", { class: "hd" }, live ? h("span", { class: "spin" }) : j.state === "done" ? h("span", { style: "color:var(--ok)", html: ICON.check }) : h("span", { style: "color:var(--bad)", html: ICON.x }),
    h("span", { class: "grow" }, title + (j.state === "done" ? ": done" : j.state === "error" ? ": stopped" : j.state === "cancelled" ? ": cancelled" : "…")),
    live ? h("button", { class: "btn ghost sm", onclick: async () => { await api("POST", `/api/jobs/${jid}/cancel`); toast("Stopping…"); } }, "Stop") : null),
    h("div", { class: "progress-line" }, h("i", { style: `width:${steps.length ? Math.round(100 * (done + (live ? 0.5 : 0)) / steps.length) : 5}%` })),
    h("div", { class: "steps" }, steps.map((s) => h("div", { class: "step " + s.state }, h("span", { class: "ic" }, s.state === "active" ? h("span", { class: "spin" }) : s.state === "done" ? h("span", { html: ICON.check }) : s.state === "error" ? h("span", { html: ICON.x }) : h("span", { class: "pending-dot" })),
      h("span", {}, s.label), s.detail ? h("span", { class: "detail", title: s.detail }, s.detail) : null))));
  if (j.state === "error" && j.error) add(card, h("div", { class: "bd", style: "padding-top:0" }, h("div", { class: "warnbox" }, j.error)));
  if (j.credits && j.credits.used != null) add(card, h("div", { class: "ft tiny muted" }, `Credits used: ${j.credits.used}${j.credits.refunded ? ` (refunded ${j.credits.refunded})` : ""}`));
  return card;
}
function layoutLine(si) {
  const sl = si && si.stream_layout;
  if (!sl || !sl.verdict) return h("span", { class: "muted" }, "Layout: decided from the picture when the video is analysed");
  const name = sl.verdict === "gaming" ? "gaming split" : "single screen";
  return h("span", {}, h("b", {}, "Layout: " + name), h("span", { class: "tiny faint" }, " · " + (sl.short || "") + (sl.preview ? "" : " (from the category; confirmed on render)")));
}
const KIND_LABEL = { twitch_clip: "Twitch clip", twitch_vod: "Twitch past broadcast", youtube_stream: "YouTube stream upload", youtube_video: "YouTube video" };
function confirmCard(c, ctx) {
  const pending = c.state === "pending";
  const card = h("div", { class: "icard confirm" });
  if (c.action === "clip_job") {
    const si = c.source_info || {}; const sp = c.spec || {};
    const sel = (name, opts, val, labels) => h("select", { disabled: !pending, "data-k": name }, opts.map((o) => h("option", { value: o, selected: String(o) === String(val) }, labels ? labels[o] || o : String(o))));
    const ct = sel("ctype", c.options.ctype, sp.ctype, CTYPE_LABEL), sty = sel("style", c.options.style, sp.style, STYLE_LABEL), cnt = sel("count", c.options.count, sp.count);
    const costEl = h("b", {}, "~" + c.estimate);
    const warn = h("div", { class: "warnbox hidden" });
    const startBtn = h("button", { class: "btn primary" }, "Start editing");
    const recalc = () => {
      const per = c.cost_per_clip ?? 10, base = c.cost_base ?? Math.max(0, c.estimate - per * sp.count);
      const est = base + per * Number(cnt.value); costEl.textContent = "~" + est;
      const short = pending && !c.unlimited && c.balance != null && est > c.balance;
      warn.classList.toggle("hidden", !short); startBtn.disabled = short;
      if (short) { const fit = Math.floor((c.balance - base) / per);
        warn.textContent = `Not enough credits: this needs ~${est}, you have ${c.balance}. ` + (fit >= 1 ? `You can afford ${fit} clip${fit > 1 ? "s" : ""}: pick a smaller number.` : "Your free refill comes at midnight. Reviewing and editing clips in your queue is free."); }
    };
    cnt.onchange = recalc;
    add(card, h("div", { class: "hd" }, "🎬", h("span", { class: "grow" }, "Make clips"), h("span", { class: "chip " + (pending ? "warn" : c.state === "confirmed" ? "ok" : "") }, pending ? "Waiting for you" : c.state)),
      h("div", { class: "bd col" }, h("div", { class: "row" }, si.thumbnail ? h("img", { src: si.thumbnail, style: "width:120px;border-radius:10px;aspect-ratio:16/9;object-fit:cover" }) : null,
        h("div", { class: "grow" }, si.channel ? h("div", { class: "tiny faint" }, "Picked stream / clip") : null, h("b", {}, si.title || "Your video"),
          h("div", { class: "small muted" }, [si.streamer && si.channel ? si.streamer + " → " + si.channel : (si.channel || si.uploader),
            KIND_LABEL[si.kind] || null, si.minutes ? si.minutes + " min" : null, si.views ? Number(si.views).toLocaleString() + " views" : null].filter(Boolean).join(" · ")))),
        h("div", { class: "small" }, layoutLine(si)),
        h("div", { class: "opts" }, h("label", { class: "field" }, "Content type", ct), h("label", { class: "field" }, "Style", sty), h("label", { class: "field" }, "Clips", cnt)),
        h("div", { class: "cost" }, c.unlimited ? h("span", {}, "Owner: ", h("b", {}, "free"), " (would be ~" + c.estimate + " credits)") : h("span", {}, "This will use ", costEl, " credits · you have ", h("b", { style: "font-size:15px" }, String(c.balance)))), warn));
    startBtn.onclick = async (e) => {
      startBtn.disabled = true;
      try { await api("POST", `/api/chats/${ctx.chat.id}/card`, { msg: ctx.msg.id, index: ctx.index, action: "confirm", options: { ctype: ct.value, style: sty.value, count: cnt.value } }); S.lastChatJson = ""; refreshSide(); }
      catch (ex) { warn.textContent = ex.message; warn.classList.remove("hidden"); startBtn.disabled = false; } };
    recalc();
    if (pending) add(card, h("div", { class: "ft" }, startBtn,
      h("button", { class: "btn ghost", onclick: async () => { await api("POST", `/api/chats/${ctx.chat.id}/card`, { msg: ctx.msg.id, index: ctx.index, action: "cancel" }); S.lastChatJson = ""; } }, "Not now"),
      h("span", { class: "tiny faint grow", style: "text-align:right" }, "Clips go to your queue: no uploads")));
  } else if (c.action === "study") {
    add(card, h("div", { class: "hd" }, "📚", h("span", { class: "grow" }, "Study session"), h("span", { class: "chip" }, pending ? "Free" : c.state)),
      h("div", { class: "bd small muted" }, "I'll watch ~5 popular public Shorts (low-res, no login), take notes on hooks, pacing, captions and memes, then delete the media. ", c.note || ""));
    if (pending) add(card, h("div", { class: "ft" }, h("button", { class: "btn primary", onclick: async (e) => { e.target.disabled = true; try { await api("POST", `/api/chats/${ctx.chat.id}/card`, { msg: ctx.msg.id, index: ctx.index, action: "confirm" }); S.lastChatJson = ""; } catch (ex) { toast(ex.message, true); e.target.disabled = false; } } }, "Study now"),
      h("button", { class: "btn ghost", onclick: async () => { await api("POST", `/api/chats/${ctx.chat.id}/card`, { msg: ctx.msg.id, index: ctx.index, action: "cancel" }); S.lastChatJson = ""; } }, "Later")));
  } else if (c.action === "pc_setup") {
    add(card, h("div", { class: "hd" }, "🖥", h("span", { class: "grow" }, "Set up this PC"), h("span", { class: "chip " + (pending ? "warn" : "") }, pending ? "Your choice" : c.state)),
      h("div", { class: "bd small muted" }, "Uses " + (c.estimate || 5) + " credits and whichever free AI answers. The daily allowance refills. Nothing is installed until you press Set up."));
    if (pending) add(card, h("div", { class: "ft" },
      h("button", { class: "btn primary", onclick: async (e) => { e.target.disabled = true; try { await api("POST", `/api/chats/${ctx.chat.id}/card`, { msg: ctx.msg.id, index: ctx.index, action: "confirm" }); S.lastChatJson = ""; } catch (ex) { toast(ex.message, true); e.target.disabled = false; } } }, "Set up this PC"),
      h("button", { class: "btn ghost", onclick: async () => { await api("POST", `/api/chats/${ctx.chat.id}/card`, { msg: ctx.msg.id, index: ctx.index, action: "cancel" }); S.lastChatJson = ""; } }, "Not now")));
  } else if (c.action === "delete_local") {
    const n = ((c.spec || {}).stems || []).length;
    const which = (c.spec || {}).kind === "uploaded" ? "already uploaded" : "sitting here unuploaded";
    add(card, h("div", { class: "hd" }, "🗑", h("span", { class: "grow" }, "Delete from this PC?"), h("span", { class: "chip " + (pending ? "warn" : "") }, pending ? "Your choice" : c.state)),
      h("div", { class: "bd small muted" }, n + " clip" + (n === 1 ? "" : "s") + " " + which + ". Nothing is deleted unless you press Delete."));
    if (pending) add(card, h("div", { class: "ft" },
      h("button", { class: "btn danger", onclick: async (e) => { e.target.disabled = true; try { await api("POST", `/api/chats/${ctx.chat.id}/card`, { msg: ctx.msg.id, index: ctx.index, action: "confirm" }); S.lastChatJson = ""; } catch (ex) { toast(ex.message, true); e.target.disabled = false; } } }, "Delete from this PC"),
      h("button", { class: "btn ghost", onclick: async () => { await api("POST", `/api/chats/${ctx.chat.id}/card`, { msg: ctx.msg.id, index: ctx.index, action: "cancel" }); S.lastChatJson = ""; } }, "Keep them")));
  }
  return card;
}
function questionCard(c, ctx) {
  return h("div", { class: "icard" }, h("div", { class: "hd" }, "❓", h("span", {}, c.question)), h("div", { class: "bd" }, h("div", { class: "q-opts" },
    (c.options || []).map((o) => h("button", { class: c.answered === o ? "on" : "", disabled: !!c.answered, onclick: async () => {
      try { await api("POST", `/api/chats/${ctx.chat.id}/card`, { msg: ctx.msg.id, index: ctx.index, answer: o }); S.lastChatJson = ""; } catch (e) { toast(e.message, true); } } }, o)))));
}
function streamerCard(d) {
  if (!d) return null;
  const pl = d.platforms || {};
  return h("div", { class: "icard" }, h("div", { class: "hd" }, "🎮", h("span", { class: "grow" }, d.name), d.region ? h("span", { class: "chip" }, d.region) : null, d.followers ? h("span", { class: "chip brand" }, fmtNum(d.followers) + " subs") : null),
    h("div", { class: "bd col small" }, (d.categories || []).length ? h("div", {}, h("span", { class: "muted" }, "Makes: "), d.categories.join(", ")) : null,
      (d.topics || []).length ? h("div", {}, h("span", { class: "muted" }, "Lately: "), d.topics.join(", ")) : null,
      d.layout ? h("div", {}, h("span", { class: "muted" }, "Facecam: "), String(d.layout.facecam)) : null,
      h("div", { class: "row wrap" }, ["youtube", "twitch", "kick"].filter((k) => pl[k]).map((k) => h("a", { class: "chip", href: pl[k], target: "_blank", rel: "noopener" }, k))),
      d.updated ? h("div", { class: "tiny faint" }, "Info from public pages, updated " + d.updated) : null));
}
function trendCard(d) {
  if (!d || !(d.examples || []).length) return null;
  return h("div", { class: "icard" }, h("div", { class: "hd" }, "📈", "What I looked at"), h("div", { class: "bd" }, h("table", { class: "t" }, h("tbody", {},
    d.examples.slice(0, 6).map((e) => h("tr", {}, h("td", {}, e.title), h("td", { class: "num muted" }, fmtNum(e.views) + " views")))))),
    (d.terms || []).length ? h("div", { class: "ft" }, h("span", { class: "tiny muted" }, "Boosting: "), d.terms.slice(0, 10).map((t) => h("span", { class: "chip" }, t))) : null);
}
const CLIP_CACHE = {};
function clipCard(stem, ctx) {
  const card = h("div", { class: "icard clip" }, h("div", { class: "vid" }, h("img", { src: `/media/thumb/${encodeURIComponent(stem)}`, alt: "" })), h("div", { class: "info" }, h("div", { class: "spin" })));
  (async () => {
    try { const r = await api("GET", "/api/clips/" + encodeURIComponent(stem)); CLIP_CACHE[stem] = r.clip; fillClipCard(card, r.clip, ctx); }
    catch (e) { card.querySelector(".info").textContent = "This clip was deleted."; }
  })();
  return card;
}
function fillClipCard(card, c, ctx) {
  const vid = card.querySelector(".vid"); vid.innerHTML = "";
  add(vid, h("video", { src: `/media/video/${encodeURIComponent(c.stem)}`, poster: `/media/thumb/${encodeURIComponent(c.stem)}`, controls: true, preload: "none", playsinline: true }), h("span", { class: "dur" }, fmtDur(c.duration)));
  const info = card.querySelector(".info"); info.innerHTML = "";
  const beats = (c.beats || []).map((b) => b.kind);
  add(info, h("div", { class: "row wrap" }, h("span", { class: "status " + c.status }, c.status), c.ctype ? h("span", { class: "chip" }, c.ctype) : null, c.layout ? h("span", { class: "chip" }, c.layout) : null,
    beats.length ? h("span", { class: "chip brand" }, "memes: " + beats.join(", ")) : null,
    c.lessons_applied ? h("span", { class: "chip ok", title: "Made using what I learned from your feedback: " + Object.keys(c.lessons_applied).join(", ") }, "🧠 learned") : null, c.size_mb ? h("span", { class: "chip" }, c.size_mb + " MB") : null),
    h("div", { class: "ttl" }, c.title), ratingBlock(c), h("div", { class: "desc" }, cleanDesc(c.description)), h("div", { class: "tags" }, (c.hashtags || []).map((t) => h("span", {}, "#" + t))),
    c.review && c.review.link ? h("a", { href: c.review.link, target: "_blank", rel: "noopener" }, c.review.link) : null,
    c.review && c.review.scheduled_at && c.status === "scheduled" ? h("div", { class: "small muted" }, "⏰ Scheduled for " + new Date(c.review.scheduled_at).toLocaleString()) : null,
    c.review && c.review.error && c.status === "failed" ? h("div", { class: "warnbox" }, c.review.error) : null,
    h("div", { class: "acts" }, clipActions(c, () => refreshClip(card, c.stem, ctx), ctx)));
}
async function refreshClip(card, stem, ctx) { try { const r = await api("GET", "/api/clips/" + encodeURIComponent(stem)); fillClipCard(card, r.clip, ctx); refreshSide(); } catch (e) { card.remove(); } }
function clipActions(c, after, ctx) {
  const out = [];
  if (["pending", "failed", "approved"].includes(c.status)) out.push(h("button", { class: "btn primary sm", onclick: () => approveModal(c, after, ctx) }, c.status === "approved" ? "⬆ Upload…" : "✓ Approve"));
  if (!["uploaded", "uploading"].includes(c.status)) out.push(h("button", { class: "btn sm", onclick: () => editModal(c, after) }, "✎ Edit"));
  if (["pending", "approved", "failed"].includes(c.status)) out.push(h("button", { class: "btn danger sm", onclick: () => rejectModal(c, after) }, "✕ Reject"));
  if (c.status === "scheduled") out.push(h("button", { class: "btn sm", onclick: async () => { await api("POST", `/api/clips/${encodeURIComponent(c.stem)}/unschedule`); toast("Unscheduled"); after(); } }, "Unschedule"));
  if (c.status === "rejected") out.push(h("button", { class: "btn sm", onclick: async () => { await api("POST", `/api/clips/${encodeURIComponent(c.stem)}/restore`); after(); } }, "↩ Restore"));
  return out;
}
function ratingBlock(c) {
  const wrap = h("div", { class: "rating", style: "margin:4px 0" });
  const NAMES = { editing: "editing", audio: "audio", captions: "captions", framing: "framing", pacing: "pacing", hook: "hook", entertainment: "fun", shorts_fit: "Shorts fit" };
  let open = false, tries = 0;
  const fmt = (keys, sub) => keys.filter((k) => sub[k] != null).map((k) => NAMES[k] + " " + sub[k]).join(" · ");
  const poll = () => { if (tries++ > 60) return; setTimeout(async () => { if (!wrap.isConnected) return; try { const r = await api("GET", "/api/clips/" + encodeURIComponent(c.stem)); render(r.clip.rating); } catch (e) { /* try again */ poll(); } }, 8000); };
  const rate = async (btn) => { btn.disabled = true; try { await api("POST", "/api/clips/" + encodeURIComponent(c.stem) + "/rate"); toast("Asking the AI models to rate it…"); render({ state: "running" }); } catch (e) { toast(e.message, true); btn.disabled = false; } };
  const render = (r) => {
    wrap.innerHTML = "";
    if (r && r.state === "running") { add(wrap, h("span", { class: "chip", title: "Every free AI model I can reach is judging this clip" }, "⭐ rating…")); poll(); return; }
    if (!r || r.state !== "done") {
      const b = h("button", { class: "chip", title: r && r.reason ? "Last try: " + r.reason : "Ask every free AI model to rate this clip from 1 to 10" }, r ? "⭐ Try rating again" : "⭐ Rate it");
      b.onclick = () => rate(b); add(wrap, b); return;
    }
    const sub = r.subscores || {}, voters = (r.models || []).filter((m) => !m.outlier);
    const det = h("div", { class: "col small" + (open ? "" : " hidden"), style: "gap:4px;margin-top:6px" });
    add(det, h("div", { class: "tiny muted" }, "Rated by " + r.n + " AI model" + (r.n === 1 ? "" : "s") + ": " + voters.map((m) => m.model).join(", ") + (r.frames ? " · some saw sample frames" : "")),
      fmt(["editing", "audio", "captions", "framing", "pacing"], sub) ? h("div", {}, h("span", { class: "muted" }, "Made well: "), fmt(["editing", "audio", "captions", "framing", "pacing"], sub)) : null,
      fmt(["hook", "entertainment", "shorts_fit"], sub) ? h("div", {}, h("span", { class: "muted" }, "Good for viewers: "), fmt(["hook", "entertainment", "shorts_fit"], sub)) : null,
      (r.suggestions || []).length ? h("div", { class: "muted" }, "Suggestions") : null,
      ...(r.suggestions || []).map((s) => h("div", {}, "• " + s.text + (s.votes > 1 ? " (" + s.votes + " models)" : ""))),
      r.score <= 4 ? h("div", { class: "warnbox" }, "Low score. It's only advice: nothing is changed or removed, you decide.") : null);
    const again = h("button", { class: "chip", style: "align-self:flex-start" }, "↻ Rate again"); again.onclick = () => rate(again); add(det, again);
    const chip = h("button", { class: "chip " + (r.score >= 8 ? "ok" : r.score <= 4 ? "warn" : "brand"), title: "AI rating (advisory). Click for details.", onclick: () => { open = !open; det.classList.toggle("hidden", !open); } }, "⭐ " + r.score + "/10");
    add(wrap, h("div", { class: "row wrap" }, chip, h("span", { class: "tiny faint" }, r.n + " AI model" + (r.n === 1 ? "" : "s"))), det);
  };
  render(c.rating);
  return wrap;
}
function approveModal(c, after, ctx) {
  openModal((close) => {
    let mode = "upload_now";
    const lim = S.lastLimits || {};
    const priv = h("select", {}, ["private", "unlisted", "public"].map((p) => h("option", { value: p, selected: p === (S.me.settings.privacy || "private") }, p[0].toUpperCase() + p.slice(1))));
    const dt = new Date(Date.now() + 3600e3); dt.setMinutes(0, 0, 0);
    const when = h("input", { type: "datetime-local", value: new Date(dt - dt.getTimezoneOffset() * 60e3).toISOString().slice(0, 16) });
    const whenRow = h("label", { class: "field hidden" }, "When", when);
    const tabs = h("div", { class: "tabs" });
    const go = h("button", { class: "btn primary" });
    const setMode = (m) => { mode = m; tabs.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.m === m)); whenRow.classList.toggle("hidden", m !== "schedule");
      go.textContent = { upload_now: "Upload now", schedule: "Schedule upload", approve: "Approve only" }[m]; };
    [["upload_now", "Upload now"], ["schedule", "Schedule"], ["approve", "Approve only"]].forEach(([m, l]) => add(tabs, h("button", { "data-m": m, onclick: () => setMode(m) }, l)));
    setMode("upload_now");
    const errBox = h("div", { class: "warnbox hidden" });
    go.onclick = async () => {
      go.disabled = true; errBox.classList.add("hidden");
      try {
        const r = await api("POST", `/api/clips/${encodeURIComponent(c.stem)}/approve`, { mode, privacy: priv.value, when: when.value, confirm: true, chat_id: ctx && ctx.chat ? ctx.chat.id : null });
        close(); toast(r.status === "uploading" ? "Uploading… you'll see the link when it's done" : r.status === "scheduled" ? "Scheduled ⏰" : "Approved ✓"); after(); refreshSide();
        if (r.job && ctx && ctx.chat) S.lastChatJson = "";
      } catch (e) { errBox.textContent = e.message; errBox.classList.remove("hidden"); go.disabled = false; }
    };
    const cost = S.me.credits.unlimited ? "free (owner)" : `${S.costs?.upload ?? 5} credits (only when it uploads)`;
    const chDd = h("dd", {}, "…"), upDd = h("dd", {}, "…");
    const noCh = h("div", { class: "warnbox hidden" }, "No YouTube channel is connected to this profile yet, so this clip can only be approved for later. A parent can connect one with  clipfarmer.bat --channel NAME --auth");
    const fill = (l) => {
      const ch = (l.channels || []).find((x) => x.default) || (l.channels || [])[0];
      chDd.textContent = ch ? ch.name : "none connected";
      upDd.textContent = `${l.uploads_today ?? 0} / ${l.daily_cap ?? 3}` + ((l.uploads_today ?? 0) >= (l.daily_cap ?? 3) ? "  (cap reached, schedule for tomorrow)" : "");
      if (!ch) { noCh.classList.remove("hidden"); tabs.querySelectorAll("button").forEach((b) => { if (b.dataset.m !== "approve") b.disabled = true; }); setMode("approve"); }
    };
    api("GET", "/api/clips?status=uploaded").then((r) => { S.lastLimits = r.limits; fill(r.limits || {}); }).catch(() => fill(lim));
    return h("div", {}, h("div", { class: "mh" }, h("h2", {}, "Approve & upload")), h("div", { class: "mb" },
      h("div", { class: "row", style: "align-items:flex-start" }, h("img", { src: `/media/thumb/${encodeURIComponent(c.stem)}`, style: "width:90px;border-radius:10px;aspect-ratio:9/16;object-fit:cover" }),
        h("div", { class: "grow col", style: "gap:4px" }, h("b", {}, c.title), h("span", { class: "small muted" }, `${fmtDur(c.duration)} · ${c.size_mb} MB · 1080×1920`))),
      tabs, h("div", { class: "opts" }, h("label", { class: "field" }, "Privacy", priv), whenRow),
      h("dl", { class: "kv small" }, h("dt", {}, "Channel"), chDd, h("dt", {}, "Uploads today"), upDd,
        h("dt", {}, "YouTube quota"), h("dd", {}, "1,600 of 10,000 units per upload"), h("dt", {}, "Cost"), h("dd", {}, cost)),
      noCh, h("div", { class: "small muted" }, "Only you can release a clip. Nothing uploads until you press the button below."), errBox),
      h("div", { class: "mf" }, h("button", { class: "btn ghost", onclick: close }, "Cancel"), go));
  });
}
function editModal(c, after) {
  openModal((close) => {
    const t = h("input", { type: "text", value: c.title, maxlength: 100 });
    const cnt = h("span", { class: "tiny faint" }, c.title.length + "/100");
    t.oninput = () => (cnt.textContent = t.value.length + "/100");
    const d = h("textarea", { rows: 5 }); d.value = c.description;
    const tags = h("input", { type: "text", value: (c.hashtags || []).map((x) => "#" + x).join(" ") });
    const cs = h("input", { type: "number", min: 0, step: 0.5, value: 0 }), ce = h("input", { type: "number", min: 0, step: 0.5, value: 0 });
    const vid = h("video", { src: `/media/video/${encodeURIComponent(c.stem)}`, controls: true, preload: "metadata" });
    const save = h("button", { class: "btn primary", onclick: async () => {
      save.disabled = true;
      try {
        await api("POST", `/api/clips/${encodeURIComponent(c.stem)}/edit`, { title: t.value, description: d.value, hashtags: tags.value });
        if (Number(cs.value) > 0 || Number(ce.value) > 0) { toast("Trimming…"); await api("POST", `/api/clips/${encodeURIComponent(c.stem)}/trim`, { cut_start: Number(cs.value), cut_end: Number(ce.value) }); }
        close(); toast("Saved ✓ (I'll learn from your edits)"); after();
      } catch (e) { toast(e.message, true); save.disabled = false; } } }, "Save");
    return h("div", {}, h("div", { class: "mh" }, h("h2", {}, "Edit clip")), h("div", { class: "mb" }, h("div", { class: "preview-grid" }, vid, h("div", { class: "col" },
      h("label", { class: "field" }, h("span", { class: "row" }, "Title", h("span", { class: "grow" }), cnt), t), h("label", { class: "field" }, "Description", d), h("label", { class: "field" }, "Hashtags", tags),
      h("div", { class: "opts" }, h("label", { class: "field" }, "Cut from start (s)", cs), h("label", { class: "field" }, "Cut from end (s)", ce)),
      h("div", { class: "tiny faint" }, "Hook: " + (c.hook || "none") + " · Made by " + (c.made_by || "clipper") + (c.meta_by ? " · title by " + c.meta_by : ""))))),
      h("div", { class: "mf" }, h("button", { class: "btn ghost", onclick: close }, "Cancel"), save));
  }, true);
}
function rejectModal(c, after) {
  openModal((close) => {
    const on = new Set();
    const rs = h("div", { class: "reasons" }, Object.entries(REASONS).map(([k, l]) => { const b = h("button", { onclick: () => { on.has(k) ? on.delete(k) : on.add(k); b.classList.toggle("on"); } }, l); return b; }));
    const note = h("input", { type: "text", placeholder: "Anything else? (optional)" });
    return h("div", {}, h("div", { class: "mh" }, h("h2", {}, "Why reject it?")), h("div", { class: "mb" }, h("div", { class: "small muted" }, "Quick reasons help me make better clips next time (I need the same reason at least twice before I change anything)."), rs, note),
      h("div", { class: "mf" }, h("button", { class: "btn ghost", onclick: close }, "Cancel"), h("button", { class: "btn danger", onclick: async () => {
        try { const r = await api("POST", `/api/clips/${encodeURIComponent(c.stem)}/reject`, { reasons: [...on], note: note.value }); close(); toast("Rejected. Noted for next time"); after(); refreshSide(); }
        catch (e) { toast(e.message, true); } } }, "Reject clip")));
  });
}

/* ---------- queue ---------- */
async function viewQueue() {
  const page = $("#page"); const inner = h("div", { class: "page-inner" }); page.append(inner);
  const sub = (location.hash.split("?")[1] || "").replace("s=", "") || "pending";
  const tabsDef = [["pending", "To review"], ["approved,scheduled,uploading", "Approved & scheduled"], ["uploaded", "Uploaded"], ["rejected,failed", "Rejected"], ["", "All"]];
  const grid = h("div", { class: "qgrid" });
  const tabs = h("div", { class: "tabs" });
  add(inner, h("div", { class: "page-head" }, h("div", { class: "grow" }, h("h1", {}, "Clip Queue"), h("p", {}, "Preview, edit and approve. Nothing uploads without your button press.")), h("div", { class: "row small muted", id: "q-lim" })), tabs, h("div", { style: "height:16px" }), grid);
  let cur = sub;
  const load = async () => {
    const r = await api("GET", "/api/clips" + (cur ? "?status=" + cur : ""));
    S.lastLimits = r.limits;
    $("#q-lim").textContent = `Uploads today ${r.limits.uploads_today ?? 0}/${r.limits.daily_cap ?? 3} · ${(r.limits.channels || []).length ? "channel: " + ((r.limits.channels.find((c) => c.default) || {}).name || "–") : "no channel set up"}`;
    tabs.innerHTML = "";
    tabsDef.forEach(([k, l]) => { const n = k ? k.split(",").reduce((a, s) => a + (r.counts[s] || 0), 0) : Object.values(r.counts).reduce((a, b) => a + b, 0);
      add(tabs, h("button", { class: cur === k ? "on" : "", onclick: () => { cur = k; load(); } }, l, h("span", { class: "n" }, String(n)))); });
    grid.innerHTML = "";
    if (!r.clips.length) add(grid, h("div", { class: "empty-state", style: "grid-column:1/-1" }, h("div", { class: "big" }, cur === "pending" ? "✨" : "📭"), cur === "pending" ? "All caught up! Paste a link in a new chat to make more clips." : "Nothing here yet."));
    for (const c of r.clips) add(grid, queueCard(c, load));
    if (r.clips.some((c) => c.status === "uploading")) S.polls.q = setTimeout(load, 3000);
  };
  load();
}
function queueCard(c, reload) {
  const full = { ...c, status: c.status };
  return h("div", { class: "qcard" }, h("div", { class: "thumb", onclick: () => previewModal(c, reload) }, h("img", { src: `/media/thumb/${encodeURIComponent(c.stem)}`, loading: "lazy", alt: "" }),
      h("div", { class: "play" }, h("span", { html: ICON.play })), h("span", { class: "dur", style: "position:absolute;right:6px;bottom:6px;background:rgba(0,0,0,.65);color:#fff;font-size:12px;padding:0 6px;border-radius:6px" }, fmtDur(c.duration))),
    h("div", { class: "meta" }, h("div", { class: "row wrap" }, h("span", { class: "status " + c.status }, c.status), c.made_by === "clipfarmer-v2" ? h("span", { class: "chip brand" }, "v2") : h("span", { class: "chip" }, "classic")),
      h("div", { class: "ttl" }, c.title || c.stem), h("div", { class: "tiny faint" }, [c.ctype, c.streamer, c.created ? timeAgo(c.created) : null].filter(Boolean).join(" · ")), ratingBlock(c),
      c.status === "scheduled" && c.scheduled_at ? h("div", { class: "tiny" }, "⏰ " + new Date(c.scheduled_at).toLocaleString()) : null,
      c.link ? h("a", { class: "tiny", href: c.link, target: "_blank", rel: "noopener" }, "View on YouTube ↗") : null,
      c.status === "failed" && c.error ? h("div", { class: "tiny", style: "color:var(--bad)" }, c.error.slice(0, 120)) : null,
      h("div", { class: "acts" }, clipActions(full, reload, null))));
}
function previewModal(c, reload) {
  openModal((close) => {
    const body = h("div", { class: "mb" }, h("div", { class: "spin" }));
    api("GET", "/api/clips/" + encodeURIComponent(c.stem)).then((r) => {
      const d = r.clip; body.innerHTML = "";
      const sr = d.self_review || {};
      add(body, h("div", { class: "preview-grid" }, h("video", { src: `/media/video/${encodeURIComponent(d.stem)}`, controls: true, autoplay: true, playsinline: true }),
        h("div", { class: "col" }, h("div", { class: "row wrap" }, h("span", { class: "status " + d.status }, d.status), d.ctype ? h("span", { class: "chip" }, d.ctype) : null, d.layout ? h("span", { class: "chip" }, d.layout) : null),
          h("h3", { style: "margin:0" }, d.title), h("div", { class: "small muted", style: "white-space:pre-wrap" }, d.description),
          h("div", { class: "tags row wrap" }, (d.hashtags || []).map((t) => h("span", { style: "color:var(--brand3)" }, "#" + t))),
          d.hook ? h("div", { class: "small" }, h("span", { class: "muted" }, "Hook: "), d.hook) : null, ratingBlock(d),
          (d.beats || []).length ? h("div", { class: "small" }, h("span", { class: "muted" }, "Meme beats: "), d.beats.map((b) => `${b.kind} @${Math.round(b.t)}s (${(b.edits || []).join("+")})`).join(", ")) : null,
          d.trend ? h("div", { class: "small" }, h("span", { class: "muted" }, "Trend: "), d.trend) : null,
          h("div", { class: sr.ok === false ? "warnbox" : "okbox" }, sr.ok === false ? "Self-review: " + (sr.issues || []).join("; ") : "Self-review passed · export check " + ((d.export_check || {}).ok === false ? "failed" : "passed")),
          d.moment && d.moment.link ? h("a", { class: "small", href: d.moment.link, target: "_blank", rel: "noopener" }, "Source ↗") : null,
          h("div", { class: "row wrap" }, clipActions(d, () => { close(); reload(); }, null)))));
    }).catch((e) => (body.textContent = e.message));
    return h("div", {}, h("div", { class: "mh" }, h("h2", {}, "Preview"), h("button", { class: "btn ghost icon", onclick: close }, icon("x"))), body);
  }, true);
}

/* ---------- stats ---------- */
async function viewStats() {
  const inner = h("div", { class: "page-inner" }); $("#page").append(inner);
  const btn = h("button", { class: "btn primary" }, "↻ Refresh");
  const body = h("div", { class: "col", style: "gap:16px" });
  add(inner, h("div", { class: "page-head" }, h("div", { class: "grow" }, h("h1", {}, "Channel Stats"), h("p", {}, "Views and likes, read-only. Clip Farmer uploads are tracked at 48 h and 7 days so I can learn what works.")), btn), body);
  const render = (s) => {
    body.innerHTML = "";
    if (!s || !s.ok) { add(body, h("div", { class: "card empty-state" }, h("div", { class: "big" }, "📊"), s && s.errors ? s.errors.join(" · ") : "No stats yet. Press Refresh.")); return; }
    const ch = s.channel || {};
    add(body, h("div", { class: "grid g4" },
      h("div", { class: "card stat" }, h("div", { class: "k" }, "Subscribers"), h("div", { class: "v grad" }, fmtNum(ch.subscribers))),
      h("div", { class: "card stat" }, h("div", { class: "k" }, "Total views"), h("div", { class: "v" }, fmtNum(ch.views))),
      h("div", { class: "card stat" }, h("div", { class: "k" }, "Videos"), h("div", { class: "v" }, fmtNum(ch.videos))),
      h("div", { class: "card stat" }, h("div", { class: "k" }, "Avg views / video"), h("div", { class: "v" }, fmtNum(s.avg_views)))),
      h("div", { class: "tiny faint" }, `${ch.title || ""} · source: ${ch.source} · updated ${new Date(s.at).toLocaleString()}`));
    const max = Math.max(1, ...(s.top || []).map((v) => v.views || 0));
    add(body, h("div", { class: "card" }, h("h3", {}, "Top videos"), (s.top || []).length ? h("table", { class: "t" }, h("thead", {}, h("tr", {}, h("th", {}, "Title"), h("th", {}, "Views"), h("th", { class: "num" }, "Likes"), h("th", { class: "num" }, "Comments"))),
      h("tbody", {}, s.top.map((v) => h("tr", {}, h("td", {}, h("a", { href: "https://www.youtube.com/shorts/" + v.id, target: "_blank", rel: "noopener" }, v.title || v.id)),
        h("td", {}, h("div", { class: "barcell" }, h("i", { style: `width:${Math.round(90 * (v.views || 0) / max)}px` }), fmtNum(v.views))), h("td", { class: "num" }, fmtNum(v.likes)), h("td", { class: "num" }, fmtNum(v.comments)))))) : h("div", { class: "muted" }, "No videos found.")));
    add(body, h("div", { class: "card" }, h("h3", {}, "Uploaded by Clip Farmer"), (s.clipfarmer_uploads || []).length ? h("table", { class: "t" }, h("thead", {}, h("tr", {}, h("th", {}, "Title"), h("th", {}, "Uploaded"), h("th", { class: "num" }, "Views"), h("th", { class: "num" }, "Likes"))),
      h("tbody", {}, s.clipfarmer_uploads.map((v) => h("tr", {}, h("td", {}, h("a", { href: v.link, target: "_blank", rel: "noopener" }, v.title)), h("td", { class: "muted" }, timeAgo(v.uploaded)), h("td", { class: "num" }, fmtNum(v.views)), h("td", { class: "num" }, fmtNum(v.likes)))))) : h("div", { class: "muted small" }, "Nothing uploaded through Clip Farmer yet.")));
  };
  const load = async () => { const r = await api("GET", "/api/stats"); render(r.stats); };
  btn.onclick = async () => { btn.disabled = true; btn.textContent = "Refreshing…"; const r = await api("POST", "/api/stats/refresh");
    const poll = async () => { const j = (await api("GET", "/api/jobs/" + r.job)).job; if (["queued", "running"].includes(j.state)) return (S.polls.st = setTimeout(poll, 1500)); btn.disabled = false; btn.textContent = "↻ Refresh"; if (j.state !== "done") toast(j.error || "Couldn't refresh", true); load(); };
    poll(); };
  load();
}

/* ---------- learned ---------- */
async function viewLearned() {
  const inner = h("div", { class: "page-inner" }); $("#page").append(inner);
  const r = await api("GET", "/api/lessons");
  const studyBtn = h("button", { class: "btn primary", onclick: async () => { try { await api("POST", "/api/study/now", { videos: 5 }); toast("Studying 5 Shorts in the background… 📚"); } catch (e) { toast(e.message, true); } } }, "📚 Study now");
  add(inner, h("div", { class: "page-head" }, h("div", { class: "grow" }, h("h1", {}, "What I've Learned"), h("p", {}, "Lessons from your reviews, edits and performance, plus what I picked up studying popular Shorts. A lesson needs 2+ signals before it changes anything, and fades if it isn't seen again.")), studyBtn,
    h("button", { class: "btn danger", onclick: async () => { if (!confirm("Forget everything I learned from your feedback? (Style guide and journal stay.)")) return; await api("POST", "/api/lessons/reset", { confirm: true }); toast("Reset done"); route(); } }, "Reset")));
  const sig = r.signals || {};
  add(inner, h("div", { class: "grid g4", style: "margin-bottom:16px" },
    [["Rejections", sig.reject || 0], ["Title edits", sig.edit_title || 0], ["Trims", sig.trim || 0], ["Approvals", sig.approve || 0]].map(([k, v]) => h("div", { class: "card stat" }, h("div", { class: "k" }, k), h("div", { class: "v" }, String(v))))));
  const list = h("div", { class: "col" });
  const ls = r.lessons || [];
  if (!ls.length) add(list, h("div", { class: "muted small" }, "No lessons yet. Reject or edit a couple of clips and I'll start learning."));
  for (const l of ls) {
    const pct = Math.round(100 * (l.confidence_now ?? l.confidence ?? 0));
    add(list, h("div", { class: "lesson" + (l.active ? "" : " off") }, h("div", { class: "txt" }, h("b", {}, l.text),
      h("span", { class: "tiny faint" }, `${l.scope === "builtin" ? "Built-in rule (every profile)" : l.scope === "shared" ? "Shared craft lesson" : l.scope === "study" ? "From study mode" : l.scope === "manual" ? "Added by you" : "From your feedback"} · ${l.scope === "builtin" ? "always on" : l.evidence + " signal" + (l.evidence === 1 ? "" : "s")} · ${l.active ? "active" : l.enabled === false ? "turned off" : "needs more evidence"}`),
      l.effect && Object.keys(l.effect).length ? h("div", { class: "tiny mono faint" }, "effect: " + JSON.stringify(l.effect)) : null),
      h("div", { class: "conf" }, pct + "% sure", h("div", { class: "bar" }, h("i", { style: `width:${pct}%` }))),
      l.scope !== "builtin" && (l.scope !== "shared" || r.owner) ? h("div", { class: "row" },
        l.scope !== "shared" ? h("label", { class: "switch", title: "On/off" }, h("input", { type: "checkbox", checked: l.enabled !== false, onchange: async (e) => { await api("POST", "/api/lessons/" + l.id, { enabled: e.target.checked }); route(); } }), h("span")) : null,
        l.scope !== "shared" ? h("button", { class: "btn ghost sm", onclick: async () => { const t = prompt("Edit lesson", l.text); if (t) { try { await api("POST", "/api/lessons/" + l.id, { text: t }); route(); } catch (e) { toast(e.message, true); } } } }, "✎") : null,
        h("button", { class: "btn ghost sm", title: "Delete", onclick: async () => { await api("DELETE", "/api/lessons/" + (l.scope === "shared" ? "shared:" + l.id : l.id)); route(); } }, icon("trash"))) : null));
  }
  const addIn = h("input", { type: "text", placeholder: "Teach me something, e.g. “Keep clips under 30 seconds”" });
  add(list, h("div", { class: "row" }, addIn, h("button", { class: "btn", onclick: async () => { if (!addIn.value.trim()) return; try { await api("POST", "/api/lessons", { text: addIn.value }); route(); } catch (e) { toast(e.message, true); } } }, "Add")));
  const tunedRows = Object.entries(r.tuned || {});
  const left = h("div", { class: "col", style: "gap:16px" }, h("div", { class: "card" }, h("h3", {}, "Lessons"), list),
    h("div", { class: "card" }, h("h3", {}, "How this changes my editing"), tunedRows.length ? h("dl", { class: "kv small" }, tunedRows.map(([k, v]) => [h("dt", {}, k), h("dd", { class: "mono" }, JSON.stringify(v))]).flat()) : h("div", { class: "small muted" }, "Defaults: nothing tuned yet."),
      h("div", { class: "tiny faint", style: "margin-top:8px" }, "Tuning stays within safe bounds and never touches the hard rules (approval before upload, no copyrighted music, no watermark removal).")));
  const journal = h("div", { class: "journal" }, (r.journal || []).slice(0, 25).map((j) => h("div", { class: "j" }, h("div", { class: "at" }, new Date(j.at).toLocaleString()), j.text)));
  if (!(r.journal || []).length) add(journal, h("div", { class: "muted small" }, "No study sessions yet. Press “Study now” or turn on Study mode in Settings."));
  const guide = h("div", { class: "md" });
  api("GET", "/api/style_guide").then((g) => { guide.innerHTML = g.text ? mdBlock(g.text) : "<p class='muted'>No style guide yet.</p>"; });
  const right = h("div", { class: "col", style: "gap:16px" }, h("div", { class: "card" }, h("h3", {}, "📓 Study journal"), journal),
    h("div", { class: "card" }, h("h3", {}, "Style guide (auto-learned)"), h("div", { style: "max-height:420px;overflow:auto" }, guide)));
  add(inner, h("div", { class: "grid g2" }, left, right));
}

/* ---------- credits ---------- */
async function viewCredits() {
  const inner = h("div", { class: "page-inner" }); $("#page").append(inner);
  const r = await api("GET", "/api/credits"); S.costs = r.costs;
  const st = r.status;
  add(inner, h("div", { class: "page-head" }, h("div", { class: "grow" }, h("h1", {}, "Credits & usage"), h("p", {}, "Credits refill every day. Reviewing, editing and approving clips is always free."))));
  add(inner, h("div", { class: "grid g3", style: "margin-bottom:16px" },
    h("div", { class: "card stat" }, h("div", { class: "k" }, "Balance"), h("div", { class: "v grad" }, st.unlimited ? "∞" : String(st.balance))),
    h("div", { class: "card stat" }, h("div", { class: "k" }, "Daily refill"), h("div", { class: "v" }, "+" + st.daily), h("div", { class: "tiny faint" }, st.unlimited ? "owner/admin" : `next ${st.refill_in} · max ${st.cap}`)),
    h("div", { class: "card stat" }, h("div", { class: "k" }, "Study mode"), h("div", { class: "v" }, "Free"), h("div", { class: "tiny faint" }, `up to ${r.study_free_daily} videos/day`))));
  add(inner, h("div", { class: "grid g2" },
    h("div", { class: "card" }, h("h3", {}, "What things cost"), h("table", { class: "t" }, h("tbody", {}, Object.entries(r.costs).map(([k, v]) => h("tr", {}, h("td", {}, { chat_message: "Chat message", analysis_per_min: "Video analysis (per minute)", render_clip: "Render a clip", upload: "Upload", style_study: "Style study", trend_check: "Trend check", edit: "Re-edit" }[k] || k), h("td", { class: "num" }, String(v)))))),
      h("div", { class: "tiny faint", style: "margin-top:10px" }, "Plans: " + (r.plans || []).map((p) => p.name + " (" + p.note + ")").join(", "))),
    h("div", { class: "card" }, h("h3", {}, "History"), (r.history || []).length ? h("table", { class: "t" }, h("tbody", {}, r.history.map((x) => h("tr", {}, h("td", { class: "muted small" }, new Date(x.at).toLocaleString()), h("td", {}, x.note || x.what),
      h("td", { class: "num", style: `color:${x.delta > 0 ? "var(--ok)" : x.delta < 0 ? "var(--bad)" : "var(--muted)"}` }, x.delta ? (x.delta > 0 ? "+" : "") + x.delta : x.would_cost ? `(${x.would_cost})` : "0"))))) : h("div", { class: "muted small" }, "No usage yet."))));
}

/* ---------- settings ---------- */
async function viewSettings() {
  const inner = h("div", { class: "page-inner" }); $("#page").append(inner);
  const r = await api("GET", "/api/settings"); const s = r.settings;
  const save = async (k, v) => { try { const x = await api("POST", "/api/settings", { [k]: v }); S.me.settings = x.settings; toast("Saved"); } catch (e) { toast(e.message, true); } };
  const sel = (k, opts, labels) => h("select", { onchange: (e) => save(k, e.target.value) }, opts.map((o) => h("option", { value: o, selected: String(s[k]) === String(o) }, labels ? labels[o] || o : String(o))));
  const sw = (k) => h("label", { class: "switch" }, h("input", { type: "checkbox", checked: !!s[k], onchange: (e) => save(k, e.target.checked) }), h("span"));
  const txt = (k, ph) => h("input", { type: "text", value: s[k] || "", placeholder: ph || "", onchange: (e) => save(k, e.target.value) });
  const num = (k, min, max) => h("input", { type: "number", min, max, value: s[k], onchange: (e) => save(k, e.target.value) });
  const row = (label, help, ctl) => h("div", { class: "setrow" }, h("div", { class: "lbl" }, h("b", {}, label), help ? h("span", {}, help) : null), ctl);
  add(inner, h("div", { class: "page-head" }, h("div", { class: "grow" }, h("h1", {}, "Settings"), h("p", {}, "Defaults for new clips, channels, AI and study mode."))));
  const left = h("div", { class: "col", style: "gap:16px" });
  add(left, h("div", { class: "card" }, h("h3", {}, "Clip defaults"),
    row("Content type", "Auto-detect, or force one", sel("content_type", Object.keys(CTYPE_LABEL), CTYPE_LABEL)),
    row("Clips per job", null, sel("clips_per_job", [1, 2, 3, 4, 5, 6, 8, 10])),
    row("Caption style", "Animated word-by-word", sel("caption_style", ["bold_pop", "beast", "comic", "clean", "neon"])),
    row("Meme level", "0 = none … 3 = chaos", sel("meme_level", [0, 1, 2, 3], { 0: "0 · none", 1: "1 · light", 2: "2 · normal", 3: "3 · chaos" })),
    row("Hook on screen", "Big text in the first 2 seconds", sw("hook")),
    row("Censor swears", null, sel("censor", ["beep", "mute", "off"])),
    row("Layout", null, sel("layout", ["auto", "split", "pip", "speaker", "face_crop", "fill", "fill_zoom"])),
    row("Default privacy", null, sel("privacy", ["private", "unlisted", "public"])),
    row("Trend check before clipping", "Looks at what's popular to boost matching moments (1 credit)", sw("trend_check")),
    row("AI self-rating", "Every free AI model I can reach scores each new clip 1-10 and suggests fixes (background, advice only)", sw("self_rate")),
    row("Speech model", "Bigger = more accurate, slower (CPU)", sel("whisper_model", ["tiny", "base", "small", "medium"]))));
  add(left, h("div", { class: "card" }, h("h3", {}, "Branding"),
    row("Watermark", "Your own channel name on clips", sw("watermark_on")), row("Watermark text", null, txt("watermark_text", "@YourChannel")),
    row("End card", "A short ‘follow for more’ card", sw("end_card_on")), row("End card text", null, txt("end_card_text", "FOLLOW FOR MORE"))));
  const right = h("div", { class: "col", style: "gap:16px" });
  add(right, h("div", { class: "card" }, h("h3", {}, "YouTube channels"), (r.channels || []).length ? h("table", { class: "t" }, h("tbody", {}, r.channels.map((c) => h("tr", {}, h("td", {}, h("b", {}, c.name), c.default ? h("span", { class: "chip", style: "margin-left:6px" }, "default") : null),
      h("td", {}, c.signed_in ? h("span", { class: "chip ok" }, "signed in") : h("span", { class: "chip warn" }, "not signed in")), h("td", { class: "num muted small" }, `cap ${c.daily_cap}/day`))))) : h("div", { class: "small muted" }, "No channel yet."),
    h("div", { class: "tiny faint", style: "margin-top:8px" }, "A parent adds/signs in channels with: ", h("code", {}, "clipfarmer.bat --channel NAME --auth"), " (browser opens, you approve). Clip Farmer never asks for your Google password."),
    row("Channel URL for public stats", null, txt("channel_url", "https://www.youtube.com/@yourchannel"))));
  add(right, h("div", { class: "card" }, h("h3", {}, "AI providers (free)"), h("table", { class: "t" }, h("tbody", {}, (r.providers || []).map((p) => h("tr", {}, h("td", {}, p.label || p.name), h("td", {}, p.ok ? h("span", { class: "chip ok" }, "ready") : h("span", { class: "chip" }, "off")), h("td", { class: "small muted" }, p.ok ? "" : p.why))))),
    row("Preferred provider", null, sel("provider", ["auto", ...(r.providers || []).map((p) => p.name)])),
    h("div", { class: "tiny faint" }, "Keys live in your own .env file and are never shown here.")));
  add(right, h("div", { class: "card" }, h("h3", {}, "📚 Study mode"),
    row("Study in the background", "Watches popular public Shorts when the PC is idle, learns, deletes the media", sw("study_mode")),
    row("Only when the PC is idle", null, sw("study_idle_only")), row("Daily cap (videos)", null, num("study_daily_cap", 0, 300)),
    h("div", { class: "row", style: "margin-top:10px" }, h("button", { class: "btn", onclick: async () => { try { await api("POST", "/api/study/now", { videos: 5 }); toast("Studying 5 Shorts… 📚"); } catch (e) { toast(e.message, true); } } }, "Study now"),
      h("span", { class: "tiny faint" }, `Knows ${r.kb?.streamers ?? "?"} streamers`))));
  add(right, h("div", { class: "card" }, h("h3", {}, "Privacy"), r.owner ? row("Share craft lessons", "Generic editing lessons (no personal data) help every profile on this PC", sw("share_lessons")) : h("div", { class: "small muted" }, "Shared craft lessons are managed by the owner."),
    row("Theme", null, h("div", { class: "tabs" }, ["dark", "light"].map((t) => h("button", { class: document.documentElement.dataset.theme === t ? "on" : "", onclick: (e) => { setTheme(t); save("theme", t); e.target.parentNode.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.target)); } }, t === "dark" ? "🌙 Dark" : "☀️ Light"))))));
  if (r.owner && r.admin) {
    const a = r.admin;
    const daily = h("input", { type: "number", value: a.daily_refill, min: 0, max: 10000 }), cap = h("input", { type: "number", value: a.cap, min: 0, max: 100000 });
    const costIns = Object.entries(a.costs).map(([k, v]) => [k, h("input", { type: "number", value: v, min: 0, max: 1000, style: "width:90px" })]);
    const grantUser = h("select", {}, (r.users || []).filter((u) => u.name !== S.me.user).map((u) => h("option", { value: u.name }, `${u.name} (${u.credits.unlimited ? "∞" : u.credits.balance})`)));
    const grantAmt = h("input", { type: "number", value: 50, style: "width:100px" });
    add(right, h("div", { class: "card" }, h("h3", {}, "🛡️ Admin (owner only)"),
      row("Daily refill", null, daily), row("Max balance (no rollover above)", null, cap),
      h("div", { class: "grid g2", style: "gap:8px;margin:10px 0" }, costIns.map(([k, el]) => h("label", { class: "field" }, k, el))),
      h("button", { class: "btn", onclick: async () => { try { await api("POST", "/api/admin", { daily_refill: Number(daily.value), cap: Number(cap.value), costs: Object.fromEntries(costIns.map(([k, el]) => [k, Number(el.value)])) }); toast("Admin settings saved"); } catch (e) { toast(e.message, true); } } }, "Save admin settings"),
      h("div", { class: "setrow" }, h("div", { class: "lbl" }, h("b", {}, "Grant credits")), grantUser, grantAmt, h("button", { class: "btn primary sm", onclick: async () => { try { const x = await api("POST", "/api/admin/grant", { user: grantUser.value, amount: Number(grantAmt.value) }); toast(`Granted. New balance ${x.balance}`); route(); } catch (e) { toast(e.message, true); } } }, "Grant")),
      h("div", { class: "row" }, h("button", { class: "btn sm", onclick: async () => { await api("POST", "/api/kb/refresh", { limit: 40 }); toast("Refreshing streamer knowledge in the background"); } }, "Refresh streamer knowledge")),
      h("div", { class: "tiny faint" }, "Server-backed credits: " + (a.server_mode ? "on" : "off (local)") + " · Payments: none (plans are a placeholder).")));
  }
  add(inner, h("div", { class: "grid g2" }, left, right));
}

boot();

// card preview: drop hashtag-only and credit lines (shown separately as chips)
function cleanDesc(s) {
  return (s || "").split("\n").filter((l) => l.trim() && !/^(#\S+\s*)+$/.test(l.trim())).slice(0, 2).join("\n");
}
