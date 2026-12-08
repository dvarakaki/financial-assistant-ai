// Painel financeiro: os números do mês num lugar só.
//
// Tudo vem de GET /financeiro/painel?mes=AAAA-MM (app/painel.py), calculado
// direto dos lançamentos. Aqui só há desenho. Nomes de categoria e descrições
// são dados do usuário: entram por textContent, nunca por innerHTML.
(function () {
  'use strict';

  const { api, icon, pintarIcones, parametros, gravarParametros } = window.UI;
  const BRL = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
  const PCT = new Intl.NumberFormat('pt-BR', { style: 'percent', maximumFractionDigits: 0 });
  const CHAVE_DA_PERGUNTA = 'assessoria_pergunta';
  const MES_VALIDO = /^(19|20)\d{2}-(0[1-9]|1[0-2])$/;

  const $ = (id) => document.getElementById(id);
  const painel = $('painel');
  const aviso = $('aviso');
  let dados = null;
  let pedidoAtual = 0;

  /* ------------------------------------------------ utilidades */
  function no(tag, classe, texto) {
    const el = document.createElement(tag);
    if (classe) el.className = classe;
    if (texto != null) el.textContent = texto;
    return el;
  }

  function diaCurto(iso) {
    const [, mes, dia] = iso.split('-');
    return `${dia}/${mes}`;
  }

  function somarMeses(mes, n) {
    const [ano, m] = mes.split('-').map(Number);
    const total = ano * 12 + (m - 1) + n;
    return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, '0')}`;
  }

  function plural(n, um, varios) {
    return `${n} ${n === 1 ? um : varios}`;
  }

  // Abre uma conversa nova com a pergunta já escrita (assets/js/chat.js lê e apaga).
  function perguntarAoAssessor(texto) {
    try { sessionStorage.setItem(CHAVE_DA_PERGUNTA, texto); } catch { /* segue sem a pergunta pronta */ }
    window.location.href = 'index.html#nova';
  }

  /* ------------------------------------------------ carregar */
  async function carregar(mes) {
    const meu = ++pedidoAtual;
    painel.setAttribute('aria-busy', 'true');
    painel.classList.add('is-carregando');
    try {
      const resposta = await api(`/financeiro/painel${mes ? `?mes=${mes}` : ''}`);
      const corpo = await resposta.json().catch(() => null);
      if (!resposta.ok || !corpo) {
        throw new Error(typeof corpo?.detail === 'string' ? corpo.detail : 'Não consegui carregar o painel agora.');
      }
      if (meu !== pedidoAtual) return;
      dados = corpo;
      const params = parametros();
      if (corpo.atual) params.delete('mes'); else params.set('mes', corpo.mes);
      gravarParametros(params);
      aviso.hidden = true;
      desenhar(corpo);
    } catch (erro) {
      if (meu !== pedidoAtual) return;
      $('aviso-texto').textContent = erro.message || 'Não consegui carregar o painel agora.';
      aviso.hidden = false;
    } finally {
      if (meu === pedidoAtual) {
        painel.setAttribute('aria-busy', 'false');
        painel.classList.remove('is-carregando');
      }
    }
  }

  /* ------------------------------------------------ desenhar */
  function desenhar(d) {
    desenharPeriodo(d);
    desenharDestaque(d);
    desenharNumeros(d);
    desenharCategorias(d);
    desenharGastos(d);
    desenharGraficos(d);
    // as barras crescem de novo a cada mês que chega
    painel.classList.remove('is-entrando');
    void painel.offsetWidth;
    painel.classList.add('is-entrando');
  }

  function desenharPeriodo(d) {
    $('mes-valor').textContent = d.rotulo;
    const primeiro = d.historico.primeiro_mes;
    $('mes-anterior').disabled = !primeiro || d.mes <= primeiro;
    $('mes-seguinte').disabled = d.mes >= d.mes_atual;
    $('mes-atual').hidden = d.atual;
    $('saldo-historico').textContent = BRL.format(d.historico.saldo);
    document.title = `Painel de ${d.rotulo} · AssessorIA`;
  }

  function desenharDestaque(d) {
    $('destaque-rotulo').textContent = d.atual ? 'Gastos deste mês' : `Gastos de ${d.nome_do_mes}`;
    $('destaque-valor').textContent = BRL.format(d.saidas);

    // variação contra o mesmo trecho do mês anterior
    const variacao = $('variacao');
    const anterior = d.anterior.saidas;
    const diferenca = Math.round((d.saidas - anterior) * 100) / 100;
    variacao.className = 'variacao';
    if (d.saidas === 0 && anterior === 0) {
      variacao.hidden = true;
    } else if (anterior === 0) {
      variacao.innerHTML = '';
      variacao.append(no('span', null, `Sem gastos em ${d.anterior.trecho} para comparar`));
      variacao.hidden = false;
    } else if (Math.abs(diferenca) < 0.01) {
      variacao.innerHTML = '';
      variacao.append(no('span', null, `Igual a ${d.anterior.trecho}`));
      variacao.hidden = false;
    } else {
      const subiu = diferenca > 0;
      variacao.classList.add(subiu ? 'variacao--alta' : 'variacao--baixa');
      variacao.innerHTML = icon(subiu ? 'trending-up' : 'trending-down');
      const parte = PCT.format(Math.abs(diferenca) / anterior);
      variacao.append(no('span', null,
        `${BRL.format(Math.abs(diferenca))} ${subiu ? 'a mais' : 'a menos'} que em ${d.anterior.trecho} (${subiu ? '+' : '−'}${parte})`));
      variacao.hidden = false;
    }

    // medidor: quanto do que entrou já saiu
    const medidor = $('medidor');
    medidor.className = 'medidor';
    if (d.entradas > 0) {
      const razao = d.saidas / d.entradas;
      $('medidor-barra').style.setProperty('--v', String(Math.min(razao, 1)));
      const texto = $('medidor-texto');
      texto.innerHTML = '';
      if (razao > 1) {
        medidor.classList.add('is-estourou');
        texto.append(no('strong', null, BRL.format(d.saidas - d.entradas)), ' a mais do que entrou no mês');
      } else {
        if (razao >= 0.8) medidor.classList.add('is-atencao');
        texto.append(no('strong', null, PCT.format(razao)), ' do que entrou no mês já foi gasto');
      }
      medidor.hidden = false;
    } else {
      medidor.hidden = true;
    }

    // notas: média, projeção e o dia mais caro
    const notas = $('destaque-notas');
    notas.innerHTML = '';
    const nota = (...partes) => {
      const li = no('li');
      li.append(...partes);
      notas.appendChild(li);
    };
    if (d.saidas === 0) {
      nota(d.atual ? 'Nenhum gasto registrado neste mês até agora.' : `Nenhum gasto registrado em ${d.nome_do_mes}.`);
    } else {
      nota('Média de ', no('strong', null, BRL.format(d.media_diaria)), ' por dia',
        d.atual ? ` nos ${plural(d.dias_decorridos, 'dia', 'dias')} até hoje` : '');
      if (d.projecao != null) {
        nota(`Se o resto do mês for como ${d.anterior.nome_do_mes}, ele fecha perto de `, no('strong', null, BRL.format(d.projecao)));
      }
      if (d.maior_dia) nota('Dia mais caro: ', no('strong', null, diaCurto(d.maior_dia.dia)), ` (${BRL.format(d.maior_dia.valor)})`);
    }
    if (d.entradas === 0 && d.saidas > 0) nota('Nenhuma entrada registrada neste mês.');
  }

  function desenharNumeros(d) {
    $('entradas-valor').textContent = BRL.format(d.entradas);
    $('entradas-nota').textContent = d.anterior.entradas > 0
      ? `${BRL.format(d.anterior.entradas)} em ${d.anterior.trecho}`
      : `Nada entrou em ${d.anterior.trecho}`;

    const sobrou = d.saldo >= 0;
    $('saldo-rotulo').textContent = sobrou ? 'Sobrou no mês' : 'Faltou no mês';
    $('saldo-valor').textContent = BRL.format(Math.abs(d.saldo));
    let nota;
    if (d.entradas === 0 && d.saidas === 0) nota = 'Sem lançamentos neste mês';
    else if (!sobrou) nota = 'Os gastos passaram das entradas';
    else if (d.taxa_de_economia != null) nota = `${PCT.format(d.taxa_de_economia)} do que entrou ficou com você`;
    else nota = 'Entradas menos gastos';
    $('saldo-nota').textContent = nota;
  }

  function vazio(texto) {
    const p = no('p', 'bloco__vazio');
    p.append(texto, ' ');
    const link = no('a', null, 'Registre pela conversa');
    link.href = 'index.html#nova';
    p.append(link, ', por exemplo: “gastei 32 reais no almoço”.');
    return p;
  }

  function desenharCategorias(d) {
    const lista = $('categorias');
    lista.innerHTML = '';
    lista.parentElement.querySelector('.bloco__vazio')?.remove();
    $('categorias-sub').textContent = d.categorias.length ? `${BRL.format(d.saidas)} no total` : '';
    $('categorias-dica').hidden = d.categorias.length === 0;
    if (!d.categorias.length) {
      lista.after(vazio(d.atual ? 'Nenhum gasto neste mês ainda.' : `Nenhum gasto em ${d.nome_do_mes}.`));
      return;
    }
    const maior = d.categorias[0].valor || 1;
    d.categorias.forEach((c, i) => {
      const demais = Array.isArray(c.categorias);
      const item = no('li', `categoria${demais ? ' categoria--demais' : ''}`);
      const botao = no('button', 'categoria__linha');
      botao.type = 'button';
      const assunto = demais ? c.categorias.join(', ').toLowerCase() : c.nome.toLowerCase();
      botao.title = `Perguntar ao assessor sobre ${demais ? 'essas categorias' : c.nome}`;
      botao.setAttribute('aria-label',
        `${c.nome}: ${BRL.format(c.valor)}, ${PCT.format(c.parte)} dos gastos, ${plural(c.lancamentos, 'lançamento', 'lançamentos')}. Perguntar ao assessor.`);
      const barra = no('span', 'categoria__barra');
      barra.setAttribute('aria-hidden', 'true');
      barra.style.setProperty('--v', String(c.valor / maior));
      barra.style.setProperty('--i', String(i));
      const meta = demais
        ? `${PCT.format(c.parte)} · ${plural(c.categorias.length, 'categoria', 'categorias')}`
        : `${PCT.format(c.parte)} dos gastos · ${plural(c.lancamentos, 'lançamento', 'lançamentos')}`;
      botao.append(no('span', 'categoria__nome', c.nome), no('span', 'categoria__valor', BRL.format(c.valor)), barra,
        no('span', 'categoria__meta', meta));
      botao.addEventListener('click', () => {
        perguntarAoAssessor(`Quanto gastei com ${assunto} em ${d.rotulo}? Me mostre os lançamentos.`);
      });
      item.appendChild(botao);
      lista.appendChild(item);
    });
  }

  function desenharGastos(d) {
    const lista = $('gastos');
    lista.innerHTML = '';
    lista.parentElement.querySelector('.bloco__vazio')?.remove();
    $('gastos-sub').textContent = d.maiores_gastos.length ? plural(d.lancamentos, 'lançamento no mês', 'lançamentos no mês') : '';
    if (!d.maiores_gastos.length) {
      lista.after(vazio('Os gastos mais altos do mês aparecem aqui.'));
      return;
    }
    d.maiores_gastos.forEach((g, i) => {
      const item = no('li', 'gasto');
      const posicao = no('span', 'gasto__posicao', String(i + 1));
      posicao.setAttribute('aria-hidden', 'true');
      const textos = no('span', 'gasto__textos');
      const meta = [g.categoria, diaCurto(g.dia), g.forma].filter(Boolean).join(' · ');
      textos.append(no('span', 'gasto__nome', g.descricao), no('span', 'gasto__meta', meta));
      item.append(posicao, textos, no('span', 'gasto__valor', BRL.format(g.valor)));
      lista.appendChild(item);
    });
  }

  function cartaoVazio(titulo, texto) {
    const cartao = no('div', 'card grafico-vazio');
    cartao.append(no('span', 'grafico-vazio__titulo', titulo), no('p', 'grafico-vazio__texto', texto));
    return cartao;
  }

  function desenharGraficos(d) {
    const dia = $('grafico-dia');
    const mes = $('grafico-mes');
    const porDia = d.graficos.por_dia && window.Graficos?.criar(d.graficos.por_dia);
    const porMes = d.graficos.por_mes && window.Graficos?.criar(d.graficos.por_mes);
    dia.replaceChildren(porDia || cartaoVazio('Saídas por dia',
      'Os gastos de cada dia aparecem aqui quando houver gastos em pelo menos dois dias do mês.'));
    mes.replaceChildren(porMes || cartaoVazio('Entradas e saídas por mês',
      'A evolução aparece aqui quando houver lançamentos em pelo menos dois meses.'));
  }

  /* ------------------------------------------------ eventos */
  $('mes-anterior').addEventListener('click', () => dados && carregar(somarMeses(dados.mes, -1)));
  $('mes-seguinte').addEventListener('click', () => dados && carregar(somarMeses(dados.mes, 1)));
  $('mes-atual').addEventListener('click', () => carregar(null));
  $('tentar-de-novo').addEventListener('click', () => carregar(dados?.mes ?? mesPedido()));
  $('perguntar').addEventListener('click', (evento) => {
    if (!dados) return;
    evento.preventDefault();
    perguntarAoAssessor(`Como estão minhas finanças em ${dados.rotulo}? Onde posso economizar?`);
  });

  // ← e → trocam o mês quando o foco não está num campo de texto
  document.addEventListener('keydown', (evento) => {
    if (!dados || evento.altKey || evento.ctrlKey || evento.metaKey) return;
    if (evento.target.closest('input, textarea, select, [contenteditable="true"]')) return;
    if (evento.key === 'ArrowLeft' && !$('mes-anterior').disabled) carregar(somarMeses(dados.mes, -1));
    if (evento.key === 'ArrowRight' && !$('mes-seguinte').disabled) carregar(somarMeses(dados.mes, 1));
  });

  function mesPedido() {
    const mes = parametros().get('mes');
    return MES_VALIDO.test(mes || '') ? mes : null;
  }

  /* ------------------------------------------------ início */
  pintarIcones();
  carregar(mesPedido());
})();
