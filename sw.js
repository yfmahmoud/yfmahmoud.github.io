/* شات — service worker */
const SB = 'https://cukmdaftavjevqrxlxfy.supabase.co';
const KEY = 'sb_publishable_6fzWf2wubtwwXyyef_9bYA_aXUgOeuu';
const H = { 'apikey': KEY, 'Authorization': 'Bearer ' + KEY, 'Content-Type': 'application/json' };
const CACHE = 'chat-v29';
const CORE = ['./', './index.html', './manifest.json', './icon.svg', './icon-192.png', './icon-512.png'];

self.addEventListener('install', e => {
  self.skipWaiting();
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(CORE)).catch(() => {}));
});

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)));
    await self.clients.claim();
  })());
});

/* only the chat app's own files are handled: other pages on this domain
   (the currency site under /currency/) are never touched or cached */
const OWN = new Set(['/', '/index.html', '/manifest.json', '/icon.svg', '/icon-192.png', '/icon-512.png', '/sw.js', '/version.json']);

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET') return;
  const url = new URL(e.request.url);
  if (url.origin !== self.location.origin) return;
  if (!OWN.has(url.pathname)) return;
  const isPage = e.request.mode === 'navigate' || e.request.destination === 'document';
  e.respondWith((async () => {
    try {
      // a page is always fetched fresh: an old cached copy must never win
      const fresh = await fetch(e.request, { cache: 'no-store' });
      const c = await caches.open(CACHE);
      c.put(e.request, fresh.clone());
      return fresh;
    } catch (err) {
      const hit = await caches.match(e.request);
      if (hit) return hit;
      if (isPage) {
        const idx = await caches.match('./index.html');
        if (idx) return idx;
      }
      throw err;
    }
  })());
});

self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = { body: e.data ? e.data.text() : '' }; }
  const title = d.title || 'رسالة جديدة';
  const url = d.url || ('./?to=' + encodeURIComponent(d.sender || ''));
  e.waitUntil((async () => {
    await self.registration.showNotification(title, {
      body: d.body || '',
      icon: './icon-192.png',
      badge: './icon-192.png',
      tag: 'chat-' + (d.sender || 'x'),
      renotify: true,
      dir: 'rtl',
      lang: 'ar',
      data: { url, to: d.sender || '', mid: d.mid || null }
    });
    if (d.code && d.mid) {
      try {
        await fetch(SB + '/rest/v1/rpc/push_log_receipt', {
          method: 'POST', headers: H,
          body: JSON.stringify({ p_code: d.code, p_message_id: d.mid })
        });
      } catch (err) { /* ignore */ }
    }
  })());
});

self.addEventListener('notificationclick', e => {
  e.notification.close();
  const data = e.notification.data || {};
  const target = data.to ? ('./?to=' + encodeURIComponent(data.to)) : './';
  const url = new URL(target, self.registration.scope).href;
  e.waitUntil((async () => {
    const all = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const c of all) {
      if (c.url.indexOf(self.registration.scope) === 0) {
        await c.focus();
        if (data.to) c.postMessage({ type: 'open', to: data.to });
        return;
      }
    }
    await self.clients.openWindow(url);
  })());
});
