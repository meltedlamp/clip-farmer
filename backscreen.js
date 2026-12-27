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

  var STREAMS = [
    { file: "media/streams/01-ishowspeed.webp", creator: "IShowSpeed", title: "Playing GTA 6 early access", live: false, viewers: "72M", dur: "23:44:29" },
    { file: "media/streams/02-ishowspeed.webp", creator: "IShowSpeed", title: "Playing GTA 6 right now", live: false, viewers: "39M", dur: "21:56:49" },
    { file: "media/streams/03-ishowspeed.webp", creator: "IShowSpeed", title: "Reacting to Ronaldo and Zelda", live: false, viewers: "4.6M", dur: "7:35:34" },
    { file: "media/streams/04-kaicenat.webp", creator: "Kai Cenat", title: "30 Days: The Kai Cenat Documentary", live: false, viewers: "2.7M", dur: "54:38" },
    { file: "media/streams/05-kaicenat.webp", creator: "Kai Cenat", title: "Streamer University Los Angeles", live: false, viewers: "2.1M", dur: "43:45" },
    { file: "media/streams/06-xqc.webp", creator: "xQc", title: "CS2, but it's VALORANT...", live: false, viewers: "3.4K", dur: "15:05" },
    { file: "media/streams/19-xqc.webp", creator: "xQc", title: "Pop flash on Mirage CS2", live: false, viewers: "6.3K", dur: "3:47" },
    { file: "media/streams/07-nickeh30.webp", creator: "NickEh30", title: "Official Fortnite stream 24/7", live: true, viewers: "85", dur: "LIVE" },
    { file: "media/streams/08-nickeh30.webp", creator: "NickEh30", title: "NickEh30 plays Marvel's Wolverine", live: false, viewers: "264K", dur: "11:57:05" },
    { file: "media/streams/09-ludwig.webp", creator: "Ludwig", title: "FAST 53 charity stream", live: false, viewers: "1.1M", dur: "23:48:47" },
    { file: "media/streams/10-ludwig.webp", creator: "Ludwig", title: "FAST 53 charity stream, day 2", live: false, viewers: "995K", dur: "23:19:14" },
    { file: "media/streams/11-sypherpk.webp", creator: "SypherPK", title: "GTA 6 gameplay with Mandy", live: false, viewers: "25K", dur: "1:19:33" },
    { file: "media/streams/12-sypherpk.webp", creator: "SypherPK", title: "Reacting to every Fortnite trailer", live: false, viewers: "14M", dur: "59:27" },
    { file: "media/streams/13-jynxzi.webp", creator: "Jynxzi", title: "12 hours of the new Siege season", live: false, viewers: "1.1M", dur: "11:55:00" },
    { file: "media/streams/14-jynxzi.webp", creator: "Jynxzi", title: "Wild Wednesday stream", live: false, viewers: "963K", dur: "8:00:13" },
    { file: "media/streams/15-caseoh.webp", creator: "CaseOh", title: "My neighbor has a dark secret", live: false, viewers: "2.5M", dur: "2:55:00" },
    { file: "media/streams/16-caseoh.webp", creator: "CaseOh", title: "Cooking with CaseOh", live: false, viewers: "2M", dur: "2:20:46" },
    { file: "media/streams/17-karl.webp", creator: "Karl", title: "$100 every day you survive", live: false, viewers: "10M", dur: "1:03:29" },
    { file: "media/streams/18-karl.webp", creator: "Karl", title: "1000 hunters vs Minecraft players", live: false, viewers: "20M", dur: "53:46" }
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
  var imagesReady = 0;

  var cols = [];
  var cards = [];
  var cardW = 188;
  var cardH = 112;
  var gap = 10;
  var images = [];

  var spider = null;
  var clips = [];
  var particles = [];
  var shards = [];
  var huntWait = 2.4;

  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function hypot(x, y) { return Math.sqrt(x * x + y * y); }
  function angDiff(a, b) {
    var d = b - a;
    while (d > Math.PI) d -= Math.PI * 2;
    while (d < -Math.PI) d += Math.PI * 2;
    return d;
  }
  function smooth(t) { return t * t * (3 - 2 * t); }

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

  function loadImages() {
    images = STREAMS.map(function (spec, i) {
      var img = new Image();
      img.decoding = "async";
      img.onload = function () {
        imagesReady += 1;
        if (imagesReady >= STREAMS.length) paint();
      };
      img.onerror = function () {
        imagesReady += 1;
        if (imagesReady >= STREAMS.length) paint();
      };
      img.src = spec.file;
      return img;
    });
  }

  function coverDraw(g, img, x, y, w, h, pan) {
    if (!img || !img.naturalWidth) {
      g.fillStyle = "#16121c";
      g.fillRect(x, y, w, h);
      return;
    }
    var ir = img.naturalWidth / img.naturalHeight;
    var r = w / h;
    var sw, sh, sx, sy;
    if (ir > r) {
      sh = img.naturalHeight;
      sw = sh * r;
      sx = (img.naturalWidth - sw) * (0.5 + pan * 0.08);
      sy = 0;
    } else {
      sw = img.naturalWidth;
      sh = sw / r;
      sx = 0;
      sy = (img.naturalHeight - sh) * (0.42 + pan * 0.06);
    }
    g.drawImage(img, sx, sy, sw, sh, x, y, w, h);
  }

  function cropPortrait(g, img, x, y, w, h) {
    if (!img || !img.naturalWidth) {
      g.fillStyle = "#16121c";
      g.fillRect(x, y, w, h);
      return;
    }
    var srcH = img.naturalHeight;
    var srcW = srcH * (w / h);
    if (srcW > img.naturalWidth) {
      srcW = img.naturalWidth;
      srcH = srcW * (h / w);
    }
    var sx = (img.naturalWidth - srcW) * 0.5;
    var sy = (img.naturalHeight - srcH) * 0.38;
    g.drawImage(img, sx, sy, srcW, srcH, x, y, w, h);
  }

  function layout() {
    var mobile = mobileMq.matches;
    cardW = mobile ? 158 : 204;
    cardH = mobile ? 108 : 128;
    gap = mobile ? 8 : 10;
    var colW = cardW + gap;
    var count = Math.max(3, Math.ceil(cssW / colW) + 1);
    var rows = Math.ceil(cssH / (cardH + gap)) + 3;
    cols = [];
    cards = [];
    for (var c = 0; c < count; c++) {
      cols.push({
        x: c * colW - (c % 2) * 16,
        y: (c * 41) % (cardH + gap),
        speed: ((mobile ? 7 : 9) + (c % 3) * 1.4) * (c % 2 === 0 ? 1 : -1),
        rows: rows
      });
      for (var r = 0; r < rows; r++) {
        cards.push({
          id: c + ":" + r,
          col: c,
          row: r,
          spec: (c * 5 + r * 3) % STREAMS.length,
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

  function columnAt(x) {
    var best = cols[0];
    var bestD = 1e9;
    for (var i = 0; i < cols.length; i++) {
      var col = cols[i];
      if (x >= col.x && x <= col.x + cardW) return col;
      var d = Math.abs(x - (col.x + cardW * 0.5));
      if (d < bestD) {
        bestD = d;
        best = col;
      }
    }
    return best;
  }

  function makeLegs() {
    // Signed angles are relative to heading: negative is the left flank, positive the right.
    // Groups are the two alternating tetrapods: L1 R2 L3 R4, then R1 L2 R3 L4.
    var bases = [
      { side: -1, ang: -0.62, reach: 34, group: 0, phase: 0.05 },
      { side: 1, ang: 0.62, reach: 34, group: 1, phase: 0.05 },
      { side: -1, ang: -1.18, reach: 41, group: 1, phase: 0.03 },
      { side: 1, ang: 1.18, reach: 41, group: 0, phase: 0.03 },
      { side: -1, ang: -1.92, reach: 41, group: 0, phase: 0.015 },
      { side: 1, ang: 1.92, reach: 41, group: 1, phase: 0.015 },
      { side: -1, ang: -2.52, reach: 34, group: 1, phase: 0 },
      { side: 1, ang: 2.52, reach: 34, group: 0, phase: 0 }
    ];
    var legs = [];
    for (var i = 0; i < 8; i++) {
      legs.push({
        side: bases[i].side,
        ang: bases[i].ang,
        reach: bases[i].reach,
        group: bases[i].group,
        phase: bases[i].phase,
        footX: 0,
        footY: 0,
        plantX: 0,
        plantY: 0,
        fromX: 0,
        fromY: 0,
        toX: 0,
        toY: 0,
        swing: 0,
        lift: 0,
        delay: 0,
        planted: true,
        swinging: false,
        ready: false,
        col: 0
      });
    }
    return legs;
  }

  function viewH() {
    var top = canvas.getBoundingClientRect().top;
    var visible = (window.innerHeight || cssH) - Math.max(0, top) - 10;
    return Math.max(320, Math.min(cssH, visible));
  }

  function edgePose(edge) {
    var h = viewH();
    if (edge === 0) return { x: cssW * (0.28 + Math.random() * 0.5), y: -18, heading: Math.PI / 2 };
    if (edge === 1) return { x: cssW + 18, y: h * (0.18 + Math.random() * 0.42), heading: Math.PI };
    if (edge === 2) return { x: cssW * (0.34 + Math.random() * 0.46), y: h + 18, heading: -Math.PI / 2 };
    return { x: -18, y: h * (0.18 + Math.random() * 0.42), heading: 0 };
  }

  function makeSpider(entryEdge) {
    var scale = mobileMq.matches ? 1.62 : 2.72;
    var edge = entryEdge == null ? Math.floor(Math.random() * 4) : entryEdge;
    var pose = edgePose(edge);
    return {
      scale: scale,
      x: pose.x,
      y: pose.y,
      heading: pose.heading,
      look: pose.heading,
      speed: (mobileMq.matches ? 28 : 44),
      state: "enter",
      target: null,
      silk: 0,
      eatT: 0,
      pounce: false,
      wanderT: 0,
      pauseT: 0,
      roamT: 0,
      roamX: pose.x,
      roamY: pose.y,
      roamPick: 0,
      exitEdge: -1,
      entryEdge: edge,
      turn: 0,
      tilt: 0,
      bob: 0,
      shift: 0,
      settle: 0,
      fidget: 0.8,
      pauseCool: 0,
      stepCool: 0.16,
      stalkT: 0,
      swingGroup: -1,
      nextGroup: 0,
      legs: makeLegs(),
      mouthX: pose.x,
      mouthY: pose.y
    };
  }

  function bodyPose() {
    var s = spider;
    var shift = s.shift || 0;
    return {
      x: s.x + Math.cos(s.heading + Math.PI / 2) * shift,
      y: s.y + Math.sin(s.heading + Math.PI / 2) * shift - (s.bob || 0)
    };
  }

  function legAngle(leg) {
    return spider.heading + leg.ang;
  }

  function hipOf(leg) {
    var s = spider;
    var pose = bodyPose();
    var ang = legAngle(leg);
    var dist = 9.6 * s.scale;
    var along = Math.abs(leg.ang) < 1.5 ? 5.4 : -2.1;
    return {
      x: pose.x + Math.cos(s.heading) * along * s.scale + Math.cos(ang) * dist,
      y: pose.y + Math.sin(s.heading) * along * s.scale + Math.sin(ang) * dist
    };
  }

  function plantTarget(leg) {
    var s = spider;
    var hip = hipOf(leg);
    var ang = legAngle(leg);
    var lead = s.state === "strike" ? 9 : s.state === "lock" ? 4 : 6;
    var turnBias = clamp(s.turn, -1.4, 1.4) * leg.side * 4.6;
    return {
      x: hip.x + Math.cos(ang) * leg.reach * s.scale + Math.cos(s.heading) * lead * s.scale * 0.15 + Math.cos(s.heading + Math.PI / 2) * turnBias * s.scale * 0.08,
      y: hip.y + Math.sin(ang) * leg.reach * s.scale + Math.sin(s.heading) * lead * s.scale * 0.15 + Math.sin(s.heading + Math.PI / 2) * turnBias * s.scale * 0.08
    };
  }

  function solveIk(sx, sy, fx, fy, l1, l2, bend) {
    var dx = fx - sx;
    var dy = fy - sy;
    var raw = hypot(dx, dy) || 1;
    var d = clamp(raw, 0.001, l1 + l2 - 0.2);
    var nx = dx / raw;
    var ny = dy / raw;
    var a = (l1 * l1 - l2 * l2 + d * d) / (2 * d);
    var h = Math.sqrt(Math.max(0, l1 * l1 - a * a));
    return { x: sx + nx * a + -ny * h * bend, y: sy + ny * a + nx * h * bend };
  }

  function groupPlanted(group) {
    for (var i = 0; i < spider.legs.length; i++) {
      if (spider.legs[i].group === group && !spider.legs[i].planted) return false;
    }
    return true;
  }

  function gripSurface(leg, dt) {
    var col = cols[leg.col] || columnAt(leg.footX);
    if (!col) return;
    leg.footX = leg.plantX;
    leg.footY = leg.plantY + col.speed * dt;
    leg.plantY = leg.footY;
  }

  function rememberColumn(leg, x) {
    var col = columnAt(x);
    leg.col = col ? cols.indexOf(col) : 0;
  }

  function overstretched(group) {
    var s = spider;
    var limit = 52 * s.scale;
    for (var i = 0; i < s.legs.length; i++) {
      var leg = s.legs[i];
      if (leg.group !== group || !leg.planted) continue;
      var hip = hipOf(leg);
      if (hypot(leg.footX - hip.x, leg.footY - hip.y) > limit) return true;
      if (leg.footY < -28 || leg.footY > viewH() + 28) return true;
    }
    return false;
  }

  function groupNeed(group) {
    var s = spider;
    var worst = 0;
    for (var i = 0; i < s.legs.length; i++) {
      var leg = s.legs[i];
      if (leg.group !== group) continue;
      var target = plantTarget(leg);
      var dist = hypot(leg.footX - target.x, leg.footY - target.y);
      if (dist > worst) worst = dist;
    }
    return worst;
  }

  function beginSwing(group) {
    var s = spider;
    s.swingGroup = group;
    s.settle = 0;
    for (var i = 0; i < s.legs.length; i++) {
      var leg = s.legs[i];
      if (leg.group !== group) continue;
      var target = plantTarget(leg);
      var lead = s.state === "strike" ? 8 : 12;
      var reach = Math.abs(s.turn) > 0.45 ? (leg.side * s.turn > 0 ? 0.82 : 1.1) : 1;
      leg.delay = (leg.phase || 0) * (s.state === "strike" ? 0.4 : 1);
      leg.swing = 0;
      leg.lift = 0;
      leg.swinging = true;
      leg.fromX = leg.footX;
      leg.fromY = leg.footY;
      leg.toX = target.x + Math.cos(s.heading) * lead * s.scale * 0.22 * reach;
      leg.toY = target.y + Math.sin(s.heading) * lead * s.scale * 0.22 * reach;
      rememberColumn(leg, leg.toX);
    }
  }

  function beginLegSwing(leg) {
    var s = spider;
    var target = plantTarget(leg);
    s.swingGroup = leg.group;
    s.settle = 0;
    for (var i = 0; i < s.legs.length; i++) {
      if (s.legs[i].group === leg.group && s.legs[i] !== leg) {
        s.legs[i].delay = 99;
        s.legs[i].swing = 1;
        s.legs[i].lift = 0;
        s.legs[i].swinging = false;
      }
    }
    leg.delay = 0;
    leg.swing = 0.001;
    leg.lift = 0;
    leg.swinging = true;
    leg.planted = false;
    leg.fromX = leg.footX;
    leg.fromY = leg.footY;
    leg.toX = target.x;
    leg.toY = target.y;
    rememberColumn(leg, leg.toX);
  }

  function needyPlantedLeg() {
    var s = spider;
    var worst = null;
    var worstD = 11 * s.scale;
    for (var i = 0; i < s.legs.length; i++) {
      var leg = s.legs[i];
      if (!leg.planted) continue;
      var target = plantTarget(leg);
      var dist = hypot(leg.footX - target.x, leg.footY - target.y);
      if (dist > worstD) {
        worstD = dist;
        worst = leg;
      }
    }
    return worst;
  }

  function updateLegs(dt) {
    var s = spider;
    var i, leg, col, target;
    s.stepCool = Math.max(0, s.stepCool - dt);
    s.settle = Math.max(0, (s.settle || 0) - dt);

    for (i = 0; i < s.legs.length; i++) {
      leg = s.legs[i];
      if (!leg.ready) {
        target = plantTarget(leg);
        leg.footX = target.x;
        leg.footY = target.y;
        leg.plantX = target.x;
        leg.plantY = target.y;
        rememberColumn(leg, target.x);
        leg.ready = true;
      }
      if (leg.planted) gripSurface(leg, dt);
    }

    if (s.swingGroup >= 0) {
      var done = true;
      var swingDur = s.state === "strike" ? 0.24 : 0.44;
      var peak = 0;
      for (i = 0; i < s.legs.length; i++) {
        leg = s.legs[i];
        if (leg.group !== s.swingGroup || !leg.swinging) continue;
        col = cols[leg.col] || columnAt(leg.toX);
        if (col) leg.toY += col.speed * dt;
        if (leg.delay > 0) {
          leg.delay -= dt;
          done = false;
          continue;
        }
        if (leg.planted) {
          leg.planted = false;
          leg.fromX = leg.footX;
          leg.fromY = leg.footY;
          leg.swing = 0;
        }
        leg.swing = clamp(leg.swing + dt / swingDur, 0, 1);
        var t = smooth(leg.swing);
        var arc = Math.sin(t * Math.PI);
        leg.lift = arc;
        if (arc > peak) peak = arc;
        var dx = leg.toX - leg.fromX;
        var dy = leg.toY - leg.fromY;
        var len = hypot(dx, dy) || 1;
        var swingArc = arc * 3.6 * s.scale;
        leg.footX = lerp(leg.fromX, leg.toX, t) + (-dy / len) * leg.side * swingArc;
        leg.footY = lerp(leg.fromY, leg.toY, t) + (dx / len) * leg.side * swingArc - arc * 3.8 * s.scale;
        if (leg.swing < 1) done = false;
        else {
          leg.planted = true;
          leg.swinging = false;
          leg.lift = 0;
          leg.swing = 0;
          leg.delay = 0;
          leg.plantX = leg.toX;
          leg.plantY = leg.toY;
          leg.footX = leg.toX;
          leg.footY = leg.toY;
          rememberColumn(leg, leg.toX);
        }
      }
      s.bob = peak * 1.85 * s.scale;
      if (done) {
        s.nextGroup = 1 - s.swingGroup;
        s.swingGroup = -1;
        s.bob = 0;
        s.stepCool = 0.12 + Math.random() * 0.07;
        s.settle = 0.34 + Math.random() * 0.16;
        s.fidget = 0.72 + Math.random() * 0.36;
      }
      return;
    }

    s.bob = lerp(s.bob || 0, s.settle > 0 ? -0.48 * s.scale : 0, Math.min(1, dt * 7));
    s.fidget = Math.max(0, (s.fidget || 0) - dt);
    if (s.settle > 0 && !overstretched(0) && !overstretched(1)) return;

    var stride = (s.state === "pause" || s.state === "lock" ? 15 : 11) * s.scale;
    if (Math.abs(s.turn) > 0.55) stride *= 0.72;
    var first = s.nextGroup;
    var second = 1 - first;
    var order = [first, second];
    for (var g = 0; g < 2; g++) {
      var group = order[g];
      if (!groupPlanted(group) || !groupPlanted(1 - group)) continue;
      if (overstretched(group) || (s.stepCool <= 0 && groupNeed(group) > stride)) {
        beginSwing(group);
        return;
      }
    }
    if (s.fidget <= 0 && (s.state === "pause" || s.state === "lock")) {
      var needy = needyPlantedLeg();
      if (needy) beginLegSwing(needy);
    }
  }

  function stageBox() {
    var stage = document.querySelector(".hero-stage");
    if (!stage) return null;
    var a = canvas.getBoundingClientRect();
    var b = stage.getBoundingClientRect();
    return { x: b.left - a.left, y: b.top - a.top, w: b.width, h: b.height };
  }

  function copyBox() {
    var copy = document.querySelector(".hero-copy");
    if (!copy) return null;
    var a = canvas.getBoundingClientRect();
    var b = copy.getBoundingClientRect();
    return { x: b.left - a.left, y: b.top - a.top, w: b.width, h: b.height };
  }

  function coveredByStage(x, y) {
    var box = stageBox();
    if (!box) return false;
    return x > box.x - 12 && x < box.x + box.w + 12 && y > box.y - 8 && y < box.y + box.h + 8;
  }

  function coveredByCopy(x, y) {
    var box = copyBox();
    if (!box) return false;
    return x > box.x - 8 && x < box.x + box.w + 8 && y > box.y - 8 && y < box.y + box.h + 8;
  }

  function pickRoamPoint(s) {
    var h = viewH();
    var inset = mobileMq.matches ? 78 : 108;
    var minTravel = mobileMq.matches ? 120 : 190;
    var x = s.x;
    var y = s.y;
    for (var i = 0; i < 10; i++) {
      x = inset + Math.random() * Math.max(80, cssW - inset * 2);
      y = inset + Math.random() * Math.max(80, h - inset * 2);
      if (hypot(x - s.x, y - s.y) >= minTravel && !coveredByCopy(x, y) && x > cssW * 0.4) break;
    }
    s.roamX = x;
    s.roamY = y;
    s.roamPick = 5.2 + Math.random() * 3.4;
  }

  function visibleCards() {
    var list = [];
    for (var i = 0; i < cards.length; i++) {
      var card = cards[i];
      if (card.eaten > 0.85) continue;
      var p = cardPos(card);
      if (p.y + p.h < -10 || p.y > viewH() + 10 || p.x + p.w < 0 || p.x > cssW) continue;
      list.push({ card: card, pos: p, cx: p.x + p.w / 2, cy: p.y + p.h / 2 });
    }
    return list;
  }

  function pickTarget() {
    var list = visibleCards();
    var best = null;
    var bestScore = 1e9;
    for (var i = 0; i < list.length; i++) {
      var item = list[i];
      var d = hypot(item.cx - spider.x, item.cy - spider.y);
      var score = d + (coveredByCopy(item.cx, item.cy) ? 160 : 0) + (coveredByStage(item.cx, item.cy) ? 90 : 0) + (item.cx < cssW * 0.46 ? 70 : 0);
      if (score < bestScore && d > 28) {
        bestScore = score;
        best = item;
      }
    }
    return best;
  }

  function spawnClips(x, y, specIndex) {
    var count = Math.random() > 0.35 ? 2 : 1;
    y = clamp(y - 24, 90, viewH() - 90);
    x = clamp(x, 70, cssW - 70);
    for (var i = 0; i < count; i++) {
      clips.push({
        x: x + (i === 0 ? -30 : 32),
        y: y - 16,
        vx: i === 0 ? -10 : 12,
        vy: -28 - Math.random() * 8,
        life: 0,
        max: 3.1,
        dur: i === 0 ? "0:24" : "0:18",
        rot: i === 0 ? -0.06 : 0.08,
        spec: specIndex
      });
    }
  }

  function burst(box, mx, my) {
    var n = mobileMq.matches ? 18 : 28;
    for (var i = 0; i < n; i++) {
      particles.push({
        x: box.x + Math.random() * box.w,
        y: box.y + Math.random() * box.h,
        tx: mx,
        ty: my,
        life: 0,
        max: 0.48 + Math.random() * 0.28,
        hue: Math.random() > 0.5 ? PINK : PURPLE
      });
    }
    for (var s = 0; s < 7; s++) {
      shards.push({
        x: box.x + box.w * 0.5,
        y: box.y + box.h * 0.5,
        vx: (Math.random() - 0.5) * 54,
        vy: (Math.random() - 0.5) * 42,
        rot: Math.random() * Math.PI,
        life: 0,
        max: 0.42 + Math.random() * 0.16,
        w: 8 + Math.random() * 10,
        h: 5 + Math.random() * 7,
        spec: spider.target ? spider.target.card.spec : 0
      });
    }
  }

  function offscreen(s) {
    return s.x < -70 || s.x > cssW + 70 || s.y < -70 || s.y > viewH() + 70;
  }

  function beginExit(s) {
    var edge = Math.floor(Math.random() * 4);
    if (edge === s.entryEdge) edge = (edge + 1 + Math.floor(Math.random() * 3)) % 4;
    s.exitEdge = edge;
    s.state = "exit";
    s.target = null;
  }

  function exitHeading(s) {
    if (s.exitEdge === 0) return -Math.PI / 2;
    if (s.exitEdge === 1) return 0;
    if (s.exitEdge === 2) return Math.PI / 2;
    return Math.PI;
  }

  function updateSpider(dt) {
    var s = spider;
    s.wanderT += dt;
    s.roamT += dt;
    huntWait -= dt;

    if (s.state === "enter" && s.x > 52 && s.x < cssW - 52 && s.y > 52 && s.y < viewH() - 52) {
      s.state = "pause";
      s.pauseT = 0.28 + Math.random() * 0.22;
      pickRoamPoint(s);
    }

    if (s.state === "wander" && huntWait <= 0) {
      var t = pickTarget();
      if (t) {
        s.target = t;
        s.state = "stalk";
        s.stalkT = 0;
        s.pounce = Math.random() > 0.58;
      } else huntWait = 1.1;
    }

    if ((s.state === "wander" || s.state === "pause") && s.roamT > 14 && Math.random() < dt * 0.16) {
      beginExit(s);
    }

    var desired = s.heading;
    var speed = s.speed;
    var turnRate = 0.72;

    s.pauseCool = Math.max(0, (s.pauseCool || 0) - dt);

    if (s.state === "pause") {
      speed = 0;
      s.pauseT -= dt;
      desired = s.heading + Math.sin(s.wanderT * 0.35) * 0.08;
      if (s.pauseT <= 0) {
        s.state = "wander";
        s.pauseCool = 2.6 + Math.random() * 1.4;
      }
    } else if (s.state === "enter") {
      speed = s.speed * 0.92;
      desired = s.heading;
      turnRate = 0.55;
    } else if (s.state === "exit") {
      speed = s.speed * 0.88;
      desired = exitHeading(s);
      turnRate = 0.6;
      if (offscreen(s)) {
        var next = (s.exitEdge + 1 + Math.floor(Math.random() * 3)) % 4;
        spider = makeSpider(next);
        updateLegs(0);
        return;
      }
    } else if (s.state === "stalk" && s.target) {
      var live = null;
      var vis = visibleCards();
      for (var i = 0; i < vis.length; i++) if (vis[i].card.id === s.target.card.id) live = vis[i];
      if (!live) {
        s.state = "wander";
        s.target = null;
        huntWait = 1.6;
      } else {
        s.target = live;
        s.stalkT = (s.stalkT || 0) + dt;
        desired = Math.atan2(live.cy - s.y, live.cx - s.x);
        var dist = hypot(live.cx - s.x, live.cy - s.y);
        speed = dist > 120 ? s.speed * 1.05 : s.speed * 0.84;
        turnRate = 0.95;
        if (s.stalkT > 4.8) {
          var nearer = pickTarget();
          if (nearer) s.target = nearer;
          s.stalkT = 0;
        }
        if (dist < 54 * s.scale * 0.42) {
          s.state = "lock";
          s.eatT = 0;
          s.stalkT = 0;
        }
      }
    } else if (s.state === "lock") {
      speed = 0;
      turnRate = 1.05;
      if (s.target) desired = Math.atan2(s.target.cy - s.y, s.target.cx - s.x);
      s.eatT += dt;
      if (s.eatT > 0.55) {
        s.state = "strike";
        s.silk = 0;
        s.eatT = 0;
      }
    } else if (s.state === "strike") {
      speed = s.pounce ? s.speed * 1.65 : 0;
      turnRate = 1.4;
      if (s.target) desired = Math.atan2(s.target.cy - s.y, s.target.cx - s.x);
      s.eatT += dt;
      if (!s.pounce) s.silk = s.eatT < 0.16 ? s.eatT / 0.16 : s.eatT < 0.34 ? 1 : Math.max(0, 1 - (s.eatT - 0.34) / 0.14);
      if (s.eatT > 0.18 && s.target && s.target.card.eaten === 0) {
        s.target.card.eaten = 0.001;
        s.target.card.flash = 1;
        burst(s.target.pos, s.mouthX, s.mouthY);
      }
      if (s.eatT > 0.5) {
        if (s.target) spawnClips(s.target.cx, s.target.cy, s.target.card.spec);
        s.state = "pause";
        s.pauseT = 0.85;
        s.target = null;
        s.silk = 0;
        huntWait = 4.6 + Math.random() * 1.8;
      }
    } else {
      s.roamPick -= dt;
      if (s.roamPick <= 0 || hypot(s.roamX - s.x, s.roamY - s.y) < 46) pickRoamPoint(s);
      desired = Math.atan2(s.roamY - s.y, s.roamX - s.x);
      speed = s.speed;
      turnRate = 0.58;
      if (s.pauseCool <= 0 && s.wanderT > 3.4 && Math.sin(s.wanderT * 0.27) > 0.94) {
        s.state = "pause";
        s.pauseT = 0.42 + Math.random() * 0.38;
      }
      if (s.x < 86) desired = 0.12;
      if (s.x > cssW - 86) desired = Math.PI - 0.12;
      if (s.y < 86) desired = Math.PI / 2;
      if (s.y > viewH() - 92) desired = -Math.PI / 2;
    }

    var before = s.heading;
    s.heading += angDiff(s.heading, desired) * Math.min(1, dt * turnRate);
    s.turn = lerp(s.turn || 0, angDiff(before, s.heading) / Math.max(dt, 0.001), Math.min(1, dt * 5));
    var swingLean = 0;
    if (s.swingGroup >= 0) swingLean = (s.swingGroup === 0 ? -1 : 1) * 0.045;
    s.tilt = lerp(s.tilt, clamp(s.turn * 0.09, -0.2, 0.2) + swingLean + (s.state === "strike" ? 0.11 : s.state === "lock" ? 0.05 : 0), Math.min(1, dt * 2.8));
    var shiftTarget = 0;
    if (s.swingGroup >= 0) shiftTarget = (s.swingGroup === 0 ? 2.15 : -2.15) * s.scale;
    else if (Math.abs(s.turn) > 0.2) shiftTarget = clamp(s.turn, -1.2, 1.2) * 1.08 * s.scale;
    if (s.state === "strike") shiftTarget += 1.55 * s.scale;
    if (s.state === "lock") shiftTarget += 0.55 * s.scale;
    s.shift = lerp(s.shift || 0, shiftTarget, Math.min(1, dt * 4.4));
    var lookTarget = s.target ? Math.atan2(s.target.cy - s.y, s.target.cx - s.x) : s.heading;
    s.look += angDiff(s.look, lookTarget) * Math.min(1, dt * 1.6);
    if (s.settle > 0) {
      if (s.state === "enter" || s.state === "exit") speed *= 0.9;
      else if (s.state === "stalk" || s.state === "strike") speed *= 0.42;
      else speed *= 0.04;
    }
    else if (s.swingGroup >= 0) speed *= 0.92;
    else if (overstretched(0) || overstretched(1)) speed *= 0.42;
    s.x += Math.cos(s.heading) * speed * dt;
    s.y += Math.sin(s.heading) * speed * dt;
    s.mouthX = s.x + Math.cos(s.look) * 18 * s.scale;
    s.mouthY = s.y + Math.sin(s.look) * 18 * s.scale;
    updateLegs(dt);
  }

  function drawCard(card) {
    var p = cardPos(card);
    if (p.y + p.h < -20 || p.y > cssH + 20 || p.x + p.w < -20 || p.x > cssW + 20) return;
    var spec = STREAMS[card.spec];
    var img = images[card.spec];
    var thumbH = p.h - 34;
    ctx.save();
    if (card.eaten > 0) {
      var k = clamp(card.eaten, 0, 1);
      ctx.globalAlpha = 1 - k * 0.94;
      ctx.translate(p.x + p.w / 2, p.y + p.h / 2);
      ctx.scale(1 - k * 0.28, 1 - k * 0.46);
      ctx.translate(-(p.x + p.w / 2), -(p.y + p.h / 2));
      if (card.flash > 0) {
        ctx.shadowColor = PINK;
        ctx.shadowBlur = 16 * card.flash;
      }
    }
    roundRect(ctx, p.x, p.y, p.w, p.h, 8);
    ctx.fillStyle = "#100e16";
    ctx.fill();
    ctx.save();
    roundRect(ctx, p.x + 4, p.y + 4, p.w - 8, thumbH, 5);
    ctx.clip();
    var pan = Math.sin(time * 0.18 + card.row * 0.7 + card.col);
    coverDraw(ctx, img, p.x + 4, p.y + 4, p.w - 8, thumbH, pan);
    var shade = ctx.createLinearGradient(p.x, p.y + thumbH - 18, p.x, p.y + thumbH + 4);
    shade.addColorStop(0, "rgba(0,0,0,0)");
    shade.addColorStop(1, "rgba(0,0,0,0.38)");
    ctx.fillStyle = shade;
    ctx.fillRect(p.x + 4, p.y + 4, p.w - 8, thumbH);
    ctx.restore();

    if (spec.live) {
      var pulse = 0.72 + Math.sin(time * 3.2 + card.row) * 0.28;
      ctx.fillStyle = "rgba(255,61,122," + pulse.toFixed(3) + ")";
      roundRect(ctx, p.x + 9, p.y + 9, 30, 13, 3);
      ctx.fill();
      ctx.fillStyle = "#fff";
      ctx.font = "700 8px Inter, sans-serif";
      ctx.fillText("LIVE", p.x + 14, p.y + 18.4);
    } else {
      ctx.fillStyle = "rgba(8,7,12,0.78)";
      roundRect(ctx, p.x + 9, p.y + 9, 46, 13, 3);
      ctx.fill();
      ctx.fillStyle = "#f3eefc";
      ctx.font = "600 8px Inter, sans-serif";
      ctx.fillText(spec.dur, p.x + 13, p.y + 18.4);
      var prog = (time * 0.035 + card.col * 0.11) % 1;
      ctx.fillStyle = "rgba(255,255,255,0.22)";
      ctx.fillRect(p.x + 8, p.y + thumbH + 1, p.w - 16, 2);
      ctx.fillStyle = PINK;
      ctx.fillRect(p.x + 8, p.y + thumbH + 1, (p.w - 16) * prog, 2);
    }

    ctx.fillStyle = "rgba(8,7,12,0.74)";
    roundRect(ctx, p.x + p.w - 42, p.y + 9, 33, 13, 3);
    ctx.fill();
    ctx.fillStyle = "#f4eefe";
    ctx.font = "600 8px Inter, sans-serif";
    ctx.fillText(spec.viewers, p.x + p.w - 38, p.y + 18.4);

    ctx.fillStyle = "#d7c7ff";
    ctx.beginPath();
    ctx.arc(p.x + 12, p.y + p.h - 16, 5.4, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#f4eefe";
    ctx.font = "600 9px Inter, sans-serif";
    ctx.fillText(spec.creator, p.x + 21, p.y + p.h - 17);
    ctx.fillStyle = "#c9bfd8";
    ctx.font = "500 8px Inter, sans-serif";
    var title = spec.title.length > 30 ? spec.title.slice(0, 29) + "…" : spec.title;
    ctx.fillText(title, p.x + 8, p.y + p.h - 6);

    ctx.strokeStyle = "rgba(255,255,255,0.12)";
    ctx.lineWidth = 1;
    roundRect(ctx, p.x + 0.5, p.y + 0.5, p.w - 1, p.h - 1, 8);
    ctx.stroke();
    ctx.restore();
  }

  function drawGrid() {
    ctx.fillStyle = INK;
    ctx.fillRect(0, 0, cssW, cssH);
    for (var i = 0; i < cards.length; i++) drawCard(cards[i]);
  }

  function shadowBlob(x, y, rx, ry, rot, alpha) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(rot);
    var grd = ctx.createRadialGradient(0, 0, 1, 0, 0, Math.max(rx, ry));
    grd.addColorStop(0, "rgba(0,0,0," + alpha + ")");
    grd.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = grd;
    ctx.scale(rx, ry);
    ctx.beginPath();
    ctx.arc(0, 0, 1, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function taper(x1, y1, x2, y2, w1, w2) {
    var dx = x2 - x1;
    var dy = y2 - y1;
    var len = hypot(dx, dy) || 1;
    var nx = -dy / len;
    var ny = dx / len;
    var lit = nx * -0.42 + ny * -0.9;
    var hx = lit >= 0 ? nx : -nx;
    var hy = lit >= 0 ? ny : -ny;
    var grd = ctx.createLinearGradient(x1 + hx * w1, y1 + hy * w1, x1 - hx * w1, y1 - hy * w1);
    grd.addColorStop(0, "#c8c1b8");
    grd.addColorStop(0.16, "#7a736b");
    grd.addColorStop(0.44, "#322e2a");
    grd.addColorStop(0.76, "#151311");
    grd.addColorStop(1, "#070605");
    ctx.beginPath();
    ctx.moveTo(x1 + nx * w1, y1 + ny * w1);
    ctx.lineTo(x2 + nx * w2, y2 + ny * w2);
    ctx.lineTo(x2 - nx * w2, y2 - ny * w2);
    ctx.lineTo(x1 - nx * w1, y1 - ny * w1);
    ctx.closePath();
    ctx.fillStyle = grd;
    ctx.fill();
    ctx.beginPath();
    ctx.moveTo(x1 + hx * w1 * 0.42, y1 + hy * w1 * 0.42);
    ctx.lineTo(x2 + hx * w2 * 0.42, y2 + hy * w2 * 0.42);
    ctx.strokeStyle = "rgba(255,246,236,0.38)";
    ctx.lineWidth = Math.max(0.55, w1 * 0.2);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(x1 - hx * w1 * 0.78, y1 - hy * w1 * 0.78);
    ctx.lineTo(x2 - hx * w2 * 0.78, y2 - hy * w2 * 0.78);
    ctx.strokeStyle = "rgba(186,150,214,0.14)";
    ctx.lineWidth = 0.7;
    ctx.stroke();
  }

  function joint(x, y, r) {
    var grd = ctx.createRadialGradient(x - r * 0.34, y - r * 0.36, r * 0.08, x, y, r);
    grd.addColorStop(0, "#9a948c");
    grd.addColorStop(0.36, "#3c3834");
    grd.addColorStop(1, "#0b0a09");
    ctx.fillStyle = grd;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "rgba(255,255,255,0.26)";
    ctx.beginPath();
    ctx.arc(x - r * 0.28, y - r * 0.3, r * 0.22, 0, Math.PI * 2);
    ctx.fill();
  }

  function legPoints(leg) {
    var s = spider;
    var hip = hipOf(leg);
    var lift = leg.lift || 0;
    var ang = Math.atan2(leg.footY - hip.y, leg.footX - hip.x);
    var coxaX = hip.x + Math.cos(ang) * 5.8 * s.scale;
    var coxaY = hip.y + Math.sin(ang) * 5.8 * s.scale;
    var ankleX = lerp(leg.footX, coxaX, 0.16);
    var ankleY = lerp(leg.footY, coxaY, 0.16);
    var knee = solveIk(coxaX, coxaY, ankleX, ankleY, 18.5 * s.scale, 22.5 * s.scale, leg.side);
    var outX = Math.cos(ang + leg.side * Math.PI / 2);
    var outY = Math.sin(ang + leg.side * Math.PI / 2);
    var stance = (2.8 + lift * 2.5) * s.scale;
    knee.x += outX * stance;
    knee.y += outY * stance;
    var camX = hip.x - knee.x;
    var camY = hip.y - knee.y;
    var camLen = hypot(camX, camY) || 1;
    knee.x += (camX / camLen) * lift * 2.6 * s.scale;
    knee.y += (camY / camLen) * lift * 2.6 * s.scale - (2.4 + lift * 10.8) * s.scale;
    var foreshort = lift * 0.24;
    var tibiaX = lerp(knee.x, ankleX, 0.52);
    var tibiaY = lerp(knee.y, ankleY, 0.52) - lift * 2.8 * s.scale;
    var footX = lerp(leg.footX, hip.x, foreshort);
    var footY = lerp(leg.footY, hip.y, foreshort) - lift * 8.8 * s.scale;
    return {
      hip: hip,
      coxaX: coxaX,
      coxaY: coxaY,
      knee: knee,
      tibiaX: tibiaX,
      tibiaY: tibiaY,
      ankleX: lerp(ankleX, hip.x, foreshort * 0.4),
      ankleY: lerp(ankleY, hip.y, foreshort * 0.4) - lift * 2.4 * s.scale,
      footX: footX,
      footY: footY,
      groundX: leg.footX,
      groundY: leg.footY,
      ang: ang,
      lift: lift
    };
  }

  function drawSegShadow(x1, y1, x2, y2, w, lift) {
    var mx = (x1 + x2) * 0.5 + 2.4;
    var my = (y1 + y2) * 0.5 + 3.8 + lift * 6.2;
    var len = hypot(x2 - x1, y2 - y1) * 0.5;
    var ang = Math.atan2(y2 - y1, x2 - x1);
    shadowBlob(mx, my, Math.max(6, len), w * (1.28 + lift * 0.52), ang, 0.5 - lift * 0.2);
  }

  function drawLegShadow(leg) {
    var p = legPoints(leg);
    var s = spider;
    drawSegShadow(p.hip.x, p.hip.y, p.knee.x, p.knee.y, 2.8 * s.scale, p.lift);
    drawSegShadow(p.knee.x, p.knee.y, p.groundX, p.groundY, 1.9 * s.scale, p.lift);
    var contact = p.lift < 0.08;
    shadowBlob(
      p.groundX + 2.2,
      p.groundY + 3.4,
      (contact ? 5.1 : 6.1 - p.lift * 0.9) * s.scale,
      (contact ? 2.45 : 3.05 - p.lift * 0.45) * s.scale,
      p.ang,
      contact ? 0.86 : 0.26 - p.lift * 0.1
    );
    if (contact) {
      shadowBlob(p.groundX + 0.8, p.groundY + 1.4, 2.25 * s.scale, 1.12 * s.scale, p.ang, 0.72);
    }
  }

  function legDepth(a, b) {
    var lift = (a.lift || 0) - (b.lift || 0);
    if (Math.abs(lift) > 0.04) return lift;
    return (a.footY || 0) - (b.footY || 0);
  }

  function drawLeg(leg) {
    var s = spider;
    var p = legPoints(leg);
    var thick = (1 + p.lift * 0.1) * (1 - p.lift * 0.06);
    taper(p.hip.x, p.hip.y, p.coxaX, p.coxaY, 3.35 * s.scale * thick, 2.72 * s.scale * thick);
    taper(p.coxaX, p.coxaY, p.knee.x, p.knee.y, 3.05 * s.scale * thick, 2.12 * s.scale * thick);
    taper(p.knee.x, p.knee.y, p.tibiaX, p.tibiaY, 2.12 * s.scale * thick, 1.52 * s.scale * thick);
    taper(p.tibiaX, p.tibiaY, p.ankleX, p.ankleY, 1.52 * s.scale * thick, 1.02 * s.scale * thick);
    taper(p.ankleX, p.ankleY, p.footX, p.footY, 1.02 * s.scale * thick, 0.42 * s.scale);
    joint(p.coxaX, p.coxaY, 2.45 * s.scale);
    joint(p.knee.x, p.knee.y, 2.55 * s.scale);
    joint(p.tibiaX, p.tibiaY, 1.78 * s.scale);
    joint(p.ankleX, p.ankleY, 1.28 * s.scale);
    ctx.fillStyle = "#1a1816";
    ctx.beginPath();
    ctx.ellipse(p.footX, p.footY, 1.55 * s.scale, 0.9 * s.scale, p.ang, 0, Math.PI * 2);
    ctx.fill();
  }

  function drawSpider() {
    var s = spider;
    var i;
    ctx.save();
    var pose = bodyPose();
    var ordered = s.legs.slice().sort(legDepth);
    var air = clamp((s.bob || 0) / Math.max(1, 2.2 * s.scale), 0, 1);
    shadowBlob(pose.x + 8, pose.y + 16 + air * 7, 48 * s.scale, 21 * s.scale, s.heading, 0.5 - air * 0.14);
    shadowBlob(pose.x + 2.4, pose.y + 9, 26 * s.scale, 12 * s.scale, s.heading, 0.58);
    for (i = 0; i < ordered.length; i++) drawLegShadow(ordered[i]);
    for (i = 0; i < ordered.length; i++) drawLeg(ordered[i]);

    ctx.save();
    ctx.translate(pose.x, pose.y);
    ctx.rotate(s.heading + s.tilt * 0.62);

    ctx.beginPath();
    ctx.moveTo(-3.6 * s.scale, 0);
    ctx.bezierCurveTo(-6.2 * s.scale, -11.6 * s.scale, -17.4 * s.scale, -15.6 * s.scale, -28.4 * s.scale, -8.6 * s.scale);
    ctx.bezierCurveTo(-37.2 * s.scale, -2.8 * s.scale, -38.6 * s.scale, 4.6 * s.scale, -29.4 * s.scale, 9.8 * s.scale);
    ctx.bezierCurveTo(-18.6 * s.scale, 15.2 * s.scale, -6.6 * s.scale, 12.2 * s.scale, -3.6 * s.scale, 0);
    var abd = ctx.createRadialGradient(-24 * s.scale, -8.2 * s.scale, 1.2, -17 * s.scale, 1.4 * s.scale, 23 * s.scale);
    abd.addColorStop(0, "#d0c9c0");
    abd.addColorStop(0.14, "#746d65");
    abd.addColorStop(0.46, "#2c2824");
    abd.addColorStop(0.8, "#100e0c");
    abd.addColorStop(1, "#060505");
    ctx.fillStyle = abd;
    ctx.fill();
    ctx.strokeStyle = "rgba(236,226,214,0.32)";
    ctx.lineWidth = 0.85 * s.scale;
    ctx.stroke();

    ctx.fillStyle = "rgba(255,248,240,0.4)";
    ctx.beginPath();
    ctx.ellipse(-25 * s.scale, -7.1 * s.scale, 7.4 * s.scale, 2.15 * s.scale, -0.48, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "rgba(0,0,0,0.28)";
    ctx.beginPath();
    ctx.ellipse(-16 * s.scale, 7.4 * s.scale, 10 * s.scale, 3.2 * s.scale, 0.18, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "rgba(255,255,255,0.08)";
    ctx.lineWidth = 0.8 * s.scale;
    ctx.beginPath();
    ctx.moveTo(-28 * s.scale, -1.2 * s.scale);
    ctx.quadraticCurveTo(-18 * s.scale, 4.4 * s.scale, -9 * s.scale, -0.2 * s.scale);
    ctx.stroke();
    ctx.fillStyle = "#12100e";
    ctx.beginPath();
    ctx.ellipse(-36.5 * s.scale, 1 * s.scale, 1.8 * s.scale, 1.15 * s.scale, 0.15, 0, Math.PI * 2);
    ctx.fill();

    ctx.beginPath();
    ctx.ellipse(3.8 * s.scale, 0, 11.4 * s.scale, 8.6 * s.scale, 0, 0, Math.PI * 2);
    var head = ctx.createRadialGradient(6.4 * s.scale, -3.8 * s.scale, 0.6, 3.2 * s.scale, 0.2 * s.scale, 13.4 * s.scale);
    head.addColorStop(0, "#ccc5bc");
    head.addColorStop(0.22, "#635c54");
    head.addColorStop(0.62, "#1c1916");
    head.addColorStop(1, "#060505");
    ctx.fillStyle = head;
    ctx.fill();
    ctx.strokeStyle = "rgba(236,226,214,0.3)";
    ctx.lineWidth = 0.8 * s.scale;
    ctx.stroke();
    ctx.fillStyle = "rgba(255,248,240,0.38)";
    ctx.beginPath();
    ctx.ellipse(5.2 * s.scale, -3.6 * s.scale, 3.6 * s.scale, 1.3 * s.scale, -0.32, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "rgba(0,0,0,0.35)";
    ctx.lineWidth = 0.7 * s.scale;
    ctx.beginPath();
    ctx.moveTo(0.8 * s.scale, -5.2 * s.scale);
    ctx.quadraticCurveTo(4.4 * s.scale, 0, 0.8 * s.scale, 5.2 * s.scale);
    ctx.stroke();

    ctx.save();
    ctx.rotate(angDiff(s.heading, s.look) * 0.72);
    taper(8.1 * s.scale, -5.5 * s.scale, 14.2 * s.scale, -8.6 * s.scale, 1.25 * s.scale, 0.9 * s.scale);
    taper(14.2 * s.scale, -8.6 * s.scale, 17.4 * s.scale, -4.4 * s.scale, 0.9 * s.scale, 0.55 * s.scale);
    taper(8.1 * s.scale, 5.5 * s.scale, 14.2 * s.scale, 8.6 * s.scale, 1.25 * s.scale, 0.9 * s.scale);
    taper(14.2 * s.scale, 8.6 * s.scale, 17.4 * s.scale, 4.4 * s.scale, 0.9 * s.scale, 0.55 * s.scale);
    joint(14.2 * s.scale, -8.6 * s.scale, 1.05 * s.scale);
    joint(14.2 * s.scale, 8.6 * s.scale, 1.05 * s.scale);

    var eyes = [[9.1, -1.7], [9.1, 1.7], [7.6, -3.3], [7.6, 3.3], [10.3, -0.7], [10.3, 0.7], [6.6, -1.8], [6.6, 1.8]];
    for (i = 0; i < eyes.length; i++) {
      var er = (i < 2 ? 1.05 : 0.62) * s.scale;
      ctx.fillStyle = "#0a0908";
      ctx.beginPath();
      ctx.arc(eyes[i][0] * s.scale, eyes[i][1] * s.scale, er, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "rgba(255,236,246,0.78)";
      ctx.beginPath();
      ctx.arc(eyes[i][0] * s.scale - er * 0.22, eyes[i][1] * s.scale - er * 0.24, er * 0.28, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.fillStyle = "#1c1917";
    ctx.beginPath();
    ctx.moveTo(11.6 * s.scale, -1.8 * s.scale);
    ctx.quadraticCurveTo(15.4 * s.scale, -1.2 * s.scale, 16.8 * s.scale, -0.15 * s.scale);
    ctx.lineTo(11.8 * s.scale, 0.15 * s.scale);
    ctx.closePath();
    ctx.fill();
    ctx.beginPath();
    ctx.moveTo(11.6 * s.scale, 1.8 * s.scale);
    ctx.quadraticCurveTo(15.4 * s.scale, 1.2 * s.scale, 16.8 * s.scale, 0.15 * s.scale);
    ctx.lineTo(11.8 * s.scale, -0.15 * s.scale);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
    ctx.restore();

    if (s.silk > 0.02 && s.target) {
      var tx = lerp(s.mouthX, s.target.cx, s.silk);
      var ty = lerp(s.mouthY, s.target.cy, s.silk);
      ctx.strokeStyle = "rgba(255,122,184,0.92)";
      ctx.lineWidth = 1.7 * s.scale;
      ctx.shadowColor = PURPLE;
      ctx.shadowBlur = 12;
      ctx.beginPath();
      ctx.moveTo(s.mouthX, s.mouthY);
      ctx.quadraticCurveTo((s.mouthX + tx) / 2, (s.mouthY + ty) / 2 - 10, tx, ty);
      ctx.stroke();
      ctx.shadowBlur = 0;
      ctx.strokeStyle = "rgba(255,255,255,0.7)";
      ctx.lineWidth = 0.7;
      ctx.stroke();
    }
    ctx.restore();
  }

  function drawClips() {
    for (var i = 0; i < clips.length; i++) {
      var c = clips[i];
      var t = c.life / c.max;
      var alpha = t < 0.12 ? t / 0.12 : 1 - (t - 0.12) / 0.88;
      var w = 88;
      var h = 156;
      ctx.save();
      ctx.globalAlpha = clamp(alpha, 0, 1);
      ctx.translate(c.x, c.y);
      ctx.rotate(c.rot);
      ctx.shadowColor = "rgba(177,76,255,0.55)";
      ctx.shadowBlur = 14;
      roundRect(ctx, -w / 2, -h / 2, w, h, 9);
      ctx.fillStyle = "#120f18";
      ctx.fill();
      ctx.shadowBlur = 0;
      ctx.save();
      roundRect(ctx, -w / 2 + 4, -h / 2 + 4, w - 8, h - 22, 6);
      ctx.clip();
      cropPortrait(ctx, images[c.spec], -w / 2 + 4, -h / 2 + 4, w - 8, h - 26);
      ctx.restore();
      ctx.strokeStyle = "rgba(255,122,192,0.9)";
      ctx.lineWidth = 1.5;
      roundRect(ctx, -w / 2, -h / 2, w, h, 9);
      ctx.stroke();
      ctx.fillStyle = "rgba(8,7,12,0.55)";
      ctx.beginPath();
      ctx.arc(0, -4, 11, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#fff";
      ctx.beginPath();
      ctx.moveTo(-3.5, -8);
      ctx.lineTo(-3.5, 1);
      ctx.lineTo(5.5, -3.5);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = "rgba(8,7,12,0.8)";
      roundRect(ctx, w / 2 - 30, h / 2 - 17, 26, 12, 3);
      ctx.fill();
      ctx.fillStyle = "#f6f1ff";
      ctx.font = "600 8px Inter, sans-serif";
      ctx.fillText(c.dur, w / 2 - 27, h / 2 - 8);
      ctx.restore();
    }
  }

  function drawParticles() {
    for (var i = 0; i < particles.length; i++) {
      var p = particles[i];
      ctx.globalAlpha = 1 - p.life / p.max;
      ctx.fillStyle = p.hue;
      ctx.fillRect(p.x, p.y, 2.2, 2.2);
    }
    for (var j = 0; j < shards.length; j++) {
      var sh = shards[j];
      ctx.save();
      ctx.globalAlpha = 1 - sh.life / sh.max;
      ctx.translate(sh.x, sh.y);
      ctx.rotate(sh.rot);
      ctx.beginPath();
      ctx.rect(-sh.w / 2, -sh.h / 2, sh.w, sh.h);
      ctx.clip();
      cropPortrait(ctx, images[sh.spec], -sh.w / 2, -sh.h / 2, sh.w, sh.h);
      ctx.restore();
    }
    ctx.globalAlpha = 1;
  }

  function stepCards(dt) {
    for (var c = 0; c < cols.length; c++) cols[c].y += cols[c].speed * dt;
    for (var i = 0; i < cards.length; i++) {
      var card = cards[i];
      if (card.flash > 0) card.flash = Math.max(0, card.flash - dt * 2.2);
      if (card.eaten > 0 && card.eaten < 1) card.eaten = Math.min(1, card.eaten + dt * 1.45);
      if (card.eaten >= 1) {
        var p = cardPos(card);
        if (p.y > cssH + 40 || p.y + p.h < -40) {
          card.eaten = 0;
          card.spec = (card.spec + 3) % STREAMS.length;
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
      c.vy -= 3 * dt;
      if (c.life >= c.max) clips.splice(i, 1);
    }
    for (var j = particles.length - 1; j >= 0; j--) {
      var p = particles[j];
      p.life += dt;
      var t = clamp(p.life / p.max, 0, 1);
      p.x = lerp(p.x, p.tx, 0.1 + t * 0.16);
      p.y = lerp(p.y, p.ty, 0.1 + t * 0.16);
      if (p.life >= p.max) particles.splice(j, 1);
    }
    for (var k = shards.length - 1; k >= 0; k--) {
      var sh = shards[k];
      sh.life += dt;
      sh.x += sh.vx * dt;
      sh.y += sh.vy * dt;
      sh.rot += dt * 4;
      if (sh.life >= sh.max) shards.splice(k, 1);
    }
  }

  function paint() {
    if (!spider) return;
    drawGrid();
    drawParticles();
    drawSpider();
    drawClips();
  }

  function frame(now) {
    if (!running) return;
    raf = window.requestAnimationFrame(frame);
    if (!last) last = now;
    var dt = Math.min(0.033, (now - last) / 1000);
    last = now;
    time += dt;
    stepCards(dt);
    updateSpider(dt);
    stepFx(dt);
    paint();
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
    spider = makeSpider();
    clips = [];
    particles = [];
    shards = [];
    huntWait = 1.15;
    updateLegs(0);
    paint();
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
        paint();
      } else start();
    });
  }
  var resizeTimer = 0;
  window.addEventListener("resize", function () {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(resize, 120);
  });

  loadImages();
  resize();
  if (!reduce) start();
  window.__clipSpider = function () { return spider; };
})();
