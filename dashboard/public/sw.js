// ATHENA no-op service worker.
// Present only to satisfy PWA installability and the share-target flow.
// It performs no caching and makes no network requests.
self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', () => {
  // Intentionally empty: let the browser handle every request normally.
});
