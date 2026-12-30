/* =========================================================
   AssessorIA — Quadro do dia
   Lê e grava em /quadro (app/routes/quadro.py). Os cartões
   mudam de coluna arrastando (mouse; no celular, segurando o
   dedo um instante), pelo botão de concluído, pela janela de
   edição ou com Alt + setas.
   ========================================================= */
(function () {
  'use strict';

  const { api, icon, escapar, pintarIcones, toast, animar, aoTerminar, reduzirMovimento, parametros, gravarParametros } = window.UI;

  const COLUNAS = ['a_fazer', 'fazendo', 'aguardando', 'feito'];
  const NOMES = { a_fazer: 'A fazer', fazendo: 'Fazendo', aguardando: 'Aguardando', feito: 'Feito' };
  const ETIQUETAS = { trabalho: 'Trabalho', estudo: 'Estudo', pessoal: 'Pessoal' };
  const CURVA = 'cubic-bezier(0.2, 0, 0, 1)';
  const FUSO = 'America/Sao_Paulo';

  const $ = (seletor, raiz = document) => raiz.querySelector(seletor);
  const board = $('#board');
  const colunaEl = (c) => board.querySelector(`.coluna[data-coluna="${c}"]`);
  const listas = Object.fromEntries(COLUNAS.map((c) => [c, $('[data-lista]', colunaEl(c))]));
  const abas = $('#abas');
  const abaEl = (c) => abas.querySelector(`[data-aba="${c}"]`);

  const estado = {
    data: null,
    hoje: null,
    ponto: null,
    compromissos: [],
    cartoes: new Map(),
    carregado: false,
    editandoPonto: false,
  };
  const elementos = new Map();   // id do cartão → <li>

  /* ------------------------------------------------ datas */
  const fmtDiaLocal = new Intl.DateTimeFormat('en-CA', { timeZone: FUSO, year: 'numeric', month: '2-digit', day: '2-digit' });
  const fmtHoraLocal = new Intl.DateTimeFormat('pt-BR', { timeZone: FUSO, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
  const fmtSemana = new Intl.DateTimeFormat('pt-BR', { weekday: 'long', timeZone: 'UTC' });

  const hojeLocal = () => fmtDiaLocal.format(new Date());
  const agoraHHMM = () => fmtHoraLocal.format(new Date());
  const diaLocalDe = (instante) => fmtDiaLocal.format(new Date(instante));

  function paraData(iso) {
    const [a, m, d] = iso.split('-').map(Number);
    return new Date(Date.UTC(a, m - 1, d));
  }
  function somarDias(iso, n) {
    const d = paraData(iso);
    d.setUTCDate(d.getUTCDate() + n);
    return d.toISOString().slice(0, 10);
  }
  function ddmm(iso, comAno = false) {
    const [a, m, d] = iso.split('-');
    return comAno ? `${d}/${m}/${a}` : `${d}/${m}`;
  }
  const ehDataValida = (texto) => /^\d{4}-\d{2}-\d{2}$/.test(texto || '') && !Number.isNaN(paraData(texto).getTime());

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
      const detalhe = dados?.detail;
      const texto = typeof detalhe === 'string'
        ? detalhe
        : Array.isArray(detalhe) ? detalhe.map((d) => d.msg).join(' ') : `A API respondeu ${resposta.status}.`;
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

  /* ------------------------------------------------ leitura do dia */
  let pedidoAtual = 0;

  async function carregar(data, { suave = false } = {}) {
    const meu = ++pedidoAtual;
    if (suave && estado.carregado) board.classList.add('is-trocando');
    try {
      const corpo = await chamar('/quadro' + (data ? `?data=${encodeURIComponent(data)}` : ''));
      if (meu !== pedidoAtual) return;
      aplicar(corpo);
      esconderAviso();
    } catch (erro) {
      if (meu !== pedidoAtual) return;
      mostrarAviso(mensagem(erro));
      if (!estado.carregado) {
        // Sem resposta nenhuma: mostra o dia pedido e as colunas vazias.
        estado.hoje = hojeLocal();
        estado.data = data || estado.hoje;
        desenharDia();
        COLUNAS.forEach((c) => listas[c].replaceChildren());
        desenharAndamento();
      }
    } finally {
      if (meu === pedidoAtual) {
        board.classList.remove('is-trocando');
        window.UI.tirarEsqueleto(document.querySelector('.quadro'));
      }
    }
  }

  function aplicar(corpo) {
    const outroDia = estado.data !== corpo.data;
    estado.data = corpo.data;
    estado.hoje = corpo.hoje;
    estado.ponto = corpo.ponto;
    estado.compromissos = corpo.compromissos || [];
    estado.cartoes = new Map(corpo.cartoes.map((c) => [c.id, c]));
    estado.carregado = true;
    if (outroDia) estado.editandoPonto = false;

    atualizarUrl();
    desenharDia();
    desenharPonto();
    desenharAgenda(corpo.aviso_compromissos);
    sincronizar({ recriar: outroDia });
  }

  // O dia fica guardado no histórico (a barra de endereço mostra só o domínio):
  // recarregar ou voltar reabre o mesmo dia.
  function atualizarUrl() {
    const params = parametros();
    if (estado.data === estado.hoje) params.delete('dia');
    else params.set('dia', estado.data);
    gravarParametros(params);
  }

  /* ------------------------------------------------ topo: dia, andamento */
  function desenharDia() {
    const { data, hoje } = estado;
    $('#dia-valor').textContent = ddmm(data, data.slice(0, 4) !== hoje.slice(0, 4));
    const relativo = data === hoje ? 'hoje'
      : data === somarDias(hoje, -1) ? 'ontem'
      : data === somarDias(hoje, 1) ? 'amanhã' : '';
    $('#dia-semana').innerHTML = escapar(fmtSemana.format(paraData(data))) + (relativo ? `, <b>${relativo}</b>` : '');
    $('#dia-hoje').hidden = data === hoje;
    $('#dia-seletor').value = data;
  }

  function desenharAndamento() {
    const todos = [...estado.cartoes.values()];
    const feitos = todos.filter((c) => c.coluna === 'feito').length;
    const numeros = $('#andamento-numeros');
    const rotulo = $('#andamento-rotulo');
    if (!todos.length) {
      numeros.textContent = 'Quadro limpo';
      rotulo.textContent = '';
    } else {
      numeros.textContent = `${feitos} de ${todos.length}`;
      rotulo.textContent = todos.length === 1 ? 'feito' : 'feitos';
    }
    $('#andamento-barra').style.width = todos.length ? `${(feitos / todos.length) * 100}%` : '0%';
  }

  /* ------------------------------------------------ ponto */
  function desenharPonto() {
    const caixa = $('#ponto');
    const ehHoje = estado.data === estado.hoje;

    if (estado.editandoPonto) {
      caixa.innerHTML = `
        <label class="sr-only" for="ponto-campo">Horário do ponto em ${ddmm(estado.data)}</label>
        <input class="input num ponto__campo" type="time" id="ponto-campo" value="${estado.ponto || (ehHoje ? agoraHHMM() : '')}" />
        <button class="icon-btn" type="button" data-ponto="salvar" aria-label="Salvar o ponto" title="Salvar">${icon('check')}</button>
        ${estado.ponto ? `<button class="icon-btn" type="button" data-ponto="apagar" aria-label="Apagar o ponto deste dia" title="Apagar">${icon('trash')}</button>` : ''}
        <button class="icon-btn" type="button" data-ponto="cancelar" aria-label="Cancelar" title="Cancelar">${icon('x')}</button>`;
      $('#ponto-campo').focus();
      return;
    }
    if (estado.ponto) {
      caixa.innerHTML = `
        <button class="ponto__chip" type="button" data-ponto="editar" title="Mudar o horário do ponto">
          ${icon('clock')}<span class="ponto__rotulo">Ponto</span><span class="ponto__hora num">${estado.ponto}</span>
        </button>`;
    } else if (ehHoje) {
      caixa.innerHTML = `<button class="btn btn--secondary" type="button" data-ponto="bater" title="Registra o horário de agora">${icon('clock')}Bater ponto</button>`;
    } else {
      caixa.innerHTML = `<button class="btn btn--ghost btn--sm" type="button" data-ponto="editar">${icon('clock')}Registrar ponto</button>`;
    }
  }

  async function gravarPonto(entrada) {
    const resposta = await chamar(`/quadro/ponto/${estado.data}`, { metodo: 'PUT', corpo: { entrada } });
    estado.ponto = resposta.entrada;
    estado.editandoPonto = false;
    desenharPonto();
    animar($('.ponto__chip'), 'pop');
    return resposta.entrada;
  }

  $('#ponto').addEventListener('click', async (evento) => {
    const botao = evento.target.closest('[data-ponto]');
    if (!botao || botao.disabled) return;
    const acao = botao.dataset.ponto;
    try {
      if (acao === 'bater') {
        botao.classList.add('is-loading');
        botao.disabled = true;
        const hora = await gravarPonto(null);
        toast({ titulo: `Ponto batido às ${hora}`, tipo: 'ok', duracao: 3000 });
      } else if (acao === 'editar') {
        estado.editandoPonto = true;
        desenharPonto();
      } else if (acao === 'cancelar') {
        estado.editandoPonto = false;
        desenharPonto();
        $('#ponto button')?.focus();
      } else if (acao === 'salvar') {
        await salvarPontoDoCampo();
      } else if (acao === 'apagar') {
        await chamar(`/quadro/ponto/${estado.data}`, { metodo: 'DELETE' });
        estado.ponto = null;
        estado.editandoPonto = false;
        desenharPonto();
        $('#ponto button')?.focus();
      }
    } catch (erro) {
      toast({ titulo: 'Não consegui gravar o ponto', texto: mensagem(erro), tipo: 'erro' });
      if (acao === 'bater') desenharPonto();
    }
  });

  async function salvarPontoDoCampo() {
    const campo = $('#ponto-campo');
    if (!campo.value) {
      animar(campo, 'tremer');
      campo.focus();
      return;
    }
    await gravarPonto(campo.value);
    $('.ponto__chip')?.focus();
  }

  $('#ponto').addEventListener('keydown', (evento) => {
    if (evento.target.id !== 'ponto-campo') return;
    if (evento.key === 'Enter') {
      evento.preventDefault();
      salvarPontoDoCampo().catch((erro) => toast({ titulo: 'Não consegui gravar o ponto', texto: mensagem(erro), tipo: 'erro' }));
    } else if (evento.key === 'Escape') {
      estado.editandoPonto = false;
      desenharPonto();
      $('#ponto button')?.focus();
    }
  });

  /* ------------------------------------------------ agenda do dia */
  function desenharAgenda(aviso) {
    const lista = $('#agenda-lista');
    if (aviso) {
      lista.innerHTML = `<li class="agenda__vazio">${escapar(aviso)}</li>`;
      return;
    }
    if (!estado.compromissos.length) {
      lista.innerHTML = '<li class="agenda__vazio">Nenhum compromisso neste dia. Para marcar um, <a href="agenda.html">abra a agenda</a> ou <a href="index.html">peça ao assessor</a>.</li>';
      return;
    }
    lista.innerHTML = estado.compromissos.map((c) => `
      <li class="compromisso">
        <span class="compromisso__hora">${escapar(c.inicio)}${c.fim ? `–${escapar(c.fim)}` : ''}</span>
        <span>${escapar(c.titulo)}</span>
        ${c.local ? `<span class="compromisso__local">${icon('map-pin')}${escapar(c.local)}</span>` : ''}
      </li>`).join('');
  }

  /* ------------------------------------------------ aviso de erro */
  function mostrarAviso(texto) {
    $('#aviso-texto').textContent = texto;
    $('#aviso').hidden = false;
  }
  function esconderAviso() {
    $('#aviso').hidden = true;
  }
  $('#aviso-tentar').addEventListener('click', () => carregar(estado.data || diaDaUrl(), { suave: true }));

  /* ------------------------------------------------ cartões */
  function visivelNoDia(c) {
    if (c.coluna !== 'feito') return c.dia <= estado.data;
    return Boolean(c.concluido_em) && diaLocalDe(c.concluido_em) === estado.data;
  }

  function ordenados(coluna) {
    return [...estado.cartoes.values()]
      .filter((c) => c.coluna === coluna)
      .sort((a, b) => (a.posicao - b.posicao) || (a.id - b.id));
  }

  function idsDaLista(coluna) {
    return [...listas[coluna].children]
      .filter((li) => li.dataset.id)
      .map((li) => Number(li.dataset.id));
  }

  function criarElemento(cartao) {
    const li = document.createElement('li');
    li.className = 'cartao';
    li.tabIndex = 0;
    li.dataset.id = cartao.id;
    preencher(li, cartao);
    return li;
  }

  function preencher(li, c) {
    const feito = c.coluna === 'feito';
    const desde = !feito && c.dia < estado.data;
    // Só redesenha o que mudou: trocar o HTML tira o foco de quem está dentro.
    const assinatura = JSON.stringify([c.titulo, c.etiqueta, c.horario, c.notas, c.coluna, desde && c.dia]);
    if (li._assinatura === assinatura) return;
    li._assinatura = assinatura;

    li.classList.toggle('is-feito', feito);
    if (c.etiqueta) li.dataset.etiqueta = c.etiqueta;
    else delete li.dataset.etiqueta;

    const meta = [];
    if (c.etiqueta) meta.push(`<span class="tag">${ETIQUETAS[c.etiqueta]}</span>`);
    if (c.horario) meta.push(`<span class="cartao__hora">${icon('clock')}${escapar(c.horario)}</span>`);
    if (desde) meta.push(`<span class="cartao__desde" title="Pendente desde ${ddmm(c.dia)}">${icon('history')}desde ${ddmm(c.dia)}</span>`);
    if (c.notas) meta.push(`<span class="cartao__notas" title="${escapar(c.notas)}">${icon('text-lines')}notas</span>`);

    const acao = feito ? 'Desmarcar' : 'Marcar como feito';
    li.innerHTML =
      `<button class="cartao__check" type="button" aria-label="${acao}: ${escapar(c.titulo)}" title="${acao}">${icon('check')}</button>` +
      `<div class="cartao__corpo"><p class="cartao__titulo">${escapar(c.titulo)}</p><div class="cartao__meta">${meta.join('')}</div></div>`;
  }

  // Põe cada cartão na coluna e na ordem que o estado diz, reaproveitando os
  // elementos que já existem (assim o foco e as animações não se perdem).
  function sincronizar({ recriar = false } = {}) {
    if (recriar) {
      elementos.clear();
      COLUNAS.forEach((c) => listas[c].replaceChildren());
    }
    for (const [id, el] of elementos) {
      if (!estado.cartoes.has(id)) {
        el.remove();
        elementos.delete(id);
      }
    }
    for (const coluna of COLUNAS) {
      const lista = listas[coluna];
      lista.querySelectorAll('.cartao--esqueleto').forEach((e) => e.remove());
      ordenados(coluna).forEach((cartao, i) => {
        let el = elementos.get(cartao.id);
        if (el) preencher(el, cartao);
        else {
          el = criarElemento(cartao);
          elementos.set(cartao.id, el);
        }
        if (lista.children[i] !== el) lista.insertBefore(el, lista.children[i] || null);
      });
    }
    contar();
    desenharAndamento();
  }

  function contar() {
    for (const coluna of COLUNAS) {
      const total = ordenados(coluna).length;
      const conta = $('[data-conta-aba]', abaEl(coluna));
      const antes = Number(conta.textContent);
      $('[data-conta]', colunaEl(coluna)).textContent = total;
      conta.textContent = total;
      abaEl(coluna).setAttribute('aria-label', `${NOMES[coluna]}: ${total} ${total === 1 ? 'cartão' : 'cartões'}`);
      // no celular, a aba que ganhou um cartão (sem estar à vista) dá um toque
      if (estado.carregado && total > antes && coluna !== colunaAtiva && celular.matches && !reduzirMovimento()) {
        abaEl(coluna).animate(
          [{ transform: 'scale(1)' }, { transform: 'scale(1.08)' }, { transform: 'scale(1)' }],
          { duration: 360, easing: CURVA },
        );
      }
    }
  }

  /* ------------------------------------------------ abas (celular) */
  // No celular aparece uma coluna por vez, na largura toda. As abas trocam a
  // coluna (e mostram quantos cartões há em cada uma); deslizar o dedo para o
  // lado sobre o quadro também troca.
  const celular = window.matchMedia('(max-width: 720px)');
  let colunaAtiva = COLUNAS.includes(sessionStorage.getItem('quadro:coluna')) ? sessionStorage.getItem('quadro:coluna') : 'a_fazer';

  function mostrarColuna(coluna, { animar: comAnimacao = true } = {}) {
    if (!COLUNAS.includes(coluna)) return;
    const anterior = colunaAtiva;
    colunaAtiva = coluna;
    sessionStorage.setItem('quadro:coluna', coluna);
    for (const c of COLUNAS) {
      abaEl(c).setAttribute('aria-current', String(c === coluna));
      colunaEl(c).classList.toggle('is-ativa', c === coluna);
    }
    if (!comAnimacao || anterior === coluna || !celular.matches || reduzirMovimento()) return;
    const lado = COLUNAS.indexOf(coluna) > COLUNAS.indexOf(anterior) ? 1 : -1;
    colunaEl(coluna).animate(
      [{ transform: `translateX(${lado * 28}px)`, opacity: 0 }, { transform: 'none', opacity: 1 }],
      { duration: 220, easing: CURVA },
    );
  }

  abas.addEventListener('click', (evento) => {
    const aba = evento.target.closest('[data-aba]');
    if (aba) mostrarColuna(aba.dataset.aba);
  });

  // Deslizar de lado: um gesto rápido e mais horizontal que vertical troca de coluna.
  let deslize = null;
  board.addEventListener('pointerdown', (evento) => {
    if (!celular.matches || evento.pointerType === 'mouse') return;
    deslize = { id: evento.pointerId, x0: evento.clientX, y0: evento.clientY, feito: false };
  });
  window.addEventListener('pointermove', (evento) => {
    if (!deslize || deslize.feito || arrasto || evento.pointerId !== deslize.id) return;
    const dx = evento.clientX - deslize.x0;
    const dy = evento.clientY - deslize.y0;
    if (Math.abs(dx) < 56 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
    deslize.feito = true;
    cancelarPressao();
    mostrarColuna(COLUNAS[COLUNAS.indexOf(colunaAtiva) + (dx < 0 ? 1 : -1)]);
  });
  ['pointerup', 'pointercancel'].forEach((tipo) => window.addEventListener(tipo, () => { deslize = null; }));

  // FLIP: os cartões que mudaram de lugar deslizam da posição antiga até a nova.
  function comFlip(mudar) {
    if (reduzirMovimento()) { mudar(); return; }
    const antes = new Map();
    for (const el of elementos.values()) {
      if (el.isConnected) antes.set(el, el.getBoundingClientRect());
    }
    mudar();
    for (const [el, r] of antes) {
      if (!el.isConnected) continue;
      const agora = el.getBoundingClientRect();
      const dx = r.left - agora.left;
      const dy = r.top - agora.top;
      if (Math.abs(dx) < 1 && Math.abs(dy) < 1) continue;
      const longe = Math.abs(dx) > 40;
      el.animate(
        [{ transform: `translate(${dx}px, ${dy}px)`, zIndex: longe ? 5 : 'auto' }, { transform: 'none', zIndex: longe ? 5 : 'auto' }],
        { duration: longe ? 340 : 220, easing: CURVA },
      );
    }
  }

  const anuncio = document.createElement('p');
  anuncio.className = 'sr-only';
  anuncio.setAttribute('aria-live', 'polite');
  document.body.appendChild(anuncio);
  const anunciar = (texto) => { anuncio.textContent = texto; };

  function adicionarNoQuadro(cartao) {
    if (!visivelNoDia(cartao)) {
      toast({ titulo: `Cartão criado para ${ddmm(cartao.dia)}`, texto: 'Ele aparece no quadro a partir desse dia.', tipo: 'ok' });
      return;
    }
    estado.cartoes.set(cartao.id, cartao);
    sincronizar();
    animar(elementos.get(cartao.id), 'entrar');
  }

  function removerDoQuadro(id) {
    const el = elementos.get(id);
    estado.cartoes.delete(id);
    elementos.delete(id);
    contar();
    desenharAndamento();
    if (!el) return;
    el.removeAttribute('data-id');
    el.inert = true;
    aoTerminar(animar(el, 'sair')).then(() => comFlip(() => el.remove()));
  }

  // Muda de coluna/lugar. A tela muda na hora; se o servidor recusar, o
  // quadro é lido de novo para voltar ao que está gravado.
  async function mover(id, coluna, ordem) {
    const cartao = estado.cartoes.get(id);
    if (!cartao) return;
    const saiuDeFeito = cartao.coluna === 'feito' && coluna !== 'feito';
    const entrouEmFeito = cartao.coluna !== 'feito' && coluna === 'feito';
    cartao.coluna = coluna;
    if (saiuDeFeito) cartao.concluido_em = null;
    if (entrouEmFeito) cartao.concluido_em = new Date().toISOString();
    ordem.forEach((cid, i) => {
      const c = estado.cartoes.get(cid);
      if (c) c.posicao = i + 1;
    });
    comFlip(() => sincronizar());

    try {
      const atual = await chamar(`/quadro/cartoes/${id}/mover`, {
        metodo: 'POST',
        corpo: { coluna, ordem, dia_vista: estado.data },
      });
      if (estado.cartoes.has(id)) {
        estado.cartoes.set(id, { ...atual, posicao: estado.cartoes.get(id).posicao });
      }
    } catch (erro) {
      toast({ titulo: 'Não consegui mover o cartão', texto: mensagem(erro), tipo: 'erro' });
      carregar(estado.data, { suave: true });
    }
  }

  function alternarFeito(id) {
    const cartao = estado.cartoes.get(id);
    const el = elementos.get(id);
    if (!cartao || !el) return;
    const destino = cartao.coluna === 'feito' ? 'a_fazer' : 'feito';
    // O mais recente no topo de "Feito"; ao desmarcar, volta ao fim de "A fazer".
    const ordem = destino === 'feito'
      ? [id, ...idsDaLista('feito').filter((x) => x !== id)]
      : [...idsDaLista('a_fazer').filter((x) => x !== id), id];
    const tinhaFoco = el.contains(document.activeElement);

    // risca no lugar, um instante, e só então vai para a outra coluna
    el.classList.toggle('is-feito', destino === 'feito');
    animar($('.cartao__check', el), 'pop');
    setTimeout(() => {
      mover(id, destino, ordem);
      anunciar(`${cartao.titulo}: movido para ${NOMES[destino]}.`);
      if (tinhaFoco) $('.cartao__check', el)?.focus({ preventScroll: true });
    }, reduzirMovimento() ? 0 : 280);
  }

  /* ------------------------------------------------ adicionar pela coluna */
  function desenharPes() {
    for (const coluna of COLUNAS) fecharCompositor(coluna, false);
  }

  function fecharCompositor(coluna, devolverFoco = true) {
    const pe = $('[data-pe]', colunaEl(coluna));
    pe.innerHTML = `<button class="btn btn--ghost btn--sm coluna__add" type="button" data-adicionar="${coluna}">${icon('plus')}Adicionar cartão</button>`;
    if (devolverFoco) $('[data-adicionar]', pe).focus();
  }

  function abrirCompositor(coluna) {
    COLUNAS.filter((c) => c !== coluna && $(`[data-compositor="${c}"]`)).forEach((c) => fecharCompositor(c, false));
    const pe = $('[data-pe]', colunaEl(coluna));
    pe.innerHTML = `
      <form class="compositor" data-compositor="${coluna}">
        <label class="sr-only" for="novo-${coluna}">Novo cartão em ${NOMES[coluna]}</label>
        <textarea class="input input--area" id="novo-${coluna}" rows="2" maxlength="300" placeholder="O que é? Enter adiciona"></textarea>
        <div class="compositor__acoes">
          <button class="btn btn--primary btn--xs" type="submit">Adicionar</button>
          <button class="icon-btn icon-btn--sm" type="button" data-fechar-compositor="${coluna}" aria-label="Fechar" title="Fechar (Esc)">${icon('x')}</button>
        </div>
      </form>`;
    $('textarea', pe).focus();
  }

  board.addEventListener('submit', async (evento) => {
    const form = evento.target.closest('[data-compositor]');
    if (!form) return;
    evento.preventDefault();
    const coluna = form.dataset.compositor;
    const campo = $('textarea', form);
    const titulo = campo.value.trim();
    if (!titulo) { fecharCompositor(coluna); return; }
    const botao = $('button[type="submit"]', form);
    campo.readOnly = true;
    botao.classList.add('is-loading');
    botao.disabled = true;
    try {
      const novo = await chamar('/quadro/cartoes', { metodo: 'POST', corpo: { titulo, coluna, dia: estado.data } });
      adicionarNoQuadro(novo);
      campo.value = '';
    } catch (erro) {
      toast({ titulo: 'Não consegui criar o cartão', texto: mensagem(erro), tipo: 'erro' });
    } finally {
      campo.readOnly = false;
      botao.classList.remove('is-loading');
      botao.disabled = false;
      if (campo.isConnected) campo.focus();
    }
  });

  board.addEventListener('keydown', (evento) => {
    const form = evento.target.closest?.('[data-compositor]');
    if (form && evento.target.tagName === 'TEXTAREA') {
      if (evento.key === 'Enter' && !evento.shiftKey && !evento.isComposing) {
        evento.preventDefault();
        form.requestSubmit();
      } else if (evento.key === 'Escape') {
        evento.preventDefault();
        fecharCompositor(form.dataset.compositor);
      }
      return;
    }

    const el = evento.target;
    if (!el.classList?.contains('cartao') || !el.dataset.id) return;
    const id = Number(el.dataset.id);
    const cartao = estado.cartoes.get(id);
    if (!cartao) return;

    if ((evento.key === 'Enter' || evento.key === ' ') && !evento.altKey) {
      evento.preventDefault();
      abrirModal(cartao);
      return;
    }
    if (!evento.altKey) return;

    const indiceColuna = COLUNAS.indexOf(cartao.coluna);
    if (evento.key === 'ArrowRight' || evento.key === 'ArrowLeft') {
      const destino = COLUNAS[indiceColuna + (evento.key === 'ArrowRight' ? 1 : -1)];
      if (!destino) return;
      evento.preventDefault();
      mover(id, destino, [...idsDaLista(destino), id]);
      if (celular.matches) mostrarColuna(destino);
      el.focus({ preventScroll: false });
      anunciar(`Movido para ${NOMES[destino]}.`);
    } else if (evento.key === 'ArrowUp' || evento.key === 'ArrowDown') {
      const ids = idsDaLista(cartao.coluna);
      const i = ids.indexOf(id);
      const j = i + (evento.key === 'ArrowDown' ? 1 : -1);
      if (j < 0 || j >= ids.length) return;
      evento.preventDefault();
      [ids[i], ids[j]] = [ids[j], ids[i]];
      mover(id, cartao.coluna, ids);
      el.focus({ preventScroll: false });
      anunciar(`Posição ${j + 1} de ${ids.length} em ${NOMES[cartao.coluna]}.`);
    }
  });

  // Compositor vazio fecha sozinho quando o foco sai dele.
  board.addEventListener('focusout', (evento) => {
    const form = evento.target.closest?.('[data-compositor]');
    if (!form) return;
    setTimeout(() => {
      if (!form.isConnected || form.contains(document.activeElement)) return;
      if (!$('textarea', form).value.trim()) fecharCompositor(form.dataset.compositor, false);
    }, 0);
  });

  /* ------------------------------------------------ arrastar */
  let pressao = null;   // dedo/mouse apertado, ainda sem arrastar
  let arrasto = null;   // arrastando de fato
  let ignorarClique = false;

  function ouvirPonteiro(ligar) {
    const metodo = ligar ? 'addEventListener' : 'removeEventListener';
    window[metodo]('pointermove', aoMover);
    window[metodo]('pointerup', aoSoltar);
    window[metodo]('pointercancel', aoCancelar);
  }

  board.addEventListener('pointerdown', (evento) => {
    if (evento.button !== 0 || arrasto || pressao) return;
    const el = evento.target.closest('.cartao');
    if (!el || !el.dataset.id || evento.target.closest('button, a, input, textarea')) return;
    pressao = {
      el,
      id: Number(el.dataset.id),
      x0: evento.clientX,
      y0: evento.clientY,
      pointerId: evento.pointerId,
      toque: evento.pointerType !== 'mouse',
      ultimo: evento,
      timer: null,
    };
    // No toque, arrastar pede segurar um instante; antes disso, o gesto é rolagem.
    if (pressao.toque) pressao.timer = setTimeout(() => pressao && iniciarArrasto(pressao.ultimo), 300);
    ouvirPonteiro(true);
  });

  function cancelarPressao() {
    if (!pressao) return;
    clearTimeout(pressao.timer);
    pressao = null;
    if (!arrasto) ouvirPonteiro(false);
  }

  function aoMover(evento) {
    if (pressao && evento.pointerId === pressao.pointerId) {
      pressao.ultimo = evento;
      const distancia = Math.hypot(evento.clientX - pressao.x0, evento.clientY - pressao.y0);
      if (pressao.toque) { if (distancia > 10) cancelarPressao(); return; }
      if (distancia > 5) iniciarArrasto(evento);
      return;
    }
    if (arrasto && evento.pointerId === arrasto.pointerId) {
      arrasto.x = evento.clientX;
      arrasto.y = evento.clientY;
      moverFantasma();
      posicionar();
    }
  }

  function aoSoltar(evento) {
    if (pressao && evento.pointerId === pressao.pointerId) { cancelarPressao(); return; }
    if (arrasto && evento.pointerId === arrasto.pointerId) terminarArrasto(true);
  }

  function aoCancelar(evento) {
    if (pressao && evento.pointerId === pressao.pointerId) { cancelarPressao(); return; }
    if (arrasto && evento.pointerId === arrasto.pointerId) terminarArrasto(false);
  }

  // Durante o arrasto pelo toque, o dedo não rola a página.
  document.addEventListener('touchmove', (evento) => { if (arrasto) evento.preventDefault(); }, { passive: false });
  board.addEventListener('contextmenu', (evento) => { if (pressao || arrasto) evento.preventDefault(); });

  function iniciarArrasto(evento) {
    const { el, id, pointerId } = pressao;
    clearTimeout(pressao.timer);
    pressao = null;

    const r = el.getBoundingClientRect();
    const fantasma = el.cloneNode(true);
    fantasma.classList.add('cartao--fantasma');
    fantasma.removeAttribute('tabindex');
    fantasma.removeAttribute('data-id');
    fantasma.setAttribute('aria-hidden', 'true');
    fantasma.style.width = `${r.width}px`;
    document.body.appendChild(fantasma);

    const lista = el.parentElement;
    arrasto = {
      id,
      el,
      fantasma,
      pointerId,
      dx: evento.clientX - r.left,
      dy: evento.clientY - r.top,
      x: evento.clientX,
      y: evento.clientY,
      origem: lista.closest('.coluna').dataset.coluna,
      indice: [...lista.children].indexOf(el),
      raf: 0,
      aba: null,
    };
    el.classList.add('is-origem');
    document.body.classList.add('is-arrastando');
    window.getSelection?.().removeAllRanges();
    if (evento.pointerType === 'touch') navigator.vibrate?.(8);
    moverFantasma();
    posicionar();
    arrasto.raf = requestAnimationFrame(rolarSozinho);
  }

  function moverFantasma() {
    arrasto.fantasma.style.left = `${arrasto.x - arrasto.dx}px`;
    arrasto.fantasma.style.top = `${arrasto.y - arrasto.dy}px`;
  }

  function colunaSobPonteiro(x, y) {
    const tocado = document.elementFromPoint(x, y);
    // em cima de uma aba (celular): o cartão vai para o topo daquela coluna
    const aba = tocado?.closest('[data-aba]');
    if (aba) return colunaEl(aba.dataset.aba);
    const sob = tocado?.closest('.coluna');
    if (sob && board.contains(sob)) return sob;
    // Fora das colunas (no vão entre elas, acima ou abaixo): a mais próxima na horizontal.
    let melhor = null;
    let menor = Infinity;
    for (const c of COLUNAS) {
      const r = colunaEl(c).getBoundingClientRect();
      if (!r.width) continue; // escondida (celular: só a coluna da aba aparece)
      const distancia = x < r.left ? r.left - x : x > r.right ? x - r.right : 0;
      if (distancia < menor) { menor = distancia; melhor = colunaEl(c); }
    }
    return melhor;
  }

  function posicionar() {
    const { x, y, el } = arrasto;
    const coluna = colunaSobPonteiro(x, y);
    board.querySelectorAll('.coluna').forEach((c) => c.classList.toggle('is-alvo', c === coluna));
    const lista = $('[data-lista]', coluna);

    const sobAba = document.elementFromPoint(x, y)?.closest('[data-aba]');
    abas.querySelectorAll('.aba').forEach((a) => a.classList.toggle('is-alvo', a === sobAba));
    if (sobAba) {
      // leva o quadro até a coluna da aba uma vez só, e põe o cartão no topo dela
      if (arrasto.aba !== sobAba.dataset.aba) {
        arrasto.aba = sobAba.dataset.aba;
        mostrarColuna(arrasto.aba);
      }
      if (el.parentElement !== lista || el !== lista.firstElementChild) comFlip(() => lista.insertBefore(el, lista.firstElementChild));
      return;
    }
    arrasto.aba = null;

    // Índice pelo meio de cada cartão, na posição de layout (offsetTop não
    // muda com as animações de deslize em andamento).
    const yNaLista = y - lista.getBoundingClientRect().top;
    let antesDe = null;
    for (const irmao of lista.children) {
      if (irmao === el) continue;
      if (yNaLista < irmao.offsetTop + irmao.offsetHeight / 2) { antesDe = irmao; break; }
    }
    if (el.parentElement === lista && el.nextElementSibling === antesDe) return;
    if (el.parentElement === lista && antesDe === null && el === lista.lastElementChild) return;
    comFlip(() => lista.insertBefore(el, antesDe));
  }

  // Perto das bordas, o quadro (de lado) e a página (para cima e para baixo) rolam sozinhos.
  function rolarSozinho() {
    if (!arrasto) return;
    const { x, y } = arrasto;
    const margem = 56;
    const caixa = board.getBoundingClientRect();
    const passo = (falta) => Math.min(18, Math.ceil(falta / 3));
    let vx = 0;
    let vy = 0;
    const naAlturaDoQuadro = y >= caixa.top && y <= caixa.bottom;
    if (naAlturaDoQuadro && x < caixa.left + margem) vx = -passo(caixa.left + margem - x);
    else if (naAlturaDoQuadro && x > caixa.right - margem) vx = passo(x - (caixa.right - margem));
    if (y < 72) vy = -passo(72 - y);
    else if (y > window.innerHeight - margem) vy = passo(y - (window.innerHeight - margem));

    const antesX = board.scrollLeft;
    const antesY = window.scrollY;
    if (vx) board.scrollLeft += vx;
    if (vy) window.scrollBy(0, vy);
    if (board.scrollLeft !== antesX || window.scrollY !== antesY) posicionar();
    arrasto.raf = requestAnimationFrame(rolarSozinho);
  }

  function terminarArrasto(confirmar) {
    const { el, fantasma, id, origem, indice, raf } = arrasto;
    cancelAnimationFrame(raf);
    arrasto = null;
    ouvirPonteiro(false);
    document.body.classList.remove('is-arrastando');
    board.querySelectorAll('.coluna.is-alvo').forEach((c) => c.classList.remove('is-alvo'));
    abas.querySelectorAll('.aba.is-alvo').forEach((a) => a.classList.remove('is-alvo'));
    // o "click" que vem logo depois de soltar não abre a janela do cartão
    ignorarClique = true;
    setTimeout(() => { ignorarClique = false; }, 0);

    if (!confirmar) {
      const lista = listas[origem];
      el.remove();
      lista.insertBefore(el, lista.children[indice] || null);
    }

    // a cópia pousa no lugar final antes de sumir
    const destino = el.getBoundingClientRect();
    const voo = reduzirMovimento() ? null : fantasma.animate(
      [
        { left: fantasma.style.left, top: fantasma.style.top },
        { left: `${destino.left}px`, top: `${destino.top}px`, transform: 'none', boxShadow: 'var(--shadow-xs)' },
      ],
      { duration: 200, easing: CURVA, fill: 'forwards' },
    );
    aoTerminar(voo).then(() => {
      fantasma.remove();
      el.classList.remove('is-origem');
    });

    if (!confirmar) return;
    const coluna = el.parentElement.closest('.coluna').dataset.coluna;
    const novoIndice = [...el.parentElement.children].indexOf(el);
    if (coluna === origem && novoIndice === indice) return;
    mover(id, coluna, idsDaLista(coluna));
    anunciar(`Movido para ${NOMES[coluna]}.`);
  }

  /* ------------------------------------------------ cliques no quadro */
  board.addEventListener('click', (evento) => {
    if (ignorarClique) return;
    const alvo = evento.target;

    const adicionar = alvo.closest('[data-adicionar]');
    if (adicionar) { abrirCompositor(adicionar.dataset.adicionar); return; }

    const fechar = alvo.closest('[data-fechar-compositor]');
    if (fechar) { fecharCompositor(fechar.dataset.fecharCompositor); return; }

    const el = alvo.closest('.cartao');
    if (!el?.dataset.id) return;
    const id = Number(el.dataset.id);
    if (alvo.closest('.cartao__check')) { alternarFeito(id); return; }
    abrirModal(estado.cartoes.get(id));
  });

  /* ------------------------------------------------ janela do cartão */
  const modal = $('#modal');
  const form = $('#form-cartao');
  const campo = (nome) => form.elements.namedItem(nome);
  const botaoSalvar = $('#modal-salvar');
  const botaoExcluir = $('#modal-excluir');
  let editando = null;   // id do cartão, ou null para um novo
  let confirmandoExclusao = false;

  function abrirModal(cartao = null, colunaPadrao = 'a_fazer') {
    if (!estado.data) return;
    editando = cartao ? cartao.id : null;
    $('#modal-titulo').textContent = cartao ? 'Editar cartão' : 'Novo cartão';
    $('#modal-salvar-texto').textContent = cartao ? 'Salvar' : 'Criar cartão';
    botaoExcluir.hidden = !cartao;
    resetarExclusao();
    esconderErro();

    campo('titulo').value = cartao?.titulo ?? '';
    campo('coluna').value = cartao?.coluna ?? colunaPadrao;
    campo('etiqueta').value = cartao?.etiqueta ?? '';
    campo('horario').value = cartao?.horario ?? '';
    campo('dia').value = cartao?.dia ?? estado.data;
    campo('notas').value = cartao?.notas ?? '';

    modal.showModal();
    const titulo = campo('titulo');
    titulo.focus();
    titulo.setSelectionRange(titulo.value.length, titulo.value.length);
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

  function mostrarErro(texto) {
    const erro = $('#erro-titulo');
    erro.innerHTML = `${icon('alert-circle')}<span>${escapar(texto)}</span>`;
    erro.hidden = false;
    campo('titulo').setAttribute('aria-invalid', 'true');
  }
  function esconderErro() {
    $('#erro-titulo').hidden = true;
    campo('titulo').removeAttribute('aria-invalid');
  }
  campo('titulo').addEventListener('input', esconderErro);

  function resetarExclusao() {
    confirmandoExclusao = false;
    botaoExcluir.classList.remove('is-confirmando', 'is-loading');
    botaoExcluir.disabled = false;
    $('#modal-excluir-texto').textContent = 'Excluir';
  }

  modal.addEventListener('cancel', (evento) => { evento.preventDefault(); fecharModal(); });
  let apertouNoFundo = false;
  modal.addEventListener('pointerdown', (evento) => { apertouNoFundo = evento.target === modal; });
  modal.addEventListener('click', (evento) => {
    if (evento.target === modal && apertouNoFundo) fecharModal();
    if (evento.target.closest('[data-fechar-modal]')) fecharModal();
  });

  // Enter no título salva (o título é curto); Shift+Enter quebra a linha.
  campo('titulo').addEventListener('keydown', (evento) => {
    if (evento.key === 'Enter' && !evento.shiftKey && !evento.isComposing) {
      evento.preventDefault();
      form.requestSubmit();
    }
  });

  form.addEventListener('submit', async (evento) => {
    evento.preventDefault();
    const titulo = campo('titulo').value.trim();
    if (!titulo) {
      mostrarErro('Escreva o que é o cartão.');
      animar(campo('titulo'), 'tremer');
      campo('titulo').focus();
      return;
    }
    const dados = {
      titulo,
      etiqueta: campo('etiqueta').value || null,
      horario: campo('horario').value || null,
      notas: campo('notas').value.trim() || null,
      dia: ehDataValida(campo('dia').value) ? campo('dia').value : estado.data,
    };
    const coluna = campo('coluna').value || 'a_fazer';

    botaoSalvar.classList.add('is-loading');
    botaoSalvar.disabled = true;
    try {
      if (editando == null) {
        const novo = await chamar('/quadro/cartoes', { metodo: 'POST', corpo: { ...dados, coluna } });
        fecharModal();
        adicionarNoQuadro(novo);
      } else {
        const id = editando;
        const antes = estado.cartoes.get(id);
        const atual = await chamar(`/quadro/cartoes/${id}`, { metodo: 'PATCH', corpo: dados });
        fecharModal();
        estado.cartoes.set(id, { ...atual, posicao: antes?.posicao ?? atual.posicao });
        if (!visivelNoDia(estado.cartoes.get(id))) {
          removerDoQuadro(id);
          toast({ titulo: `Cartão movido para ${ddmm(atual.dia)}`, texto: 'Ele aparece no quadro a partir desse dia.', tipo: 'ok' });
        } else if (antes && coluna !== antes.coluna) {
          const ordem = coluna === 'feito'
            ? [id, ...idsDaLista('feito').filter((x) => x !== id)]
            : [...idsDaLista(coluna).filter((x) => x !== id), id];
          estado.cartoes.get(id).coluna = antes.coluna;   // mover() parte da coluna antiga
          mover(id, coluna, ordem);
        } else {
          sincronizar();
        }
      }
    } catch (erro) {
      toast({ titulo: 'Não consegui salvar o cartão', texto: mensagem(erro), tipo: 'erro' });
    } finally {
      botaoSalvar.classList.remove('is-loading');
      botaoSalvar.disabled = false;
    }
  });

  botaoExcluir.addEventListener('click', async () => {
    if (editando == null) return;
    if (!confirmandoExclusao) {
      confirmandoExclusao = true;
      botaoExcluir.classList.add('is-confirmando');
      $('#modal-excluir-texto').textContent = 'Confirmar exclusão';
      return;
    }
    const id = editando;
    botaoExcluir.classList.add('is-loading');
    botaoExcluir.disabled = true;
    try {
      await chamar(`/quadro/cartoes/${id}`, { metodo: 'DELETE' });
      fecharModal();
      removerDoQuadro(id);
    } catch (erro) {
      if (erro.status === 404) { fecharModal(); removerDoQuadro(id); return; }
      toast({ titulo: 'Não consegui excluir o cartão', texto: mensagem(erro), tipo: 'erro' });
      resetarExclusao();
    }
  });
  // Clicar em qualquer outro lugar da janela desarma a confirmação.
  form.addEventListener('pointerdown', (evento) => {
    if (confirmandoExclusao && !evento.target.closest('#modal-excluir')) resetarExclusao();
  });

  /* ------------------------------------------------ navegação entre dias */
  function diaDaUrl() {
    const dia = parametros().get('dia');
    return ehDataValida(dia) ? dia : null;
  }

  function irPara(dia) {
    if (!dia || dia === estado.data) return;
    carregar(dia, { suave: true });
  }

  $('#dia-anterior').addEventListener('click', () => estado.data && irPara(somarDias(estado.data, -1)));
  $('#dia-seguinte').addEventListener('click', () => estado.data && irPara(somarDias(estado.data, 1)));
  $('#dia-hoje').addEventListener('click', () => irPara(estado.hoje));
  $('#dia-escolher').addEventListener('click', () => {
    const seletor = $('#dia-seletor');
    try { seletor.showPicker(); } catch { seletor.focus(); }
  });
  $('#dia-seletor').addEventListener('change', (evento) => {
    if (ehDataValida(evento.target.value)) irPara(evento.target.value);
  });

  $('#novo-cartao').addEventListener('click', () => abrirModal(null));

  // N cria um cartão (fora de campos de texto e com a janela fechada).
  document.addEventListener('keydown', (evento) => {
    if (evento.key.toLowerCase() !== 'n' || evento.ctrlKey || evento.metaKey || evento.altKey) return;
    const alvo = evento.target;
    if (modal.open || alvo.closest?.('input, textarea, select, [contenteditable="true"]')) return;
    evento.preventDefault();
    abrirModal(null);
  });

  /* ------------------------------------------------ início */
  function esqueletos() {
    const quantos = { a_fazer: 2, fazendo: 1, aguardando: 1, feito: 0 };
    for (const coluna of COLUNAS) {
      listas[coluna].innerHTML = '<li class="cartao cartao--esqueleto" aria-hidden="true"></li>'.repeat(quantos[coluna]);
    }
  }

  esqueletos();
  desenharPes();
  pintarIcones();
  mostrarColuna(colunaAtiva, { animar: false });
  carregar(diaDaUrl());
})();
