/* Lightweight Clip Farmer service worker.
   Network-first for pages and scripts so live updates still land.
   Never caches API, auth, admin, or download routes. */
var CACHE = "cf-shell-v1";
var PRECACHE = [
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/apple-touch-icon.png",
  "/favicon.svg"
];

function policy(pathname) {
  if (self.CFPhone && self.CFPhone.cachePolicy) return self.CFPhone.cachePolicy(pathname);
  if (pathname.indexOf("/api/") === 0 || pathname === "/api") return "bypass";
  if (pathname.indexOf("/download/") === 0) return "bypass";
  if (pathname === "/admin" || pathname.indexOf("/admin") === 0 || pathname === "/admin.html") return "bypass";
  if (pathname.indexOf("/login") === 0 || pathname.indexOf("/signup") === 0 || pathname.indexOf("/dashboard") === 0 || pathname.indexOf("/settings") === 0) return "bypass";
  return "network-first";
}

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(CACHE).then(function (cache) { return cache.addAll(PRECACHE); }).then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.filter(function (key) { return key !== CACHE; }).map(function (key) { return caches.delete(key); }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener("fetch", function (event) {
  var request = event.request;
  if (request.method !== "GET") return;
  var url;
  try { url = new URL(request.url); } catch (error) { return; }
  if (url.origin !== self.location.origin) return;
  if (policy(url.pathname) === "bypass") return;
  event.respondWith(
    fetch(request).then(function (response) {
      if (response && response.ok && (url.pathname.indexOf("/icons/") === 0 || url.pathname === "/manifest.webmanifest" || url.pathname === "/favicon.svg")) {
        var copy = response.clone();
        caches.open(CACHE).then(function (cache) { cache.put(request, copy); }).catch(function () {});
      }
      return response;
    }).catch(function () {
      return caches.match(request).then(function (hit) {
        if (hit) return hit;
        if (request.mode === "navigate") return caches.match("/app").then(function (appHit) { return appHit || caches.match("/") || Response.error(); });
        return Response.error();
      });
    })
  );
});
