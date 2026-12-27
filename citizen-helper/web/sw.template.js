// Keeps a full copy of the page on the phone, so the numbers open with no internet.
// The version changes whenever any file changes, which makes phones fetch the new copy.
const CACHE = "citizen-helper-{{version}}";
const FILES = {{files}};

self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE)
    .then(cache => cache.addAll(FILES.map(file => new Request(file, { cache: "reload" }))))
    .then(() => self.skipWaiting()));
});

self.addEventListener("activate", event => {
  event.waitUntil(caches.keys()
    .then(keys => Promise.all(keys
      .filter(key => key.startsWith("citizen-helper-") && key !== CACHE)
      .map(key => caches.delete(key))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", event => {
  // Map pictures and other websites are left to the browser.
  if (event.request.method !== "GET" || new URL(event.request.url).origin !== location.origin) return;
  // The saved copy comes first, so a weak signal never delays the numbers.
  event.respondWith(caches.open(CACHE)
    .then(cache => cache.match(event.request, { ignoreSearch: true }))
    .then(saved => saved || fetch(event.request)));
});
