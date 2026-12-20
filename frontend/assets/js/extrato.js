// Extrato: todas as entradas e saídas, com filtros, do mais recente para o
// mais antigo, como num extrato de banco.
//
// Tudo vem de GET /financeiro/extrato (app/extrato.py), 50 por vez; os
// totais valem para o filtro inteiro. O CSV sai de /financeiro/extrato.csv
// com o mesmo filtro. Descrições e categorias são dados do usuário: entram
// por textContent, nunca por innerHTML.
(function () {
  'use strict';

  const { api, API_BASE, icon, pintarIcones, parametros, gravarParametros, toast } = window.UI;
  const BRL = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
  const NUM = new Intl.NumberFormat('pt-BR');
  const MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];
  const SEMANA = ['domingo', 'segunda-feira', 'terça-feira', 'quarta-feira', 'quinta-feira', 'sexta-feira', 'sábado'];
  const CHAVE_DA_PERGUNTA = 'assessoria_pergunta';
  const DATA_VALIDA = /^\d{4}-\d{2}-\d{2}$/;
  const TIPOS = ['', 'entradas', 'saidas'];

  const $ = (id) => document.getElementById(id);
  const raiz = $('extrato');
  const aviso = $('aviso');
  const campoPeriodo = $('periodo');
  const campoDe = $('de');
  const campoAte = $('ate');
  const campoCategoria = $('categoria');
  const campoBusca = $('busca');
  const grupoTipo = $('tipo');

  const filtros = { periodo: 'mes', de: null, ate: null, tipo: '', categoria: '', busca: '' };
  let pagina = 1;
  let carregados = [];
  const dias = new Map();       // dia -> totais do dia e saldo ao fim (vêm do servidor)
  let ultimo = null;            // a última resposta
  let pedidoAtual = 0;

  /* ------------------------------------------------ utilidades */
  function no(tag, classe, texto) {
    const el = document.createElement(tag);
    if (classe) el.className = classe;
    if (texto != null) el.textContent = texto;
    return el;
  }

  const plural = (n, um, varios) => `${NUM.format(n)} ${n === 1 ? um : varios}`;
  const dois = (n) => String(n).padStart(2, '0');
  const iso = (ano, mes, dia) => `${ano}-${dois(mes)}-${dois(dia)}`;   // mes de 1 a 12
  const ultimoDia = (ano, mes) => new Date(Date.UTC(ano, mes, 0)).getUTCDate();

  function hoje() {
    const d = new Date();
    return { ano: d.getFullYear(), mes: d.getMonth() + 1, dia: d.getDate() };
  }

  // Mês relativo ao atual: 0 = este, -1 = o passado...
  function mesRelativo(n) {
    const h = hoje();
    const total = h.ano * 12 + (h.mes - 1) + n;
    return { ano: Math.floor(total / 12), mes: (total % 12) + 1 };
  }

  function periodoPronto(nome) {
    const h = hoje();
    if (nome === 'mes') return { de: iso(h.ano, h.mes, 1), ate: iso(h.ano, h.mes, ultimoDia(h.ano, h.mes)) };
    if (nome === 'mes_passado') {
      const m = mesRelativo(-1);
      return { de: iso(m.ano, m.mes, 1), ate: iso(m.ano, m.mes, ultimoDia(m.ano, m.mes)) };
    }
    if (nome === '3meses') {
      const m = mesRelativo(-2);
      return { de: iso(m.ano, m.mes, 1), ate: iso(h.ano, h.mes, ultimoDia(h.ano, h.mes)) };
    }
    if (nome === 'ano') return { de: iso(h.ano, 1, 1), ate: iso(h.ano, 12, 31) };
    if (nome === 'tudo') return { de: null, ate: null };
    return null;
  }

  // Um de/ate que bate com um período pronto vira ele (o link do painel cai em "Este mês").
  function periodoDe(de, ate) {
    if (!de && !ate) return 'tudo';
    for (const nome of ['mes', 'mes_passado', '3meses', 'ano']) {
      const p = periodoPronto(nome);
      if (p.de === de && p.ate === ate) return nome;
    }
    return 'datas';
  }

  function dataCurta(texto) {
    const [ano, mes, dia] = texto.split('-');
    return `${dia}/${mes}/${ano}`;
  }

  function dataLonga(texto) {
    const [ano, mes, dia] = texto.split('-').map(Number);
    const semana = SEMANA[new Date(Date.UTC(ano, mes - 1, dia)).getUTCDay()];
    const anoTexto = ano !== hoje().ano ? ` de ${ano}` : '';
    return `${semana[0].toUpperCase()}${semana.slice(1)}, ${dia} de ${MESES[mes - 1]}${anoTexto}`;
  }

  function descricaoDoPeriodo() {
    const { de, ate } = filtros;
    const rotulos = { mes: 'Este mês', mes_passado: 'Mês passado', '3meses': 'Últimos 3 meses', ano: 'Este ano', tudo: 'Todo o histórico' };
    if (filtros.periodo !== 'datas') return rotulos[filtros.periodo];
    if (de && ate) return `${dataCurta(de)} a ${dataCurta(ate)}`;
    if (de) return `Desde ${dataCurta(de)}`;
    if (ate) return `Até ${dataCurta(ate)}`;
    return 'Todo o histórico';
  }

  // Abre uma conversa nova com o pedido já escrito (assets/js/chat.js lê e apaga).
  function perguntarAoAssessor(texto) {
    try { sessionStorage.setItem(CHAVE_DA_PERGUNTA, texto); } catch { /* segue sem o texto pronto */ }
    window.location.href = 'index.html#nova';
  }

  /* ------------------------------------------------ filtros <-> endereço */
  function consulta() {
    const params = new URLSearchParams();
    if (filtros.de) params.set('de', filtros.de);
    if (filtros.ate) params.set('ate', filtros.ate);
    if (filtros.tipo) params.set('tipo', filtros.tipo);
    if (filtros.categoria) params.set('categoria', filtros.categoria);
    if (filtros.busca) params.set('busca', filtros.busca);
    return params;
  }

  function lerDoEndereco() {
    const params = parametros();
    const de = params.get('de');
    const ate = params.get('ate');
    const tipo = params.get('tipo') || '';
    if (DATA_VALIDA.test(de || '') || DATA_VALIDA.test(ate || '')) {
      filtros.de = DATA_VALIDA.test(de || '') ? de : null;
      filtros.ate = DATA_VALIDA.test(ate || '') ? ate : null;
      filtros.periodo = periodoDe(filtros.de, filtros.ate);
    } else {
      const nome = params.get('periodo') === 'tudo' ? 'tudo' : 'mes';
      Object.assign(filtros, { periodo: nome }, periodoPronto(nome));
    }
    filtros.tipo = TIPOS.includes(tipo) ? tipo : '';
    filtros.categoria = (params.get('categoria') || '').slice(0, 64);
    filtros.busca = (params.get('busca') || '').slice(0, 80);
  }

  function gravarNoEndereco() {
    const params = consulta();
    if (filtros.periodo === 'tudo') params.set('periodo', 'tudo');
    gravarParametros(params);
  }

  function pintarFiltros() {
    campoPeriodo.value = filtros.periodo;
    const datas = filtros.periodo === 'datas';
    $('campo-de').hidden = !datas;
    $('campo-ate').hidden = !datas;
    campoDe.value = filtros.de || '';
    campoAte.value = filtros.ate || '';
    const indice = TIPOS.indexOf(filtros.tipo);
    grupoTipo.style.setProperty('--seg', String(indice));
    grupoTipo.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.tipo === filtros.tipo)));
    if (campoCategoria.value !== filtros.categoria) {
      garantirCategoria(filtros.categoria);
      campoCategoria.value = filtros.categoria;
    }
    if (document.activeElement !== campoBusca) campoBusca.value = filtros.busca;
    const algum = filtros.tipo || filtros.categoria || filtros.busca || filtros.periodo !== 'mes';
    $('limpar').hidden = !algum;
    const partes = [descricaoDoPeriodo()];
    if (filtros.tipo) partes.push(filtros.tipo === 'entradas' ? 'só entradas' : 'só saídas');
    if (filtros.categoria) partes.push(`categoria ${filtros.categoria}`);
    if (filtros.busca) partes.push(`com “${filtros.busca}”`);
    $('filtros-resumo').textContent = partes.join(' · ');
    const busca = consulta().toString();
    $('baixar').href = `${API_BASE}/financeiro/extrato.csv${busca ? `?${busca}` : ''}`;
  }

  // Uma categoria vinda do endereço entra na lista mesmo antes da resposta.
  function garantirCategoria(nome) {
    if (!nome) return;
    const existe = [...campoCategoria.options].some((o) => o.value.toLowerCase() === nome.toLowerCase());
    if (!existe) campoCategoria.appendChild(new Option(nome, nome));
  }

  function pintarCategorias(nomes) {
    const escolhida = filtros.categoria;
    campoCategoria.replaceChildren(new Option('Todas', ''));
    nomes.forEach((nome) => campoCategoria.appendChild(new Option(nome, nome)));
    garantirCategoria(escolhida);
    const igual = [...campoCategoria.options].find((o) => o.value.toLowerCase() === escolhida.toLowerCase());
    campoCategoria.value = igual ? igual.value : '';
  }

  /* ------------------------------------------------ carregar */
  async function carregar({ acrescentar = false } = {}) {
    const meu = ++pedidoAtual;
    if (!acrescentar) pagina = 1;
    raiz.setAttribute('aria-busy', 'true');
    raiz.classList.add('is-carregando');
    $('mais').disabled = true;
    try {
      const params = consulta();
      params.set('pagina', String(pagina));
      const resposta = await api(`/financeiro/extrato?${params}`);
      const corpo = await resposta.json().catch(() => null);
      if (!resposta.ok || !corpo) {
        throw new Error(typeof corpo?.detail === 'string' ? corpo.detail : 'Não consegui carregar o extrato agora.');
      }
      if (meu !== pedidoAtual) return;
      ultimo = corpo;
      if (!acrescentar) { carregados = []; dias.clear(); }
      carregados = carregados.concat(corpo.lancamentos);
      corpo.dias.forEach((d) => dias.set(d.dia, d));
      aviso.hidden = true;
      pintarCategorias(corpo.categorias || []);
      desenhar(corpo);
    } catch (erro) {
      if (meu !== pedidoAtual) return;
      $('aviso-texto').textContent = erro.message || 'Não consegui carregar o extrato agora.';
      aviso.hidden = false;
    } finally {
      if (meu === pedidoAtual) {
        raiz.setAttribute('aria-busy', 'false');
        raiz.classList.remove('is-carregando');
        $('mais').disabled = false;
      }
    }
  }

  /* ------------------------------------------------ desenhar */
  function desenhar(d) {
    $('total-entradas').textContent = BRL.format(d.entradas);
    $('total-saidas').textContent = BRL.format(d.saidas);
    const saldo = $('total-saldo');
    saldo.textContent = `${d.saldo < 0 ? '−' : ''}${BRL.format(Math.abs(d.saldo))}`;
    saldo.classList.toggle('kpi__valor--negativo', d.saldo < 0);
    $('total-lancamentos').textContent = NUM.format(d.total);
    $('lista-sub').textContent = descricaoDoPeriodo();

    const caixa = $('dias');
    caixa.replaceChildren();
    if (!carregados.length) {
      const vazio = no('div', 'extrato__vazio');
      const algum = filtros.tipo || filtros.categoria || filtros.busca;
      vazio.append(no('p', null, algum
        ? 'Nenhum lançamento com esses filtros.'
        : `Nenhum lançamento em “${descricaoDoPeriodo().toLowerCase()}”.`));
      if (algum) {
        const limpar = no('button', 'btn btn--secondary btn--sm', 'Limpar filtros');
        limpar.type = 'button';
        limpar.addEventListener('click', limparFiltros);
        vazio.append(limpar);
      } else {
        const p = no('p', 'extrato__dica');
        const link = no('a', null, 'Registre pela conversa');
        link.href = 'index.html#nova';
        p.append(link, ', por exemplo: “gastei 32 reais no almoço”.');
        vazio.append(p);
      }
      caixa.append(vazio);
    } else {
      let grupo = null;
      let lista = null;
      carregados.forEach((l) => {
        if (!grupo || grupo.dataset.dia !== l.dia) {
          grupo = desenharDia(l.dia);
          lista = grupo.querySelector('.movs');
          caixa.appendChild(grupo);
        }
        lista.appendChild(desenharLancamento(l));
      });
    }

    $('mostrando').textContent = d.total
      ? (carregados.length < d.total ? `Mostrando ${NUM.format(carregados.length)} de ${NUM.format(d.total)}` : plural(d.total, 'lançamento', 'lançamentos'))
      : '';
    $('mais').hidden = !d.tem_mais;
    pintarIcones();
  }

  function valorComSinal(valor) {
    if (Math.abs(valor) < 0.005) return BRL.format(0);
    return `${valor > 0 ? '+' : '−'}${BRL.format(Math.abs(valor))}`;
  }

  function desenharDia(dia) {
    const info = dias.get(dia);
    const grupo = no('section', 'dia');
    grupo.dataset.dia = dia;
    const id = `dia-${dia}`;
    grupo.setAttribute('aria-labelledby', id);
    const topo = no('header', 'dia__topo');
    const titulo = no('h3', 'dia__titulo', dataLonga(dia));
    titulo.id = id;
    const lado = no('div', 'dia__lado');
    if (info) {
      const liquido = no('span', `dia__liquido${info.liquido > 0 ? ' is-positivo' : ''}${info.liquido < 0 ? ' is-negativo' : ''}`, valorComSinal(info.liquido));
      liquido.title = `Entradas ${BRL.format(info.entradas)} · Saídas ${BRL.format(info.saidas)}${filtros.tipo || filtros.categoria || filtros.busca ? ' (com os filtros)' : ''}`;
      lado.append(liquido);
      if (info.saldo_ao_fim != null) {
        const saldo = no('span', 'dia__saldo');
        saldo.append('Saldo ao fim do dia ', no('strong', null, `${info.saldo_ao_fim < 0 ? '−' : ''}${BRL.format(Math.abs(info.saldo_ao_fim))}`));
        saldo.title = 'Todas as entradas menos todas as saídas registradas até o fim deste dia, sem os filtros';
        lado.append(saldo);
      }
    }
    topo.append(titulo, lado);
    grupo.append(topo, no('ul', 'movs'));
    return grupo;
  }

  function desenharLancamento(l) {
    const entrada = l.tipo === 'entradas';
    const item = no('li', `mov recente ${entrada ? 'recente--entrada' : 'recente--saida'}`);
    const icone = no('span', 'recente__icone');
    icone.innerHTML = icon(entrada ? 'arrow-down-left' : 'arrow-up-right');
    icone.setAttribute('aria-hidden', 'true');
    const textos = no('span', 'recente__textos');
    const meta = [l.categoria, l.forma].filter(Boolean).join(' · ');
    textos.append(no('span', 'recente__nome', l.descricao), no('span', 'recente__meta', meta));
    if (l.texto_original && l.texto_original.toLowerCase() !== l.descricao.toLowerCase()) {
      textos.title = `Como foi registrado: “${l.texto_original}”`;
    }
    const valor = no('span', 'recente__valor', `${entrada ? '+' : '−'}${BRL.format(l.valor)}`);
    valor.setAttribute('aria-label', `${entrada ? 'Entrada' : 'Saída'} de ${BRL.format(l.valor)}`);
    const lado = no('span', 'recente__lado');
    lado.append(valor, no('span', 'recente__dia', `id ${l.id}`));

    const corrigir = no('button', 'icon-btn mov__corrigir');
    corrigir.type = 'button';
    corrigir.innerHTML = icon('square-pen');
    const resumo = `${l.descricao}, ${entrada ? 'entrada' : 'saída'} de ${BRL.format(l.valor)} em ${dataCurta(l.dia)}`;
    corrigir.setAttribute('aria-label', `Editar ou apagar: ${resumo}`);
    corrigir.title = 'Editar ou apagar';
    corrigir.addEventListener('click', () => abrirJanela(l));
    item.append(icone, textos, lado, corrigir);
    return item;
  }

  /* ------------------------------------------------ criar, editar, apagar */
  const janela = $('janela-lancamento');
  const formLanc = $('form-lancamento');
  const campoValor = $('lanc-valor');
  const campoDia = $('lanc-dia');
  const campoDescricao = $('lanc-descricao');
  const campoCat = $('lanc-categoria');
  const campoForma = $('lanc-forma');
  const grupoTipoLanc = $('lanc-tipo');
  const erroLanc = $('lanc-erro');
  const botaoSalvar = $('lanc-salvar');
  const botaoExcluir = $('lanc-excluir');
  let editando = null;          // o lançamento aberto, ou null se é um novo
  let tipoLanc = 'saidas';
  let categoriasNomes = [];

  function hojeISO() { const h = hoje(); return iso(h.ano, h.mes, h.dia); }

  function marcarTipoLanc(tipo) {
    tipoLanc = tipo;
    grupoTipoLanc.style.setProperty('--seg', tipo === 'saidas' ? '0' : '1');
    grupoTipoLanc.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.tipo === tipo)));
  }

  function mostrarErro(texto) {
    erroLanc.textContent = texto || '';
    erroLanc.hidden = !texto;
  }

  // "1.234,56", "1234.56" e "32" viram número; qualquer outra coisa, NaN.
  function lerValor(texto) {
    let t = texto.trim().replace(/^R\$\s*/i, '').replace(/\s/g, '');
    if (!t) return NaN;
    if (t.includes(',')) t = t.replace(/\./g, '').replace(',', '.');
    return /^\d+(\.\d{1,2})?$/.test(t) ? Number(t) : NaN;
  }

  async function garantirCategorias() {
    if (categoriasNomes.length) return;
    try {
      const resposta = await api('/financeiro/categorias');
      const corpo = await resposta.json();
      if (resposta.ok) categoriasNomes = corpo.categorias || [];
    } catch { /* usa as que o extrato já conhece */ }
    if (!categoriasNomes.length) categoriasNomes = [...campoCategoria.options].map((o) => o.value).filter(Boolean);
  }

  async function abrirJanela(lancamento = null) {
    editando = lancamento;
    await garantirCategorias();
    campoCat.replaceChildren(...categoriasNomes.map((n) => new Option(n[0].toUpperCase() + n.slice(1), n)));
    mostrarErro('');
    $('lanc-titulo').textContent = lancamento ? `Lançamento ${lancamento.id}` : 'Novo lançamento';
    botaoExcluir.hidden = !lancamento;
    botaoExcluir.classList.remove('is-confirmando');
    botaoExcluir.querySelector('span:last-child').textContent = 'Apagar';
    marcarTipoLanc(lancamento ? lancamento.tipo : 'saidas');
    campoValor.value = lancamento ? String(lancamento.valor.toFixed(2)).replace('.', ',') : '';
    campoDia.value = lancamento ? lancamento.dia : hojeISO();
    campoDescricao.value = lancamento ? lancamento.descricao : '';
    campoForma.value = lancamento?.forma || '';
    const nomeCat = (lancamento?.categoria || 'Outros').toLowerCase();
    campoCat.value = categoriasNomes.find((n) => n.toLowerCase() === nomeCat) || 'outros';
    janela.showModal();
    pintarIcones();
    requestAnimationFrame(() => { grupoTipoLanc.classList.add('is-pronto'); campoValor.focus(); });
  }

  function fecharJanela() {
    if (!janela.open) return;
    janela.classList.add('is-fechando');
    setTimeout(() => { janela.close(); janela.classList.remove('is-fechando'); }, 160);
  }

  async function enviar(metodo, caminho, corpo) {
    const resposta = await api(caminho, {
      method: metodo,
      headers: corpo ? { 'Content-Type': 'application/json' } : undefined,
      body: corpo ? JSON.stringify(corpo) : undefined,
    });
    const dados = await resposta.json().catch(() => null);
    if (!resposta.ok) {
      const detalhe = dados?.detail;
      throw new Error(typeof detalhe === 'string' ? detalhe : 'Não consegui salvar. Confira os campos e tente de novo.');
    }
    return dados;
  }

  formLanc.addEventListener('submit', async (evento) => {
    evento.preventDefault();
    const valor = lerValor(campoValor.value);
    if (!(valor > 0)) { mostrarErro('Informe um valor maior que zero, como 32,50.'); campoValor.focus(); return; }
    if (!DATA_VALIDA.test(campoDia.value)) { mostrarErro('Escolha o dia do lançamento.'); campoDia.focus(); return; }
    const corpo = {
      tipo: tipoLanc, valor, dia: campoDia.value,
      categoria: campoCat.value,
      descricao: campoDescricao.value.trim() || null,
      forma: campoForma.value.trim() || null,
    };
    botaoSalvar.disabled = true;
    mostrarErro('');
    try {
      await (editando
        ? enviar('PUT', `/financeiro/lancamentos/${editando.id}`, corpo)
        : enviar('POST', '/financeiro/lancamentos', corpo));
      fecharJanela();
      toast({ tipo: 'ok', titulo: editando ? 'Lançamento atualizado' : 'Lançamento criado' });
      carregar();
    } catch (erro) {
      mostrarErro(erro.message);
    } finally {
      botaoSalvar.disabled = false;
    }
  });

  // Apagar pede um segundo clique no mesmo botão.
  botaoExcluir.addEventListener('click', async () => {
    if (!editando) return;
    const rotulo = botaoExcluir.querySelector('span:last-child');
    if (!botaoExcluir.classList.contains('is-confirmando')) {
      botaoExcluir.classList.add('is-confirmando');
      rotulo.textContent = 'Confirmar';
      return;
    }
    botaoExcluir.disabled = true;
    try {
      await enviar('DELETE', `/financeiro/lancamentos/${editando.id}`);
      fecharJanela();
      toast({ tipo: 'ok', titulo: 'Lançamento apagado' });
      carregar();
    } catch (erro) {
      mostrarErro(erro.message);
    } finally {
      botaoExcluir.disabled = false;
    }
  });

  grupoTipoLanc.addEventListener('click', (evento) => {
    const botao = evento.target.closest('button[data-tipo]');
    if (botao) marcarTipoLanc(botao.dataset.tipo);
  });
  janela.querySelectorAll('[data-fechar]').forEach((b) => b.addEventListener('click', fecharJanela));
  janela.addEventListener('click', (evento) => { if (evento.target === janela) fecharJanela(); });
  $('novo-lancamento').addEventListener('click', () => abrirJanela());

  /* ------------------------------------------------ importar print do extrato */
  // O print vai para POST /financeiro/importar-print (a IA lê e classifica
  // entradas e saídas, sem gravar nada). A pessoa confere, troca o tipo do
  // que a IA errou, desmarca o que não quer, e só então POST /lancamentos/lote.
  const janelaPrint = $('janela-print');
  const areaPrint = $('print-area');
  const arquivoPrint = $('print-arquivo');
  const listaPrint = $('print-lista');
  const botaoImportar = $('print-salvar');
  let itensPrint = [];          // { dados, incluir }

  function mostrarPrint(etapa) {   // 'envio' | 'lendo' | 'conferencia' | 'final'
    $('print-envio').hidden = etapa !== 'envio';
    $('print-lendo').hidden = etapa !== 'lendo';
    $('print-conferencia').hidden = etapa !== 'conferencia';
    $('print-final').hidden = etapa !== 'final';
    $('print-outro').hidden = etapa !== 'conferencia';
    $('print-revisar').hidden = etapa !== 'conferencia';
    $('print-voltar').hidden = etapa !== 'final';
    botaoImportar.hidden = etapa !== 'final';
    janelaPrint.dataset.etapa = etapa;
  }

  function erroPrint(texto) {
    const el = $('print-erro');
    el.textContent = texto || '';
    el.hidden = !texto;
  }

  function dataBr(isoDia) { return isoDia.split('-').reverse().join('/'); }
  const maiuscula = (n) => n[0].toUpperCase() + n.slice(1);

  function totais(itens) {
    const soma = (tipo) => itens.filter((i) => i.dados.tipo === tipo).reduce((t, i) => t + i.dados.valor, 0);
    const entradas = soma('entradas');
    const saidas = soma('saidas');
    return { entradas, saidas, saldo: entradas - saidas };
  }

  // Etapa 1: cada campo da leitura pode ser corrigido.
  function pintarConferencia() {
    const marcados = itensPrint.filter((i) => i.incluir);
    const repetidos = itensPrint.filter((i) => i.dados.repetido).length;
    $('print-resumo').textContent =
      `A IA leu ${plural(itensPrint.length, 'transação', 'transações')}. Confira cada campo e corrija o que estiver errado` +
      ` (valor, dia, descrição, categoria e se é entrada ou saída). Desmarque o que não quer importar.` +
      (repetidos ? ` ${plural(repetidos, 'já parece estar no extrato (desmarcada)', 'já parecem estar no extrato (desmarcadas)')}.` : '');
    $('print-revisar').disabled = !marcados.length;

    listaPrint.replaceChildren(...itensPrint.map((item) => {
      const d = item.dados;
      const li = no('li', 'print__item print__item--edit' + (item.incluir ? '' : ' is-fora'));
      const caixa = document.createElement('input');
      caixa.type = 'checkbox';
      caixa.checked = item.incluir;
      caixa.setAttribute('aria-label', `Importar ${d.descricao || 'lançamento'}`);
      caixa.addEventListener('change', () => { item.incluir = caixa.checked; li.classList.toggle('is-fora', !item.incluir); $('print-revisar').disabled = !itensPrint.some((i) => i.incluir); });

      const campo = (rotulo, el) => { const f = no('label', 'print__campo'); f.append(no('span', null, rotulo), el); return f; };
      const desc = document.createElement('input');
      desc.className = 'input'; desc.maxLength = 200; desc.value = d.descricao || '';
      desc.addEventListener('input', () => { d.descricao = desc.value.trim() || null; });
      const valor = document.createElement('input');
      valor.className = 'input num'; valor.inputMode = 'decimal'; valor.value = d.valor.toFixed(2).replace('.', ',');
      valor.addEventListener('input', () => {
        const v = lerValor(valor.value);
        valor.setAttribute('aria-invalid', String(!(v > 0)));
        if (v > 0) d.valor = v;
        item.valorInvalido = !(v > 0);
      });
      const dia = document.createElement('input');
      dia.className = 'input num'; dia.type = 'date'; dia.value = d.dia;
      dia.addEventListener('input', () => { if (DATA_VALIDA.test(dia.value)) d.dia = dia.value; item.diaInvalido = !DATA_VALIDA.test(dia.value); });
      const cat = document.createElement('select');
      cat.className = 'input';
      cat.replaceChildren(...categoriasNomes.map((n) => new Option(maiuscula(n), n)));
      cat.value = categoriasNomes.find((n) => n.toLowerCase() === (d.categoria || '').toLowerCase()) || 'outros';
      d.categoria = cat.value;
      cat.addEventListener('change', () => { d.categoria = cat.value; });
      const tipo = no('button', `print__tipo print__tipo--${d.tipo}`, d.tipo === 'entradas' ? 'Entrada' : 'Saída');
      tipo.type = 'button';
      tipo.title = 'Clique para trocar entre entrada e saída';
      tipo.addEventListener('click', () => {
        d.tipo = d.tipo === 'entradas' ? 'saidas' : 'entradas';
        tipo.textContent = d.tipo === 'entradas' ? 'Entrada' : 'Saída';
        tipo.className = `print__tipo print__tipo--${d.tipo}`;
      });
      const aviso = d.repetido ? no('small', 'print__repetido', 'Já existe no extrato com o mesmo dia, tipo e valor.') : null;
      li.append(caixa, campo('Descrição', desc), campo('Valor (R$)', valor), campo('Dia', dia), campo('Categoria', cat), campo('Tipo', tipo));
      if (aviso) li.append(aviso);
      return li;
    }));
  }

  // Etapa 2: tudo como vai ser gravado, só para ler, com os totais.
  function pintarFinal() {
    const marcados = itensPrint.filter((i) => i.incluir);
    const t = totais(marcados);
    $('print-final-resumo').textContent =
      `Confirme o que foi lido: ${plural(marcados.length, 'lançamento será importado', 'lançamentos serão importados')}. ` +
      'Se algo estiver errado, volte e edite.';
    const cartao = (rotulo, valor, classe) => { const c = no('div', 'print__total'); c.append(no('span', null, rotulo), no('strong', classe, BRL.format(valor))); return c; };
    $('print-totais').replaceChildren(
      cartao('Entradas', t.entradas, 'print__valor--entradas'),
      cartao('Saídas', t.saidas, 'print__valor--saidas'),
      cartao('Saldo do print', t.saldo, ''),
    );
    $('print-lista-final').replaceChildren(...marcados.map(({ dados: d }) => {
      const li = no('li', 'print__item');
      const textos = no('div', 'print__desc');
      textos.append(no('strong', null, d.descricao || '(sem descrição)'),
        no('small', null, `${dataBr(d.dia)} · ${maiuscula(d.categoria)}${d.forma ? ' · ' + d.forma : ''}`));
      li.append(no('span', `print__tipo print__tipo--${d.tipo}`, d.tipo === 'entradas' ? 'Entrada' : 'Saída'), textos,
        no('span', `print__valor print__valor--${d.tipo}`, (d.tipo === 'entradas' ? '+ ' : '− ') + BRL.format(d.valor)));
      return li;
    }));
    botaoImportar.disabled = !marcados.length;
    botaoImportar.textContent = `Confirmar e importar ${marcados.length}`;
  }

  function abrirPrint() {
    itensPrint = [];
    erroPrint('');
    arquivoPrint.value = '';
    mostrarPrint('envio');
    if (!janelaPrint.open) janelaPrint.showModal();
    pintarIcones();
  }

  function fecharPrint() {
    if (!janelaPrint.open) return;
    janelaPrint.classList.add('is-fechando');
    setTimeout(() => { janelaPrint.close(); janelaPrint.classList.remove('is-fechando'); }, 160);
  }

  function lerComoDataUrl(arquivo) {
    return new Promise((resolve, reject) => {
      const leitor = new FileReader();
      leitor.onload = () => resolve(leitor.result);
      leitor.onerror = () => reject(new Error('Não consegui abrir esse arquivo.'));
      leitor.readAsDataURL(arquivo);
    });
  }

  async function enviarPrint(arquivo) {
    if (!arquivo) return;
    if (!/^image\/(png|jpeg|webp)$/.test(arquivo.type)) { erroPrint('Use um print em PNG, JPG ou WebP.'); return; }
    if (arquivo.size > 5 * 1024 * 1024) { erroPrint('A imagem passa de 5 MB. Recorte só as transações.'); return; }
    erroPrint('');
    mostrarPrint('lendo');
    try {
      const imagem = await lerComoDataUrl(arquivo);
      const resposta = await api('/financeiro/importar-print', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ imagem }),
      });
      const corpo = await resposta.json().catch(() => null);
      if (!resposta.ok) {
        const detalhe = corpo?.detail;
        throw new Error(typeof detalhe === 'string' ? detalhe : 'Não consegui ler o print. Tente outro.');
      }
      const lista = corpo.lancamentos || [];
      if (!lista.length) throw new Error('Não achei transações nesse print. Tente um que mostre a lista do extrato.');
      itensPrint = lista.map((dados) => ({ dados, incluir: !dados.repetido }));
      await garantirCategorias();
      mostrarPrint('conferencia');
      pintarConferencia();
    } catch (erro) {
      mostrarPrint('envio');
      erroPrint(erro.message);
    }
  }

  $('print-revisar').addEventListener('click', () => {
    const marcados = itensPrint.filter((i) => i.incluir);
    const ruim = marcados.find((i) => i.valorInvalido || i.diaInvalido);
    if (ruim) { erroPrint('Há um valor ou dia inválido. Informe um valor maior que zero (como 32,50) e uma data válida.'); return; }
    erroPrint('');
    pintarFinal();
    mostrarPrint('final');
  });
  $('print-voltar').addEventListener('click', () => { erroPrint(''); mostrarPrint('conferencia'); });

  botaoImportar.addEventListener('click', async () => {
    const corpo = itensPrint.filter((i) => i.incluir).map(({ dados: d }) => ({
      tipo: d.tipo, valor: d.valor, dia: d.dia, categoria: d.categoria, descricao: d.descricao, forma: d.forma,
    }));
    if (!corpo.length) return;
    botaoImportar.disabled = true;
    erroPrint('');
    try {
      const dados = await enviar('POST', '/financeiro/lancamentos/lote', { lancamentos: corpo });
      fecharPrint();
      toast({ tipo: 'ok', titulo: `${plural(dados.criados, 'lançamento importado', 'lançamentos importados')}` });
      carregar();
    } catch (erro) {
      erroPrint(erro.message);
      botaoImportar.disabled = false;
    }
  });

  $('importar-print').addEventListener('click', abrirPrint);
  $('print-outro').addEventListener('click', abrirPrint);
  janelaPrint.querySelectorAll('[data-fechar-print]').forEach((b) => b.addEventListener('click', fecharPrint));
  janelaPrint.addEventListener('click', (evento) => { if (evento.target === janelaPrint) fecharPrint(); });
  arquivoPrint.addEventListener('change', () => enviarPrint(arquivoPrint.files[0]));
  ['dragenter', 'dragover'].forEach((nome) => areaPrint.addEventListener(nome, (e) => { e.preventDefault(); areaPrint.classList.add('is-sobre'); }));
  ['dragleave', 'drop'].forEach((nome) => areaPrint.addEventListener(nome, (e) => { e.preventDefault(); areaPrint.classList.remove('is-sobre'); }));
  areaPrint.addEventListener('drop', (e) => enviarPrint(e.dataTransfer?.files?.[0]));
  // Ctrl+V com a janela aberta na etapa de envio: cola o print da área de transferência.
  document.addEventListener('paste', (e) => {
    if (!janelaPrint.open || $('print-envio').hidden) return;
    const arquivo = [...(e.clipboardData?.files || [])].find((f) => f.type.startsWith('image/'));
    if (arquivo) { e.preventDefault(); enviarPrint(arquivo); }
  });

  /* ------------------------------------------------ eventos */
  function mudou() {
    pintarFiltros();
    gravarNoEndereco();
    carregar();
  }

  function limparFiltros() {
    Object.assign(filtros, { periodo: 'mes', tipo: '', categoria: '', busca: '' }, periodoPronto('mes'));
    campoBusca.value = '';
    mudou();
  }

  campoPeriodo.addEventListener('change', () => {
    filtros.periodo = campoPeriodo.value;
    if (filtros.periodo === 'datas') {
      // Começa das datas que já estavam valendo; a pessoa ajusta.
      if (!filtros.de && !filtros.ate) Object.assign(filtros, periodoPronto('mes'));
      pintarFiltros();
      campoDe.focus();
      return;
    }
    Object.assign(filtros, periodoPronto(filtros.periodo));
    mudou();
  });

  [campoDe, campoAte].forEach((campo) => campo.addEventListener('change', () => {
    filtros.de = DATA_VALIDA.test(campoDe.value) ? campoDe.value : null;
    filtros.ate = DATA_VALIDA.test(campoAte.value) ? campoAte.value : null;
    if (filtros.de && filtros.ate && filtros.de > filtros.ate) [filtros.de, filtros.ate] = [filtros.ate, filtros.de];
    mudou();
  }));

  grupoTipo.addEventListener('click', (evento) => {
    const botao = evento.target.closest('button[data-tipo]');
    if (!botao || botao.dataset.tipo === filtros.tipo) return;
    filtros.tipo = botao.dataset.tipo;
    mudou();
  });

  campoCategoria.addEventListener('change', () => {
    filtros.categoria = campoCategoria.value;
    mudou();
  });

  let espera = null;
  campoBusca.addEventListener('input', () => {
    clearTimeout(espera);
    espera = setTimeout(() => {
      const texto = campoBusca.value.trim();
      if (texto === filtros.busca) return;
      filtros.busca = texto;
      mudou();
    }, 350);
  });
  campoBusca.addEventListener('keydown', (evento) => {
    if (evento.key !== 'Enter') return;
    clearTimeout(espera);
    filtros.busca = campoBusca.value.trim();
    mudou();
  });

  $('limpar').addEventListener('click', limparFiltros);
  $('tentar-de-novo').addEventListener('click', () => carregar());
  $('mais').addEventListener('click', () => {
    if (!ultimo?.tem_mais) return;
    pagina += 1;
    carregar({ acrescentar: true });
  });

  /* ------------------------------------------------ início */
  lerDoEndereco();
  pintarFiltros();
  gravarNoEndereco();
  pintarIcones();
  requestAnimationFrame(() => requestAnimationFrame(() => grupoTipo.classList.add('is-pronto')));
  carregar();
})();
