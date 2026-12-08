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

  async function iniciarNovaSessao() {
    if (enviando) return;
    const anterior = sessionId;
    const tinhaMensagens = lista.children.length > 0;

    botoesNovaConversa(true);
    const resumo = await encerrarSessaoAtual(anterior);

    const id = gerarSessionId();
    localStorage.setItem(SESSION_STORAGE_KEY, id);
    // ATENÇÃO: reatribuir a variável é obrigatório. Gravar no localStorage só
    // afeta o próximo carregamento da página; é `sessionId` que vai no corpo do
    // POST /chat. Sem esta linha, o botão limpa a tela e mostra um id novo
    // enquanto o servidor continua recebendo o id antigo.
    sessionId = id;
    exibirSessionId(id);

    // a conversa antiga sai esmaecendo antes de a tela limpar
    if (tinhaMensagens) {
      await aoTerminar(animar(lista, 'sair'));
      lista.getAnimations().forEach((a) => a.cancel());
    }
    // a conversa já saiu esmaecendo: aqui ela some de uma vez, sem que cada
    // mensagem anime a própria saída
    listaAnimada?.disable();
    lista.innerHTML = '';
    requestAnimationFrame(() => listaAnimada?.enable());
    vazio.hidden = false;
    botoesNovaConversa(false);
    inputPergunta.focus();

    if (resumo) {
      toast({ tipo: 'ok', titulo: 'Conversa anterior salva na memória', texto: resumo, duracao: 7000 });
    } else if (tinhaMensagens) {
      toast({ titulo: 'Nova conversa iniciada' });
    }
  }

  function exibirSessionId(id) {
    sessionIdEl.textContent = id.length > 12 ? id.slice(0, 8) : id;
    sessionIdEl.parentElement.title = `Sessão ${id}`;
  }

  let sessionId = obterOuCriarSessionId();
  exibirSessionId(sessionId);

  document.addEventListener('ui:nova-conversa', iniciarNovaSessao);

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
  function horaAgora() {
    return new Date().toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
  }

  function rolarParaFinal() {
    const suave = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    thread.scrollTo({ top: thread.scrollHeight, behavior: suave ? 'smooth' : 'auto' });
  }

  function mensagemUsuario(texto) {
    const el = document.createElement('article');
    el.className = 'msg msg--user';
    el.innerHTML = `
      <span class="sr-only">Você disse:</span>
      <div class="msg__bubble"></div>
      <time class="msg__time">${horaAgora()}</time>`;
    el.querySelector('.msg__bubble').textContent = texto;
    return el;
  }

  function cabecalhoAssessor() {
    return `
      <span class="msg__avatar">${logo()}</span>
      <div class="msg__body">
        <div class="msg__head">
          <span class="msg__author">AssessorIA</span>
          <time class="msg__time">${horaAgora()}</time>
        </div>`;
  }

  // Põe o texto da resposta, os gráficos (se vieram) e os botões no corpo de
  // uma mensagem do assessor que já está na tela, com os passos acima.
  function preencherResposta(el, texto, agentes, graficos = []) {
    el.classList.add('is-nova');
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
    function concluir({ texto, status, graficos }) {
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
        preencherResposta(el, texto, agentes, graficos);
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
    botaoEnviar.disabled = enviando || !inputPergunta.value.trim();
  }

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
  async function perguntar(pergunta) {
    enviando = true;
    atualizarBotaoEnviar();
    inputPergunta.disabled = true;
    const aoVivo = mensagemAoVivo();
    adicionar(aoVivo.el);

    try {
      const resposta = await api('/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ pergunta, session_id: sessionId }),
      });

      if (!resposta.ok) {
        const detalhe = await resposta.text();
        throw new Error(`A API respondeu com status ${resposta.status}. ${detalhe || 'Sem detalhe no corpo da resposta.'}`);
      }

      let textoFinal = null;
      let terminou = false;
      const graficos = [];
      for await (const evento of lerEventos(resposta)) {
        if (evento.type === 'etapa') aoVivo.etapa(evento);
        else if (evento.type === 'pensamento') aoVivo.pensamento(evento);
        else if (evento.type === 'rota') aoVivo.rota(evento.rota);
        else if (evento.type === 'grafico') graficos.push(evento.grafico);
        else if (evento.type === 'resposta') textoFinal = evento.texto;
        else if (evento.type === 'erro') throw new Error(evento.mensagem || 'O assessor teve um erro interno.');
        else if (evento.type === 'fim') {
          aoVivo.concluir({ texto: textoFinal ?? '(resposta vazia)', status: evento.status, graficos });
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
          perguntar(pergunta);
        },
      ));
      console.error(erro);
    } finally {
      enviando = false;
      inputPergunta.disabled = false;
      atualizarBotaoEnviar();
      inputPergunta.focus();
    }
  }

  composer.addEventListener('submit', (evento) => {
    evento.preventDefault();
    const pergunta = inputPergunta.value.trim();
    if (!pergunta || enviando) return;

    adicionar(mensagemUsuario(pergunta));
    inputPergunta.value = '';
    ajustarAltura();
    perguntar(pergunta);
  });

  /* ------------------------------------------------ início */
  pintarIcones();

  // "Nova conversa" clicado em outra tela chega aqui como #nova.
  if (window.location.hash === '#nova') {
    history.replaceState(history.state, '', window.location.pathname + window.location.search);
    iniciarNovaSessao();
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
