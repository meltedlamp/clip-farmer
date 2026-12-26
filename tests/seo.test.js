import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";

const TITLE = "Clip Farmer — Free tool for planning Shorts, Reels, and TikTok clips";
const DESCRIPTION =
  "Plan short clips for YouTube Shorts, Instagram Reels, and TikTok from a longer video. Six steps suggest moments, hooks, scripts, titles, and captions. Free, desktop and mobile, no watermark.";
const IMAGE = "https://clipfarmer-epx.pages.dev/og-image.png";

function read(name) {
  return readFileSync(new URL("../" + name, import.meta.url), "utf8");
}

function pngSize(name) {
  const buf = readFileSync(new URL("../" + name, import.meta.url));
  assert.equal(buf.subarray(1, 4).toString("ascii"), "PNG");
  return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) };
}

function assertSocialHead(html, canonical) {
  assert.match(html, new RegExp("<title>" + TITLE.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "</title>"));
  assert.match(html, /name="description"/);
  assert.ok(html.includes(DESCRIPTION));
  assert.ok(html.includes('<link rel="canonical" href="' + canonical + '" />'));
  assert.ok(html.includes('property="og:type" content="website"'));
  assert.ok(html.includes('property="og:site_name" content="Clip Farmer"'));
  assert.ok(html.includes('property="og:title" content="' + TITLE + '"'));
  assert.ok(html.includes('property="og:url" content="' + canonical + '"'));
  assert.ok(html.includes('property="og:image" content="' + IMAGE + '"'));
  assert.ok(html.includes('property="og:image:width" content="1270"'));
  assert.ok(html.includes('property="og:image:height" content="760"'));
  assert.ok(html.includes('property="og:image:alt"'));
  assert.ok(html.includes('name="twitter:card" content="summary_large_image"'));
  assert.ok(html.includes('name="twitter:site" content="@melted_lam"'));
  assert.ok(html.includes('name="twitter:title" content="' + TITLE + '"'));
  assert.ok(html.includes('name="twitter:image" content="' + IMAGE + '"'));
}

test("landing page has social preview tags and SoftwareApplication JSON-LD", () => {
  const html = read("index.html");
  assertSocialHead(html, "https://clipfarmer-epx.pages.dev/");
  const match = html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/);
  assert.ok(match, "JSON-LD block is missing");
  const data = JSON.parse(match[1]);
  assert.equal(data["@type"], "SoftwareApplication");
  assert.equal(data.applicationCategory, "MultimediaApplication");
  assert.equal(data.operatingSystem, "Web");
  assert.equal(data.url, "https://clipfarmer-epx.pages.dev");
  assert.equal(data.offers["@type"], "Offer");
  assert.equal(data.offers.price, "0");
});

test("app page has social preview tags and its own canonical URL", () => {
  const html = read("app.html");
  assertSocialHead(html, "https://clipfarmer-epx.pages.dev/app");
  assert.equal(html.includes("application/ld+json"), false);
});

test("static SEO files are present at the site root", () => {
  assert.deepEqual(pngSize("og-image.png"), { width: 1270, height: 760 });
  const robots = read("robots.txt");
  assert.match(robots, /User-agent:\s*\*/);
  assert.match(robots, /Allow:\s*\//);
  assert.match(robots, /Sitemap:\s*https:\/\/clipfarmer-epx\.pages\.dev\/sitemap\.xml/);
  const sitemap = read("sitemap.xml");
  assert.match(sitemap, /<loc>https:\/\/clipfarmer-epx\.pages\.dev\/<\/loc>/);
  assert.match(sitemap, /<loc>https:\/\/clipfarmer-epx\.pages\.dev\/app<\/loc>/);
});

test("Pages deploy stages the social preview and SEO files", () => {
  const workflow = read(".github/workflows/deploy-pages.yml");
  assert.match(workflow, /og-image\.png/);
  assert.match(workflow, /robots\.txt/);
  assert.match(workflow, /sitemap\.xml/);
  assert.match(workflow, /test -f _site\/og-image\.png/);
  assert.match(workflow, /test -f _site\/robots\.txt/);
  assert.match(workflow, /test -f _site\/sitemap\.xml/);
});
