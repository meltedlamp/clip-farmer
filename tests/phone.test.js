import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync, existsSync } from "node:fs";
import vm from "node:vm";
import worker from "../_worker.js";

function loadPhone() {
  const src = readFileSync(new URL("../phone.js", import.meta.url), "utf8");
  const sandbox = { console };
  sandbox.globalThis = sandbox;
  vm.runInNewContext(src, sandbox);
  return sandbox.CFPhone;
}

const Phone = loadPhone();

const iphone = {
  ua: "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
  platform: "iPhone",
  maxTouchPoints: 5,
  width: 390,
  coarse: true,
  hardwareConcurrency: 6,
  isolated: true
};

const android = {
  ua: "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
  platform: "Linux armv8l",
  maxTouchPoints: 5,
  width: 360,
  coarse: true,
  deviceMemory: 4,
  hardwareConcurrency: 8,
  isolated: true
};

const desktop = {
  ua: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
  platform: "Win32",
  maxTouchPoints: 0,
  width: 1280,
  coarse: false,
  deviceMemory: 8,
  hardwareConcurrency: 8,
  isolated: true
};

test("phone detection covers iPhone, Android, iPadOS desktop UA, and desktop", () => {
  assert.equal(Phone.isPhoneLike(iphone), true);
  assert.equal(Phone.isIOS(iphone.ua, iphone.platform, iphone.maxTouchPoints), true);
  assert.equal(Phone.isPhoneLike(android), true);
  assert.equal(Phone.isAndroid(android.ua), true);
  assert.equal(Phone.isIOS("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", "MacIntel", 5), true);
  assert.equal(Phone.isPhoneLike(desktop), false);
});

test("Phone Mode turns on heavy-helper safeguards and shorter generate defaults", () => {
  const phone = Phone.phoneMode(iphone);
  assert.equal(phone.on, true);
  assert.equal(phone.disableHeavyHelpers, true);
  assert.equal(phone.recommendMinutes, 5);
  assert.equal(phone.generateSeconds, 15);
  assert.equal(Phone.phoneMode(android).generateSeconds, 15);
  assert.equal(phone.generateVoice, "none");
  const desk = Phone.phoneMode(desktop);
  assert.equal(desk.on, false);
  assert.equal(desk.disableHeavyHelpers, false);
  assert.equal(desk.recommendMinutes, 20);
});

test("weakDevice treats phones without deviceMemory as memory-tight", () => {
  assert.equal(Phone.weakDevice(iphone), true);
  assert.equal(Phone.weakDevice(android), true);
  assert.equal(Phone.weakDevice(desktop), false);
  assert.equal(Phone.weakDevice({ ...desktop, deviceMemory: 2 }), true);
});

test("phone fallbacks explain isolation, memory, Camera Roll size, and install steps", () => {
  assert.match(Phone.isolationMessage({ ...iphone, isolated: false }), /Safari/);
  assert.match(Phone.isolationMessage({ ...android, isolated: false }), /Chrome/);
  assert.equal(Phone.isolationMessage(iphone), "");
  assert.match(Phone.memoryFailMessage(iphone), /YouTube or Twitch/);
  assert.match(Phone.editorFailMessage(android), /cloud clipping/);
  const note = Phone.phoneFileNote({ size: 220 * 1024 * 1024 }, 8 * 60, iphone);
  assert.match(note, /Camera Roll/);
  assert.match(note, /5 minutes/);
  assert.equal(Phone.phoneFileNote({ size: 12 * 1024 * 1024 }, 40, iphone), "");
  assert.equal(Phone.installSteps("ios").join(" | "), "Tap the Share button in Safari. | Tap Add to Home Screen, then Add.");
  assert.equal(Phone.installKind(iphone), "ios");
  assert.equal(Phone.installKind(android), "android");
  assert.equal(Phone.installKind({ ...iphone, displayMode: "standalone" }), "installed");
  assert.match(Phone.phoneChatReply(), /Save to Phone/);
  assert.equal(Phone.shareLabel(iphone), "Save to Phone / Share");
});

test("share helper only accepts a real canShare files check", () => {
  const file = { name: "clip.mp4", type: "video/mp4" };
  assert.equal(Phone.canShareFiles(null, file), false);
  assert.equal(Phone.canShareFiles({ share() {}, canShare() { return true; } }, file), true);
  assert.equal(Phone.canShareFiles({ share() {}, canShare() { throw new Error("no"); } }, file), false);
});

test("service worker cache policy bypasses API, auth, admin, and downloads", () => {
  assert.equal(Phone.cachePolicy("/api/ai"), "bypass");
  assert.equal(Phone.cachePolicy("/api/clipserver/jobs"), "bypass");
  assert.equal(Phone.cachePolicy("/download/ClipFarmer-Windows.zip"), "bypass");
  assert.equal(Phone.cachePolicy("/admin"), "bypass");
  assert.equal(Phone.cachePolicy("/login"), "bypass");
  assert.equal(Phone.cachePolicy("/app"), "network-first");
  assert.equal(Phone.cachePolicy("/manifest.webmanifest"), "network-first");
  const sw = readFileSync(new URL("../sw.js", import.meta.url), "utf8");
  assert.match(sw, /\/api\//);
  assert.match(sw, /\/download\//);
  assert.match(sw, /network-first|fetch\(request\)/);
  assert.doesNotMatch(sw, /cache\.addAll\(\[[^\]]*\/api\//);
});

test("PWA manifest, icons, and phone setup markup are present", () => {
  const manifest = JSON.parse(readFileSync(new URL("../manifest.webmanifest", import.meta.url), "utf8"));
  assert.equal(manifest.name, "Clip Farmer");
  assert.equal(manifest.start_url, "/app");
  assert.equal(manifest.display, "standalone");
  assert.ok(manifest.icons.some((icon) => icon.sizes === "192x192"));
  assert.ok(manifest.icons.some((icon) => icon.sizes === "512x512"));
  for (const file of ["icons/icon-192.png", "icons/icon-512.png", "icons/apple-touch-icon.png", "sw.js", "phone.js", "phone-setup.js", "phone.css"]) {
    assert.equal(existsSync(new URL("../" + file, import.meta.url)), true, file);
  }
  const app = readFileSync(new URL("../app.html", import.meta.url), "utf8");
  assert.match(app, /viewport-fit=cover/);
  assert.match(app, /apple-mobile-web-app-capable/);
  assert.match(app, /manifest\.webmanifest/);
  assert.match(app, /Use on Phone \/ Install App/);
  assert.ok(app.indexOf('id="phone-banner"') < app.indexOf('id="pick-video"'));
  const home = readFileSync(new URL("../index.html", import.meta.url), "utf8");
  assert.match(home, /id="phone-setup"/);
  assert.match(home, /Add to Home Screen/);
  const docs = readFileSync(new URL("../docs.html", import.meta.url), "utf8");
  assert.match(docs, /id="phone-setup"/);
  for (const file of ["login.html", "signup.html", "privacy.html", "terms.html", "dashboard.html", "settings.html"]) {
    const html = readFileSync(new URL("../" + file, import.meta.url), "utf8");
    assert.match(html, /phone\.js\?v=2/, file);
    assert.match(html, /phone-setup\.js\?v=2/, file);
  }
  const auth = readFileSync(new URL("../auth.js", import.meta.url), "utf8");
  assert.match(auth, /dataset\.page === "login"/);
  assert.match(auth, /Sign up/);
  const deploy = readFileSync(new URL("../.github/workflows/deploy-pages.yml", import.meta.url), "utf8");
  assert.match(deploy, /manifest\.webmanifest/);
  assert.match(deploy, /icons/);
  assert.match(deploy, /_site\/byok\.js/);
  assert.match(deploy, /::warning title=Cloudflare deploy skipped::/);
  assert.match(deploy, /Deployment was skipped because Cloudflare secrets are not configured/);
  assert.match(deploy, /GITHUB_STEP_SUMMARY/);
  const sw = readFileSync(new URL("../sw.js", import.meta.url), "utf8");
  assert.match(sw, /request\.mode === "navigate"/);
});

test("Pages worker still serves static assets and keeps /api/ai gated", async () => {
  const seen = [];
  const env = {
    ASSETS: {
      async fetch(request) {
        seen.push(new URL(request.url).pathname);
        return new Response("asset", { status: 200 });
      }
    }
  };
  const manifest = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/manifest.webmanifest"), env, { waitUntil() {} });
  assert.equal(manifest.status, 200);
  assert.deepEqual(seen, ["/manifest.webmanifest"]);
  const sw = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/sw.js"), env, { waitUntil() {} });
  assert.equal(sw.status, 200);
  const denied = await worker.fetch(new Request("https://clipfarmer-epx.pages.dev/api/ai", { method: "GET" }), env, { waitUntil() {} });
  assert.equal(denied.status, 405);
});
