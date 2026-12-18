(function () {
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var fine = window.matchMedia("(pointer: fine)").matches;
  var mobileQuery = window.matchMedia("(max-width: 800px)");
  var scheduled = false;
  var heroOn = true;
  var pinOn = false;
  var lastStep = -1;
  var audio = { on: false, ctx: null, buffer: null };

  var hero = document.querySelector(".hero");
  var tilt = document.getElementById("phone-tilt");
  var state = document.getElementById("edit-state");
  var pin = document.getElementById("how");
  var steps = pin ? Array.prototype.slice.call(document.querySelectorAll("#pin-steps li")) : [];
  var caption = document.getElementById("pin-caption");
  var pinPhone = document.getElementById("pin-phone");
  var rail = document.getElementById("pin-rail");
  var parallax = Array.prototype.slice.call(document.querySelectorAll("[data-parallax]"));
  var names = ["Find", "Cut", "Grade", "Write", "Ready"];

  if ("IntersectionObserver" in window) {
    if (hero) {
      new IntersectionObserver(function (entries) {
        heroOn = entries[0].isIntersecting;
      }, { rootMargin: "100px" }).observe(hero);
    }
    if (pin) {
      new IntersectionObserver(function (entries) {
        pinOn = entries[0].isIntersecting;
      }).observe(pin);
    }
  }

  function tickSound() {
    if (!audio.on || !audio.ctx || !audio.buffer) return;
    var src = audio.ctx.createBufferSource();
    src.buffer = audio.buffer;
    var gain = audio.ctx.createGain();
    gain.gain.value = 0.035;
    src.connect(gain);
    gain.connect(audio.ctx.destination);
    src.start();
  }

  function paint() {
    scheduled = false;
    if (reduce) return;
    var mobile = mobileQuery.matches;
    if (hero && tilt && heroOn) {
      var rect = hero.getBoundingClientRect();
      var progress = Math.min(1, Math.max(0, -rect.top / Math.max(1, rect.height - window.innerHeight * 0.4)));
      tilt.style.setProperty("--scroll-y", (-12 + progress * 28).toFixed(2) + "deg");
      tilt.style.setProperty("--scroll-x", (4 - progress * 6).toFixed(2) + "deg");
      if (state) state.textContent = names[Math.min(names.length - 1, Math.floor(progress * names.length))];
    }
    if (!mobile && heroOn) {
      var view = window.innerHeight;
      for (var i = 0; i < parallax.length; i++) {
        var el = parallax[i];
        var depth = Number(el.getAttribute("data-parallax")) || 20;
        var top = el.getBoundingClientRect().top;
        var shift = ((top + el.offsetHeight / 2) - view / 2) / view;
        el.style.translate = "0 " + (shift * depth * 0.35).toFixed(1) + "px";
      }
    }
    if (pin && steps.length && pinOn && !mobile) {
      var box = pin.getBoundingClientRect();
      var span = pin.offsetHeight - window.innerHeight;
      var p = Math.min(1, Math.max(0, -box.top / Math.max(1, span)));
      var index = Math.min(steps.length - 1, Math.floor(p * steps.length));
      for (var s = 0; s < steps.length; s++) steps[s].classList.toggle("is-on", s <= index);
      if (caption) caption.textContent = steps[index].getAttribute("data-label");
      if (pinPhone) {
        pinPhone.style.transform = "rotateY(" + (-22 + p * 56).toFixed(2) + "deg) rotateX(" + (8 - p * 8).toFixed(2) + "deg)";
      }
      if (rail) {
        var fill = rail.querySelector("span");
        if (fill) fill.style.transform = "scaleY(" + p.toFixed(3) + ")";
      }
      if (index !== lastStep) {
        lastStep = index;
        tickSound();
      }
    }
  }

  function requestPaint() {
    if (scheduled) return;
    scheduled = true;
    window.requestAnimationFrame(paint);
  }

  window.addEventListener("scroll", requestPaint, { passive: true });
  window.addEventListener("resize", requestPaint, { passive: true });

  if (!reduce && fine && !mobileQuery.matches) {
    var glow = document.getElementById("cursor-glow");
    if (glow) {
      window.addEventListener("pointermove", function (event) {
        if (event.pointerType !== "mouse") return;
        glow.style.transform = "translate3d(" + event.clientX + "px," + event.clientY + "px,0)";
      }, { passive: true });
    }
  }

  document.querySelectorAll(".card, .callout, .next-card").forEach(function (card) {
    card.classList.add("sand-card");
  });
  if (!reduce && "IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("in");
        io.unobserve(entry.target);
      });
    }, { threshold: 0.16, rootMargin: "0px 0px -8% 0px" });
    document.querySelectorAll(".sand-card, .sand-title").forEach(function (el) {
      if (el.getBoundingClientRect().top < window.innerHeight) el.classList.add("in");
      else { el.classList.add("sand-pending"); io.observe(el); }
    });
  } else {
    document.querySelectorAll(".sand-card, .sand-title").forEach(function (el) { el.classList.add("in"); });
  }

  var soundButton = document.getElementById("sound-toggle");
  if (soundButton) {
    soundButton.addEventListener("click", function () {
      audio.on = !audio.on;
      soundButton.setAttribute("aria-pressed", audio.on ? "true" : "false");
      soundButton.textContent = audio.on ? "Sound on" : "Sound off";
      if (audio.on && !audio.ctx) {
        var Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx) return;
        audio.ctx = new Ctx();
        var length = Math.floor(audio.ctx.sampleRate * 0.07);
        audio.buffer = audio.ctx.createBuffer(1, length, audio.ctx.sampleRate);
        var data = audio.buffer.getChannelData(0);
        for (var i = 0; i < length; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / length);
      }
      if (audio.ctx && audio.ctx.state === "suspended") audio.ctx.resume();
      tickSound();
    });
  }

  if (mobileQuery.matches) {
    steps.forEach(function (step) { step.classList.add("is-on"); });
  }

  requestPaint();
})();
