(function () {
  var SHAPES = ["logo", "phone", "play"];

  function reduceMotion() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function roundRect(g, x, y, w, h, r) {
    g.beginPath();
    if (g.roundRect) g.roundRect(x, y, w, h, r);
    else g.rect(x, y, w, h);
  }

  function drawShape(g, kind, w, h) {
    g.clearRect(0, 0, w, h);
    g.fillStyle = "#fff";
    g.strokeStyle = "#fff";
    g.lineCap = "round";
    g.lineJoin = "round";
    var cx = w / 2;
    var cy = h / 2;
    if (kind === "logo") {
      var bw = w * 0.42;
      var bh = h * 0.78;
      var x = cx - bw / 2;
      var y = cy - bh / 2;
      g.lineWidth = Math.max(10, w * 0.055);
      roundRect(g, x, y, bw, bh, bw * 0.16);
      g.stroke();
      g.beginPath();
      g.moveTo(x, y + bh * 0.62);
      g.lineTo(x + bw, y + bh * 0.62);
      g.stroke();
      g.fillRect(x + bw * 0.2, y + bh * 0.14, bw * 0.6, bh * 0.32);
      g.beginPath();
      g.arc(cx, y + bh * 0.8, bw * 0.12, 0, Math.PI * 2);
      g.fill();
    } else if (kind === "phone") {
      var pw = w * 0.42;
      var ph = h * 0.82;
      var px = cx - pw / 2;
      var py = cy - ph / 2;
      roundRect(g, px, py, pw, ph * 0.58, 18);
      g.fill();
      roundRect(g, px, py + ph * 0.66, pw, ph * 0.34, 18);
      g.fill();
    } else {
      var radius = Math.min(w, h) * 0.3;
      g.lineWidth = Math.max(10, radius * 0.18);
      g.beginPath();
      g.arc(cx, cy, radius, 0, Math.PI * 2);
      g.stroke();
      g.beginPath();
      g.moveTo(cx - radius * 0.28, cy - radius * 0.38);
      g.lineTo(cx - radius * 0.28, cy + radius * 0.38);
      g.lineTo(cx + radius * 0.42, cy);
      g.closePath();
      g.fill();
    }
  }

  function sample(kind, box) {
    var sw = 160;
    var sh = 220;
    var c = document.createElement("canvas");
    c.width = sw;
    c.height = sh;
    var g = c.getContext("2d", { willReadFrequently: true });
    drawShape(g, kind, sw, sh);
    var data = g.getImageData(0, 0, sw, sh).data;
    var pts = [];
    var step = 2;
    for (var y = 0; y < sh; y += step) {
      for (var x = 0; x < sw; x += step) {
        if (data[(y * sw + x) * 4 + 3] > 40) pts.push(x, y);
      }
    }
    var homes = new Float32Array(box.count * 2);
    var seeds = new Float32Array(box.count);
    var n = Math.max(1, pts.length / 2);
    for (var i = 0; i < box.count; i++) {
      var p = Math.floor((i / box.count) * n) % n;
      var sx = pts[p * 2] || sw / 2;
      var sy = pts[p * 2 + 1] || sh / 2;
      homes[i * 2] = box.cx + (sx - sw / 2) * (box.w / sw);
      homes[i * 2 + 1] = box.cy + (sy - sh / 2) * (box.h / sh);
      seeds[i] = (i * 17 % 100) / 100;
    }
    return { homes: homes, seeds: seeds };
  }

  function mount(canvas, options) {
    if (!canvas) return { destroy: function () {} };
    var host = (options && options.host) || canvas.parentElement || document.body;
    var anchor = options && options.anchor;
    var reduce = reduceMotion();
    var mobile = window.matchMedia("(max-width: 800px)").matches;
    var gl = canvas.getContext("webgl", { alpha: true, antialias: false, premultipliedAlpha: false });
    if (!gl) return mount2d(canvas, host, anchor, reduce, mobile);

    var vert = [
      "attribute vec2 a_pos;",
      "attribute float a_seed;",
      "uniform vec2 u_res;",
      "uniform float u_dpr;",
      "varying float v_seed;",
      "varying float v_h;",
      "void main(){",
      "vec2 clip=(a_pos/u_res)*2.0-1.0;",
      "clip.y*=-1.0;",
      "gl_Position=vec4(clip,0.0,1.0);",
      "gl_PointSize=(1.5+a_seed*2.4)*u_dpr;",
      "v_seed=a_seed;",
      "v_h=a_pos.y/u_res.y;",
      "}"
    ].join("");
    var frag = [
      "precision mediump float;",
      "varying float v_seed;",
      "varying float v_h;",
      "uniform float u_light;",
      "void main(){",
      "vec2 c=gl_PointCoord-0.5;",
      "if(dot(c,c)>0.22) discard;",
      "vec3 deep=vec3(0.62,0.45,0.24);",
      "vec3 pale=vec3(0.96,0.86,0.66);",
      "vec3 neon=vec3(1.0,0.72,0.38);",
      "vec3 sand=mix(deep,pale,v_seed);",
      "sand=mix(sand,neon,0.18*v_seed);",
      "float light=0.55+0.55*(1.0-gl_PointCoord.y)+0.15*sin(u_light+v_h*6.0);",
      "gl_FragColor=vec4(sand*light,0.92);",
      "}"
    ].join("");

    function shader(type, src) {
      var sh = gl.createShader(type);
      gl.shaderSource(sh, src);
      gl.compileShader(sh);
      return sh;
    }
    var program = gl.createProgram();
    gl.attachShader(program, shader(gl.VERTEX_SHADER, vert));
    gl.attachShader(program, shader(gl.FRAGMENT_SHADER, frag));
    gl.linkProgram(program);
    gl.useProgram(program);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

    var locPos = gl.getAttribLocation(program, "a_pos");
    var locSeed = gl.getAttribLocation(program, "a_seed");
    var locRes = gl.getUniformLocation(program, "u_res");
    var locDpr = gl.getUniformLocation(program, "u_dpr");
    var locLight = gl.getUniformLocation(program, "u_light");
    var posBuf = gl.createBuffer();
    var seedBuf = gl.createBuffer();

    var count = mobile ? 900 : 2800;
    var x, y, vx, vy, homes, seeds;
    var cssW = 1;
    var cssH = 1;
    var dpr = 1;
    var pointer = null;
    var pointerDown = false;
    var running = false;
    var raf = 0;
    var visible = true;
    var last = 0;
    var morphIn = 6400;
    var shapeIndex = 0;
    var light = 0;
    var observer = null;

    function box() {
      var rect = canvas.getBoundingClientRect();
      var target = anchor && anchor.getBoundingClientRect ? anchor.getBoundingClientRect() : null;
      var cx = cssW * 0.72;
      var cy = cssH * 0.5;
      var bw = Math.min(380, cssW * 0.36);
      var bh = Math.min(500, cssH * 0.64);
      if (target && rect.width) {
        cx = target.left - rect.left + target.width / 2;
        cy = target.top - rect.top + target.height / 2;
        bw = Math.max(200, Math.min(target.width * 1.2, cssW * 0.86));
        bh = Math.max(240, Math.min(target.height * 0.92, cssH * 0.9));
      }
      return { cx: cx, cy: cy, w: bw, h: bh, count: count };
    }

    function resize() {
      var rect = canvas.getBoundingClientRect();
      cssW = Math.max(1, rect.width);
      cssH = Math.max(1, rect.height);
      var lowEnd = (navigator.hardwareConcurrency || 8) <= 4 || (navigator.connection && navigator.connection.saveData);
      dpr = Math.min(window.devicePixelRatio || 1, mobile || lowEnd ? 1 : 1.5);
      canvas.width = Math.round(cssW * dpr);
      canvas.height = Math.round(cssH * dpr);
      gl.viewport(0, 0, canvas.width, canvas.height);
      var area = cssW * cssH;
      count = mobile || lowEnd
        ? Math.max(280, Math.min(640, Math.round(area / 520)))
        : Math.max(900, Math.min(2600, Math.round(area / 280)));
      var packed = sample(SHAPES[shapeIndex], box());
      homes = packed.homes;
      seeds = packed.seeds;
      if (!x || x.length !== count) {
        x = new Float32Array(count);
        y = new Float32Array(count);
        vx = new Float32Array(count);
        vy = new Float32Array(count);
        var b = box();
        for (var i = 0; i < count; i++) {
          x[i] = reduce ? homes[i * 2] : b.cx + (Math.random() - 0.5) * b.w;
          y[i] = reduce ? homes[i * 2 + 1] : b.cy + (Math.random() - 0.5) * b.h * 0.4;
        }
      }
      gl.bindBuffer(gl.ARRAY_BUFFER, seedBuf);
      gl.bufferData(gl.ARRAY_BUFFER, seeds, gl.STATIC_DRAW);
      draw();
    }

    var pos = new Float32Array(8);
    function draw() {
      gl.uniform2f(locRes, cssW, cssH);
      gl.uniform1f(locDpr, dpr);
      gl.uniform1f(locLight, light);
      if (pos.length !== count * 2) pos = new Float32Array(count * 2);
      for (var i = 0; i < count; i++) {
        pos[i * 2] = x[i];
        pos[i * 2 + 1] = y[i];
      }
      gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
      gl.bufferData(gl.ARRAY_BUFFER, pos, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(locPos);
      gl.vertexAttribPointer(locPos, 2, gl.FLOAT, false, 0, 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, seedBuf);
      gl.enableVertexAttribArray(locSeed);
      gl.vertexAttribPointer(locSeed, 1, gl.FLOAT, false, 0, 0);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.drawArrays(gl.POINTS, 0, count);
    }

    function frame(now) {
      if (!running) return;
      raf = window.requestAnimationFrame(frame);
      if (!last) last = now;
      var dt = Math.min(1.6, (now - last) / 16.67);
      last = now;
      light += 0.02 * dt;
      var wind = window.ClipSand ? window.ClipSand.wind : null;
      if (!reduce && !pointerDown) {
        morphIn -= dt * 16.67;
        if (morphIn <= 0) {
          morphIn = 6800;
          shapeIndex = (shapeIndex + 1) % SHAPES.length;
          var next = sample(SHAPES[shapeIndex], box());
          homes = next.homes;
        }
      }
      var px = pointer ? pointer.x : null;
      var py = pointer ? pointer.y : null;
      var radius = mobile ? 90 : 130;
      var wx = wind ? wind.x : 0;
      var wy = wind ? wind.y : 0;
      if (wind) {
        wind.x *= 0.9;
        wind.y *= 0.9;
      }
      for (var i = 0; i < count; i++) {
        var dxh = homes[i * 2] - x[i];
        var dyh = homes[i * 2 + 1] - y[i];
        var ax = dxh * 0.075 + wx;
        var ay = dyh * 0.075 + wy;
        var far = dxh * dxh + dyh * dyh;
        if (far > 140) ay += 0.28;
        if (px !== null) {
          var dx = x[i] - px;
          var dy = y[i] - py;
          var d2 = dx * dx + dy * dy;
          if (d2 < radius * radius && d2 > 0.4) {
            var dist = Math.sqrt(d2);
            var push = (1 - dist / radius) * (mobile ? 10 : 18);
            ax += (dx / dist) * push;
            ay += (dy / dist) * push;
          }
        }
        vx[i] = (vx[i] + ax * dt) * Math.pow(0.74, dt);
        vy[i] = (vy[i] + ay * dt) * Math.pow(0.74, dt);
        x[i] += vx[i] * dt;
        y[i] += vy[i] * dt;
      }
      draw();
    }

    function start() {
      if (running || reduce || !visible || document.hidden) return;
      running = true;
      last = 0;
      raf = window.requestAnimationFrame(frame);
    }
    function stop() {
      running = false;
      if (raf) window.cancelAnimationFrame(raf);
      raf = 0;
    }
    function point(event) {
      var rect = canvas.getBoundingClientRect();
      pointer = { x: event.clientX - rect.left, y: event.clientY - rect.top };
    }
    function onDown(event) { pointerDown = true; point(event); }
    function onMove(event) {
      if (event.pointerType === "touch" && !pointerDown) return;
      point(event);
    }
    function onUp() { pointerDown = false; pointer = null; }

    host.addEventListener("pointerdown", onDown);
    host.addEventListener("pointermove", onMove);
    host.addEventListener("pointerup", onUp);
    host.addEventListener("pointercancel", onUp);
    host.addEventListener("pointerleave", onUp);
    if ("IntersectionObserver" in window) {
      observer = new IntersectionObserver(function (entries) {
        visible = entries[0].isIntersecting;
        if (visible) start();
        else stop();
      }, { threshold: 0.02 });
      observer.observe(host);
    }
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) stop();
      else start();
    });
    var scrollTimer = 0;
    window.addEventListener("scroll", function () {
      stop();
      window.clearTimeout(scrollTimer);
      scrollTimer = window.setTimeout(start, 140);
    }, { passive: true });
    var resizeTimer = 0;
    window.addEventListener("resize", function () {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(resize, 140);
    });
    resize();
    if (reduce) draw();
    else start();
    return { destroy: function () { stop(); if (observer) observer.disconnect(); } };
  }

  function mount2d(canvas, host, anchor, reduce, mobile) {
    var ctx = canvas.getContext("2d");
    var count = mobile ? 700 : 1600;
    var x, y, vx, vy, homes;
    var cssW = 1;
    var cssH = 1;
    var running = false;
    var raf = 0;
    var visible = true;
    var pointer = null;
    var last = 0;
    var shapeIndex = 0;
    var morphIn = 6800;

    function box() {
      return { cx: cssW * 0.5, cy: cssH * 0.5, w: cssW * 0.5, h: cssH * 0.55, count: count };
    }
    function resize() {
      var rect = canvas.getBoundingClientRect();
      cssW = Math.max(1, rect.width);
      cssH = Math.max(1, rect.height);
      var dpr = Math.min(window.devicePixelRatio || 1, 1.25);
      canvas.width = Math.round(cssW * dpr);
      canvas.height = Math.round(cssH * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      var packed = sample(SHAPES[shapeIndex], box());
      homes = packed.homes;
      if (!x || x.length !== count) {
        x = new Float32Array(count);
        y = new Float32Array(count);
        vx = new Float32Array(count);
        vy = new Float32Array(count);
        for (var i = 0; i < count; i++) {
          x[i] = homes[i * 2];
          y[i] = homes[i * 2 + 1];
        }
      }
      paint();
    }
    function paint() {
      ctx.clearRect(0, 0, cssW, cssH);
      for (var i = 0; i < count; i++) {
        ctx.fillStyle = i % 3 === 0 ? "rgba(255,196,120,0.9)" : "rgba(228,196,150,0.85)";
        ctx.fillRect(x[i], y[i], 2, 2);
      }
    }
    function frame(now) {
      if (!running) return;
      raf = window.requestAnimationFrame(frame);
      if (!last) last = now;
      var dt = Math.min(1.6, (now - last) / 16.67);
      last = now;
      if (!pointer) {
        morphIn -= dt * 16.67;
        if (morphIn <= 0) {
          morphIn = 6800;
          shapeIndex = (shapeIndex + 1) % SHAPES.length;
          homes = sample(SHAPES[shapeIndex], box()).homes;
        }
      }
      for (var i = 0; i < count; i++) {
        vx[i] = (vx[i] + (homes[i * 2] - x[i]) * 0.08 * dt) * 0.76;
        vy[i] = (vy[i] + (homes[i * 2 + 1] - y[i]) * 0.08 * dt) * 0.76;
        x[i] += vx[i];
        y[i] += vy[i];
      }
      paint();
    }
    function start() {
      if (running || reduce || !visible) return;
      running = true;
      raf = window.requestAnimationFrame(frame);
    }
    function stop() {
      running = false;
      if (raf) window.cancelAnimationFrame(raf);
    }
    host.addEventListener("pointermove", function (event) {
      var rect = canvas.getBoundingClientRect();
      pointer = { x: event.clientX - rect.left, y: event.clientY - rect.top };
    });
    host.addEventListener("pointerleave", function () { pointer = null; });
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) {
        visible = entries[0].isIntersecting;
        if (visible) start();
        else stop();
      }).observe(host);
    }
    resize();
    if (!reduce) start();
    return { destroy: stop };
  }

  function attachTilt(selector) {
    if (reduceMotion() || window.matchMedia("(pointer: coarse)").matches) return;
    document.querySelectorAll(selector).forEach(function (card) {
      card.classList.add("tilt");
      card.addEventListener("pointermove", function (event) {
        if (event.pointerType !== "mouse") return;
        var rect = card.getBoundingClientRect();
        var px = (event.clientX - rect.left) / rect.width - 0.5;
        var py = (event.clientY - rect.top) / rect.height - 0.5;
        card.style.setProperty("--ry", (px * 7).toFixed(2) + "deg");
        card.style.setProperty("--rx", (-py * 7).toFixed(2) + "deg");
      });
      card.addEventListener("pointerleave", function () {
        card.style.setProperty("--ry", "0deg");
        card.style.setProperty("--rx", "0deg");
      });
    });
  }

  window.ClipSand = { wind: { x: 0, y: 0 } };
  window.ClipParticles = { mount: mount, attachTilt: attachTilt };
})();
