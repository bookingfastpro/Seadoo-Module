// Service worker NautiX : rend le tableau de bord installable et lui permet de
// s'ouvrir sans réseau (dernière version connue de la page).
//
// - Page et fichiers du site : réseau d'abord (toujours la dernière version en
//   ligne), copie en cache pour l'ouverture hors ligne.
// - Bibliothèques (Leaflet, Supabase, polices) : cache d'abord, mises à jour en fond.
// - Données Supabase, tuiles de carte, MQTT : jamais interceptées (toujours en direct).
const VERSION = 'nautix-v2';
const SHELL = ['/', '/index.html', '/app/', '/app/index.html', '/decode.js', '/manifest.webmanifest',
  '/icons/icon-192.png', '/icons/icon-512.png', '/icons/favicon.svg'];
const LIBS = ['unpkg.com', 'cdn.jsdelivr.net', 'cdnjs.cloudflare.com', 'fonts.googleapis.com', 'fonts.gstatic.com'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  if (url.origin === self.location.origin) {
    if (url.pathname === '/sw.js' || url.pathname === '/healthz') return;
    // Réseau d'abord, cache en secours (config.js compris : il change à chaque déploiement).
    e.respondWith(fetch(req).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(VERSION).then((c) => c.put(req, copy)); }
      return res;
    }).catch(() => caches.match(req).then((r) => r || (req.mode === 'navigate' ? caches.match(url.pathname.startsWith('/app') ? '/app/index.html' : '/index.html') : Response.error()))));
    return;
  }

  if (LIBS.includes(url.hostname)) {
    // Cache d'abord, rafraîchi en arrière-plan.
    e.respondWith(caches.open(VERSION).then(async (c) => {
      const hit = await c.match(req);
      const net = fetch(req).then((res) => { if (res.ok || res.type === 'opaque') c.put(req, res.clone()); return res; }).catch(() => hit);
      return hit || net;
    }));
  }
  // Tout le reste (Supabase, tuiles, MQTT) : le navigateur s'en occupe, sans cache.
});
