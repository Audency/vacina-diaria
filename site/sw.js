// Permite abrir o app sem internet. Com internet, sempre busca a versão nova.
const CACHE = "vacina-diaria-v1";
const ARQUIVOS = ["./", "app.js", "estilo.css", "manifest.webmanifest", "icones/192.png", "dados/edicoes.json"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(ARQUIVOS)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys()
    .then(nomes => Promise.all(nomes.filter(n => n.startsWith("vacina-diaria-") && n !== CACHE).map(n => caches.delete(n))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== location.origin) return;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try {
      const r = await fetch(e.request);
      if (r.ok) e.waitUntil(cache.put(e.request, r.clone()));
      return r;
    } catch (erro) {
      const guardado = await cache.match(e.request, {ignoreSearch: e.request.mode === "navigate"});
      if (guardado) return guardado;
      throw erro;
    }
  })());
});
