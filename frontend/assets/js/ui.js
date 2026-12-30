/* =========================================================
   AssessorIA — utilidades de interface compartilhadas
   Ícones, tema, menu lateral, toasts e chamadas à API.
   Toda tela carrega este arquivo antes do script dela, e usa
   o que ele expõe em window.UI.
   ========================================================= */
(function () {
  'use strict';

  // Servido pelo próprio FastAPI (local ou no Render), o caminho relativo basta.
  // Aberto direto do disco (file://), aponta para o uvicorn local.
  const API_BASE = window.location.protocol === 'file:' ? 'http://localhost:8000' : '';
  const TEMA_KEY = 'assessoria_tema';

  /* ------------------------------------------------ ícones (Lucide, traço 1.75) */
  const PATHS = {
    message: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    'user-circle': '<path d="M18 20a6 6 0 0 0-12 0"/><circle cx="12" cy="10" r="4"/><circle cx="12" cy="12" r="10"/>',
    user: '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    activity: '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
    image: '<rect width="18" height="18" x="3" y="3" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.1-3.1a2 2 0 0 0-2.8 0L6 21"/>',
    plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
    'square-pen': '<path d="M12 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.375 2.625a1 1 0 0 1 3 3l-9.013 9.014a2 2 0 0 1-.853.505l-2.873.84a.5.5 0 0 1-.62-.62l.84-2.873a2 2 0 0 1 .506-.852z"/>',
    'log-out': '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" x2="9" y1="12" y2="12"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
    moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
    monitor: '<rect width="20" height="14" x="2" y="3" rx="2"/><line x1="8" x2="16" y1="21" y2="21"/><line x1="12" x2="12" y1="17" y2="21"/>',
    menu: '<line x1="4" x2="20" y1="6" y2="6"/><line x1="4" x2="20" y1="12" y2="12"/><line x1="4" x2="20" y1="18" y2="18"/>',
    'panel-left': '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M9 3v18"/>',
    x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    'arrow-up': '<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>',
    'arrow-right': '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
    copy: '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
    check: '<path d="M20 6 9 17l-5-5"/>',
    'check-circle': '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
    'alert-circle': '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/>',
    'alert-triangle': '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    eye: '<path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/>',
    'eye-off': '<path d="M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49"/><path d="M14.084 14.158a3 3 0 0 1-4.242-4.242"/><path d="M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143"/><path d="m2 2 20 20"/>',
    lock: '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    mail: '<rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>',
    key: '<path d="M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z"/><circle cx="16.5" cy="7.5" r=".5" fill="currentColor"/>',
    refresh: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
    trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>',
    receipt: '<path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1Z"/><path d="M16 8h-6a2 2 0 1 0 0 4h4a2 2 0 1 1 0 4H8"/><path d="M12 17.5v-11"/>',
    wallet: '<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/><path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/>',
    calendar: '<path d="M8 2v4"/><path d="M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M3 10h18"/>',
    lightbulb: '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
    'shield-check': '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
    shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
    scale: '<path d="m16 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/><path d="m2 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/><path d="M7 21h10"/><path d="M12 3v18"/><path d="M3 7h2c2 0 5-1 7-2 2 1 5 2 7 2h2"/>',
    'trending-up': '<polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/>',
    banknote: '<rect width="20" height="12" x="2" y="6" rx="2"/><circle cx="12" cy="12" r="2"/><path d="M6 12h.01M18 12h.01"/>',
    target: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
    'list-checks': '<path d="m3 17 2 2 4-4"/><path d="m3 7 2 2 4-4"/><path d="M13 6h8"/><path d="M13 12h8"/><path d="M13 18h8"/>',
    code: '<polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/>',
    'chevron-down': '<path d="m6 9 6 6 6-6"/>',
    clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    server: '<rect width="20" height="8" x="2" y="2" rx="2" ry="2"/><rect width="20" height="8" x="2" y="14" rx="2" ry="2"/><line x1="6" x2="6.01" y1="6" y2="6"/><line x1="6" x2="6.01" y1="18" y2="18"/>',
    cpu: '<rect width="16" height="16" x="4" y="4" rx="2"/><rect width="6" height="6" x="9" y="9" rx="1"/><path d="M15 2v2"/><path d="M15 20v2"/><path d="M2 15h2"/><path d="M2 9h2"/><path d="M20 15h2"/><path d="M20 9h2"/><path d="M9 2v2"/><path d="M9 20v2"/>',
    'rotate-ccw': '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
    table: '<path d="M12 3v18"/><rect width="18" height="18" x="3" y="3" rx="2"/><path d="M3 9h18"/><path d="M3 15h18"/>',
    'chart-column': '<path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>',
    kanban: '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M8 7v7"/><path d="M12 7v4"/><path d="M16 7v9"/>',
    'layout-dashboard': '<rect width="7" height="9" x="3" y="3" rx="1"/><rect width="7" height="5" x="14" y="3" rx="1"/><rect width="7" height="9" x="14" y="12" rx="1"/><rect width="7" height="5" x="3" y="16" rx="1"/>',
    'trending-down': '<polyline points="22 17 13.5 8.5 8.5 13.5 2 7"/><polyline points="16 17 22 17 22 11"/>',
    'chevron-left': '<path d="m15 18-6-6 6-6"/>',
    'chevron-right': '<path d="m9 18 6-6-6-6"/>',
    'map-pin': '<path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0"/><circle cx="12" cy="10" r="3"/>',
    history: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/>',
    settings: '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
    'text-lines': '<path d="M17 6.1H3"/><path d="M21 12.1H3"/><path d="M15.1 18H3"/>',
    'piggy-bank': '<path d="M11 17h3v2a1 1 0 0 0 1 1h2a1 1 0 0 0 1-1v-3a3.16 3.16 0 0 0 2-2h1a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1h-1a5 5 0 0 0-2-4V3a4 4 0 0 0-3.2 1.6l-.3.4H11a6 6 0 0 0-6 6v1a5 5 0 0 0 2 4v3a1 1 0 0 0 1 1h2a1 1 0 0 0 1-1z"/><path d="M16 10h.01"/><path d="M2 8v1a2 2 0 0 0 2 2h1"/>',
    'gauge': '<path d="m12 14 4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
    'arrow-up-right': '<path d="M7 7h10v10"/><path d="M7 17 17 7"/>',
    'arrow-down-left': '<path d="M17 7 7 17"/><path d="M17 17H7V7"/>',
    search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/>',
  };

  function icon(nome, classe = '') {
    return `<svg class="i ${classe}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${PATHS[nome] || ''}</svg>`;
  }

  // A marca: um "A" sem travessa, com um ponto no lugar dela (o "i" de IA).
  // As cores vêm do tema (--brand / --brand-ink), como nos botões principais.
  const LOGO =
    '<svg class="logo i" viewBox="0 0 32 32" fill="none" aria-hidden="true" focusable="false">' +
    '<rect class="logo__bg" width="32" height="32" rx="9"/>' +
    '<path class="logo__mark" d="M9.5 22.5 16 9.5l6.5 13" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>' +
    '<circle class="logo__dot" cx="16" cy="19.6" r="1.9"/>' +
    '</svg>';

  function logo() {
    return LOGO;
  }

  function pintarIcones(raiz = document) {
    raiz.querySelectorAll('[data-icon]:not([data-icon-ok])').forEach((el) => {
      const nome = el.dataset.icon;
      el.innerHTML = nome === 'logo' ? logo() : icon(nome);
      el.setAttribute('data-icon-ok', '');
      if (!el.hasAttribute('aria-label')) el.setAttribute('aria-hidden', 'true');
    });
  }

  /* ------------------------------------------------ texto seguro */
  // Escapa também aspas: o texto pode acabar dentro de um atributo (href, title).
  function escapar(texto) {
    return String(texto ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  /* ------------------------------------------------ tema */
  function lerTema() {
    try { return localStorage.getItem(TEMA_KEY) || 'system'; } catch { return 'system'; }
  }

  const ORDEM_TEMAS = ['system', 'light', 'dark'];

  function marcarTema(escolha) {
    document.querySelectorAll('[data-theme-choice]').forEach((botao) => {
      botao.setAttribute('aria-pressed', String(botao.dataset.themeChoice === escolha));
    });
    // posição da "pílula" que desliza no seletor; a animação só liga depois
    // de a primeira posição ser desenhada (senão ela "chega" ao abrir a página)
    document.querySelectorAll('.segmented').forEach((grupo) => {
      grupo.style.setProperty('--seg', String(Math.max(0, ORDEM_TEMAS.indexOf(escolha))));
      if (!grupo.classList.contains('is-pronto')) {
        requestAnimationFrame(() => requestAnimationFrame(() => grupo.classList.add('is-pronto')));
      }
    });
  }

  // Troca de tema com um esmaecimento da página inteira (View Transitions),
  // onde o navegador oferece; nos outros a troca é direta.
  function trocarTema(escolha) {
    if (!document.startViewTransition) { aplicarTema(escolha); return; }
    document.startViewTransition(() => aplicarTema(escolha));
  }

  function aplicarTema(escolha) {
    const raiz = document.documentElement;
    try {
      if (escolha === 'light' || escolha === 'dark') {
        raiz.dataset.theme = escolha;
        localStorage.setItem(TEMA_KEY, escolha);
      } else {
        delete raiz.dataset.theme;
        localStorage.removeItem(TEMA_KEY);
        escolha = 'system';
      }
    } catch { /* modo privado sem localStorage: vale só nesta página */ }
    marcarTema(escolha);
    document.dispatchEvent(new CustomEvent('ui:tema'));
  }

  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
    document.dispatchEvent(new CustomEvent('ui:tema'));
  });

  // Resolve uma variável de cor do tema atual (para o <canvas>, que não lê CSS).
  function corDoTema(nomeVar) {
    const sonda = document.createElement('span');
    sonda.style.cssText = `display:none;color:var(${nomeVar})`;
    document.body.appendChild(sonda);
    const cor = getComputedStyle(sonda).color;
    sonda.remove();
    return cor;
  }

  /* ------------------------------------------------ menu lateral */
  const NAV = [
    { id: 'chat', href: 'index.html', icone: 'message', rotulo: 'Conversa' },
    { id: 'quadro', href: 'quadro.html', icone: 'kanban', rotulo: 'Quadro do dia' },
    { id: 'agenda', href: 'agenda.html', icone: 'calendar', rotulo: 'Agenda' },
    { id: 'painel', href: 'painel.html', icone: 'layout-dashboard', rotulo: 'Painel financeiro' },
    { id: 'extrato', href: 'extrato.html', icone: 'receipt', rotulo: 'Extrato' },
  ];
  // Perfil financeiro e Monitoramento não ficam no menu: abrem a partir das
  // Configurações (o cartão do usuário, no rodapé do menu).
  const PAGINAS_DA_CONTA = ['conta', 'perfil', 'monitor'];

  function montarSidebar() {
    const aside = document.getElementById('sidebar');
    if (!aside) return;
    const pagina = document.body.dataset.page;

    const itens = NAV.map((item) => `
      <a class="nav__item" href="${item.href}"${item.id === pagina ? ' aria-current="page"' : ''}>
        <span data-icon="${item.icone}"></span>${item.rotulo}
      </a>`).join('');

    aside.innerHTML = `
      <div class="sidebar__head">
        <a class="brand" href="index.html" aria-label="AssessorIA, ir para a conversa">
          <span class="brand__logo" data-icon="logo"></span>
          <span class="brand__name">Assessor<b>IA</b></span>
        </a>
        <button class="icon-btn sidebar__close" type="button" data-close-drawer aria-label="Fechar menu">
          <span data-icon="x"></span>
        </button>
        <button class="icon-btn sidebar__collapse" type="button" data-ocultar-sidebar
          aria-label="Ocultar menu lateral" title="Ocultar menu lateral (Ctrl+\\)" aria-controls="sidebar">
          <span data-icon="panel-left"></span>
        </button>
      </div>

      <button class="btn btn--block sidebar__nova" type="button" data-nova-conversa>
        <span data-icon="square-pen"></span>Nova conversa
      </button>

      <nav class="nav" aria-label="Principal">
        <p class="nav__label">Menu</p>
        ${itens}
      </nav>

      <section class="historico" aria-labelledby="historico-titulo">
        <div class="historico__cabeca">
          <p class="nav__label" id="historico-titulo">Conversas</p>
        </div>
        <div class="historico__corpo" id="historico" aria-busy="true">
          <div class="historico__esqueleto" aria-hidden="true"><span></span><span></span><span></span></div>
        </div>
      </section>

      <div class="sidebar__foot">
        <a class="user" href="conta.html" title="Configurações"${PAGINAS_DA_CONTA.includes(pagina) ? ' aria-current="page"' : ''}>
          <span class="avatar" id="user-avatar" aria-hidden="true">—</span>
          <span class="user__meta">
            <span class="user__name" id="user-nome">Carregando…</span>
            <span class="user__sub" id="user-sub">&nbsp;</span>
          </span>
          <span class="user__engrenagem" data-icon="settings" aria-hidden="true"></span>
          <span class="sr-only">— abrir configurações</span>
        </a>
      </div>`;
  }

  function menuAberto() {
    return document.body.classList.contains('drawer-open');
  }

  function abrirMenu() {
    document.body.classList.add('drawer-open');
    document.querySelectorAll('[data-open-drawer]').forEach((b) => b.setAttribute('aria-expanded', 'true'));
    const principal = document.querySelector('.main');
    if (principal) principal.inert = true;
    const atual = document.querySelector('#sidebar [aria-current="page"]') || document.querySelector('#sidebar .nav__item');
    atual?.focus();
  }

  function fecharMenu(devolverFoco = true) {
    if (!menuAberto()) return;
    document.body.classList.remove('drawer-open');
    document.querySelectorAll('[data-open-drawer]').forEach((b) => b.setAttribute('aria-expanded', 'false'));
    const principal = document.querySelector('.main');
    if (principal) principal.inert = false;
    if (devolverFoco) document.querySelector('[data-open-drawer]')?.focus();
  }

  const telaLarga = window.matchMedia('(min-width: 1024px)');
  telaLarga.addEventListener('change', (consulta) => {
    if (consulta.matches) fecharMenu(false);
  });

  /* No computador o menu lateral pode ser recolhido, para a conversa
     ocupar a tela toda. A escolha fica salva neste navegador; o script
     no <head> de cada página a aplica antes de desenhar (sem piscar). */
  const CHAVE_SIDEBAR = 'assessoria_sidebar';

  function sidebarOculta() {
    return document.documentElement.dataset.sidebar === 'oculta';
  }

  function definirSidebar(oculta, { focar = true } = {}) {
    if (oculta) document.documentElement.dataset.sidebar = 'oculta';
    else delete document.documentElement.dataset.sidebar;
    try {
      if (oculta) localStorage.setItem(CHAVE_SIDEBAR, 'oculta');
      else localStorage.removeItem(CHAVE_SIDEBAR);
    } catch { /* sem localStorage: vale só nesta página */ }

    // O botão clicado some junto com o estado; o foco vai para o que aparece.
    if (focar) {
      const destino = oculta
        ? document.querySelector('.page-header__menu')
        : document.querySelector('[data-ocultar-sidebar]');
      // Lê o estilo antes: garante que o menu já conta como visível ao receber o foco.
      if (destino) getComputedStyle(destino).visibility;
      destino?.focus({ preventScroll: true });
    }
  }

  // Botão do cabeçalho: no celular abre a gaveta; no computador traz o menu de volta.
  function abrirMenuLateral() {
    if (telaLarga.matches) definirSidebar(false);
    else abrirMenu();
  }

  /* ------------------------------------------------ sessão de login */
  async function lerSessao() {
    try {
      const resposta = await fetch(API_BASE + '/auth/sessao', { credentials: 'same-origin' });
      if (!resposta.ok) return null;
      return await resposta.json();
    } catch {
      return null;
    }
  }

  function iniciais(nome) {
    const partes = String(nome).trim().split(/[\s._-]+/).filter(Boolean);
    if (!partes.length) return '—';
    return (partes[0][0] + (partes[1]?.[0] ?? partes[0][1] ?? '')).toUpperCase();
  }

  async function preencherUsuario() {
    const sessao = await lerSessao();
    const usuario = sessao?.autenticado ? sessao.usuario : null;
    // A sessão venceu (ou foi encerrada em outro aparelho) com a página aberta.
    if (sessao && !usuario && document.body.dataset.page) { irParaLogin(); return; }

    const nome = document.getElementById('user-nome');
    if (nome) {
      const sub = document.getElementById('user-sub');
      const avatar = document.getElementById('user-avatar');
      if (usuario) {
        nome.textContent = usuario.nome;
        sub.textContent = usuario.email;
        avatar.textContent = iniciais(usuario.nome);
      } else {
        nome.textContent = 'Servidor indisponível';
        sub.textContent = 'Recarregue em instantes';
        avatar.innerHTML = icon('alert-circle');
      }
    }
    document.querySelectorAll('[data-logout]').forEach((botao) => { botao.hidden = !usuario; });
    // O que só a conta dona do servidor usa (monitoramento, Google Agenda).
    document.querySelectorAll('[data-so-dono]').forEach((el) => { el.hidden = !usuario?.dono; });
    if (window.UI) window.UI.sessao = sessao;
    document.dispatchEvent(new CustomEvent('ui:sessao', { detail: sessao }));
  }
  // Nome ou e-mail trocados nas Configurações: o menu lateral acompanha.
  document.addEventListener('ui:conta-mudou', () => { preencherUsuario(); });

  // O que este navegador guardou da conta que está saindo: a próxima pessoa
  // a entrar aqui começa do zero.
  const CHAVES_DA_CONTA = ['assistente_session_id', 'assistente_com_mensagens'];

  async function sair() {
    try {
      await fetch(API_BASE + '/auth/logout', { method: 'POST', credentials: 'same-origin' });
    } catch { /* segue para o login mesmo assim */ }
    try {
      CHAVES_DA_CONTA.forEach((chave) => localStorage.removeItem(chave));
      sessionStorage.clear();
    } catch { /* sem storage */ }
    window.location.replace('login.html');
  }

  /* ------------------------------------------------ endereço mascarado */
  // A barra de endereço mostra só o domínio: um script no <head> de cada
  // página troca "/quadro.html?dia=..." por "/" e guarda o arquivo e a busca
  // no history.state, que sobrevive ao recarregar e ao voltar. Os parâmetros
  // da página são lidos e gravados aqui, nunca em location.search.
  function parametros() {
    const busca = window.history.state?.busca ?? window.location.search;
    return new URLSearchParams(busca);
  }

  function gravarParametros(params) {
    const texto = params.toString();
    const estado = { ...(window.history.state || {}), busca: texto ? `?${texto}` : '' };
    estado.arquivo ??= window.location.pathname;
    window.history.replaceState(estado, '', '/');
  }

  function caminhoReal() {
    const estado = window.history.state;
    return (estado?.arquivo || window.location.pathname) + (estado?.busca ?? window.location.search);
  }

  function irParaLogin() {
    window.location.href = 'login.html?next=' + encodeURIComponent(caminhoReal());
  }

  // fetch com o endereço da API e o tratamento de sessão vencida.
  async function api(caminho, opcoes = {}) {
    const resposta = await fetch(API_BASE + caminho, { credentials: 'same-origin', ...opcoes });
    if (resposta.status === 401) {
      irParaLogin();
      throw new Error('Sua sessão expirou. Entre de novo para continuar.');
    }
    return resposta;
  }

  /* ------------------------------------------------ animações pontuais */
  function reduzirMovimento() {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }

  // Gestos prontos para chamar do código (Web Animations API). Com
  // "reduzir movimento" ligado, o que desloca vira só um esmaecimento
  // e o que é só ênfase (tremer) não acontece.
  const GESTOS = {
    tremer: {
      quadros: [
        { transform: 'translateX(0)' }, { transform: 'translateX(-7px)' }, { transform: 'translateX(6px)' },
        { transform: 'translateX(-4px)' }, { transform: 'translateX(3px)' }, { transform: 'translateX(0)' },
      ],
      opcoes: { duration: 420, easing: 'ease-out' },
      calmo: null,
    },
    // nunca a partir de scale(0): começa em 85%, já com forma
    pop: {
      quadros: [
        { transform: 'scale(0.85)', opacity: 0 },
        { transform: 'scale(1.06)', opacity: 1, offset: 0.55 },
        { transform: 'scale(1)', opacity: 1 },
      ],
      opcoes: { duration: 320, easing: 'cubic-bezier(0.23, 1, 0.32, 1)' },
      calmo: [{ opacity: 0 }, { opacity: 1 }],
    },
    // um desfoque leve na entrada esconde a "imagem dupla" de uma troca de texto
    entrar: {
      quadros: [
        { opacity: 0, transform: 'translateY(5px)', filter: 'blur(2px)' },
        { opacity: 1, transform: 'none', filter: 'blur(0)' },
      ],
      opcoes: { duration: 240, easing: 'cubic-bezier(0.23, 1, 0.32, 1)' },
      calmo: [{ opacity: 0, filter: 'blur(2px)' }, { opacity: 1, filter: 'blur(0)' }],
    },
    // saída também com ease-out: ease-in deixa a interface com cara de lenta
    sair: {
      quadros: [{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'translateY(-4px) scale(0.98)' }],
      opcoes: { duration: 180, easing: 'cubic-bezier(0.23, 1, 0.32, 1)', fill: 'forwards' },
      calmo: [{ opacity: 1 }, { opacity: 0 }],
    },
  };

  function animar(el, nome, extra = {}) {
    const gesto = GESTOS[nome];
    if (!el || !gesto || typeof el.animate !== 'function') return null;
    let quadros = gesto.quadros;
    if (reduzirMovimento() && 'calmo' in gesto) {
      if (!gesto.calmo) return null;
      quadros = gesto.calmo;
    }
    return el.animate(quadros, { ...gesto.opcoes, ...extra });
  }

  // Espera uma animação acabar, mas nunca mais que o tempo dela + folga:
  // com a aba em segundo plano o navegador segura os quadros, e um fluxo
  // (limpar a conversa, remover uma linha) não pode ficar preso nisso.
  function aoTerminar(animacao) {
    if (!animacao) return Promise.resolve();
    const total = Number(animacao.effect?.getComputedTiming().endTime) || 0;
    return Promise.race([
      animacao.finished.catch(() => {}),
      new Promise((ok) => setTimeout(ok, total + 120)),
    ]);
  }

  /* ------------------------------------------------ listas animadas */
  // Itens que entram e saem de listas (avisos, restrições, mensagens) usam o
  // AutoAnimate (MIT, copiado em assets/vendor/auto-animate). Os efeitos são
  // nossos, passados como plugin: seguem as curvas do site e, com "reduzir
  // movimento", viram só esmaecimento. Sem plugin, a biblioteca se desliga
  // por inteiro nesse caso, e quem usa o sistema assim não veria nada.
  const URL_AUTO_ANIMATE = document.currentScript?.src
    ? new URL('../vendor/auto-animate/auto-animate.js', document.currentScript.src).href
    : new URL('assets/vendor/auto-animate/auto-animate.js', document.baseURI).href;
  const CURVA_SAIDA = 'cubic-bezier(0.23, 1, 0.32, 1)';
  const ULTIMO_LUGAR = new WeakMap();
  let autoAnimatePronto = null;

  const semEfeito = (el) => new KeyframeEffect(el, [], { duration: 0 });
  // A saída segura o último quadro até o AutoAnimate tirar o item da página.
  // Com a aba em segundo plano, o aviso de "terminou" só chega quando ela
  // volta; sem isso, o item reapareceria inteiro nesse meio-tempo.
  const FIM_DA_SAIDA = { fill: 'forwards' };

  // Altura "aberta" e "fechada" de um item; a margem negativa absorve o
  // espaço do gap da lista, para nada pular quando o item some de vez.
  function alturas(el, lista) {
    const estilo = getComputedStyle(el);
    const vao = parseFloat(getComputedStyle(lista).rowGap) || 0;
    return {
      aberto: { height: `${el.offsetHeight}px`, paddingTop: estilo.paddingTop, paddingBottom: estilo.paddingBottom, marginBottom: '0px' },
      fechado: { height: '0px', paddingTop: '0px', paddingBottom: '0px', marginBottom: `${-vao}px` },
    };
  }

  // 'crescer': o espaço abre (o que está abaixo desce junto) e o item aparece.
  // Só o último filho: as listas daqui sempre crescem pelo fim.
  function efeitoDeEntrada(el, lista, modo) {
    if (modo !== 'crescer' || el !== lista.lastElementChild) return semEfeito(el);
    if (reduzirMovimento()) {
      return new KeyframeEffect(el, [{ opacity: 0 }, { opacity: 1 }], { duration: 160, easing: CURVA_SAIDA });
    }
    const { aberto, fechado } = alturas(el, lista);
    const escondido = { opacity: 0, transform: 'translateY(-4px)' };
    return new KeyframeEffect(el, [
      { ...fechado, ...escondido, easing: CURVA_SAIDA },
      { ...aberto, ...escondido, offset: 0.45, easing: CURVA_SAIDA },
      { ...aberto, opacity: 1, transform: 'none' },
    ], { duration: 280 });
  }

  // 'recolher': o item desliza para o lado e some, depois o espaço fecha.
  // 'sobrepor': o item esmaece por cima do que entrou no lugar dele.
  function efeitoDeSaida(el, lista, modo) {
    const calmo = reduzirMovimento();
    if (modo === 'sobrepor') {
      // AutoAnimate devolve o item ao fim da lista para animá-lo; a posição
      // certa é a de antes da remoção, guardada por tirarDaLista.
      const lugar = ULTIMO_LUGAR.get(el)
        ?? { top: el.offsetTop, left: el.offsetLeft, width: el.offsetWidth, height: el.offsetHeight };
      const estilo = {
        position: 'absolute',
        top: `${lugar.top}px`,
        left: `${lugar.left}px`,
        width: `${lugar.width}px`,
        height: `${lugar.height}px`,
        margin: '0',
        zIndex: '1',
      };
      return [new KeyframeEffect(el, [{ opacity: 1 }, { opacity: 0 }], { ...FIM_DA_SAIDA, duration: 160, easing: CURVA_SAIDA }), { styleReset: estilo }];
    }
    if (calmo) {
      return [new KeyframeEffect(el, [{ opacity: 1 }, { opacity: 0 }], { ...FIM_DA_SAIDA, duration: 160, easing: CURVA_SAIDA }), { styleReset: false }];
    }
    const { aberto, fechado } = alturas(el, lista);
    const fora = { opacity: 0, transform: 'translateX(12px) scale(0.98)' };
    return [new KeyframeEffect(el, [
      { ...aberto, opacity: 1, transform: 'none', easing: CURVA_SAIDA },
      { ...aberto, ...fora, offset: 0.45, easing: CURVA_SAIDA },
      { ...fechado, ...fora },
    ], { ...FIM_DA_SAIDA, duration: 280 }), { styleReset: false }];
  }

  // Liga a animação numa lista. Devolve (em promessa) o controle do
  // AutoAnimate, com enable()/disable(), ou null se ele não carregar
  // (página aberta do disco, por exemplo): aí os itens só aparecem e somem.
  function animarLista(lista, { entrada = 'nenhuma', saida = 'recolher' } = {}) {
    if (!lista || typeof KeyframeEffect !== 'function') return Promise.resolve(null);
    autoAnimatePronto ??= import(URL_AUTO_ANIMATE)
      .then((modulo) => modulo.default)
      .catch((erro) => {
        console.warn('AutoAnimate não carregou; as listas ficam sem animação.', erro);
        return null;
      });
    return autoAnimatePronto.then((autoAnimate) => {
      if (!autoAnimate) return null;
      const controle = autoAnimate(lista, (el, acao) => {
        if (el === lista || acao === 'remain') return semEfeito(el);
        return acao === 'add' ? efeitoDeEntrada(el, lista, entrada) : efeitoDeSaida(el, lista, saida);
      });
      lista.dataset.listaAnimada = '';
      return controle;
    });
  }

  // Tira um item da lista. Enquanto a saída anima, ele continua na página
  // por um instante: fica inerte, escondido de leitores de tela (numa região
  // aria-live ele seria anunciado de novo) e sem id, para não disputar com
  // o item que entrar no lugar dele.
  function tirarDaLista(el) {
    if (!el?.isConnected) return;
    ULTIMO_LUGAR.set(el, { top: el.offsetTop, left: el.offsetLeft, width: el.offsetWidth, height: el.offsetHeight });
    el.classList.add('is-saindo');
    el.setAttribute('aria-hidden', 'true');
    el.inert = true;
    el.style.pointerEvents = 'none';
    el.removeAttribute('id');
    // O AutoAnimate compara a rolagem de agora com a última que ele ouviu
    // (evento "scroll", que só chega no próximo quadro) e, se diferirem,
    // "desfaz" a diferença. Um foco ou rolagem feitos por código logo antes
    // ficariam para trás, e a página pularia: avisamos a posição atual.
    window.dispatchEvent(new Event('scroll'));
    el.remove();
    // rede de segurança: se o aviso de "terminou" não chegar, ele sai assim mesmo
    setTimeout(() => { if (el.isConnected) el.remove(); }, 1000);
  }

  /* ------------------------------------------------ janela de confirmação */
  // Pergunta antes de uma ação que não se desfaz. Devolve (em promessa)
  // true só se a pessoa confirmar; Esc, Cancelar ou clicar fora dão false.
  // O foco começa em Cancelar: Enter por reflexo não apaga nada.
  function confirmar({ titulo, texto = '', rotulo = 'Apagar', icone = 'trash' }) {
    return new Promise((resolver) => {
      const janela = document.createElement('dialog');
      janela.className = 'janela';
      janela.setAttribute('aria-labelledby', 'confirmar-titulo');
      janela.setAttribute('aria-describedby', 'confirmar-texto');
      janela.innerHTML = `
        <form class="janela__form" method="dialog">
          <div class="janela__corpo">
            <span class="janela__icone">${icon(icone)}</span>
            <h2 class="janela__titulo" id="confirmar-titulo"></h2>
            <p class="janela__texto" id="confirmar-texto"></p>
          </div>
          <div class="janela__pe">
            <button class="btn btn--secondary btn--sm" type="submit" value="nao">Cancelar</button>
            <button class="btn btn--sm janela__apagar" type="submit" value="sim">${icon(icone)}<span></span></button>
          </div>
        </form>`;
      janela.querySelector('.janela__titulo').textContent = titulo;
      janela.querySelector('.janela__texto').textContent = texto;
      janela.querySelector('.janela__apagar span').textContent = rotulo;
      // clicar no fundo escurecido (fora da caixa) também cancela
      janela.addEventListener('click', (evento) => { if (evento.target === janela) janela.close('nao'); });
      janela.addEventListener('close', () => {
        resolver(janela.returnValue === 'sim');
        janela.remove();
      });
      document.body.appendChild(janela);
      janela.showModal();
      janela.querySelector('[value="nao"]').focus();
    });
  }

  /* ------------------------------------------------ histórico de conversas */
  // O menu lateral lista as conversas guardadas no servidor (GET /sessions).
  // Na tela do chat, clicar numa delas avisa o chat.js (evento
  // ui:abrir-conversa), que troca a conversa sem recarregar a página. Nas
  // outras telas, o pedido vai pelo sessionStorage e a página do chat abre.
  // A conversa em andamento é a do localStorage, a mesma chave do chat.js.
  const CHAVE_ABRIR_CONVERSA = 'assessoria_abrir_conversa';
  let conversas = [];
  let conversaAtual = null;
  let pedidoDoHistorico = 0;

  function caixaDoHistorico() {
    return document.getElementById('historico');
  }

  // Hoje, Ontem, Últimos 7 dias, Últimos 30 dias e, depois, por mês.
  function grupoDaData(iso) {
    const data = new Date(iso);
    if (Number.isNaN(data.getTime())) return 'Mais antigas';
    const meiaNoite = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
    const dias = Math.round((meiaNoite(new Date()) - meiaNoite(data)) / 86400000);
    if (dias <= 0) return 'Hoje';
    if (dias === 1) return 'Ontem';
    if (dias < 7) return 'Últimos 7 dias';
    if (dias < 30) return 'Últimos 30 dias';
    const mes = data.toLocaleDateString('pt-BR', { month: 'long', year: 'numeric' });
    return mes.charAt(0).toUpperCase() + mes.slice(1);
  }

  function quando(iso) {
    const data = new Date(iso);
    if (Number.isNaN(data.getTime())) return '';
    return data.toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  }

  function desenharHistorico() {
    const caixa = caixaDoHistorico();
    if (!caixa) return;
    caixa.removeAttribute('aria-busy');
    if (!conversas.length) {
      caixa.innerHTML = '<p class="historico__aviso">As conversas aparecem aqui depois da primeira mensagem.</p>';
      return;
    }

    const grupos = new Map();
    for (const conversa of conversas) {
      const nome = grupoDaData(conversa.atualizada_em);
      if (!grupos.has(nome)) grupos.set(nome, []);
      grupos.get(nome).push(conversa);
    }

    caixa.innerHTML = '';
    let n = 0;
    for (const [nome, itens] of grupos) {
      const idGrupo = `historico-grupo-${n++}`;
      const grupo = document.createElement('div');
      grupo.className = 'historico__grupo';
      grupo.innerHTML = `<p class="historico__dia" id="${idGrupo}"></p><ul class="historico__lista" aria-labelledby="${idGrupo}"></ul>`;
      grupo.firstElementChild.textContent = nome;
      const lista = grupo.lastElementChild;
      for (const conversa of itens) {
        const li = document.createElement('li');
        li.className = 'historico__item';
        li.dataset.sessao = conversa.session_id;
        li.innerHTML = `
          <button class="historico__abrir" type="button" data-abrir-conversa>
            <span class="historico__titulo"></span>
          </button>
          <button class="icon-btn icon-btn--sm historico__apagar" type="button" data-apagar-conversa>${icon('trash')}</button>`;
        const abrir = li.querySelector('.historico__abrir');
        li.querySelector('.historico__titulo').textContent = conversa.titulo;
        const detalhes = [quando(conversa.atualizada_em), `${conversa.total_mensagens} mensagens`].filter(Boolean).join(' · ');
        abrir.title = `${conversa.titulo}\n${detalhes}`;
        li.querySelector('.historico__apagar').setAttribute('aria-label', `Apagar a conversa “${conversa.titulo}”`);
        li.querySelector('.historico__apagar').title = 'Apagar conversa';
        lista.appendChild(li);
      }
      caixa.appendChild(grupo);
    }
    marcarConversaAtual(conversaAtual);
  }

  async function carregarHistorico() {
    const caixa = caixaDoHistorico();
    if (!caixa) return;
    const pedido = ++pedidoDoHistorico;
    try {
      const resposta = await api('/sessions?limite=100');
      if (!resposta.ok) throw new Error(`status ${resposta.status}`);
      const dados = await resposta.json();
      if (pedido !== pedidoDoHistorico) return;   // chegou uma resposta mais nova antes
      conversas = Array.isArray(dados) ? dados : [];
      desenharHistorico();
    } catch (erro) {
      if (pedido !== pedidoDoHistorico) return;
      console.warn('Não consegui carregar o histórico de conversas:', erro);
      // com a lista já na tela, uma falha ao atualizar não apaga o que está lá
      if (conversas.length) return;
      caixa.removeAttribute('aria-busy');
      caixa.innerHTML = `
        <p class="historico__aviso">Não consegui carregar as conversas.<br>
          <button class="btn btn--ghost btn--xs" type="button" data-recarregar-historico>${icon('rotate-ccw')}<span>Tentar de novo</span></button>
        </p>`;
    }
  }

  // Destaca a conversa aberta no chat (só na tela do chat; nas outras,
  // nenhuma conversa está "aberta").
  function marcarConversaAtual(id) {
    conversaAtual = id || null;
    const caixa = caixaDoHistorico();
    if (!caixa) return;
    caixa.querySelectorAll('.historico__item').forEach((li) => {
      const botao = li.querySelector('.historico__abrir');
      if (li.dataset.sessao === conversaAtual) botao.setAttribute('aria-current', 'true');
      else botao.removeAttribute('aria-current');
    });
  }

  // Liga/desliga o "carregando" de uma conversa enquanto o chat a busca.
  function conversaCarregando(id, carregando) {
    const li = caixaDoHistorico()?.querySelector(`.historico__item[data-sessao="${CSS.escape(id)}"]`);
    li?.querySelector('.historico__abrir').classList.toggle('is-carregando', carregando);
  }

  function abrirConversaDoHistorico(id) {
    fecharMenu(false);
    if (document.body.dataset.page === 'chat') {
      document.dispatchEvent(new CustomEvent('ui:abrir-conversa', { detail: { sessionId: id } }));
      return;
    }
    try { sessionStorage.setItem(CHAVE_ABRIR_CONVERSA, id); } catch { /* sem sessionStorage: abre a conversa atual */ }
    window.location.href = 'index.html';
  }

  async function apagarConversaDoHistorico(id) {
    const conversa = conversas.find((c) => c.session_id === id);
    if (!conversa) return;
    // apagar a conversa aberta enquanto o assessor ainda responde nela
    // deixaria a resposta sem lugar para ser gravada
    if (id === conversaAtual && document.body.hasAttribute('data-respondendo')) {
      toast({ titulo: 'Espere a resposta terminar', texto: 'Depois disso você pode apagar esta conversa.' });
      return;
    }
    const ok = await confirmar({
      titulo: 'Apagar esta conversa?',
      texto: `“${conversa.titulo}” sai do histórico e da memória do assessor. Não dá para desfazer. Lançamentos e eventos registrados nela continuam salvos.`,
      rotulo: 'Apagar conversa',
    });
    if (!ok) return;

    try {
      const resposta = await api(`/sessions/${encodeURIComponent(id)}`, { method: 'DELETE' });
      if (!resposta.ok && resposta.status !== 404) {
        let detalhe = '';
        try { detalhe = (await resposta.json()).detail; } catch { /* sem corpo */ }
        throw new Error(typeof detalhe === 'string' && detalhe ? detalhe : 'Não consegui apagar a conversa agora.');
      }
    } catch (erro) {
      toast({ tipo: 'erro', titulo: 'A conversa não foi apagada', texto: erro.message });
      return;
    }

    conversas = conversas.filter((c) => c.session_id !== id);
    desenharHistorico();
    toast({ tipo: 'ok', titulo: 'Conversa apagada' });
    document.dispatchEvent(new CustomEvent('ui:conversa-apagada', { detail: { sessionId: id } }));
  }

  /* ------------------------------------------------ aviso na aba */
  // Resposta chegou com a aba em segundo plano: o ícone da aba ganha um
  // ponto e o título mostra quantas chegaram. Some ao voltar para a aba.
  const TITULO_ORIGINAL = document.title;
  const ICONE_COM_AVISO =
    'data:image/svg+xml,' + encodeURIComponent(
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" fill="none">' +
      '<rect width="32" height="32" rx="8" fill="#047857"/>' +
      '<path d="M8.5 23.5 16 8.5l7.5 15" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>' +
      '<circle cx="16" cy="20.4" r="2.3" fill="#fff"/>' +
      '<circle cx="25" cy="7" r="6.5" fill="#EF4444" stroke="#fff" stroke-width="2"/></svg>');
  let avisosNaAba = 0;
  let iconeOriginal = null;

  function trocarIconeDaAba(href) {
    const atual = document.querySelector('link[rel="icon"][type="image/svg+xml"]');
    if (!atual) return;
    iconeOriginal ??= atual.getAttribute('href');
    // trocar o elemento (e não só o href) faz o Chrome redesenhar o ícone
    const novo = atual.cloneNode();
    novo.setAttribute('href', href);
    atual.replaceWith(novo);
  }

  function avisarNaAba() {
    if (!document.hidden) return;
    avisosNaAba += 1;
    document.title = `(${avisosNaAba}) ${TITULO_ORIGINAL}`;
    trocarIconeDaAba(ICONE_COM_AVISO);
  }

  document.addEventListener('visibilitychange', () => {
    if (document.hidden || !avisosNaAba) return;
    avisosNaAba = 0;
    document.title = TITULO_ORIGINAL;
    if (iconeOriginal) trocarIconeDaAba(iconeOriginal);
  });

  /* ------------------------------------------------ toasts */
  // acao (opcional): { rotulo, aoClicar } vira um botão no aviso ("Desfazer");
  // clicar nele chama aoClicar e fecha o aviso.
  function toast({ titulo, texto = '', tipo = 'info', duracao = 5000, acao = null }) {
    let caixa = document.getElementById('toaster');
    if (!caixa) {
      caixa = document.createElement('div');
      caixa.id = 'toaster';
      caixa.className = 'toaster';
      caixa.setAttribute('role', 'status');
      caixa.setAttribute('aria-live', 'polite');
      document.body.appendChild(caixa);
      // quando um aviso fecha, os de baixo sobem para o lugar dele
      animarLista(caixa, { saida: 'recolher' });
    }

    const iconeNome = { ok: 'check-circle', erro: 'alert-circle' }[tipo] || 'info';
    const el = document.createElement('div');
    el.className = `toast toast--${tipo}`;
    el.innerHTML = `
      <span class="toast__icon">${icon(iconeNome)}</span>
      <div class="toast__body">
        <p class="toast__title">${escapar(titulo)}</p>
        ${texto ? `<p class="toast__text">${escapar(texto)}</p>` : ''}
      </div>
      ${acao ? `<button class="btn btn--ghost btn--xs toast__acao" type="button">${escapar(acao.rotulo)}</button>` : ''}
      <button class="icon-btn icon-btn--sm toast__close" type="button" aria-label="Fechar aviso">${icon('x')}</button>
      ${duracao ? '<span class="toast__timer" aria-hidden="true"></span>' : ''}`;

    let timer = null;
    let contagem = null;
    const fechar = () => {
      if (!el.isConnected || el.classList.contains('is-leaving') || el.classList.contains('is-saindo')) return;
      clearTimeout(timer);
      contagem?.pause();   // pausar (e não cancelar): a barrinha não volta a encher enquanto sai
      if (caixa.hasAttribute('data-lista-animada')) { tirarDaLista(el); return; }
      el.classList.add('is-leaving');
      setTimeout(() => el.remove(), 170);
    };

    el.querySelector('.toast__close').addEventListener('click', fechar);
    el.querySelector('.toast__acao')?.addEventListener('click', () => { fechar(); acao.aoClicar(); });
    caixa.appendChild(el);

    if (duracao) {
      // A barrinha no rodapé é o próprio relógio: quando ela acaba, o aviso
      // fecha. Com o mouse em cima, ela pausa e retoma de onde parou.
      const barra = el.querySelector('.toast__timer');
      if (typeof barra.animate === 'function') {
        contagem = barra.animate(
          [{ transform: 'scaleX(1)' }, { transform: 'scaleX(0)' }],
          { duration: duracao, easing: 'linear', fill: 'forwards' },
        );
        contagem.onfinish = fechar;
        el.addEventListener('mouseenter', () => contagem.pause());
        el.addEventListener('mouseleave', () => contagem.play());
      } else {
        barra.remove();
        const agendar = () => { timer = setTimeout(fechar, duracao); };
        el.addEventListener('mouseenter', () => clearTimeout(timer));
        el.addEventListener('mouseleave', agendar);
        agendar();
      }
    }
    return fechar;
  }

  /* ------------------------------------------------ eventos globais */
  document.addEventListener('click', (evento) => {
    const alvo = evento.target;

    if (alvo.closest('[data-open-drawer]')) { abrirMenuLateral(); return; }
    if (alvo.closest('[data-close-drawer]')) { fecharMenu(); return; }
    if (alvo.closest('[data-ocultar-sidebar]')) { definirSidebar(true); return; }

    const tema = alvo.closest('[data-theme-choice]');
    if (tema) {
      if (tema.getAttribute('aria-pressed') !== 'true') trocarTema(tema.dataset.themeChoice);
      return;
    }

    if (alvo.closest('[data-logout]')) { sair(); return; }

    const itemDoHistorico = alvo.closest('.historico__item');
    if (itemDoHistorico) {
      const id = itemDoHistorico.dataset.sessao;
      if (alvo.closest('[data-apagar-conversa]')) apagarConversaDoHistorico(id);
      else if (alvo.closest('[data-abrir-conversa]')) abrirConversaDoHistorico(id);
      return;
    }
    if (alvo.closest('[data-recarregar-historico]')) { carregarHistorico(); return; }

    if (alvo.closest('[data-nova-conversa]')) {
      fecharMenu(false);
      if (document.body.dataset.page === 'chat') {
        document.dispatchEvent(new CustomEvent('ui:nova-conversa'));
      } else {
        window.location.href = 'index.html#nova';
      }
    }
  });

  document.addEventListener('keydown', (evento) => {
    if (evento.key === 'Escape' && menuAberto()) { fecharMenu(); return; }

    // Ctrl+\ (⌘+\ no Mac) mostra ou esconde o menu lateral.
    const atalho = (evento.ctrlKey || evento.metaKey) && !evento.altKey && !evento.shiftKey
      && (evento.key === '\\' || evento.code === 'Backslash' || evento.code === 'IntlBackslash');
    if (atalho && document.getElementById('sidebar')) {
      evento.preventDefault();
      if (telaLarga.matches) {
        // Pelo teclado o foco fica onde está (por exemplo, digitando no chat),
        // e a troca é instantânea: atalho repetido o dia todo não deve animar.
        const raiz = document.documentElement;
        raiz.classList.add('sem-animacao');
        definirSidebar(!sidebarOculta(), { focar: false });
        void raiz.offsetWidth;   // aplica o novo estado já sem transição
        requestAnimationFrame(() => raiz.classList.remove('sem-animacao'));
      } else if (menuAberto()) {
        fecharMenu();
      } else {
        abrirMenu();
      }
    }
  });

  /* ------------------------------------------------ início */
  montarSidebar();
  pintarIcones();
  marcarTema(lerTema());
  preencherUsuario();
  carregarHistorico();

  // O esqueleto (base.css) sai na primeira resposta do servidor, ou no erro.
  function tirarEsqueleto(raiz) {
    if (!raiz?.classList.contains('is-esqueleto')) return;
    raiz.classList.remove('is-esqueleto');
    raiz.classList.add('saiu-do-esqueleto');
    setTimeout(() => raiz.classList.remove('saiu-do-esqueleto'), 400);
  }

  window.UI = {
    API_BASE,
    tirarEsqueleto,
    api,
    icon,
    logo,
    escapar,
    pintarIcones,
    toast,
    corDoTema,
    lerSessao,
    irParaLogin,
    parametros,
    gravarParametros,
    iniciais,
    animar,
    aoTerminar,
    reduzirMovimento,
    avisarNaAba,
    animarLista,
    tirarDaLista,
    confirmar,
    // usado pelo chat.js: atualizar a lista depois de cada resposta,
    // destacar a conversa aberta e mostrar qual está sendo carregada
    historico: {
      recarregar: carregarHistorico,
      marcarAtual: marcarConversaAtual,
      carregando: conversaCarregando,
      CHAVE_ABRIR: CHAVE_ABRIR_CONVERSA,
    },
  };
})();
