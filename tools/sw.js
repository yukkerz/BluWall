/* BluWall offline helper. Pages: network first, saved copy when offline. Pictures: saved copy first.
   Nothing under /api/ is ever touched, so sign-in, sync and the collection always go to the server. */
const PAGES = 'bluwall-page-v1', ART = 'bluwall-art-v1';
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  const r = e.request;
  if (r.method !== 'GET') return;
  const u = new URL(r.url);
  if (u.origin !== location.origin || u.pathname.startsWith('/api/')) return;
  if (r.mode === 'navigate' || u.pathname === '/' || u.pathname === '/index.html') return e.respondWith(pageFirst(r));
  if (u.pathname.startsWith('/assets/') || /^\/(favicon\.ico|icon\.png|apple-touch-icon\.png)$/.test(u.pathname)) e.respondWith(savedFirst(r));
});
async function pageFirst(r) {
  const c = await caches.open(PAGES);
  try {
    const res = await fetch(r);
    if (res.ok && res.status === 200) c.put('/', res.clone());
    return res;
  } catch (err) {
    const m = await c.match('/');
    if (m) return m;
    throw err;
  }
}
async function savedFirst(r) {
  const c = await caches.open(ART);
  const m = await c.match(r);
  if (m) return m;
  const res = await fetch(r);
  if (res.ok && res.status === 200) c.put(r, res.clone());
  return res;
}
