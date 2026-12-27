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
  assert.match(html, /<script src="backscreen\.js\?v=3" defer><\/script>/);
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
});
