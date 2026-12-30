/* =========================================================
   AssessorIA — Configurações
   Mostra quem está usando (ou se o acesso é local, sem login).
   Tema e "Sair" são tratados pelo ui.js ([data-theme-choice],
   [data-logout]); aqui só se preenche o cartão da conta.
   ========================================================= */
(function () {
  'use strict';

  const { lerSessao, iniciais, icon, pintarIcones, api, toast } = window.UI;

  const nome = document.getElementById('conta-nome');
  const sub = document.getElementById('conta-sub');
  const avatar = document.getElementById('conta-avatar');
  const selo = document.getElementById('conta-selo');

  function marcarSelo(classe, icone, texto) {
    selo.className = `badge ${classe}`.trim();
    selo.innerHTML = `${icon(icone)}<span></span>`;
    selo.lastElementChild.textContent = texto;
    selo.hidden = false;
  }

  async function preencher() {
    const sessao = await lerSessao();
    const usuario = sessao?.autenticado ? sessao.usuario : null;
    window.UI.tirarEsqueleto(document.querySelector('.conta'));
    if (!usuario) {
      nome.textContent = 'Servidor indisponível';
      avatar.innerHTML = icon('alert-circle');
      marcarSelo('badge--danger', 'alert-circle', 'Sem conexão');
      sub.textContent = 'Não consegui falar com a API agora. Recarregue a página em instantes.';
      return;
    }
    nome.textContent = usuario.nome;
    avatar.textContent = iniciais(usuario.nome);
    sub.textContent = usuario.email;
    if (usuario.dono) marcarSelo('badge--ok', 'shield-check', 'Dono do servidor');
    else marcarSelo('', 'lock', 'Conta pessoal');
    dados.nome.value = usuario.nome;
    dados.email.value = usuario.email;
    original = { nome: usuario.nome, email: usuario.email };
    lerSessoes();
  }

  /* ------------------------------------------------ nome e e-mail */
  const dados = {
    form: document.getElementById('form-dados'),
    nome: document.getElementById('dados-nome'),
    email: document.getElementById('dados-email'),
    senha: document.getElementById('dados-senha'),
    campoSenha: document.getElementById('campo-dados-senha'),
    salvar: document.getElementById('dados-salvar'),
    status: document.getElementById('dados-status'),
  };
  let original = { nome: '', email: '' };

  function erroEm(id, texto) {
    const caixa = document.getElementById(id);
    if (!texto) { caixa.hidden = true; return; }
    caixa.innerHTML = `${icon('alert-circle')}<span></span>`;
    caixa.lastElementChild.textContent = texto;
    caixa.hidden = false;
  }

  function mudouEmail() {
    return dados.email.value.trim().toLowerCase() !== original.email.toLowerCase();
  }

  function atualizarBotao() {
    const mudou = dados.nome.value.trim() !== original.nome || mudouEmail();
    dados.campoSenha.hidden = !mudouEmail();
    dados.salvar.disabled = !mudou;
    dados.status.textContent = '';
    dados.status.classList.remove('is-erro');
  }
  [dados.nome, dados.email, dados.senha].forEach((el) => el.addEventListener('input', () => {
    ['erro-dados-nome', 'erro-dados-email', 'erro-dados-senha'].forEach((id) => erroEm(id, ''));
    atualizarBotao();
  }));

  dados.form.addEventListener('submit', async (evento) => {
    evento.preventDefault();
    if (dados.salvar.disabled) return;
    const corpo = { nome: dados.nome.value.trim() };
    if (mudouEmail()) {
      corpo.email = dados.email.value.trim();
      corpo.senha_atual = dados.senha.value;
      if (!corpo.senha_atual) { erroEm('erro-dados-senha', 'Informe a senha atual.'); dados.senha.focus(); return; }
    }
    dados.salvar.disabled = true;
    dados.salvar.classList.add('is-loading');
    try {
      const resposta = await api('/auth/conta', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(corpo),
      });
      const texto = resposta.ok ? '' : await detalhe(resposta);
      if (resposta.status === 403) { erroEm('erro-dados-senha', texto || 'Senha atual incorreta.'); return; }
      if (resposta.status === 409) { erroEm('erro-dados-email', texto); return; }
      if (resposta.status === 422) { erroEm(/nome/i.test(texto) ? 'erro-dados-nome' : 'erro-dados-email', texto); return; }
      if (!resposta.ok) throw new Error(texto || 'Não consegui salvar agora.');
      dados.senha.value = '';
      toast({ titulo: 'Conta atualizada', tipo: 'ok' });
      await preencher();
      document.dispatchEvent(new CustomEvent('ui:conta-mudou'));
      atualizarBotao();
    } catch (falha) {
      dados.status.textContent = falha.message;
      dados.status.classList.add('is-erro');
    } finally {
      dados.salvar.classList.remove('is-loading');
      dados.salvar.disabled = !(dados.nome.value.trim() !== original.nome || mudouEmail());
    }
  });

  /* ------------------------------------------------ aparelhos */
  const sessoesDesc = document.getElementById('sessoes-desc');
  const sessoesSair = document.getElementById('sessoes-sair');

  async function lerSessoes() {
    try {
      const resposta = await api('/auth/conta');
      const { sessoes_ativas: n } = await resposta.json();
      sessoesDesc.textContent = n <= 1
        ? 'Só este aparelho está conectado.'
        : `Conectado em ${n} aparelhos ou navegadores, contando este.`;
      sessoesSair.disabled = n <= 1;
    } catch {
      sessoesDesc.textContent = 'Não consegui ler suas sessões agora.';
    }
  }

  sessoesSair.addEventListener('click', async () => {
    sessoesSair.disabled = true;
    try {
      const resposta = await api('/auth/sair-dos-outros', { method: 'POST' });
      const { fechadas } = await resposta.json();
      toast({ titulo: fechadas === 1 ? '1 aparelho desconectado' : `${fechadas} aparelhos desconectados`, tipo: 'ok' });
    } catch { /* lerSessoes mostra a situação */ }
    lerSessoes();
  });

  /* ------------------------------------------------ trocar senha */
  const janelaSenha = document.getElementById('janela-senha');
  const senha = {
    atual: document.getElementById('senha-atual'),
    nova: document.getElementById('senha-nova'),
    repetir: document.getElementById('senha-repetir'),
    confirmar: document.getElementById('senha-confirmar'),
  };
  const errosSenha = ['erro-senha-atual', 'erro-senha-nova', 'erro-senha-repetir'];

  document.getElementById('senha-abrir').addEventListener('click', () => {
    [senha.atual, senha.nova, senha.repetir].forEach((el) => { el.value = ''; });
    errosSenha.forEach((id) => erroEm(id, ''));
    janelaSenha.showModal();
    senha.atual.focus();
  });
  janelaSenha.addEventListener('click', (evento) => {
    if (evento.target.closest('[data-fechar-janela]') || evento.target === janelaSenha) janelaSenha.close();
  });

  document.getElementById('form-senha').addEventListener('submit', async (evento) => {
    evento.preventDefault();
    errosSenha.forEach((id) => erroEm(id, ''));
    if (!senha.atual.value) { erroEm('erro-senha-atual', 'Informe a senha atual.'); senha.atual.focus(); return; }
    if ([...senha.nova.value].length < 8) { erroEm('erro-senha-nova', 'A senha nova precisa ter pelo menos 8 caracteres.'); senha.nova.focus(); return; }
    if (senha.nova.value !== senha.repetir.value) { erroEm('erro-senha-repetir', 'As duas senhas novas não são iguais.'); senha.repetir.focus(); return; }
    senha.confirmar.disabled = true;
    senha.confirmar.classList.add('is-loading');
    try {
      const resposta = await api('/auth/senha', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ senha_atual: senha.atual.value, senha_nova: senha.nova.value }),
      });
      if (!resposta.ok) {
        const texto = await detalhe(resposta);
        if (resposta.status === 403) { erroEm('erro-senha-atual', texto); senha.atual.focus(); return; }
        erroEm('erro-senha-nova', texto || 'Não consegui trocar a senha agora.');
        return;
      }
      janelaSenha.close();
      toast({ titulo: 'Senha trocada', texto: 'Os outros aparelhos precisam entrar de novo.', tipo: 'ok' });
      lerSessoes();
    } finally {
      senha.confirmar.disabled = false;
      senha.confirmar.classList.remove('is-loading');
    }
  });

  /* ------------------------------------------------ apagar lançamentos */
  // A janela mostra o que vai sumir (quantos, quanto) e só libera o botão com
  // APAGAR digitado. O ate_id do resumo garante que só some o que foi mostrado.
  const janela = document.getElementById('janela-limpar');
  const resumoTexto = document.getElementById('janela-resumo');
  const campo = document.getElementById('limpar-campo');
  const entrada = document.getElementById('limpar-confirmacao');
  const botaoApagar = document.getElementById('limpar-confirmar');
  const botaoCancelar = document.getElementById('limpar-cancelar');
  const erro = document.getElementById('limpar-erro');
  const reais = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
  const dia = (iso) => iso.split('-').reverse().join('/');
  let ateId = null;

  async function detalhe(resposta) {
    try {
      const { detail } = await resposta.json();
      return typeof detail === 'string' ? detail : '';
    } catch { return ''; }
  }

  function mostrarErro(texto) {
    erro.innerHTML = `${icon('alert-circle')}<span></span>`;
    erro.lastElementChild.textContent = texto;
    erro.hidden = false;
  }

  function estadoInicial() {
    ateId = null;
    entrada.value = '';
    campo.hidden = true;
    botaoApagar.hidden = true;
    botaoApagar.disabled = true;
    botaoApagar.classList.remove('is-loading');
    botaoCancelar.textContent = 'Cancelar';
    erro.hidden = true;
    resumoTexto.textContent = 'Lendo seus lançamentos…';
  }

  async function abrirJanela() {
    estadoInicial();
    janela.showModal();
    let resumo;
    try {
      const resposta = await api('/financeiro/lancamentos/resumo');
      if (!resposta.ok) throw new Error(await detalhe(resposta) || 'Não consegui ler seus lançamentos agora.');
      resumo = await resposta.json();
    } catch (falha) {
      resumoTexto.textContent = falha.message || 'Não consegui ler seus lançamentos agora.';
      botaoCancelar.textContent = 'Fechar';
      return;
    }
    if (!resumo.quantidade) {
      resumoTexto.textContent = 'Você não tem lançamentos registrados. Não há nada para apagar.';
      botaoCancelar.textContent = 'Fechar';
      return;
    }
    ateId = resumo.maior_id;
    const quantos = resumo.quantidade === 1 ? '1 lançamento' : `${resumo.quantidade} lançamentos`;
    const periodo = resumo.primeiro_dia === resumo.ultimo_dia
      ? `de ${dia(resumo.primeiro_dia)}`
      : `de ${dia(resumo.primeiro_dia)} a ${dia(resumo.ultimo_dia)}`;
    resumoTexto.innerHTML =
      `Você tem <strong></strong> ${periodo}: <strong></strong> em entradas e <strong></strong> em saídas. ` +
      'Eles somem das respostas do assessor e dos gráficos, e não dá para desfazer por aqui.';
    const destaques = resumoTexto.querySelectorAll('strong');
    destaques[0].textContent = quantos;
    destaques[1].textContent = reais.format(resumo.entradas);
    destaques[2].textContent = reais.format(resumo.saidas);
    campo.hidden = false;
    botaoApagar.hidden = false;
    entrada.focus();
  }

  entrada.addEventListener('input', () => {
    botaoApagar.disabled = entrada.value.trim().toUpperCase() !== 'APAGAR';
    erro.hidden = true;
  });

  document.getElementById('form-limpar').addEventListener('submit', async (evento) => {
    evento.preventDefault();
    if (botaoApagar.disabled || botaoApagar.hidden) return;
    botaoApagar.disabled = true;
    botaoApagar.classList.add('is-loading');
    try {
      const resposta = await api('/financeiro/lancamentos/limpar', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirmacao: 'APAGAR', ate_id: ateId }),
      });
      if (!resposta.ok) throw new Error(await detalhe(resposta) || 'Não consegui apagar agora. Nada foi apagado.');
      const { apagados } = await resposta.json();
      janela.close();
      toast({
        titulo: apagados === 1 ? '1 lançamento apagado' : `${apagados} lançamentos apagados`,
        texto: 'Seu financeiro começa do zero.',
        tipo: 'ok',
      });
    } catch (falha) {
      mostrarErro(typeof falha.message === 'string' && falha.message ? falha.message : 'Não consegui apagar agora. Nada foi apagado.');
      botaoApagar.classList.remove('is-loading');
      botaoApagar.disabled = false;
    }
  });

  document.getElementById('limpar-abrir').addEventListener('click', abrirJanela);
  janela.addEventListener('click', (evento) => {
    // fecha no Cancelar e no clique fora da caixa (no fundo escuro)
    if (evento.target.closest('[data-fechar-janela]') || evento.target === janela) janela.close();
  });

  pintarIcones();
  preencher();
})();
