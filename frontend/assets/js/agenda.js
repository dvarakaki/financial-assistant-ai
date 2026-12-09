/* =========================================================
   AssessorIA — Agenda

   Calendário com visões de dia, semana e mês, sobre a mesma tabela
   de eventos que o assessor usa no chat (API /agenda/eventos).

   - Clicar (ou arrastar) num horário vazio cria um evento ali.
   - Clicar num evento abre o detalhe; de lá, editar ou excluir.
   - Arrastar um evento muda o dia/horário; puxar a borda de baixo
     muda o fim. Excluir tem "Desfazer".
   - Com o Google Agenda conectado, os eventos de lá vêm junto (id
     "g:...", com um "G" antes do título) e os daqui vão para lá. Os do
     Google que têm convidados ou são de outra pessoa só se leem aqui.

   Horários: tudo aqui é o relógio de parede de Brasília, como a API
   devolve ("2026-12-16T14:00"); as datas do JS são só portadoras
   desses números (ano, mês, dia, hora, minuto).
   ========================================================= */
(() => {
  'use strict';

  const { api, icon, escapar, toast, pintarIcones, parametros, gravarParametros, reduzirMovimento, confirmar } = window.UI;
  const $ = (seletor, raiz = document) => raiz.querySelector(seletor);

  const MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho',
    'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];
  const MESES_CURTOS = ['jan.', 'fev.', 'mar.', 'abr.', 'maio', 'jun.', 'jul.', 'ago.', 'set.', 'out.', 'nov.', 'dez.'];
  const DIAS_CURTOS = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'];
  const DIAS_LONGOS = ['domingo', 'segunda-feira', 'terça-feira', 'quarta-feira', 'quinta-feira', 'sexta-feira', 'sábado'];
  const LETRAS = ['D', 'S', 'T', 'Q', 'Q', 'S', 'S'];
  const VISOES = ['dia', 'semana', 'mes'];

  const PASSO = 15;               // minutos: o que arrastar "encaixa"
  const MIN_VISUAL = 25;          // minutos: altura mínima de um evento na grade
  const DIAS_PROXIMOS = 14;
  const CHAVE_VISAO = 'assessoria_agenda_visao';
  const CHAVE_PERGUNTA = 'assessoria_pergunta';

  /* ------------------------------------------------ datas */
  const dois = (n) => String(n).padStart(2, '0');
  const inicioDoDia = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const somarDias = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n, d.getHours(), d.getMinutes());
  const somarMin = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate(), d.getHours(), d.getMinutes() + n);
  const mesmoDia = (a, b) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
  const diasEntre = (a, b) => Math.round((inicioDoDia(b) - inicioDoDia(a)) / 86400000);
  const minutosEntre = (a, b) => Math.round((b - a) / 60000);
  const isoDia = (d) => `${d.getFullYear()}-${dois(d.getMonth() + 1)}-${dois(d.getDate())}`;
  const isoHora = (d) => `${isoDia(d)}T${dois(d.getHours())}:${dois(d.getMinutes())}`;
  const hhmm = (d) => `${dois(d.getHours())}:${dois(d.getMinutes())}`;
  const ehMeiaNoite = (d) => d.getHours() === 0 && d.getMinutes() === 0;

  function lerData(texto) {
    const [dia, hora = '00:00'] = String(texto).split('T');
    const [a, m, d] = dia.split('-').map(Number);
    const [h, mi] = hora.split(':').map(Number);
    return new Date(a, m - 1, d, h || 0, mi || 0);
  }
  const dataValida = (texto) => /^\d{4}-\d{2}-\d{2}$/.test(texto || '') && !Number.isNaN(lerData(texto).getTime());

  // Agora, no relógio de Brasília (o navegador pode estar em outro fuso).
  const formatoBrasilia = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  });
  function agora() {
    const p = Object.fromEntries(formatoBrasilia.formatToParts(new Date()).map((x) => [x.type, x.value]));
    return new Date(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute);
  }
  const hoje = () => inicioDoDia(agora());

  // "quarta-feira, 9 de dezembro" (com o ano só se não for o deste ano)
  function rotuloDia(d, { ano = false } = {}) {
    const mostrarAno = ano || d.getFullYear() !== hoje().getFullYear();
    return `${DIAS_LONGOS[d.getDay()]}, ${d.getDate()} de ${MESES[d.getMonth()]}${mostrarAno ? ` de ${d.getFullYear()}` : ''}`;
  }
  const rotuloCurto = (d) => `${d.getDate()} de ${MESES_CURTOS[d.getMonth()]}`;

  function duracaoTexto(minutos) {
    if (minutos < 60) return `${minutos} min`;
    const h = Math.floor(minutos / 60), m = minutos % 60;
    return m ? `${h} h ${m} min` : `${h} h`;
  }

  /* ------------------------------------------------ estado */
  const estado = {
    visao: 'semana',
    foco: hoje(),          // o dia de referência da visão
    miniMes: null,         // o mês mostrado no calendário pequeno
    eventos: [],           // os do período visível
    conhecidos: new Map(), // id -> evento (visível ou da lista de próximos)
    pedido: 0,
    aberto: null,          // id do evento no detalhe
    google: { conectado: false },   // situação que veio com a última leitura
  };

  const corpoCal = $('#cal-corpo');
  const detalhe = $('#detalhe');
  const modal = $('#modal');
  const form = $('#form-evento');
  const horaPx = () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--hora-h')) || 48;

  function preparar(ev) {
    const pronto = { ...ev, ini: lerData(ev.inicio), ter: lerData(ev.fim), cor: ev.cor || 'azul' };
    estado.conhecidos.set(pronto.id, pronto);
    return pronto;
  }
  // ids: número (daqui) ou "g:..." (do Google Agenda)
  const idDe = (valor) => (/^\d+$/.test(String(valor)) ? Number(valor) : String(valor));
  const doGoogle = (ev) => ev.origem === 'google';
  const soLeitura = (ev) => doGoogle(ev) && !ev.editavel;
  const caminhoDe = (ev) => (doGoogle(ev)
    ? `/agenda/google/${encodeURIComponent(String(ev.id).slice(2))}`
    : `/agenda/eventos/${ev.id}`);
  const marcaGoogle = (ev) => (doGoogle(ev) ? '<span class="fonte-google" title="Do Google Agenda" aria-hidden="true">G</span>' : '');

  // No mês, evento que atravessa a meia-noite vira faixa, como os de dia inteiro.
  const ehFaixa = (ev) => ev.dia_inteiro || diasEntre(ev.ini, somarMin(ev.ter, -1)) >= 1;
  const passou = (ev) => ev.ter <= agora();

  /* ------------------------------------------------ API */
  async function chamar(caminho, { metodo = 'GET', corpo } = {}) {
    const opcoes = { method: metodo };
    if (corpo !== undefined) {
      opcoes.headers = { 'Content-Type': 'application/json' };
      opcoes.body = JSON.stringify(corpo);
    }
    const resposta = await api(caminho, opcoes);
    if (resposta.status === 204) return null;
    let dados = null;
    try { dados = await resposta.json(); } catch { /* corpo vazio ou não-JSON */ }
    if (!resposta.ok) {
      const detalheErro = dados?.detail;
      const texto = typeof detalheErro === 'string'
        ? detalheErro
        : Array.isArray(detalheErro) ? detalheErro.map((d) => d.msg).join(' ') : `A API respondeu ${resposta.status}.`;
      const erro = new Error(texto);
      erro.status = resposta.status;
      throw erro;
    }
    return dados;
  }

  function mensagem(erro) {
    if (erro instanceof TypeError) return 'Sem conexão com o servidor. Confira se a API está no ar.';
    return erro?.message || 'Algo deu errado.';
  }

  /* ------------------------------------------------ período e navegação */
  function periodo(visao = estado.visao, foco = estado.foco) {
    if (visao === 'dia') return { de: foco, ate: foco, dias: [foco] };
    if (visao === 'semana') {
      const de = somarDias(foco, -foco.getDay());
      const dias = Array.from({ length: 7 }, (_, i) => somarDias(de, i));
      return { de, ate: dias[6], dias };
    }
    const primeiro = new Date(foco.getFullYear(), foco.getMonth(), 1);
    const ultimo = new Date(foco.getFullYear(), foco.getMonth() + 1, 0);
    const de = somarDias(primeiro, -primeiro.getDay());
    const ate = somarDias(ultimo, 6 - ultimo.getDay());
    const dias = Array.from({ length: diasEntre(de, ate) + 1 }, (_, i) => somarDias(de, i));
    return { de, ate, dias };
  }

  function irPara(dia, visao = estado.visao) {
    estado.foco = inicioDoDia(dia);
    estado.visao = visao;
    estado.miniMes = new Date(estado.foco.getFullYear(), estado.foco.getMonth(), 1);
    fecharDetalhe();
    desenhar();
    carregar();
  }

  function mover(passo) {
    const f = estado.foco;
    if (estado.visao === 'dia') return irPara(somarDias(f, passo));
    if (estado.visao === 'semana') return irPara(somarDias(f, 7 * passo));
    const alvo = new Date(f.getFullYear(), f.getMonth() + passo, 1);
    const ultimoDia = new Date(alvo.getFullYear(), alvo.getMonth() + 1, 0).getDate();
    irPara(new Date(alvo.getFullYear(), alvo.getMonth(), Math.min(f.getDate(), ultimoDia)));
  }

  function lerEstadoInicial() {
    const p = parametros();
    const visao = p.get('visao');
    const estreita = window.matchMedia('(max-width: 720px)').matches;
    let salva = null;
    try { salva = localStorage.getItem(CHAVE_VISAO); } catch { /* sem localStorage */ }
    if (VISOES.includes(visao)) estado.visao = visao;
    else if (estreita) estado.visao = 'dia';
    else if (VISOES.includes(salva)) estado.visao = salva;
    if (dataValida(p.get('dia'))) estado.foco = lerData(p.get('dia'));
    estado.miniMes = new Date(estado.foco.getFullYear(), estado.foco.getMonth(), 1);
  }

  function gravarEstado() {
    gravarParametros(new URLSearchParams({ visao: estado.visao, dia: isoDia(estado.foco) }));
    try { localStorage.setItem(CHAVE_VISAO, estado.visao); } catch { /* sem localStorage */ }
  }

  /* ------------------------------------------------ leitura */
  let temporizadorCarregando = null;
  function mostrarCarregando(sim) {
    clearTimeout(temporizadorCarregando);
    const el = $('#cal-carregando');
    if (!sim) { el.hidden = true; return; }
    // só aparece se demorar: uma resposta rápida não pisca nada
    temporizadorCarregando = setTimeout(() => { el.hidden = false; }, 250);
  }

  function mostrarAviso(texto) {
    const aviso = $('#cal-aviso');
    aviso.innerHTML = `${icon('alert-circle')}<span>${escapar(texto)}</span>
      <button class="btn btn--secondary btn--xs" type="button" id="cal-tentar">Tentar de novo</button>`;
    aviso.hidden = false;
    $('#cal-tentar').addEventListener('click', () => carregar());
  }
  const esconderAviso = () => { $('#cal-aviso').hidden = true; };

  async function carregar({ silencioso = false } = {}) {
    const meu = ++estado.pedido;
    const { de, ate } = periodo();
    if (!silencioso) mostrarCarregando(true);
    try {
      const corpo = await chamar(`/agenda/eventos?de=${isoDia(de)}&ate=${isoDia(ate)}`);
      if (meu !== estado.pedido) return;
      estado.eventos = corpo.eventos.map(preparar);
      esconderAviso();
      atualizarGoogle(corpo.google);
    } catch (erro) {
      if (meu !== estado.pedido) return;
      mostrarAviso(mensagem(erro));
    } finally {
      if (meu === estado.pedido) mostrarCarregando(false);
    }
    if (!interacao) desenhar();
  }

  async function carregarProximos() {
    const lista = $('#proximos-lista');
    const de = hoje();
    try {
      const corpo = await chamar(`/agenda/eventos?de=${isoDia(de)}&ate=${isoDia(somarDias(de, DIAS_PROXIMOS - 1))}`);
      desenharProximos(corpo.eventos.map(preparar));
    } catch (erro) {
      lista.innerHTML = `<p class="proximos__vazio">${escapar(mensagem(erro))}</p>`;
    }
  }

  /* ------------------------------------------------ desenho geral */
  function desenhar() {
    document.querySelectorAll('.visoes [data-visao]').forEach((b) => {
      b.setAttribute('aria-pressed', String(b.dataset.visao === estado.visao));
    });
    desenharTitulo();
    desenharMini();
    if (estado.visao === 'mes') desenharMes();
    else desenharGrade();
    marcarAberto();
    gravarEstado();
  }

  function desenharTitulo() {
    const { de, ate } = periodo();
    let texto;
    if (estado.visao === 'dia') texto = rotuloDia(de, { ano: true });
    else if (estado.visao === 'mes') texto = `${MESES[estado.foco.getMonth()]} de ${estado.foco.getFullYear()}`;
    else if (de.getMonth() === ate.getMonth()) texto = `${de.getDate()} – ${ate.getDate()} de ${MESES[de.getMonth()]} de ${de.getFullYear()}`;
    else if (de.getFullYear() === ate.getFullYear()) texto = `${rotuloCurto(de)} – ${rotuloCurto(ate)} de ${ate.getFullYear()}`;
    else texto = `${rotuloCurto(de)} de ${de.getFullYear()} – ${rotuloCurto(ate)} de ${ate.getFullYear()}`;
    $('#cal-titulo').textContent = texto;
    $('#cal-seletor').value = isoDia(estado.foco);
  }

  /* ------------------------------------------------ calendário pequeno */
  function desenharMini() {
    const mes = estado.miniMes;
    $('#mini-titulo').textContent = `${MESES[mes.getMonth()]} de ${mes.getFullYear()}`;
    const inicio = somarDias(mes, -mes.getDay());
    const { de, ate } = periodo();
    const hojeD = hoje();
    const destacarVista = estado.visao !== 'mes';
    const cab = LETRAS.map((l, i) => `<span class="mini__sem" aria-hidden="true" title="${DIAS_LONGOS[i]}">${l}</span>`).join('');
    const dias = Array.from({ length: 42 }, (_, i) => {
      const d = somarDias(inicio, i);
      const classes = ['mini__dia'];
      if (d.getMonth() !== mes.getMonth()) classes.push('is-fora');
      if (destacarVista && d >= de && d <= ate) classes.push('is-na-vista');
      if (mesmoDia(d, estado.foco)) classes.push('is-foco');
      if (mesmoDia(d, hojeD)) classes.push('is-hoje');
      return `<button class="${classes.join(' ')}" type="button" data-mini="${isoDia(d)}"
        aria-label="${escapar(rotuloDia(d, { ano: true }))}"${mesmoDia(d, hojeD) ? ' aria-current="date"' : ''}>${d.getDate()}</button>`;
    }).join('');
    $('#mini-grade').innerHTML = cab + dias;
  }

  /* ------------------------------------------------ próximos compromissos */
  function desenharProximos(eventos) {
    const lista = $('#proximos-lista');
    const agoraD = agora();
    const futuros = eventos.filter((ev) => ev.ter > agoraD).slice(0, 8);
    if (!futuros.length) {
      lista.innerHTML = `<p class="proximos__vazio">Nada marcado nos próximos ${DIAS_PROXIMOS} dias.
        <button type="button" data-novo>Marcar um compromisso</button></p>`;
      return;
    }
    const hojeD = hoje();
    let diaAtual = null;
    const partes = [];
    for (const ev of futuros) {
      const dia = ev.ini < hojeD ? hojeD : inicioDoDia(ev.ini);
      if (!diaAtual || !mesmoDia(dia, diaAtual)) {
        diaAtual = dia;
        const dif = diasEntre(hojeD, dia);
        const rotulo = dif === 0 ? 'Hoje' : dif === 1 ? 'Amanhã' : `${DIAS_CURTOS[dia.getDay()]}, ${rotuloCurto(dia)}`;
        partes.push(`<h3 class="proximos__dia${dif === 0 ? ' is-hoje' : ''}">${rotulo}</h3>`);
      }
      const quando = ev.dia_inteiro ? 'Dia inteiro' : ev.sem_fim ? hhmm(ev.ini) : `${hhmm(ev.ini)} – ${hhmm(ev.ter)}`;
      partes.push(`
        <button class="proximo" type="button" data-cor="${ev.cor}" data-proximo="${ev.id}">
          <span class="proximo__barra" aria-hidden="true"></span>
          <span class="proximo__texto">
            <span class="proximo__titulo">${marcaGoogle(ev)}${escapar(ev.titulo)}</span>
            <span class="proximo__quando">${quando}${ev.origem === 'chat' ? `<span title="Marcado pelo assessor">${icon('message')}</span>` : ''}</span>
          </span>
        </button>`);
    }
    lista.innerHTML = partes.join('');
  }

  /* ------------------------------------------------ semana e dia */
  function segmentosDoDia(dia) {
    const ini = inicioDoDia(dia), fim = somarDias(ini, 1);
    return estado.eventos
      .filter((ev) => !ev.dia_inteiro && ev.ini < fim && ev.ter > ini)
      .map((ev) => ({
        ev,
        a: Math.max(0, minutosEntre(ini, ev.ini)),
        b: Math.min(1440, minutosEntre(ini, ev.ter)),
        terminaAqui: ev.ter <= fim,
      }));
  }

  // Eventos que se cruzam dividem a largura, como no Google Agenda: cada
  // grupo de sobrepostos ganha colunas, e um evento se estica para a direita
  // enquanto ninguém do grupo ocupa aquele pedaço.
  function dispor(segmentos) {
    const fimVisual = (s) => Math.max(s.b, s.a + MIN_VISUAL);
    segmentos.sort((x, y) => x.a - y.a || (y.b - y.a) - (x.b - x.a));
    const grupos = [];
    let grupo = [], fimDoGrupo = -1;
    for (const s of segmentos) {
      if (grupo.length && s.a >= fimDoGrupo) { grupos.push(grupo); grupo = []; fimDoGrupo = -1; }
      grupo.push(s);
      fimDoGrupo = Math.max(fimDoGrupo, fimVisual(s));
    }
    if (grupo.length) grupos.push(grupo);
    for (const g of grupos) {
      const colunas = [];
      for (const s of g) {
        let c = colunas.findIndex((fim) => fim <= s.a);
        if (c === -1) { c = colunas.length; colunas.push(fimVisual(s)); } else colunas[c] = fimVisual(s);
        s.col = c;
      }
      for (const s of g) {
        s.cols = colunas.length;
        s.span = 1;
        for (let c = s.col + 1; c < s.cols; c++) {
          if (g.some((o) => o.col === c && o.a < fimVisual(s) && fimVisual(o) > s.a)) break;
          s.span += 1;
        }
      }
    }
    return segmentos;
  }

  function textoHora(ev) {
    if (ev.sem_fim) return hhmm(ev.ini);
    if (!mesmoDia(ev.ini, somarMin(ev.ter, -1))) return `${rotuloCurto(ev.ini)}, ${hhmm(ev.ini)} – ${rotuloCurto(ev.ter)}, ${hhmm(ev.ter)}`;
    return `${hhmm(ev.ini)} – ${hhmm(ev.ter)}`;
  }

  function rotuloAcessivel(ev) {
    const quando = ev.dia_inteiro ? `${rotuloDia(ev.ini)}, dia inteiro` : `${rotuloDia(ev.ini)}, ${textoHora(ev)}`;
    return `${ev.titulo}, ${quando}`;
  }

  function blocoHtml(s) {
    const { ev } = s;
    const px = horaPx();
    const alt = Math.max(((s.b - s.a) / 60) * px, 20);
    const curto = alt < 40;
    const classes = ['ev'];
    if (curto) classes.push('ev--curto');
    else if (alt >= 80) classes.push('ev--alto');
    if (passou(ev)) classes.push('is-passado');
    if (soLeitura(ev)) classes.push('is-so-leitura');
    const local = !curto && alt >= 64 && ev.local ? `<span class="ev__local">${escapar(ev.local)}</span>` : '';
    // Sobrepostos: quem não é o último da fila fica mais largo e o seguinte
    // se deita por cima, deslocado (como no Google Agenda): os títulos leem melhor.
    const x = s.col / s.cols;
    const w = s.col + s.span < s.cols ? Math.min(1 - x, (s.span / s.cols) * 1.7) : s.span / s.cols;
    return `
      <div class="${classes.join(' ')}" role="button" tabindex="0" data-ev="${ev.id}" data-cor="${ev.cor}"
        style="--top:${(s.a / 60) * px}px;--alt:${alt}px;--x:${x};--w:${w};--z:${s.col + 1}"
        aria-label="${escapar(rotuloAcessivel(ev))}">
        <span class="ev__titulo">${marcaGoogle(ev)}${escapar(ev.titulo)}</span>
        <span class="ev__hora num">${curto ? hhmm(ev.ini) : textoHora(ev)}</span>
        ${local}
        ${s.terminaAqui && !soLeitura(ev) ? '<span class="ev__alca" data-alca aria-hidden="true"></span>' : ''}
      </div>`;
  }

  // Faixas (dia inteiro): cada uma ocupa colunas [c0, c1) e ganha a primeira
  // linha livre. dias = os dias visíveis em sequência.
  function faixasDe(eventos, dias) {
    const de = dias[0], fim = somarDias(dias[dias.length - 1], 1);
    const linhas = [];
    return eventos
      .filter((ev) => ev.ini < fim && ev.ter > de)
      .sort((x, y) => x.ini - y.ini || (y.ter - y.ini) - (x.ter - x.ini))
      .map((ev) => {
        const c0 = Math.max(0, diasEntre(de, ev.ini));
        // fim exclusivo: meia-noite conta como o dia anterior
        const ultimoDia = ehMeiaNoite(ev.ter) ? somarDias(ev.ter, -1) : ev.ter;
        const c1 = Math.max(c0 + 1, Math.min(dias.length, diasEntre(de, ultimoDia) + 1));
        let l = linhas.findIndex((ocupado) => ocupado.every(([a, b]) => c1 <= a || c0 >= b));
        if (l === -1) { l = linhas.length; linhas.push([]); }
        linhas[l].push([c0, c1]);
        return { ev, c0, c1, linha: l, antes: ev.ini < de, depois: ev.ter > fim };
      });
  }

  function faixaHtml(f, linhaCss) {
    const { ev } = f;
    const classes = ['faixa'];
    if (f.antes) classes.push('continua-antes');
    if (f.depois) classes.push('continua-depois');
    const hora = ev.dia_inteiro ? '' : `<span class="num">${hhmm(ev.ini)}</span>`;
    return `<div class="${classes.join(' ')}" role="button" tabindex="0" data-ev="${ev.id}" data-cor="${ev.cor}"
      style="--de:${f.c0 + 1};--ate:${f.c1 + 1};--linha:${linhaCss}" aria-label="${escapar(rotuloAcessivel(ev))}">
      ${hora}<span class="faixa__titulo">${marcaGoogle(ev)}${escapar(ev.titulo)}</span></div>`;
  }

  let primeiraGrade = true;
  function desenharGrade() {
    const { dias } = periodo();
    const hojeD = hoje();
    const anterior = corpoCal.querySelector('.grade__rolagem');
    const rolagemAntes = anterior && corpoCal.dataset.visao === estado.visao ? anterior.scrollTop : null;
    corpoCal.dataset.visao = estado.visao;

    const cab = dias.map((d) => `
      <div class="grade__cab${mesmoDia(d, hojeD) ? ' is-hoje' : ''}">
        <span class="grade__sem">${DIAS_CURTOS[d.getDay()]}</span>
        <button class="grade__num num" type="button" data-ir-dia="${isoDia(d)}"
          aria-label="Ver o dia ${escapar(rotuloDia(d))}"${mesmoDia(d, hojeD) ? ' aria-current="date"' : ''}>${d.getDate()}</button>
      </div>`).join('');

    const faixas = faixasDe(estado.eventos.filter((ev) => ev.dia_inteiro), dias);
    const horas = Array.from({ length: 23 }, (_, i) => `<span class="grade__hora num" style="top:${(i + 1) * horaPx()}px">${dois(i + 1)}:00</span>`).join('');
    const colunas = dias.map((d, i) => {
      const blocos = dispor(segmentosDoDia(d)).map(blocoHtml).join('');
      return `<div class="grade__dia${mesmoDia(d, hojeD) ? ' is-hoje' : ''}" data-dia="${isoDia(d)}" data-col="${i}">${blocos}</div>`;
    }).join('');

    corpoCal.innerHTML = `
      <div class="grade" style="--dias:${dias.length}">
        <div class="grade__topo">
          <div class="grade__canto"></div>${cab}
          <div class="grade__rotulo-inteiro">dia todo</div>
          <div class="faixas" data-faixas>${faixas.map((f) => faixaHtml(f, f.linha + 1)).join('')}</div>
        </div>
        <div class="grade__rolagem">
          <div class="grade__horas">
            <div class="grade__calha" aria-hidden="true">${horas}</div>
            ${colunas}
          </div>
        </div>
      </div>`;

    posicionarAgora();
    const rolagem = corpoCal.querySelector('.grade__rolagem');
    if (rolagemAntes !== null && !primeiraGrade) {
      rolagem.scrollTop = rolagemAntes;
    } else {
      // abre perto de agora (se hoje está na tela) ou do primeiro evento
      const temHoje = dias.some((d) => mesmoDia(d, hojeD));
      const primeiros = estado.eventos.filter((ev) => !ev.dia_inteiro).map((ev) => ev.ini.getHours() * 60 + ev.ini.getMinutes());
      const alvo = temHoje ? (agora().getHours() * 60 + agora().getMinutes()) - 90
        : primeiros.length ? Math.min(...primeiros) - 30 : 7 * 60;
      rolagem.scrollTop = Math.max(0, (alvo / 60) * horaPx());
      primeiraGrade = !estado.eventos.length && !temHoje;   // sem dados ainda: reposiciona quando chegarem
    }
  }

  function posicionarAgora() {
    corpoCal.querySelectorAll('.agora').forEach((el) => el.remove());
    const coluna = corpoCal.querySelector(`.grade__dia[data-dia="${isoDia(hoje())}"]`);
    if (!coluna) return;
    const a = agora();
    const linha = document.createElement('div');
    linha.className = 'agora';
    linha.setAttribute('aria-hidden', 'true');
    linha.style.setProperty('--top', `${((a.getHours() * 60 + a.getMinutes()) / 60) * horaPx()}px`);
    coluna.appendChild(linha);
  }

  /* ------------------------------------------------ mês */
  function desenharMes() {
    const { dias } = periodo();
    const hojeD = hoje();
    const semanas = [];
    for (let i = 0; i < dias.length; i += 7) semanas.push(dias.slice(i, i + 7));
    corpoCal.dataset.visao = 'mes';

    corpoCal.innerHTML = `
      <div class="mes" style="--semanas:${semanas.length}">
        <div class="mes__cab" aria-hidden="true">${DIAS_CURTOS.map((d) => `<span>${d}</span>`).join('')}</div>
        <div class="mes__semanas">
          ${semanas.map((semana) => `
            <div class="semana">
              <div class="semana__fundo">
                ${semana.map((d) => `
                  <div class="dia-cel${d.getMonth() !== estado.foco.getMonth() ? ' is-fora' : ''}${mesmoDia(d, hojeD) ? ' is-hoje' : ''}" data-dia="${isoDia(d)}">
                    <button class="dia-cel__num" type="button" data-ir-dia="${isoDia(d)}"
                      aria-label="Ver o dia ${escapar(rotuloDia(d))}"${mesmoDia(d, hojeD) ? ' aria-current="date"' : ''}>${d.getDate() === 1 ? `${d.getDate()} ${MESES_CURTOS[d.getMonth()]}` : d.getDate()}</button>
                  </div>`).join('')}
              </div>
              <div class="semana__itens"></div>
            </div>`).join('')}
        </div>
      </div>`;

    // quantas linhas de evento cabem numa semana (depende da altura da tela)
    const alturaSemana = corpoCal.querySelector('.semana')?.clientHeight || 120;
    const cabem = Math.max(1, Math.floor((alturaSemana - 34) / 24));
    corpoCal.querySelectorAll('.semana__itens').forEach((caixa, i) => {
      caixa.innerHTML = itensDaSemana(semanas[i], cabem);
    });
  }

  function itensDaSemana(semana, cabem) {
    const de = semana[0], fim = somarDias(semana[6], 1);
    const doPeriodo = estado.eventos.filter((ev) => ev.ini < fim && ev.ter > de);
    const faixas = faixasDe(doPeriodo.filter(ehFaixa), semana);
    // ocupação: linha -> colunas ocupadas
    const ocupado = [];
    const ocupar = (l, c0, c1) => { ocupado[l] ??= new Set(); for (let c = c0; c < c1; c++) ocupado[l].add(c); };
    faixas.forEach((f) => ocupar(f.linha, f.c0, f.c1));

    const pontuais = [];
    semana.forEach((dia, c) => {
      doPeriodo
        .filter((ev) => !ehFaixa(ev) && mesmoDia(ev.ini, dia))
        .sort((x, y) => x.ini - y.ini)
        .forEach((ev) => {
          let l = 0;
          while (ocupado[l]?.has(c)) l += 1;
          ocupar(l, c, c + 1);
          pontuais.push({ ev, c, linha: l });
        });
    });

    // por dia: quantos itens há e quantos cabem
    const total = Array(7).fill(0);
    faixas.forEach((f) => { for (let c = f.c0; c < f.c1; c++) total[c] += 1; });
    pontuais.forEach((p) => { total[p.c] += 1; });
    const transborda = total.map((t) => t > cabem);
    const limite = (c) => (transborda[c] ? cabem - 1 : cabem);   // linhas visíveis no dia c
    const visiveis = Array(7).fill(0);

    const partes = [];
    for (const f of faixas) {
      let cabe = true;
      for (let c = f.c0; c < f.c1; c++) if (f.linha >= limite(c)) cabe = false;
      if (!cabe) continue;
      for (let c = f.c0; c < f.c1; c++) visiveis[c] += 1;
      partes.push(faixaHtml(f, f.linha + 2));
    }
    for (const p of pontuais) {
      if (p.linha >= limite(p.c)) continue;
      visiveis[p.c] += 1;
      const { ev } = p;
      partes.push(`
        <div class="item${passou(ev) ? ' is-passado' : ''}" role="button" tabindex="0" data-ev="${ev.id}" data-cor="${ev.cor}"
          style="--de:${p.c + 1};--linha:${p.linha + 2}" aria-label="${escapar(rotuloAcessivel(ev))}">
          <span class="item__ponto" aria-hidden="true"></span>
          <span class="item__hora">${hhmm(ev.ini)}</span>
          <span class="item__titulo">${marcaGoogle(ev)}${escapar(ev.titulo)}</span>
        </div>`);
    }
    semana.forEach((dia, c) => {
      if (!transborda[c]) return;
      const resto = total[c] - visiveis[c];
      partes.push(`<button class="mais" type="button" data-ir-dia="${isoDia(dia)}" style="--de:${c + 1};--linha:${cabem + 1}"
        aria-label="Mais ${resto} no dia ${escapar(rotuloDia(dia))}">+${resto} mais</button>`);
    });
    return partes.join('');
  }

  /* ------------------------------------------------ detalhe do evento */
  function marcarAberto() {
    corpoCal.querySelectorAll('.is-aberto').forEach((el) => el.classList.remove('is-aberto'));
    if (estado.aberto != null) {
      corpoCal.querySelectorAll(`[data-ev="${estado.aberto}"]`).forEach((el) => el.classList.add('is-aberto'));
    }
  }

  function textoQuando(ev) {
    if (ev.dia_inteiro) {
      const ultimo = somarDias(ev.ter, -1);
      if (mesmoDia(ev.ini, ultimo)) return `${rotuloDia(ev.ini)} · Dia inteiro`;
      return `${rotuloCurto(ev.ini)} – ${rotuloCurto(ultimo)} · Dia inteiro`;
    }
    if (ev.sem_fim) return `${rotuloDia(ev.ini)} · ${hhmm(ev.ini)}`;
    if (!mesmoDia(ev.ini, somarMin(ev.ter, -1))) return `${rotuloCurto(ev.ini)}, ${hhmm(ev.ini)} – ${rotuloCurto(ev.ter)}, ${hhmm(ev.ter)}`;
    return `${rotuloDia(ev.ini)} · ${hhmm(ev.ini)} – ${hhmm(ev.ter)}`;
  }

  let ancoraDoDetalhe = null;
  function abrirDetalhe(id, ancora) {
    const ev = estado.conhecidos.get(id);
    if (!ev) return;
    estado.aberto = id;
    ancoraDoDetalhe = ancora;
    let origem = ev.origem === 'chat'
      ? `<div class="detalhe__linha"><span data-icon="message"></span><span>Marcado pelo assessor${ev.pedido ? `<q class="detalhe__pedido">${escapar(ev.pedido)}</q>` : ''}</span></div>`
      : `<div class="detalhe__linha"><span data-icon="calendar"></span><span>Criado na agenda</span></div>`;
    if (doGoogle(ev)) {
      const link = /^https:\/\//.test(ev.link || '')
        ? ` · <a class="detalhe__link" href="${escapar(ev.link)}" target="_blank" rel="noopener">Abrir no Google</a>` : '';
      origem = `<div class="detalhe__linha"><span data-icon="calendar"></span><span>Do Google Agenda${link}${ev.recorrente ? '<span class="detalhe__pedido">Repete: o que mudar aqui vale só para este dia.</span>' : ''}</span></div>`;
      if (!ev.editavel) {
        const motivo = ev.convidados
          ? 'Tem convidados: mude pelo Google Agenda, que avisa todo mundo.'
          : 'Não foi você que criou: só dá para mudar pelo Google Agenda.';
        origem += `<div class="detalhe__linha"><span data-icon="lock"></span><span>${motivo}</span></div>`;
      }
    } else if (ev.google_id && estado.google.conectado) {
      origem += '<div class="detalhe__linha"><span data-icon="check-circle"></span><span>Também no Google Agenda</span></div>';
    }
    $('#detalhe-editar').hidden = soLeitura(ev);
    $('#detalhe-excluir').hidden = soLeitura(ev);
    $('#detalhe-corpo').innerHTML = `
      <div class="detalhe__topo" data-cor="${ev.cor}">
        <span class="detalhe__cor" aria-hidden="true"></span>
        <div>
          <h2 class="detalhe__titulo" id="detalhe-titulo">${escapar(ev.titulo)}</h2>
          <p class="detalhe__quando">${escapar(textoQuando(ev))}</p>
        </div>
      </div>
      ${ev.local ? `<div class="detalhe__linha"><span data-icon="map-pin"></span><span>${escapar(ev.local)}</span></div>` : ''}
      ${ev.notas ? `<div class="detalhe__linha"><span data-icon="text-lines"></span><span class="detalhe__notas">${escapar(ev.notas)}</span></div>` : ''}
      ${origem}`;
    pintarIcones(detalhe);
    detalhe.hidden = false;
    posicionarDetalhe(ancora);
    marcarAberto();
    detalhe.setAttribute('tabindex', '-1');
    detalhe.focus({ preventScroll: true });
  }

  function posicionarDetalhe(ancora) {
    if (window.matchMedia('(max-width: 720px)').matches) { detalhe.style.left = ''; detalhe.style.top = ''; return; }
    const r = ancora.getBoundingClientRect();
    const w = detalhe.offsetWidth, h = detalhe.offsetHeight;
    const margem = 12;
    let left = r.right + 10;
    if (left + w > window.innerWidth - margem) left = r.left - w - 10;
    if (left < margem) left = Math.min(Math.max(margem, r.left + r.width / 2 - w / 2), window.innerWidth - w - margem);
    let top = r.top;
    if (left === r.right + 10 || left === r.left - w - 10) top = r.top;
    else top = r.bottom + 8 + h > window.innerHeight - margem ? r.top - h - 8 : r.bottom + 8;
    top = Math.min(Math.max(margem, top), window.innerHeight - h - margem);
    detalhe.style.left = `${left}px`;
    detalhe.style.top = `${top}px`;
  }

  function fecharDetalhe({ devolverFoco = false } = {}) {
    if (detalhe.hidden) return;
    detalhe.hidden = true;
    estado.aberto = null;
    marcarAberto();
    if (devolverFoco && ancoraDoDetalhe?.isConnected) ancoraDoDetalhe.focus({ preventScroll: true });
    ancoraDoDetalhe = null;
  }

  /* ------------------------------------------------ gravar */
  function aplicarLocal(evento) {
    const pronto = preparar(evento);
    const i = estado.eventos.findIndex((ev) => ev.id === pronto.id);
    if (i >= 0) estado.eventos[i] = pronto; else estado.eventos.push(pronto);
    return pronto;
  }

  async function salvarMudanca(ev, mudancas, { desfazerPara = null } = {}) {
    const antes = { ...ev };
    // otimista: a tela já mostra o lugar novo enquanto a API confirma
    Object.assign(ev, {
      ini: mudancas.inicio ? lerData(mudancas.inicio) : ev.ini,
      ter: mudancas.fim ? lerData(mudancas.fim) : (mudancas.inicio ? somarMin(lerData(mudancas.inicio), minutosEntre(ev.ini, ev.ter)) : ev.ter),
    });
    if (mudancas.fim) ev.sem_fim = false;
    desenhar();
    try {
      const novo = await chamar(caminhoDe(ev), { metodo: 'PATCH', corpo: mudancas });
      const pronto = aplicarLocal(novo);
      desenhar();
      carregarProximos();
      toast({
        titulo: 'Evento atualizado',
        texto: `${pronto.titulo} · ${textoQuando(pronto)}`,
        tipo: 'ok',
        acao: desfazerPara ? { rotulo: 'Desfazer', aoClicar: () => salvarMudanca(pronto, desfazerPara) } : null,
      });
    } catch (erro) {
      Object.assign(ev, antes);
      desenhar();
      toast({ titulo: 'Não consegui mudar o evento', texto: mensagem(erro), tipo: 'erro' });
      if (erro.status === 404) carregar({ silencioso: true });
    }
  }

  async function excluir(ev) {
    fecharDetalhe();
    if (modal.open) fecharModal();
    estado.eventos = estado.eventos.filter((e) => e.id !== ev.id);
    desenhar();
    try {
      await chamar(caminhoDe(ev), { metodo: 'DELETE' });
      carregarProximos();
      toast({
        titulo: doGoogle(ev) ? 'Excluído do Google Agenda' : 'Evento excluído',
        texto: ev.titulo,
        tipo: 'ok',
        duracao: 8000,
        acao: { rotulo: 'Desfazer', aoClicar: () => restaurar(ev) },
      });
    } catch (erro) {
      toast({ titulo: 'Não consegui excluir o evento', texto: mensagem(erro), tipo: 'erro' });
      carregar({ silencioso: true });
    }
  }

  async function restaurar(ev) {
    try {
      const volta = await chamar(`${caminhoDe(ev)}/restaurar`, { metodo: 'POST' });
      aplicarLocal(volta);
      desenhar();
      carregarProximos();
      toast({ titulo: 'Evento restaurado', texto: volta.titulo, tipo: 'ok' });
    } catch (erro) {
      toast({ titulo: 'Não consegui restaurar o evento', texto: mensagem(erro), tipo: 'erro' });
    }
  }

  /* ------------------------------------------------ janela de criar e editar */
  const campo = (nome) => form.elements[nome];
  const botaoExcluir = $('#modal-excluir');
  let editando = null;
  let inicioAnterior = null;   // para o fim acompanhar quando o início muda
  let fantasma = null;         // a seleção na grade enquanto a janela está aberta

  function abrirModal({ ev = null, ini = null, ter = null, diaInteiro = false } = {}) {
    fecharDetalhe();
    editando = ev;
    form.reset();
    esconderErros();
    $('#modal-titulo').textContent = ev ? 'Editar evento' : 'Novo evento';
    $('#modal-salvar-texto').textContent = ev ? 'Salvar' : 'Criar evento';
    botaoExcluir.hidden = !ev;

    const inteiro = ev ? ev.dia_inteiro : diaInteiro;
    const a = ev ? ev.ini : ini;
    const b = ev ? ev.ter : ter;
    campo('titulo').value = ev?.titulo || '';
    campo('dia_inteiro').checked = inteiro;
    campo('inicio_dia').value = isoDia(a);
    if (inteiro) {
      campo('fim_dia').value = isoDia(ehMeiaNoite(b) ? somarDias(b, -1) : b);
      const base = mesmoDia(a, hoje()) ? proximaHoraCheia() : somarMin(inicioDoDia(a), 9 * 60);
      campo('inicio_hora').value = hhmm(base);
      campo('fim_hora').value = hhmm(somarMin(base, 60));
    } else {
      campo('inicio_hora').value = hhmm(a);
      campo('fim_dia').value = isoDia(b);
      campo('fim_hora').value = hhmm(b);
    }
    campo('local').value = ev?.local || '';
    campo('notas').value = ev?.notas || '';
    const cor = form.querySelector(`input[name="cor"][value="${ev?.cor || 'azul'}"]`);
    if (cor) cor.checked = true;
    inicioAnterior = lerInicio();
    aplicarDiaInteiro();
    modal.showModal();
    campo('titulo').focus();
  }

  function fecharModal() {
    if (!modal.open || modal.classList.contains('is-fechando')) return;
    if (reduzirMovimento()) { modal.close(); return; }
    modal.classList.add('is-fechando');
    setTimeout(() => {
      modal.classList.remove('is-fechando');
      modal.close();
    }, 170);
  }
  modal.addEventListener('close', () => {
    fantasma?.remove();
    fantasma = null;
    editando = null;
  });
  modal.addEventListener('cancel', (evento) => { evento.preventDefault(); fecharModal(); });
  modal.addEventListener('click', (evento) => {
    if (evento.target === modal || evento.target.closest('[data-fechar-modal]')) fecharModal();
  });

  function lerInicio() {
    const dia = campo('inicio_dia').value;
    if (!dataValida(dia)) return null;
    if (campo('dia_inteiro').checked) return lerData(dia);
    const hora = campo('inicio_hora').value || '00:00';
    return lerData(`${dia}T${hora}`);
  }
  function lerFim() {
    const dia = campo('fim_dia').value || campo('inicio_dia').value;
    if (!dataValida(dia)) return null;
    if (campo('dia_inteiro').checked) return somarDias(lerData(dia), 1);   // exclusivo
    const hora = campo('fim_hora').value;
    if (!hora) return null;
    return lerData(`${dia}T${hora}`);
  }

  function aplicarDiaInteiro() {
    modal.classList.toggle('is-dia-inteiro', campo('dia_inteiro').checked);
    atualizarDuracao();
  }

  function atualizarDuracao() {
    const ini = lerInicio(), fim = lerFim();
    const dica = $('#quando-duracao');
    if (!ini || !fim || fim <= ini) { dica.textContent = ''; return; }
    if (campo('dia_inteiro').checked) {
      const dias = diasEntre(ini, fim);
      dica.textContent = dias === 1 ? 'Um dia' : `${dias} dias`;
    } else {
      dica.textContent = `Duração: ${duracaoTexto(minutosEntre(ini, fim))}`;
    }
  }

  // Mudou o início: o fim anda junto, mantendo a duração (como no Google Agenda).
  function inicioMudou() {
    const novo = lerInicio();
    const fim = lerFim();
    if (novo && inicioAnterior && fim) {
      const delta = minutosEntre(inicioAnterior, novo);
      const novoFim = somarMin(fim, delta);
      if (campo('dia_inteiro').checked) campo('fim_dia').value = isoDia(somarDias(novoFim, -1));
      else { campo('fim_dia').value = isoDia(novoFim); campo('fim_hora').value = hhmm(novoFim); }
    }
    inicioAnterior = novo;
    esconderErros();
    atualizarDuracao();
  }
  campo('inicio_dia').addEventListener('change', inicioMudou);
  campo('inicio_hora').addEventListener('change', inicioMudou);
  campo('fim_dia').addEventListener('change', () => { esconderErros(); atualizarDuracao(); });
  campo('fim_hora').addEventListener('change', () => { esconderErros(); atualizarDuracao(); });
  campo('dia_inteiro').addEventListener('change', () => { inicioAnterior = lerInicio(); aplicarDiaInteiro(); });
  campo('titulo').addEventListener('input', () => esconderErro('titulo'));

  function mostrarErro(qual, texto, foco) {
    const erro = $(`#erro-${qual}`);
    erro.innerHTML = `${icon('alert-circle')}<span>${escapar(texto)}</span>`;
    erro.hidden = false;
    foco?.setAttribute('aria-invalid', 'true');
    foco?.focus();
  }
  function esconderErro(qual) {
    $(`#erro-${qual}`).hidden = true;
    form.querySelectorAll(qual === 'titulo' ? '#campo-titulo' : '.quando .input').forEach((el) => el.removeAttribute('aria-invalid'));
  }
  function esconderErros() { esconderErro('titulo'); esconderErro('quando'); }

  form.addEventListener('submit', async (evento) => {
    evento.preventDefault();
    const titulo = campo('titulo').value.trim();
    if (!titulo) { mostrarErro('titulo', 'Dê um nome ao evento.', campo('titulo')); return; }
    const inteiro = campo('dia_inteiro').checked;
    const ini = lerInicio();
    if (!ini) { mostrarErro('quando', 'Escolha o dia do início.', campo('inicio_dia')); return; }
    if (!inteiro && !campo('inicio_hora').value) { mostrarErro('quando', 'Escolha a hora do início.', campo('inicio_hora')); return; }
    let fim = lerFim();
    if (!inteiro && !fim) fim = somarMin(ini, 60);
    if (!fim || fim <= ini) {
      mostrarErro('quando', inteiro ? 'O último dia não pode vir antes do primeiro.' : 'O fim precisa ser depois do início.',
        inteiro ? campo('fim_dia') : campo('fim_hora'));
      return;
    }

    const corpo = {
      titulo,
      inicio: isoHora(ini),
      fim: isoHora(fim),
      dia_inteiro: inteiro,
      local: campo('local').value.trim() || null,
      notas: campo('notas').value.trim() || null,
      cor: form.querySelector('input[name="cor"]:checked')?.value || 'azul',
    };
    const botao = $('#modal-salvar');
    botao.disabled = true;
    botao.classList.add('is-loading');
    const eraEdicao = editando;
    try {
      const salvo = eraEdicao
        ? await chamar(caminhoDe(eraEdicao), { metodo: 'PATCH', corpo })
        : await chamar('/agenda/eventos', { metodo: 'POST', corpo });
      const pronto = aplicarLocal(salvo);
      fecharModal();
      const { de, ate } = periodo();
      if (pronto.ter <= de || pronto.ini >= somarDias(ate, 1)) irPara(pronto.ini);
      else desenhar();
      carregarProximos();
      toast({ titulo: eraEdicao ? 'Evento atualizado' : 'Evento criado', texto: `${pronto.titulo} · ${textoQuando(pronto)}`, tipo: 'ok' });
    } catch (erro) {
      toast({ titulo: 'Não consegui salvar o evento', texto: mensagem(erro), tipo: 'erro' });
    } finally {
      botao.disabled = false;
      botao.classList.remove('is-loading');
    }
  });

  botaoExcluir.addEventListener('click', () => { if (editando) excluir(editando); });

  function proximaHoraCheia() {
    const a = agora();
    return new Date(a.getFullYear(), a.getMonth(), a.getDate(), a.getHours() + 1, 0);
  }

  function novoEvento(dia = estado.foco) {
    const ini = mesmoDia(dia, hoje()) ? proximaHoraCheia() : somarMin(inicioDoDia(dia), 9 * 60);
    abrirModal({ ini, ter: somarMin(ini, 60) });
  }

  /* ------------------------------------------------ arrastar */
  // Uma interação por vez: mover/esticar um evento na grade, mover um
  // evento entre dias (faixas e mês) ou selecionar um horário novo.
  let interacao = null;
  let suprimirClique = false;

  const snap = (min) => Math.round(min / PASSO) * PASSO;
  const capturar = (el, id) => { try { el.setPointerCapture(id); } catch { /* ponteiro já solto */ } };

  function colunasDaGrade() {
    return [...corpoCal.querySelectorAll('.grade__dia')].map((el) => ({ el, r: el.getBoundingClientRect(), dia: lerData(el.dataset.dia) }));
  }
  function colunaEm(x, colunas) {
    let melhor = colunas[0];
    for (const c of colunas) {
      if (x >= c.r.left) melhor = c;
    }
    return melhor;
  }
  // minutos desde a meia-noite sob o ponteiro, numa coluna da grade
  function minutoEm(y, coluna) {
    const r = coluna.el.getBoundingClientRect();
    return Math.min(1440, Math.max(0, ((y - r.top) / horaPx()) * 60));
  }
  // Pela posição, e não pelo elemento sob o ponteiro: no mês os eventos
  // ficam por cima das células (e o arrastado, por cima de tudo).
  function diaSobPonteiro(x, y) {
    if (estado.visao === 'mes') {
      const semanas = [...corpoCal.querySelectorAll('.semana')];
      if (!semanas.length) return null;
      const semana = semanas.find((el) => y < el.getBoundingClientRect().bottom) || semanas[semanas.length - 1];
      const celulas = [...semana.querySelectorAll('.dia-cel')];
      const cel = celulas.find((el) => x < el.getBoundingClientRect().right) || celulas[celulas.length - 1];
      return lerData(cel.dataset.dia);
    }
    const colunas = colunasDaGrade();
    return colunas.length ? colunaEm(x, colunas).dia : null;
  }

  function rolarSePerto(y) {
    const rolagem = corpoCal.querySelector('.grade__rolagem');
    if (!rolagem) return;
    const r = rolagem.getBoundingClientRect();
    if (y < r.top + 36) rolagem.scrollTop -= 14;
    else if (y > r.bottom - 36) rolagem.scrollTop += 14;
  }

  corpoCal.addEventListener('pointerdown', (evento) => {
    if (evento.button !== 0 || evento.pointerType === 'touch' || interacao) return;
    if (evento.target.closest('button')) return;
    const alvoEv = evento.target.closest('[data-ev]');
    const coluna = evento.target.closest('.grade__dia');

    if (alvoEv) {
      const ev = estado.conhecidos.get(idDe(alvoEv.dataset.ev));
      if (!ev || soLeitura(ev)) return;   // só leitura: o clique abre o detalhe
      const naGrade = alvoEv.classList.contains('ev');
      if (naGrade) {
        const colunas = colunasDaGrade();
        const col = colunaEm(evento.clientX, colunas);
        const momento = somarMin(col.dia, minutoEm(evento.clientY, col));
        interacao = {
          tipo: evento.target.closest('[data-alca]') ? 'esticar' : 'mover',
          ev, el: alvoEv, x0: evento.clientX, y0: evento.clientY, iniciou: false,
          pega: minutosEntre(ev.ini, momento),   // onde o evento foi "pego", em minutos depois do início
          duracao: minutosEntre(ev.ini, ev.ter),
        };
      } else {
        interacao = {
          tipo: 'trocar-dia', ev, el: alvoEv, x0: evento.clientX, y0: evento.clientY, iniciou: false,
          diaPego: diaSobPonteiro(evento.clientX, evento.clientY),
        };
      }
      capturar(alvoEv, evento.pointerId);
      return;
    }

    if (coluna) {
      // com o detalhe aberto, o primeiro clique no vazio só fecha o detalhe
      if (!detalhe.hidden) { fecharDetalhe(); suprimirClique = true; return; }
      const colunas = colunasDaGrade();
      const col = colunas.find((c) => c.el === coluna);
      const a = Math.floor(minutoEm(evento.clientY, col) / PASSO) * PASSO;
      interacao = { tipo: 'selecionar', col, a, b: a + PASSO, x0: evento.clientX, y0: evento.clientY, iniciou: false };
      capturar(coluna, evento.pointerId);
      evento.preventDefault();
    }
  });

  // move/solta no window: o evento arrastado pode sair do calendário (e, ao
  // trocar de coluna, ele muda de lugar no DOM e perde a captura do ponteiro)
  window.addEventListener('pointermove', (evento) => {
    if (!interacao) return;
    const i = interacao;
    if (!i.iniciou) {
      if (Math.hypot(evento.clientX - i.x0, evento.clientY - i.y0) < 5) return;
      i.iniciou = true;
      fecharDetalhe();
      if (i.tipo === 'selecionar') {
        fantasma?.remove();
        fantasma = document.createElement('div');
        fantasma.className = 'ev ev--fantasma';
        fantasma.innerHTML = '<span class="ev__titulo">(Sem título)</span><span class="ev__hora num"></span>';
        i.col.el.appendChild(fantasma);
      } else {
        i.el.classList.add('is-arrastando');
        document.body.classList.add(i.tipo === 'esticar' ? 'esticando-ev' : 'arrastando-ev');
      }
    }
    if (i.tipo !== 'trocar-dia') rolarSePerto(evento.clientY);

    if (i.tipo === 'selecionar') {
      const m = minutoEm(evento.clientY, i.col);
      const atual = Math.floor(m / PASSO) * PASSO;
      i.inicioSel = Math.min(i.a, atual);
      i.fimSel = Math.max(i.a + PASSO, atual + PASSO);
      desenharSelecao(fantasma, i.col.dia, i.inicioSel, i.fimSel);
    } else if (i.tipo === 'mover') {
      const colunas = colunasDaGrade();
      const col = colunaEm(evento.clientX, colunas);
      const inicioMin = snap(minutoEm(evento.clientY, col) - i.pega);
      const ini = somarMin(col.dia, Math.max(-i.duracao + PASSO, Math.min(1440 - PASSO, inicioMin)));
      i.novoIni = ini;
      if (i.el.parentElement !== col.el) col.el.appendChild(i.el);
      const px = horaPx();
      const a = minutosEntre(col.dia, ini);
      i.el.style.setProperty('--top', `${(a / 60) * px}px`);
      i.el.style.setProperty('--x', '0');
      i.el.style.setProperty('--w', '1');
      const hora = i.el.querySelector('.ev__hora');
      if (hora) hora.textContent = `${hhmm(ini)} – ${hhmm(somarMin(ini, i.duracao))}`;
    } else if (i.tipo === 'esticar') {
      const colunas = colunasDaGrade();
      const col = colunas.find((c) => c.el === i.el.parentElement) || colunaEm(evento.clientX, colunas);
      const fimMin = snap(minutoEm(evento.clientY, col));
      let ter = somarMin(col.dia, fimMin);
      if (minutosEntre(i.ev.ini, ter) < PASSO) ter = somarMin(i.ev.ini, PASSO);
      i.novoFim = ter;
      const px = horaPx();
      const topo = parseFloat(i.el.style.getPropertyValue('--top')) || 0;
      i.el.style.setProperty('--alt', `${Math.max(20, ((minutosEntre(col.dia, ter) / 60) * px) - topo)}px`);
      const hora = i.el.querySelector('.ev__hora');
      if (hora) hora.textContent = `${hhmm(i.ev.ini)} – ${hhmm(ter)}`;
    } else if (i.tipo === 'trocar-dia') {
      const dia = diaSobPonteiro(evento.clientX, evento.clientY);
      if (!dia || !i.diaPego) return;
      i.delta = diasEntre(i.diaPego, dia);
      marcarAlvo(i.ev, i.delta);
    }
  });

  function desenharSelecao(el, dia, a, b) {
    const px = horaPx();
    el.style.setProperty('--top', `${(a / 60) * px}px`);
    el.style.setProperty('--alt', `${Math.max(20, ((b - a) / 60) * px)}px`);
    el.style.setProperty('--x', '0');
    el.style.setProperty('--w', '1');
    el.classList.toggle('ev--curto', ((b - a) / 60) * px < 40);
    el.querySelector('.ev__hora').textContent = `${hhmm(somarMin(dia, a))} – ${hhmm(somarMin(dia, b))}`;
  }

  // Enquanto um evento troca de dia, os dias de destino ficam marcados.
  function marcarAlvo(ev, delta) {
    corpoCal.querySelectorAll('.is-alvo').forEach((el) => el.classList.remove('is-alvo'));
    if (delta == null) return;
    const ini = inicioDoDia(somarDias(ev.ini, delta));
    const ultimo = somarDias(ehMeiaNoite(ev.ter) ? somarDias(ev.ter, -1) : ev.ter, delta);
    for (let d = ini; d <= ultimo; d = somarDias(d, 1)) {
      corpoCal.querySelectorAll(`[data-dia="${isoDia(d)}"]`).forEach((el) => el.classList.add('is-alvo'));
    }
  }

  function terminarInteracao(evento, cancelada = false) {
    const i = interacao;
    if (!i) return;
    interacao = null;
    document.body.classList.remove('arrastando-ev', 'esticando-ev');
    corpoCal.querySelectorAll('.is-alvo').forEach((el) => el.classList.remove('is-alvo'));

    if (!i.iniciou) {
      if (i.tipo === 'selecionar' && !cancelada) {
        // clique simples num horário vazio: uma hora a partir da meia hora clicada
        const a = Math.floor(i.a / 30) * 30;
        criarComSelecao(i.col, a, a + 60);
        suprimirClique = true;
      }
      return;   // clique num evento: o "click" abre o detalhe
    }
    suprimirClique = true;
    if (cancelada) { desenhar(); fantasma?.remove(); fantasma = null; return; }

    if (i.tipo === 'selecionar') {
      criarComSelecao(i.col, i.inicioSel ?? i.a, i.fimSel ?? i.b);
    } else if (i.tipo === 'mover') {
      i.el.classList.remove('is-arrastando');
      if (!i.novoIni || i.novoIni.getTime() === i.ev.ini.getTime()) { desenhar(); return; }
      const mudancas = i.ev.sem_fim
        ? { inicio: isoHora(i.novoIni) }
        : { inicio: isoHora(i.novoIni), fim: isoHora(somarMin(i.novoIni, i.duracao)) };
      const volta = i.ev.sem_fim ? { inicio: isoHora(i.ev.ini) } : { inicio: isoHora(i.ev.ini), fim: isoHora(i.ev.ter) };
      salvarMudanca(i.ev, mudancas, { desfazerPara: volta });
    } else if (i.tipo === 'esticar') {
      i.el.classList.remove('is-arrastando');
      if (!i.novoFim || (!i.ev.sem_fim && i.novoFim.getTime() === i.ev.ter.getTime())) { desenhar(); return; }
      salvarMudanca(i.ev, { fim: isoHora(i.novoFim) }, { desfazerPara: i.ev.sem_fim ? null : { fim: isoHora(i.ev.ter) } });
    } else if (i.tipo === 'trocar-dia') {
      i.el.classList.remove('is-arrastando');
      if (!i.delta) { desenhar(); return; }
      const ini = somarDias(i.ev.ini, i.delta), ter = somarDias(i.ev.ter, i.delta);
      const mudancas = i.ev.sem_fim ? { inicio: isoHora(ini) } : { inicio: isoHora(ini), fim: isoHora(ter) };
      const volta = i.ev.sem_fim ? { inicio: isoHora(i.ev.ini) } : { inicio: isoHora(i.ev.ini), fim: isoHora(i.ev.ter) };
      salvarMudanca(i.ev, mudancas, { desfazerPara: volta });
    }
  }
  window.addEventListener('pointerup', (evento) => terminarInteracao(evento));
  window.addEventListener('pointercancel', (evento) => terminarInteracao(evento, true));
  document.addEventListener('keydown', (evento) => {
    if (evento.key === 'Escape' && interacao?.iniciou) { evento.preventDefault(); terminarInteracao(evento, true); }
  });

  function criarComSelecao(col, a, b) {
    if (!fantasma) {
      fantasma = document.createElement('div');
      fantasma.className = 'ev ev--fantasma';
      fantasma.innerHTML = '<span class="ev__titulo">(Sem título)</span><span class="ev__hora num"></span>';
      col.el.appendChild(fantasma);
    }
    const fim = Math.min(1440, b);
    desenharSelecao(fantasma, col.dia, a, fim);
    abrirModal({ ini: somarMin(col.dia, a), ter: somarMin(col.dia, fim) });
  }

  /* ------------------------------------------------ cliques */
  corpoCal.addEventListener('click', (evento) => {
    if (suprimirClique) { suprimirClique = false; return; }
    const irDia = evento.target.closest('[data-ir-dia]');
    if (irDia) { irPara(lerData(irDia.dataset.irDia), 'dia'); return; }

    const alvoEv = evento.target.closest('[data-ev]');
    if (alvoEv) {
      const id = idDe(alvoEv.dataset.ev);
      if (estado.aberto === id && !detalhe.hidden) fecharDetalhe();
      else abrirDetalhe(id, alvoEv);
      return;
    }
    if (!detalhe.hidden) { fecharDetalhe(); return; }

    // toque (no mouse, o pointerdown/pointerup já cuidou disso)
    const coluna = evento.target.closest('.grade__dia');
    if (coluna && evento.pointerType === 'touch') {
      const col = colunasDaGrade().find((c) => c.el === coluna);
      const a = Math.floor(minutoEm(evento.clientY, col) / 30) * 30;
      criarComSelecao(col, a, a + 60);
      return;
    }
    // faixa de dia inteiro vazia (semana/dia): evento de dia inteiro naquele dia
    if (evento.target.closest('[data-faixas]')) {
      const dia = diaSobPonteiro(evento.clientX, evento.clientY);
      if (dia) abrirModal({ ini: dia, ter: somarDias(dia, 1), diaInteiro: true });
      return;
    }
    // espaço vazio de um dia no mês
    if (estado.visao === 'mes' && evento.target.closest('.semana')) {
      const dia = diaSobPonteiro(evento.clientX, evento.clientY);
      if (dia) novoEvento(dia);
    }
  });

  corpoCal.addEventListener('keydown', (evento) => {
    const alvoEv = evento.target.closest('[data-ev]');
    if (!alvoEv || (evento.key !== 'Enter' && evento.key !== ' ')) return;
    evento.preventDefault();
    abrirDetalhe(idDe(alvoEv.dataset.ev), alvoEv);
  });

  $('#detalhe-fechar').addEventListener('click', () => fecharDetalhe({ devolverFoco: true }));
  $('#detalhe-editar').addEventListener('click', () => {
    const ev = estado.conhecidos.get(estado.aberto);
    if (ev) abrirModal({ ev });
  });
  $('#detalhe-excluir').addEventListener('click', () => {
    const ev = estado.conhecidos.get(estado.aberto);
    if (ev) excluir(ev);
  });
  detalhe.addEventListener('keydown', (evento) => {
    if (evento.key === 'Escape') { evento.stopPropagation(); fecharDetalhe({ devolverFoco: true }); }
  });
  // clicar fora fecha o detalhe (clicar em outro evento troca, pelo click acima)
  document.addEventListener('pointerdown', (evento) => {
    if (detalhe.hidden || detalhe.contains(evento.target)) return;
    if (evento.target.closest('[data-ev], [data-proximo], .toast, .modal')) return;
    if (corpoCal.contains(evento.target)) return;   // o click do calendário decide
    fecharDetalhe();
  });

  // lateral
  $('#mini-grade').addEventListener('click', (evento) => {
    const botao = evento.target.closest('[data-mini]');
    if (botao) irPara(lerData(botao.dataset.mini));
  });
  $('#mini-anterior').addEventListener('click', () => {
    estado.miniMes = new Date(estado.miniMes.getFullYear(), estado.miniMes.getMonth() - 1, 1);
    desenharMini();
  });
  $('#mini-seguinte').addEventListener('click', () => {
    estado.miniMes = new Date(estado.miniMes.getFullYear(), estado.miniMes.getMonth() + 1, 1);
    desenharMini();
  });
  $('#proximos-lista').addEventListener('click', (evento) => {
    if (evento.target.closest('[data-novo]')) { novoEvento(hoje()); return; }
    const item = evento.target.closest('[data-proximo]');
    if (!item) return;
    const ev = estado.conhecidos.get(idDe(item.dataset.proximo));
    if (!ev) return;
    const { de, ate } = periodo();
    if (ev.ini < de || ev.ini >= somarDias(ate, 1)) irPara(ev.ini);
    // depois de desenhar, o detalhe abre ao lado do evento (ou do item da lista)
    requestAnimationFrame(() => {
      const naTela = corpoCal.querySelector(`[data-ev="${ev.id}"]`);
      naTela?.scrollIntoView({ block: 'nearest', behavior: reduzirMovimento() ? 'auto' : 'smooth' });
      abrirDetalhe(ev.id, naTela || item);
    });
  });

  // barra
  $('#ir-hoje').addEventListener('click', () => irPara(hoje()));
  $('#anterior').addEventListener('click', () => mover(-1));
  $('#seguinte').addEventListener('click', () => mover(1));
  document.querySelectorAll('.visoes [data-visao]').forEach((botao) => {
    botao.addEventListener('click', () => { if (botao.dataset.visao !== estado.visao) irPara(estado.foco, botao.dataset.visao); });
  });
  $('#cal-titulo').addEventListener('click', () => {
    const seletor = $('#cal-seletor');
    try { seletor.showPicker(); } catch { seletor.focus(); }
  });
  $('#cal-seletor').addEventListener('change', (evento) => {
    if (dataValida(evento.target.value)) irPara(lerData(evento.target.value));
  });
  $('#novo-evento').addEventListener('click', () => novoEvento());
  $('#pedir-assessor').addEventListener('click', () => {
    try { sessionStorage.setItem(CHAVE_PERGUNTA, 'Marca na minha agenda '); } catch { /* sem sessionStorage */ }
    window.location.href = 'index.html#nova';
  });

  // atalhos (como no Google Agenda)
  document.addEventListener('keydown', (evento) => {
    if (evento.defaultPrevented || evento.ctrlKey || evento.metaKey || evento.altKey) return;
    if (modal.open || janelaGoogle.open || interacao) return;
    if (evento.target.closest?.('input, textarea, select, [contenteditable="true"], .sidebar')) return;
    if (evento.key === 'Escape' && !detalhe.hidden) { fecharDetalhe({ devolverFoco: true }); return; }
    const acoes = {
      t: () => irPara(hoje()),
      d: () => irPara(estado.foco, 'dia'),
      w: () => irPara(estado.foco, 'semana'),
      m: () => irPara(estado.foco, 'mes'),
      j: () => mover(1), n: () => mover(1), arrowright: () => mover(1),
      k: () => mover(-1), p: () => mover(-1), arrowleft: () => mover(-1),
      c: () => novoEvento(),
    };
    const acao = acoes[evento.key.toLowerCase()];
    if (!acao) return;
    if (evento.key.startsWith('Arrow') && evento.target.closest?.('[data-ev], .mini__grade')) return;
    evento.preventDefault();
    acao();
  });

  // tamanho da janela: o mês recalcula quantos eventos cabem por dia
  let temporizadorTamanho = null;
  window.addEventListener('resize', () => {
    clearTimeout(temporizadorTamanho);
    temporizadorTamanho = setTimeout(() => {
      if (interacao) return;
      if (!detalhe.hidden) fecharDetalhe();
      desenhar();
    }, 150);
  });

  // a linha de "agora" anda a cada minuto; virou o dia, redesenha
  let diaDaTela = isoDia(hoje());
  setInterval(() => {
    if (interacao || modal.open) return;
    const diaAgora = isoDia(hoje());
    if (diaAgora !== diaDaTela) { diaDaTela = diaAgora; desenhar(); carregarProximos(); return; }
    posicionarAgora();
  }, 60000);

  // voltando para a aba (ex.: depois de marcar algo pelo chat), relê
  document.addEventListener('visibilitychange', () => {
    if (document.hidden || interacao || modal.open) return;
    carregar({ silencioso: true });
    carregarProximos();
  });

  /* ------------------------------------------------ Google Agenda */
  const janelaGoogle = $('#google-janela');
  let ultimoErroGoogle = null;

  // O ponto no botão do topo: verde conectado, amarelo pedindo atenção.
  function atualizarGoogle(info) {
    estado.google = info || { conectado: false };
    const situacao = !estado.google.conectado ? 'desligado'
      : (estado.google.erro || estado.google.situacao === 'reconectar') ? 'atencao' : 'ok';
    $('#google-ponto').dataset.situacao = situacao;
    $('#google-botao-texto').textContent = situacao === 'desligado' ? 'Conectar Google' : 'Google Agenda';
    $('#google-botao').title = estado.google.erro
      || (estado.google.conectado ? `Google Agenda conectado${estado.google.email ? ` (${estado.google.email})` : ''}` : 'Conectar o Google Agenda');
    // um aviso por problema novo, e não a cada leitura
    if (estado.google.erro && estado.google.erro !== ultimoErroGoogle) {
      toast({ titulo: 'Google Agenda', texto: estado.google.erro, tipo: 'erro' });
    }
    ultimoErroGoogle = estado.google.erro || null;
  }

  function quandoTexto(iso) {
    if (!iso) return 'ainda não';
    const d = lerData(iso.slice(0, 16));
    const dia = mesmoDia(d, hoje()) ? 'hoje' : rotuloCurto(d);
    return `${dia} às ${hhmm(d)}`;
  }

  function desenharGoogle(info) {
    const corpo = $('#google-corpo');
    const pe = $('#google-pe');
    const fechar = '<button class="btn btn--secondary btn--sm" type="button" data-fechar-google>Fechar</button>';
    const conectarBtn = (rotulo) => `<a class="btn btn--primary btn--sm" href="/google/conectar">${icon('calendar')}<span>${rotulo}</span></a>`;

    if (!info.conectado) {
      if (!info.credenciais) {
        corpo.innerHTML = `<p>Para conectar, o app precisa do cliente OAuth do Google: o arquivo <strong>gcp-oauth.keys.json</strong>
          na raiz do projeto (ou as variáveis GOOGLE_OAUTH_CLIENT_ID e GOOGLE_OAUTH_CLIENT_SECRET).</p>`;
        pe.innerHTML = `<span class="modal__espaco"></span>${fechar}`;
      } else if (!info.pode_conectar) {
        corpo.innerHTML = `<p>A conexão se faz pelo app rodando no seu computador: o login do Google só volta para lá.</p>
          <ol class="google__lista">
            <li>Abra <strong>http://127.0.0.1:8000</strong> na sua máquina.</li>
            <li>Na Agenda, clique em <strong>Conectar Google</strong> e faça o login.</li>
            <li>Pronto: a conexão fica guardada no banco e vale aqui também.</li>
          </ol>`;
        pe.innerHTML = `<span class="modal__espaco"></span>${fechar}`;
      } else {
        corpo.innerHTML = `<p>Conecte sua conta e os eventos vão e vêm:</p>
          <ul class="google__lista">
            <li>o que você marca aqui, ou pede ao assessor, vai para o Google Agenda;</li>
            <li>o que está no Google aparece aqui, com um <span class="fonte-google" aria-hidden="true">G</span> antes do título;</li>
            <li>o assessor vê os dois quando você pergunta o que tem no dia.</li>
          </ul>
          <p>O login é na página do Google. A permissão fica guardada no banco do app e vale também no Render.</p>`;
        pe.innerHTML = `<span class="modal__espaco"></span><button class="btn btn--secondary btn--sm" type="button" data-fechar-google>Agora não</button>${conectarBtn('Conectar conta Google')}`;
      }
      pintarIcones(janelaGoogle);
      return;
    }

    const reconectar = info.situacao === 'reconectar';
    const transporte = { mcp: 'MCP oficial do Google Calendar', rest: 'Google Calendar API' }[info.transporte]
      || 'MCP oficial do Google Calendar (ou a Calendar API, se o MCP não estiver ligado)';
    const pendentes = info.pendentes
      ? `${info.pendentes} ${info.pendentes === 1 ? 'mudança esperando' : 'mudanças esperando'} envio` : 'Tudo enviado';
    corpo.innerHTML = `
      <div class="google__conta">${icon(reconectar ? 'alert-triangle' : 'check-circle')}
        <span>${reconectar ? 'A permissão de' : 'Conectado como'} <strong>${escapar(info.email || 'sua conta Google')}</strong>${reconectar ? ' expirou' : ''}</span></div>
      ${reconectar ? `<div class="notice notice--danger">${icon('alert-circle')}<span>O Google retirou a permissão (ou ela venceu).
        Conecte de novo${info.pode_conectar ? '' : ' pelo app no seu computador'} para voltar a sincronizar.</span></div>` : ''}
      ${!info.credenciais ? `<div class="notice notice--danger">${icon('alert-circle')}<span><strong>Este servidor não tem as credenciais do cliente OAuth.</strong>
        Coloque GOOGLE_OAUTH_CLIENT_ID e GOOGLE_OAUTH_CLIENT_SECRET nas variáveis do Render, com os valores do mesmo JSON usado para conectar.</span></div>`
        : (estado.google.erro && !reconectar ? `<div class="notice notice--danger">${icon('alert-circle')}<span><strong>Ao ler o Google agora:</strong>
        ${escapar(estado.google.erro)}</span></div>` : '')}
      ${info.ultimo_erro && !reconectar ? `<div class="notice notice--danger">${icon('alert-circle')}<span><strong>Último problema</strong>
        (${escapar(quandoTexto(info.ultimo_erro_em))}): ${escapar(info.ultimo_erro)}</span></div>` : ''}
      <dl class="google__dados">
        <dt>Conectado</dt><dd>${escapar(quandoTexto(info.conectado_em))}</dd>
        <dt>Último envio</dt><dd>${escapar(quandoTexto(info.ultimo_envio))}</dd>
        <dt>Fila</dt><dd>${escapar(pendentes)}</dd>
        <dt>Caminho</dt><dd>${escapar(transporte)}</dd>
      </dl>`;
    pe.innerHTML = `
      <button class="btn btn--ghost btn--sm modal__excluir" type="button" id="google-desconectar">${icon('log-out')}<span>Desconectar</span></button>
      <span class="modal__espaco"></span>
      ${reconectar
        ? (info.pode_conectar ? conectarBtn('Conectar de novo') : fechar)
        : `<button class="btn btn--secondary btn--sm" type="button" id="google-sincronizar">${icon('refresh')}<span>Sincronizar agora</span></button>${fechar}`}`;
    pintarIcones(janelaGoogle);
  }

  async function abrirGoogle() {
    $('#google-corpo').innerHTML = '<p class="hint">Carregando…</p>';
    $('#google-pe').innerHTML = '';
    if (!janelaGoogle.open) janelaGoogle.showModal();
    try {
      desenharGoogle(await chamar('/google/estado'));
    } catch (erro) {
      $('#google-corpo').innerHTML = `<div class="notice notice--danger">${icon('alert-circle')}<span>${escapar(mensagem(erro))}</span></div>`;
      $('#google-pe').innerHTML = '<span class="modal__espaco"></span><button class="btn btn--secondary btn--sm" type="button" data-fechar-google>Fechar</button>';
    }
  }

  $('#google-botao').addEventListener('click', abrirGoogle);
  janelaGoogle.addEventListener('click', async (evento) => {
    if (evento.target === janelaGoogle || evento.target.closest('[data-fechar-google]')) { janelaGoogle.close(); return; }
    const botao = evento.target.closest('button');
    if (!botao) return;
    if (botao.id === 'google-sincronizar') {
      botao.disabled = true;
      botao.classList.add('is-loading');
      try {
        const info = await chamar('/google/sincronizar', { metodo: 'POST' });
        desenharGoogle(info);
        const enviados = info.resultado?.enviados || 0;
        toast({ titulo: 'Google Agenda', texto: enviados ? `${enviados} ${enviados === 1 ? 'evento enviado' : 'eventos enviados'}.` : 'Nada novo para enviar.', tipo: 'ok' });
        carregar({ silencioso: true });
      } catch (erro) {
        toast({ titulo: 'Não consegui sincronizar', texto: mensagem(erro), tipo: 'erro' });
        botao.disabled = false;
        botao.classList.remove('is-loading');
      }
    } else if (botao.id === 'google-desconectar') {
      const sim = await confirmar({
        titulo: 'Desconectar o Google Agenda?',
        texto: 'Os eventos param de ir e vir. O que já foi para o Google continua lá, e os eventos de lá saem desta tela.',
        rotulo: 'Desconectar', icone: 'log-out',
      });
      if (!sim) return;
      try {
        desenharGoogle(await chamar('/google/desconectar', { metodo: 'POST' }));
        toast({ titulo: 'Google Agenda desconectado', tipo: 'ok' });
        carregar({ silencioso: true });
        carregarProximos();
      } catch (erro) {
        toast({ titulo: 'Não consegui desconectar', texto: mensagem(erro), tipo: 'erro' });
      }
    }
  });

  // Volta do login do Google (/google/retorno -> agenda.html?google=...)
  function avisoDaConexao() {
    const p = parametros();
    const resultado = p.get('google');
    if (resultado === 'conectado') {
      toast({ titulo: 'Google Agenda conectado', texto: 'Os próximos eventos daqui já estão indo para lá, e os de lá aparecem aqui.', tipo: 'ok', duracao: 7000 });
      setTimeout(() => { carregar({ silencioso: true }); carregarProximos(); }, 5000);
    } else if (resultado === 'erro') {
      toast({ titulo: 'Não deu para conectar o Google Agenda', texto: p.get('motivo') || 'Tente de novo.', tipo: 'erro', duracao: 9000 });
    } else if (resultado === 'fora') {
      abrirGoogle();
    }
  }

  /* ------------------------------------------------ início */
  lerEstadoInicial();
  avisoDaConexao();
  desenhar();
  carregar();
  carregarProximos();
})();
