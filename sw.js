// 야구용품 최저가 비교 - 서비스워커
// - 앱 껍데기(index.html, manifest, 아이콘)만 캐시하고 네트워크 우선으로 제공한다.
// - data/*.json (매일 갱신되는 가격 데이터)은 캐시를 거치지 않고 항상 네트워크에서 새로 읽는다.
const CACHE_PREFIX = 'gear-compare-';
const CACHE_NAME = CACHE_PREFIX + 'v1';
const SCOPE = self.registration.scope;
const DATA_URL_PREFIX = new URL('data/', SCOPE).href;

const APP_SHELL = [
  './',
  './index.html',
  './manifest.webmanifest',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './icons/maskable-512.png',
  './icons/apple-touch-icon.png'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(APP_SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        // Only remove this app's older caches. Other apps on the same origin
        // (e.g. jiwoong_hub) keep their own caches.
        keys
          .filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (!url.href.startsWith(SCOPE)) return;

  // Daily price data is never cached here: let the browser fetch it directly
  // (the page already requests it with cache: 'no-store').
  if (url.href.startsWith(DATA_URL_PREFIX)) return;

  // Network first so the latest page and assets are shown when online;
  // the cache is only an offline fallback.
  event.respondWith(
    fetch(request)
      .then((response) => {
        if (response && response.ok && response.type === 'basic') {
          const copy = response.clone();
          const key = request.mode === 'navigate' ? './index.html' : request;
          caches.open(CACHE_NAME).then((cache) => cache.put(key, copy));
        }
        return response;
      })
      .catch(() => {
        const fallback = request.mode === 'navigate'
          ? caches.match('./index.html').then((cached) => cached || caches.match('./'))
          : caches.match(request, { ignoreSearch: true });
        return fallback.then((cached) => cached || Response.error());
      })
  );
});
