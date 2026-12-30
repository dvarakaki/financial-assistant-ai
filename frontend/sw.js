/* Service worker do AssessorIA. Guarda só a aparência (assets/) e a tela de
   "sem conexão". Páginas e respostas da API, que têm dados da conta, vêm
   sempre da rede e nunca vão para o cache. */
const CACHE = 'assessoria-v1';
const OFFLINE = '/offline.html';

self.addEventListener('install', (evento) => {
  evento.waitUntil(caches.open(CACHE).then((c) => c.add(OFFLINE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (evento) => {
  evento.waitUntil(
    caches.keys()
      .then((nomes) => Promise.all(nomes.filter((n) => n !== CACHE).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (evento) => {
  const pedido = evento.request;
  const url = new URL(pedido.url);
  if (pedido.method !== 'GET' || url.origin !== self.location.origin) return;

  if (pedido.mode === 'navigate') {
    evento.respondWith(fetch(pedido).catch(() => caches.match(OFFLINE)));
    return;
  }
  if (!url.pathname.startsWith('/assets/')) return;
  // rede primeiro: depois de um deploy, nada de tela velha
  evento.respondWith(
    fetch(pedido)
      .then((resposta) => {
        if (resposta.ok) {
          const copia = resposta.clone();
          caches.open(CACHE).then((c) => c.put(pedido, copia));
        }
        return resposta;
      })
      .catch(() => caches.match(pedido)),
  );
});
