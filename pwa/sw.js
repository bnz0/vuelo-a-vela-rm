// Sin conexión: se muestra el último pronóstico que se alcanzó a cargar.
// La página va primero a la red (para no quedarse con datos viejos); fotos, íconos y fuentes, primero de la caché.
const CACHE = 'vav-v3';
const SHELL = ['./', 'manifest.webmanifest', 'icon-192.png', 'img/cb.jpg', 'img/storm.jpg', 'img/cloudy.jpg', 'img/vuelo.jpg'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  const font = url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com';
  if (url.origin !== location.origin && !font) return;   // mapa y enlaces externos: sin intervenir
  const save = res => {
    if (res.ok || res.type === 'opaque') { const copy = res.clone(); caches.open(CACHE).then(c => c.put(req.mode === 'navigate' ? './' : req, copy)); }
    return res;
  };
  if (url.pathname.includes('/sitios/')) {
    // datos de un despegue: primero la red; sin señal, lo último que se bajó (una copia por despegue)
    const key = url.origin + url.pathname;
    e.respondWith(fetch(req, {cache: 'no-cache'}).then(res => {
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then(c => c.put(key, copy)); }
      return res;
    }).catch(() => caches.match(key).then(hit => hit || Response.error())));
  } else if (req.mode === 'navigate') {
    e.respondWith(fetch(req, {cache: 'no-cache'}).then(save).catch(() => caches.match('./')));
  } else {
    e.respondWith(caches.match(req).then(hit => hit || fetch(req).then(save)));
  }
});
