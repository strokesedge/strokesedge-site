/* StrokesEdge service worker — se-cache-v1
   Conservative caching:
   - Only GET requests are handled; everything else passes through.
   - Cross-origin requests are never intercepted (Stripe, Substack, Google,
     including the published Google Sheet CSV the pick tracker reads).
   - /live-data (live scoring feed) and /standings.json are NETWORK-ONLY:
     live data must never be served stale.
   - Static same-origin assets (CSS, JS, images, fonts, icons) are cache-first.
   - Page navigations are network-first with a cache fallback. */
var CACHE_NAME = 'se-cache-v1';
var PRECACHE_URLS = [
  '/',
  '/se-theme.css',
  '/manifest.webmanifest',
  '/favicon.svg',
  '/favicon-512x512.png'
];
var NETWORK_ONLY_PATHS = ['/live-data', '/standings.json'];
var STATIC_RE = /\.(?:css|js|png|jpe?g|svg|webp|ico|woff2?|ttf|otf|webmanifest)$/i;

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(CACHE_NAME).then(function (cache) {
      return cache.addAll(PRECACHE_URLS);
    }).then(function () {
      return self.skipWaiting();
    })
  );
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.map(function (key) {
        return key === CACHE_NAME ? null : caches.delete(key);
      }));
    }).then(function () {
      return self.clients.claim();
    })
  );
});

self.addEventListener('fetch', function (event) {
  var request = event.request;
  if (request.method !== 'GET') return;

  var url = new URL(request.url);

  /* Never intercept cross-origin traffic. */
  if (url.origin !== self.location.origin) return;

  /* Live data: network only, never cached. */
  if (NETWORK_ONLY_PATHS.indexOf(url.pathname) !== -1) return;

  /* Page navigations: network-first, cache fallback. */
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request).then(function (response) {
        var copy = response.clone();
        caches.open(CACHE_NAME).then(function (cache) {
          cache.put(request, copy);
        });
        return response;
      }).catch(function () {
        return caches.match(request).then(function (cached) {
          return cached || caches.match('/');
        });
      })
    );
    return;
  }

  /* Static assets: cache-first, then network (and populate the cache). */
  if (STATIC_RE.test(url.pathname)) {
    event.respondWith(
      caches.match(request).then(function (cached) {
        if (cached) return cached;
        return fetch(request).then(function (response) {
          if (response && response.status === 200) {
            var copy = response.clone();
            caches.open(CACHE_NAME).then(function (cache) {
              cache.put(request, copy);
            });
          }
          return response;
        });
      })
    );
  }
});
