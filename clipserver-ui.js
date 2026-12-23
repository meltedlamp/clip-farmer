/* Clip Farmer "Type a request" module (cloud clipper).
   Usage: <div data-clipserver></div> + <script src="/clipserver-ui.js" defer><\/script>
   Or:    ClipServerUI.mount(element, { base: "/api/clipserver" })
   Talks only to the same origin (/api/clipserver/*), which the Pages relay forwards to the clip server. */
(function () {
  "use strict";
  var DESKTOP_DOWNLOAD = "/#download";
  var SAFE_SOURCE = /^https:\/\/(www\.|m\.)?(youtube\.com|youtu\.be|twitch\.tv)\//;

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function fmtTime(s) {
    s = Math.max(0, Math.floor(s || 0));
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
    return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(x).padStart(2, "0");
  }
  function sameOrigin(u) {
    try { return new URL(u, location.href).origin === location.origin; } catch (e) { return false; }
  }

  function mount(root, opts) {
    opts = opts || {};
    var base = opts.base || "/api/clipserver";
    root.classList.add("cs");
    root.innerHTML = "";

    var form = el("form", "cs-form");
    var label = el("label", "cs-label", "Type what you want clipped");
    label.htmlFor = "cs-prompt-" + Math.random().toString(36).slice(2, 7);
    var input = el("input", "cs-input");
    input.id = label.htmlFor; input.type = "text"; input.maxLength = 300; input.autocomplete = "off";
    input.placeholder = "e.g. funniest moments from Kai Cenat's latest stream";
    var row = el("div", "cs-row");
    var count = el("select", "cs-count");
    [1, 2, 3, 4, 5].forEach(function (n) { var o = el("option", null, n + (n === 1 ? " clip" : " clips")); o.value = n; if (n === 2) o.selected = true; count.appendChild(o); });
    count.setAttribute("aria-label", "How many clips");
    var go = el("button", "cs-go", "Make clips"); go.type = "submit";
    row.appendChild(count); row.appendChild(go);
    var status = el("p", "cs-status"); status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
    form.appendChild(label); form.appendChild(input); form.appendChild(row); form.appendChild(status);

    var job = el("section", "cs-job"); job.hidden = true;
    var bar = el("div", "cs-bar"); var barFill = el("div", "cs-bar-fill"); bar.appendChild(barFill);
    var msg = el("p", "cs-msg");
    var picked = el("div", "cs-picked"); picked.hidden = true;
    var steps = el("ol", "cs-steps");
    var clipsEl = el("div", "cs-clips");
    var extra = el("div", "cs-extra");
    job.appendChild(bar); job.appendChild(msg); job.appendChild(picked); job.appendChild(clipsEl); job.appendChild(extra);
    var details = el("details", "cs-details"); details.appendChild(el("summary", null, "All steps")); details.appendChild(steps);
    job.appendChild(details);

    root.appendChild(form); root.appendChild(job);

    var healthChecked = false, pollTimer = null, shownClips = {};

    function setStatus(t, kind) { status.textContent = t || ""; status.dataset.kind = kind || ""; }

    function health() {
      if (healthChecked) return;
      healthChecked = true;
      setStatus("Checking the clip server…");
      fetch(base + "/health", { cache: "no-store" }).then(function (r) { return r.json().then(function (j) { return { r: r, j: j }; }); })
        .then(function (x) {
          if (x.r.ok && x.j.ok) setStatus((x.j.backend === "github-actions" ? "Cloud clip runner ready" : "Clip server online") + " · " + x.j.limits.jobs_per_ip_per_day + " cloud requests per day", "ok");
          else { setStatus(x.j.message || "The clip server is offline right now.", "bad"); healthChecked = false; }
        })
        .catch(function () { setStatus("Couldn't reach the clip server.", "bad"); healthChecked = false; });
    }
    input.addEventListener("focus", health);

    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var prompt = input.value.trim();
      if (prompt.length < 3) { setStatus("Type a bit more, like a creator's name and what you want.", "bad"); input.focus(); return; }
      go.disabled = true; setStatus("Sending…");
      fetch(base + "/jobs", { method: "POST", headers: (window.CFApp && CFApp.apiHeaders ? CFApp.apiHeaders("discover") : { "Content-Type": "application/json" }), body: JSON.stringify({ prompt: prompt, count: Number(count.value) }) })
        .then(function (r) { return r.json().then(function (j) { return { r: r, j: j }; }); })
        .then(function (x) {
          if (x.r.status !== 202) { setStatus((x.j && x.j.message) || "Couldn't start that. Try again.", "bad"); go.disabled = false; return; }
          setStatus(x.j.remaining_today + " cloud requests left today", "ok");
          startJob(x.j.job_id, x.j.backend);
        })
        .catch(function () { setStatus("Couldn't reach the clip server.", "bad"); go.disabled = false; });
    });

    function startJob(id, backend) {
      job.hidden = false; clipsEl.innerHTML = ""; extra.innerHTML = ""; steps.innerHTML = ""; picked.hidden = true; shownClips = {};
      barFill.style.width = "2%";
      msg.textContent = backend === "github-actions" ? "Starting a free cloud clip runner. This usually takes 1–2 minutes…" : "Waiting in line…";
      clearTimeout(pollTimer);
      poll(id);
    }

    function poll(id) {
      fetch(base + "/jobs/" + id, { cache: "no-store" })
        .then(function (r) { return r.json().then(function (j) { return { r: r, j: j }; }); })
        .then(function (x) {
          if (!x.r.ok) {
            var m = (x.j && (x.j.message || (x.j.detail && x.j.detail.message))) || "Lost track of that request.";
            msg.textContent = m; go.disabled = false; return;
          }
          render(x.j);
          if (x.j.status === "queued" || x.j.status === "running") pollTimer = setTimeout(function () { poll(id); }, 3000);
          else go.disabled = false;
        })
        .catch(function () { msg.textContent = "Connection hiccup, retrying…"; pollTimer = setTimeout(function () { poll(id); }, 5000); });
    }

    function render(j) {
      barFill.style.width = Math.max(2, j.progress || 0) + "%";
      var m = j.message || "";
      if (j.status === "queued" && j.backend === "github-actions") m = j.message || "Starting a free cloud clip runner. This usually takes 1–2 minutes…";
      else if (j.status === "queued" && j.queue_position) m = "Waiting in line (" + j.queue_position + " ahead of you incl. yours)…";
      msg.textContent = m;
      steps.innerHTML = "";
      (j.steps || []).forEach(function (s) { steps.appendChild(el("li", null, s.text)); });

      if (j.video) {
        picked.hidden = false; picked.innerHTML = "";
        picked.appendChild(el("span", "cs-picked-k", "Picked"));
        var t = el("strong", null, j.video.title || "a video");
        picked.appendChild(t);
        picked.appendChild(el("span", "cs-picked-by", " by " + (j.video.channel || "unknown") + " · " + fmtTime(j.video.duration) + " · " + (j.video.platform === "twitch" ? "Twitch" : "YouTube")));
      }

      (j.clips || []).forEach(function (c) {
        if (shownClips[c.file] || !sameOrigin(c.url)) return;
        shownClips[c.file] = true;
        var card = el("article", "cs-clip");
        var v = el("video", "cs-video"); v.controls = true; v.preload = "metadata"; v.playsInline = true; v.src = c.url;
        if (c.thumbnail_url && sameOrigin(c.thumbnail_url)) v.poster = c.thumbnail_url;
        card.appendChild(v);
        card.appendChild(el("h4", "cs-clip-title", c.title || ("Clip " + c.index)));
        var credit = el("p", "cs-credit");
        credit.appendChild(document.createTextNode("Credit: " + ((j.video && j.video.channel) || "the original creator") + " · "));
        if (c.source_link && SAFE_SOURCE.test(c.source_link)) {
          var a = el("a", null, "Watch original at " + fmtTime(c.source_start)); a.href = c.source_link; a.target = "_blank"; a.rel = "noopener noreferrer";
          credit.appendChild(a);
        }
        card.appendChild(credit);
        var actions = el("div", "cs-actions");
        var dl = el("a", "cs-btn", "Download"); dl.href = c.url; dl.setAttribute("download", "clipfarmer-" + c.file);
        actions.appendChild(dl);
        actions.appendChild(el("span", "cs-meta", Math.round(c.duration) + "s · " + (c.size_bytes / 1048576).toFixed(1) + " MB · deleted in 1 hour"));
        card.appendChild(actions);
        clipsEl.appendChild(card);
      });

      extra.innerHTML = "";
      if (j.status === "blocked" && j.blocked) {
        var b = j.blocked, box = el("div", "cs-blocked");
        box.appendChild(el("p", "cs-blocked-t", "The video site blocked the cloud clipper for this one."));
        box.appendChild(el("p", "cs-blocked-r", b.reason || ""));
        if (b.title) box.appendChild(el("p", "cs-blocked-v", "Video: " + b.title + (b.channel ? " by " + b.channel : "")));
        var acts = el("div", "cs-actions");
        var link = b.handoff && b.handoff.deep_link;
        if (link && /^clipfarmer:\/\/clip\?/.test(link)) {
          var open = el("a", "cs-btn cs-btn-main", "Open in desktop app"); open.href = link; acts.appendChild(open);
        }
        if (b.video_url && SAFE_SOURCE.test(b.video_url)) {
          var copy = el("button", "cs-btn", "Copy link"); copy.type = "button";
          copy.addEventListener("click", function () {
            (navigator.clipboard ? navigator.clipboard.writeText(b.video_url) : Promise.reject()).then(function () { copy.textContent = "Copied"; }, function () { copy.textContent = b.video_url; });
          });
          acts.appendChild(copy);
        }
        var get = el("a", "cs-btn", "Get the app"); get.href = DESKTOP_DOWNLOAD; acts.appendChild(get);
        box.appendChild(acts);
        extra.appendChild(box);
      } else if (j.error && j.error.message) {
        extra.appendChild(el("p", "cs-error", j.error.message));
      } else if (j.status === "expired") {
        extra.appendChild(el("p", "cs-error", "These clips were deleted after an hour. Make them again."));
      }
    }
  }

  window.ClipServerUI = { mount: mount };
  function auto() { document.querySelectorAll("[data-clipserver]").forEach(function (n) { mount(n, { base: n.getAttribute("data-clipserver") || undefined }); }); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", auto); else auto();
})();
