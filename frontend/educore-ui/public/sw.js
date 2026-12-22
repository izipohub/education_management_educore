/*
 * EduCore's service worker: the app opens fast and installs as an app on a computer or phone.
 * - Pages: from the network; offline, the saved app shell (which then says it cannot reach the server).
 * - Scripts, styles, fonts and images (/assets): from the cache at once, refreshed in the background.
 * - Never cached: the API, uploaded and private files, the realtime socket. A person's records are never kept on
 *   the device, which may be shared.
 */
// "__BUILD__" is replaced by each build (vite.config.ts): a new release's worker removes the old release's caches
const SHELL = "educore-shell-__BUILD__";
const STATIC = "educore-static-__BUILD__";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(SHELL).then((cache) => cache.add("/")));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== SHELL && k !== STATIC).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

const PRIVATE = ["/api/", "/files/", "/private/", "/socket.io/", "/app/", "/desk"];

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin || PRIVATE.some((p) => url.pathname.startsWith(p))) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          // only a real page becomes the offline shell, never a proxy's error page during a deploy
          if (response.ok && (response.headers.get("content-type") || "").includes("text/html")) {
            const copy = response.clone();
            caches.open(SHELL).then((cache) => cache.put("/", copy));
          }
          return response;
        })
        .catch(() => caches.match("/")),
    );
    return;
  }

  if (url.pathname.startsWith("/assets/")) {
    event.respondWith(
      caches.open(STATIC).then(async (cache) => {
        const cached = await cache.match(request);
        const fresh = fetch(request)
          .then((response) => {
            if (response.ok) cache.put(request, response.clone());
            return response;
          })
          .catch(() => cached);
        return cached || fresh;
      }),
    );
  }
});

/*
 * Push notices: the server sends {title, body, url, tag} (educore/push.py). The notice says only what the inbox
 * says; a click opens the app at the record, reusing an open EduCore window.
 */
self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { body: event.data ? event.data.text() : "" };
  }
  event.waitUntil(
    self.registration.showNotification(data.title || "EduCore", {
      body: data.body || "",
      tag: data.tag || undefined,
      icon: "/assets/educore_theme/images/apple-touch-icon.png",
      data: { url: data.url || "/" },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL(event.notification.data?.url || "/", self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      const open = windows.find((w) => new URL(w.url).origin === self.location.origin);
      if (open) return open.focus().then((w) => (w.navigate ? w.navigate(url) : w));
      return self.clients.openWindow(url);
    }),
  );
});
