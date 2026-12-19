// Alter Remote service worker: no caching of Strata itself (always the live page), an offline page when the PC cannot be
// reached, and notifications (Alter Remote R4: an approval waiting, a task finished or failed).
const OFFLINE = "/_app/offline.html";
self.addEventListener("install", (e) => {
  e.waitUntil(caches.open("alter-remote-v2").then((c) => c.addAll([OFFLINE, "/_app/icon-192.png", "/_app/font-sans.woff2"])).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== "alter-remote-v2")
  .map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  if (e.request.mode !== "navigate") return;                       // everything else goes straight to the network
  e.respondWith(fetch(e.request).catch(() => caches.match(OFFLINE)));
});
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = {title: "Alter", body: e.data ? e.data.text() : ""}; }
  e.waitUntil(self.registration.showNotification(d.title || "Alter", {
    body: d.body || "", tag: d.tag || "strata", renotify: !!d.renotify, icon: "/_app/icon-192.png", badge: "/_app/icon-192.png",
    data: {url: d.url || "/"}, requireInteraction: !!d.sticky,
  }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "/";
  e.waitUntil(self.clients.matchAll({type: "window", includeUncontrolled: true}).then((list) => {
    for (const c of list) { if ("focus" in c) { c.navigate(url).catch(() => {}); return c.focus(); } }
    return self.clients.openWindow(url);
  }));
});
