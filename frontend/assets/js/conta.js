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

    if (sessao?.autenticado && sessao.usuario) {
      nome.textContent = sessao.usuario;
      avatar.textContent = iniciais(sessao.usuario);
      marcarSelo('badge--ok', 'lock', 'Sessão protegida');
      sub.textContent = 'Você entrou com usuário e senha. A sessão vale por 7 dias neste navegador.';
    } else if (sessao) {
      nome.textContent = 'Acesso local';
      avatar.innerHTML = icon('user');
      marcarSelo('', 'shield', 'Sem login nesta rede');
      sub.textContent = 'Daqui o assessor abre sem senha. Quem acessa de fora precisa entrar com usuário e senha.';
    } else {
      nome.textContent = 'Servidor indisponível';
      avatar.innerHTML = icon('alert-circle');
      marcarSelo('badge--danger', 'alert-circle', 'Sem conexão');
      sub.textContent = 'Não consegui falar com a API agora. Recarregue a página em instantes.';
    }
  }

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
