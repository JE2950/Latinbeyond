/* Network first (so new versions arrive straight away), cache fallback (so it works offline). */
const CACHE = 'latinbeyond-v1';
self.addEventListener('install', e => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const keyReq = new Request(url.origin + url.pathname);
    try {
      const ctrl = new AbortController();
      const t = setTimeout(() => ctrl.abort(), 6000);
      const res = await fetch(e.request, { signal: ctrl.signal, cache: 'no-cache' });
      clearTimeout(t);
      if (res.ok) cache.put(keyReq, res.clone());
      return res;
    } catch (err) {
      const hit = await cache.match(keyReq);
      if (hit) return hit;
      throw err;
    }
  })());
});
