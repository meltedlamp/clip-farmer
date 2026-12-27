(function () {
  var canvas = document.getElementById("backscreen");
  if (!canvas || !canvas.getContext) return;

  var ctx = canvas.getContext("2d", { alpha: false });
  if (!ctx) return;

  var reduceMq = window.matchMedia("(prefers-reduced-motion: reduce)");
  var reduce = reduceMq.matches;
  var mobileMq = window.matchMedia("(max-width: 800px)");

  var PURPLE = "#b14cff";
  var PINK = "#ff4fa3";
  var INK = "#0b0a10";
  var CARD_BG = "#16141f";
  var CARD_EDGE = "rgba(177, 76, 255, 0.18)";

  var KINDS = [
    { kind: "game", title: "Ranked night", live: true, viewers: "12.4k", dur: "LIVE" },
    { kind: "podcast", title: "Late lobby", live: true, viewers: "3.1k", dur: "LIVE" },
    { kind: "irl", title: "Night walk", live: true, viewers: "8.8k", dur: "LIVE" },
    { kind: "vod", title: "Boss retry", live: false, viewers: "41k", dur: "1:12:08" },
    { kind: "chat", title: "Just chatting", live: true, viewers: "6.2k", dur: "LIVE" },
    { kind: "game", title: "Clutch round", live: false, viewers: "19k", dur: "48:21" },
    { kind: "sport", title: "Final whistle", live: true, viewers: "22k", dur: "LIVE" },
    { kind: "tutorial", title: "Build along", live: false, viewers: "9.4k", dur: "22:04" },
    { kind: "podcast", title: "Two mics", live: false, viewers: "15k", dur: "1:04:33" },
    { kind: "irl", title: "Street cam", live: true, viewers: "4.7k", dur: "LIVE" },
    { kind: "game", title: "No facecam", live: false, viewers: "27k", dur: "36:50" },
    { kind: "chat", title: "Queue talk", live: true, viewers: "2.4k", dur: "LIVE" }
  ];

  var cssW = 1;
  var cssH = 1;
  var dpr = 1;
  var running = false;
  var raf = 0;
  var last = 0;
  var time = 0;
  var visible = true;
  var observer = null;

  var cols = [];
  var cards = [];
  var cardW = 168;
  var cardH = 94;
  var gap = 10;
  var thumbs = [];

  var gecko = null;
  var clips = [];
  var particles = [];
  var eaten = {};
  var huntWait = 1.15;

  function clamp(v, a, b) {
    return Math.max(a, Math.min(b, v));
  }
  function lerp(a, b, t) {
    return a + (b - a) * t;
  }
  function hypot(x, y) {
    return Math.sqrt(x * x + y * y);
  }
  function angDiff(a, b) {
    var d = b - a;
    while (d > Math.PI) d -= Math.PI * 2;
    while (d < -Math.PI) d += Math.PI * 2;
    return d;
  }
  function rand(seed) {
    var x = Math.sin(seed * 127.1 + 311.7) * 43758.5453;
    return x - Math.floor(x);
  }

  function roundRect(g, x, y, w, h, r) {
    var rr = Math.min(r, w / 2, h / 2);
    g.beginPath();
    if (g.roundRect) g.roundRect(x, y, w, h, rr);
    else {
      g.moveTo(x + rr, y);
      g.arcTo(x + w, y, x + w, y + h, rr);
      g.arcTo(x + w, y + h, x, y + h, rr);
      g.arcTo(x, y + h, x, y, rr);
      g.arcTo(x, y, x + w, y, rr);
      g.closePath();
    }
  }

  function makeThumb(spec, w, h) {
    var c = document.createElement("canvas");
    c.width = Math.round(w * 2);
    c.height = Math.round(h * 2);
    var g = c.getContext("2d");
    g.scale(2, 2);
    g.fillStyle = CARD_BG;
    roundRect(g, 0, 0, w, h, 8);
    g.fill();

    var pad = 7;
    var tw = w - pad * 2;
    var th = h - 28;
    g.save();
    roundRect(g, pad, pad, tw, th, 5);
    g.clip();
    g.fillStyle = "#12101a";
    g.fillRect(pad, pad, tw, th);

    if (spec.kind === "game") {
      g.fillStyle = "#1c1830";
      g.fillRect(pad, pad, tw, th);
      g.fillStyle = "rgba(177,76,255,0.22)";
      for (var i = 0; i < 7; i++) {
        var bh = 10 + ((i * 17) % 28);
        g.fillRect(pad + 8 + i * 16, pad + th - 8 - bh, 10, bh);
      }
      g.fillStyle = "rgba(255,79,163,0.55)";
      g.fillRect(pad + tw - 28, pad + 8, 18, 14);
    } else if (spec.kind === "podcast") {
      g.fillStyle = "#14121c";
      g.fillRect(pad, pad, tw, th);
      g.strokeStyle = "rgba(177,76,255,0.7)";
      g.lineWidth = 1.4;
      g.beginPath();
      for (var x = 0; x < tw; x++) {
        var yy = pad + th * 0.55 + Math.sin(x * 0.18) * 8 + Math.sin(x * 0.41) * 3;
        if (x === 0) g.moveTo(pad + x, yy);
        else g.lineTo(pad + x, yy);
      }
      g.stroke();
      g.fillStyle = "rgba(255,79,163,0.35)";
      g.beginPath();
      g.arc(pad + 22, pad + th - 16, 8, 0, Math.PI * 2);
      g.arc(pad + tw - 22, pad + th - 16, 8, 0, Math.PI * 2);
      g.fill();
    } else if (spec.kind === "irl") {
      g.fillStyle = "#10141c";
      g.fillRect(pad, pad, tw, th);
      g.fillStyle = "rgba(255,255,255,0.08)";
      g.fillRect(pad + tw * 0.38, pad + 10, tw * 0.24, th - 18);
      g.fillStyle = "rgba(177,76,255,0.4)";
      g.beginPath();
      g.arc(pad + tw * 0.5, pad + 22, 7, 0, Math.PI * 2);
      g.fill();
      g.fillRect(pad + tw * 0.42, pad + 32, tw * 0.16, 18);
    } else if (spec.kind === "chat") {
      g.fillStyle = "#121018";
      g.fillRect(pad, pad, tw, th);
      for (var b = 0; b < 4; b++) {
        g.fillStyle = b % 2 ? "rgba(177,76,255,0.28)" : "rgba(255,79,163,0.22)";
        roundRect(g, pad + 8, pad + 8 + b * 11, 28 + (b * 13) % 40, 7, 3);
        g.fill();
      }
      g.fillStyle = "rgba(255,255,255,0.12)";
      g.fillRect(pad + tw - 34, pad + th - 28, 24, 20);
    } else if (spec.kind === "sport") {
      g.fillStyle = "#10160f";
      g.fillRect(pad, pad, tw, th);
      g.strokeStyle = "rgba(177,76,255,0.35)";
      g.strokeRect(pad + 10, pad + 8, tw - 20, th - 16);
      g.beginPath();
      g.arc(pad + tw / 2, pad + th / 2, 12, 0, Math.PI * 2);
      g.stroke();
      g.fillStyle = "rgba(255,79,163,0.45)";
      g.beginPath();
      g.arc(pad + tw * 0.62, pad + th * 0.42, 4, 0, Math.PI * 2);
      g.fill();
    } else if (spec.kind === "tutorial") {
      g.fillStyle = "#14141c";
      g.fillRect(pad, pad, tw, th);
      g.fillStyle = "rgba(255,255,255,0.1)";
      g.fillRect(pad + 8, pad + 10, tw * 0.55, 6);
      g.fillRect(pad + 8, pad + 22, tw * 0.4, 6);
      g.fillStyle = "rgba(177,76,255,0.45)";
      g.fillRect(pad + 8, pad + 34, tw * 0.48, 6);
      g.fillStyle = "rgba(255,255,255,0.1)";
      g.fillRect(pad + tw - 32, pad + th - 26, 22, 16);
    } else {
      g.fillStyle = "#13111b";
      g.fillRect(pad, pad, tw, th);
      g.strokeStyle = "rgba(255,79,163,0.4)";
      g.beginPath();
      g.moveTo(pad + 10, pad + th - 12);
      g.lineTo(pad + tw * 0.4, pad + 16);
      g.lineTo(pad + tw - 12, pad + th * 0.55);
      g.stroke();
    }
    g.restore();

    if (spec.live) {
      g.fillStyle = PINK;
      roundRect(g, pad + 4, pad + 4, 28, 11, 3);
      g.fill();
      g.fillStyle = "#fff";
      g.font = "700 7px Inter, sans-serif";
      g.fillText("LIVE", pad + 8, pad + 12.5);
    }
    g.fillStyle = "rgba(8,7,12,0.72)";
    roundRect(g, w - pad - 34, pad + 4, 30, 11, 3);
    g.fill();
    g.fillStyle = "#efeaf6";
    g.font = "600 7px Inter, sans-serif";
    g.fillText(spec.dur, w - pad - 30, pad + 12.5);

    g.fillStyle = "#d9d2e6";
    g.font = "600 9px Inter, sans-serif";
    g.fillText(spec.title, pad, h - 10);
    g.fillStyle = "#8d849c";
    g.font = "500 8px Inter, sans-serif";
    g.fillText(spec.viewers, w - pad - 28, h - 10);

    g.strokeStyle = CARD_EDGE;
    g.lineWidth = 1;
    roundRect(g, 0.5, 0.5, w - 1, h - 1, 8);
    g.stroke();
    return c;
  }

  function layout() {
    var mobile = mobileMq.matches;
    cardW = mobile ? 132 : 168;
    cardH = mobile ? 76 : 94;
    gap = mobile ? 8 : 10;
    var colW = cardW + gap;
    var count = Math.max(3, Math.ceil(cssW / colW) + 1);
    var rows = Math.ceil(cssH / (cardH + gap)) + 3;
    cols = [];
    cards = [];
    thumbs = KINDS.map(function (spec) {
      return makeThumb(spec, cardW, cardH);
    });
    for (var c = 0; c < count; c++) {
      var speed = (mobile ? 11 : 15) + (c % 3) * 2.4;
      var dir = c % 2 === 0 ? 1 : -1;
      cols.push({
        x: c * colW - (c % 2) * 18,
        y: (c * 37) % (cardH + gap),
        speed: speed * dir,
        rows: rows
      });
      for (var r = 0; r < rows; r++) {
        var specIndex = (c * 5 + r * 3) % KINDS.length;
        cards.push({
          id: c + ":" + r,
          col: c,
          row: r,
          spec: specIndex,
          eaten: 0,
          flash: 0
        });
      }
    }
  }

  function cardPos(card) {
    var col = cols[card.col];
    var stride = cardH + gap;
    var span = col.rows * stride;
    var y = col.y + card.row * stride;
    y = ((y % span) + span) % span - stride;
    return { x: col.x, y: y, w: cardW, h: cardH };
  }

  function makeGecko() {
    var n = 16;
    var scale = mobileMq.matches ? 1.05 : 1.62;
    var spacing = 12.5 * scale;
    var x = cssW * (mobileMq.matches ? 0.78 : 0.74);
    var y = Math.min(cssH * 0.28, mobileMq.matches ? 168 : 250);
    var heading = -0.35;
    var spine = [];
    for (var i = 0; i < n; i++) {
      spine.push({
        x: x - Math.cos(heading) * spacing * i,
        y: y - Math.sin(heading) * spacing * i
      });
    }
    var legs = [
      { side: 1, idx: 3, pair: 0 },
      { side: -1, idx: 3, pair: 1 },
      { side: 1, idx: 8, pair: 1 },
      { side: -1, idx: 8, pair: 0 }
    ].map(function (leg) {
      return {
        side: leg.side,
        idx: leg.idx,
        pair: leg.pair,
        footX: 0,
        footY: 0,
        plantX: 0,
        plantY: 0,
        swing: 0,
        fromX: 0,
        fromY: 0,
        toX: 0,
        toY: 0
      };
    });
    return {
      n: n,
      scale: scale,
      spacing: spacing,
      spine: spine,
      heading: heading,
      look: heading,
      speed: 34 * scale,
      dist: 0,
      state: "wander",
      target: null,
      tongue: 0,
      eatT: 0,
      wanderT: 0,
      legs: legs,
      mouthX: x,
      mouthY: y
    };
  }

  function bodyWidth(i, n, scale) {
    var t = i / (n - 1);
    var w;
    if (t < 0.12) w = 10;
    else if (t < 0.28) w = 17;
    else if (t < 0.55) w = 21;
    else if (t < 0.72) w = 15;
    else w = 10 * (1 - (t - 0.72) / 0.28) + 2.2;
    return w * scale;
  }

  function posedSpine() {
    var g = gecko;
    var out = [];
    for (var i = 0; i < g.n; i++) {
      var prev = g.spine[Math.max(0, i - 1)];
      var next = g.spine[Math.min(g.n - 1, i + 1)];
      var tx = next.x - prev.x;
      var ty = next.y - prev.y;
      var len = hypot(tx, ty) || 1;
      var nx = -ty / len;
      var ny = tx / len;
      var amp = (i === 0 ? 0.25 : 1) * 3.1 * g.scale * (0.3 + 0.7 * (i / g.n));
      var wave = Math.sin(time * 3.1 - i * 0.55) * amp;
      if (g.state === "lock" || g.state === "strike") wave *= 0.25;
      out.push({ x: g.spine[i].x + nx * wave, y: g.spine[i].y + ny * wave, nx: nx, ny: ny, tx: tx / len, ty: ty / len });
    }
    return out;
  }

  function shoulderOf(pose, leg) {
    var p = pose[leg.idx];
    var w = bodyWidth(leg.idx, gecko.n, gecko.scale) + 2;
    return { x: p.x + p.nx * w * leg.side, y: p.y + p.ny * w * leg.side };
  }

  function plantTarget(pose, leg) {
    var sh = shoulderOf(pose, leg);
    var reach = 28 * gecko.scale;
    var ahead = 10 * gecko.scale;
    return {
      x: sh.x + pose[leg.idx].tx * ahead + pose[leg.idx].nx * reach * leg.side,
      y: sh.y + pose[leg.idx].ty * ahead + pose[leg.idx].ny * reach * leg.side
    };
  }

  function solveIk(sx, sy, fx, fy, l1, l2, bend) {
    var dx = fx - sx;
    var dy = fy - sy;
    var d = clamp(hypot(dx, dy), 0.001, l1 + l2 - 0.2);
    var nx = dx / (hypot(dx, dy) || 1);
    var ny = dy / (hypot(dx, dy) || 1);
    var a = (l1 * l1 - l2 * l2 + d * d) / (2 * d);
    var h = Math.sqrt(Math.max(0, l1 * l1 - a * a));
    return {
      x: sx + nx * a + -ny * h * bend,
      y: sy + ny * a + nx * h * bend
    };
  }

  function updateLegs(dt, pose) {
    var g = gecko;
    var stride = 28 * g.scale;
    for (var i = 0; i < g.legs.length; i++) {
      var leg = g.legs[i];
      var phase = (g.dist / stride + leg.pair * 0.5) % 1;
      var target = plantTarget(pose, leg);
      if (leg.footX === 0 && leg.footY === 0) {
        leg.footX = target.x;
        leg.footY = target.y;
        leg.plantX = target.x;
        leg.plantY = target.y;
      }
      if (phase > 0.58) {
        if (leg.swing <= 0) {
          leg.fromX = leg.footX;
          leg.fromY = leg.footY;
          leg.toX = target.x + pose[0].tx * 8 * g.scale;
          leg.toY = target.y + pose[0].ty * 8 * g.scale;
        }
        leg.swing = clamp((phase - 0.58) / 0.42, 0, 1);
        var s = leg.swing * leg.swing * (3 - 2 * leg.swing);
        var lift = Math.sin(s * Math.PI) * 7 * g.scale;
        leg.footX = lerp(leg.fromX, leg.toX, s);
        leg.footY = lerp(leg.fromY, leg.toY, s) - lift;
      } else {
        if (leg.swing > 0) {
          leg.plantX = leg.footX;
          leg.plantY = leg.footY;
        }
        leg.swing = 0;
        leg.footX = leg.plantX;
        leg.footY = leg.plantY;
      }
    }
  }

  function stageBox() {
    var stage = document.querySelector(".hero-stage");
    if (!stage) return null;
    var a = canvas.getBoundingClientRect();
    var b = stage.getBoundingClientRect();
    return { x: b.left - a.left, y: b.top - a.top, w: b.width, h: b.height };
  }

  function coveredByStage(x, y) {
    var box = stageBox();
    if (!box) return false;
    return x > box.x - 12 && x < box.x + box.w + 12 && y > box.y - 8 && y < box.y + box.h + 8;
  }

  function visibleCards() {
    var list = [];
    for (var i = 0; i < cards.length; i++) {
      var card = cards[i];
      if (card.eaten > 0.85) continue;
      var p = cardPos(card);
      if (p.y + p.h < -10 || p.y > cssH + 10) continue;
      if (p.x + p.w < 0 || p.x > cssW) continue;
      list.push({ card: card, pos: p, cx: p.x + p.w / 2, cy: p.y + p.h / 2 });
    }
    return list;
  }

  function pickTarget() {
    var list = visibleCards();
    if (!list.length) return null;
    var g = gecko;
    var best = null;
    var bestScore = 1e9;
    for (var i = 0; i < list.length; i++) {
      var item = list[i];
      var dx = item.cx - g.spine[0].x;
      var dy = item.cy - g.spine[0].y;
      var d = hypot(dx, dy);
      var score = d + (item.cx < cssW * 0.28 ? 90 : 0) + (item.cy > Math.min(cssH * 0.62, 620) ? 140 : 0) + (coveredByStage(item.cx, item.cy) ? 260 : 0);
      if (score < bestScore && d > 40) {
        bestScore = score;
        best = item;
      }
    }
    return best;
  }

  function spawnClips(x, y) {
    var count = Math.random() > 0.45 ? 2 : 1;
    var box = stageBox();
    if (box && coveredByStage(x, y)) {
      y = Math.max(70, box.y - 36);
      x = clamp(x, box.x + 24, Math.min(cssW - 40, box.x + box.w - 24));
    }
    for (var i = 0; i < count; i++) {
      clips.push({
        x: x + (i === 0 ? -16 : 22),
        y: y - 8,
        vx: (i === 0 ? -18 : 22) + (Math.random() - 0.5) * 8,
        vy: -46 - Math.random() * 18,
        life: 0,
        max: 1.85,
        dur: i === 0 ? "0:24" : "0:18",
        rot: (i === 0 ? -0.08 : 0.1)
      });
    }
  }

  function burst(cardPosBox, mx, my) {
    var n = mobileMq.matches ? 18 : 28;
    for (var i = 0; i < n; i++) {
      var px = cardPosBox.x + Math.random() * cardPosBox.w;
      var py = cardPosBox.y + Math.random() * cardPosBox.h;
      particles.push({
        x: px,
        y: py,
        tx: mx,
        ty: my,
        life: 0,
        max: 0.45 + Math.random() * 0.25,
        hue: Math.random() > 0.5 ? PINK : PURPLE
      });
    }
  }

  function updateGecko(dt) {
    var g = gecko;
    var head = g.spine[0];
    g.wanderT += dt;
    huntWait -= dt;

    if (g.state === "wander" && huntWait <= 0) {
      var t = pickTarget();
      if (t) {
        g.target = t;
        g.state = "stalk";
      } else {
        huntWait = 0.8;
      }
    }

    var desired = g.heading;
    var speed = g.speed;
    if (g.state === "stalk" && g.target) {
      var live = null;
      var vis = visibleCards();
      for (var i = 0; i < vis.length; i++) {
        if (vis[i].card.id === g.target.card.id) live = vis[i];
      }
      if (!live) {
        g.state = "wander";
        g.target = null;
        huntWait = 1.4;
      } else {
        g.target = live;
        desired = Math.atan2(live.cy - head.y, live.cx - head.x);
        var dist = hypot(live.cx - head.x, live.cy - head.y);
        speed = dist > 90 ? g.speed * 1.35 : g.speed * 0.7;
        if (dist < 52 * g.scale) {
          g.state = "lock";
          g.eatT = 0;
        }
      }
    } else if (g.state === "lock") {
      speed = g.speed * 0.18;
      if (g.target) desired = Math.atan2(g.target.cy - head.y, g.target.cx - head.x);
      g.eatT += dt;
      if (g.eatT > 0.38) {
        g.state = "strike";
        g.tongue = 0;
        g.eatT = 0;
      }
    } else if (g.state === "strike") {
      speed = 0;
      g.eatT += dt;
      g.tongue = g.eatT < 0.12 ? g.eatT / 0.12 : g.eatT < 0.28 ? 1 : Math.max(0, 1 - (g.eatT - 0.28) / 0.16);
      if (g.eatT > 0.16 && g.target && g.target.card.eaten === 0) {
        g.target.card.eaten = 0.001;
        g.target.card.flash = 1;
        burst(g.target.pos, g.mouthX, g.mouthY);
      }
      if (g.eatT > 0.48) {
        if (g.target) spawnClips(g.target.cx, g.target.cy);
        g.state = "wander";
        g.target = null;
        g.tongue = 0;
        huntWait = 3.6 + Math.random() * 1.8;
      }
    } else {
      desired = g.heading + Math.sin(g.wanderT * 0.55) * 0.55 + Math.sin(g.wanderT * 0.21) * 0.25;
      var margin = 70 * g.scale;
      if (head.x < margin) desired = 0.1;
      if (head.x > cssW - margin) desired = Math.PI - 0.1;
      if (head.y < margin) desired = Math.PI / 2;
      if (head.y > cssH - margin) desired = -Math.PI / 2;
    }

    g.heading += angDiff(g.heading, desired) * Math.min(1, dt * (g.state === "wander" ? 1.6 : 3.4));
    var lookTarget = g.target ? Math.atan2(g.target.cy - head.y, g.target.cx - head.x) : g.heading;
    g.look += angDiff(g.look, lookTarget) * Math.min(1, dt * 6);

    head.x += Math.cos(g.heading) * speed * dt;
    head.y += Math.sin(g.heading) * speed * dt;
    g.dist += speed * dt;

    for (var s = 1; s < g.n; s++) {
      var a = g.spine[s - 1];
      var b = g.spine[s];
      var dx = a.x - b.x;
      var dy = a.y - b.y;
      var d = hypot(dx, dy) || 1;
      b.x = a.x - (dx / d) * g.spacing;
      b.y = a.y - (dy / d) * g.spacing;
    }

    var pose = posedSpine();
    g.mouthX = pose[0].x + Math.cos(g.look) * 18 * g.scale;
    g.mouthY = pose[0].y + Math.sin(g.look) * 18 * g.scale;
    updateLegs(dt, pose);
    return pose;
  }

  function drawCard(card) {
    var p = cardPos(card);
    if (p.y + p.h < -20 || p.y > cssH + 20) return;
    var eatenAmt = card.eaten;
    ctx.save();
    if (eatenAmt > 0) {
      var k = clamp(eatenAmt, 0, 1);
      ctx.globalAlpha = 1 - k * 0.92;
      ctx.translate(p.x + p.w / 2, p.y + p.h / 2);
      ctx.scale(1 - k * 0.35, 1 - k * 0.55);
      ctx.translate(-(p.x + p.w / 2), -(p.y + p.h / 2));
      if (card.flash > 0) {
        ctx.shadowColor = PINK;
        ctx.shadowBlur = 18 * card.flash;
      }
    }
    ctx.drawImage(thumbs[card.spec], p.x, p.y, p.w, p.h);
    if (eatenAmt > 0 && eatenAmt < 1) {
      ctx.globalAlpha = 0.35 * (1 - eatenAmt);
      ctx.fillStyle = Math.sin(time * 40) > 0 ? PINK : PURPLE;
      ctx.fillRect(p.x, p.y + ((time * 90) % p.h), p.w, 3);
    }
    ctx.restore();
  }

  function drawGrid() {
    ctx.fillStyle = INK;
    ctx.fillRect(0, 0, cssW, cssH);
    for (var i = 0; i < cards.length; i++) drawCard(cards[i]);
  }

  function drawLimb(x1, y1, x2, y2, width) {
    ctx.strokeStyle = "#4a3f5e";
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
    ctx.strokeStyle = "rgba(196, 120, 255, 0.55)";
    ctx.lineWidth = Math.max(1, width * 0.28);
    ctx.stroke();
  }

  function drawGecko(pose) {
    var g = gecko;
    var i;
    ctx.save();
    ctx.lineJoin = "round";
    ctx.lineCap = "round";

    ctx.save();
    ctx.globalAlpha = 0.28;
    ctx.fillStyle = "#05040a";
    for (i = 0; i < g.n; i++) {
      ctx.beginPath();
      ctx.ellipse(pose[i].x + 3, pose[i].y + 5, bodyWidth(i, g.n, g.scale) * 1.05, bodyWidth(i, g.n, g.scale) * 0.82, Math.atan2(pose[i].ty, pose[i].tx), 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();

    for (i = g.n - 1; i >= 0; i--) {
      var rw = bodyWidth(i, g.n, g.scale) + 1.7 * g.scale;
      var rang = Math.atan2(pose[i].ty, pose[i].tx);
      ctx.beginPath();
      ctx.ellipse(pose[i].x, pose[i].y, rw * 1.08, rw * 0.92, rang, 0, Math.PI * 2);
      ctx.fillStyle = i > g.n * 0.62 ? "rgba(255, 79, 163, 0.42)" : "rgba(177, 76, 255, 0.58)";
      ctx.fill();
    }

    for (i = g.n - 1; i >= 0; i--) {
      var w = bodyWidth(i, g.n, g.scale);
      var ang = Math.atan2(pose[i].ty, pose[i].tx);
      ctx.beginPath();
      ctx.ellipse(pose[i].x, pose[i].y, w * 1.08, w * 0.92, ang, 0, Math.PI * 2);
      ctx.fillStyle = i > g.n * 0.7 ? "#2a2336" : "#43385a";
      ctx.fill();
    }

    ctx.fillStyle = "rgba(232, 214, 255, 0.1)";
    for (i = 2; i < g.n - 3; i += 2) {
      ctx.beginPath();
      ctx.ellipse(pose[i].x, pose[i].y, 2.6 * g.scale, 1.5 * g.scale, Math.atan2(pose[i].ty, pose[i].tx), 0, Math.PI * 2);
      ctx.fill();
    }

    for (i = 0; i < g.legs.length; i++) {
      var leg = g.legs[i];
      var sh = shoulderOf(pose, leg);
      var elbow = solveIk(sh.x, sh.y, leg.footX, leg.footY, 14 * g.scale, 15 * g.scale, leg.side);
      drawLimb(sh.x, sh.y, elbow.x, elbow.y, 5.4 * g.scale);
      drawLimb(elbow.x, elbow.y, leg.footX, leg.footY, 4.4 * g.scale);
      ctx.fillStyle = "#4a3f5e";
      ctx.beginPath();
      ctx.ellipse(leg.footX, leg.footY, 4.6 * g.scale, 3 * g.scale, Math.atan2(leg.footY - elbow.y, leg.footX - elbow.x), 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "rgba(255, 79, 163, 0.75)";
      ctx.lineWidth = 1;
      ctx.stroke();
    }

    var hx = pose[0].x;
    var hy = pose[0].y;
    ctx.save();
    ctx.translate(hx, hy);
    ctx.rotate(g.look);
    ctx.beginPath();
    ctx.moveTo(18 * g.scale, 0);
    ctx.quadraticCurveTo(12 * g.scale, -11 * g.scale, -2 * g.scale, -9 * g.scale);
    ctx.quadraticCurveTo(-12 * g.scale, -6 * g.scale, -10 * g.scale, 0);
    ctx.quadraticCurveTo(-12 * g.scale, 6 * g.scale, -2 * g.scale, 9 * g.scale);
    ctx.quadraticCurveTo(12 * g.scale, 11 * g.scale, 18 * g.scale, 0);
    ctx.closePath();
    ctx.fillStyle = "#4a3d62";
    ctx.fill();
    ctx.strokeStyle = "rgba(214, 146, 255, 0.95)";
    ctx.lineWidth = 1.6 * g.scale;
    ctx.stroke();
    ctx.fillStyle = "#0b0910";
    ctx.beginPath();
    ctx.ellipse(4.5 * g.scale, -6.2 * g.scale, 3.1 * g.scale, 2.6 * g.scale, 0, 0, Math.PI * 2);
    ctx.ellipse(4.5 * g.scale, 6.2 * g.scale, 3.1 * g.scale, 2.6 * g.scale, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#f6f0ff";
    ctx.beginPath();
    ctx.arc(5.4 * g.scale, -6.2 * g.scale, 1.05 * g.scale, 0, Math.PI * 2);
    ctx.arc(5.4 * g.scale, 6.2 * g.scale, 1.05 * g.scale, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    if (g.tongue > 0.02 && g.target) {
      var mx = g.mouthX;
      var my = g.mouthY;
      var tx = lerp(mx, g.target.cx, g.tongue);
      var ty = lerp(my, g.target.cy, g.tongue);
      ctx.strokeStyle = PINK;
      ctx.lineWidth = 3.1 * g.scale;
      ctx.shadowColor = PURPLE;
      ctx.shadowBlur = 16;
      ctx.beginPath();
      ctx.moveTo(mx, my);
      ctx.quadraticCurveTo((mx + tx) / 2, (my + ty) / 2 - 10, tx, ty);
      ctx.stroke();
      ctx.shadowBlur = 0;
      ctx.fillStyle = PINK;
      ctx.beginPath();
      ctx.ellipse(tx, ty, 4.2 * g.scale, 2.6 * g.scale, Math.atan2(ty - my, tx - mx), 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  function drawClips() {
    for (var i = 0; i < clips.length; i++) {
      var c = clips[i];
      var t = c.life / c.max;
      var alpha = t < 0.15 ? t / 0.15 : 1 - (t - 0.15) / 0.85;
      var w = 64;
      var h = 114;
      ctx.save();
      ctx.globalAlpha = clamp(alpha, 0, 1);
      ctx.translate(c.x, c.y);
      ctx.rotate(c.rot);
      ctx.shadowColor = "rgba(177,76,255,0.55)";
      ctx.shadowBlur = 16;
      roundRect(ctx, -w / 2, -h / 2, w, h, 8);
      ctx.fillStyle = "#1c1528";
      ctx.fill();
      ctx.shadowBlur = 0;
      ctx.strokeStyle = "#ff7ac0";
      ctx.lineWidth = 1.6;
      ctx.stroke();
      ctx.fillStyle = "rgba(177,76,255,0.25)";
      ctx.fillRect(-w / 2 + 5, -h / 2 + 5, w - 10, h * 0.42);
      ctx.fillStyle = "rgba(255,79,163,0.22)";
      ctx.fillRect(-w / 2 + 5, -h / 2 + 8 + h * 0.42, w - 10, h * 0.28);
      ctx.fillStyle = "#fff";
      ctx.beginPath();
      ctx.moveTo(-4, -4);
      ctx.lineTo(-4, 6);
      ctx.lineTo(6, 1);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = "rgba(8,7,12,0.75)";
      roundRect(ctx, w / 2 - 26, h / 2 - 16, 22, 11, 3);
      ctx.fill();
      ctx.fillStyle = "#f6f1ff";
      ctx.font = "600 8px Inter, sans-serif";
      ctx.fillText(c.dur, w / 2 - 23, h / 2 - 8);
      ctx.restore();
    }
  }

  function drawParticles() {
    for (var i = 0; i < particles.length; i++) {
      var p = particles[i];
      var t = p.life / p.max;
      ctx.globalAlpha = 1 - t;
      ctx.fillStyle = p.hue;
      ctx.fillRect(p.x, p.y, 2.2, 2.2);
    }
    ctx.globalAlpha = 1;
  }

  function stepCards(dt) {
    for (var c = 0; c < cols.length; c++) cols[c].y += cols[c].speed * dt;
    for (var i = 0; i < cards.length; i++) {
      var card = cards[i];
      if (card.flash > 0) card.flash = Math.max(0, card.flash - dt * 2.4);
      if (card.eaten > 0 && card.eaten < 1) card.eaten = Math.min(1, card.eaten + dt * 1.8);
      if (card.eaten >= 1) {
        var p = cardPos(card);
        if (p.y > cssH + 40 || p.y + p.h < -40) {
          card.eaten = 0;
          card.spec = (card.spec + 3) % KINDS.length;
        }
      }
    }
  }

  function stepFx(dt) {
    for (var i = clips.length - 1; i >= 0; i--) {
      var c = clips[i];
      c.life += dt;
      c.x += c.vx * dt;
      c.y += c.vy * dt;
      c.vy -= 8 * dt;
      if (c.life >= c.max) clips.splice(i, 1);
    }
    for (var j = particles.length - 1; j >= 0; j--) {
      var p = particles[j];
      p.life += dt;
      var t = clamp(p.life / p.max, 0, 1);
      p.x = lerp(p.x, p.tx, 0.12 + t * 0.2);
      p.y = lerp(p.y, p.ty, 0.12 + t * 0.2);
      if (p.life >= p.max) particles.splice(j, 1);
    }
  }

  function paint(pose) {
    drawGrid();
    drawParticles();
    drawGecko(pose);
    drawClips();
  }

  function staticPose() {
    gecko = makeGecko();
    var pose = posedSpine();
    updateLegs(0.016, pose);
    paint(pose);
  }

  function frame(now) {
    if (!running) return;
    raf = window.requestAnimationFrame(frame);
    if (!last) last = now;
    var dt = Math.min(0.033, (now - last) / 1000);
    last = now;
    time += dt;
    stepCards(dt);
    var pose = updateGecko(dt);
    stepFx(dt);
    paint(pose);
  }

  function resize() {
    var rect = canvas.getBoundingClientRect();
    cssW = Math.max(1, rect.width);
    cssH = Math.max(1, rect.height);
    var low = (navigator.hardwareConcurrency || 8) <= 4;
    dpr = Math.min(window.devicePixelRatio || 1, mobileMq.matches || low ? 1.25 : 1.75);
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    layout();
    gecko = makeGecko();
    clips = [];
    particles = [];
    if (reduce) staticPose();
    else paint(posedSpine());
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

  if ("IntersectionObserver" in window) {
    observer = new IntersectionObserver(function (entries) {
      visible = entries[0].isIntersecting;
      if (visible) start();
      else stop();
    }, { threshold: 0.02 });
    observer.observe(canvas.parentElement || canvas);
  }
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) stop();
    else start();
  });
  if (reduceMq.addEventListener) {
    reduceMq.addEventListener("change", function () {
      reduce = reduceMq.matches;
      if (reduce) {
        stop();
        staticPose();
      } else start();
    });
  }
  var resizeTimer = 0;
  window.addEventListener("resize", function () {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(resize, 120);
  });

  resize();
  if (reduce) staticPose();
  else start();
})();
