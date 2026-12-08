// Gráficos das respostas do assessor.
//
// O backend (app/graficos.py) manda o gráfico pronto: forma, rótulos e valores
// tirados direto do banco. Aqui só há desenho e leitura: barras, colunas,
// participação e a tabela com todos os números. Rótulos são dados, então
// entram sempre por textContent, nunca por innerHTML.
(function () {
  'use strict';

  const { icon } = window.UI;
  const BRL = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
  const PCT = new Intl.NumberFormat('pt-BR', { style: 'percent', maximumFractionDigits: 1 });
  const NUM = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 });
  const COMPACTO = new Intl.NumberFormat('pt-BR', { notation: 'compact', maximumFractionDigits: 1 });
  const NOME_DO_GRUPO = { categoria: 'Categoria', mes: 'Mês', dia: 'Dia' };
  const FORMAS = ['barras_horizontais', 'colunas', 'participacao', 'tabela'];
  const DEMAIS = 'Demais categorias';
  const NS = 'http://www.w3.org/2000/svg';
  const ALTURA_COLUNAS = 220;
  let contador = 0;

  const reduzirMovimento = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const soma = (valores) => valores.reduce((a, b) => a + b, 0);

  function no(tag, classe, texto) {
    const el = document.createElement(tag);
    if (classe) el.className = classe;
    if (texto != null) el.textContent = texto;
    return el;
  }

  function noSvg(tag, atributos = {}) {
    const el = document.createElementNS(NS, tag);
    for (const [nome, valor] of Object.entries(atributos)) el.setAttribute(nome, String(valor));
    return el;
  }

  // O servidor já validou; isto só impede um desenho torto se algo vier fora do combinado.
  function valido(g) {
    const n = Array.isArray(g?.rotulos) ? g.rotulos.length : 0;
    return n > 0 && n <= 92
      && FORMAS.includes(g.forma)
      && Array.isArray(g.rotulos_longos) && g.rotulos_longos.length === n
      && Array.isArray(g.series) && g.series.length >= 1 && g.series.length <= 2
      && g.series.every((s) => Array.isArray(s.valores) && s.valores.length === n
        && s.valores.every((v) => Number.isFinite(v) && v >= 0));
  }

  // Cor de cada parte (participação), pela posição.
  // "Demais categorias" fica cinza: é resto, não uma categoria.
  function classeDaCor(posicao, rotulo) {
    return rotulo === DEMAIS ? 'grafico__cor--demais' : `grafico__cor--${posicao + 1}`;
  }

  // Cor de cada série (barras e colunas): segue o que ela é, não a posição.
  // Entradas são sempre verdes e saídas sempre laranja, sozinhas ou juntas,
  // no chat e no painel.
  const COR_DA_SERIE = { entradas: 1, saidas: 2 };
  function corDaSerie(g, j) {
    return `grafico__cor--${COR_DA_SERIE[g.series[j]?.chave] ?? j + 1}`;
  }

  /* ------------------------------------------------ dica (hover e foco) */
  function criarDica(figura) {
    const dica = no('div', 'grafico__dica');
    dica.setAttribute('aria-hidden', 'true');   // o leitor de tela recebe o mesmo texto pelo anúncio
    dica.hidden = true;
    figura.appendChild(dica);

    return {
      // linhas: [{ valor, nome?, cor? }]; o valor vem primeiro e em destaque
      mostrar(titulo, linhas, alvo) {
        dica.replaceChildren(no('div', 'grafico__dica-titulo', titulo));
        for (const linha of linhas) {
          const item = no('div', 'grafico__dica-linha');
          if (linha.cor) item.appendChild(no('span', `grafico__traco ${linha.cor}`));
          item.appendChild(no('strong', null, linha.valor));
          if (linha.nome) item.appendChild(no('span', 'grafico__dica-nome', linha.nome));
          dica.appendChild(item);
        }
        dica.hidden = false;
        const caixa = figura.getBoundingClientRect();
        const ref = alvo.getBoundingClientRect();
        const largura = dica.offsetWidth;
        const altura = dica.offsetHeight;
        const x = ref.left + ref.width / 2 - caixa.left - largura / 2;
        let y = ref.top - caixa.top - altura - 8;
        if (y < 4) y = ref.bottom - caixa.top + 8;
        dica.style.left = `${Math.max(4, Math.min(x, caixa.width - largura - 4))}px`;
        dica.style.top = `${y}px`;
      },
      esconder() { dica.hidden = true; },
    };
  }

  function linhasDaDica(g, i) {
    if (g.series.length === 1) {
      const valor = g.series[0].valores[i];
      const total = soma(g.series[0].valores);
      const linhas = [{ valor: BRL.format(valor) }];
      if (g.agrupado_por === 'categoria' && total > 0) linhas.push({ valor: PCT.format(valor / total), nome: 'do total' });
      return linhas;
    }
    return g.series.map((s, j) => ({ valor: BRL.format(s.valores[i]), nome: s.nome, cor: corDaSerie(g, j) }));
  }

  function textoFalado(g, i) {
    const partes = g.series.map((s) => `${g.series.length > 1 ? `${s.nome} ` : ''}${BRL.format(s.valores[i])}`);
    return `${g.rotulos_longos[i]}: ${partes.join(', ')}`;
  }

  /* ------------------------------------------------ barras horizontais (categoria) */
  // Uma linha por categoria, da maior para a menor: nome, barra e valor na ponta.
  function barrasHorizontais(g, dica) {
    const lista = no('ol', 'hbarras');
    const maior = Math.max(...g.series.flatMap((s) => s.valores)) || 1;
    g.rotulos.forEach((rotulo, i) => {
      const item = no('li', 'hbarras__item');
      item.style.setProperty('--i', String(Math.min(i, 8)));
      item.appendChild(no('span', 'hbarras__rotulo', rotulo));
      const barras = no('div', 'hbarras__barras');
      let ancora = null;
      g.series.forEach((serie, j) => {
        const linha = no('div', 'hbarras__linha');
        const barra = no('span', `hbarras__barra ${corDaSerie(g, j)}`);
        barra.setAttribute('aria-hidden', 'true');
        barra.style.setProperty('--v', String(serie.valores[i] / maior));
        ancora = ancora || barra;
        linha.appendChild(barra);
        const valor = no('span', 'hbarras__valor', BRL.format(serie.valores[i]));
        if (g.series.length > 1) valor.prepend(no('span', 'sr-only', `${serie.nome}: `));
        linha.appendChild(valor);
        barras.appendChild(linha);
      });
      item.appendChild(barras);
      item.addEventListener('pointerenter', () => dica.mostrar(g.rotulos_longos[i], linhasDaDica(g, i), ancora));
      item.addEventListener('pointerleave', dica.esconder);
      lista.appendChild(item);
    });
    return lista;
  }

  /* ------------------------------------------------ colunas (mês ou dia) */
  function escalaBonita(maior) {
    const bruto = (maior > 0 ? maior : 1) / 4;
    const ordem = 10 ** Math.floor(Math.log10(bruto));
    const passo = [1, 2, 2.5, 5, 10].map((m) => m * ordem).find((p) => p >= bruto);
    const topo = Math.max(passo, Math.ceil(maior / passo) * passo);
    const marcas = [];
    for (let v = 0; v <= topo + passo / 2; v += passo) marcas.push(Number(v.toFixed(6)));
    return { topo, marcas };
  }

  let pincel = null;
  function medir(texto, tamanho = 12) {
    pincel = pincel || document.createElement('canvas').getContext('2d');
    const fonte = getComputedStyle(document.body).fontFamily || 'sans-serif';
    pincel.font = `${tamanho}px ${fonte}`;
    return pincel.measureText(texto).width;
  }

  // Coluna com a ponta arredondada (4px) e a base reta, crescendo do zero.
  function caminhoDaColuna(x, y, largura, base) {
    const altura = base - y;
    const r = Math.min(4, largura / 2, altura);
    return `M${x},${base}V${y + r}A${r},${r} 0 0 1 ${x + r},${y}H${x + largura - r}A${r},${r} 0 0 1 ${x + largura},${y + r}V${base}Z`;
  }

  function colunas(g, dica, anunciar) {
    const area = no('div', 'colunas');
    area.tabIndex = 0;
    area.setAttribute('role', 'group');
    area.setAttribute('aria-label', `${g.titulo}. Use as setas para ouvir cada valor; todos estão em “Ver tabela”.`);

    const n = g.rotulos.length;
    const maior = Math.max(...g.series.flatMap((s) => s.valores));
    const { topo, marcas } = escalaBonita(maior);
    const compacto = topo >= 10000;
    const marcaY = (v) => `R$ ${compacto ? COMPACTO.format(v) : NUM.format(v)}`;
    const iMaior = g.series.length === 1 ? g.series[0].valores.indexOf(maior) : -1;

    let largura = 0;
    let primeiraVez = true;
    let ativo = -1;
    let geo = null;
    let realce = null;
    const colunasDoGrupo = [];

    function desenhar() {
      const w = Math.floor(area.clientWidth);
      if (!w || w === largura) return;
      largura = w;
      const h = ALTURA_COLUNAS;
      const esquerda = Math.ceil(Math.max(...marcas.map((v) => medir(marcaY(v))))) + 10;
      const topoArea = 22;
      const baixo = 24;
      const base = h - baixo;
      const altura = base - topoArea;
      const faixa = (w - esquerda - 2) / n;
      const duas = g.series.length === 2;
      const larguraColuna = duas
        ? Math.max(1, Math.min(16, (faixa * 0.72 - 2) / 2))
        : Math.max(1, Math.min(24, faixa * 0.62));
      const y = (v) => base - (v / topo) * altura;
      geo = { esquerda, faixa, topoArea, altura };

      const desenho = noSvg('svg', { width: w, height: h, viewBox: `0 0 ${w} ${h}`, 'aria-hidden': 'true', focusable: 'false' });
      desenho.classList.add('colunas__svg');

      realce = noSvg('rect', { class: 'colunas__realce', y: topoArea, height: altura, width: faixa, x: esquerda });
      realce.style.opacity = '0';
      desenho.appendChild(realce);

      for (const v of marcas) {
        const yy = Math.round(y(v)) + 0.5;
        desenho.appendChild(noSvg('line', { class: v === 0 ? 'colunas__base' : 'colunas__grade', x1: esquerda, x2: w, y1: yy, y2: yy }));
        const rotulo = noSvg('text', { class: 'colunas__marca', x: esquerda - 8, y: yy + 4, 'text-anchor': 'end' });
        rotulo.textContent = marcaY(v);
        desenho.appendChild(rotulo);
      }

      colunasDoGrupo.length = 0;
      for (let i = 0; i < n; i++) {
        const centro = esquerda + faixa * i + faixa / 2;
        const grupo = noSvg('g', { class: 'colunas__grupo' });
        let topoDoGrupo = base;
        g.series.forEach((serie, j) => {
          const v = serie.valores[i];
          if (!v) return;
          const x = duas ? centro - larguraColuna - 1 + j * (larguraColuna + 2) : centro - larguraColuna / 2;
          const yy = y(v);
          topoDoGrupo = Math.min(topoDoGrupo, yy);
          const coluna = noSvg('path', { d: caminhoDaColuna(x, yy, larguraColuna, base) });
          coluna.classList.add('colunas__coluna', corDaSerie(g, j));
          if (primeiraVez && !reduzirMovimento()) {
            coluna.classList.add('is-entrando');
            coluna.style.animationDelay = `${Math.min(i, 24) * 18}ms`;
          }
          grupo.appendChild(coluna);
        });
        colunasDoGrupo.push(topoDoGrupo);
        desenho.appendChild(grupo);
      }

      // Rótulos do eixo X: só os que cabem lado a lado.
      const maiorRotulo = Math.max(...g.rotulos.map((r) => medir(r)));
      const pular = Math.max(1, Math.ceil((maiorRotulo + 10) / faixa));
      for (let i = 0; i < n; i += pular) {
        const centro = esquerda + faixa * i + faixa / 2;
        const meio = medir(g.rotulos[i]) / 2;
        const ancora = centro + meio > w ? 'end' : 'middle';
        const texto = noSvg('text', { class: 'colunas__rotulo', x: ancora === 'end' ? w : centro, y: h - 6, 'text-anchor': ancora });
        texto.textContent = g.rotulos[i];
        desenho.appendChild(texto);
      }

      // Uma série só: o maior valor ganha rótulo no topo da coluna.
      if (iMaior >= 0) {
        const centro = esquerda + faixa * iMaior + faixa / 2;
        const texto = BRL.format(maior);
        const meio = medir(texto) / 2;
        const x = Math.max(esquerda + meio, Math.min(centro, w - meio));
        const rotulo = noSvg('text', { class: 'colunas__destaque', x, y: y(maior) - 7, 'text-anchor': 'middle' });
        rotulo.textContent = texto;
        desenho.appendChild(rotulo);
      }

      area.replaceChildren(desenho);
      primeiraVez = false;
      if (ativo >= 0) mostrar(ativo, false);
    }

    function mostrar(i, falar = true) {
      if (!geo || !realce) return;
      ativo = i;
      realce.setAttribute('x', String(geo.esquerda + geo.faixa * i));
      realce.style.opacity = '1';
      const caixa = area.getBoundingClientRect();
      const alvo = {
        getBoundingClientRect: () => {
          const x = caixa.left + geo.esquerda + geo.faixa * i;
          const topo = caixa.top + colunasDoGrupo[i];
          return { left: x, width: geo.faixa, top: topo, bottom: topo };
        },
      };
      dica.mostrar(g.rotulos_longos[i], linhasDaDica(g, i), alvo);
      if (falar) anunciar(textoFalado(g, i));
    }

    function esconder() {
      if (realce) realce.style.opacity = '0';
      dica.esconder();
    }

    area.addEventListener('pointermove', (evento) => {
      if (!geo) return;
      const x = evento.clientX - area.getBoundingClientRect().left - geo.esquerda;
      const i = Math.floor(x / geo.faixa);
      if (i < 0 || i >= n) { esconder(); ativo = -1; return; }
      if (i !== ativo) mostrar(i, false);
    });
    area.addEventListener('pointerleave', () => { if (document.activeElement !== area) { esconder(); ativo = -1; } });
    area.addEventListener('focus', () => mostrar(ativo >= 0 ? ativo : (iMaior >= 0 ? iMaior : n - 1)));
    area.addEventListener('blur', () => { esconder(); ativo = -1; });
    area.addEventListener('keydown', (evento) => {
      const passos = { ArrowRight: 1, ArrowLeft: -1, Home: -n, End: n };
      if (!(evento.key in passos)) return;
      evento.preventDefault();
      mostrar(Math.max(0, Math.min(n - 1, (ativo < 0 ? 0 : ativo) + passos[evento.key])));
    });

    let agendado = false;
    new ResizeObserver(() => {
      if (agendado) return;
      agendado = true;
      requestAnimationFrame(() => { agendado = false; desenhar(); });
    }).observe(area);
    return area;
  }

  /* ------------------------------------------------ participação ("pizza" pedida) */
  // Uma barra alta dividida em partes, com a fatia de cada uma escrita
  // dentro quando cabe; a legenda dá nome e valor. Compara melhor que pizza.
  function participacao(g, dica, anunciar) {
    const caixa = no('div', 'part');
    const barra = no('div', 'part__barra');
    const legenda = no('ul', 'grafico__legenda part__legenda');
    const valores = g.series[0].valores;
    const total = soma(valores);
    const fatias = [];

    g.rotulos.forEach((rotulo, i) => {
      const valor = valores[i];
      if (!valor) return;
      const cor = classeDaCor(i, rotulo);
      const bloco = no('div', `part__bloco ${cor}`);
      bloco.style.flexGrow = String(valor);
      bloco.tabIndex = 0;
      bloco.setAttribute('role', 'img');
      bloco.setAttribute('aria-label', `${g.rotulos_longos[i]}: ${BRL.format(valor)}, ${PCT.format(valor / total)} do total`);
      const fatia = no('span', 'part__pct', PCT.format(valor / total));
      fatia.setAttribute('aria-hidden', 'true');
      bloco.appendChild(fatia);
      fatias.push([bloco, fatia]);
      const mostrar = () => dica.mostrar(g.rotulos_longos[i], [{ valor: BRL.format(valor) }, { valor: PCT.format(valor / total), nome: 'do total' }], bloco);
      bloco.addEventListener('pointerenter', mostrar);
      bloco.addEventListener('pointerleave', dica.esconder);
      bloco.addEventListener('focus', () => { mostrar(); anunciar(bloco.getAttribute('aria-label')); });
      bloco.addEventListener('blur', dica.esconder);
      barra.appendChild(bloco);

      const item = no('li', 'grafico__legenda-item');
      item.appendChild(no('span', `grafico__amostra ${cor}`));
      item.appendChild(no('span', 'grafico__legenda-nome', rotulo));
      item.appendChild(no('span', 'grafico__legenda-valor', BRL.format(valor)));
      legenda.appendChild(item);
    });

    // Fatia que não cabe no próprio bloco não aparece cortada: fica para a dica e a tabela.
    new ResizeObserver(() => {
      for (const [bloco, fatia] of fatias) {
        fatia.style.visibility = fatia.offsetWidth + 12 <= bloco.clientWidth ? '' : 'hidden';
      }
    }).observe(barra);

    caixa.append(barra, legenda);
    return caixa;
  }

  /* ------------------------------------------------ tabela */
  function tabela(g) {
    const envoltorio = no('div', 'grafico__tabela');
    const t = no('table');
    t.appendChild(no('caption', 'sr-only', `${g.titulo}, ${g.subtitulo}`));
    const fatia = g.series.length === 1 && g.agrupado_por === 'categoria';
    const totais = g.series.map((s) => soma(s.valores));

    const cabeca = no('tr');
    cabeca.appendChild(no('th', null, NOME_DO_GRUPO[g.agrupado_por] || 'Grupo'));
    g.series.forEach((s) => cabeca.appendChild(no('th', 'num', s.nome)));
    if (fatia) cabeca.appendChild(no('th', 'num', '% do total'));
    cabeca.querySelectorAll('th').forEach((th) => th.setAttribute('scope', 'col'));
    t.appendChild(no('thead')).appendChild(cabeca);

    const corpo = t.appendChild(no('tbody'));
    g.rotulos_longos.forEach((rotulo, i) => {
      const linha = no('tr');
      const th = no('th', null, rotulo);
      th.setAttribute('scope', 'row');
      linha.appendChild(th);
      g.series.forEach((s) => linha.appendChild(no('td', 'num', BRL.format(s.valores[i]))));
      if (fatia) linha.appendChild(no('td', 'num', totais[0] ? PCT.format(g.series[0].valores[i] / totais[0]) : '—'));
      corpo.appendChild(linha);
    });

    const pe = no('tr');
    const th = no('th', null, 'Total');
    th.setAttribute('scope', 'row');
    pe.appendChild(th);
    totais.forEach((v) => pe.appendChild(no('td', 'num', BRL.format(v))));
    if (fatia) pe.appendChild(no('td', 'num', PCT.format(1)));
    t.appendChild(no('tfoot')).appendChild(pe);

    envoltorio.appendChild(t);
    return envoltorio;
  }

  /* ------------------------------------------------ o cartão */
  function criar(g) {
    if (!valido(g)) {
      console.warn('Gráfico ignorado: formato inesperado.', g);
      return null;
    }
    const id = `grafico-${++contador}`;
    const figura = no('figure', `grafico grafico--${g.forma}`);
    figura.setAttribute('aria-labelledby', `${id}-titulo`);

    const topo = no('figcaption', 'grafico__topo');
    const textos = no('div', 'grafico__textos');
    const titulo = no('span', 'grafico__titulo', g.titulo);
    titulo.id = `${id}-titulo`;
    textos.append(titulo, no('span', 'grafico__sub', g.subtitulo));
    topo.appendChild(textos);

    // Uma série: o total ao lado do título. Duas: a legenda, com o total de cada uma.
    if (g.series.length === 1) {
      const total = no('div', 'grafico__total');
      total.append(no('span', 'grafico__total-rotulo', 'Total'), no('span', 'grafico__total-valor', BRL.format(soma(g.series[0].valores))));
      topo.appendChild(total);
    } else {
      const legenda = no('ul', 'grafico__legenda');
      g.series.forEach((s, j) => {
        const item = no('li', 'grafico__legenda-item');
        item.appendChild(no('span', `grafico__amostra ${corDaSerie(g, j)}`));
        item.appendChild(no('span', 'grafico__legenda-nome', s.nome));
        item.appendChild(no('span', 'grafico__legenda-valor', BRL.format(soma(s.valores))));
        legenda.appendChild(item);
      });
      topo.appendChild(legenda);
    }
    figura.appendChild(topo);

    const anuncio = no('span', 'sr-only');
    anuncio.setAttribute('aria-live', 'polite');
    const dica = criarDica(figura);
    const anunciar = (texto) => { anuncio.textContent = texto; };

    const desenhos = {
      barras_horizontais: () => barrasHorizontais(g, dica),
      colunas: () => colunas(g, dica, anunciar),
      participacao: () => participacao(g, dica, anunciar),
    };
    const vista = desenhos[g.forma] ? no('div', 'grafico__vista') : null;
    if (vista) vista.appendChild(desenhos[g.forma]());
    const quadro = tabela(g);
    if (vista) quadro.hidden = true;
    figura.append(...[vista, quadro].filter(Boolean));

    const rodape = no('div', 'grafico__rodape');
    if (vista) {
      const alternar = no('button', 'btn btn--ghost btn--xs grafico__alternar');
      alternar.type = 'button';
      alternar.setAttribute('aria-pressed', 'false');
      const pintar = (comTabela) => {
        alternar.innerHTML = comTabela ? `${icon('chart-column')}<span>Ver gráfico</span>` : `${icon('table')}<span>Ver tabela</span>`;
      };
      pintar(false);
      alternar.addEventListener('click', () => {
        const comTabela = quadro.hidden;
        quadro.hidden = !comTabela;
        vista.hidden = comTabela;
        dica.esconder();
        alternar.setAttribute('aria-pressed', String(comTabela));
        pintar(comTabela);
      });
      rodape.appendChild(alternar);
    }
    rodape.appendChild(no('span', 'grafico__fonte', 'Valores direto dos seus lançamentos'));
    figura.append(rodape, anuncio);
    return figura;
  }

  window.Graficos = { criar };
})();
