/* Service worker do AssessorIA.
   Guarda a aparência (assets/, fontes) e o HTML das telas, que não tem
   nenhum dado da conta: assim o esqueleto da tela abre na hora, mesmo com o
   servidor dormindo. As respostas da API vêm sempre da rede e nunca vão para
   o cache. O servidor (app/main.py) troca as duas marcas abaixo pela versão
   dos arquivos e pela lista deles: cada deploy vira um cache novo, inteiro. */
const VERSAO = '__VERSAO__';
const ARQUIVOS = [/*__ARQUIVOS__*/];
const CACHE = `assessoria-${VERSAO}`;
const FONTES = 'assessoria-fontes';
const OFFLINE = '/offline.html';
const TELAS = ['/index.html', '/quadro.html', '/agenda.html', '/painel.html', '/extrato.html', '/conta.html', '/perfil.html'];

// As telas pedem login: sem sessão o servidor recusa (ou manda para o login)
// e nada é guardado.
async function guardarTelas() {
  const cache = await caches.open(CACHE);
  await Promise.allSettled(TELAS.map(async (tela) => {
    if (await cache.match(tela)) return;
    const resposta = await fetch(tela, { credentials: 'same-origin', cache: 'no-cache' });
    if (resposta.ok && !resposta.redirected) await cache.put(tela, resposta);
  }));
}

self.addEventListener('install', (evento) => {
  evento.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    await cache.addAll([OFFLINE, ...ARQUIVOS].map((a) => new Request(a, { cache: 'no-cache' })));
    await guardarTelas();
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (evento) => {
  evento.waitUntil(
    caches.keys()
      .then((nomes) => Promise.all(nomes.filter((n) => n !== CACHE && n !== FONTES).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('message', (evento) => {
  if (evento.data === 'guardar') evento.waitUntil(guardarTelas());
  if (evento.data === 'esquecer') {
    evento.waitUntil(caches.open(CACHE).then((c) => Promise.all(TELAS.map((t) => c.delete(t)))));
  }
});

async function primeiroOCache(nome, pedido, opcoes) {
  const cache = await caches.open(nome);
  const guardado = await cache.match(pedido, opcoes);
  if (guardado) return guardado;
  const resposta = await fetch(pedido);
  if (resposta.ok || resposta.type === 'opaque') cache.put(pedido, resposta.clone());
  return resposta;
}

self.addEventListener('fetch', (evento) => {
  const pedido = evento.request;
  const url = new URL(pedido.url);
  if (pedido.method !== 'GET') return;

  if (url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com') {
    evento.respondWith(primeiroOCache(FONTES, pedido));
    return;
  }
  if (url.origin !== self.location.origin) return;

  if (pedido.mode === 'navigate') {
    const tela = url.pathname === '/' ? '/index.html' : url.pathname;
    evento.respondWith((async () => {
      const guardada = TELAS.includes(tela) && await (await caches.open(CACHE)).match(tela);
      return guardada || fetch(pedido).catch(() => caches.match(OFFLINE));
    })());
    return;
  }
  // "?v=" não importa: a versão do cache já é a dos arquivos
  if (url.pathname.startsWith('/assets/')) evento.respondWith(primeiroOCache(CACHE, pedido, { ignoreSearch: true }));
});
