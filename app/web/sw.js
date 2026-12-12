// Service worker for the fan pages: network first, the last good copy when there is no signal.
// Only /fan, /fan/arrive, /up/<link> and their assets are handled; every other request (organizer, API, WebSocket,
// videos) never touches it. Served by GET /sw.js (app/net_routes.py); SW_KILL=1 on the server replaces it with a
// worker that empties its caches and unregisters itself.
const VERSION = 'hs-fan-v1';
const SHELL = ['/assets/fan.css', '/assets/net.css', '/assets/common.js', '/assets/net.js', '/assets/fan.js', '/assets/clip.js', '/assets/up.js', '/assets/arrive.js'];
const PAGE_WAIT_MS = 4000;      // a page answers within this or the cached copy is shown
const ASSET_WAIT_MS = 8000;

self.addEventListener('install', (e) => {
  self.skipWaiting();
  e.waitUntil(caches.open(VERSION).then((c) => Promise.all([...SHELL, '/fan/arrive'].map((u) => c.add(u).catch(() => null)))));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys()
    .then((ks) => Promise.all(ks.filter((k) => k.startsWith('hs-fan-') && k !== VERSION).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

// One cached copy per page, whatever the token in its address (?j=, ?t=, /up/<link>).
function keyOf(url) {
  if (url.origin !== self.location.origin) return null;
  const p = url.pathname;
  if (p === '/fan' || p === '/fan/arrive') return p;
  if (/^\/up\/[A-Za-z0-9_-]{8,64}$/.test(p)) return '/up/';
  if (SHELL.includes(p)) return p;
  return null;
}

function within(promise, ms) {
  return new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error('timeout')), ms);
    promise.then((v) => { clearTimeout(t); resolve(v); }, (e) => { clearTimeout(t); reject(e); });
  });
}

async function networkFirst(req, key) {
  const cache = await caches.open(VERSION);
  const page = !SHELL.includes(key);
  try {
    const res = await within(fetch(req), page ? PAGE_WAIT_MS : ASSET_WAIT_MS);
    if (res.ok) cache.put(key, res.clone());
    return res;
  } catch (_) {
    const hit = await cache.match(key);
    if (hit) return hit;
    if (!page) return Response.error();
    return new Response('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><body style="font:600 18px system-ui;padding:24px;background:#2438ff;color:#fff"><h1>No signal</h1><p>Open this page again when you have a connection.</p>',
      { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
  }
}

self.addEventListener('fetch', (e) => {
  if (e.request.method !== 'GET') return;
  const key = keyOf(new URL(e.request.url));
  if (key) e.respondWith(networkFirst(e.request, key));
});

// The first visit to /fan happens before this worker controls the page: the page asks for its own copy to be kept.
self.addEventListener('message', (e) => {
  const d = e.data || {};
  if (d.type !== 'keep-page' || typeof d.url !== 'string') return;
  const url = new URL(d.url, self.location.origin);
  const key = keyOf(url);
  if (!key || SHELL.includes(key)) return;
  e.waitUntil(fetch(url.href, { credentials: 'same-origin' })
    .then((res) => res.ok ? caches.open(VERSION).then((c) => c.put(key, res)) : null).catch(() => null));
});
