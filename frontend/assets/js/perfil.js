/* =========================================================
   Tela Perfil — envio do formulário.

   Esta tela só ESCREVE. Ela não carrega o perfil salvo ao abrir,
   e a API não precisa expor rota de leitura.

   O campo "restricoes" é uma lista: o que for enviado substitui
   inteiramente o que estava salvo antes.

   Quem valida os dados é a API (Pydantic). Esta tela não bloqueia
   o envio: ela só traduz a resposta 422 para mensagens ao lado de
   cada campo.
   ========================================================= */
(function () {
  'use strict';

  const { api, icon, toast, animar, animarLista, tirarDaLista } = window.UI;

  // A rota que a sua API precisa expor.
  const ENDPOINT = '/perfil';

  const MAX_RESTRICOES = 5;

  const els = {
    form: document.getElementById('form-perfil'),
    badge: document.getElementById('user-badge'),
    renda: document.getElementById('renda_mensal'),
    gasto: document.getElementById('gasto_fixo_mensal'),
    horizonte: document.getElementById('horizonte_meses'),
    opcoesPerfil: document.querySelector('.options'),
    restricoes: document.getElementById('restricoes'),
    contador: document.getElementById('restricoes-contador'),
    add: document.getElementById('add-restricao'),
    status: document.getElementById('status'),
    statusIcone: document.getElementById('status-icone'),
    statusTexto: document.getElementById('status-texto'),
    submit: document.getElementById('submit'),
    submitLabel: document.getElementById('submit-label'),
    echo: document.getElementById('echo'),
    echoBody: document.getElementById('echo-body'),
    sobra: document.getElementById('sobra'),
    sobraValor: document.getElementById('sobra-valor'),
    sobraBarra: document.getElementById('sobra-barra'),
  };

  // O perfil é sempre o da conta que entrou: o servidor descobre quem é pela
  // sessão, então o front não manda identificador nenhum. O selo só mostra
  // de quem é o perfil que está sendo editado.
  function mostrarDono(evento) {
    const usuario = evento?.detail?.usuario;
    if (usuario) els.badge.textContent = usuario.nome || usuario.email;
  }
  document.addEventListener('ui:sessao', mostrarDono);
  if (window.UI.sessao) mostrarDono({ detail: { usuario: window.UI.sessao.usuario } });


  const moeda = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });

  /* ---------------------------------------------- sobra estimada (só informativa) */
  function atualizarSobra() {
    const renda = Number(els.renda.value);
    const gasto = Number(els.gasto.value);
    els.sobra.classList.remove('is-ok', 'is-alerta');

    if (!els.renda.value.trim() || !els.gasto.value.trim() || !(renda > 0)) {
      els.sobraValor.textContent = 'preencha renda e gasto';
      els.sobraBarra.style.width = '0';
      return;
    }
    const sobra = renda - gasto;
    const pct = Math.max(0, Math.min(100, (sobra / renda) * 100));
    els.sobraValor.textContent = `${moeda.format(sobra)} · ${pct.toLocaleString('pt-BR', { maximumFractionDigits: 0 })}% da renda`;
    els.sobraBarra.style.width = `${pct}%`;
    els.sobra.classList.add(sobra > 0 ? 'is-ok' : 'is-alerta');
  }
  els.renda.addEventListener('input', atualizarSobra);
  els.gasto.addEventListener('input', atualizarSobra);
  atualizarSobra();

  /* ---------------------------------------------- lista de restrições */
  function criarLinha(valor = '') {
    const linha = document.createElement('div');
    linha.className = 'restricao';

    const numero = document.createElement('span');
    numero.className = 'restricao__num';
    numero.setAttribute('aria-hidden', 'true');

    const input = document.createElement('input');
    input.className = 'input restricao__input';
    input.type = 'text';
    input.maxLength = 200;
    input.value = valor;
    input.placeholder = 'ex.: prefiro não deixar dinheiro preso por muito tempo';
    input.addEventListener('input', () => limparErro('restricoes'));
    // Enter numa restrição abre a próxima linha, em vez de enviar o formulário.
    input.addEventListener('keydown', (evento) => {
      if (evento.key !== 'Enter' || evento.isComposing) return;
      evento.preventDefault();
      if (input.value.trim() && linhasAtivas().length < MAX_RESTRICOES) criarLinha().focus();
    });

    const remover = document.createElement('button');
    remover.className = 'icon-btn restricao__remove';
    remover.type = 'button';
    remover.innerHTML = icon('trash');
    remover.addEventListener('click', () => {
      const ativas = linhasAtivas();
      const i = ativas.indexOf(linha);
      if (i === -1) return;
      const proxima = ativas[i + 1] || ativas[i - 1];
      // o foco vai antes para a linha vizinha (ele pode rolar a página);
      // depois a linha desliza e some, e o espaço dela fecha (UI.animarLista)
      proxima?.querySelector('input')?.focus();
      tirarDaLista(linha);
      sincronizarControles();
    });

    linha.append(numero, input, remover);
    els.restricoes.appendChild(linha);
    sincronizarControles();
    return input;
  }

  // Linhas de verdade: a que está saindo ainda fica na página durante a animação.
  function linhasAtivas() {
    return Array.from(els.restricoes.querySelectorAll('.restricao:not(.is-saindo)'));
  }

  function sincronizarControles() {
    const linhas = linhasAtivas();
    els.add.disabled = linhas.length >= MAX_RESTRICOES;
    els.contador.textContent = `${linhas.length} de ${MAX_RESTRICOES}`;
    // Sempre sobra pelo menos uma linha na tela; se ela ficar vazia,
    // quem decide se isso é válido é a API.
    linhas.forEach((linha, i) => {
      const remover = linha.querySelector('.restricao__remove');
      remover.disabled = linhas.length === 1;
      remover.setAttribute('aria-label', `Remover restrição ${i + 1}`);
      remover.title = 'Remover';
      linha.querySelector('.restricao__input').setAttribute('aria-label', `Restrição ${i + 1}`);
    });
  }

  els.add.addEventListener('click', () => criarLinha().focus());
  criarLinha();
  // linha nova abre espaço e aparece; linha removida desliza e o espaço fecha
  animarLista(els.restricoes, { entrada: 'crescer', saida: 'recolher' });

  /* ---------------------------------------------- erros por campo */
  const CAMPOS = {
    renda_mensal: els.renda,
    gasto_fixo_mensal: els.gasto,
    horizonte_meses: els.horizonte,
    perfil_investidor: els.opcoesPerfil,
    restricoes: els.restricoes,
  };

  function mostrarErro(campo, texto) {
    const caixa = document.getElementById(`erro-${campo}`);
    const alvo = CAMPOS[campo];
    if (!caixa) return;
    caixa.innerHTML = `${icon('alert-circle')}<span></span>`;
    caixa.querySelector('span').textContent = texto;
    caixa.hidden = false;
    alvo?.setAttribute('aria-invalid', 'true');
    if (campo === 'restricoes') {
      els.restricoes.querySelectorAll('.restricao__input').forEach((i) => i.setAttribute('aria-invalid', 'true'));
    }
  }

  function limparErro(campo) {
    const caixa = document.getElementById(`erro-${campo}`);
    if (caixa) caixa.hidden = true;
    CAMPOS[campo]?.removeAttribute('aria-invalid');
    if (campo === 'restricoes') {
      els.restricoes.querySelectorAll('.restricao__input').forEach((i) => i.removeAttribute('aria-invalid'));
    }
  }

  function limparErros() {
    Object.keys(CAMPOS).forEach(limparErro);
  }

  els.renda.addEventListener('input', () => { limparErro('renda_mensal'); limparErro('gasto_fixo_mensal'); });
  els.gasto.addEventListener('input', () => limparErro('gasto_fixo_mensal'));
  els.horizonte.addEventListener('input', () => limparErro('horizonte_meses'));
  els.opcoesPerfil.addEventListener('change', () => limparErro('perfil_investidor'));

  // Traduz um item do 422 do FastAPI/Pydantic para português.
  function traduzir(erro) {
    const ctx = erro.ctx || {};
    if (erro.input === null || erro.type === 'missing') return 'Preencha este campo.';
    switch (erro.type) {
      case 'greater_than': return `Informe um valor maior que ${ctx.gt}.`;
      case 'greater_than_equal': return `Informe um valor a partir de ${ctx.ge}.`;
      case 'less_than_equal': return `Informe um valor de até ${ctx.le}.`;
      case 'float_type':
      case 'float_parsing':
      case 'int_type':
      case 'int_parsing': return 'Informe um número válido.';
      case 'int_from_float': return 'Use um número inteiro.';
      case 'literal_error':
      case 'enum': return 'Escolha uma das opções.';
      case 'too_short': return 'Adicione pelo menos uma restrição.';
      case 'too_long': return `Use no máximo ${MAX_RESTRICOES} restrições.`;
      default: break;
    }
    const msg = String(erro.msg || '').replace(/^Value error,\s*/i, '');
    if (/gasto_fixo_mensal deve ser menor que renda_mensal/.test(msg)) {
      return 'O gasto fixo precisa ser menor que a renda mensal.';
    }
    return msg || 'Valor inválido.';
  }

  // Devolve quantos campos ganharam mensagem; o resto fica no eco da resposta.
  function mostrarErrosDaApi(corpo) {
    const itens = Array.isArray(corpo?.detail) ? corpo.detail : [];
    const vistos = new Set();
    itens.forEach((erro) => {
      const loc = Array.isArray(erro.loc) ? erro.loc : [];
      let campo = loc[1];
      // O validador que compara renda e gasto vale para o corpo inteiro (loc ["body"]).
      if (!CAMPOS[campo] && /gasto_fixo_mensal/.test(erro.msg || '')) campo = 'gasto_fixo_mensal';
      if (!CAMPOS[campo] || vistos.has(campo)) return;
      vistos.add(campo);
      mostrarErro(campo, traduzir(erro));
    });

    const ordem = Object.keys(CAMPOS).filter((c) => vistos.has(c));
    if (ordem.length) {
      const primeiro = ordem[0];
      const alvo = primeiro === 'perfil_investidor'
        ? els.opcoesPerfil.querySelector('input')
        : primeiro === 'restricoes'
          ? els.restricoes.querySelector('input')
          : CAMPOS[primeiro];
      alvo?.focus();
      alvo?.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }
    return ordem.length;
  }

  /* ---------------------------------------------- envio */
  function setStatus(texto, tipo) {
    els.statusTexto.textContent = texto;
    els.status.className = 'actionbar__status' + (tipo ? ` is-${tipo}` : '');
    const nome = tipo === 'ok' ? 'check-circle' : tipo === 'error' ? 'alert-circle' : 'info';
    els.statusIcone.innerHTML = icon(nome);
    animar(els.statusTexto, 'entrar');
    if (tipo === 'error') animar(els.status, 'tremer');
  }

  function lerRestricoes() {
    return linhasAtivas()
      .map((linha) => linha.querySelector('.restricao__input').value.trim())
      .filter((texto) => texto !== '');
  }

  function numeroOuNulo(valor) {
    const texto = valor.trim();
    return texto === '' ? null : Number(texto);
  }

  function montarPayload() {
    // Campos vazios viram null de propósito, e a relação entre renda e gasto
    // não é conferida aqui: quem valida é a API, não esta tela.
    const perfil = els.form.querySelector('input[name="perfil_investidor"]:checked');
    return {
      renda_mensal: numeroOuNulo(els.renda.value),
      gasto_fixo_mensal: numeroOuNulo(els.gasto.value),
      horizonte_meses: numeroOuNulo(els.horizonte.value),
      perfil_investidor: perfil ? perfil.value : null,
      restricoes: lerRestricoes(),
    };
  }

  function mostrarResposta(dados) {
    els.echoBody.textContent = JSON.stringify(dados, null, 2);
    els.echo.hidden = false;
  }

  function carregando(sim) {
    els.submit.disabled = sim;
    els.submit.classList.toggle('is-loading', sim);
    els.submit.setAttribute('aria-busy', String(sim));
    els.submitLabel.textContent = sim ? 'Salvando…' : 'Salvar perfil';
  }

  async function salvar() {
    const payload = montarPayload();

    carregando(true);
    limparErros();
    setStatus('Enviando…');
    els.echo.hidden = true;

    try {
      const resposta = await api(ENDPOINT, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });

      let corpo = null;
      try {
        corpo = await resposta.json();
      } catch {
        corpo = { detail: 'a resposta não era JSON' };
      }

      mostrarResposta(corpo);

      if (!resposta.ok) {
        const marcados = resposta.status === 422 ? mostrarErrosDaApi(corpo) : 0;
        setStatus(
          marcados
            ? `Revise ${marcados === 1 ? 'o campo destacado' : `os ${marcados} campos destacados`}.`
            : `A API recusou o envio (${resposta.status}).`,
          'error',
        );
        return;
      }

      const hora = new Date().toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
      setStatus(`Perfil salvo às ${hora}.`, 'ok');
      toast({ tipo: 'ok', titulo: 'Perfil salvo', texto: 'O assessor já usa estes dados na próxima resposta.' });
    } catch (erro) {
      setStatus('Não consegui falar com a API.', 'error');
      mostrarResposta({ erro: String(erro) });
    } finally {
      carregando(false);
    }
  }

  els.form.addEventListener('submit', (evento) => {
    evento.preventDefault();
    salvar();
  });
})();
