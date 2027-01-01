const CACHE = "digital-academy-static-v3";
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

// A background push carries only a fixed generic signal; never show arbitrary payloads.
self.addEventListener("push", event => {
  let data; try { data = event.data?.json(); } catch { return; }
  if (!data || data.title !== "Digital Academy" || data.body !== "Bạn có thông báo mới.") return;
  event.waitUntil(self.registration.showNotification("Digital Academy", {body:"Bạn có thông báo mới. Mở ứng dụng để xem.",icon:"/icon.svg",tag:"academy-notice"}));
});
self.addEventListener("notificationclick", event => {
  if (event.notification.tag !== "academy-notice") return;
  event.notification.close();
  event.waitUntil(self.clients.matchAll({type:"window",includeUncontrolled:true}).then(clients => {
    const current = clients.find(client => new URL(client.url).origin === self.location.origin);
    return current ? current.focus() : self.clients.openWindow("/");
  }));
});
