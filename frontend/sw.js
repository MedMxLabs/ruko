// Minimal offline shell. API calls always go to the network (never cached) so payment state is never stale.
const C = "ruko-v4";
const SHELL = ["./", "index.html", "app.js", "config.js", "prefs.js", "i18n.js", "style.css", "icons.svg", "icon.svg", "manifest.webmanifest",
  "fonts/inter-latin.woff2", "fonts/inter-latin-ext.woff2", "fonts/noto-sans-deva.woff2"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(C).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== C).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (u.origin !== location.origin || u.pathname.startsWith("/api/") || e.request.method !== "GET") return;
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
