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
    { kind: "fps", creator: "Rook Vale", title: "Ranked night — last circle", live: true, viewers: "18.2k", dur: "LIVE" },
    { kind: "sandbox", creator: "Mira Blocks", title: "Building the cliff base", live: true, viewers: "9.4k", dur: "LIVE" },
    { kind: "race", creator: "Nox Lane", title: "Neon highway heat", live: true, viewers: "12.7k", dur: "LIVE" },
    { kind: "podcast", creator: "Two Mics", title: "Late lobby, no sponsors", live: false, viewers: "41k", dur: "1:04:33" },
    { kind: "irl", creator: "June Park", title: "Night city walk", live: true, viewers: "6.1k", dur: "LIVE" },
    { kind: "react", creator: "Ashen", title: "Watching the clutch vod", live: true, viewers: "8.8k", dur: "LIVE" },
    { kind: "esport", creator: "Northline", title: "Match point overtime", live: true, viewers: "22.4k", dur: "LIVE" },
    { kind: "chat", creator: "Pax Rio", title: "Queue talk until ranked", live: true, viewers: "3.6k", dur: "LIVE" },
    { kind: "fps", creator: "Vesper", title: "Duo wipe on drop", live: false, viewers: "27k", dur: "36:50" },
    { kind: "sandbox", creator: "Otto Craft", title: "Redstone vault tour", live: false, viewers: "15k", dur: "48:12" },
    { kind: "race", creator: "Sable", title: "Street race, no HUD", live: false, viewers: "19k", dur: "22:08" },
    { kind: "podcast", creator: "Harbor Desk", title: "Clip culture this week", live: true, viewers: "4.2k", dur: "LIVE" }
  ];

  var CHAT = [
    ["mira", "clip that"],
    ["nox", "WAIT"],
    ["rook", "last circle"],
    ["june", "the lights"],
    ["pax", "queue again"],
    ["ash", "no way"],
    ["sable", "clean line"],
    ["otto", "redstone??"]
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
  var cardW = 188;
  var cardH = 112;
  var gap = 10;
  var thumbs = [];

  var spider = null;
  var clips = [];
  var particles = [];
  var shards = [];
  var huntWait = 0.45;

  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function hypot(x, y) { return Math.sqrt(x * x + y * y); }
  function angDiff(a, b) {
    var d = b - a;
    while (d > Math.PI) d -= Math.PI * 2;
    while (d < -Math.PI) d += Math.PI * 2;
    return d;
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

  function person(g, x, y, s, skin, shirt) {
    g.fillStyle = shirt;
    g.beginPath();
    g.ellipse(x, y + s * 0.84, s * 0.52, s * 0.5, 0, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = "rgba(255,255,255,0.08)";
    g.beginPath();
    g.ellipse(x - s * 0.12, y + s * 0.7, s * 0.16, s * 0.22, -0.4, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = skin;
    g.fillRect(x - s * 0.08, y + s * 0.2, s * 0.16, s * 0.24);
    g.beginPath();
    g.ellipse(x, y, s * 0.28, s * 0.34, 0, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = "rgba(28,18,22,0.86)";
    g.beginPath();
    g.ellipse(x, y - s * 0.16, s * 0.3, s * 0.2, 0, Math.PI, Math.PI * 2);
    g.fill();
    g.fillStyle = "rgba(20,12,18,0.72)";
    g.beginPath();
    g.ellipse(x - s * 0.09, y + s * 0.02, s * 0.034, s * 0.046, 0, 0, Math.PI * 2);
    g.ellipse(x + s * 0.09, y + s * 0.02, s * 0.034, s * 0.046, 0, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = "rgba(255,255,255,0.18)";
    g.beginPath();
    g.ellipse(x - s * 0.08, y - s * 0.08, s * 0.08, s * 0.05, -0.4, 0, Math.PI * 2);
    g.fill();
  }

  function headset(g, x, y, s) {
    g.strokeStyle = "#1a1422";
    g.lineWidth = Math.max(1.2, s * 0.08);
    g.beginPath();
    g.arc(x, y - s * 0.02, s * 0.34, Math.PI * 1.05, Math.PI * 1.95);
    g.stroke();
    g.fillStyle = "#2a2236";
    g.fillRect(x - s * 0.38, y - s * 0.08, s * 0.12, s * 0.2);
    g.fillRect(x + s * 0.26, y - s * 0.08, s * 0.12, s * 0.2);
  }

  function facecam(g, x, y, w, h, skin, shirt) {
    g.fillStyle = "rgba(8,7,12,0.62)";
    roundRect(g, x, y, w, h, 3);
    g.fill();
    g.save();
    roundRect(g, x, y, w, h, 3);
    g.clip();
    var grd = g.createLinearGradient(x, y, x, y + h);
    grd.addColorStop(0, "#3a2c4c");
    grd.addColorStop(1, "#16101e");
    g.fillStyle = grd;
    g.fillRect(x, y, w, h);
    g.fillStyle = "rgba(255,196,120,0.16)";
    g.beginPath();
    g.ellipse(x + w * 0.5, y + 3, w * 0.42, 6, 0, 0, Math.PI * 2);
    g.fill();
    person(g, x + w * 0.5, y + h * 0.4, h * 0.72, skin, shirt);
    headset(g, x + w * 0.5, y + h * 0.4, h * 0.72);
    g.restore();
    g.strokeStyle = "rgba(255,255,255,0.34)";
    g.lineWidth = 1;
    roundRect(g, x + 0.5, y + 0.5, w - 1, h - 1, 3);
    g.stroke();
  }

  function windows(g, x, y, w, h, colsN, rowsN, lit) {
    var i, j;
    for (j = 0; j < rowsN; j++) {
      for (i = 0; i < colsN; i++) {
        g.fillStyle = ((i * 3 + j * 5) % 4 === 0) ? lit : "rgba(8,10,18,0.55)";
        g.fillRect(x + 2 + i * ((w - 4) / colsN), y + 2 + j * ((h - 4) / rowsN), Math.max(1.4, (w - 6) / colsN - 1.2), Math.max(1.4, (h - 6) / rowsN - 1.4));
      }
    }
  }

  function paintScene(g, spec, x, y, w, h) {
    var sky, i, j, grd, bh;
    if (spec.kind === "fps") {
      sky = g.createLinearGradient(x, y, x, y + h);
      sky.addColorStop(0, "#1a1448");
      sky.addColorStop(0.28, "#6a2a58");
      sky.addColorStop(0.52, "#d4683a");
      sky.addColorStop(0.7, "#4a2430");
      sky.addColorStop(1, "#120e16");
      g.fillStyle = sky;
      g.fillRect(x, y, w, h);
      grd = g.createRadialGradient(x + w * 0.78, y + h * 0.2, 2, x + w * 0.78, y + h * 0.2, 22);
      grd.addColorStop(0, "rgba(255,226,160,0.95)");
      grd.addColorStop(0.35, "rgba(255,150,80,0.45)");
      grd.addColorStop(1, "rgba(255,120,60,0)");
      g.fillStyle = grd;
      g.fillRect(x, y, w, h);
      g.fillStyle = "#241828";
      g.beginPath();
      g.moveTo(x, y + h * 0.62);
      g.lineTo(x + w * 0.16, y + h * 0.38);
      g.lineTo(x + w * 0.3, y + h * 0.54);
      g.lineTo(x + w * 0.48, y + h * 0.28);
      g.lineTo(x + w * 0.66, y + h * 0.5);
      g.lineTo(x + w * 0.84, y + h * 0.32);
      g.lineTo(x + w, y + h * 0.46);
      g.lineTo(x + w, y + h);
      g.lineTo(x, y + h);
      g.fill();
      g.fillStyle = "#16121c";
      g.fillRect(x, y + h * 0.7, w, h * 0.3);
      g.fillStyle = "#2c2434";
      g.fillRect(x + w * 0.1, y + h * 0.46, 18, 26);
      g.fillRect(x + w * 0.62, y + h * 0.42, 22, 30);
      windows(g, x + w * 0.1, y + h * 0.46, 18, 22, 3, 4, "rgba(255,196,110,0.82)");
      windows(g, x + w * 0.62, y + h * 0.42, 22, 26, 3, 4, "rgba(120,210,255,0.7)");
      person(g, x + w * 0.36, y + h * 0.6, 15, "#d7a07c", "#2c3a28");
      person(g, x + w * 0.5, y + h * 0.64, 13, "#c98b6a", "#3a2a22");
      g.fillStyle = "rgba(255,230,160,0.95)";
      g.beginPath();
      g.moveTo(x + w * 0.4, y + h * 0.56);
      g.lineTo(x + w * 0.48, y + h * 0.52);
      g.lineTo(x + w * 0.42, y + h * 0.62);
      g.fill();
      g.strokeStyle = "rgba(255,255,255,0.86)";
      g.lineWidth = 1.1;
      g.beginPath();
      g.arc(x + w * 0.5, y + h * 0.48, 7.5, 0, Math.PI * 2);
      g.moveTo(x + w * 0.5 - 14, y + h * 0.48);
      g.lineTo(x + w * 0.5 - 4, y + h * 0.48);
      g.moveTo(x + w * 0.5 + 4, y + h * 0.48);
      g.lineTo(x + w * 0.5 + 14, y + h * 0.48);
      g.moveTo(x + w * 0.5, y + h * 0.48 - 14);
      g.lineTo(x + w * 0.5, y + h * 0.48 - 4);
      g.moveTo(x + w * 0.5, y + h * 0.48 + 4);
      g.lineTo(x + w * 0.5, y + h * 0.48 + 14);
      g.stroke();
      g.fillStyle = "rgba(8,7,12,0.62)";
      g.beginPath();
      g.arc(x + 16, y + 18, 12, 0, Math.PI * 2);
      g.fill();
      g.strokeStyle = "rgba(125,255,176,0.9)";
      g.lineWidth = 1.2;
      g.stroke();
      g.fillStyle = "#7dffb0";
      g.fillRect(x + 14, y + 16, 3.5, 3.5);
      g.strokeStyle = "rgba(255,255,255,0.35)";
      g.beginPath();
      g.moveTo(x + 16, y + 8);
      g.lineTo(x + 16, y + 28);
      g.moveTo(x + 6, y + 18);
      g.lineTo(x + 26, y + 18);
      g.stroke();
      g.fillStyle = "rgba(8,7,12,0.7)";
      roundRect(g, x + 4, y + h - 18, 48, 14, 3);
      g.fill();
      g.fillStyle = "#7dffb0";
      g.fillRect(x + 6, y + h - 16, 30, 4);
      g.fillStyle = "#7ec8ff";
      g.fillRect(x + 6, y + h - 10.5, 20, 4);
      g.fillStyle = "#1a1418";
      g.beginPath();
      g.moveTo(x + w * 0.16, y + h * 0.92);
      g.lineTo(x + w * 0.48, y + h * 0.68);
      g.lineTo(x + w * 0.54, y + h * 0.74);
      g.lineTo(x + w * 0.22, y + h * 0.98);
      g.closePath();
      g.fill();
      g.fillStyle = "#3a3038";
      g.fillRect(x + w * 0.42, y + h * 0.66, 12, 5);
      g.fillStyle = "#c9b08a";
      g.fillRect(x + w * 0.46, y + h * 0.64, 8, 3);
      g.fillStyle = "#fff";
      g.font = "700 8px Inter, sans-serif";
      g.fillText("42", x + w - 40, y + h - 8);
      g.fillStyle = "rgba(255,255,255,0.72)";
      g.fillRect(x + w * 0.58, y + 7, 30, 2.2);
      g.fillRect(x + w * 0.58, y + 11.5, 20, 2.2);
      g.fillStyle = "rgba(8,7,12,0.62)";
      roundRect(g, x + w * 0.36, y + 5, 40, 10, 2);
      g.fill();
      g.fillStyle = "#f0d27a";
      g.font = "700 6.5px Inter, sans-serif";
      g.fillText("ZONE 0:18", x + w * 0.38, y + 12.4);
      facecam(g, x + w - 34, y + h - 38, 30, 24, "#e2b08a", "#3a2a55");
    } else if (spec.kind === "sandbox") {
      sky = g.createLinearGradient(x, y, x, y + h);
      sky.addColorStop(0, "#3d96f0");
      sky.addColorStop(0.5, "#8ecfff");
      sky.addColorStop(1, "#d8f2ff");
      g.fillStyle = sky;
      g.fillRect(x, y, w, h);
      grd = g.createRadialGradient(x + w - 16, y + 12, 1, x + w - 16, y + 12, 16);
      grd.addColorStop(0, "#fff4b0");
      grd.addColorStop(0.4, "#ffe08a");
      grd.addColorStop(1, "rgba(255,224,138,0)");
      g.fillStyle = grd;
      g.fillRect(x, y, w, h);
      g.fillStyle = "rgba(255,255,255,0.86)";
      g.fillRect(x + 10, y + 12, 20, 6);
      g.fillRect(x + 16, y + 8, 14, 6);
      g.fillRect(x + 48, y + 16, 16, 5);
      g.fillStyle = "#2f6a32";
      g.beginPath();
      g.moveTo(x, y + h * 0.5);
      g.lineTo(x + w * 0.28, y + h * 0.36);
      g.lineTo(x + w * 0.58, y + h * 0.48);
      g.lineTo(x + w, y + h * 0.34);
      g.lineTo(x + w, y + h);
      g.lineTo(x, y + h);
      g.fill();
      for (i = 0; i < 10; i++) {
        g.fillStyle = i % 2 ? "#4c9a42" : "#3a7e34";
        g.fillRect(x + i * (w / 10), y + h * 0.56, w / 10 + 0.6, h * 0.16);
        g.fillStyle = i % 3 ? "#6b4a2a" : "#5a3c22";
        g.fillRect(x + i * (w / 10), y + h * 0.72, w / 10 + 0.6, h * 0.28);
        g.fillStyle = "rgba(40,24,12,0.35)";
        g.fillRect(x + i * (w / 10), y + h * 0.72, w / 10 + 0.6, 2);
      }
      g.fillStyle = "#2a6a92";
      g.fillRect(x, y + h * 0.68, w * 0.24, h * 0.14);
      g.fillStyle = "rgba(180,230,255,0.28)";
      g.fillRect(x, y + h * 0.68, w * 0.24, 3);
      g.fillStyle = "#6b4224";
      g.fillRect(x + w * 0.4, y + h * 0.4, 5, 18);
      g.fillStyle = "#2f7a34";
      g.fillRect(x + w * 0.34, y + h * 0.26, 18, 16);
      g.fillStyle = "#3d8a3a";
      g.fillRect(x + w * 0.36, y + h * 0.22, 14, 8);
      g.fillStyle = "#8a5a32";
      g.fillRect(x + w * 0.58, y + h * 0.38, 20, 22);
      g.fillStyle = "#c9a06a";
      g.fillRect(x + w * 0.58, y + h * 0.32, 20, 7);
      g.fillStyle = "#3a2a22";
      g.fillRect(x + w * 0.65, y + h * 0.46, 5, 14);
      g.fillStyle = "rgba(255,220,140,0.7)";
      g.fillRect(x + w * 0.6, y + h * 0.42, 4, 4);
      g.fillStyle = "#2a6a28";
      g.fillRect(x + w * 0.8, y + h * 0.44, 4, 16);
      g.fillStyle = "#3d8a34";
      g.fillRect(x + w * 0.76, y + h * 0.34, 13, 12);
      person(g, x + w * 0.28, y + h * 0.54, 16, "#e2b08a", "#3a6ad8");
      g.fillStyle = "rgba(8,7,12,0.58)";
      roundRect(g, x + 8, y + h - 14, w - 44, 10, 2);
      g.fill();
      for (i = 0; i < 7; i++) {
        g.fillStyle = i === 2 ? "#f0d27a" : "rgba(255,255,255,0.42)";
        g.fillRect(x + 10 + i * 12, y + h - 12.5, 10, 7);
      }
      for (i = 0; i < 5; i++) {
        g.fillStyle = "#ff5a6a";
        g.beginPath();
        g.moveTo(x + 8 + i * 7, y + 8);
        g.lineTo(x + 11 + i * 7, y + 5);
        g.lineTo(x + 14 + i * 7, y + 8);
        g.lineTo(x + 11 + i * 7, y + 12);
        g.fill();
      }
      facecam(g, x + w - 30, y + 5, 26, 20, "#d7a07c", "#2d5a3a");
    } else if (spec.kind === "race") {
      sky = g.createLinearGradient(x, y, x, y + h);
      sky.addColorStop(0, "#080414");
      sky.addColorStop(0.45, "#1a0a30");
      sky.addColorStop(1, "#2a1040");
      g.fillStyle = sky;
      g.fillRect(x, y, w, h);
      for (i = 0; i < 8; i++) {
        bh = 20 + (i * 11) % 28;
        g.fillStyle = i % 2 ? "#161028" : "#24183c";
        g.fillRect(x + 1 + i * (w / 8), y + h * 0.48 - bh, w / 9, bh);
        windows(g, x + 1 + i * (w / 8), y + h * 0.48 - bh, w / 9, bh - 2, 2, 5, i % 2 ? "rgba(255,79,163,0.78)" : "rgba(80,220,255,0.68)");
      }
      g.fillStyle = "#ff4fa3";
      g.fillRect(x + 8, y + h * 0.26, 18, 4);
      g.fillStyle = "#50dcff";
      g.fillRect(x + w * 0.64, y + h * 0.22, 20, 4);
      grd = g.createLinearGradient(x, y + h * 0.48, x, y + h);
      grd.addColorStop(0, "#1a1420");
      grd.addColorStop(1, "#0a0810");
      g.fillStyle = grd;
      g.beginPath();
      g.moveTo(x + w * 0.18, y + h);
      g.lineTo(x + w * 0.4, y + h * 0.5);
      g.lineTo(x + w * 0.6, y + h * 0.5);
      g.lineTo(x + w * 0.86, y + h);
      g.fill();
      g.fillStyle = "rgba(255,79,163,0.16)";
      g.fillRect(x + w * 0.28, y + h * 0.72, w * 0.44, 10);
      g.strokeStyle = "rgba(255,220,120,0.86)";
      g.lineWidth = 1.4;
      g.setLineDash([6, 7]);
      g.beginPath();
      g.moveTo(x + w * 0.5, y + h * 0.54);
      g.lineTo(x + w * 0.53, y + h);
      g.stroke();
      g.setLineDash([]);
      g.fillStyle = "#ff4fa3";
      g.beginPath();
      g.moveTo(x + w * 0.4, y + h * 0.78);
      g.lineTo(x + w * 0.6, y + h * 0.78);
      g.lineTo(x + w * 0.64, y + h * 0.88);
      g.lineTo(x + w * 0.36, y + h * 0.88);
      g.closePath();
      g.fill();
      g.fillStyle = "#1a1020";
      g.fillRect(x + w * 0.45, y + h * 0.73, 14, 6);
      g.fillStyle = "#ffe08a";
      g.fillRect(x + w * 0.38, y + h * 0.83, 5, 2.4);
      g.fillRect(x + w * 0.57, y + h * 0.83, 5, 2.4);
      g.fillStyle = "rgba(80,220,255,0.45)";
      g.fillRect(x + w * 0.43, y + h * 0.8, 10, 2);
      g.fillStyle = "rgba(255,255,255,0.14)";
      g.fillRect(x, y + h * 0.5, w, 2);
      g.fillStyle = "#fff";
      g.font = "700 9px Inter, sans-serif";
      g.fillText("184", x + 6, y + 16);
      g.fillStyle = "rgba(255,255,255,0.6)";
      g.font = "600 6px Inter, sans-serif";
      g.fillText("KM/H", x + 24, y + 16);
      g.fillStyle = "rgba(8,7,12,0.62)";
      roundRect(g, x + 6, y + h - 16, 40, 6, 2);
      g.fill();
      g.fillStyle = PINK;
      g.fillRect(x + 6, y + h - 16, 26, 6);
      facecam(g, x + w - 32, y + h - 34, 28, 22, "#c98b6a", "#402040");
    } else if (spec.kind === "podcast") {
      sky = g.createLinearGradient(x, y, x + w, y + h);
      sky.addColorStop(0, "#3a2044");
      sky.addColorStop(1, "#120c18");
      g.fillStyle = sky;
      g.fillRect(x, y, w, h);
      for (j = 0; j < 4; j++) {
        for (i = 0; i < 9; i++) {
          g.fillStyle = (i + j) % 2 ? "#2c1e36" : "#221828";
          g.fillRect(x + 3 + i * ((w - 6) / 9), y + 3 + j * 7, (w - 10) / 9, 5.5);
        }
      }
      grd = g.createRadialGradient(x + w * 0.28, y + 8, 2, x + w * 0.28, y + 10, 28);
      grd.addColorStop(0, "rgba(255,210,140,0.55)");
      grd.addColorStop(1, "rgba(255,196,120,0)");
      g.fillStyle = grd;
      g.fillRect(x, y, w * 0.55, h * 0.5);
      grd = g.createRadialGradient(x + w * 0.72, y + 8, 2, x + w * 0.72, y + 10, 28);
      grd.addColorStop(0, "rgba(255,210,140,0.5)");
      grd.addColorStop(1, "rgba(255,196,120,0)");
      g.fillStyle = grd;
      g.fillRect(x + w * 0.45, y, w * 0.55, h * 0.5);
      g.fillStyle = "#2a2030";
      g.fillRect(x + 6, y + h * 0.7, w - 12, h * 0.26);
      g.fillStyle = "rgba(255,255,255,0.06)";
      g.fillRect(x + 6, y + h * 0.7, w - 12, 2);
      person(g, x + w * 0.32, y + h * 0.46, h * 0.74, "#e0b090", "#5a3a78");
      person(g, x + w * 0.68, y + h * 0.48, h * 0.74, "#c98b6a", "#2f4d6a");
      headset(g, x + w * 0.32, y + h * 0.46, h * 0.74);
      headset(g, x + w * 0.68, y + h * 0.48, h * 0.74);
      g.strokeStyle = "#d8d0e4";
      g.lineWidth = 1.5;
      g.beginPath();
      g.moveTo(x + w * 0.3, y + h * 0.7);
      g.lineTo(x + w * 0.34, y + h * 0.56);
      g.moveTo(x + w * 0.7, y + h * 0.72);
      g.lineTo(x + w * 0.66, y + h * 0.58);
      g.stroke();
      g.fillStyle = "#efe8f6";
      g.beginPath();
      g.arc(x + w * 0.345, y + h * 0.54, 3.8, 0, Math.PI * 2);
      g.arc(x + w * 0.655, y + h * 0.56, 3.8, 0, Math.PI * 2);
      g.fill();
      g.fillStyle = "rgba(255,80,80,0.9)";
      g.beginPath();
      g.arc(x + 11, y + h - 11, 2.6, 0, Math.PI * 2);
      g.fill();
      g.fillStyle = "#f4eefe";
      g.font = "700 6.5px Inter, sans-serif";
      g.fillText("REC", x + 16, y + h - 9);
      for (i = 0; i < 12; i++) {
        g.fillStyle = i % 2 ? "rgba(177,76,255,0.78)" : "rgba(255,79,163,0.72)";
        g.fillRect(x + w * 0.38 + i * 3.4, y + h * 0.76, 2.2, 5 + (i * 3) % 9);
      }
    } else if (spec.kind === "irl") {
      sky = g.createLinearGradient(x, y, x, y + h);
      sky.addColorStop(0, "#081028");
      sky.addColorStop(0.55, "#14102c");
      sky.addColorStop(1, "#1c1234");
      g.fillStyle = sky;
      g.fillRect(x, y, w, h);
      g.fillStyle = "rgba(230,230,255,0.78)";
      g.beginPath();
      g.arc(x + w * 0.82, y + 12, 5.5, 0, Math.PI * 2);
      g.fill();
      for (i = 0; i < 8; i++) {
        bh = 24 + (i * 13) % 30;
        g.fillStyle = i % 2 ? "#141a2e" : "#1c243c";
        g.fillRect(x + i * (w / 8), y + h - bh - 14, w / 9, bh);
        windows(g, x + i * (w / 8), y + h - bh - 14, w / 9, bh - 2, 2, 5, "rgba(255, 210, 120, 0.78)");
      }
      g.fillStyle = "#ff4fa3";
      g.fillRect(x + w * 0.16, y + h * 0.4, 16, 6);
      g.fillStyle = "#50dcff";
      g.fillRect(x + w * 0.7, y + h * 0.36, 18, 6);
      g.fillStyle = "#2a2430";
      g.fillRect(x, y + h - 16, w, 16);
      g.fillStyle = "rgba(255,255,255,0.1)";
      g.fillRect(x, y + h - 16, w, 2);
      g.fillStyle = "#d8d0c0";
      g.fillRect(x + w * 0.22, y + h * 0.46, 2.2, h * 0.36);
      grd = g.createRadialGradient(x + w * 0.23, y + h * 0.46, 1, x + w * 0.23, y + h * 0.46, 12);
      grd.addColorStop(0, "rgba(255,230,160,0.85)");
      grd.addColorStop(1, "rgba(255,220,140,0)");
      g.fillStyle = grd;
      g.fillRect(x + w * 0.1, y + h * 0.32, 28, 28);
      person(g, x + w * 0.48, y + h * 0.56, h * 0.66, "#e2b08a", "#d8d0e8");
      g.fillStyle = "rgba(180,220,255,0.62)";
      g.fillRect(x + w * 0.56, y + h * 0.48, 8, 12);
      g.fillStyle = "rgba(255,255,255,0.78)";
      g.font = "700 6px Inter, sans-serif";
      g.fillText("OPEN", x + w * 0.16, y + h * 0.38);
      g.fillStyle = "rgba(8,7,12,0.5)";
      g.fillRect(x, y + h - 20, w, 6);
      for (i = 0; i < 10; i++) {
        g.strokeStyle = "rgba(180,200,255,0.32)";
        g.beginPath();
        g.moveTo(x + 6 + i * 15, y + 6);
        g.lineTo(x + 2 + i * 15, y + 22);
        g.stroke();
      }
    } else if (spec.kind === "react") {
      sky = g.createLinearGradient(x, y, x, y + h);
      sky.addColorStop(0, "#2a1c38");
      sky.addColorStop(1, "#100c16");
      g.fillStyle = sky;
      g.fillRect(x, y, w, h);
      facecam(g, x + 4, y + 4, w * 0.56, h - 8, "#e0b090", "#4a3060");
      g.fillStyle = "#1a1424";
      roundRect(g, x + w * 0.6, y + 4, w * 0.36, h * 0.42, 3);
      g.fill();
      sky = g.createLinearGradient(x + w * 0.62, y + 8, x + w * 0.62, y + h * 0.36);
      sky.addColorStop(0, "#d4683a");
      sky.addColorStop(1, "#3a2030");
      g.fillStyle = sky;
      g.fillRect(x + w * 0.62, y + 8, w * 0.32, h * 0.28);
      g.fillStyle = "#1c1624";
      g.fillRect(x + w * 0.62, y + h * 0.28, w * 0.32, 8);
      g.fillStyle = "rgba(8,7,12,0.82)";
      g.fillRect(x + w * 0.6, y + h * 0.5, w * 0.36, h * 0.42);
      g.fillStyle = "rgba(255,79,163,0.85)";
      g.fillRect(x + w * 0.62, y + h * 0.32, 12, 3);
    } else if (spec.kind === "esport") {
      sky = g.createLinearGradient(x, y, x, y + h);
      sky.addColorStop(0, "#1c1248");
      sky.addColorStop(0.5, "#142048");
      sky.addColorStop(1, "#0c1830");
      g.fillStyle = sky;
      g.fillRect(x, y, w, h);
      for (i = 0; i < 14; i++) {
        g.fillStyle = i % 3 === 0 ? "rgba(255,220,140,0.62)" : "rgba(177,76,255,0.32)";
        g.fillRect(x + 5 + i * ((w - 10) / 14), y + 8, 3.2, 3.2);
      }
      grd = g.createRadialGradient(x + w * 0.5, y + h * 0.66, 4, x + w * 0.5, y + h * 0.66, w * 0.42);
      grd.addColorStop(0, "rgba(177,76,255,0.34)");
      grd.addColorStop(1, "rgba(177,76,255,0)");
      g.fillStyle = grd;
      g.fillRect(x, y + h * 0.4, w, h * 0.5);
      g.strokeStyle = "rgba(255,255,255,0.22)";
      g.beginPath();
      g.ellipse(x + w * 0.5, y + h * 0.66, w * 0.3, h * 0.13, 0, 0, Math.PI * 2);
      g.stroke();
      person(g, x + w * 0.36, y + h * 0.5, 17, "#d7a07c", "#3a5080");
      person(g, x + w * 0.62, y + h * 0.52, 17, "#c98b6a", "#803050");
      g.fillStyle = "rgba(8,7,12,0.76)";
      roundRect(g, x + 6, y + 6, 56, 15, 3);
      g.fill();
      g.fillStyle = "#fff";
      g.font = "700 8px Inter, sans-serif";
      g.fillText("12  -  11", x + 12, y + 16.5);
      g.fillStyle = "#f0d27a";
      g.font = "700 7px Inter, sans-serif";
      g.fillText("OT 0:18", x + w * 0.42, y + 16.5);
      g.fillStyle = "rgba(255,255,255,0.18)";
      g.fillRect(x + w * 0.22, y + h * 0.62, w * 0.56, 2);
      g.fillStyle = "rgba(255,255,255,0.74)";
      g.fillRect(x + 8, y + h - 16, 36, 2.2);
      g.fillRect(x + 8, y + h - 12, 24, 2.2);
      facecam(g, x + w - 32, y + h - 34, 28, 22, "#d7a07c", "#203050");
    } else {
      sky = g.createLinearGradient(x, y, x, y + h);
      sky.addColorStop(0, "#2e2040");
      sky.addColorStop(1, "#120e18");
      g.fillStyle = sky;
      g.fillRect(x, y, w, h);
      grd = g.createRadialGradient(x + w * 0.34, y + 8, 2, x + w * 0.34, y + 10, 28);
      grd.addColorStop(0, "rgba(255,210,140,0.4)");
      grd.addColorStop(1, "rgba(255,196,120,0)");
      g.fillStyle = grd;
      g.fillRect(x, y, w * 0.6, h * 0.5);
      person(g, x + w * 0.34, y + h * 0.48, h * 0.8, "#e2b08a", "#3a2a55");
      headset(g, x + w * 0.34, y + h * 0.48, h * 0.8);
      g.fillStyle = "rgba(8,7,12,0.7)";
      g.fillRect(x + w * 0.62, y + 4, w * 0.34, h - 8);
    }
  }

  function makeThumb(spec, w, h) {
    var c = document.createElement("canvas");
    c.width = Math.round(w * 2);
    c.height = Math.round(h * 2);
    var g = c.getContext("2d");
    g.scale(2, 2);
    var shell = g.createLinearGradient(0, 0, 0, h);
    shell.addColorStop(0, "#1a1624");
    shell.addColorStop(1, "#0e0c14");
    g.fillStyle = shell;
    roundRect(g, 0, 0, w, h, 8);
    g.fill();

    var pad = 5;
    var tw = w - pad * 2;
    var th = h - 32;
    g.save();
    roundRect(g, pad, pad, tw, th, 5);
    g.clip();
    paintScene(g, spec, pad, pad, tw, th);
    var shade = g.createLinearGradient(pad, pad, pad, pad + th);
    shade.addColorStop(0, "rgba(0,0,0,0.01)");
    shade.addColorStop(0.72, "rgba(0,0,0,0.04)");
    shade.addColorStop(1, "rgba(0,0,0,0.22)");
    g.fillStyle = shade;
    g.fillRect(pad, pad, tw, th);
    var vig = g.createRadialGradient(pad + tw * 0.5, pad + th * 0.42, th * 0.22, pad + tw * 0.5, pad + th * 0.5, tw * 0.78);
    vig.addColorStop(0, "rgba(0,0,0,0)");
    vig.addColorStop(1, "rgba(0,0,0,0.22)");
    g.fillStyle = vig;
    g.fillRect(pad, pad, tw, th);
    g.restore();

    if (spec.live) {
      g.fillStyle = "#ff3d7a";
      roundRect(g, pad + 4, pad + 4, 28, 12, 3);
      g.fill();
      g.fillStyle = "#fff";
      g.font = "700 7px Inter, sans-serif";
      g.fillText("LIVE", pad + 8, pad + 12.6);
    } else {
      g.fillStyle = "rgba(8,7,12,0.76)";
      roundRect(g, pad + 4, pad + 4, 36, 12, 3);
      g.fill();
      g.fillStyle = "#efeaf6";
      g.font = "600 7px Inter, sans-serif";
      g.fillText(spec.dur, pad + 8, pad + 12.6);
    }

    g.fillStyle = "rgba(8,7,12,0.74)";
    roundRect(g, w - pad - 36, pad + 4, 32, 12, 3);
    g.fill();
    g.fillStyle = "#f4eefe";
    g.font = "600 7px Inter, sans-serif";
    g.fillText(spec.viewers, w - pad - 31, pad + 12.6);

    g.fillStyle = "#c9b6ff";
    g.beginPath();
    g.arc(pad + 7, h - 17, 5.5, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = "#f3eefc";
    g.font = "600 8px Inter, sans-serif";
    g.fillText(spec.creator, pad + 16, h - 18);
    g.fillStyle = "#c4bad4";
    g.font = "500 8px Inter, sans-serif";
    var title = spec.title.length > 28 ? spec.title.slice(0, 27) + "…" : spec.title;
    g.fillText(title, pad, h - 6);

    g.strokeStyle = "rgba(177, 76, 255, 0.34)";
    g.lineWidth = 1;
    roundRect(g, 0.5, 0.5, w - 1, h - 1, 8);
    g.stroke();
    return c;
  }

  function layout() {
    var mobile = mobileMq.matches;
    cardW = mobile ? 158 : 204;
    cardH = mobile ? 98 : 124;
    gap = mobile ? 8 : 10;
    var colW = cardW + gap;
    var count = Math.max(3, Math.ceil(cssW / colW) + 1);
    var rows = Math.ceil(cssH / (cardH + gap)) + 3;
    cols = [];
    cards = [];
    thumbs = STREAMS.map(function (spec) { return makeThumb(spec, cardW, cardH); });
    for (var c = 0; c < count; c++) {
      cols.push({
        x: c * colW - (c % 2) * 16,
        y: (c * 41) % (cardH + gap),
        speed: ((mobile ? 10 : 14) + (c % 3) * 2.2) * (c % 2 === 0 ? 1 : -1),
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

  function makeSpider() {
    var scale = mobileMq.matches ? 1.62 : 2.78;
    var x = cssW * (mobileMq.matches ? 0.74 : 0.72);
    var y = Math.min(cssH * 0.2, mobileMq.matches ? 148 : 176);
    var legs = [];
    var bases = [
      { side: -1, ang: -2.62, reach: 46 },
      { side: 1, ang: -2.62, reach: 46 },
      { side: -1, ang: -1.92, reach: 58 },
      { side: 1, ang: -1.92, reach: 58 },
      { side: -1, ang: -1.18, reach: 58 },
      { side: 1, ang: -1.18, reach: 58 },
      { side: -1, ang: -0.48, reach: 46 },
      { side: 1, ang: -0.48, reach: 46 }
    ];
    for (var i = 0; i < 8; i++) {
      legs.push({
        side: bases[i].side,
        ang: bases[i].ang,
        reach: bases[i].reach,
        group: i % 2,
        footX: 0,
        footY: 0,
        plantX: 0,
        plantY: 0,
        fromX: 0,
        fromY: 0,
        toX: 0,
        toY: 0,
        swing: 0
      });
    }
    return {
      scale: scale,
      x: x,
      y: y,
      heading: -0.2,
      look: -0.2,
      speed: 34 * scale,
      dist: 0,
      state: "wander",
      target: null,
      silk: 0,
      eatT: 0,
      pounce: false,
      wanderT: 0,
      legs: legs,
      mouthX: x,
      mouthY: y
    };
  }

  function hipOf(leg) {
    var s = spider;
    var ang = s.heading + (leg.side < 0 ? leg.ang : -Math.PI - leg.ang);
    var dist = 11 * s.scale;
    return {
      x: s.x + Math.cos(s.heading) * (leg.ang > -1.5 ? 5 : -3) * s.scale + Math.cos(ang) * dist,
      y: s.y + Math.sin(s.heading) * (leg.ang > -1.5 ? 5 : -3) * s.scale + Math.sin(ang) * dist
    };
  }

  function plantTarget(leg) {
    var s = spider;
    var hip = hipOf(leg);
    var ang = s.heading + (leg.side < 0 ? leg.ang : -Math.PI - leg.ang);
    return {
      x: hip.x + Math.cos(ang) * leg.reach * s.scale,
      y: hip.y + Math.sin(ang) * leg.reach * s.scale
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

  function updateLegs() {
    var s = spider;
    var stride = 28 * s.scale;
    for (var i = 0; i < s.legs.length; i++) {
      var leg = s.legs[i];
      var phase = (s.dist / stride + leg.group * 0.5 + (i % 4) * 0.08) % 1;
      var target = plantTarget(leg);
      if (!leg.footX && !leg.footY) {
        leg.footX = target.x;
        leg.footY = target.y;
        leg.plantX = target.x;
        leg.plantY = target.y;
      }
      if (phase > 0.62) {
        if (leg.swing <= 0) {
          leg.fromX = leg.footX;
          leg.fromY = leg.footY;
          leg.toX = target.x + Math.cos(s.heading) * 9 * s.scale;
          leg.toY = target.y + Math.sin(s.heading) * 9 * s.scale;
        }
        leg.swing = clamp((phase - 0.62) / 0.38, 0, 1);
        var t = leg.swing * leg.swing * (3 - 2 * leg.swing);
        var lift = Math.sin(t * Math.PI) * 7 * s.scale;
        leg.footX = lerp(leg.fromX, leg.toX, t);
        leg.footY = lerp(leg.fromY, leg.toY, t) - lift;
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
      if (p.y + p.h < -10 || p.y > cssH + 10 || p.x + p.w < 0 || p.x > cssW) continue;
      list.push({ card: card, pos: p, cx: p.x + p.w / 2, cy: p.y + p.h / 2 });
    }
    return list;
  }

  function pickTarget() {
    var list = visibleCards();
    var best = null;
    var bestScore = 1e9;
    var box = stageBox();
    for (var i = 0; i < list.length; i++) {
      var item = list[i];
      var d = hypot(item.cx - spider.x, item.cy - spider.y);
      var score = d + (item.cx < cssW * 0.5 ? 220 : 0) + (item.cy > Math.min(cssH * 0.52, 500) ? 180 : 0) + (coveredByStage(item.cx, item.cy) ? 420 : 0) + (box && item.cy > box.y - 70 ? 260 : 0);
      if (score < bestScore && d > 36) {
        bestScore = score;
        best = item;
      }
    }
    return best;
  }

  function spawnClips(x, y, specIndex) {
    var count = Math.random() > 0.35 ? 2 : 1;
    var box = stageBox();
    y = Math.max(96, y - 28);
    if (box) y = Math.min(y, box.y - 86);
    x = clamp(x, cssW * 0.52, cssW - 70);
    for (var i = 0; i < count; i++) {
      clips.push({
        x: x + (i === 0 ? -28 : 34),
        y: y - 18,
        vx: (i === 0 ? -16 : 20),
        vy: -58 - Math.random() * 14,
        life: 0,
        max: 2.35,
        dur: i === 0 ? "0:24" : "0:18",
        rot: i === 0 ? -0.08 : 0.1,
        spec: specIndex
      });
    }
  }

  function burst(box, mx, my) {
    var n = mobileMq.matches ? 22 : 36;
    for (var i = 0; i < n; i++) {
      particles.push({
        x: box.x + Math.random() * box.w,
        y: box.y + Math.random() * box.h,
        tx: mx,
        ty: my,
        life: 0,
        max: 0.42 + Math.random() * 0.28,
        hue: Math.random() > 0.5 ? PINK : PURPLE
      });
    }
    for (var s = 0; s < 8; s++) {
      shards.push({
        x: box.x + box.w * 0.5,
        y: box.y + box.h * 0.5,
        vx: (Math.random() - 0.5) * 90,
        vy: (Math.random() - 0.5) * 70,
        rot: Math.random() * Math.PI,
        life: 0,
        max: 0.38 + Math.random() * 0.18,
        w: 8 + Math.random() * 10,
        h: 5 + Math.random() * 7
      });
    }
  }

  function updateSpider(dt) {
    var s = spider;
    s.wanderT += dt;
    huntWait -= dt;

    if (s.state === "wander" && huntWait <= 0) {
      var t = pickTarget();
      if (t) {
        s.target = t;
        s.state = "stalk";
        s.pounce = Math.random() > 0.55;
      } else huntWait = 0.7;
    }

    var desired = s.heading;
    var speed = s.speed;
    if (s.state === "stalk" && s.target) {
      var live = null;
      var vis = visibleCards();
      for (var i = 0; i < vis.length; i++) if (vis[i].card.id === s.target.card.id) live = vis[i];
      if (!live) {
        s.state = "wander";
        s.target = null;
        huntWait = 1.2;
      } else {
        s.target = live;
        desired = Math.atan2(live.cy - s.y, live.cx - s.x);
        var dist = hypot(live.cx - s.x, live.cy - s.y);
        speed = dist > 90 ? s.speed * 1.28 : s.speed * 0.58;
        if (dist < 62 * s.scale) {
          s.state = "lock";
          s.eatT = 0;
        }
      }
    } else if (s.state === "lock") {
      speed = s.speed * 0.1;
      if (s.target) desired = Math.atan2(s.target.cy - s.y, s.target.cx - s.x);
      s.eatT += dt;
      if (s.eatT > 0.32) {
        s.state = "strike";
        s.silk = 0;
        s.eatT = 0;
      }
    } else if (s.state === "strike") {
      speed = s.pounce ? s.speed * 1.8 : 0;
      if (s.target) desired = Math.atan2(s.target.cy - s.y, s.target.cx - s.x);
      s.eatT += dt;
      if (!s.pounce) s.silk = s.eatT < 0.14 ? s.eatT / 0.14 : s.eatT < 0.36 ? 1 : Math.max(0, 1 - (s.eatT - 0.36) / 0.16);
      if (s.eatT > 0.16 && s.target && s.target.card.eaten === 0) {
        s.target.card.eaten = 0.001;
        s.target.card.flash = 1;
        burst(s.target.pos, s.mouthX, s.mouthY);
      }
      if (s.eatT > 0.54) {
        if (s.target) spawnClips(s.target.cx, s.target.cy, s.target.card.spec);
        s.state = "wander";
        s.target = null;
        s.silk = 0;
        huntWait = 3.1 + Math.random() * 1.4;
      }
    } else {
      desired = s.heading + Math.sin(s.wanderT * 0.5) * 0.5 + Math.sin(s.wanderT * 0.19) * 0.22;
      var margin = 72 * s.scale;
      var leftBound = cssW * (mobileMq.matches ? 0.4 : 0.48);
      if (s.x < Math.max(margin, leftBound)) desired = 0.08;
      if (s.x > cssW - margin) desired = Math.PI - 0.08;
      if (s.y < margin) desired = Math.PI / 2;
      if (s.y > cssH - margin) desired = -Math.PI / 2;
    }

    s.heading += angDiff(s.heading, desired) * Math.min(1, dt * (s.state === "wander" ? 1.7 : 3.8));
    var lookTarget = s.target ? Math.atan2(s.target.cy - s.y, s.target.cx - s.x) : s.heading;
    s.look += angDiff(s.look, lookTarget) * Math.min(1, dt * 6.8);
    s.x += Math.cos(s.heading) * speed * dt;
    s.y += Math.sin(s.heading) * speed * dt;
    var leftBound = cssW * (mobileMq.matches ? 0.4 : 0.48);
    if (s.x < leftBound) {
      s.x = leftBound;
      if (s.state === "wander") s.heading = 0.1;
    }
    var box = stageBox();
    var clear = 34 * s.scale;
    if (box && s.x > box.x - 28 && s.x < box.x + box.w + 28 && s.y > box.y - clear) {
      s.y = box.y - clear;
      if (s.state === "wander" || s.state === "stalk") s.heading = -Math.PI / 2 + Math.sin(s.wanderT) * 0.35;
    }
    s.dist += Math.max(speed, 8) * dt;
    s.mouthX = s.x + Math.cos(s.look) * 20 * s.scale;
    s.mouthY = s.y + Math.sin(s.look) * 20 * s.scale;
    updateLegs();
  }

  function drawChat(x, y, w, h, seed) {
    ctx.save();
    ctx.beginPath();
    ctx.rect(x, y, w, h);
    ctx.clip();
    for (var i = 0; i < 5; i++) {
      var line = CHAT[(i + seed) % CHAT.length];
      var yy = y + h - ((time * 16 + i * 12 + seed * 3) % (h + 12));
      ctx.fillStyle = i % 2 ? "rgba(201,182,255,0.9)" : "rgba(255,122,184,0.88)";
      ctx.font = "600 6px Inter, sans-serif";
      ctx.fillText(line[0], x + 3, yy);
      ctx.fillStyle = "rgba(236,230,246,0.78)";
      ctx.font = "500 6px Inter, sans-serif";
      ctx.fillText(line[1], x + 22, yy);
    }
    ctx.restore();
  }

  function drawLiveBits(card, p) {
    var spec = STREAMS[card.spec];
    var thumbH = p.h - 32;
    if (spec.kind === "react") drawChat(p.x + p.w * 0.62, p.y + p.h * 0.42, p.w * 0.32, thumbH * 0.42, card.row);
    if (spec.kind === "chat" || spec.kind === "podcast") drawChat(p.x + p.w * 0.64, p.y + 12, p.w * 0.3, thumbH - 16, card.col);
    if (spec.kind === "fps" && Math.sin(time * 9 + card.row) > 0.55) {
      ctx.fillStyle = "rgba(255,230,160,0.85)";
      ctx.fillRect(p.x + p.w * 0.4, p.y + thumbH * 0.52, 5, 2);
    }
    if (spec.kind === "race") {
      var dash = (time * 28 + card.col * 7) % 14;
      ctx.strokeStyle = "rgba(255,220,120,0.55)";
      ctx.setLineDash([4, 6]);
      ctx.lineDashOffset = -dash;
      ctx.beginPath();
      ctx.moveTo(p.x + p.w * 0.5, p.y + thumbH * 0.52);
      ctx.lineTo(p.x + p.w * 0.53, p.y + thumbH - 2);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    if (spec.kind === "irl") {
      ctx.strokeStyle = "rgba(180,200,255,0.22)";
      for (var r = 0; r < 5; r++) {
        var rx = p.x + 10 + ((time * 40 + r * 18 + card.row * 5) % (p.w - 20));
        ctx.beginPath();
        ctx.moveTo(rx, p.y + 10);
        ctx.lineTo(rx - 3, p.y + 22);
        ctx.stroke();
      }
    }
    if (!spec.live) {
      var prog = (time * 0.08 + card.col * 0.13) % 1;
      ctx.fillStyle = "rgba(255,255,255,0.2)";
      ctx.fillRect(p.x + 6, p.y + p.h - 34, p.w - 12, 2);
      ctx.fillStyle = PINK;
      ctx.fillRect(p.x + 6, p.y + p.h - 34, (p.w - 12) * prog, 2);
    } else if (Math.sin(time * 4 + card.row) > 0.15) {
      ctx.fillStyle = "rgba(255,61,122,0.95)";
      roundRect(ctx, p.x + 9, p.y + 9, 28, 12, 3);
      ctx.fill();
      ctx.fillStyle = "#fff";
      ctx.font = "700 7px Inter, sans-serif";
      ctx.fillText("LIVE", p.x + 13, p.y + 17.6);
    }
  }

  function drawCard(card) {
    var p = cardPos(card);
    if (p.y + p.h < -20 || p.y > cssH + 20) return;
    ctx.save();
    if (card.eaten > 0) {
      var k = clamp(card.eaten, 0, 1);
      ctx.globalAlpha = 1 - k * 0.94;
      ctx.translate(p.x + p.w / 2, p.y + p.h / 2);
      ctx.scale(1 - k * 0.34, 1 - k * 0.55);
      ctx.translate(-(p.x + p.w / 2), -(p.y + p.h / 2));
      if (card.flash > 0) {
        ctx.shadowColor = PINK;
        ctx.shadowBlur = 20 * card.flash;
      }
    }
    ctx.drawImage(thumbs[card.spec], p.x, p.y, p.w, p.h);
    if (card.eaten <= 0) drawLiveBits(card, p);
    if (card.eaten > 0 && card.eaten < 1) {
      ctx.globalAlpha = 0.45 * (1 - card.eaten);
      ctx.strokeStyle = Math.sin(time * 30) > 0 ? PINK : PURPLE;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(p.x + 8, p.y + 8);
      ctx.lineTo(p.x + p.w - 10, p.y + p.h - 12);
      ctx.moveTo(p.x + p.w - 12, p.y + 10);
      ctx.lineTo(p.x + 12, p.y + p.h - 8);
      ctx.stroke();
    }
    ctx.restore();
  }

  function drawGrid() {
    ctx.fillStyle = INK;
    ctx.fillRect(0, 0, cssW, cssH);
    for (var i = 0; i < cards.length; i++) drawCard(cards[i]);
  }

  function taper(x1, y1, x2, y2, w1, w2, rim) {
    var dx = x2 - x1;
    var dy = y2 - y1;
    var len = hypot(dx, dy) || 1;
    var nx = -dy / len;
    var ny = dx / len;
    var grd = ctx.createLinearGradient(x1 + nx * w1, y1 + ny * w1, x1 - nx * w1, y1 - ny * w1);
    grd.addColorStop(0, "#5a4a72");
    grd.addColorStop(0.28, "#2a2238");
    grd.addColorStop(0.62, "#14101c");
    grd.addColorStop(1, "#07060b");
    ctx.beginPath();
    ctx.moveTo(x1 + nx * w1, y1 + ny * w1);
    ctx.lineTo(x2 + nx * w2, y2 + ny * w2);
    ctx.lineTo(x2 - nx * w2, y2 - ny * w2);
    ctx.lineTo(x1 - nx * w1, y1 - ny * w1);
    ctx.closePath();
    ctx.fillStyle = grd;
    ctx.fill();
    ctx.strokeStyle = rim;
    ctx.lineWidth = 0.85;
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(x1 + nx * w1 * 0.55, y1 + ny * w1 * 0.55);
    ctx.lineTo(x2 + nx * w2 * 0.55, y2 + ny * w2 * 0.55);
    ctx.strokeStyle = "rgba(232,196,255,0.42)";
    ctx.lineWidth = Math.max(0.6, w1 * 0.28);
    ctx.stroke();
  }

  function joint(x, y, r) {
    var grd = ctx.createRadialGradient(x - r * 0.3, y - r * 0.3, r * 0.1, x, y, r);
    grd.addColorStop(0, "#6a5a82");
    grd.addColorStop(0.45, "#2a2238");
    grd.addColorStop(1, "#0c0a12");
    ctx.fillStyle = grd;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "rgba(232,164,255,0.55)";
    ctx.lineWidth = 0.7;
    ctx.stroke();
    ctx.fillStyle = "rgba(255,214,240,0.55)";
    ctx.beginPath();
    ctx.arc(x - r * 0.28, y - r * 0.28, r * 0.28, 0, Math.PI * 2);
    ctx.fill();
  }

  function drawLeg(leg) {
    var s = spider;
    var hip = hipOf(leg);
    var ang = Math.atan2(leg.footY - hip.y, leg.footX - hip.x);
    var coxaX = hip.x + Math.cos(ang) * 7.2 * s.scale;
    var coxaY = hip.y + Math.sin(ang) * 7.2 * s.scale;
    var ankleX = lerp(leg.footX, coxaX, 0.16);
    var ankleY = lerp(leg.footY, coxaY, 0.16);
    var knee = solveIk(coxaX, coxaY, ankleX, ankleY, 26 * s.scale, 30 * s.scale, leg.side);
    var tibiaX = lerp(knee.x, ankleX, 0.52);
    var tibiaY = lerp(knee.y, ankleY, 0.52);
    ctx.save();
    ctx.shadowColor = "rgba(177,76,255,0.34)";
    ctx.shadowBlur = 10 * s.scale;
    taper(hip.x, hip.y, coxaX, coxaY, 3.8 * s.scale, 3.05 * s.scale, "rgba(232,164,255,0.62)");
    taper(coxaX, coxaY, knee.x, knee.y, 3.45 * s.scale, 2.55 * s.scale, "rgba(232,164,255,0.55)");
    taper(knee.x, knee.y, tibiaX, tibiaY, 2.55 * s.scale, 1.9 * s.scale, "rgba(255,142,196,0.48)");
    taper(tibiaX, tibiaY, ankleX, ankleY, 1.9 * s.scale, 1.35 * s.scale, "rgba(255,122,184,0.42)");
    taper(ankleX, ankleY, leg.footX, leg.footY, 1.35 * s.scale, 0.55 * s.scale, "rgba(255,176,214,0.46)");
    ctx.restore();
    joint(coxaX, coxaY, 2.55 * s.scale);
    joint(knee.x, knee.y, 2.75 * s.scale);
    joint(tibiaX, tibiaY, 2.05 * s.scale);
    joint(ankleX, ankleY, 1.65 * s.scale);
    ctx.fillStyle = "#4a3a5c";
    ctx.beginPath();
    ctx.ellipse(leg.footX, leg.footY, 2.1 * s.scale, 1.35 * s.scale, ang, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "rgba(255,176,214,0.7)";
    ctx.beginPath();
    ctx.arc(leg.footX - 0.45 * s.scale, leg.footY - 0.4 * s.scale, 0.62 * s.scale, 0, Math.PI * 2);
    ctx.fill();
  }

  function drawSpider() {
    var s = spider;
    var i;
    ctx.save();
    ctx.fillStyle = "rgba(0,0,0,0.5)";
    ctx.beginPath();
    ctx.ellipse(s.x + 5, s.y + 14, 42 * s.scale, 18 * s.scale, s.heading, 0, Math.PI * 2);
    ctx.fill();

    ctx.save();
    ctx.globalAlpha = 0.2;
    ctx.fillStyle = PURPLE;
    ctx.beginPath();
    ctx.ellipse(s.x, s.y, 26 * s.scale, 16 * s.scale, s.look, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    for (i = 0; i < s.legs.length; i++) drawLeg(s.legs[i]);

    ctx.save();
    ctx.translate(s.x, s.y);
    ctx.rotate(s.look);

    ctx.beginPath();
    ctx.moveTo(-4.5 * s.scale, 0);
    ctx.bezierCurveTo(-7 * s.scale, -16.5 * s.scale, -22 * s.scale, -21 * s.scale, -35 * s.scale, -12 * s.scale);
    ctx.bezierCurveTo(-46 * s.scale, -4.5 * s.scale, -48 * s.scale, 6 * s.scale, -37 * s.scale, 13.5 * s.scale);
    ctx.bezierCurveTo(-24 * s.scale, 22 * s.scale, -8 * s.scale, 17 * s.scale, -4.5 * s.scale, 0);
    var abd = ctx.createRadialGradient(-26 * s.scale, -8 * s.scale, 2, -22 * s.scale, 1 * s.scale, 26 * s.scale);
    abd.addColorStop(0, "#6a5a86");
    abd.addColorStop(0.22, "#3a3150");
    abd.addColorStop(0.55, "#1a1524");
    abd.addColorStop(0.82, "#0c0a12");
    abd.addColorStop(1, "#050408");
    ctx.fillStyle = abd;
    ctx.fill();
    ctx.strokeStyle = "rgba(232,164,255,0.82)";
    ctx.lineWidth = 1.35 * s.scale;
    ctx.stroke();
    ctx.strokeStyle = "rgba(255,122,184,0.34)";
    ctx.lineWidth = 0.75 * s.scale;
    ctx.stroke();

    ctx.fillStyle = "rgba(255,255,255,0.38)";
    ctx.beginPath();
    ctx.ellipse(-29 * s.scale, -8.2 * s.scale, 9.2 * s.scale, 3.4 * s.scale, -0.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "rgba(255,176,214,0.22)";
    ctx.beginPath();
    ctx.ellipse(-18 * s.scale, 6.4 * s.scale, 7.4 * s.scale, 2.6 * s.scale, 0.3, 0, Math.PI * 2);
    ctx.fill();

    ctx.strokeStyle = "rgba(255,79,163,0.62)";
    ctx.lineWidth = 1.2 * s.scale;
    ctx.beginPath();
    ctx.moveTo(-33 * s.scale, -1.6 * s.scale);
    ctx.quadraticCurveTo(-22 * s.scale, 6 * s.scale, -12 * s.scale, -0.4 * s.scale);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(-31 * s.scale, 4.2 * s.scale);
    ctx.quadraticCurveTo(-20 * s.scale, 9 * s.scale, -11 * s.scale, 3.2 * s.scale);
    ctx.stroke();
    ctx.fillStyle = "rgba(255,79,163,0.28)";
    ctx.beginPath();
    ctx.moveTo(-27 * s.scale, -1.1 * s.scale);
    ctx.lineTo(-20.5 * s.scale, 3.6 * s.scale);
    ctx.lineTo(-14 * s.scale, -0.5 * s.scale);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = "#1a1422";
    ctx.beginPath();
    ctx.ellipse(-44 * s.scale, 1.2 * s.scale, 2.4 * s.scale, 1.5 * s.scale, 0.2, 0, Math.PI * 2);
    ctx.fill();

    ctx.beginPath();
    ctx.ellipse(4.6 * s.scale, 0, 13.2 * s.scale, 10.1 * s.scale, 0, 0, Math.PI * 2);
    var head = ctx.createRadialGradient(8.4 * s.scale, -3.8 * s.scale, 1, 4.2 * s.scale, 0, 15 * s.scale);
    head.addColorStop(0, "#6e6288");
    head.addColorStop(0.38, "#2c243c");
    head.addColorStop(0.72, "#14101c");
    head.addColorStop(1, "#08070c");
    ctx.fillStyle = head;
    ctx.fill();
    ctx.strokeStyle = "rgba(240,186,255,0.78)";
    ctx.lineWidth = 1.2 * s.scale;
    ctx.stroke();
    ctx.fillStyle = "rgba(255,255,255,0.22)";
    ctx.beginPath();
    ctx.ellipse(6.8 * s.scale, -4 * s.scale, 4.6 * s.scale, 2 * s.scale, -0.3, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "rgba(20,14,28,0.55)";
    ctx.lineWidth = 0.8 * s.scale;
    ctx.beginPath();
    ctx.moveTo(1.2 * s.scale, -6.4 * s.scale);
    ctx.quadraticCurveTo(5.4 * s.scale, 0, 1.2 * s.scale, 6.4 * s.scale);
    ctx.stroke();

    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    taper(9.2 * s.scale, -6.6 * s.scale, 16.4 * s.scale, -10.4 * s.scale, 1.7 * s.scale, 1.25 * s.scale, "rgba(232,164,255,0.55)");
    taper(16.4 * s.scale, -10.4 * s.scale, 20.2 * s.scale, -5.4 * s.scale, 1.25 * s.scale, 0.85 * s.scale, "rgba(255,142,196,0.5)");
    taper(9.2 * s.scale, 6.6 * s.scale, 16.4 * s.scale, 10.4 * s.scale, 1.7 * s.scale, 1.25 * s.scale, "rgba(232,164,255,0.55)");
    taper(16.4 * s.scale, 10.4 * s.scale, 20.2 * s.scale, 5.4 * s.scale, 1.25 * s.scale, 0.85 * s.scale, "rgba(255,142,196,0.5)");
    joint(16.4 * s.scale, -10.4 * s.scale, 1.35 * s.scale);
    joint(16.4 * s.scale, 10.4 * s.scale, 1.35 * s.scale);
    ctx.fillStyle = "#3a2c4c";
    ctx.beginPath();
    ctx.arc(20.2 * s.scale, -5.4 * s.scale, 1.45 * s.scale, 0, Math.PI * 2);
    ctx.arc(20.2 * s.scale, 5.4 * s.scale, 1.45 * s.scale, 0, Math.PI * 2);
    ctx.fill();

    var eyes = [[10.4, -2.5], [10.4, 2.5], [8.2, -4.7], [8.2, 4.7], [12.1, -1.2], [12.1, 1.2], [6.9, -2.8], [6.9, 2.8]];
    for (i = 0; i < eyes.length; i++) {
      ctx.fillStyle = "rgba(255,122,184,0.4)";
      ctx.beginPath();
      ctx.arc(eyes[i][0] * s.scale, eyes[i][1] * s.scale, (i < 2 ? 2.55 : 1.7) * s.scale, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = i < 2 ? "#ffe0f2" : "#ff9acc";
      ctx.beginPath();
      ctx.arc(eyes[i][0] * s.scale, eyes[i][1] * s.scale, (i < 2 ? 1.25 : 0.8) * s.scale, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#140c1a";
      ctx.beginPath();
      ctx.arc(eyes[i][0] * s.scale + 0.2 * s.scale, eyes[i][1] * s.scale, (i < 2 ? 0.46 : 0.3) * s.scale, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.fillStyle = "#241c30";
    ctx.beginPath();
    ctx.moveTo(13.6 * s.scale, -2.5 * s.scale);
    ctx.quadraticCurveTo(18.4 * s.scale, -1.8 * s.scale, 20.4 * s.scale, -0.2 * s.scale);
    ctx.lineTo(13.8 * s.scale, 0.2 * s.scale);
    ctx.closePath();
    ctx.fill();
    ctx.beginPath();
    ctx.moveTo(13.6 * s.scale, 2.5 * s.scale);
    ctx.quadraticCurveTo(18.4 * s.scale, 1.8 * s.scale, 20.4 * s.scale, 0.2 * s.scale);
    ctx.lineTo(13.8 * s.scale, -0.2 * s.scale);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = "rgba(255,186,220,0.78)";
    ctx.lineWidth = 0.75 * s.scale;
    ctx.stroke();
    ctx.fillStyle = "rgba(255,122,184,0.55)";
    ctx.beginPath();
    ctx.arc(19.6 * s.scale, -0.15 * s.scale, 0.7 * s.scale, 0, Math.PI * 2);
    ctx.arc(19.6 * s.scale, 0.15 * s.scale, 0.7 * s.scale, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    if (s.silk > 0.02 && s.target) {
      var tx = lerp(s.mouthX, s.target.cx, s.silk);
      var ty = lerp(s.mouthY, s.target.cy, s.silk);
      ctx.strokeStyle = PINK;
      ctx.lineWidth = 2.4 * s.scale;
      ctx.shadowColor = PURPLE;
      ctx.shadowBlur = 18;
      ctx.beginPath();
      ctx.moveTo(s.mouthX, s.mouthY);
      ctx.quadraticCurveTo((s.mouthX + tx) / 2, (s.mouthY + ty) / 2 - 12, tx, ty);
      ctx.stroke();
      ctx.shadowBlur = 0;
      ctx.strokeStyle = "rgba(255,255,255,0.78)";
      ctx.lineWidth = 0.9;
      ctx.stroke();
      ctx.fillStyle = "rgba(255,122,184,0.9)";
      ctx.beginPath();
      ctx.arc(tx, ty, 3.6 * s.scale, 0, Math.PI * 2);
      ctx.fill();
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
      ctx.shadowColor = "rgba(177,76,255,0.7)";
      ctx.shadowBlur = 18;
      roundRect(ctx, -w / 2, -h / 2, w, h, 9);
      ctx.fillStyle = "#16121f";
      ctx.fill();
      ctx.shadowBlur = 0;
      ctx.save();
      roundRect(ctx, -w / 2 + 4, -h / 2 + 4, w - 8, h - 22, 6);
      ctx.clip();
      var spec = STREAMS[c.spec] || STREAMS[0];
      var gx = -w / 2 + 4;
      var gy = -h / 2 + 4;
      var gw = w - 8;
      var gh = (h - 26) * 0.62;
      paintScene(ctx, spec, gx, gy, gw, gh);
      facecam(ctx, gx, gy + gh, gw, (h - 26) * 0.38, "#e2b08a", "#3a2a55");
      ctx.restore();
      ctx.strokeStyle = "#ff7ac0";
      ctx.lineWidth = 1.7;
      roundRect(ctx, -w / 2, -h / 2, w, h, 9);
      ctx.stroke();
      ctx.fillStyle = "#fff";
      ctx.beginPath();
      ctx.moveTo(-4, -2);
      ctx.lineTo(-4, 8);
      ctx.lineTo(6, 3);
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
      ctx.fillRect(p.x, p.y, 2.4, 2.4);
    }
    for (var j = 0; j < shards.length; j++) {
      var sh = shards[j];
      ctx.save();
      ctx.globalAlpha = 1 - sh.life / sh.max;
      ctx.translate(sh.x, sh.y);
      ctx.rotate(sh.rot);
      ctx.fillStyle = "rgba(255,122,184,0.7)";
      ctx.fillRect(-sh.w / 2, -sh.h / 2, sh.w, sh.h);
      ctx.restore();
    }
    ctx.globalAlpha = 1;
  }

  function stepCards(dt) {
    for (var c = 0; c < cols.length; c++) cols[c].y += cols[c].speed * dt;
    for (var i = 0; i < cards.length; i++) {
      var card = cards[i];
      if (card.flash > 0) card.flash = Math.max(0, card.flash - dt * 2.4);
      if (card.eaten > 0 && card.eaten < 1) card.eaten = Math.min(1, card.eaten + dt * 1.65);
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
    for (var k = shards.length - 1; k >= 0; k--) {
      var sh = shards[k];
      sh.life += dt;
      sh.x += sh.vx * dt;
      sh.y += sh.vy * dt;
      sh.rot += dt * 6;
      if (sh.life >= sh.max) shards.splice(k, 1);
    }
  }

  function paint() {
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
    huntWait = 0.45;
    updateLegs();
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

  resize();
  if (!reduce) start();
})();
