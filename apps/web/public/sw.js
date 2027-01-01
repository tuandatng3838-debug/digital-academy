const CACHE = "digital-academy-static-v2";
const ROOT = ["/", "/manifest.webmanifest", "/icon.svg"];
self.addEventListener("install", event => event.waitUntil(caches.open(CACHE).then(c => c.addAll(ROOT)).then(() => self.skipWaiting())));
self.addEventListener("activate", event => event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith("digital-academy-static-") && k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", event => {
  const req = event.request, url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin || url.search || url.pathname === "/api" || url.pathname.startsWith("/api/")) return;
  const hashed = /^\/assets\/[a-zA-Z0-9_-]+-[a-zA-Z0-9_-]{6,}\.(?:js|css|woff2|svg)$/.test(url.pathname);
  if (!ROOT.includes(url.pathname) && !hashed) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    if (hashed) { const cached = await cache.match(req); if (cached) return cached; }
    try {
      const response = await fetch(req);
      if (response.ok && response.type === "basic" && !response.redirected) await cache.put(req, response.clone());
      return response;
    } catch (error) { const cached = await cache.match(req); if (cached) return cached; throw error; }
  })());
});
