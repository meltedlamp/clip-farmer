/* Clip Farmer web: "Generate a clip" mode. Type an idea, get a vertical Short made from scratch with free AI.
   Script + scene pictures: Clip Farmer's free AI server (/api/ai, Cloudflare Workers AI; safety rules enforced there).
   Voice: Kokoro-82M, made on this device. Video: ffmpeg in this browser. Nothing is stored on a server. */
(function () {
  var App = window.CFApp;
  if (!App) return;
  var LIMITS = App.LIMITS;
  var PER_DAY = LIMITS.GENERATED_CLIPS_PER_DAY || 3;
  var STYLES = {
    motivational: { name: "Motivational", colors: ["#2a0b4d", "#b14cff", "#ff5fa2"] },
    funny: { name: "Funny", colors: ["#3a0d3f", "#ff5fa2", "#ffc75f"] },
    facts: { name: "Facts", colors: ["#0b1640", "#7a5cff", "#3ee0ff"] },
    story: { name: "Story", colors: ["#1d0b33", "#9b5cff", "#ff8ad8"] },
    cinematic: { name: "3D cinematic", colors: ["#071018", "#3ee0ff", "#f0c36a"] }
  };
  var VOICES = {
    heart: "Heart (US, warm)",
    michael: "Michael (US, calm)",
    emma: "Emma (UK, bright)",
    george: "George (UK, deep)",
    none: "No voice (captions only)"
  };
  var LENGTHS = [15, 30, 45, 60];
  var EXAMPLES = [
    { text: "a 30s motivational clip about never giving up", style: "motivational", seconds: 30 },
    { text: "a funny short about cats hating Mondays", style: "funny", seconds: 30 },
    { text: "explain black holes in 20 seconds", style: "facts", seconds: 20 },
    { text: "a tiny story about a robot who learns to paint", style: "story", seconds: 30 }
  ];
  var prefs = loadPrefs();
  var mode = "clip";
  var running = null;
  var pending = new Map();
  var thumbs = new Map();

  function loadPrefs() {
    var p = { style: "funny", voice: "heart", seconds: 30 };
    var saved = {};
    try { saved = JSON.parse(localStorage.getItem("cf-gen-prefs") || "{}") || {}; } catch (e) { saved = {}; }
    Object.assign(p, saved);
    if (!saved.seconds && window.CFPhone) {
      var mode = window.CFPhone.phoneMode(window.CFPhone.readEnv(window));
      if (mode.on) {
        p.seconds = mode.generateSeconds;
        if (mode.weak && !saved.voice) p.voice = mode.generateVoice;
      }
    }
    if (!STYLES[p.style]) p.style = "funny";
    if (!VOICES[p.voice]) p.voice = "heart";
    if (LENGTHS.indexOf(Number(p.seconds)) < 0) p.seconds = 30;
    return p;
  }
  function savePrefs() {
    try { localStorage.setItem("cf-gen-prefs", JSON.stringify(prefs)); } catch (e) { /* ignore */ }
  }
  function utcDay() { return new Date().toISOString().slice(0, 10); }
  function usedToday() {
    try {
      var r = JSON.parse(localStorage.getItem("cf-gen-day") || "{}");
      return r.day === utcDay() ? Number(r.used) || 0 : 0;
    } catch (e) { return 0; }
  }
  function markUsed() {
    try { localStorage.setItem("cf-gen-day", JSON.stringify({ day: utcDay(), used: usedToday() + 1 })); } catch (e) { /* ignore */ }
  }

  /* ---------- server calls ---------- */
  async function api(body, ms, binary) {
    var ctl = new AbortController();
    var timer = setTimeout(function () { ctl.abort(); }, ms || 30000);
    try {
      var meta = App.logMeta ? App.logMeta() : {};
      var headers = App.apiHeaders ? App.apiHeaders(body && body.task) : { "content-type": "application/json", "x-clipfarmer": "1" };
      var res = await fetch("/api/ai", { method: "POST", headers: headers, body: JSON.stringify(Object.assign({}, body, meta)), signal: ctl.signal });
      var type = res.headers.get("content-type") || "";
      if (res.ok && binary && !/json/.test(type)) return { ok: true, blob: await res.blob(), model: res.headers.get("x-clip-video-model") || "" };
      var data = {};
      try { data = await res.json(); } catch (e) { data = {}; }
      if (res.ok) return Object.assign({ ok: true }, data);
      return Object.assign({ ok: false, status: res.status }, data);
    } catch (e) {
      return { ok: false, status: 0, error: "network" };
    } finally {
      clearTimeout(timer);
    }
  }

  /* ---------- worker ---------- */
  function work(msg, transfer, onProgress) {
    return new Promise(function (resolve, reject) {
      pending.set(msg.jobId, { resolve: resolve, reject: reject, onProgress: onProgress });
      App.ensureWorker().postMessage(msg, transfer || []);
    });
  }
  /* Voice and video each run in their own short-lived worker, so memory from other models (speech, framing)
     never piles up with ffmpeg's, and everything is freed as soon as the step ends. */
  function isolated(msg, transfer, onProgress) {
    return new Promise(function (resolve, reject) {
      var w;
      try { w = new Worker(App.workerUrl, { type: "module" }); } catch (e) { reject(e); return; }
      var done = function (fn, value) { try { w.terminate(); } catch (e) { /* ignore */ } fn(value); };
      w.onmessage = function (event) {
        var m = event.data || {};
        if (m.jobId !== msg.jobId) return;
        if (m.type === "progress") { if (onProgress) onProgress(m); return; }
        if (m.type === "gen-error") {
          if (m.detail) console.warn("Clip Farmer generate:", m.detail);
          done(reject, new Error(m.message || "That didn't work."));
        } else done(resolve, m);
      };
      w.onerror = function () { done(reject, new Error("The editor hit a browser error")); };
      w.postMessage(msg, transfer || []);
    });
  }
  function speak(lines, voice, onProgress) {
    return isolated({ type: "gen-voice", jobId: crypto.randomUUID(), voice: voice, lines: lines }, [], onProgress);
  }
  function onWorker(message) {
    var p = message && pending.get(message.jobId);
    if (!p) return false;
    if (message.type === "progress") { if (p.onProgress) p.onProgress(message); return true; }
    pending.delete(message.jobId);
    if (message.type === "gen-error") {
      if (message.detail) console.warn("Clip Farmer generate:", message.detail);
      p.reject(new Error(message.message || "That didn't work."));
    }
    else p.resolve(message);
    return true;
  }

  /* ---------- local fallbacks ---------- */
  function fallbackPicture(style, i, text) {
    var c = document.createElement("canvas");
    c.width = 1024;
    c.height = 1024;
    var g = c.getContext("2d");
    var col = (STYLES[style] || STYLES.story).colors;
    var grad = g.createLinearGradient(0, 0, 1024, 1024);
    grad.addColorStop(0, col[0]);
    grad.addColorStop(0.6, col[1]);
    grad.addColorStop(1, col[2]);
    g.fillStyle = grad;
    g.fillRect(0, 0, 1024, 1024);
    for (var k = 0; k < 14; k += 1) {
      var x = (Math.sin(i * 7.1 + k * 2.3) * 0.5 + 0.5) * 1024;
      var y = (Math.cos(i * 3.7 + k * 1.9) * 0.5 + 0.5) * 1024;
      var rad = 60 + ((k * 37 + i * 53) % 220);
      var rg = g.createRadialGradient(x, y, 0, x, y, rad);
      rg.addColorStop(0, "rgba(255,255,255,0.22)");
      rg.addColorStop(1, "rgba(255,255,255,0)");
      g.fillStyle = rg;
      g.beginPath();
      g.arc(x, y, rad, 0, Math.PI * 2);
      g.fill();
    }
    return new Promise(function (resolve) { c.toBlob(function (b) { resolve(b); }, "image/jpeg", 0.9); });
  }
  function localPlan(idea, style, seconds) {
    var topic = idea.replace(/^(make|create|generate|give)( me)?( a| an)?( \w+)?( clip| short| video)?( about| on)?\s*/i, "").replace(/^(a|an|the)?\s*(\w+\s+){0,3}?(clip|short|video|story|reel|tiktok)s?\s+(about|on|of)\s+/i, "").replace(/^explain\s+/i, "").replace(/\s+in\s+\d+\s*(s|sec|secs|seconds?|min|minutes?)$/i, "").replace(/[.!?]+$/, "") || "something fun";
    var n = Math.max(4, Math.min(8, Math.round(seconds / 6.5)));
    var lines = {
      motivational: ["Here is something nobody tells you about " + topic + ".", "Every small step counts, even when nobody is watching.", "The hard days are the ones that build you.", "Keep showing up, one day at a time.", "You are closer than you think.", "So don't stop now.", "Your future self will thank you.", "Let's go!"],
      funny: ["Let's talk about " + topic + ".", "It started out totally normal.", "Then things got a little weird.", "Nobody expected what happened next.", "Honestly, it was kind of amazing.", "And that's the whole story.", "You had to be there.", "Follow for part two!"],
      facts: ["Here's a quick fact about " + topic + ".", "It is more surprising than it sounds.", "Scientists have studied it for years.", "And the details are fascinating.", "Next time, look a little closer.", "Now you know!", "Share this with a friend.", "Follow for more facts."],
      story: ["Once upon a time, there was " + topic + ".", "Every day felt exactly the same.", "Until one morning, something changed.", "It was scary, but also exciting.", "Step by step, things got better.", "And in the end, it all worked out.", "The end.", "Want another story?"]
    }[style] || [];
    var words = ["START", "WAIT", "THEN", "WHAT?!", "BETTER", "THE END", "NICE", "MORE"];
    var scenes = [];
    for (var i = 0; i < n; i += 1) scenes.push({ narration: lines[i % lines.length], visual: topic, text: words[i % words.length] });
    return { title: topic.slice(0, 60), hook: topic.toUpperCase().slice(0, 26), description: "A quick " + style + " Short about " + topic + ".", style: style, seconds: seconds, scenes: scenes, basic: true };
  }

  /* ---------- intent ---------- */
  function wants(text) {
    var t = String(text || "").toLowerCase();
    if (/\b(random (clip|short|video))\b|\bmake (me )?(a |an )?random\b/.test(t)) return true;
    return /\b(make|create|generate|give|build|do)\s+(me\s+)?(a\s+|an\s+|some\s+)?((random|quick|short|funny|cool|motivational|fun|little|\d+\s*s(ec(ond)?s?)?)\s+)*(clip|short|video|reel|tiktok)s?\s+(about|on|of|explaining|where|that|for|with)\b/.test(t);
  }
  function readText(text) {
    var t = String(text || "").trim();
    var style = prefs.style;
    if (/\bfunny|joke|hilarious|comedy|meme\b/i.test(t)) style = "funny";
    else if (/\bmotivat|inspir|never give up|grind|hustle\b/i.test(t)) style = "motivational";
    else if (/\bexplain|facts?\b|how does|why do|science|history\b/i.test(t)) style = "facts";
    else if (/\bstory|tale|once upon\b/i.test(t)) style = "story";
    if (/\b(fight(?:s|ing)?|combat|marvel|cinematic|3d)\b/i.test(t) && style === "story") style = "cinematic";
    if (/\b3d cinematic|cinematic\b/i.test(t)) style = "cinematic";
    var seconds = prefs.seconds;
    var m = t.match(/\b(\d{2})\s*(s|sec|secs|second|seconds)\b/i);
    if (m) seconds = Math.max(15, Math.min(60, Number(m[1])));
    var m2 = t.match(/\b(1|one)\s*(min|minute)\b/i);
    if (m2) seconds = 60;
    var idea = t.replace(/^(please\s+)?(can you\s+)?/i, "");
    if (wants(idea) && /random/i.test(idea) && !/\babout\b/i.test(idea)) idea = "a random fun topic you pick: something surprising and family friendly";
    return { idea: idea, style: style, seconds: seconds };
  }

  /* ---------- progress card ---------- */
  function progressCard(msg) {
    var card = document.createElement("article");
    card.className = "progress-card gen-progress";
    card.setAttribute("aria-live", "polite");
    var steps = msg.steps || [];
    var done = steps.filter(function (s) { return s.state === "done"; }).length;
    var runningSteps = steps.filter(function (s) { return s.state === "run"; });
    var part = runningSteps.reduce(function (a, s) { return a + (typeof s.ratio === "number" ? s.ratio : 0.3); }, 0);
    var overall = Math.max(0.05, Math.min(1, (done + part) / Math.max(1, steps.length)));
    var bar = document.createElement("div");
    bar.className = "bar";
    bar.setAttribute("role", "progressbar");
    bar.setAttribute("aria-valuemin", "0");
    bar.setAttribute("aria-valuemax", "100");
    bar.setAttribute("aria-valuenow", String(Math.round(overall * 100)));
    var fill = document.createElement("span");
    fill.style.width = Math.round(overall * 100) + "%";
    bar.appendChild(fill);
    var est = document.createElement("p");
    est.className = "estimate";
    var elapsed = msg.startedAt ? Math.round((Date.now() - msg.startedAt) / 1000) : 0;
    est.textContent = msg.state === "done" ? "Done" : (overall > 0.95 ? "Almost done" : "Making your clip · " + elapsed + " s so far");
    var list = document.createElement("ol");
    steps.forEach(function (s) {
      var li = document.createElement("li");
      li.dataset.state = s.state || "wait";
      var dot = document.createElement("span");
      dot.className = "dot";
      var label = document.createElement("span");
      label.textContent = s.label;
      li.append(dot, label);
      list.appendChild(li);
    });
    card.append(bar, est, list);
    if (msg.thumbIds && msg.thumbIds.length) {
      var strip = document.createElement("div");
      strip.className = "gen-strip";
      msg.thumbIds.forEach(function (id, i) {
        var url = thumbs.get(id);
        var cell = document.createElement("div");
        cell.className = "gen-thumb" + (url ? "" : " wait");
        if (url) {
          var img = document.createElement("img");
          img.src = url;
          img.alt = "Scene " + (i + 1);
          cell.appendChild(img);
        }
        strip.appendChild(cell);
      });
      card.appendChild(strip);
    }
    var foot = document.createElement("div");
    foot.className = "progress-foot";
    var tip = document.createElement("p");
    tip.textContent = "Keep this tab open. The voice and video are made on this device.";
    foot.appendChild(tip);
    card.appendChild(foot);
    return card;
  }
  function setStep(msg, id, state, label, ratio) {
    var s = msg.steps.find(function (x) { return x.id === id; });
    if (!s) return;
    s.state = state;
    if (label) s.label = label;
    s.ratio = ratio;
    repaint(msg);
  }
  var repaintTimer = null;
  function stopRepaint() {
    if (repaintTimer) { clearTimeout(repaintTimer); repaintTimer = null; }
  }
  function repaint(msg) {
    if (msg.state !== "run") return;
    if (repaintTimer) return;
    repaintTimer = setTimeout(function () {
      repaintTimer = null;
      /* a late progress tick must never paint over the finished clip (or the error note) */
      if (msg.state !== "run") return;
      var node = document.querySelector('[data-gen-id="' + msg.id + '"]');
      if (node) node.replaceChildren(progressCard(msg));
    }, 120);
  }

  function renderMessage(message, byId) {
    var wrap = document.createElement("div");
    wrap.dataset.genId = message.id;
    if (message.kind === "refs") {
      wrap.appendChild(refStrip(message.found || { refs: [] }));
      return wrap;
    }
    if (message.state === "done" && message.clipId) {
      var record = byId.get(message.clipId);
      if (record) {
        var grid = document.createElement("div");
        grid.className = "clip-grid";
        grid.appendChild(App.clipCard(record));
        wrap.appendChild(grid);
        return wrap;
      }
      var gone = document.createElement("p");
      gone.className = "note";
      gone.textContent = "That clip was deleted from this browser.";
      wrap.appendChild(gone);
      return wrap;
    }
    if (message.state === "error") {
      var p = document.createElement("p");
      p.className = "note";
      p.textContent = message.note || "That clip didn't finish.";
      wrap.appendChild(p);
      return wrap;
    }
    if (message.state === "run" && (!running || running.msg.id !== message.id)) {
      var stale = document.createElement("p");
      stale.className = "note";
      stale.textContent = "That clip was interrupted (the page was closed). Ask again and I'll make it.";
      wrap.appendChild(stale);
      return wrap;
    }
    wrap.appendChild(progressCard(message));
    return wrap;
  }

  function memoryNow() {
    return window.ClipMemory ? window.ClipMemory.loadMemory() : { prefs: {}, facts: [], rules: [], refs: {} };
  }
  function rememberRefs(found) {
    if (!window.ClipMemory || !found) return;
    window.ClipMemory.saveMemory(window.ClipMemory.learnFromRefs(window.ClipMemory.loadMemory(), found, "refs"));
    if (App.syncMemory) App.syncMemory();
  }
  function refFeedback(item, vote) {
    if (!window.ClipMemory) return;
    window.ClipMemory.saveMemory(window.ClipMemory.learnFromRefFeedback(window.ClipMemory.loadMemory(), item, vote, "thumbs"));
    if (App.syncMemory) App.syncMemory();
  }
  function blobToBase64(blob) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () {
        var text = String(reader.result || "");
        resolve(text.split(",")[1] || "");
      };
      reader.onerror = reject;
      reader.readAsDataURL(blob);
    });
  }
  async function shotStill(blob) {
    try {
      var bmp = await createImageBitmap(blob);
      var c = document.createElement("canvas");
      c.width = 576;
      c.height = 1024;
      var g = c.getContext("2d");
      var scale = Math.max(c.width / bmp.width, c.height / bmp.height);
      var w = bmp.width * scale;
      var h = bmp.height * scale;
      g.drawImage(bmp, (c.width - w) / 2, (c.height - h) / 2, w, h);
      if (bmp.close) bmp.close();
      var out = await new Promise(function (resolve) { c.toBlob(resolve, "image/jpeg", 0.82); });
      return out || blob;
    } catch (e) {
      return blob;
    }
  }
  async function refStill(blob) {
    try {
      var bmp = await createImageBitmap(blob);
      var c = document.createElement("canvas");
      c.width = 384;
      c.height = 384;
      var g = c.getContext("2d");
      var scale = Math.max(c.width / bmp.width, c.height / bmp.height);
      var w = bmp.width * scale;
      var h = bmp.height * scale;
      g.drawImage(bmp, (c.width - w) / 2, (c.height - h) / 2, w, h);
      if (bmp.close) bmp.close();
      var out = await new Promise(function (resolve) { c.toBlob(resolve, "image/jpeg", 0.8); });
      return out || blob;
    } catch (e) {
      return blob;
    }
  }
  function looksLikeAction(idea) {
    return /\b(fight(?:s|ing)?|combat|battle|duel|vs\.?|versus)\b/i.test(String(idea || ""));
  }
  function refStrip(found, onChange) {
    var wrap = document.createElement("div");
    wrap.className = "ref-strip";
    var title = document.createElement("p");
    title.className = "ref-title";
    title.textContent = found && found.refs && found.refs.length
      ? "Public references I found. Remove any that miss, or mark the set Helpful / Not this."
      : "I couldn't find public references this time, so I'll describe the characters from your prompt.";
    wrap.appendChild(title);
    var row = document.createElement("div");
    row.className = "ref-row";
    (found.refs || []).forEach(function (ref, index) {
      var card = document.createElement("figure");
      card.className = "ref-card";
      if (ref.thumbUrl) {
        var img = document.createElement("img");
        img.src = ref.thumbUrl.indexOf("http") === 0 ? ref.thumbUrl : ref.thumbUrl;
        img.alt = ref.title || "Reference";
        img.referrerPolicy = "no-referrer";
        card.appendChild(img);
      }
      var cap = document.createElement("figcaption");
      cap.textContent = ref.title || "Reference";
      var drop = document.createElement("button");
      drop.type = "button";
      drop.textContent = "Remove";
      drop.addEventListener("click", function () {
        found.refs.splice(index, 1);
        refFeedback(ref, "down");
        card.remove();
        if (onChange) onChange(found);
      });
      card.append(cap, drop);
      row.appendChild(card);
    });
    wrap.appendChild(row);
    var react = document.createElement("div");
    react.className = "reply-react";
    var good = document.createElement("button");
    good.type = "button";
    good.textContent = "Helpful";
    good.addEventListener("click", function () {
      (found.refs || []).forEach(function (ref) { refFeedback(ref, "up"); });
      good.textContent = "Saved";
    });
    var bad = document.createElement("button");
    bad.type = "button";
    bad.textContent = "Not this";
    bad.addEventListener("click", function () {
      (found.refs || []).forEach(function (ref) { refFeedback(ref, "down"); });
      found.refs = [];
      bad.textContent = "Noted";
      if (onChange) onChange(found);
    });
    react.append(good, bad);
    wrap.appendChild(react);
    return wrap;
  }
  function synthHit(ctx, when, kind) {
    var osc = ctx.createOscillator();
    var gain = ctx.createGain();
    osc.type = kind === "whoosh" ? "sawtooth" : "square";
    osc.frequency.setValueAtTime(kind === "whoosh" ? 420 : 140, when);
    osc.frequency.exponentialRampToValueAtTime(kind === "whoosh" ? 90 : 50, when + 0.12);
    gain.gain.setValueAtTime(0.0001, when);
    gain.gain.exponentialRampToValueAtTime(0.35, when + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, when + 0.16);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(when);
    osc.stop(when + 0.18);
  }
  async function mixSceneAudio(voiceBlob, voiceDur, wantFx) {
    var ctx = new (window.OfflineAudioContext || window.webkitOfflineAudioContext)(1, 48000 * Math.ceil(Math.max(voiceDur || 0, 1.2) + 0.3), 48000);
    var startAt = 0.05;
    if (voiceBlob) {
      var decoded = await ctx.decodeAudioData(await voiceBlob.arrayBuffer());
      var src = ctx.createBufferSource();
      src.buffer = decoded;
      src.connect(ctx.destination);
      src.start(0);
      startAt = Math.min(decoded.duration * 0.45, 1.2);
    }
    if (wantFx) {
      synthHit(ctx, startAt, "hit");
      synthHit(ctx, startAt + 0.22, "whoosh");
      synthHit(ctx, startAt + 0.48, "hit");
      var pad = ctx.createOscillator();
      var padGain = ctx.createGain();
      pad.type = "sine";
      pad.frequency.setValueAtTime(55, 0);
      padGain.gain.setValueAtTime(0.0001, 0);
      padGain.gain.exponentialRampToValueAtTime(0.045, 0.2);
      padGain.gain.exponentialRampToValueAtTime(0.0001, Math.max(0.6, (voiceDur || 1.4)));
      pad.connect(padGain);
      padGain.connect(ctx.destination);
      pad.start(0);
      pad.stop(Math.max(0.7, (voiceDur || 1.4) + 0.05));
    }
    var rendered = await ctx.startRendering();
    var samples = rendered.getChannelData(0);
    var bytes = new ArrayBuffer(44 + samples.length * 2);
    var view = new DataView(bytes);
    function writeStr(off, s) { for (var i = 0; i < s.length; i += 1) view.setUint8(off + i, s.charCodeAt(i)); }
    writeStr(0, "RIFF");
    view.setUint32(4, 36 + samples.length * 2, true);
    writeStr(8, "WAVE");
    writeStr(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, 48000, true);
    view.setUint32(28, 96000, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, "data");
    view.setUint32(40, samples.length * 2, true);
    for (var i = 0; i < samples.length; i += 1) {
      var s = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    return { blob: new Blob([bytes], { type: "audio/wav" }), dur: rendered.duration };
  }

  /* ---------- the main flow ---------- */
  async function start(text) {
    if (running || App.isBusy()) {
      await App.say(text, "I'm still working on the last clip. It'll show up right here when it's done.");
      return;
    }
    setMode("generate");
    var ask = readText(text);
    if (!ask.idea || ask.idea.length < 3) {
      await App.converse(text, function () { return "Tell me what the clip should be about, like \u201ca funny short about cats hating Mondays\u201d."; });
      return;
    }
    if (usedToday() >= PER_DAY) {
      await App.converse(text, function () { return "That's all " + PER_DAY + " generated clips for today. They refill at midnight UTC. You can still clip your own videos in \u201cClip my video\u201d mode."; });
      return;
    }
    if (!window.crossOriginIsolated) {
      await App.converse(text, function () {
        if (window.CFPhone) return window.CFPhone.isolationMessage(window.CFPhone.readEnv(window));
        return "This browser can't run the video editor. Open Clip Farmer in Chrome or Edge to generate clips.";
      });
      return;
    }
    var voice = prefs.voice;
    var plan = null;
    var refused = null;
    var note = "";
    var refs = { refs: [], guidance: "", action: false, wantsSfx: false };
    App.setBusy(true);
    running = { msg: null };
    if (window.ClipMemory) window.ClipMemory.saveMemory(window.ClipMemory.learnFromText(window.ClipMemory.loadMemory(), ask.idea, "generate"));
    var wantsRefs = (window.ClipRefs && window.ClipRefs.needsReferences(ask.idea, memoryNow())) || looksLikeAction(ask.idea) || /\b(marvel|comic|anime|character)\b/i.test(ask.idea);
    if (wantsRefs) {
      var found = await api({ task: "gen_refs", idea: ask.idea, memory: memoryNow() }, 45000);
      var chatNow = App.activeChat();
      if (found && found.ok !== false) {
        refs = found;
        rememberRefs(found);
      } else {
        refs = { refs: [], guidance: "", action: looksLikeAction(ask.idea), wantsSfx: looksLikeAction(ask.idea), fallback: true, needed: true };
      }
      if (!refs.action && looksLikeAction(ask.idea)) refs.action = true;
      if (chatNow) {
        chatNow.messages.push({ id: crypto.randomUUID(), role: "assistant", kind: "refs", found: refs });
        await App.saveChat(chatNow);
        await App.paintThread();
      }
    }
    if (refs.action || looksLikeAction(ask.idea)) {
      refs.action = true;
      refs.wantsSfx = true;
      voice = "none";
    }
    await App.converse(text, async function () {
      var got = await api({ task: "gen_plan", idea: ask.idea, style: ask.style, seconds: ask.seconds, guidance: refs.guidance || "" }, 55000);
      if (got.ok && got.scenes && got.scenes.length >= 3) {
        plan = got;
        markUsed();
        paintOptions();
        var secs = ask.seconds;
        var roles = Array.isArray(got.roles) && got.roles.length ? " Planning used " + got.roles.join(", ") + "." : "";
        var fallback = got.note ? " " + got.note : "";
        return (got.softened ? "I made it family friendly and kept real people out of the pictures. " : "") + "Here's the plan: \u201c" + got.title + "\u201d, " + got.scenes.length + " scenes, about " + secs + " seconds, " + STYLES[got.style || ask.style].name.toLowerCase() + " style" + (voice === "none" ? ", captions only." : ", voiced by " + VOICES[voice].split(" (")[0] + ".") + roles + fallback + " Painting the scenes now.";
      }
      if (got.status === 422) { refused = got.message || "I can't make that one. Let's keep it family friendly. Try a different idea!"; return refused; }
      if (got.status === 429) { refused = got.message || "That's all the generated clips for today. They refill at midnight UTC."; return refused; }
      plan = localPlan(ask.idea, ask.style, ask.seconds);
      if (window.ClipRefs && window.ClipRefs.lockActionScenes) plan.scenes = window.ClipRefs.lockActionScenes(ask.idea, plan.scenes, refs.guidance || "");
      markUsed();
        paintOptions();
      note = got.error === "allowance" ? "The free AI is out of juice for today" : "The free AI is busy right now";
      if (App.reportError) App.reportError({ message: note, code: got.error || "gen_plan", route: "/api/ai", kind: "ai", severity: "warn" });
      return note + ", so I'll make a basic version with simple backgrounds and my own script. You can edit every line before you download.";
    });
    if (!plan) { running = null; App.setBusy(false); return; }
    var chat = App.activeChat();
    var n = plan.scenes.length;
    var msg = {
      id: crypto.randomUUID(),
      role: "assistant",
      kind: "gen",
      state: "run",
      startedAt: Date.now(),
      thumbIds: plan.scenes.map(function () { return crypto.randomUUID(); }),
      steps: [
        { id: "images", label: plan.basic ? "Making simple backgrounds" : "Painting " + n + " scenes with free AI", state: "run", ratio: 0 },
        { id: "motion", label: "Trying motion shots", state: "wait", ratio: 0 },
        { id: "voice", label: voice === "none" ? (refs.action ? "No narration; fight sounds only" : "No voice (captions only)") : "Recording the voiceover on this device", state: voice === "none" && !refs.action ? "done" : "run", ratio: 0 },
        { id: "render", label: refs.action ? "Cutting the fight and mixing sound" : "Animating scenes and adding captions", state: "wait" }
      ]
    };
    running.msg = msg;
    chat.messages.push(msg);
    await App.saveChat(chat);
    await App.paintThread();
    try {
      var lockedScenes = window.ClipRefs && window.ClipRefs.lockActionScenes ? window.ClipRefs.lockActionScenes(ask.idea, plan.scenes, refs.guidance || "") : plan.scenes;
      var project = { idea: ask.idea, style: plan.style || ask.style, voice: voice, seconds: ask.seconds, title: plan.title, hook: refs.action ? "" : plan.hook, description: plan.description, basic: !!plan.basic, action: !!refs.action, guidance: refs.guidance || "", scenes: lockedScenes.map(function (s) { return { narration: refs.action ? "" : s.narration, visual: s.visual, text: refs.action ? "" : s.text, image: null, video: null, audio: null, dur: 0, painted: false }; }) };
      var made = 0;
      var aiPictures = !plan.basic;
      var pictures = (async function () {
        var queue = project.scenes.map(function (s, i) { return i; });
        async function one() {
          while (queue.length) {
            var i = queue.shift();
            var s = project.scenes[i];
            var blob = null;
            if (aiPictures) {
              var imageBody = { task: "gen_image", visual: s.visual + (project.guidance ? ". " + project.guidance.slice(0, 280) : ""), style: project.style };
              if (project.refBase64) imageBody.refBase64 = project.refBase64;
              var got = await api(imageBody, 55000, true);
              if (got.ok && got.blob && !project.refBase64) project.refBase64 = await blobToBase64(await refStill(got.blob));
              if (got.ok && got.blob) { blob = got.blob; s.painted = true; }
              else if (got.error === "allowance" || got.status === 429) aiPictures = false;
            }
            if (!blob) blob = await fallbackPicture(project.style, i, s.text);
            s.image = blob;
            thumbs.set(msg.thumbIds[i], URL.createObjectURL(blob));
            made += 1;
            setStep(msg, "images", "run", null, made / n);
          }
        }
        if (project.action || project.style === "cinematic") await one();
        else await Promise.all([one(), one(), one()]);
        var painted = project.scenes.filter(function (s) { return s.painted; }).length;
        setStep(msg, "images", "done", painted === n ? "Painted " + n + " scenes" : (painted ? "Painted " + painted + " scenes (the rest use simple backgrounds)" : "Used simple backgrounds (the free AI pictures weren't available)"), 1);
        setStep(msg, "motion", "run", "Trying motion shots", 0.02);
        var moved = 0;
        var motionNote = "";
        for (var mi = 0; mi < project.scenes.length; mi += 1) {
          var scene = project.scenes[mi];
          if (!scene.painted || !scene.image) continue;
          var shot = null;
          var skipModels = [];
          for (var attempt = 0; attempt < 2 && !(shot && shot.ok && shot.blob); attempt += 1) {
            setStep(msg, "motion", "run", "Motion shot " + (mi + 1) + " of " + n + (attempt ? ", trying the next free model" : ""), (mi + attempt / 2) / n);
            shot = await api({ task: "gen_video", visual: scene.visual, guidance: project.guidance, action: project.action, seconds: 2.4, imageBase64: await blobToBase64(await shotStill(scene.image)), skipModels: skipModels }, 150000, true);
            if (shot && shot.model) skipModels.push(shot.model);
            if (!(shot && shot.ok && shot.blob) && attempt < 1) await new Promise(function (resolve) { setTimeout(resolve, 800); });
          }
          if (shot && shot.ok && shot.blob) { scene.video = shot.blob; scene.videoModel = shot.model || ""; moved += 1; }
          else motionNote = shot && shot.error === "quota" ? "The free video Space hit its quota" : "The free video Space was busy";
        }
        var models = project.scenes.map(function (s) { return s.videoModel; }).filter(Boolean);
        setStep(msg, "motion", "done", moved ? ("Motion on " + moved + " of " + n + " shots" + (models.length ? " with " + models.filter(function (name, i, all) { return all.indexOf(name) === i; }).join(", ") : "")) : ((motionNote || "Motion shots were unavailable") + ", so the rest use camera moves on the stills"), 1);
      })();
      var voices = (async function () {
        if (voice === "none") {
          if (refs.wantsSfx || refs.action) {
            for (var sj = 0; sj < project.scenes.length; sj += 1) {
              var fx = await mixSceneAudio(null, 1.4, true);
              project.scenes[sj].audio = fx.blob;
              project.scenes[sj].dur = fx.dur;
            }
            setStep(msg, "voice", "done", "Fight sounds mixed", 1);
          }
          return;
        }
        try {
          var out = await speak(project.scenes.map(function (s) { return s.narration; }), voice, function (m) {
            setStep(msg, "voice", "run", m.label, m.ratio);
          });
          (out.audio || []).forEach(function (a, i) { if (a) { project.scenes[i].audio = new Blob([a.wav], { type: "audio/wav" }); project.scenes[i].dur = a.dur; } });
          if (refs.wantsSfx || refs.action) {
            for (var si = 0; si < project.scenes.length; si += 1) {
              var mixed = await mixSceneAudio(project.scenes[si].audio, project.scenes[si].dur, true);
              project.scenes[si].audio = mixed.blob;
              project.scenes[si].dur = mixed.dur;
            }
          }
          setStep(msg, "voice", "done", refs.wantsSfx || refs.action ? "Voiceover and fight sounds mixed" : "Voiceover recorded", 1);
        } catch (e) {
          project.voice = "none";
          setStep(msg, "voice", "done", "Voice didn't load on this device, so it's captions only", 1);
        }
      })();
      await Promise.all([pictures, voices]);
      if (project.action) {
        var hold = Math.max(2.8, (ask.seconds || 30) / Math.max(1, project.scenes.length));
        project.scenes.forEach(function (s) { s.dur = Math.max(s.dur || 0, hold); });
      }
      setStep(msg, "render", "run", null, 0.02);
      var rendered = await renderProject(project, function (m) { setStep(msg, "render", "run", m.label, m.ratio); });
      var id = crypto.randomUUID();
      var desc = project.description || "";
      await App.put("clips", {
        id: id,
        kind: "generated",
        chatId: chat.id,
        title: project.title,
        description: desc,
        hook: project.hook,
        start: 0,
        duration: rendered.duration,
        layout: "generated",
        ai: { generated: true },
        project: project,
        createdAt: new Date().toISOString(),
        blob: new Blob([rendered.data], { type: "video/mp4" })
      });
      stopRepaint();
      msg.state = "done";
      msg.clipId = id;
      msg.steps.forEach(function (s) { s.state = "done"; });
      chat.messages.push({ id: crypto.randomUUID(), role: "assistant", kind: "note", text: "Done! " + Math.round(rendered.duration) + " seconds, " + (rendered.data.byteLength / 1048576).toFixed(1) + " MB, 1080x1920, no watermark. Press Edit to change any line, the on-screen text or a picture, then re-export." });
      await App.saveChat(chat);
      App.paintQueueBadge(await App.all("clips"));
      await App.paintThread();
    } catch (e) {
      stopRepaint();
      msg.state = "error";
      var fail = e && e.message ? e.message : "the editor hit a problem";
      if (window.CFPhone && /out of memory|allocation|memory access|browser error|browser limit/i.test(fail)) {
        fail = window.CFPhone.memoryFailMessage(window.CFPhone.readEnv(window));
      }
      msg.note = "That clip didn't finish: " + fail + " Try again, maybe a bit shorter, or paste a YouTube or Twitch link.";
      await App.saveChat(chat);
      await App.paintThread();
    } finally {
      running = null;
      App.setBusy(false);
      paintOptions();
    }
  }

  /* Scale each picture to 2048x2048 once, here in the page (fast, and it normalises odd JPEGs that crash ffmpeg.wasm's decoder). */
  async function bigPicture(blob) {
    var bmp = await createImageBitmap(blob);
    var c = document.createElement("canvas");
    c.width = 2048;
    c.height = 2048;
    var g = c.getContext("2d");
    g.imageSmoothingEnabled = true;
    g.imageSmoothingQuality = "high";
    g.drawImage(bmp, 0, 0, 2048, 2048);
    if (bmp.close) bmp.close();
    var out = await new Promise(function (resolve) { c.toBlob(resolve, "image/jpeg", 0.9); });
    c.width = 1;
    c.height = 1;
    return out.arrayBuffer();
  }
  async function renderProject(project, onProgress) {
    var scenes = await Promise.all(project.scenes.map(async function (s) {
      return {
        narration: s.narration,
        text: s.text,
        image: await bigPicture(s.image),
        video: s.video ? await s.video.arrayBuffer() : null,
        audio: s.audio ? await s.audio.arrayBuffer() : null,
        dur: s.audio ? s.dur : 0
      };
    }));
    var transfer = [];
    scenes.forEach(function (s) { transfer.push(s.image); if (s.video) transfer.push(s.video); if (s.audio) transfer.push(s.audio); });
    return isolated({ type: "gen-render", jobId: crypto.randomUUID(), scenes: scenes, hook: project.hook, action: !!project.action }, transfer, onProgress);
  }

  /* ---------- quick edit for generated clips ---------- */
  function openEditor(record, card, video, toggle) {
    var open = card.querySelector(".gen-editor");
    if (open) { open.remove(); toggle.setAttribute("aria-expanded", "false"); return; }
    toggle.setAttribute("aria-expanded", "true");
    var project = record.project;
    if (!project) return;
    var panel = document.createElement("div");
    panel.className = "editor gen-editor";
    var h = document.createElement("h4");
    h.textContent = "Edit this clip";
    var hookLabel = document.createElement("label");
    hookLabel.textContent = "Hook (first 2 seconds)";
    var hook = document.createElement("input");
    hook.type = "text";
    hook.maxLength = 30;
    hook.value = project.hook || "";
    hookLabel.appendChild(hook);
    panel.append(h, hookLabel);
    var rows = [];
    project.scenes.forEach(function (s, i) {
      var row = document.createElement("div");
      row.className = "gen-scene";
      var img = document.createElement("img");
      img.alt = "Scene " + (i + 1) + " picture";
      img.src = URL.createObjectURL(s.image);
      var fields = document.createElement("div");
      fields.className = "gen-fields";
      var l1 = document.createElement("label");
      l1.textContent = "Scene " + (i + 1) + " line";
      var line = document.createElement("textarea");
      line.rows = 2;
      line.maxLength = 260;
      line.value = s.narration;
      l1.appendChild(line);
      var l2 = document.createElement("label");
      l2.textContent = "On-screen text";
      var txt = document.createElement("input");
      txt.type = "text";
      txt.maxLength = 40;
      txt.value = s.text || "";
      l2.appendChild(txt);
      var redo = document.createElement("button");
      redo.type = "button";
      redo.textContent = "New picture";
      var row2 = { index: i, line: line, txt: txt, img: img, redo: redo, newImage: null };
      redo.addEventListener("click", async function () {
        redo.disabled = true;
        redo.textContent = "Painting…";
        var got = await api({ task: "gen_image", visual: s.visual + (row2.newImage ? "" : ", a different angle"), style: project.style }, 45000, true);
        if (got.ok && got.blob) {
          row2.newImage = got.blob;
          img.src = URL.createObjectURL(got.blob);
          redo.textContent = "New picture";
          status.textContent = "New picture ready. Press Re-export to use it.";
        } else {
          redo.textContent = "New picture";
          status.textContent = got.status === 429 || got.error === "allowance" ? "No more new pictures today (free limit). Try again tomorrow." : (got.message || "The picture didn't come back. Try again in a moment.");
        }
        redo.disabled = false;
      });
      fields.append(l1, l2, redo);
      row.append(img, fields);
      panel.appendChild(row);
      rows.push(row2);
    });
    var status = document.createElement("p");
    status.className = "editor-status";
    status.setAttribute("aria-live", "polite");
    var go = document.createElement("button");
    go.type = "button";
    go.className = "download";
    go.textContent = "Re-export";
    go.addEventListener("click", async function () {
      if (running || App.isBusy()) { status.textContent = "Another clip is rendering. Try again when it's done."; return; }
      go.disabled = true;
      App.setBusy(true);
      try {
        var changedLines = [];
        rows.forEach(function (r) {
          var s = project.scenes[r.index];
          var line = r.line.value.trim() || s.narration;
          if (line !== s.narration) { s.narration = line; changedLines.push(r.index); }
          s.text = r.txt.value.trim().toUpperCase().slice(0, 40);
          if (r.newImage) { s.image = r.newImage; s.painted = true; r.newImage = null; }
        });
        project.hook = hook.value.trim().toUpperCase().slice(0, 30);
        if (project.voice !== "none" && changedLines.length) {
          status.textContent = "Re-recording " + changedLines.length + " line" + (changedLines.length === 1 ? "" : "s") + "…";
          var lines = project.scenes.map(function (s, i) { return changedLines.indexOf(i) >= 0 ? s.narration : ""; });
          var out = await speak(lines, project.voice, function () {});
          (out.audio || []).forEach(function (a, i) { if (a) { project.scenes[i].audio = new Blob([a.wav], { type: "audio/wav" }); project.scenes[i].dur = a.dur; } });
        }
        status.textContent = "Re-exporting… 0%";
        var rendered = await renderProject(project, function (m) { status.textContent = "Re-exporting… " + Math.round((m.ratio || 0) * 100) + "%"; });
        var fresh = await App.getClip(record.id);
        if (!fresh) return;
        fresh.project = project;
        fresh.hook = project.hook;
        fresh.duration = rendered.duration;
        fresh.blob = new Blob([rendered.data], { type: "video/mp4" });
        fresh.editedAt = new Date().toISOString();
        await App.put("clips", fresh);
        App.forgetUrl(record.id);
        await App.paintThread();
        App.refreshQueue();
      } catch (e) {
        status.textContent = "That re-export didn't work: " + (e && e.message ? e.message : "try again") + ".";
      } finally {
        go.disabled = false;
        App.setBusy(false);
      }
    });
    var hint = document.createElement("p");
    hint.className = "editor-note";
    hint.textContent = "Changing a line re-records just that line" + (project.voice === "none" ? "" : " on this device") + ". New pictures count toward the free daily limit.";
    panel.append(hint, go, status);
    card.appendChild(panel);
  }

  /* ---------- mode switch + options in the composer ---------- */
  var composer = document.getElementById("composer");
  var promptBox = document.getElementById("prompt");
  var clipPlaceholder = promptBox ? promptBox.getAttribute("placeholder") : "";
  var switcher = document.createElement("div");
  switcher.className = "mode-switch";
  switcher.setAttribute("role", "tablist");
  switcher.setAttribute("aria-label", "What do you want to do?");
  var tabClip = document.createElement("button");
  tabClip.type = "button";
  tabClip.setAttribute("role", "tab");
  tabClip.dataset.mode = "clip";
  tabClip.textContent = "Clip my video";
  var tabGen = document.createElement("button");
  tabGen.type = "button";
  tabGen.setAttribute("role", "tab");
  tabGen.dataset.mode = "generate";
  tabGen.textContent = "Generate a clip";
  switcher.append(tabClip, tabGen);
  var options = document.createElement("div");
  options.className = "gen-options";
  var styleRow = document.createElement("div");
  styleRow.className = "gen-styles";
  styleRow.setAttribute("role", "radiogroup");
  styleRow.setAttribute("aria-label", "Style");
  Object.keys(STYLES).forEach(function (key) {
    var b = document.createElement("button");
    b.type = "button";
    b.setAttribute("role", "radio");
    b.dataset.style = key;
    b.textContent = STYLES[key].name;
    b.addEventListener("click", function () { prefs.style = key; savePrefs(); paintOptions(); });
    styleRow.appendChild(b);
  });
  var voiceSel = document.createElement("select");
  voiceSel.setAttribute("aria-label", "Voice");
  Object.keys(VOICES).forEach(function (key) {
    var o = document.createElement("option");
    o.value = key;
    o.textContent = (key === "none" ? "" : "Voice: ") + VOICES[key];
    voiceSel.appendChild(o);
  });
  voiceSel.addEventListener("change", function () { prefs.voice = voiceSel.value; savePrefs(); });
  var lenSel = document.createElement("select");
  lenSel.setAttribute("aria-label", "Length");
  LENGTHS.forEach(function (s) {
    var o = document.createElement("option");
    o.value = String(s);
    o.textContent = s + " s";
    lenSel.appendChild(o);
  });
  lenSel.addEventListener("change", function () { prefs.seconds = Number(lenSel.value); savePrefs(); });
  var left = document.createElement("span");
  left.className = "gen-left";
  options.append(styleRow, voiceSel, lenSel, left);
  if (composer) {
    composer.insertBefore(options, composer.firstChild);
    var chatView = document.getElementById("view-chat");
    if (chatView) chatView.insertBefore(switcher, chatView.firstChild);
    else composer.parentNode.insertBefore(switcher, composer);
  }
  /* empty-state block for generate mode */
  var empty = document.getElementById("empty");
  var genEmpty = document.createElement("div");
  genEmpty.className = "gen-empty";
  genEmpty.innerHTML = '<h1>What should we <span>make</span> today?</h1><p>Type an idea and I\u2019ll write the script, look up public references when you name characters, paint or animate the shots, record a voice and add captions. A vertical Short from scratch, free.</p><ul class="trust-row" aria-label="Free"><li>No signup</li><li>No watermark</li><li>Family friendly</li></ul><p class="chips-label">Try one</p>';
  var chips = document.createElement("div");
  chips.className = "chips gen-chips";
  EXAMPLES.forEach(function (ex) {
    var b = document.createElement("button");
    b.type = "button";
    b.textContent = ex.text;
    b.addEventListener("click", function () {
      prefs.style = ex.style;
      paintOptions();
      start(ex.text);
    });
    chips.appendChild(b);
  });
  genEmpty.appendChild(chips);
  if (empty) empty.appendChild(genEmpty);

  function paintOptions() {
    styleRow.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-checked", b.dataset.style === prefs.style ? "true" : "false"); });
    voiceSel.value = prefs.voice;
    lenSel.value = String(prefs.seconds);
    var n = Math.max(0, PER_DAY - usedToday());
    left.textContent = n + " of " + PER_DAY + " left today";
  }
  function setMode(next) {
    mode = next === "generate" ? "generate" : "clip";
    document.body.classList.toggle("gen-mode", mode === "generate");
    tabClip.setAttribute("aria-selected", mode === "clip" ? "true" : "false");
    tabGen.setAttribute("aria-selected", mode === "generate" ? "true" : "false");
    if (promptBox) promptBox.setAttribute("placeholder", mode === "generate" ? "Describe your clip, e.g. \u201ca funny short about cats hating Mondays\u201d" : clipPlaceholder);
    try { localStorage.setItem("cf-mode", mode); } catch (e) { /* ignore */ }
    paintOptions();
  }
  tabClip.addEventListener("click", function () { setMode("clip"); });
  tabGen.addEventListener("click", function () { setMode("generate"); if (promptBox) promptBox.focus(); });
  var saved = "clip";
  try { saved = localStorage.getItem("cf-mode") || "clip"; } catch (e) { /* ignore */ }
  if (/[?&]mode=generate\b/.test(location.search)) saved = "generate";
  setMode(saved);

  window.CFGen = {
    mode: function () { return mode; },
    wants: wants,
    start: start,
    onWorker: onWorker,
    renderMessage: renderMessage,
    openEditor: openEditor,
    isRunning: function () { return !!running; }
  };
})();
