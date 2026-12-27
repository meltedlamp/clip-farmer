import assert from "node:assert/strict";
import test from "node:test";
import { existsSync, readFileSync } from "node:fs";

function read(name) {
  return readFileSync(new URL("../" + name, import.meta.url), "utf8");
}

test("landing page ships a CSP-safe backscreen canvas and external script", () => {
  const html = read("index.html");
  assert.equal(existsSync(new URL("../backscreen.js", import.meta.url)), true);
  assert.match(html, /id="backscreen"/);
  assert.match(html, /class="backscreen-scrim"/);
  assert.match(html, /<script src="backscreen\.js\?v=14" defer><\/script>/);
  const inlineScripts = html.match(/<script(?![^>]*\bsrc=)[^>]*>[\s\S]*?<\/script>/g) || [];
  for (const block of inlineScripts) {
    assert.equal(block.includes("backscreen"), false);
    assert.equal(block.includes("requestAnimationFrame"), false);
  }
});

test("backscreen animation respects motion, visibility, and pixel density", () => {
  const js = read("backscreen.js");
  assert.match(js, /prefers-reduced-motion:\s*reduce/);
  assert.match(js, /requestAnimationFrame/);
  assert.match(js, /devicePixelRatio/);
  assert.match(js, /document\.hidden/);
  assert.match(js, /visibilitychange/);
  assert.equal(js.includes("https://"), false);
  assert.equal(js.includes("cdn."), false);
  assert.match(js, /media\/streams\/01-ishowspeed\.webp/);
  assert.match(js, /cropPortrait/);
  assert.match(js, /swingGroup/);
  assert.match(js, /gripSurface/);
  assert.match(js, /group: 0/);
  assert.match(js, /group: 1/);
  assert.match(js, /overstretched/);
  assert.match(js, /pickRoamPoint/);
  assert.match(js, /drawSegShadow/);
  assert.match(js, /foreshort/);
  assert.match(js, /beginLegSwing/);
  assert.match(js, /bodyPose/);
  assert.match(js, /leg.delay/);
  assert.match(js, /leg.swinging/);
  assert.match(js, /!leg.swinging/);
  assert.match(js, /pauseCool/);
  assert.match(js, /L1 R2 L3 R4/);
  assert.equal(js.includes("fillText(spider.state"), false);
});

test("backscreen stream thumbnails are local photographic assets", () => {
  const js = read("backscreen.js");
  const files = [...js.matchAll(/media\/streams\/[a-z0-9-]+\.webp/g)].map((m) => m[0]);
  assert.ok(files.length >= 16);
  for (const file of new Set(files)) {
    assert.equal(existsSync(new URL("../" + file, import.meta.url)), true);
  }
});
