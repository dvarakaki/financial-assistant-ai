// Painel financeiro: os números do mês num lugar só.
//
// Tudo vem de GET /financeiro/painel?mes=AAAA-MM (app/painel.py), calculado
// direto dos lançamentos, das metas de economia e dos limites de gasto. Aqui
// só há desenho. Nomes de categoria, de metas e descrições são dados do
// usuário: entram por textContent, nunca por innerHTML.
(function () {
  'use strict';

  const { api, icon, pintarIcones, parametros, gravarParametros } = window.UI;
  const BRL = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
  const PCT = new Intl.NumberFormat('pt-BR', { style: 'percent', maximumFractionDigits: 0 });
  const MESES_CURTOS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];
  const CHAVE_DA_PERGUNTA = 'assessoria_pergunta';
  const MES_VALIDO = /^(19|20)\d{2}-(0[1-9]|1[0-2])$/;

  // Exemplos que abrem a conversa já escritos (a pessoa ajusta e envia).
  const EXEMPLOS_DE_META = [
    'Quero juntar R$ 5.000 para uma viagem em 10 meses',
    'Quero comprar um notebook de R$ 4.000, vamos fazer uma meta?',
  ];
  const EXEMPLOS_DE_LIMITE = [
    'Quero gastar no máximo R$ 800 com comida por mês',
    'Meu limite de gastos do mês é R$ 3.000',
  ];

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

  function comIcone(nome, classe) {
    const el = no('span', classe);
    el.innerHTML = icon(nome);
    return el;
  }

  function diaCurto(iso) {
    const [, mes, dia] = iso.split('-');
    return `${dia}/${mes}`;
  }

  // "2027-06" ou "2027-06-30" -> "jun/2027"
  function mesCurto(iso) {
    const [ano, mes] = iso.split('-');
    return `${MESES_CURTOS[Number(mes) - 1]}/${ano}`;
  }

  function somarMeses(mes, n) {
    const [ano, m] = mes.split('-').map(Number);
    const total = ano * 12 + (m - 1) + n;
    return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, '0')}`;
  }

  function plural(n, um, varios) {
    return `${n} ${n === 1 ? um : varios}`;
  }

  const centavos = (v) => Math.round(v * 100) / 100;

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
    desenharKpis(d);
    desenharRitmo(d);
    desenharMetas(d);
    desenharLimites(d);
    desenharCategorias(d);
    desenharGastos(d);
    desenharRecentes(d);
    desenharGraficos(d);
    // as barras crescem de novo a cada mês que chega
    painel.classList.remove('is-entrando');
    void painel.offsetWidth;
    painel.classList.add('is-entrando');
  }

  function desenharPeriodo(d) {
    $('mes-valor').textContent = d.rotulo;
    $('mes-trecho').textContent = d.atual
      ? `Mês em curso · dia ${d.dias_decorridos} de ${d.dias_no_mes}`
      : 'Mês fechado';
    const primeiro = d.historico.primeiro_mes;
    $('mes-anterior').disabled = !primeiro || d.mes <= primeiro;
    $('mes-seguinte').disabled = d.mes >= d.mes_atual;
    $('mes-atual').hidden = d.atual;
    $('saldo-historico').textContent = BRL.format(d.historico.saldo);
    document.title = `Painel de ${d.rotulo} · AssessorIA`;
  }

  /* ---- os quatro números ---- */

  // Chip com a variação contra o mesmo trecho do mês anterior. `bomSubir`
  // diz se subir é boa notícia (entradas, saldo) ou má (gastos).
  function pintarDelta(el, atual, anterior, bomSubir, trecho) {
    el.className = 'delta';
    el.innerHTML = '';
    const diferenca = centavos(atual - anterior);
    if (anterior === 0 && atual === 0) { el.hidden = true; return; }
    if (Math.abs(diferenca) < 0.01) {
      el.append(no('span', null, `Igual a ${trecho}`));
      el.hidden = false;
      return;
    }
    if (anterior <= 0) { el.hidden = true; return; }
    const subiu = diferenca > 0;
    const bom = subiu === bomSubir;
    el.classList.add(bom ? 'delta--bom' : 'delta--ruim');
    el.innerHTML = icon(subiu ? 'trending-up' : 'trending-down');
    el.append(no('span', null, `${subiu ? '+' : '−'}${PCT.format(Math.abs(diferenca) / anterior)}`),
      no('span', 'delta__contexto', `vs ${trecho}`));
    el.title = `${BRL.format(Math.abs(diferenca))} ${subiu ? 'a mais' : 'a menos'} que em ${trecho}`;
    el.hidden = false;
  }

  function desenharKpis(d) {
    const ant = d.anterior;

    $('kpi-entradas').textContent = BRL.format(d.entradas);
    pintarDelta($('kpi-entradas-delta'), d.entradas, ant.entradas, true, ant.trecho);
    $('kpi-entradas-nota').textContent = ant.entradas > 0
      ? `${BRL.format(ant.entradas)} em ${ant.trecho}`
      : `Nada entrou em ${ant.trecho}`;

    $('kpi-saidas-rotulo').textContent = d.atual ? 'Gastos até hoje' : `Gastos de ${d.nome_do_mes}`;
    $('kpi-saidas').textContent = BRL.format(d.saidas);
    pintarDelta($('kpi-saidas-delta'), d.saidas, ant.saidas, false, ant.trecho);
    $('kpi-saidas-nota').textContent = ant.saidas > 0
      ? `${BRL.format(ant.saidas)} em ${ant.trecho}`
      : `Nenhum gasto em ${ant.trecho}`;

    const sobrou = d.saldo >= 0;
    $('kpi-saldo-rotulo').textContent = sobrou ? 'Sobrou no mês' : 'Faltou no mês';
    $('kpi-saldo').textContent = BRL.format(Math.abs(d.saldo));
    $('kpi-saldo').classList.toggle('kpi__valor--negativo', !sobrou);
    const saldoAnterior = centavos(ant.entradas - ant.saidas);
    pintarDelta($('kpi-saldo-delta'), d.saldo, saldoAnterior, true, ant.trecho);
    let nota;
    if (d.entradas === 0 && d.saidas === 0) nota = 'Sem lançamentos neste mês';
    else if (!sobrou) nota = 'Os gastos passaram das entradas';
    else if (d.taxa_de_economia != null) nota = `${PCT.format(d.taxa_de_economia)} do que entrou ficou com você`;
    else nota = 'Entradas menos gastos';
    $('kpi-saldo-nota').textContent = nota;

    const r = d.metas_resumo;
    $('kpi-metas-rotulo').textContent = d.atual ? 'Guardado neste mês' : `Guardado em ${d.nome_do_mes}`;
    $('kpi-metas').textContent = BRL.format(r.guardado_no_mes);
    const notaMetas = $('kpi-metas-nota');
    notaMetas.innerHTML = '';
    if (r.ativas > 0) {
      notaMetas.textContent = `Total nas metas: ${BRL.format(r.guardado)} de ${BRL.format(r.valor_alvo)} (${plural(r.ativas, 'meta ativa', 'metas ativas')})`;
    } else {
      notaMetas.append('Nenhuma meta ativa. ');
      // rola até a seção sem mexer no endereço (ui.js mascara a URL)
      const link = no('a', null, 'Criar com o assessor');
      link.href = '#titulo-objetivos';
      link.addEventListener('click', (evento) => {
        evento.preventDefault();
        const secao = document.querySelector('.objetivos');
        const suave = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        secao.scrollIntoView({ behavior: suave ? 'smooth' : 'auto', block: 'start' });
        secao.querySelector('.sugestao')?.focus({ preventScroll: true });
      });
      notaMetas.appendChild(link);
    }
  }

  /* ---- ritmo do mês ---- */
  function desenharRitmo(d) {
    $('ritmo-sub').textContent = plural(d.lancamentos, 'lançamento', 'lançamentos');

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

    const lista = $('ritmo-lista');
    lista.innerHTML = '';
    const item = (rotulo, valor, detalhe) => {
      const linha = no('div', 'ritmo__item');
      const dd = no('dd', 'ritmo__valor');
      dd.append(valor);
      if (detalhe) dd.append(no('span', 'ritmo__detalhe', detalhe));
      linha.append(no('dt', 'ritmo__rotulo', rotulo), dd);
      lista.appendChild(linha);
    };
    if (d.saidas === 0) {
      item('Gastos', d.atual ? 'Nenhum até agora' : 'Nenhum no mês');
    } else {
      item('Média por dia', BRL.format(d.media_diaria),
        d.atual ? `em ${plural(d.dias_decorridos, 'dia', 'dias')}` : `em ${d.dias_no_mes} dias`);
      if (d.projecao != null) {
        item('Projeção do mês', BRL.format(d.projecao), `se o resto for como ${d.anterior.nome_do_mes}`);
      }
      if (d.maior_dia) item('Dia mais caro', diaCurto(d.maior_dia.dia), BRL.format(d.maior_dia.valor));
    }
    const total = d.limites.find((l) => !l.categoria);
    if (total) {
      item('Limite do mês', BRL.format(total.limite),
        total.status === 'estourou' ? `passou ${BRL.format(total.passou)}` : `restam ${BRL.format(total.restante)}`);
    }
    if (d.entradas === 0 && d.saidas > 0) item('Entradas', 'Nenhuma registrada');
  }

  /* ---- metas e limites ---- */
  function vazioComExemplos(lista, texto, exemplos) {
    const li = no('li', 'objetivos__vazio');
    li.append(no('p', null, texto));
    const chips = no('div', 'sugestoes');
    exemplos.forEach((exemplo) => {
      const botao = no('button', 'sugestao');
      botao.type = 'button';
      botao.title = 'Abrir a conversa com este pedido escrito';
      botao.innerHTML = icon('message');
      botao.append(no('span', null, `“${exemplo}”`));
      botao.addEventListener('click', () => perguntarAoAssessor(exemplo));
      chips.appendChild(botao);
    });
    li.appendChild(chips);
    lista.appendChild(li);
  }

  function badge(texto, tipo) {
    const el = no('span', `badge${tipo ? ` badge--${tipo}` : ''}`);
    el.append(no('span', 'badge__dot'), texto);
    return el;
  }

  // Uma linha sobre o caminho até a meta, com os números do servidor.
  function planoDaMeta(m, d) {
    if (m.status === 'concluida') return d.atual ? 'Concluída neste mês.' : `Concluída em ${d.nome_do_mes}.`;
    if (m.atingida) return 'Valor completo: já dá para usar o dinheiro.';
    if (m.prazo_vencido) return `O prazo venceu em ${m.prazo.split('-').reverse().join('/')}.`;
    const partes = [];
    if (m.aporte_mensal) {
      partes.push(`Guardando ${BRL.format(m.aporte_mensal)}/mês` +
        (m.previsao_com_o_aporte_mensal ? ` · chega em ${mesCurto(m.previsao_com_o_aporte_mensal)}` : ''));
    }
    if (m.prazo && m.por_mes_para_cumprir_o_prazo) {
      partes.push(`${BRL.format(m.por_mes_para_cumprir_o_prazo)}/mês para ${mesCurto(m.prazo)}`);
    }
    if (!partes.length && m.simulacoes?.length) {
      const [a, b] = [m.simulacoes.find((s) => s.meses === 6), m.simulacoes.find((s) => s.meses === 12)];
      if (a && b) partes.push(`${BRL.format(a.por_mes)}/mês em 6 meses ou ${BRL.format(b.por_mes)} em 12`);
    }
    return partes.join(' · ');
  }

  function desenharMetas(d) {
    const lista = $('metas');
    lista.innerHTML = '';
    const ativas = d.metas.filter((m) => m.status === 'ativa').length;
    $('metas-sub').textContent = d.metas.length ? plural(ativas, 'ativa', 'ativas') : '';
    if (!d.metas.length) {
      vazioComExemplos(lista, 'Nenhuma meta de economia ainda. Peça ao assessor, por exemplo:', EXEMPLOS_DE_META);
      return;
    }
    d.metas.forEach((m, i) => {
      const li = no('li', 'objetivo');
      const botao = no('button', 'objetivo__linha');
      botao.type = 'button';
      botao.title = `Perguntar ao assessor sobre a meta “${m.titulo}”`;

      const topo = no('span', 'objetivo__topo');
      topo.append(no('span', 'objetivo__nome', m.titulo));
      if (m.status === 'concluida') topo.append(badge('Concluída', 'ok'));
      else if (m.atingida) topo.append(badge('Atingida', 'ok'));
      else if (m.prazo_vencido) topo.append(badge('Prazo vencido', 'danger'));
      else if (m.aporte_mensal_cumpre_o_prazo === false) topo.append(badge('Ritmo abaixo do prazo', 'warn'));
      topo.append(no('span', 'objetivo__pct', `${Math.round(m.percentual)}%`));

      const trilho = no('span', 'progresso');
      trilho.setAttribute('role', 'progressbar');
      trilho.setAttribute('aria-valuemin', '0');
      trilho.setAttribute('aria-valuemax', '100');
      trilho.setAttribute('aria-valuenow', String(Math.round(m.percentual)));
      trilho.setAttribute('aria-label', `${m.titulo}: ${Math.round(m.percentual)}% guardado`);
      const barra = no('span', `progresso__barra${m.atingida ? ' is-completa' : ''}`);
      barra.style.setProperty('--v', String(Math.min(m.percentual / 100, 1)));
      barra.style.setProperty('--i', String(i));
      trilho.appendChild(barra);

      const numeros = no('span', 'objetivo__numeros');
      numeros.append(no('strong', null, BRL.format(m.guardado)), ` de ${BRL.format(m.valor_alvo)}`);
      if (m.falta > 0) numeros.append(no('span', 'objetivo__falta', ` · faltam ${BRL.format(m.falta)}`));

      botao.append(topo, trilho, numeros);
      const plano = planoDaMeta(m, d);
      if (plano) botao.append(no('span', 'objetivo__nota', plano));
      if (m.guardado_no_mes) {
        const sinal = m.guardado_no_mes > 0 ? '+' : '−';
        botao.append(no('span', `objetivo__mes${m.guardado_no_mes < 0 ? ' is-negativo' : ''}`,
          `${sinal}${BRL.format(Math.abs(m.guardado_no_mes))} ${d.atual ? 'neste mês' : `em ${d.nome_do_mes}`}`));
      }
      botao.addEventListener('click', () => {
        perguntarAoAssessor(`Como está minha meta “${m.titulo}”? Quanto falta e quando eu chego lá?`);
      });
      li.appendChild(botao);
      lista.appendChild(li);
    });
  }

  const STATUS_DO_LIMITE = {
    ok: ['Dentro', 'ok'],
    atencao: ['Atenção', 'warn'],
    estourou: ['Estourou', 'danger'],
  };

  function notaDoLimite(l, d) {
    if (l.status === 'estourou') return `Passou ${BRL.format(l.passou)} do limite.`;
    if (!d.atual) return `Fechou com ${BRL.format(l.restante)} de folga.`;
    const partes = [`Restam ${BRL.format(l.restante)}`];
    if (l.pode_gastar_por_dia != null) partes.push(`${BRL.format(l.pode_gastar_por_dia)} por dia até o fim do mês`);
    let texto = partes.join(' · ');
    if (l.acima_do_ritmo) texto += `. Acima do ritmo: o esperado até hoje era ${BRL.format(l.no_ritmo_ate_hoje)}.`;
    return texto;
  }

  function desenharLimites(d) {
    const lista = $('limites');
    lista.innerHTML = '';
    const estourados = d.limites.filter((l) => l.status === 'estourou').length;
    $('limites-sub').textContent = d.limites.length
      ? (estourados ? plural(estourados, 'estourado', 'estourados') : `${d.limites.length} ${d.limites.length === 1 ? 'limite' : 'limites'}`)
      : '';
    $('limites-dica').hidden = !(d.atual && d.limites.length);
    if (!d.limites.length) {
      vazioComExemplos(lista, d.atual
        ? 'Nenhum limite de gasto definido. Peça ao assessor, por exemplo:'
        : `Nenhum limite valia em ${d.nome_do_mes}. Para definir um, peça ao assessor:`, EXEMPLOS_DE_LIMITE);
      return;
    }
    d.limites.forEach((l, i) => {
      const [texto, tipo] = STATUS_DO_LIMITE[l.status] || STATUS_DO_LIMITE.ok;
      const li = no('li', `objetivo limite limite--${l.status}`);
      const botao = no('button', 'objetivo__linha');
      botao.type = 'button';
      botao.title = `Perguntar ao assessor sobre o limite de ${l.nome.toLowerCase()}`;

      const topo = no('span', 'objetivo__topo');
      topo.append(no('span', 'objetivo__nome', l.nome), badge(texto, tipo),
        no('span', 'objetivo__pct', `${Math.round(l.percentual)}%`));

      const trilho = no('span', 'progresso');
      trilho.setAttribute('role', 'progressbar');
      trilho.setAttribute('aria-valuemin', '0');
      trilho.setAttribute('aria-valuemax', '100');
      trilho.setAttribute('aria-valuenow', String(Math.min(Math.round(l.percentual), 100)));
      trilho.setAttribute('aria-label', `${l.nome}: ${Math.round(l.percentual)}% do limite usado`);
      const barra = no('span', 'progresso__barra');
      barra.style.setProperty('--v', String(Math.min(l.percentual / 100, 1)));
      barra.style.setProperty('--i', String(i));
      trilho.appendChild(barra);
      if (l.no_ritmo_ate_hoje != null && l.status !== 'estourou') {
        const marca = no('span', 'progresso__marca');
        marca.style.setProperty('--r', String(Math.min(l.no_ritmo_ate_hoje / l.limite, 1)));
        marca.title = `Até hoje, caberia gastar ${BRL.format(l.no_ritmo_ate_hoje)}`;
        trilho.appendChild(marca);
      }

      const numeros = no('span', 'objetivo__numeros');
      numeros.append(no('strong', null, BRL.format(l.gasto)), ` de ${BRL.format(l.limite)}${l.categoria ? '' : ' no mês'}`);

      botao.append(topo, trilho, numeros, no('span', 'objetivo__nota', notaDoLimite(l, d)));
      botao.addEventListener('click', () => {
        perguntarAoAssessor(l.categoria
          ? `Como está meu limite de gastos com ${l.nome.toLowerCase()} em ${d.rotulo}?`
          : `Como está meu limite de gastos do mês em ${d.rotulo}?`);
      });
      li.appendChild(botao);
      lista.appendChild(li);
    });
  }

  /* ---- categorias, maiores gastos, recentes ---- */
  function vazio(texto) {
    const p = no('p', 'bloco__vazio');
    p.append(texto, ' ');
    const link = no('a', null, 'Registre pela conversa');
    link.href = 'index.html#nova';
    p.append(link, ', por exemplo: “gastei 32 reais no almoço”.');
    return p;
  }

  function comparacaoDaCategoria(c, trecho) {
    if (!c.anterior) return null;
    const diferenca = centavos(c.valor - c.anterior);
    if (Math.abs(diferenca) < 0.01) return no('span', 'categoria__delta', `igual a ${trecho}`);
    const subiu = diferenca > 0;
    const el = no('span', `categoria__delta ${subiu ? 'is-alta' : 'is-baixa'}`,
      `${subiu ? '+' : '−'}${PCT.format(Math.abs(diferenca) / c.anterior)}`);
    el.title = `${BRL.format(c.anterior)} em ${trecho}`;
    return el;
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
    const maior = Math.max(...d.categorias.map((c) => Math.max(c.valor, c.limite?.limite || 0))) || 1;
    d.categorias.forEach((c, i) => {
      const demais = Array.isArray(c.categorias);
      const item = no('li', `categoria${demais ? ' categoria--demais' : ''}`);
      const botao = no('button', 'categoria__linha');
      botao.type = 'button';
      const assunto = demais ? c.categorias.join(', ').toLowerCase() : c.nome.toLowerCase();
      botao.title = `Perguntar ao assessor sobre ${demais ? 'essas categorias' : c.nome}`;
      botao.setAttribute('aria-label',
        `${c.nome}: ${BRL.format(c.valor)}, ${PCT.format(c.parte)} dos gastos, ${plural(c.lancamentos, 'lançamento', 'lançamentos')}` +
        (c.limite ? `, ${Math.round(c.limite.percentual)}% do limite de ${BRL.format(c.limite.limite)}` : '') +
        '. Perguntar ao assessor.');
      const trilho = no('span', 'categoria__trilho');
      trilho.setAttribute('aria-hidden', 'true');
      const barra = no('span', `categoria__barra${c.limite?.status === 'estourou' ? ' is-estourou' : ''}`);
      barra.style.setProperty('--v', String(c.valor / maior));
      barra.style.setProperty('--i', String(i));
      trilho.appendChild(barra);
      if (c.limite) {
        const marca = no('span', 'categoria__limite');
        marca.style.setProperty('--l', String(c.limite.limite / maior));
        trilho.appendChild(marca);
      }
      const meta = no('span', 'categoria__meta');
      meta.append(demais
        ? `${PCT.format(c.parte)} · ${plural(c.categorias.length, 'categoria', 'categorias')}`
        : `${PCT.format(c.parte)} dos gastos · ${plural(c.lancamentos, 'lançamento', 'lançamentos')}`);
      if (c.limite) meta.append(` · ${Math.round(c.limite.percentual)}% do limite`);
      const delta = comparacaoDaCategoria(c, d.anterior.trecho);
      const valor = no('span', 'categoria__valor');
      if (delta) valor.append(delta);
      valor.append(BRL.format(c.valor));
      botao.append(no('span', 'categoria__nome', c.nome), valor, trilho, meta);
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
    const gastos = d.categorias.reduce((n, c) => n + c.lancamentos, 0);
    $('gastos-sub').textContent = d.maiores_gastos.length ? plural(gastos, 'gasto no mês', 'gastos no mês') : '';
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
      const parte = d.saidas > 0 ? g.valor / d.saidas : 0;
      const valor = no('span', 'gasto__valor', BRL.format(g.valor));
      const fatia = no('span', 'gasto__parte', `${PCT.format(parte)} do mês`);
      const lado = no('span', 'gasto__lado');
      lado.append(valor, fatia);
      item.append(posicao, textos, lado);
      lista.appendChild(item);
    });
  }

  function desenharRecentes(d) {
    const lista = $('recentes');
    lista.innerHTML = '';
    lista.parentElement.querySelector('.bloco__vazio')?.remove();
    const recentes = d.ultimos_lancamentos || [];
    $('recentes-sub').textContent = recentes.length
      ? (d.lancamentos > recentes.length ? `${recentes.length} de ${d.lancamentos}` : plural(d.lancamentos, 'lançamento', 'lançamentos'))
      : '';
    if (!recentes.length) {
      lista.after(vazio('As entradas e os gastos do mês aparecem aqui.'));
      return;
    }
    recentes.forEach((l) => {
      const entrada = l.tipo === 'entradas';
      const item = no('li', `recente ${entrada ? 'recente--entrada' : 'recente--saida'}`);
      const icone = comIcone(entrada ? 'arrow-down-left' : 'arrow-up-right', 'recente__icone');
      icone.setAttribute('aria-hidden', 'true');
      const textos = no('span', 'recente__textos');
      textos.append(no('span', 'recente__nome', l.descricao),
        no('span', 'recente__meta', [l.categoria, l.forma].filter(Boolean).join(' · ')));
      const valor = no('span', 'recente__valor', `${entrada ? '+' : '−'}${BRL.format(l.valor)}`);
      valor.setAttribute('aria-label', `${entrada ? 'Entrada' : 'Gasto'} de ${BRL.format(l.valor)}`);
      const lado = no('span', 'recente__lado');
      lado.append(valor, no('span', 'recente__dia', diaCurto(l.dia)));
      item.append(icone, textos, lado);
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
