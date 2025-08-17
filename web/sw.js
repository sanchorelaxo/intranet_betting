const CACHE_NAME = 'local-polymarket-v1';
const urlsToCache = [
  '/',
  '/web/index.html',
  '/web/app.js',
  '/web/styles.css',
  '/web/manifest.json'
  // Note: Skipping icon files as they may not exist
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(urlsToCache))
  );
});

self.addEventListener('fetch', (event) => {
  event.respondWith(
    caches.match(event.request)
      .then((response) => response || fetch(event.request))
  );
});
