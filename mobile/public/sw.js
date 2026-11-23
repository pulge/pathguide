// Minimal app-shell cache. Map tiles and API calls are never cached.
const CACHE = "pathguide-shell-v2";
self.addEventListener("install", (e) => {
  e.waitUntil(
    caches
      .open(CACHE)
      .then((c) => c.addAll(["./", "./manifest.webmanifest", "./icons/favicon.svg", "./brand/logo.svg", "./brand/logo-dark.svg"])),
  );
  self.skipWaiting();
});
self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))),
  );
  self.clients.claim();
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.includes("/api/")) return; // live data always comes from the network
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
