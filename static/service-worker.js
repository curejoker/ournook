/* Nook service worker (PLAN.md F-051). Strategy:
   - navigations: network-first, fall back to the cached shell, then the offline page;
   - /api and /auth: network-only (never cache authenticated or ciphertext responses);
   - static assets: cache-first, populated on demand.
   Caching ciphertext responses is avoided here; the encrypted local cache (IndexedDB) is
   a separate Phase 3 concern (F-045). */
const CACHE = 'nook-shell-v10';
const SHELL = [
  '/',
  '/static/css/tokens.css',
  '/static/css/app.css',
  '/static/js/app.js',
  '/static/js/crypto.js',
  '/static/js/sync.js',
  '/static/js/store.js',
  '/static/js/features.js',
  '/static/js/shelves.js',
  '/static/js/webauthn.js',
  '/static/js/vendor/sodium.js',
  '/static/js/vendor/sortable.js',
  '/static/fonts/bricolage-grotesque.woff2',
  '/static/fonts/hanken-grotesk.woff2',
  '/static/manifest.webmanifest',
  '/static/offline.html',
  '/static/icons/logomark.svg',
  '/static/icons/icon-maskable.svg',
];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (e) => {
  const { request } = e;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // Never cache dynamic, authenticated, or ciphertext endpoints.
  if (url.pathname.startsWith('/api') || url.pathname.startsWith('/auth')) return;

  if (request.mode === 'navigate') {
    e.respondWith(
      fetch(request)
        .catch(() => caches.match('/').then((r) => r || caches.match('/static/offline.html')))
    );
    return;
  }

  e.respondWith(
    caches.match(request).then((cached) => {
      if (cached) return cached;
      return fetch(request)
        .then((resp) => {
          if (resp.ok && resp.type === 'basic') {
            const copy = resp.clone();
            caches.open(CACHE).then((c) => c.put(request, copy));
          }
          return resp;
        })
        .catch(() => caches.match('/static/offline.html'));
    })
  );
});
