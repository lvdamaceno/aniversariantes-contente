// Service worker: deixa o app instalável e abre mesmo sem rede.
// Nunca guarda a área do RH (/rh): ela é privada e sempre vai à rede.
const VERSAO = "v1";
const ESTATICOS = `estaticos-${VERSAO}`;
const MURAIS = `murais-${VERSAO}`;
const PRE = ["/offline", "/static/favicon.svg", "/static/logo.svg", "/static/icon-192.png",
             "/static/fonts/Fredoka.ttf", "/static/fonts/Manrope.ttf"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(ESTATICOS).then((c) => c.addAll(PRE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((ks) => Promise.all(ks.filter((k) => ![ESTATICOS, MURAIS].includes(k)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.startsWith("/rh")) return; // privado: sem cache

  // Arquivos estáticos: usa o guardado e atualiza em segundo plano.
  if (url.pathname.startsWith("/static/")) {
    e.respondWith(
      caches.open(ESTATICOS).then(async (c) => {
        const guardado = await c.match(req);
        const rede = fetch(req).then((r) => { if (r.ok) c.put(req, r.clone()); return r; }).catch(() => guardado);
        return guardado || rede;
      })
    );
    return;
  }

  // Páginas: rede primeiro; sem rede, mostra a última cópia do mural ou a página offline.
  if (req.mode === "navigate") {
    e.respondWith(
      fetch(req)
        .then((r) => {
          if (r.ok && url.pathname.startsWith("/m/")) {
            const copia = r.clone();
            caches.open(MURAIS).then((c) => c.put(req, copia));
          }
          return r;
        })
        .catch(async () => (await caches.match(req)) || (await caches.match("/offline")))
    );
  }
});
