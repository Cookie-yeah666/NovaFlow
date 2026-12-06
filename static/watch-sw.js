const WATCH_CACHE = 'novaflow-watch-static-v1';
const STATIC_ASSETS = [
  '/static/features/watch/watch.css',
  '/static/features/watch/watch-data.js?v=20261205-native-4',
  '/static/features/watch/index.js?v=20261205-native-4',
  '/static/features/watch/quality.js',
  '/static/features/watch/playback-recovery.js',
  '/static/features/watch/controls.js',
  '/static/features/watch/touch-pointer.js',
  '/static/features/watch/volume-boost.js',
  '/static/features/watch/playlist-filter.js',
  '/static/features/watch/skip-marks.js',
  '/static/features/watch/download.js',
  '/static/features/watch/live-transport.js',
  '/static/vendor/hls/hls.min.js',
  '/static/vendor/mux/mux.min.js',
  '/static/vendor/mpegts/mpegts.js',
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(WATCH_CACHE).then((cache) => cache.addAll(STATIC_ASSETS)));
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key !== WATCH_CACHE)
          .map((key) => caches.delete(key)),
      ),
    ),
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (
    request.method !== 'GET' ||
    url.origin !== self.location.origin ||
    !url.pathname.startsWith('/static/')
  ) {
    return;
  }
  event.respondWith(
    caches.match(request).then((cached) => cached || fetch(request)),
  );
});
