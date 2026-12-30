const PAGES = 'dayline-pages', FILES = 'dayline-files';
const KEEP = ['/', '/my-day/', '/tasks/', '/week/', '/routine/', '/exams/', '/university/', '/study/'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(FILES).then((c) => c.addAll([...__FILES__, '/offline/']))
    .then(() => self.skipWaiting()));
});
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));

self.addEventListener('fetch', (event) => {
  const { request } = event, url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== location.origin) return;
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(fetch(request).then((reply) => {
      if (reply.ok) { const copy = reply.clone(); event.waitUntil(caches.open(FILES).then((c) => c.put(request, copy))); }
      return reply;
    }).catch(async () => (await caches.match(request, { cacheName: FILES })) || Response.error()));
  } else if (request.mode === 'navigate') {
    event.respondWith(fetch(request).then((reply) => {
      if (reply.ok && !reply.redirected && KEEP.includes(url.pathname) && !url.search) {
        const copy = reply.clone();
        event.waitUntil(caches.open(PAGES).then((c) => c.put(url.pathname, copy)));
      }
      return reply;
    }).catch(async () => (await caches.match(url.pathname, { cacheName: PAGES }))
      || caches.match('/offline/', { cacheName: FILES })));
  }
});

self.addEventListener('push', (event) => {
  let data = {};
  try { data = event.data.json(); } catch { /* show a plain message */ }
  event.waitUntil(self.registration.showNotification(data.title || 'Dayline', {
    body: data.body || '', icon: '/static/icons/icon-192.png', badge: '/static/icons/badge-96.png',
    data: { url: data.url || '/', stop: data.stop }, tag: data.tag || (data.title || '') + (data.body || ''),
    // A reminder stays until it is closed, and makes a sound again each time it is repeated.
    ...(data.stay ? { requireInteraction: true, renotify: true, vibrate: [300, 150, 300, 150, 300] } : {}) }));
});
const stop = ({ data }) => (data?.stop ? fetch(data.stop, { method: 'POST' }).catch(() => {}) : undefined);
self.addEventListener('notificationclose', (event) => event.waitUntil(stop(event.notification)));
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = new URL(event.notification.data.url, location.origin);
  if (url.origin !== location.origin) return;
  event.waitUntil(stop(event.notification));
  event.waitUntil(self.clients.matchAll({ type: 'window' }).then((all) => {
    const open = all.find((c) => 'focus' in c);
    return open ? open.navigate(url.href).then((c) => c && c.focus()) : self.clients.openWindow(url.href);
  }));
});
