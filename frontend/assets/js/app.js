/* =========================================================
   AssessorIA como aplicativo
   Roda em todas as telas, depois do ui.js e do script da página.
   No navegador comum só registra o service worker; dentro do app
   Android (window.AssessorNative, ver android/) ou do site instalado
   na tela inicial (PWA) liga a navegação por abas e o que é de app.
   ========================================================= */
(function () {
  'use strict';

  const nativo = window.AssessorNative || null;
  const instalado = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const pagina = document.body.dataset.page || '';
  const UI = window.UI;

  if ('serviceWorker' in navigator && window.isSecureContext) {
    navigator.serviceWorker.register('/sw.js').catch(() => { /* sem offline: o site segue igual */ });
    // Com login, guarda o HTML das outras telas (sem dados da conta) para o
    // esqueleto delas abrir na hora; na tela de login, esquece todas.
    navigator.serviceWorker.ready
      .then((r) => r.active?.postMessage(document.body.classList.contains('login-page') ? 'esquecer' : 'guardar'));
  }

  if (!nativo && !instalado) return;
  const raiz = document.documentElement;
  raiz.dataset.app = nativo ? 'android' : 'pwa';

  /* ------------------------------------------------ toque: onda e vibração curta */
  const TOCAVEIS = '.btn, .suggestion, .app-abas__item, .composer__send, .icon-btn, .aba, .nav__item, .conta__item, .historico__abrir, .app-avatar';
  document.addEventListener('pointerdown', (evento) => {
    const el = evento.target.closest?.(TOCAVEIS);
    if (!el || el.disabled) return;
    if (getComputedStyle(el).position === 'static') el.style.position = 'relative';
    const area = el.getBoundingClientRect();
    const caixa = document.createElement('span');
    caixa.className = 'ondas';
    caixa.innerHTML = '<span class="onda"></span>';
    caixa.style.setProperty('--x', `${evento.clientX - area.left}px`);
    caixa.style.setProperty('--y', `${evento.clientY - area.top}px`);
    caixa.style.setProperty('--d', `${Math.hypot(area.width, area.height) * 2}px`);
    el.appendChild(caixa);
    setTimeout(() => caixa.remove(), 500);
  }, { passive: true });
  document.addEventListener('click', (evento) => {
    if (evento.target.closest?.('.btn--primary, .app-abas__item, .composer__send, .app-fab, .chave, .segmented button, .cartao__check')) nativo?.toque?.();
  });

  /* ------------------------------------------------ teclado e rolagem */
  let alturaCheia = window.innerHeight;
  window.addEventListener('resize', () => {
    alturaCheia = Math.max(alturaCheia, window.innerHeight);
    const digitando = document.activeElement?.matches('input, textarea, select');
    raiz.classList.toggle('com-teclado', digitando && window.innerHeight < alturaCheia - 150);
  });
  screen.orientation?.addEventListener('change', () => { alturaCheia = 0; });
  const aoRolar = () => raiz.classList.toggle('rolou', window.scrollY > 4 || (document.getElementById('thread')?.scrollTop || 0) > 4);
  window.addEventListener('scroll', aoRolar, { passive: true });
  document.getElementById('thread')?.addEventListener('scroll', aoRolar, { passive: true });

  // A caixa de mensagem não começa selecionada: no celular isso chamaria o teclado.
  if (pagina === 'chat') document.activeElement?.blur();

  /* ------------------------------------------------ servidor dormindo */
  // O servidor gratuito dorme sem uso; se o esqueleto demora, a tela explica.
  setTimeout(() => {
    const esqueleto = () => document.querySelector('.is-esqueleto, .esq-conversa');
    if (!esqueleto()) return;
    const aviso = document.createElement('div');
    aviso.className = 'app-acordando';
    aviso.setAttribute('role', 'status');
    aviso.textContent = 'Acordando o servidor… pode levar até um minuto.';
    document.body.appendChild(aviso);
    const relogio = setInterval(() => { if (!esqueleto()) { aviso.remove(); clearInterval(relogio); } }, 300);
  }, 4000);

  /* ------------------------------------------------ topo: conta e voltar */
  function montarTopo() {
    const topo = document.querySelector('.page-header');
    if (!topo) return;
    if (ABAS.some((aba) => aba.id === pagina)) {
      let acoes = topo.querySelector('.page-header__actions');
      if (!acoes) { acoes = document.createElement('div'); acoes.className = 'page-header__actions'; topo.append(acoes); }
      const link = document.createElement('a');
      link.className = 'app-avatar';
      link.href = 'conta.html';
      link.setAttribute('aria-label', 'Conta e configurações');
      const letras = document.createElement('span');
      letras.className = 'avatar';
      try { letras.textContent = sessionStorage.getItem('app_iniciais') || ''; } catch { /* sem sessionStorage */ }
      link.append(letras);
      acoes.append(link);
      document.addEventListener('ui:sessao', ({ detail }) => {
        const nome = detail?.usuario?.nome;
        if (!nome) return;
        letras.textContent = UI.iniciais(nome);
        try { sessionStorage.setItem('app_iniciais', letras.textContent); } catch { /* idem */ }
        if (pagina === 'chat') saudar(nome);
      });
    } else if (!topo.querySelector('.page-header__voltar')) {
      const voltar = document.createElement('a');
      voltar.className = 'icon-btn page-header__voltar';
      voltar.href = 'index.html';
      voltar.setAttribute('aria-label', 'Voltar');
      voltar.innerHTML = UI.icon('chevron-left');
      voltar.addEventListener('click', (evento) => {
        if (window.history.length < 2) return;
        evento.preventDefault();
        window.history.back();
      });
      topo.querySelector('.page-header__titles').before(voltar);
    }
  }

  function saudar(nome) {
    const titulo = document.getElementById('empty-title');
    if (!titulo) return;
    const hora = new Date().getHours();
    const vez = hora < 5 || hora >= 18 ? 'Boa noite' : hora < 12 ? 'Bom dia' : 'Boa tarde';
    titulo.textContent = `${vez}, ${String(nome).trim().split(/\s+/)[0]}. Como posso ajudar?`;
  }

  /* ------------------------------------------------ agenda: a semana em uma linha */
  function montarSemana() {
    const grade = document.getElementById('mini-grade');
    if (!grade) return;
    const marcar = () => {
      const dias = [...grade.querySelectorAll('.mini__dia')];
      const foco = dias.findIndex((d) => d.classList.contains('is-foco'));
      if (foco < 0) return;
      const inicio = foco - (foco % 7);
      dias.forEach((d, i) => d.classList.toggle('na-semana', i >= inicio && i < inicio + 7));
    };
    new MutationObserver(marcar).observe(grade, { childList: true });
    marcar();
  }

  /* ------------------------------------------------ abas */
  const ABAS = [
    { id: 'chat', href: 'index.html', icone: 'message', rotulo: 'Conversa' },
    { id: 'quadro', href: 'quadro.html', icone: 'kanban', rotulo: 'Quadro' },
    { id: 'agenda', href: 'agenda.html', icone: 'calendar', rotulo: 'Agenda' },
    { id: 'painel', href: 'painel.html', icone: 'layout-dashboard', rotulo: 'Painel' },
    { id: 'extrato', href: 'extrato.html', icone: 'receipt', rotulo: 'Extrato' },
  ];

  // A tela nova entra do lado da aba escolhida (app.css: data-ida).
  function irPara(indice) {
    const atual = ABAS.findIndex((aba) => aba.id === pagina);
    if (atual >= 0) {
      try { sessionStorage.setItem('app_ida', indice > atual ? 'frente' : 'tras'); } catch { /* sem o deslize */ }
    }
    window.location.replace(ABAS[indice].href);
  }

  function montarAbas() {
    if (!document.getElementById('sidebar')) return;
    const barra = document.createElement('nav');
    barra.className = 'app-abas';
    barra.setAttribute('aria-label', 'Telas do aplicativo');
    barra.innerHTML = ABAS.map((aba) => `
      <a class="app-abas__item" href="${aba.href}"${aba.id === pagina ? ' aria-current="page"' : ''}>
        <span class="app-abas__icone">${UI.icon(aba.icone)}</span>${aba.rotulo}
      </a>`).join('');
    // Trocar de aba não empilha histórico: o "voltar" leva à conversa e sai.
    barra.addEventListener('click', (evento) => {
      const link = evento.target.closest('a');
      if (!link) return;
      evento.preventDefault();
      if (link.getAttribute('aria-current') === 'page') {
        window.scrollTo({ top: 0, behavior: 'smooth' });
        return;
      }
      irPara(ABAS.findIndex((aba) => aba.href === link.getAttribute('href')));
    });
    document.body.appendChild(barra);
    document.documentElement.classList.add('com-abas');
  }
  montarAbas();
  montarTopo();
  montarSemana();

  if (!nativo) return;

  /* ------------------------------------------------ botão "voltar" do Android */
  // Devolve o que o app deve fazer: 'feito' (a página tratou), 'voltar'
  // (voltar no histórico) ou 'sair' (ir para a tela inicial do celular).
  window.appVoltar = function () {
    const janela = [...document.querySelectorAll('dialog[open]')].pop();
    if (janela) {
      if (janela.dispatchEvent(new Event('cancel', { cancelable: true }))) janela.close();
      return 'feito';
    }
    if (document.body.classList.contains('drawer-open')) {
      document.querySelector('[data-close-drawer]')?.click();
      return 'feito';
    }
    if (ABAS.some((aba) => aba.id === pagina)) {
      if (pagina === 'chat') return 'sair';
      irPara(0);
      return 'feito';
    }
    if (pagina) {   // conta, perfil, monitor
      if (window.history.length > 1) return 'voltar';
      window.location.replace('index.html');
      return 'feito';
    }
    return 'sair';
  };

  /* ------------------------------------------------ cores das barras do sistema */
  function avisarTema() {
    const cor = getComputedStyle(document.body).backgroundColor.match(/[\d.]+/g);
    if (!cor || cor.length < 3) return;
    const [r, g, b] = cor.map(Number);
    const escuro = (0.299 * r + 0.587 * g + 0.114 * b) < 128;
    nativo.tema(escuro, r, g, b);
  }
  document.addEventListener('ui:tema', () => setTimeout(avisarTema, 350));
  avisarTema();

  /* ------------------------------------------------ tela de login */
  if (document.body.classList.contains('login-page')) {
    nativo.limparConta();
    const aviso = document.querySelector('.login__foot span:last-child');
    if (aviso) aviso.textContent = aviso.textContent.replace('7 dias neste navegador', '30 dias neste aparelho');
    return;
  }

  /* ------------------------------------------------ o que veio de "Compartilhar" */
  async function receberCompartilhado() {
    if (pagina !== 'chat') return;
    const bruto = nativo.pegarCompartilhado();
    if (!bruto) return;
    const item = JSON.parse(bruto);
    if (item.imagem) {
      const blob = await (await fetch(item.imagem)).blob();
      const arquivo = new File([blob], 'print', { type: blob.type });
      document.dispatchEvent(new CustomEvent('app:anexar', { detail: arquivo }));
    } else if (item.texto) {
      document.dispatchEvent(new CustomEvent('app:texto', { detail: item.texto }));
    }
  }
  window.addEventListener('app:compartilhado', receberCompartilhado);
  receberCompartilhado();

  /* ------------------------------------------------ lembretes da agenda */
  function dia(data) {
    const dois = (n) => String(n).padStart(2, '0');
    return `${data.getFullYear()}-${dois(data.getMonth() + 1)}-${dois(data.getDate())}`;
  }

  async function sincronizarLembretes() {
    if (!JSON.parse(nativo.config()).lembretes) return;
    const hoje = new Date();
    const fim = new Date(hoje.getTime() + 30 * 86400000);
    try {
      const resposta = await fetch(`/agenda/eventos?de=${dia(hoje)}&ate=${dia(fim)}`, { credentials: 'same-origin' });
      if (!resposta.ok) return;
      const { eventos } = await resposta.json();
      nativo.agendarLembretes(JSON.stringify(eventos
        .filter((e) => !e.dia_inteiro)
        .map((e) => ({ titulo: e.titulo, inicio: e.inicio, local: e.local || '' }))));
    } catch { /* sem rede: os lembretes já agendados continuam valendo */ }
  }
  // Ao abrir cada tela e ao sair do app (pega o que acabou de ser marcado).
  sincronizarLembretes();
  document.addEventListener('visibilitychange', () => { if (document.hidden) sincronizarLembretes(); });

  /* ------------------------------------------------ Configurações > Aplicativo */
  function montarAjustes() {
    const ancora = document.getElementById('titulo-aparencia')?.closest('.conta__grupo');
    if (!ancora) return;
    const grupo = document.createElement('section');
    grupo.className = 'conta__grupo';
    grupo.setAttribute('aria-labelledby', 'titulo-app');
    grupo.innerHTML = `
      <h2 class="conta__rotulo" id="titulo-app">Aplicativo</h2>
      <div class="card conta__caixa conta__lista">
        <label class="conta__opcao app-linha">
          <span class="conta__texto">
            <span class="conta__titulo">Lembretes de compromissos</span>
            <span class="conta__desc">Notificação antes de cada compromisso com hora marcada.</span>
          </span>
          <input type="checkbox" class="chave" id="app-lembretes" />
        </label>
        <label class="conta__opcao app-linha">
          <span class="conta__texto"><span class="conta__titulo">Avisar com antecedência de</span></span>
          <select class="input app-select" id="app-antecedencia">
            <option value="0">Na hora</option>
            <option value="10">10 minutos</option>
            <option value="30">30 minutos</option>
            <option value="60">1 hora</option>
          </select>
        </label>
        <label class="conta__opcao app-linha">
          <span class="conta__texto">
            <span class="conta__titulo">Bloquear com digital ou senha do celular</span>
            <span class="conta__desc" id="app-bloqueio-desc">Pede para desbloquear ao abrir o app.</span>
          </span>
          <input type="checkbox" class="chave" id="app-bloqueio" />
        </label>
      </div>`;
    ancora.before(grupo);

    const lembretes = grupo.querySelector('#app-lembretes');
    const antecedencia = grupo.querySelector('#app-antecedencia');
    const bloqueio = grupo.querySelector('#app-bloqueio');

    function ler() {
      const c = JSON.parse(nativo.config());
      lembretes.checked = c.lembretes;
      antecedencia.value = String(c.antecedencia);
      antecedencia.disabled = !c.lembretes;
      bloqueio.checked = c.bloqueio;
      bloqueio.disabled = !c.podeBloquear;
      if (!c.podeBloquear) {
        grupo.querySelector('#app-bloqueio-desc').textContent = 'Cadastre uma tela de bloqueio no celular para usar.';
      }
    }
    lembretes.addEventListener('change', () => nativo.definirLembretes(lembretes.checked, Number(antecedencia.value)));
    antecedencia.addEventListener('change', () => nativo.definirLembretes(lembretes.checked, Number(antecedencia.value)));
    bloqueio.addEventListener('change', () => nativo.definirBloqueio(bloqueio.checked));
    // o app avisa quando a permissão ou o desbloqueio termina
    window.addEventListener('app:config', () => { ler(); sincronizarLembretes(); });
    ler();

    const rodape = document.querySelector('.conta__rodape');
    if (rodape) rodape.textContent = `AssessorIA para Android · versão ${JSON.parse(nativo.config()).versao}`;
  }
  if (pagina === 'conta') montarAjustes();
})();
