/* =========================================================
   Tela de entrada: "Entrar" (POST /auth/login) e "Criar conta"
   (POST /auth/cadastro). O servidor responde com um cookie HttpOnly;
   esta tela nunca guarda a senha.
   ========================================================= */
(function () {
  'use strict';

  const { API_BASE, icon, lerSessao, animar, parametros } = window.UI;

  const $ = (id) => document.getElementById(id);
  const els = {
    form: $('form-login'),
    modos: $('modos'),
    titulo: $('titulo'),
    subtitulo: $('subtitulo'),
    nome: $('nome'),
    email: $('email'),
    senha: $('senha'),
    convite: $('convite'),
    campoConvite: $('campo-convite'),
    erroNome: $('erro-nome'),
    erroEmail: $('erro-email'),
    erroSenha: $('erro-senha'),
    erroConvite: $('erro-convite'),
    erroGeral: $('erro-geral'),
    erroGeralTexto: $('erro-geral-texto'),
    entrar: $('entrar'),
    rotulo: document.querySelector('.login__submit-label'),
    mostrar: $('mostrar-senha'),
    caps: $('caps'),
    forca: $('forca'),
    forcaRotulo: $('forca-rotulo'),
    forcaDica: $('forca-dica'),
    troca: $('troca'),
    trocaTexto: $('troca-texto'),
    trocaBotao: $('troca-botao'),
  };

  const TEXTOS = {
    entrar: {
      titulo: 'Entrar',
      subtitulo: 'Use o e-mail e a senha da sua conta.',
      botao: 'Entrar',
      enviando: 'Entrando…',
      troca: 'Ainda não tem conta?',
      trocaBotao: 'Criar conta',
    },
    cadastro: {
      titulo: 'Criar conta',
      subtitulo: 'Seu assessor começa do zero, só com os seus dados.',
      botao: 'Criar conta',
      enviando: 'Criando conta…',
      troca: 'Já tem conta?',
      trocaBotao: 'Entrar',
    },
  };

  let modo = 'entrar';
  let cadastro = { aberto: true, convite: false };

  // Para onde voltar depois de entrar. Só caminhos deste site: nada de
  // "//outro-site" ou "https://..." (evita redirecionamento aberto).
  function destino() {
    const next = parametros().get('next') || '';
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

  /* ---------------------------------------------- modo: entrar ou criar conta */
  function trocarModo(novo, { focar = true } = {}) {
    if (novo === 'cadastro' && !cadastro.aberto) novo = 'entrar';
    modo = novo;
    const t = TEXTOS[modo];
    const criando = modo === 'cadastro';

    els.titulo.textContent = t.titulo;
    els.subtitulo.textContent = t.subtitulo;
    els.rotulo.textContent = t.botao;
    els.trocaTexto.textContent = t.troca;
    els.trocaBotao.textContent = t.trocaBotao;
    document.title = `${t.titulo} · AssessorIA`;

    document.querySelectorAll('[data-so-cadastro]').forEach((el) => { el.hidden = !criando; });
    els.campoConvite.hidden = !(criando && cadastro.convite);
    els.senha.autocomplete = criando ? 'new-password' : 'current-password';
    els.nome.required = criando;
    els.convite.required = criando && cadastro.convite;

    els.modos.querySelectorAll('[data-modo]').forEach((botao, i) => {
      const ativo = botao.dataset.modo === modo;
      botao.setAttribute('aria-pressed', String(ativo));
      if (ativo) els.modos.style.setProperty('--seg', String(i));
    });

    [[els.nome, els.erroNome], [els.email, els.erroEmail], [els.senha, els.erroSenha], [els.convite, els.erroConvite]]
      .forEach(([input, caixa]) => {
        clearTimeout(esperas.get(input));
        limparCampo(input, caixa);
        if (input.value && !problema(input)) aprovar(input);   // o que já estava certo continua certo
      });
    erroGeral('');
    mostrarForca();

    // A busca da página guarda o modo: recarregar ou voltar mantém a tela.
    try {
      const estado = { ...(window.history.state || {}) };
      const params = new URLSearchParams(estado.busca || '');
      if (criando) params.set('modo', 'cadastro'); else params.delete('modo');
      const texto = params.toString();
      estado.busca = texto ? `?${texto}` : '';
      window.history.replaceState(estado, '', '/');
    } catch { /* sem history: só não lembra o modo */ }

    if (focar) (criando ? els.nome : els.email).focus();
  }

  els.modos.addEventListener('click', (evento) => {
    const botao = evento.target.closest('[data-modo]');
    if (botao && botao.dataset.modo !== modo) trocarModo(botao.dataset.modo);
  });
  els.trocaBotao.addEventListener('click', () => {
    trocarModo(modo === 'entrar' ? 'cadastro' : 'entrar');
  });

  /* ---------------------------------------------- validação enquanto digita
     As mesmas regras do envio (validar). Entrando, o e-mail só é conferido
     se tiver "@": a conta dona do servidor entra com um nome de usuário. */
  const EMAIL_VALIDO = /^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/;
  const esperas = new Map();
  const digitados = new Set();

  // O que há de errado no campo, em uma frase ('' = tudo certo).
  function problema(input) {
    const criando = modo === 'cadastro';
    const valor = input.value.trim();
    if (input === els.nome) return valor ? '' : 'Informe seu nome.';
    if (input === els.convite) return valor ? '' : 'Informe o código de convite.';
    if (input === els.email) {
      if (!valor) return 'Informe o e-mail.';
      if ((criando || valor.includes('@')) && !EMAIL_VALIDO.test(valor)) {
        return valor.includes('@')
          ? 'Falta completar o e-mail: algo como nome@exemplo.com.'
          : 'O e-mail precisa ter um @: algo como nome@exemplo.com.';
      }
      return '';
    }
    if (!input.value) return 'Informe a senha.';
    const faltam = 8 - [...input.value].length;
    if (criando && faltam > 0) return `A senha precisa ter pelo menos 8 caracteres (${faltam === 1 ? 'falta 1' : `faltam ${faltam}`}).`;
    return '';
  }

  function aprovar(input) {
    const grupo = input.closest('.input-group');
    // entrando, só o servidor sabe se a senha está certa: nada de visto nela
    if (input === els.senha && modo === 'entrar') return;
    if (grupo.classList.contains('is-ok')) return;
    grupo.classList.add('is-ok');
    const visto = grupo.querySelector('.campo-ok svg');
    if (visto) animar(visto, 'pop');
  }

  function conferir(input, caixa) {
    const texto = problema(input);
    if (texto) erroNoCampo(input, caixa, texto);
    else aprovar(input);
  }

  /* ---------------------------------------------- erros */
  function erroNoCampo(input, caixa, texto) {
    input.setAttribute('aria-invalid', 'true');
    input.closest('.input-group').classList.remove('is-ok');
    caixa.innerHTML = `${icon('alert-circle')}<span></span>`;
    caixa.querySelector('span').textContent = texto;
    caixa.hidden = false;
    animar(input.closest('.input-group'), 'tremer');
  }

  function limparCampo(input, caixa) {
    input.removeAttribute('aria-invalid');
    input.closest('.input-group').classList.remove('is-ok');
    caixa.hidden = true;
  }

  function erroGeral(texto) {
    els.erroGeralTexto.textContent = texto;
    els.erroGeral.hidden = !texto;
  }

  [[els.nome, els.erroNome], [els.email, els.erroEmail], [els.senha, els.erroSenha], [els.convite, els.erroConvite]]
    .forEach(([input, caixa]) => {
      input.addEventListener('input', () => {
        limparCampo(input, caixa);
        erroGeral('');
        if (input === els.senha || input === els.email) mostrarForca();
        // acerto aparece na hora; erro espera a pessoa parar de digitar
        clearTimeout(esperas.get(input));
        digitados.add(input);
        if (!problema(input)) aprovar(input);
        else esperas.set(input, setTimeout(() => conferir(input, caixa), 700));
      });
      // saiu do campo: confere já (se chegou a escrever algo nele)
      input.addEventListener('blur', () => {
        clearTimeout(esperas.get(input));
        if (digitados.has(input) && !input.hasAttribute('aria-invalid')) conferir(input, caixa);
      });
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

  function avaliarSenha(senha, email) {
    const tamanho = [...senha].length;
    const tipos = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(senha)).length;
    const distintos = new Set(senha.toLowerCase()).size;

    const comum = nucleos(senha).some((p) => SENHAS_COMUNS.has(p)) || (/^\d+$/.test(senha) && tamanho < 12);
    const local = email.split('@')[0];
    const temUsuario = local.length >= 3 && senha.toLowerCase().includes(local.toLowerCase());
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
    else if (temUsuario) dica = 'Evite usar o seu e-mail na senha.';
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
    if (modo !== 'cadastro') return;
    const senha = els.senha.value;
    const { nivel, dica } = senha
      ? avaliarSenha(senha, els.email.value.trim())
      : { nivel: 0, dica: 'Use 8 caracteres ou mais; uma frase curta funciona bem.' };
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
    els.rotulo.textContent = sim ? TEXTOS[modo].enviando : TEXTOS[modo].botao;
    els.modos.querySelectorAll('button').forEach((b) => { b.disabled = sim; });
    els.trocaBotao.disabled = sim;
  }

  // Confere o que dá para conferir aqui; o servidor confere tudo de novo.
  function validar() {
    const criando = modo === 'cadastro';
    const campos = [[els.email, els.erroEmail], [els.senha, els.erroSenha]];
    if (criando) campos.unshift([els.nome, els.erroNome]);
    if (criando && cadastro.convite) campos.push([els.convite, els.erroConvite]);
    let primeiro = null;
    campos.forEach(([input, caixa]) => {
      clearTimeout(esperas.get(input));
      const texto = problema(input);
      if (!texto) return;
      erroNoCampo(input, caixa, texto);
      primeiro ??= input;
    });
    if (primeiro) primeiro.focus();
    return !primeiro;
  }

  function corpoDoPedido() {
    const email = els.email.value.trim();
    const senha = els.senha.value;
    if (modo === 'entrar') return { email, senha };
    const corpo = { nome: els.nome.value.trim(), email, senha };
    if (cadastro.convite) corpo.convite = els.convite.value.trim();
    return corpo;
  }

  // Erro do servidor no campo certo (o texto vem pronto da API).
  function mostrarErroDoServidor(status, detalhe) {
    const texto = typeof detalhe === 'string' ? detalhe : '';
    if (modo === 'entrar') {
      if (status === 401) {
        erroGeral('E-mail ou senha incorretos. Confira e tente de novo.');
        animar(els.form, 'tremer');
        els.senha.select();
        els.senha.focus();
        return;
      }
    } else if (status === 409) {
      erroNoCampo(els.email, els.erroEmail, texto || 'Já existe uma conta com esse e-mail.');
      els.email.focus();
      return;
    } else if (status === 422 && texto) {
      const campo = /senha/i.test(texto) ? [els.senha, els.erroSenha]
        : /e-mail/i.test(texto) ? [els.email, els.erroEmail]
          : /nome/i.test(texto) ? [els.nome, els.erroNome] : null;
      if (campo) { erroNoCampo(...campo, texto); campo[0].focus(); return; }
    } else if (status === 403 && /convite/i.test(texto)) {
      erroNoCampo(els.convite, els.erroConvite, texto);
      els.convite.focus();
      return;
    }
    if (status === 429) erroGeral(texto || 'Muitas tentativas seguidas. Aguarde alguns minutos.');
    else erroGeral(texto || `O servidor respondeu com erro (${status}).`);
  }

  els.form.addEventListener('submit', async (evento) => {
    evento.preventDefault();
    erroGeral('');
    if (!validar()) return;

    carregando(true);
    let entrou = false;
    try {
      const resposta = await fetch(API_BASE + (modo === 'entrar' ? '/auth/login' : '/auth/cadastro'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify(corpoDoPedido()),
      });

      if (resposta.ok) {
        // um instante de "Tudo certo" com o check, e segue para o app
        entrou = true;
        els.entrar.classList.remove('is-loading');
        els.rotulo.textContent = modo === 'entrar' ? 'Tudo certo' : 'Conta criada';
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
      mostrarErroDoServidor(resposta.status, detalhe);
    } catch {
      erroGeral('Não foi possível falar com o servidor. Verifique sua conexão e tente de novo.');
    } finally {
      if (!entrou) carregando(false);   // entrou: o botão fica em "Tudo certo" até trocar de página
    }
  });

  /* ---------------------------------------------- início */
  const pedido = parametros().get('modo') === 'cadastro' ? 'cadastro' : 'entrar';
  trocarModo(pedido, { focar: false });
  els.email.focus();

  lerSessao().then((sessao) => {
    if (!sessao) return;
    if (sessao.autenticado) { irParaDestino(); return; }
    cadastro = sessao.cadastro || cadastro;
    els.modos.hidden = !cadastro.aberto;
    els.troca.hidden = !cadastro.aberto;
    // a pílula só desliza depois de aparecer na posição certa
    requestAnimationFrame(() => els.modos.classList.add('is-pronto'));
    if (modo === 'cadastro' && !cadastro.aberto) trocarModo('entrar');
    else trocarModo(modo, { focar: false });
    (modo === 'cadastro' ? els.nome : els.email).focus();
  });
})();
