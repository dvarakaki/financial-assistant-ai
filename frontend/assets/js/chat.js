/* =========================================================
   Tela principal: conversa com o assessor (POST /chat).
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

  // O indicador "escrevendo" e o aviso de erro esmaecem por cima do que
  // entra no lugar deles (os pontinhos se desfazem na resposta).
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

  function mensagemAssessor(texto, agentes) {
    const el = document.createElement('article');
    el.className = 'msg msg--assistant is-nova';
    const podeCopiar = Boolean(navigator.clipboard && window.isSecureContext);
    const tags = (agentes || [])
      .map((nome) => `<span class="agent-tag">${escapar(nome)}</span>`)
      .join('');

    el.innerHTML = `${cabecalhoAssessor()}
        <span class="sr-only">O assessor respondeu:</span>
        <div class="prose">${markdownParaHtml(texto)}</div>
        <div class="msg__actions">
          ${podeCopiar ? `<button class="btn btn--ghost btn--xs" type="button" data-copiar>${icon('copy')}<span>Copiar</span></button>` : ''}
          ${tags ? `<span class="agent-tags" aria-label="Agentes consultados">${tags}</span>` : ''}
        </div>
      </div>`;

    // ordem de entrada dos blocos da resposta (parágrafos, listas...) e,
    // por último, dos botões; a partir do 5º bloco o resto entra junto,
    // para a resposta nunca demorar a ficar inteira na tela
    const blocos = el.querySelectorAll('.prose > *');
    blocos.forEach((bloco, i) => bloco.style.setProperty('--i', String(Math.min(i, 4))));
    el.querySelector('.msg__actions').style.setProperty('--i', String(Math.min(blocos.length, 5)));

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

  function indicadorDigitando() {
    const el = document.createElement('article');
    el.className = 'msg msg--assistant';
    el.id = 'typing-indicator';
    el.innerHTML = `${cabecalhoAssessor()}
        <span class="typing" role="status" aria-label="O assessor está escrevendo"><span></span><span></span><span></span></span>
      </div>`;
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
    adicionar(indicadorDigitando());

    try {
      const resposta = await api('/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ pergunta, session_id: sessionId }),
      });

      if (!resposta.ok) {
        const detalhe = await resposta.text();
        throw new Error(`A API respondeu com status ${resposta.status}. ${detalhe || 'Sem detalhe no corpo da resposta.'}`);
      }

      const dados = await resposta.json();
      tirarDaLista(document.getElementById('typing-indicator'));
      adicionar(mensagemAssessor(dados.resposta ?? '(resposta vazia)', dados.agentes_chamados));
      avisarNaAba();   // só faz algo se a aba estiver em segundo plano
    } catch (erro) {
      tirarDaLista(document.getElementById('typing-indicator'));
      const semRede = erro instanceof TypeError || /Failed to fetch|NetworkError/i.test(erro.message);
      adicionar(mensagemErro(
        semRede
          ? 'Não consegui falar com a API. Verifique se o servidor está no ar e tente de novo.'
          : erro.message,
        () => perguntar(pergunta),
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
    history.replaceState(null, '', window.location.pathname + window.location.search);
    iniciarNovaSessao();
  }

  inputPergunta.focus();
})();
