/* =========================================================
   AssessorIA — Configurações
   Mostra quem está usando (ou se o acesso é local, sem login).
   Tema e "Sair" são tratados pelo ui.js ([data-theme-choice],
   [data-logout]); aqui só se preenche o cartão da conta.
   ========================================================= */
(function () {
  'use strict';

  const { lerSessao, iniciais, icon, pintarIcones } = window.UI;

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

  pintarIcones();
  preencher();
})();
