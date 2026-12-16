/* OptiLamp service worker: lets the phone app install and open fast.
   Pages and live data always come from the network; only the app shell
   (styles, scripts, icons) is cached. */
const CACHE = 'optilamp-shell-v1';
const SHELL = ['/static/css/lumi.css', '/static/js/lumi.js', '/static/icons/icon-192.png', '/static/icons/icon-512.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  if (url.pathname.startsWith('/static/')) {
    // static files: use the cache, refresh it in the background
    e.respondWith(caches.open(CACHE).then(async c => {
      const hit = await c.match(e.request, { ignoreSearch: true });
      const net = fetch(e.request).then(r => { if (r.ok) c.put(e.request, r.clone()); return r; }).catch(() => hit);
      return hit || net;
    }));
    return;
  }
  if (e.request.mode === 'navigate') {
    e.respondWith(fetch(e.request).catch(() => new Response(
      '<!doctype html><meta name=viewport content="width=device-width"><body style="font-family:system-ui;text-align:center;padding:60px 20px;background:#F9F8F5;color:#22201D"><h2>You\'re offline</h2><p>OptiLamp will reconnect when you\'re back online.</p><button onclick="location.reload()" style="padding:10px 18px;border-radius:10px;border:0;background:#E59819;color:#fff;font-weight:600">Try again</button>',
      { headers: { 'Content-Type': 'text/html' } })));
  }
});
