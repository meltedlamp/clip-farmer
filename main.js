(function () {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const toggle = document.querySelector(".nav-toggle");
  const navLinks = document.querySelector(".nav-links");
  if (!toggle || !navLinks) return;

  function closeNav() {
    navLinks.classList.remove("is-open");
    toggle.setAttribute("aria-expanded", "false");
    toggle.textContent = "Menu";
  }

  toggle.addEventListener("click", function () {
    const open = navLinks.classList.toggle("is-open");
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
    toggle.textContent = open ? "Close" : "Menu";
  });

  navLinks.querySelectorAll("a").forEach(function (link) {
    link.addEventListener("click", closeNav);
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") closeNav();
  });

  const spyLinks = Array.prototype.slice.call(navLinks.querySelectorAll("a"));
  const sections = spyLinks
    .map(function (link) {
      const href = link.getAttribute("href") || "";
      if (href.charAt(0) !== "#") return null;
      return document.querySelector(href);
    })
    .filter(Boolean);
  const hero = document.getElementById("top");

  if ("IntersectionObserver" in window) {
    const spy = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          if (entry.target.id === "top") {
            spyLinks.forEach(function (link) {
              link.removeAttribute("aria-current");
            });
            return;
          }
          const id = "#" + entry.target.id;
          spyLinks.forEach(function (link) {
            if (link.getAttribute("href") === id) {
              link.setAttribute("aria-current", "location");
            } else {
              link.removeAttribute("aria-current");
            }
          });
        });
      },
      { rootMargin: "-45% 0px -50% 0px", threshold: 0 }
    );
    if (hero) spy.observe(hero);
    sections.forEach(function (section) {
      spy.observe(section);
    });
  }

  document.querySelectorAll("[data-copy]").forEach(function (button) {
    button.addEventListener("click", async function () {
      const code = button.parentElement.querySelector("code");
      const text = code.textContent.replace(/\s+/g, " ").trim();
      let ok = false;
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(text);
          ok = true;
        }
      } catch (error) {
        ok = false;
      }
      if (!ok) {
        const area = document.createElement("textarea");
        area.value = text;
        area.setAttribute("readonly", "");
        area.style.position = "fixed";
        area.style.left = "-9999px";
        document.body.appendChild(area);
        area.select();
        ok = document.execCommand("copy");
        area.remove();
      }
      const previous = button.textContent;
      button.textContent = ok ? "Copied" : "Copy failed";
      window.setTimeout(function () {
        button.textContent = previous;
      }, 1400);
    });
  });

  const phone = document.getElementById("phone");
  const status = document.getElementById("layout-status");
  const chips = document.getElementById("grade-chips");

  function announce() {
    const look = phone.classList.contains("is-villain") ? "Villain-arc grade" : "Plain grade";
    const frame = phone.classList.contains("is-blur") ? "blurred fill" : "face detected";
    status.textContent = look + ". Bottom panel: " + frame + ".";
  }

  function press(button) {
    button.parentElement.querySelectorAll("button").forEach(function (item) {
      item.setAttribute("aria-pressed", item === button ? "true" : "false");
    });
  }

  if (phone && chips) document.querySelectorAll("[data-look]").forEach(function (button) {
    button.addEventListener("click", function () {
      const villain = button.dataset.look === "villain";
      phone.classList.remove("is-villain");
      void phone.offsetWidth;
      phone.classList.toggle("is-villain", villain);
      chips.classList.toggle("is-on", villain);
      press(button);
      announce();
    });
  });

  if (phone && chips) document.querySelectorAll("[data-frame]").forEach(function (button) {
    button.addEventListener("click", function () {
      phone.classList.toggle("is-blur", button.dataset.frame === "blur");
      press(button);
      announce();
    });
  });

  if (phone && chips) chips.classList.toggle("is-on", phone.classList.contains("is-villain"));

  document.querySelectorAll(".faq-item").forEach(function (item) {
    const button = item.querySelector("button");
    button.addEventListener("click", function () {
      const open = item.classList.toggle("open");
      button.setAttribute("aria-expanded", open ? "true" : "false");
    });
  });

  const reveals = document.querySelectorAll(".reveal");
  if (!reduceMotion && "IntersectionObserver" in window) {
    const io = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("in");
          io.unobserve(entry.target);
        });
      },
      { threshold: 0.12, rootMargin: "0px 0px -8% 0px" }
    );
    reveals.forEach(function (node) {
      node.classList.add("pending");
      io.observe(node);
    });
  }

  if (window.ClipfarmerAuth) {
    try {
      const auth = ClipfarmerAuth.create();
      auth.getSession().then(function (session) {
        ClipfarmerAuth.updateNav(session);
      }).catch(function () {});
    } catch (error) {
      /* keep the logged-out link */
    }
  }

  const terminal = document.querySelector(".terminal");
  const samples = terminal ? Array.prototype.slice.call(terminal.querySelectorAll(".sample")) : [];
  const shots = Array.prototype.slice.call(document.querySelectorAll("#hero-phone .shot"));
  if (terminal && samples.length) {
    const meta = terminal.querySelector(".terminal-meta");
    const count = document.getElementById("sample-count");
    const label = document.getElementById("phone-show-label");
    const dots = Array.prototype.slice.call(document.querySelectorAll(".sample-dot"));
    let sampleIndex = 0;
    let typeTimer = 0;
    let holdTimer = 0;
    let paused = false;

    function showSample(next) {
      window.clearTimeout(typeTimer);
      window.clearTimeout(holdTimer);
      sampleIndex = (next + samples.length) % samples.length;
      samples.forEach(function (sample, itemIndex) {
        sample.classList.toggle("is-on", itemIndex === sampleIndex);
      });
      shots.forEach(function (shot, itemIndex) {
        shot.classList.toggle("is-on", itemIndex === sampleIndex);
      });
      dots.forEach(function (dot, itemIndex) {
        dot.classList.toggle("is-on", itemIndex === sampleIndex);
      });
      const current = samples[sampleIndex];
      const name = current.getAttribute("data-name") || "";
      if (meta) meta.textContent = name;
      if (count) count.textContent = (sampleIndex + 1) + " / " + samples.length;
      if (label) label.textContent = name;
      terminal.classList.remove("is-typed");
      const typed = current.querySelector(".typed");
      if (!typed) return;
      const full = typed.getAttribute("data-full") || typed.textContent;
      typed.setAttribute("data-full", full);
      if (reduceMotion) {
        typed.textContent = full;
        terminal.classList.add("is-typed");
        return;
      }
      typed.textContent = "";
      let index = 0;
      const typeStep = function () {
        index += 1;
        typed.textContent = full.slice(0, index);
        if (index < full.length) typeTimer = window.setTimeout(typeStep, 14);
        else {
          terminal.classList.add("is-typed");
          if (!paused) holdTimer = window.setTimeout(function () { showSample(sampleIndex + 1); }, 4200);
        }
      };
      typeTimer = window.setTimeout(typeStep, 220);
    }

    const prev = document.getElementById("sample-prev");
    const next = document.getElementById("sample-next");
    if (prev) prev.addEventListener("click", function () { showSample(sampleIndex - 1); });
    if (next) next.addEventListener("click", function () { showSample(sampleIndex + 1); });
    dots.forEach(function (dot) {
      dot.addEventListener("click", function () {
        showSample(Number(dot.getAttribute("data-sample")) || 0);
      });
    });
    terminal.addEventListener("mouseenter", function () {
      paused = true;
      window.clearTimeout(holdTimer);
    });
    terminal.addEventListener("mouseleave", function () {
      paused = false;
      if (!reduceMotion && terminal.classList.contains("is-typed")) {
        holdTimer = window.setTimeout(function () { showSample(sampleIndex + 1); }, 1600);
      }
    });
    showSample(0);
  }

  const pipeline = document.querySelector(".pipeline");
  if (pipeline) {
    const light = function () {
      pipeline.classList.add("is-run");
      const items = pipeline.querySelectorAll("li");
      items.forEach(function (item, itemIndex) {
        if (reduceMotion) item.classList.add("is-lit");
        else window.setTimeout(function () { item.classList.add("is-lit"); }, 160 * itemIndex);
      });
    };
    if (reduceMotion || !("IntersectionObserver" in window)) light();
    else {
      const pipelineObserver = new IntersectionObserver(function (entries) {
        if (!entries[0].isIntersecting) return;
        light();
        pipelineObserver.disconnect();
      }, { threshold: 0.35 });
      pipelineObserver.observe(pipeline);
    }
  }

  const phoneTilt = document.getElementById("phone-tilt");
  if (hero && phoneTilt && !reduceMotion && !window.matchMedia("(pointer: coarse)").matches) {
    hero.addEventListener("pointermove", function (event) {
      if (event.pointerType !== "mouse") return;
      const rect = hero.getBoundingClientRect();
      const px = (event.clientX - rect.left) / rect.width - 0.5;
      const py = (event.clientY - rect.top) / rect.height - 0.5;
      phoneTilt.style.setProperty("--tilt-y", (px * 10).toFixed(2) + "deg");
      phoneTilt.style.setProperty("--tilt-x", (-py * 8).toFixed(2) + "deg");
    });
    hero.addEventListener("pointerleave", function () {
      phoneTilt.style.setProperty("--tilt-y", "0deg");
      phoneTilt.style.setProperty("--tilt-x", "0deg");
    });
  }

  if (window.ClipParticles) {
    const canvas = document.getElementById("hero-particles");
    if (canvas) {
      ClipParticles.mount(canvas, {
        host: hero,
        anchor: document.querySelector(".hero-stage")
      });
    }
    ClipParticles.attachTilt(".card, .callout");
  }

  const fan = document.getElementById("clip-fan");
  if (fan) {
    const cards = Array.prototype.slice.call(fan.querySelectorAll(".clip-card"));
    const status = document.getElementById("clip-status");
    const mobileQuery = window.matchMedia("(max-width: 800px)");
    let active = 0;
    let timer = 0;

    function layoutFan() {
      const spread = mobileQuery.matches || reduceMotion;
      cards.forEach(function (card, cardIndex) {
        if (spread) {
          card.style.transform = "";
          card.style.opacity = "";
          card.style.zIndex = "";
          return;
        }
        let delta = cardIndex - active;
        const half = cards.length / 2;
        if (delta > half) delta -= cards.length;
        if (delta < -half) delta += cards.length;
        const distance = Math.abs(delta);
        card.style.transform = "translateX(" + (delta * 124) + "px) translateZ(" + (-distance * 110) + "px) rotateY(" + (delta * -16) + "deg)";
        card.style.opacity = distance > 2 ? "0" : String(1 - distance * 0.16);
        card.style.zIndex = String(20 - distance);
      });
      const current = cards[active];
      if (status && current) {
        status.textContent = "Showing " + current.getAttribute("data-streamer") + ", clip " + (active + 1) + " of " + cards.length;
      }
    }

    function step(direction) {
      active = (active + direction + cards.length) % cards.length;
      layoutFan();
    }

    function queue() {
      window.clearInterval(timer);
      if (reduceMotion || mobileQuery.matches) return;
      timer = window.setInterval(function () {
        if (fan.querySelector("iframe")) return;
        step(1);
      }, 3200);
    }

    document.getElementById("clip-prev").addEventListener("click", function () { step(-1); queue(); });
    document.getElementById("clip-next").addEventListener("click", function () { step(1); queue(); });
    mobileQuery.addEventListener("change", function () { layoutFan(); queue(); });
    layoutFan();
    queue();

    cards.forEach(function (card) {
      const image = card.querySelector("img");
      if (image) {
        image.addEventListener("error", function () { card.classList.add("is-fallback"); });
        if (image.complete && image.naturalWidth === 0) card.classList.add("is-fallback");
      }
      card.addEventListener("click", function (event) {
        if (card.querySelector("iframe")) return;
        if (event.target.closest("iframe")) return;
        const id = card.getAttribute("data-yt");
        const streamer = card.getAttribute("data-streamer");
        const frame = document.createElement("iframe");
        frame.src = "https://www.youtube-nocookie.com/embed/" + id + "?rel=0&modestbranding=1&mute=1&playsinline=1&autoplay=1";
        frame.title = streamer + " Short";
        frame.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share";
        frame.setAttribute("allowfullscreen", "");
        frame.referrerPolicy = "strict-origin-when-cross-origin";
        const button = card.querySelector(".clip-hit");
        if (button) button.replaceWith(frame);
        card.classList.add("is-playing");
      });
    });
  }

  const captionWord = document.getElementById("caption-word");
  const captionSub = document.getElementById("caption-sub");
  if (captionWord && captionSub) {
    const lines = [
      ["He forgot", "The joke lands late. The facecam sells the pause."],
      ["No way", "The play is on top. The face below is the caption."],
      ["Wait", "One second of quiet, then the punch-in."],
      ["Villain arc", "Dark grade, a shake, and a hook that sounds like a threat."],
      ["Say it again", "A podcast jumps to whoever just spoke."],
      ["Step two", "A tutorial shows the move, not the intro."],
      ["The crowd", "Sports zoom when the score actually changes."],
      ["Full frame", "IRL keeps the person. The street is the set."]
    ];
    let lineIndex = 0;
    if (!reduceMotion) {
      window.setInterval(function () {
        lineIndex = (lineIndex + 1) % lines.length;
        captionWord.textContent = lines[lineIndex][0];
        captionSub.textContent = lines[lineIndex][1];
      }, 2600);
    }
  }

  document.querySelectorAll(".lane").forEach(function (button) {
    button.addEventListener("click", function () {
      const dot = document.querySelector('.sample-dot[data-sample="' + button.getAttribute("data-sample") + '"]');
      const hero = document.getElementById("top");
      if (dot) dot.click();
      if (hero) hero.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" });
    });
  });
})();
