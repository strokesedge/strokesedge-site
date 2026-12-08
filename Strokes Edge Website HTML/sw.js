/* StrokesEdge service worker — se-cache-v5
   Conservative caching:
   - Only GET requests are handled; everything else passes through.
   - Cross-origin requests are never intercepted (Stripe, Substack, Google,
     including the published Google Sheet CSV the pick tracker reads).
   - /live-data (live scoring feed) and /standings.json are NETWORK-ONLY:
     live data must never be served stale.
   - /push/* (Web Push endpoints, served by the strokesedge-push Worker)
     is never intercepted.
   - /account and /account/* (member accounts, served by the
     strokesedge-accounts Worker) are never intercepted either: session
     cookies and sign-in links must not be cached.
   - /members/model and /members/model-data (member model portal,
     served by the same Worker) are never intercepted for the same
     reason: the data is session- and entitlement-checked.
   - Static same-origin assets (CSS, JS, images, fonts, icons) are cache-first.
   - Page navigations are network-first with a cache fallback.
   Web Push (v2, cache v3): 'push' shows the notification from the JSON payload
   ({title, body, url}); 'notificationclick' focuses or opens the payload URL. */
var CACHE_NAME = 'se-cache-v5';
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

  /* Push endpoints belong to the push Worker: never intercept. */
  if (url.pathname.indexOf('/push/') === 0) return;

  /* Account endpoints belong to the accounts Worker: never intercept. */
  if (url.pathname === '/account' || url.pathname.indexOf('/account/') === 0) return;

  /* Member model portal belongs to the accounts Worker: never intercept. */
  if (url.pathname === '/members/model' || url.pathname === '/members/model-data') return;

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

/* ---- Web Push ------------------------------------------------------------ */

self.addEventListener('push', function (event) {
  var data = {};
  if (event.data) {
    try {
      data = event.data.json();
    } catch (e) {
      data = { body: event.data.text() };
    }
  }
  var title = data.title || 'StrokesEdge';
  var options = {
    body: data.body || '',
    icon: '/favicon-512x512.png',
    badge: '/favicon-512x512.png',
    tag: 'strokesedge-alert',
    data: { url: data.url || '/live' }
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', function (event) {
  event.notification.close();
  var target = (event.notification.data && event.notification.data.url) || '/live';
  var targetUrl = new URL(target, self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (clientList) {
      var i, client;
      for (i = 0; i < clientList.length; i++) {
        client = clientList[i];
        if (client.url === targetUrl && 'focus' in client) return client.focus();
      }
      for (i = 0; i < clientList.length; i++) {
        client = clientList[i];
        if (new URL(client.url).origin === self.location.origin && 'navigate' in client) {
          return client.navigate(targetUrl).then(function (navigated) {
            return navigated && navigated.focus ? navigated.focus() : navigated;
          });
        }
      }
      if (self.clients.openWindow) return self.clients.openWindow(targetUrl);
      return null;
    })
  );
});
