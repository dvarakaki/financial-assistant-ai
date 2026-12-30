/* =========================================================
   Tela principal: conversa com o assessor (POST /chat/stream).
   ========================================================= */
(function () {
  'use strict';

  const { api, icon, logo, escapar, toast, pintarIcones, animar, aoTerminar, avisarNaAba, animarLista, tirarDaLista } = window.UI;

  /* ------------------------------------------------ elementos */
  const thread = document.getElementById('thread');
  const lista = document.getElementById('messages');
  const vazio = document.getElementById('thread-empty');
  const composer = document.getElementById('composer');
  const inputPergunta = document.getElementById('pergunta');
  const botaoEnviar = document.getElementById('enviar');
  const sessionIdEl = document.getElementById('session-id');

  let enviando = false;
  let trocando = false;          // limpando a tela para outra conversa
  let pedidoDeConversa = 0;      // só a troca de conversa mais recente vale
  const historico = window.UI.historico;

  // Ao tentar de novo, o aviso de erro e a mensagem interrompida esmaecem
  // por cima da tentativa nova, que entra no lugar deles.
  let listaAnimada = null;
  animarLista(lista, { saida: 'sobrepor' }).then((controle) => { listaAnimada = controle; });

  /* ------------------------------------------------ sessão */
  const SESSION_STORAGE_KEY = 'assistente_session_id';

  function gerarSessionId() {
    if (window.crypto && crypto.randomUUID) {
      return crypto.randomUUID();
    }
    return 'sess-' + Math.random().toString(36).slice(2, 10);
  }

  function obterOuCriarSessionId() {
    let id = localStorage.getItem(SESSION_STORAGE_KEY);
    if (!id) {
      id = gerarSessionId();
      localStorage.setItem(SESSION_STORAGE_KEY, id);
    }
    return id;
  }

  // Pede ao servidor que feche a sessão: ele gera o resumo via LLM e grava no
  // MongoDB. É esse resumo que a tool buscar_historico vai encontrar no futuro —
  // sem esta chamada, a conversa fica salva mas invisível para a memória longa.
  // Falhar aqui não pode impedir o usuário de começar uma conversa nova, por isso
  // o erro só vai para o console.
  async function encerrarSessaoAtual(id) {
    try {
      const resposta = await api(`/sessions/${encodeURIComponent(id)}/encerrar`, { method: 'POST' });
      if (!resposta.ok) return null;
      const dados = await resposta.json();
      return dados.resumo;
    } catch (erro) {
      console.warn('Não foi possível encerrar a sessão anterior:', erro);
      return null;
    }
  }

  function botoesNovaConversa(ocupado) {
    document.querySelectorAll('[data-nova-conversa]').forEach((botao) => {
      botao.disabled = ocupado;
      botao.classList.toggle('is-loading', ocupado && botao.classList.contains('btn'));
    });
  }

  // Troca a conversa em andamento.
  // ATENÇÃO: reatribuir a variável é obrigatório. Gravar no localStorage só
  // afeta o próximo carregamento da página; é `sessionId` que vai no corpo do
  // POST /chat. Sem esta linha, a tela muda e mostra um id novo enquanto o
  // servidor continua recebendo o id antigo.
  function definirSessao(id) {
    sessionId = id;
    try { localStorage.setItem(SESSION_STORAGE_KEY, id); } catch { /* vale só nesta página */ }
    exibirSessionId(id);
    historico?.marcarAtual(id);
  }

  // A conversa na tela sai esmaecendo e, depois, some de uma vez, sem que
  // cada mensagem anime a própria saída.
  async function limparTela(animarSaida) {
    if (animarSaida) {
      await aoTerminar(animar(lista, 'sair'));
      lista.getAnimations().forEach((a) => a.cancel());
    }
    listaAnimada?.disable();
    lista.innerHTML = '';
    requestAnimationFrame(() => listaAnimada?.enable());
  }

  // encerrarAnterior: false quando a conversa anterior acabou de ser apagada
  // (não há o que resumir, e o aviso de "salva na memória" seria mentira).
  async function iniciarNovaSessao({ encerrarAnterior = true } = {}) {
    if (enviando) return;
    pedidoDeConversa++;   // uma troca de conversa ainda carregando perde a vez
    const anterior = sessionId;
    const tinhaMensagens = lista.children.length > 0;

    trocando = true;
    botoesNovaConversa(true);
    const resumo = encerrarAnterior ? await encerrarSessaoAtual(anterior) : null;

    definirSessao(gerarSessionId());
    await limparTela(tinhaMensagens);
    vazio.hidden = false;
    botoesNovaConversa(false);
    trocando = false;
    inputPergunta.focus();

    if (!encerrarAnterior) return;
    if (resumo) {
      toast({ tipo: 'ok', titulo: 'Conversa anterior salva na memória', texto: resumo, duracao: 7000 });
    } else if (tinhaMensagens) {
      toast({ titulo: 'Nova conversa iniciada' });
    }
  }

  /* ------------------------------------------------ histórico */
  // As mensagens de uma conversa guardada no servidor. null = não deu para
  // ler (rede, servidor); lista vazia = conversa nova, ainda sem mensagens.
  async function buscarMensagens(id) {
    try {
      const resposta = await api(`/sessions/${encodeURIComponent(id)}/mensagens`);
      if (!resposta.ok) return null;
      const dados = await resposta.json();
      return Array.isArray(dados.mensagens) ? dados.mensagens : [];
    } catch (erro) {
      console.warn('Não consegui ler a conversa:', erro);
      return null;
    }
  }

  // Põe na tela, de uma vez e sem a animação de cada resposta, as mensagens
  // de uma conversa guardada. Entram ANTES do que já estiver na lista: quem
  // escreveu enquanto a conversa carregava não vê a própria mensagem pular.
  function mostrarMensagens(mensagens) {
    if (!mensagens.length) return;
    marcarComMensagens();
    const fragmento = document.createDocumentFragment();
    for (const msg of mensagens) fragmento.appendChild(mensagemDoHistorico(msg));
    listaAnimada?.disable();
    lista.prepend(fragmento);
    requestAnimationFrame(() => listaAnimada?.enable());
    vazio.hidden = true;
    thread.scrollTop = thread.scrollHeight;
    animar(lista, 'entrar');
  }

  // Lembra qual conversa já tem mensagens: ao reabrir a tela, dá para mostrar
  // o esqueleto dela (ou as sugestões) sem esperar o servidor.
  const CHAVE_COM_MENSAGENS = 'assistente_com_mensagens';
  function marcarComMensagens() {
    try { localStorage.setItem(CHAVE_COM_MENSAGENS, sessionId); } catch { /* sem localStorage */ }
  }
  function temMensagens(id) {
    try { return localStorage.getItem(CHAVE_COM_MENSAGENS) === id; } catch { return false; }
  }

  function esqueletoDaConversa(mostrar) {
    thread.querySelector('.esq-conversa')?.remove();
    if (!mostrar) return;
    const esqueleto = document.createElement('div');
    esqueleto.className = 'esq-conversa';
    esqueleto.setAttribute('aria-hidden', 'true');
    esqueleto.innerHTML = '<span class="esq-bloco"></span>'.repeat(4);
    lista.before(esqueleto);
  }

  // Clique numa conversa do menu lateral.
  async function abrirConversa(id) {
    if (!id) return;
    if (id === sessionId) { inputPergunta.focus(); return; }
    if (enviando) {
      toast({ titulo: 'Espere a resposta terminar', texto: 'Depois disso você pode trocar de conversa.' });
      return;
    }

    const pedido = ++pedidoDeConversa;
    historico?.carregando(id, true);
    const mensagens = await buscarMensagens(id);
    historico?.carregando(id, false);
    if (pedido !== pedidoDeConversa || enviando) return;
    if (mensagens === null) {
      toast({ tipo: 'erro', titulo: 'Não consegui abrir a conversa', texto: 'Verifique a conexão e tente de novo.' });
      return;
    }

    // A conversa que sai é encerrada em segundo plano: o resumo dela vai
    // para a memória de longo prazo, como no "Nova conversa", mas sem fazer
    // a troca esperar o modelo. Sem mensagens novas, o servidor não chama
    // o modelo (não há trecho aberto para resumir).
    const anterior = sessionId;
    const tinhaMensagens = lista.children.length > 0;
    encerrarSessaoAtual(anterior);

    trocando = true;
    definirSessao(id);
    await limparTela(tinhaMensagens);
    trocando = false;
    if (pedido !== pedidoDeConversa) return;
    vazio.hidden = mensagens.length > 0;
    mostrarMensagens(mensagens);
    inputPergunta.focus();
  }

  // Ao abrir a página, a conversa em andamento volta para a tela. Antes,
  // recarregar mostrava a tela vazia enquanto o servidor seguia na mesma
  // conversa (e lembrando dela).
  async function restaurarConversa() {
    const id = sessionId;
    vazio.hidden = temMensagens(id);
    esqueletoDaConversa(vazio.hidden);
    const mensagens = await buscarMensagens(id);
    esqueletoDaConversa(false);
    if (id !== sessionId) return;   // a pessoa já trocou de conversa
    if (mensagens?.length) mostrarMensagens(mensagens);
    else if (!lista.children.length) vazio.hidden = false;
  }

  function exibirSessionId(id) {
    sessionIdEl.textContent = id.length > 12 ? id.slice(0, 8) : id;
    sessionIdEl.parentElement.title = `Sessão ${id}`;
  }

  let sessionId = obterOuCriarSessionId();
  exibirSessionId(sessionId);
  historico?.marcarAtual(sessionId);

  document.addEventListener('ui:nova-conversa', () => iniciarNovaSessao());
  document.addEventListener('ui:abrir-conversa', (evento) => abrirConversa(evento.detail?.sessionId));
  // A conversa aberta foi apagada pelo menu: a tela começa uma nova.
  document.addEventListener('ui:conversa-apagada', (evento) => {
    if (evento.detail?.sessionId === sessionId) iniciarNovaSessao({ encerrarAnterior: false });
  });

  /* ------------------------------------------------ markdown simples */
  // O texto é escapado ANTES de qualquer substituição, então o único HTML que
  // entra na página é o das tags que estas funções acrescentam — nada que venha
  // da resposta do modelo vira código.
  function formatarInline(texto) {
    return texto
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/(^|[^*\w])\*([^*\n]+)\*(?![*\w])/g, '$1<em>$2</em>')
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  }

  function markdownParaHtml(texto) {
    const linhas = escapar(texto).split(/\r?\n/);
    let html = '';
    let paragrafo = [];
    let listaAberta = null;
    let itemAberto = null;   // linhas do item de lista atual

    const fecharParagrafo = () => {
      if (paragrafo.length) html += `<p>${paragrafo.map(formatarInline).join('<br>')}</p>`;
      paragrafo = [];
    };
    const fecharItem = () => {
      if (itemAberto) html += `<li>${itemAberto.map(formatarInline).join('<br>')}</li>`;
      itemAberto = null;
    };
    const fecharLista = () => {
      fecharItem();
      if (listaAberta) html += `</${listaAberta}>`;
      listaAberta = null;
    };

    for (const linha of linhas) {
      const item = linha.match(/^\s*(?:[-*•]|(\d+)[.)])\s+(.*)$/);
      const titulo = linha.match(/^\s*#{1,4}\s+(.*)$/);

      if (item) {
        fecharParagrafo();
        fecharItem();
        const tipo = item[1] ? 'ol' : 'ul';
        if (listaAberta !== tipo) {
          fecharLista();
          html += tipo === 'ol' ? `<ol start="${Number(item[1])}">` : '<ul>';
          listaAberta = tipo;
        }
        itemAberto = [item[2]];
      } else if (titulo) {
        fecharParagrafo();
        fecharLista();
        html += `<p class="prose__heading">${formatarInline(titulo[1])}</p>`;
      } else if (!linha.trim()) {
        fecharParagrafo();
        fecharLista();
      } else if (itemAberto) {
        // Linha logo abaixo de um item, sem linha em branco, continua o item
        // (como no Markdown). O assessor escreve assim: "- *Recomendação*:"
        // e, na linha de baixo, a recomendação em si.
        itemAberto.push(linha.trim());
      } else {
        paragrafo.push(linha);
      }
    }
    fecharParagrafo();
    fecharLista();
    return html;
  }

  /* ------------------------------------------------ mensagens */
  // Hora da mensagem: só "14:30" se for de hoje; "05/12, 14:30" se não.
  // `em` vem do histórico (texto ISO); sem ele, vale agora. null = hora
  // desconhecida (mensagens gravadas antes do histórico existir): sem hora.
  function marcaDeTempo(em = new Date()) {
    if (em === null) return '';
    const data = new Date(em);
    if (Number.isNaN(data.getTime())) return '';
    const deHoje = data.toDateString() === new Date().toDateString();
    const texto = deHoje
      ? data.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
      : data.toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
    return `<time class="msg__time" datetime="${data.toISOString()}">${texto}</time>`;
  }

  function rolarParaFinal() {
    const suave = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    thread.scrollTo({ top: thread.scrollHeight, behavior: suave ? 'smooth' : 'auto' });
  }

  function mensagemUsuario(texto, em, imagem = null) {
    const el = document.createElement('article');
    el.className = 'msg msg--user';
    el.innerHTML = `
      <span class="sr-only">Você disse:</span>
      <div class="msg__bubble"></div>
      ${marcaDeTempo(em)}`;
    const bolha = el.querySelector('.msg__bubble');
    if (!imagem) { bolha.textContent = texto; return el; }
    const foto = document.createElement('img');
    foto.className = 'msg__print';
    foto.alt = 'Print do extrato';
    foto.src = imagem;
    foto.addEventListener('load', rolarParaFinal, { once: true });
    bolha.append(foto);
    if (texto) {
      const legenda = document.createElement('div');
      legenda.className = 'msg__texto';
      legenda.textContent = texto;
      bolha.append(legenda);
    }
    return el;
  }

  function cabecalhoAssessor(em) {
    return `
      <span class="msg__avatar">${logo()}</span>
      <div class="msg__body">
        <div class="msg__head">
          <span class="msg__author">AssessorIA</span>
          ${marcaDeTempo(em)}
        </div>`;
  }

  // Põe o texto da resposta, os gráficos (se vieram) e os botões no corpo de
  // uma mensagem do assessor, com os passos acima (se houver). nova: false
  // (conversa reaberta pelo histórico) entra sem a animação dos blocos.
  function preencherResposta(el, texto, agentes, graficos = [], { nova = true, importacao = null } = {}) {
    if (nova) el.classList.add('is-nova');
    const podeCopiar = Boolean(navigator.clipboard && window.isSecureContext);
    const tags = (agentes || [])
      .map((nome) => `<span class="agent-tag">${escapar(nome)}</span>`)
      .join('');

    el.querySelector('.msg__body').insertAdjacentHTML('beforeend', `
        <span class="sr-only">O assessor respondeu:</span>
        <div class="prose">${markdownParaHtml(texto)}</div>
        <div class="msg__actions">
          ${podeCopiar ? `<button class="btn btn--ghost btn--xs" type="button" data-copiar>${icon('copy')}<span>Copiar</span></button>` : ''}
          ${tags ? `<span class="agent-tags" aria-label="Especialista consultado">${tags}</span>` : ''}
        </div>`);

    // ordem de entrada dos blocos da resposta (parágrafos, listas...) e,
    // por último, dos botões; a partir do 5º bloco o resto entra junto,
    // para a resposta nunca demorar a ficar inteira na tela
    const blocos = el.querySelectorAll('.prose > *');
    blocos.forEach((bloco, i) => bloco.style.setProperty('--i', String(Math.min(i, 4))));
    let proximo = Math.min(blocos.length, 5);

    // Os números do gráfico vêm do banco, não do texto do modelo
    // (app/graficos.py); o desenho é do assets/js/graficos.js.
    const acoes = el.querySelector('.msg__actions');
    for (const grafico of graficos) {
      const figura = window.Graficos?.criar(grafico);
      if (!figura) continue;
      figura.style.setProperty('--i', String(proximo++));
      acoes.before(figura);
    }
    if (importacao) acoes.before(cartaoImportacao(importacao));
    acoes.style.setProperty('--i', String(proximo));

    el.querySelector('[data-copiar]')?.addEventListener('click', async (evento) => {
      const botao = evento.currentTarget;
      try {
        await navigator.clipboard.writeText(texto);
        botao.innerHTML = `${icon('check')}<span>Copiado</span>`;
      } catch {
        botao.innerHTML = `${icon('alert-circle')}<span>Não deu para copiar</span>`;
      }
      animar(botao.querySelector('svg'), 'pop');
      setTimeout(() => { botao.innerHTML = `${icon('copy')}<span>Copiar</span>`; }, 1800);
    });
    return el;
  }

  // Uma mensagem guardada (GET /sessions/{id}/mensagens), como ela foi vista:
  // texto, hora, especialista consultado e gráficos. Os passos e o raciocínio
  // do turno não são guardados.
  function mensagemDoHistorico(msg) {
    const em = msg.em ?? null;
    if (msg.papel === 'usuario') return mensagemUsuario(msg.texto, em);
    const el = document.createElement('article');
    el.className = 'msg msg--assistant';
    el.innerHTML = `${cabecalhoAssessor(em)}</div>`;
    const agentes = ROTULO_DA_ROTA[msg.rota] ? [ROTULO_DA_ROTA[msg.rota]] : [];
    return preencherResposta(el, msg.texto, agentes, msg.graficos || [], { nova: false, importacao: msg.importacao });
  }

  /* ------------------------------------------------ print do extrato */
  // O que a IA leu de um print vira um cartão na resposta: a pessoa corrige os
  // campos, revisa os totais e confirma. Só a confirmação grava
  // (POST /chat/print/confirmar), e cada cartão só vale uma vez.
  let cartaoPendente = null;    // o cartão mais recente ainda por confirmar
  let categorias = null;

  async function lerCategorias() {
    if (categorias) return categorias;
    try {
      const resposta = await api('/financeiro/categorias');
      if (resposta.ok) categorias = (await resposta.json()).categorias || null;
    } catch { /* sem a lista, cada linha mostra só a categoria lida */ }
    return categorias || [];
  }

  function cartaoImportacao(importacao) {
    const { preparar, marcados, temInvalido, paraEnviar, editor, resumo, ERRO_CAMPOS } = window.Importacao;
    const itens = preparar(importacao.itens);
    const daSessao = sessionId;
    const el = document.createElement('section');
    el.className = 'importacao';
    el.setAttribute('aria-label', 'Transações lidas do print');
    el.innerHTML = `
      <span class="importacao__titulo"></span>
      <div class="importacao__corpo"></div>
      <p class="field-error" role="alert" hidden></p>
      <div class="importacao__pe">
        <button class="btn btn--secondary btn--sm" type="button" data-voltar>Voltar e editar</button>
        <button class="btn btn--primary btn--sm" type="button" data-avancar></button>
      </div>`;
    const titulo = el.querySelector('.importacao__titulo');
    const corpo = el.querySelector('.importacao__corpo');
    const erro = el.querySelector('.field-error');
    const pe = el.querySelector('.importacao__pe');
    const voltar = el.querySelector('[data-voltar]');
    const avancar = el.querySelector('[data-avancar]');
    let revisando = false;
    let gravando = false;

    function mostrarErro(texto) { erro.textContent = texto; erro.hidden = !texto; }

    async function editar() {
      revisando = false;
      titulo.textContent = 'Confira e corrija o que foi lido';
      voltar.hidden = true;
      avancar.textContent = 'Revisar';
      const atualizar = () => { avancar.disabled = !marcados(itens).length; };
      const nomes = await lerCategorias();
      corpo.replaceChildren(editor(itens, nomes, atualizar));
      atualizar();
    }

    function revisar() {
      if (temInvalido(itens)) { mostrarErro(ERRO_CAMPOS); return; }
      mostrarErro('');
      revisando = true;
      titulo.textContent = 'Confirme o que vai ser lançado';
      voltar.hidden = false;
      avancar.textContent = `Confirmar e lançar ${marcados(itens).length}`;
      corpo.replaceChildren(resumo(itens));
    }

    function encerrar(texto) {
      if (cartaoPendente === controle) cartaoPendente = null;
      pe.remove();
      mostrarErro('');
      titulo.className = 'importacao__feito';
      titulo.innerHTML = icon('check');
      titulo.append(texto);
    }

    async function confirmar() {
      if (gravando) return;
      gravando = true;
      avancar.disabled = voltar.disabled = true;
      mostrarErro('');
      try {
        const resposta = await api('/chat/print/confirmar', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ session_id: daSessao, importacao_id: importacao.id, lancamentos: paraEnviar(itens) }),
        });
        const dados = await resposta.json().catch(() => null);
        if (resposta.status === 409) {
          corpo.replaceChildren();
          encerrar('Este print já foi lançado');
          return;
        }
        if (!resposta.ok) {
          throw new Error(typeof dados?.detail === 'string' ? dados.detail : 'Não consegui lançar. Confira os campos e tente de novo.');
        }
        encerrar('Lançado no extrato');
        if (daSessao !== sessionId) return;   // a pessoa já trocou de conversa
        const msg = document.createElement('article');
        msg.className = 'msg msg--assistant';
        msg.innerHTML = `${cabecalhoAssessor()}</div>`;
        adicionar(preencherResposta(msg, dados.resposta, [ROTULO_DA_ROTA.financeiro]));
      } catch (falha) {
        mostrarErro(falha instanceof TypeError ? 'Não consegui falar com o servidor. Tente de novo.' : falha.message);
      } finally {
        gravando = false;
        avancar.disabled = voltar.disabled = false;
      }
    }

    // "confirmo" escrito no chat: do editor leva ao resumo; do resumo, grava.
    const controle = {
      el,
      avancar: () => (revisando ? confirmar() : revisar()),
    };
    voltar.addEventListener('click', editar);
    avancar.addEventListener('click', controle.avancar);

    if (importacao.estado === 'pendente') {
      cartaoPendente = controle;
      editar();
    } else {
      pe.remove();
      encerrar('Lançado no extrato');
    }
    return el;
  }

  const CONFIRMACAO = /^\W*(sim|ok|confirm(o|a|ar|ado)|pode (lan[çc]ar|confirmar|salvar)|lan[çc]a(r)?( tudo)?|isso( mesmo)?|t[áa] certo|est[áa] certo)\W*$/i;

  /* ------------------------------------------------ passos e raciocínio ao vivo */
  // O POST /chat/stream conta o turno enquanto ele acontece: cada passo do
  // fluxo (e cada consulta que um especialista faz dentro dele) e o resumo
  // do raciocínio do modelo. O texto da resposta só chega no fim, depois do
  // juiz; o painel então se recolhe numa linha ("Pensou por 6 s").
  const ROTULO_DA_ROTA = { financeiro: 'finanças', agenda: 'agenda', faq: 'regras' };

  function mensagemAoVivo() {
    const el = document.createElement('article');
    el.className = 'msg msg--assistant is-trabalhando';
    el.innerHTML = `${cabecalhoAssessor()}
        <details class="processo" open>
          <summary class="processo__resumo">
            <span class="processo__estado" aria-hidden="true"></span>
            <span class="processo__titulo">Começando…</span>
            <span class="processo__tempo" aria-hidden="true"></span>
            ${icon('chevron-down', 'processo__seta')}
          </summary>
          <div class="processo__corpo">
            <ol class="passos"></ol>
            <p class="processo__nota" hidden>${icon('info')}<span>O raciocínio é um resumo feito pelo próprio modelo (em geral, em inglês) e não passa pelo juiz. Os valores da resposta passam.</span></p>
          </div>
        </details>
        <span class="sr-only" role="status" aria-live="polite"></span>
      </div>`;

    const detalhes = el.querySelector('.processo');
    const resumo = el.querySelector('.processo__resumo');
    const estado = el.querySelector('.processo__estado');
    const titulo = el.querySelector('.processo__titulo');
    const tempo = el.querySelector('.processo__tempo');
    const corpo = el.querySelector('.processo__corpo');
    const passos = el.querySelector('.passos');
    const nota = el.querySelector('.processo__nota');
    const anuncio = el.querySelector('[role="status"]');

    const porId = new Map();
    const textoPensado = new WeakMap();
    const inicio = performance.now();
    let mexeuNoPainel = false;   // quem abriu ou fechou à mão decide; o painel não se recolhe sozinho
    let teveRaciocinio = false;
    let rota = null;
    let concluido = false;

    resumo.addEventListener('click', () => { mexeuNoPainel = true; });

    const segundos = () => Math.max(1, Math.round((performance.now() - inicio) / 1000));
    const relogio = setInterval(() => { tempo.textContent = `${segundos()} s`; }, 1000);

    // Acompanha o fim da conversa enquanto o painel cresce, mas só se quem
    // lê já estava lá embaixo antes da mudança: rolar para cima para reler
    // não é atrapalhado, e um bloco grande de raciocínio não "solta" a tela.
    function mudarAcompanhando(mudar) {
      const estavaNoFinal = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 120;
      mudar();
      if (estavaNoFinal) thread.scrollTop = thread.scrollHeight;
    }

    function filhosDe(idPai) {
      return porId.get(idPai)?.querySelector(':scope > .passo__conteudo > .passo__filhos') || passos;
    }

    function criarPasso(id, filho) {
      const li = document.createElement('li');
      li.className = `passo is-ativo${filho ? ' passo--filho' : ''}`;
      li.innerHTML = `
        <span class="passo__marca" aria-hidden="true"></span>
        <div class="passo__conteudo">
          <span class="passo__texto"></span>
          ${filho ? '' : '<ol class="passo__filhos"></ol>'}
        </div>`;
      porId.set(id, li);
      return li;
    }

    function marcar(li, falhou) {
      li.classList.remove('is-ativo');
      li.classList.add(falhou ? 'is-falhou' : 'is-feito');
      li.querySelector('.passo__marca').innerHTML = icon(falhou ? 'alert-circle' : 'check');
    }

    // O título do resumo é o passo mais recente ainda em andamento (um filho,
    // se houver: "Buscando seus lançamentos…" diz mais que "Consultando…").
    function atualizarTitulo() {
      const ativos = passos.querySelectorAll('.passo.is-ativo');
      const atual = ativos[ativos.length - 1];
      if (atual) titulo.textContent = atual.querySelector('.passo__texto').textContent;
    }

    function etapa(evento) {
      if (concluido) return;
      mudarAcompanhando(() => {
        let li = porId.get(evento.id);
        if (!li) {
          li = criarPasso(evento.id, Boolean(evento.pai));
          filhosDe(evento.pai).appendChild(li);
        }
        if (evento.texto) li.querySelector('.passo__texto').textContent = evento.texto;
        if (evento.status === 'fim') marcar(li, evento.falhou);
        else if (!evento.pai) anuncio.textContent = evento.texto;
        atualizarTitulo();
      });
    }

    // Pedaços seguidos do raciocínio vão para o mesmo bloco; uma consulta no
    // meio abre um bloco novo, então a ordem do que aconteceu fica visível.
    function pensamento(evento) {
      if (concluido) return;
      teveRaciocinio = true;
      nota.hidden = false;
      const lugar = filhosDe(evento.pai);
      let bloco = lugar.lastElementChild;
      if (!bloco || !bloco.classList.contains('pensamento')) {
        bloco = document.createElement('li');
        bloco.className = 'pensamento';
        bloco.innerHTML = '<div class="pensamento__texto"></div>';
        mudarAcompanhando(() => lugar.appendChild(bloco));
        textoPensado.set(bloco, { texto: '', agendado: false });
      }
      const estadoDoBloco = textoPensado.get(bloco);
      estadoDoBloco.texto += evento.delta;
      // um redesenho por quadro, por mais pedaços que cheguem nele
      if (!estadoDoBloco.agendado) {
        estadoDoBloco.agendado = true;
        requestAnimationFrame(() => {
          estadoDoBloco.agendado = false;
          mudarAcompanhando(() => {
            bloco.firstElementChild.innerHTML = markdownParaHtml(estadoDoBloco.texto);
          });
        });
      }
    }

    function recolher() {
      const reduzir = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (reduzir || document.hidden || !detalhes.open) {
        detalhes.open = false;
        return;
      }
      const altura = corpo.offsetHeight;
      const animacao = corpo.animate(
        [{ height: `${altura}px`, opacity: 1 }, { height: '0px', opacity: 0 }],
        { duration: 220, easing: 'cubic-bezier(0.4, 0, 1, 1)' },
      );
      animacao.onfinish = () => { detalhes.open = false; };
      animacao.oncancel = () => { detalhes.open = false; };
    }

    // status: aprovado | segura | bloqueado | erro
    function concluir({ texto, status, graficos, importacao }) {
      if (concluido) return;
      concluido = true;
      clearInterval(relogio);
      el.classList.remove('is-trabalhando');
      passos.querySelectorAll('.passo.is-ativo').forEach((li) => marcar(li, status === 'erro'));

      const s = segundos();
      const titulos = {
        aprovado: teveRaciocinio ? `Pensou por ${s} s` : `Concluído em ${s} s`,
        segura: `Resposta não confirmada pelos dados · ${s} s`,
        bloqueado: 'Mensagem barrada na verificação',
        erro: `Interrompido depois de ${s} s`,
      };
      titulo.textContent = titulos[status] || titulos.aprovado;
      tempo.textContent = '';
      detalhes.classList.add(status === 'erro' || status === 'bloqueado' ? 'is-alerta' : 'is-concluido');
      estado.innerHTML = icon(status === 'aprovado' ? 'check' : 'alert-circle');
      anuncio.textContent = '';

      const estavaNoFinal = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 120;
      if (status !== 'erro' && !mexeuNoPainel) recolher();
      if (texto != null) {
        const agentes = ROTULO_DA_ROTA[rota] ? [ROTULO_DA_ROTA[rota]] : [];
        preencherResposta(el, texto, agentes, graficos, { importacao });
      }
      if (estavaNoFinal) rolarParaFinal();
    }

    return {
      el,
      etapa,
      pensamento,
      rota: (valor) => { rota = valor; },
      concluir,
    };
  }

  // A resposta do /chat/stream é NDJSON: um evento JSON por linha. Linha em
  // branco é só sinal de vida do servidor.
  async function* lerEventos(resposta) {
    const leitor = resposta.body.getReader();
    const decodificador = new TextDecoder();
    let resto = '';
    for (;;) {
      const { value, done } = await leitor.read();
      resto += decodificador.decode(value || new Uint8Array(), { stream: !done });
      const linhas = resto.split('\n');
      resto = linhas.pop();
      for (const linha of linhas) {
        if (!linha.trim()) continue;
        try {
          yield JSON.parse(linha);
        } catch {
          console.warn('Linha ilegível no stream do chat:', linha);
        }
      }
      if (done) break;
    }
    if (resto.trim()) {
      try { yield JSON.parse(resto); } catch { /* resto incompleto: a conexão caiu */ }
    }
  }

  function mensagemErro(texto, aoTentarDeNovo) {
    const el = document.createElement('article');
    el.className = 'msg msg--error';
    el.innerHTML = `
      <div class="notice notice--danger" role="alert">
        ${icon('alert-circle')}
        <div>
          <strong>Não foi possível responder</strong>
          <p></p>
          <button class="btn btn--secondary btn--sm" type="button">${icon('rotate-ccw')}Tentar de novo</button>
        </div>
      </div>`;
    el.querySelector('p').textContent = texto;
    el.querySelector('button').addEventListener('click', () => {
      tirarDaLista(el);
      aoTentarDeNovo();
    });
    return el;
  }

  function adicionar(el) {
    vazio.hidden = true;
    lista.appendChild(el);
    rolarParaFinal();
    return el;
  }

  /* ------------------------------------------------ campo de texto */
  function ajustarAltura() {
    inputPergunta.style.height = 'auto';
    const altura = inputPergunta.scrollHeight;
    inputPergunta.style.height = Math.min(altura, 200) + 'px';
    // Barra de rolagem só quando o texto passa da altura máxima.
    inputPergunta.style.overflowY = altura > 200 ? 'auto' : 'hidden';
  }

  function atualizarBotaoEnviar() {
    botaoEnviar.disabled = enviando || (!inputPergunta.value.trim() && !anexo);
  }

  /* ------------------------------------------------ anexo (print) */
  let anexo = null;             // data URL do print que vai na próxima mensagem
  const caixaAnexo = document.getElementById('anexo');
  const arquivoAnexo = document.getElementById('anexo-arquivo');

  function tirarAnexo() {
    anexo = null;
    caixaAnexo.hidden = true;
    document.getElementById('anexo-imagem').removeAttribute('src');
    arquivoAnexo.value = '';
    atualizarBotaoEnviar();
  }

  async function anexar(arquivo) {
    if (!arquivo || enviando) return;
    try {
      anexo = await window.Importacao.lerImagem(arquivo);
    } catch (erro) {
      arquivoAnexo.value = '';
      toast({ tipo: 'erro', titulo: 'Não deu para anexar', texto: erro.message });
      return;
    }
    document.getElementById('anexo-imagem').src = anexo;
    document.getElementById('anexo-nome').textContent = 'Print do extrato';
    caixaAnexo.hidden = false;
    atualizarBotaoEnviar();
    inputPergunta.focus();
  }

  document.getElementById('anexar').addEventListener('click', () => arquivoAnexo.click());
  document.getElementById('anexo-tirar').addEventListener('click', () => { tirarAnexo(); inputPergunta.focus(); });
  arquivoAnexo.addEventListener('change', () => anexar(arquivoAnexo.files[0]));
  // App Android: print ou texto mandado por "Compartilhar" (ver app.js).
  document.addEventListener('app:anexar', (evento) => anexar(evento.detail));
  document.addEventListener('app:texto', (evento) => {
    inputPergunta.value = String(evento.detail).slice(0, 2000);
    ajustarAltura();
    atualizarBotaoEnviar();
    inputPergunta.focus();
  });
  document.addEventListener('paste', (evento) => {
    const imagem = [...(evento.clipboardData?.files || [])].find((f) => f.type.startsWith('image/'));
    if (!imagem) return;
    evento.preventDefault();
    anexar(imagem);
  });
  // Soltar o print em qualquer lugar da conversa; sem isto o navegador sairia
  // do chat para abrir a imagem.
  const temArquivo = (evento) => [...(evento.dataTransfer?.types || [])].includes('Files');
  document.addEventListener('dragover', (evento) => {
    if (!temArquivo(evento)) return;
    evento.preventDefault();
    composer.classList.add('is-sobre');
  });
  document.addEventListener('dragleave', (evento) => { if (!evento.relatedTarget) composer.classList.remove('is-sobre'); });
  document.addEventListener('drop', (evento) => {
    if (!temArquivo(evento)) return;
    evento.preventDefault();
    composer.classList.remove('is-sobre');
    anexar(evento.dataTransfer.files[0]);
  });

  inputPergunta.addEventListener('input', () => {
    ajustarAltura();
    atualizarBotaoEnviar();
  });

  inputPergunta.addEventListener('keydown', (evento) => {
    if (evento.key === 'Enter' && !evento.shiftKey && !evento.isComposing) {
      evento.preventDefault();
      composer.requestSubmit();
    }
  });

  document.querySelectorAll('[data-prompt]').forEach((botao) => {
    botao.addEventListener('click', () => {
      inputPergunta.value = botao.dataset.prompt;
      ajustarAltura();
      atualizarBotaoEnviar();
      composer.requestSubmit();
    });
  });

  /* ------------------------------------------------ envio */
  async function perguntar(pergunta, imagem = null) {
    enviando = true;
    // o menu lateral lê isto para não apagar a conversa no meio da resposta
    document.body.dataset.respondendo = '';
    atualizarBotaoEnviar();
    inputPergunta.disabled = true;
    const aoVivo = mensagemAoVivo();
    adicionar(aoVivo.el);

    try {
      const resposta = await api('/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ pergunta, session_id: sessionId, imagem }),
      });

      if (!resposta.ok) {
        const detalhe = await resposta.text();
        throw new Error(`A API respondeu com status ${resposta.status}. ${detalhe || 'Sem detalhe no corpo da resposta.'}`);
      }

      let textoFinal = null;
      let terminou = false;
      let importacao = null;
      const graficos = [];
      for await (const evento of lerEventos(resposta)) {
        if (evento.type === 'etapa') aoVivo.etapa(evento);
        else if (evento.type === 'pensamento') aoVivo.pensamento(evento);
        else if (evento.type === 'rota') aoVivo.rota(evento.rota);
        else if (evento.type === 'grafico') graficos.push(evento.grafico);
        else if (evento.type === 'importacao') importacao = evento.importacao;
        else if (evento.type === 'resposta') textoFinal = evento.texto;
        else if (evento.type === 'erro') throw new Error(evento.mensagem || 'O assessor teve um erro interno.');
        else if (evento.type === 'fim') {
          aoVivo.concluir({ texto: textoFinal ?? '(resposta vazia)', status: evento.status, graficos, importacao });
          terminou = true;
        }
      }
      if (!terminou) throw new Error('A conexão caiu antes de a resposta chegar. Tente de novo.');
      avisarNaAba();   // só faz algo se a aba estiver em segundo plano
    } catch (erro) {
      aoVivo.concluir({ status: 'erro' });
      const semRede = erro instanceof TypeError || /Failed to fetch|NetworkError/i.test(erro.message);
      adicionar(mensagemErro(
        semRede
          ? 'Não consegui falar com a API. Verifique se o servidor está no ar e tente de novo.'
          : erro.message,
        () => {
          tirarDaLista(aoVivo.el);
          perguntar(pergunta, imagem);
        },
      ));
      console.error(erro);
    } finally {
      enviando = false;
      delete document.body.dataset.respondendo;
      inputPergunta.disabled = false;
      atualizarBotaoEnviar();
      inputPergunta.focus();
      // a conversa sobe para o topo do histórico (ou aparece nele, se for
      // a primeira mensagem)
      historico?.recarregar();
    }
  }

  composer.addEventListener('submit', (evento) => {
    evento.preventDefault();
    const pergunta = inputPergunta.value.trim();
    if ((!pergunta && !anexo) || enviando || trocando) return;

    // "confirmo" com um cartão de print aberto é o botão do cartão.
    if (!anexo && cartaoPendente?.el.isConnected && CONFIRMACAO.test(pergunta)) {
      inputPergunta.value = '';
      ajustarAltura();
      atualizarBotaoEnviar();
      cartaoPendente.el.scrollIntoView({ block: 'nearest' });
      cartaoPendente.avancar();
      return;
    }

    const imagem = anexo;
    adicionar(mensagemUsuario(pergunta, undefined, imagem));
    marcarComMensagens();
    inputPergunta.value = '';
    tirarAnexo();
    ajustarAltura();
    perguntar(pergunta, imagem);
  });

  /* ------------------------------------------------ início */
  pintarIcones();

  // Uma conversa do histórico clicada em outra tela chega pelo sessionStorage.
  let conversaPedida = '';
  try {
    conversaPedida = sessionStorage.getItem(historico?.CHAVE_ABRIR) || '';
    sessionStorage.removeItem(historico?.CHAVE_ABRIR);
  } catch { /* sem sessionStorage: abre a conversa em andamento */ }

  // "Nova conversa" clicado em outra tela chega aqui como #nova.
  if (window.location.hash === '#nova') {
    history.replaceState(history.state, '', window.location.pathname + window.location.search);
    iniciarNovaSessao();
  } else if (conversaPedida && conversaPedida !== sessionId) {
    vazio.hidden = true;
    esqueletoDaConversa(true);
    abrirConversa(conversaPedida).then(() => {
      esqueletoDaConversa(false);
      // não abriu (erro de rede): fica a conversa em andamento
      if (sessionId !== conversaPedida) restaurarConversa();
    });
  } else {
    restaurarConversa();
  }

  // O painel financeiro manda uma pergunta pronta ("quanto gastei com comida
  // em dezembro?") pelo sessionStorage, para ela não aparecer na barra de
  // endereço. Ela chega escrita no campo; quem envia é a pessoa.
  let perguntaPronta = '';
  try {
    perguntaPronta = (sessionStorage.getItem('assessoria_pergunta') || '').trim().slice(0, 500);
    sessionStorage.removeItem('assessoria_pergunta');
  } catch { /* sem sessionStorage, o campo começa vazio */ }
  if (perguntaPronta) {
    inputPergunta.value = perguntaPronta;
    ajustarAltura();
    atualizarBotaoEnviar();
  }

  inputPergunta.focus();
})();
