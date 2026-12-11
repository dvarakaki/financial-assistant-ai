/* =========================================================
   Tela de login: manda usuário e senha para POST /auth/login.
   O servidor responde com um cookie HttpOnly; esta tela nunca
   guarda a senha.
   ========================================================= */
(function () {
  'use strict';

  const { API_BASE, icon, lerSessao, animar } = window.UI;

  const els = {
    form: document.getElementById('form-login'),
    usuario: document.getElementById('usuario'),
    senha: document.getElementById('senha'),
    erroUsuario: document.getElementById('erro-usuario'),
    erroSenha: document.getElementById('erro-senha'),
    erroGeral: document.getElementById('erro-geral'),
    erroGeralTexto: document.getElementById('erro-geral-texto'),
    entrar: document.getElementById('entrar'),
    rotulo: document.querySelector('.login__submit-label'),
    mostrar: document.getElementById('mostrar-senha'),
    caps: document.getElementById('caps'),
    avisoLocal: document.getElementById('aviso-local'),
    forca: document.getElementById('forca'),
    forcaRotulo: document.getElementById('forca-rotulo'),
    forcaDica: document.getElementById('forca-dica'),
  };

  // Para onde voltar depois de entrar. Só caminhos deste site: nada de
  // "//outro-site" ou "https://..." (evita redirecionamento aberto).
  function destino() {
    // a busca original ("?next=...") fica no histórico: a barra de endereço mostra só o domínio
    const next = new URLSearchParams(window.history.state?.busca ?? window.location.search).get('next') || '';
    const seguro = next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/\\');
    return seguro && !next.startsWith('/login.html') ? next : 'index.html';
  }

  // Sai do login para o app. A barra mostra só "/" e o arquivo real fica no
  // history.state (ver ui.js). Ir para "/" estando em "/" é tratado pelo
  // navegador como recarregar a mesma entrada, que mantém esse estado: o chat
  // lia "arquivo: /login.html" e voltava para cá, num laço sem fim. O estado
  // é limpo antes de sair.
  function irParaDestino() {
    const alvo = destino();
    try { window.history.replaceState(null, '', window.location.href); } catch { /* segue */ }
    window.location.replace(alvo);
  }

  /* ---------------------------------------------- erros */
  function erroNoCampo(input, caixa, texto) {
    input.setAttribute('aria-invalid', 'true');
    caixa.innerHTML = `${icon('alert-circle')}<span></span>`;
    caixa.querySelector('span').textContent = texto;
    caixa.hidden = false;
    animar(input.closest('.input-group'), 'tremer');
  }

  function limparCampo(input, caixa) {
    input.removeAttribute('aria-invalid');
    caixa.hidden = true;
  }

  function erroGeral(texto) {
    els.erroGeralTexto.textContent = texto;
    els.erroGeral.hidden = !texto;
  }

  els.usuario.addEventListener('input', () => {
    limparCampo(els.usuario, els.erroUsuario);
    erroGeral('');
    mostrarForca();
  });
  els.senha.addEventListener('input', () => {
    limparCampo(els.senha, els.erroSenha);
    erroGeral('');
    mostrarForca();
  });

  /* ---------------------------------------------- força da senha
     Tudo roda aqui no navegador: a senha não sai desta página para
     ser avaliada. Nível 1 a 4 (Fraca, Razoável, Boa, Forte) e uma dica
     com o próximo passo que mais ajuda. */
  const SENHAS_COMUNS = new Set([
    'senha', 'password', 'admin', 'administrador', 'qwerty', 'qwertyuiop', 'asdfgh',
    'iloveyou', 'teamo', 'brasil', 'flamengo', 'corinthians',
    'palmeiras', 'saopaulo', 'futebol', 'amor', 'mudar', 'mudarsenha', 'trocar',
    'acesso', 'entrar', 'login', 'usuario', 'user', 'root', 'teste', 'test',
    'segredo', 'secret', 'welcome', 'bemvindo', 'dragon', 'monkey', 'master',
    'assessor', 'assessoria', 'financeiro', 'dinheiro',
  ]);
  const SEQUENCIAS = [
    'abcdefghijklmnopqrstuvwxyz',
    '01234567890',
    'qwertyuiop', 'asdfghjkl', 'zxcvbnm',
  ];

  // A palavra por trás da senha, de dois jeitos: só as letras
  // ("Senha123!" -> "senha") e com as trocas óbvias desfeitas depois de
  // tirar números e pontuação das pontas ("S3nh@123" -> "senha").
  function nucleos(senha) {
    const minuscula = senha.toLowerCase();
    const soLetras = minuscula.replace(/[^a-z]/g, '');
    const semPontas = minuscula.replace(/^[\d\s.,!?#*_+=~-]+/, '').replace(/[\d\s.,!?#*_+=~-]+$/, '');
    const semTrocas = semPontas
      .replace(/[@4]/g, 'a').replace(/3/g, 'e').replace(/[1!|]/g, 'i')
      .replace(/0/g, 'o').replace(/[$5]/g, 's').replace(/7/g, 't')
      .replace(/[^a-z]/g, '');
    return [soLetras, semTrocas];
  }

  function temSequencia(senha) {
    const s = senha.toLowerCase();
    for (let i = 0; i + 4 <= s.length; i++) {
      const trecho = s.slice(i, i + 4);
      const invertido = [...trecho].reverse().join('');
      if (SEQUENCIAS.some((seq) => seq.includes(trecho) || seq.includes(invertido))) return true;
    }
    return false;
  }

  function avaliarSenha(senha, usuario) {
    const tamanho = [...senha].length;
    const tipos = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(senha)).length;
    const distintos = new Set(senha.toLowerCase()).size;

    const comum = nucleos(senha).some((p) => SENHAS_COMUNS.has(p)) || (/^\d+$/.test(senha) && tamanho < 12);
    const temUsuario = usuario.length >= 3 && senha.toLowerCase().includes(usuario.toLowerCase());
    const sequencia = temSequencia(senha);
    const repeticao = /(.)\1\1/.test(senha);

    let pontos = 0;
    if (tamanho >= 8) pontos++;
    if (tamanho >= 12) pontos++;
    if (tamanho >= 16) pontos++;
    if (tamanho >= 20) pontos++;
    if (tipos >= 2) pontos++;
    if (tipos >= 3) pontos++;
    if (tipos >= 4) pontos++;
    if (sequencia) pontos--;
    if (repeticao) pontos--;
    if (temUsuario) pontos -= 2;

    let nivel = pontos <= 1 ? 1 : pontos <= 3 ? 2 : pontos === 4 ? 3 : 4;
    if (tamanho < 8 || comum || distintos < 4) nivel = 1;
    else if (tamanho < 10) nivel = Math.min(nivel, 2);
    else if (tamanho < 12) nivel = Math.min(nivel, 3);

    let dica;
    if (tamanho < 8) dica = 'Use pelo menos 8 caracteres.';
    else if (comum) dica = 'É uma senha muito comum, fácil de adivinhar.';
    else if (temUsuario) dica = 'Evite usar o nome de usuário na senha.';
    else if (distintos < 4 || repeticao) dica = 'Evite repetir o mesmo caractere.';
    else if (sequencia) dica = 'Evite sequências como 1234 ou abcd.';
    else if (nivel === 4) dica = 'Ótima senha.';
    else if (tamanho < 12) dica = 'Senhas com 12 caracteres ou mais são bem mais seguras.';
    else if (tipos < 3) dica = 'Misture maiúsculas, números ou símbolos.';
    else dica = 'Quase lá: alguns caracteres a mais e ela fica forte.';

    return { nivel, dica };
  }

  const ROTULOS = ['Força da senha', 'Fraca', 'Razoável', 'Boa', 'Forte'];

  function mostrarForca() {
    const senha = els.senha.value;
    const { nivel, dica } = senha
      ? avaliarSenha(senha, els.usuario.value.trim())
      : { nivel: 0, dica: '' };
    els.forca.dataset.nivel = String(nivel);
    // texto novo entra subindo de leve; o que não mudou fica parado
    if (els.forcaRotulo.textContent !== ROTULOS[nivel]) {
      els.forcaRotulo.textContent = ROTULOS[nivel];
      animar(els.forcaRotulo, 'entrar');
    }
    if (els.forcaDica.textContent !== dica) {
      els.forcaDica.textContent = dica;
      if (dica) animar(els.forcaDica, 'entrar', { delay: 40 });
    }
  }

  /* ---------------------------------------------- senha: mostrar e caps lock */
  els.mostrar.addEventListener('click', () => {
    const visivel = els.senha.type === 'text';
    els.senha.type = visivel ? 'password' : 'text';
    els.mostrar.setAttribute('aria-pressed', String(!visivel));
    els.mostrar.setAttribute('aria-label', visivel ? 'Mostrar senha' : 'Ocultar senha');
    els.mostrar.innerHTML = icon(visivel ? 'eye' : 'eye-off', 'login__eye-in');
    els.senha.focus();
  });

  function conferirCaps(evento) {
    if (typeof evento.getModifierState === 'function') {
      els.caps.hidden = !evento.getModifierState('CapsLock');
    }
  }
  els.senha.addEventListener('keyup', conferirCaps);
  els.senha.addEventListener('keydown', conferirCaps);
  els.senha.addEventListener('blur', () => { els.caps.hidden = true; });

  /* ---------------------------------------------- envio */
  function carregando(sim) {
    els.entrar.disabled = sim;
    els.entrar.classList.toggle('is-loading', sim);
    els.entrar.setAttribute('aria-busy', String(sim));
    els.rotulo.textContent = sim ? 'Entrando…' : 'Entrar';
  }

  els.form.addEventListener('submit', async (evento) => {
    evento.preventDefault();
    erroGeral('');

    const usuario = els.usuario.value.trim();
    const senha = els.senha.value;
    let primeiroInvalido = null;

    if (!usuario) {
      erroNoCampo(els.usuario, els.erroUsuario, 'Informe o usuário.');
      primeiroInvalido = els.usuario;
    }
    if (!senha) {
      erroNoCampo(els.senha, els.erroSenha, 'Informe a senha.');
      primeiroInvalido ??= els.senha;
    }
    if (primeiroInvalido) { primeiroInvalido.focus(); return; }

    carregando(true);
    let entrou = false;
    try {
      const resposta = await fetch(API_BASE + '/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ usuario, senha }),
      });

      if (resposta.ok) {
        // um instante de "Tudo certo" com o check, e segue para o app
        entrou = true;
        els.entrar.classList.remove('is-loading');
        els.rotulo.textContent = 'Tudo certo';
        const seta = els.entrar.querySelector('[data-icon]');
        if (seta) {
          seta.innerHTML = icon('check');
          animar(seta.firstElementChild, 'pop');
        }
        setTimeout(irParaDestino, 380);
        return;
      }

      let detalhe = '';
      try { detalhe = (await resposta.json()).detail; } catch { /* corpo vazio */ }

      if (resposta.status === 401) {
        erroGeral('Usuário ou senha incorretos. Confira e tente de novo.');
        animar(els.form, 'tremer');
        els.senha.select();
        els.senha.focus();
      } else if (resposta.status === 429) {
        erroGeral(detalhe || 'Muitas tentativas seguidas. Aguarde alguns minutos.');
      } else {
        erroGeral(typeof detalhe === 'string' && detalhe ? detalhe : `O servidor respondeu com erro (${resposta.status}).`);
      }
    } catch {
      erroGeral('Não foi possível falar com o servidor. Verifique sua conexão e tente de novo.');
    } finally {
      if (!entrou) carregando(false);   // entrou: o botão fica em "Tudo certo" até trocar de página
    }
  });

  /* ---------------------------------------------- já entrou? */
  lerSessao().then((sessao) => {
    if (!sessao) return;
    if (sessao.autenticado) {
      irParaDestino();
    } else if (!sessao.protegido) {
      els.avisoLocal.hidden = false;
    }
  });

  els.usuario.focus();
})();
