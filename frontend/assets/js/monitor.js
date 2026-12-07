/* =========================================================
   Monitoramento: lê GET /monitor a cada 4 s e desenha
   indicadores, gráficos (canvas) e tabelas.
   ========================================================= */
(function () {
  'use strict';

  const { api, icon, escapar, corDoTema, animar, reduzirMovimento } = window.UI;

  const numerosSre = document.getElementById('numeros-sre');
  const numerosIa = document.getElementById('numeros-ia');
  const aviso = document.getElementById('aviso');
  const avisoTexto = document.getElementById('aviso-texto');
  const ponto = document.getElementById('ponto');
  const atualizado = document.getElementById('atualizado');
  const botaoAtualizar = document.getElementById('atualizar');

  let ultimosDados = null;

  /* ------------------------------------------------ formatação */
  function ms(valor) {
    if (valor >= 1000) {
      return (valor / 1000).toLocaleString('pt-BR', { maximumFractionDigits: 1 }) + ' s';
    }
    return Math.round(valor).toLocaleString('pt-BR') + ' ms';
  }
  function usd(valor) {
    return valor.toLocaleString('pt-BR', { style: 'currency', currency: 'USD', minimumFractionDigits: 4, maximumFractionDigits: 6 });
  }
  function inteiro(valor) {
    return Number(valor || 0).toLocaleString('pt-BR');
  }
  function pct(valor) {
    return (valor * 100).toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + '%';
  }
  function duracao(segundos) {
    const minutos = Math.floor(segundos / 60);
    const resto = segundos % 60;
    if (minutos <= 0) return resto + 's';
    if (minutos < 60) return minutos + 'min ' + resto + 's';
    return Math.floor(minutos / 60) + 'h ' + (minutos % 60) + 'min';
  }

  /* ------------------------------------------------ componentes */
  function card(rotulo, valor, nota, pequeno) {
    return `
      <article class="kpi">
        <span class="kpi__label">${escapar(rotulo)}</span>
        <span class="kpi__value${pequeno ? ' kpi__value--sm' : ''}" title="${escapar(valor)}">${escapar(valor)}</span>
        ${nota ? `<span class="kpi__note">${escapar(nota)}</span>` : ''}
      </article>`;
  }

  // Cada célula: { texto } (escapado) ou { html } (já montado aqui), e uma classe opcional.
  function tabela(colunas, linhas, vazio) {
    if (!linhas.length) return `<p class="vazio">${icon('info')}${escapar(vazio)}</p>`;
    const cabeca = colunas
      .map((c) => `<th scope="col" class="${c.classe || ''}">${escapar(c.rotulo)}</th>`)
      .join('');
    const corpo = linhas
      .map((linha) => `<tr>${linha
        .map((celula, i) => `<td class="${[colunas[i].classe, celula.classe].filter(Boolean).join(' ')}">${celula.html ?? escapar(celula.texto)}</td>`)
        .join('')}</tr>`)
      .join('');
    return `<table><thead><tr>${cabeca}</tr></thead><tbody>${corpo}</tbody></table>`;
  }

  function tagStatus(status) {
    const mapa = {
      ok: ['badge--ok', 'OK'],
      erro: ['badge--danger', 'Erro'],
      bloqueado: ['badge--warn', 'Bloqueado'],
    };
    const [classe, rotulo] = mapa[status] || ['', status];
    return `<span class="badge ${classe}">${escapar(rotulo)}</span>`;
  }

  /* ------------------------------------------------ gráfico de linha */
  // progresso (0 a 1): quanto da linha já aparece, da esquerda para a direita.
  // A grade e os rótulos ficam sempre inteiros.
  function desenharLinha(canvas, pontos, limite, progresso = 1) {
    const ctx = canvas.getContext('2d');
    const dpr = window.devicePixelRatio || 1;
    const largura = canvas.clientWidth || 320;
    const altura = canvas.clientHeight || 200;
    canvas.width = Math.floor(largura * dpr);
    canvas.height = Math.floor(altura * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, largura, altura);

    const cor = {
      linha: corDoTema('--brand'),
      grade: corDoTema('--border'),
      texto: corDoTema('--text-3'),
      limite: corDoTema('--danger'),
      fundo: corDoTema('--surface'),
    };
    const fonte = getComputedStyle(document.body).fontFamily;

    if (!pontos.length) {
      ctx.fillStyle = cor.texto;
      ctx.font = `13px ${fonte}`;
      ctx.textAlign = 'center';
      ctx.fillText('Sem turnos ainda', largura / 2, altura / 2);
      return;
    }

    const valores = pontos.map((p) => p.valor);
    const min = Math.min(...valores, 0);
    let max = Math.max(...valores);
    if (limite != null) max = Math.max(max, limite);
    const folga = Math.max((max - min) * 0.08, max * 0.05);
    max += folga;
    if (max === min) max = min + 1;
    const span = max - min || 1;

    const pad = { l: 52, r: 12, t: 10, b: 22 };
    const xDe = (i) => pad.l + (pontos.length === 1
      ? (largura - pad.l - pad.r) / 2
      : (i / (pontos.length - 1)) * (largura - pad.l - pad.r));
    const yDe = (v) => pad.t + (1 - (v - min) / span) * (altura - pad.t - pad.b);

    // grade horizontal + rótulos do eixo y
    ctx.font = `11px ${fonte}`;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    ctx.lineWidth = 1;
    const marcas = 4;
    for (let i = 0; i <= marcas; i++) {
      const v = min + (span * i) / marcas;
      const y = Math.round(yDe(v)) + 0.5;
      ctx.strokeStyle = cor.grade;
      ctx.beginPath();
      ctx.moveTo(pad.l, y);
      ctx.lineTo(largura - pad.r, y);
      ctx.stroke();
      ctx.fillStyle = cor.texto;
      const rotulo = max < 1 ? v.toLocaleString('pt-BR', { maximumFractionDigits: 4 }) : Math.round(v).toLocaleString('pt-BR');
      ctx.fillText(rotulo, pad.l - 8, y);
    }

    // eixo x: primeiro e último turno
    ctx.textBaseline = 'alphabetic';
    ctx.textAlign = 'left';
    ctx.fillText('1', pad.l, altura - 4);
    if (pontos.length > 1) {
      ctx.textAlign = 'right';
      ctx.fillText(String(pontos.length), largura - pad.r, altura - 4);
    }

    // limite (SLO)
    if (limite != null) {
      const y = yDe(limite);
      ctx.setLineDash([5, 4]);
      ctx.strokeStyle = cor.limite;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(pad.l, y);
      ctx.lineTo(largura - pad.r, y);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // daqui para baixo (área, linha e pontos) respeita o progresso da animação
    ctx.save();
    if (progresso < 1) {
      ctx.beginPath();
      ctx.rect(0, 0, pad.l + (largura - pad.l - pad.r) * progresso + 4, altura);
      ctx.clip();
    }

    // área sob a linha
    const base = yDe(min);
    const gradiente = ctx.createLinearGradient(0, pad.t, 0, base);
    gradiente.addColorStop(0, cor.linha.replace('rgb(', 'rgba(').replace(')', ', 0.18)'));
    gradiente.addColorStop(1, cor.linha.replace('rgb(', 'rgba(').replace(')', ', 0)'));
    ctx.beginPath();
    pontos.forEach((p, i) => (i === 0 ? ctx.moveTo(xDe(i), yDe(p.valor)) : ctx.lineTo(xDe(i), yDe(p.valor))));
    ctx.lineTo(xDe(pontos.length - 1), base);
    ctx.lineTo(xDe(0), base);
    ctx.closePath();
    ctx.fillStyle = gradiente;
    ctx.fill();

    // linha
    ctx.beginPath();
    pontos.forEach((p, i) => (i === 0 ? ctx.moveTo(xDe(i), yDe(p.valor)) : ctx.lineTo(xDe(i), yDe(p.valor))));
    ctx.strokeStyle = cor.linha;
    ctx.lineWidth = 2;
    ctx.lineJoin = 'round';
    ctx.stroke();

    // pontos (só quando são poucos, para não poluir)
    if (pontos.length <= 40) {
      pontos.forEach((p, i) => {
        ctx.beginPath();
        ctx.arc(xDe(i), yDe(p.valor), 3, 0, Math.PI * 2);
        ctx.fillStyle = cor.fundo;
        ctx.fill();
        ctx.lineWidth = 2;
        ctx.strokeStyle = cor.linha;
        ctx.stroke();
      });
    }
    ctx.restore();
  }

  // Na primeira vez que um gráfico tem dados, a linha "se desenha" da
  // esquerda para a direita. Depois disso (leituras a cada 4 s, resize,
  // troca de tema) ele só é redesenhado, sem animação.
  const graficoJaApareceu = new Set();
  const graficoAnimando = new Set();
  const dadosDoGrafico = new Map();

  function grafico(canvas, pontos, limite) {
    const id = canvas.id;
    dadosDoGrafico.set(id, [pontos, limite]);   // a animação em curso usa sempre os dados mais novos

    if (!graficoJaApareceu.has(id) && pontos.length && !reduzirMovimento()) {
      graficoJaApareceu.add(id);
      graficoAnimando.add(id);
      const inicio = performance.now();
      const passo = (agora) => {
        const t = Math.min(1, (agora - inicio) / 700);
        const [p, l] = dadosDoGrafico.get(id);
        desenharLinha(canvas, p, l, 1 - Math.pow(1 - t, 3));
        if (t < 1) requestAnimationFrame(passo);
        else graficoAnimando.delete(id);
      };
      requestAnimationFrame(passo);
      return;
    }
    if (pontos.length) graficoJaApareceu.add(id);
    if (!graficoAnimando.has(id)) desenharLinha(canvas, pontos, limite);
  }

  /* ------------------------------------------------ o que mudou desde a última leitura */
  // "No ar há" muda a cada leitura por definição; acender esse cartão
  // toda vez só faria barulho.
  const NAO_DESTACAR = new Set(['No ar há']);
  const valoresAnteriores = new Map();

  function destacarMudancas(raiz) {
    raiz.querySelectorAll('.kpi').forEach((cartao) => {
      const rotulo = cartao.querySelector('.kpi__label')?.textContent;
      const valor = cartao.querySelector('.kpi__value')?.textContent;
      if (!rotulo) return;
      const antes = valoresAnteriores.get(rotulo);
      if (antes !== undefined && antes !== valor && !NAO_DESTACAR.has(rotulo)) {
        cartao.classList.add('is-mudou');
      }
      valoresAnteriores.set(rotulo, valor);
    });
  }

  let estadoSlo = null;

  /* ------------------------------------------------ render */
  function render(dados) {
    const r = dados.resumo;
    const slo = dados.slo;
    const caixa = document.getElementById('slo');
    const sloIcone = document.getElementById('slo-icone');
    caixa.classList.remove('ok', 'estourou');

    const limites = `p95 até ${ms(slo.latencia_p95_limite_ms)} e taxa de erro até ${pct(slo.taxa_erro_limite)}.`;
    if (!r.turnos) {
      document.getElementById('slo-titulo').textContent = 'Sem turnos ainda';
      document.getElementById('slo-texto').textContent = 'Mande uma mensagem no chat. O registro vive na memória deste processo.';
      sloIcone.innerHTML = icon('clock');
    } else if (r.slo_ok) {
      caixa.classList.add('ok');
      document.getElementById('slo-titulo').textContent = 'Dentro do SLO';
      document.getElementById('slo-texto').textContent = limites;
      sloIcone.innerHTML = icon('check-circle');
    } else {
      caixa.classList.add('estourou');
      document.getElementById('slo-titulo').textContent = 'SLO estourado';
      document.getElementById('slo-texto').textContent = limites;
      sloIcone.innerHTML = icon('alert-triangle');
    }
    // o ícone só "salta" quando o estado do SLO muda (não a cada leitura)
    const novoEstado = !r.turnos ? 'vazio' : r.slo_ok ? 'ok' : 'estourou';
    if (estadoSlo !== null && estadoSlo !== novoEstado) animar(sloIcone.firstElementChild, 'pop');
    estadoSlo = novoEstado;

    numerosSre.innerHTML = [
      card('Turnos', inteiro(r.turnos)),
      card('Taxa de erro', pct(r.taxa_erro), 'exceção no turno'),
      card('Latência média', ms(r.latencia_media_ms)),
      card('Latência p95', ms(r.latencia_p95_ms)),
      card('No ar há', duracao(r.no_ar_segundos)),
      card('Em andamento', inteiro(r.em_andamento)),
      card('Bloqueios', inteiro(r.bloqueios), 'guardrail de entrada'),
    ].join('');

    numerosIa.innerHTML = [
      card('Tokens', inteiro(r.tokens_total), `${inteiro(r.tokens_entrada)} entrada · ${inteiro(r.tokens_saida)} saída`),
      card('Custo', usd(r.custo_usd), 'tabela fixa, não é a fatura'),
      card('Modelo mais usado', r.modelo_mais_usado || '—', '', true),
      card('Fallbacks', inteiro(r.fallbacks), 'especialista saiu do Gemini'),
    ].join('');
    destacarMudancas(numerosSre);
    destacarMudancas(numerosIa);

    grafico(
      document.getElementById('grafico-latencia'),
      dados.serie_latencia.map((p) => ({ valor: p.latencia_ms })),
      slo.latencia_p95_limite_ms,
    );
    grafico(
      document.getElementById('grafico-custo'),
      dados.serie_custo.map((p) => ({ valor: p.custo_acumulado_usd })),
      null,
    );

    document.getElementById('tabela-turnos').innerHTML = tabela(
      [
        { rotulo: 'Hora' },
        { rotulo: 'Latência', classe: 'num' },
        { rotulo: 'Rota' },
        { rotulo: 'Status' },
        { rotulo: 'Tokens', classe: 'num' },
        { rotulo: 'Custo', classe: 'num' },
        { rotulo: 'Sessão' },
      ],
      dados.turnos.map((t) => [
        { texto: t.hora },
        { texto: ms(t.latencia_ms) },
        { texto: t.rota },
        { html: tagStatus(t.status) },
        { texto: inteiro(t.tokens_total) },
        { texto: usd(t.custo_usd) },
        { texto: t.session_id, classe: 'mono' },
      ]),
      'Nenhum turno neste processo.',
    );

    document.getElementById('tabela-modelo').innerHTML = tabela(
      [
        { rotulo: 'Modelo' },
        { rotulo: 'Chamadas', classe: 'num' },
        { rotulo: 'Entrada', classe: 'num' },
        { rotulo: 'Saída', classe: 'num' },
        { rotulo: 'Custo', classe: 'num' },
        { rotulo: 'Latência', classe: 'num' },
      ],
      dados.por_modelo.map((m) => [
        { texto: m.modelo, classe: 'mono' },
        { texto: inteiro(m.chamadas) },
        { texto: inteiro(m.tokens_entrada) },
        { texto: inteiro(m.tokens_saida) },
        { texto: usd(m.custo_usd) },
        { texto: ms(m.latencia_media_ms) },
      ]),
      'Nenhuma chamada de modelo.',
    );

    document.getElementById('tabela-rota').innerHTML = tabela(
      [
        { rotulo: 'Rota' },
        { rotulo: 'Turnos', classe: 'num' },
        { rotulo: 'Erros', classe: 'num' },
        { rotulo: 'Latência', classe: 'num' },
        { rotulo: 'Custo', classe: 'num' },
      ],
      dados.por_rota.map((rota) => [
        { texto: rota.rota },
        { texto: inteiro(rota.turnos) },
        { texto: inteiro(rota.erros) },
        { texto: ms(rota.latencia_media_ms) },
        { texto: usd(rota.custo_usd) },
      ]),
      'Nenhuma rota ainda.',
    );
  }

  /* ------------------------------------------------ leitura */
  function marcarPonto(estado, texto) {
    ponto.classList.toggle('badge--ok', estado === 'ok');
    ponto.classList.toggle('badge--danger', estado === 'erro');
    atualizado.textContent = texto;
  }

  // `manual`: só o clique no botão mostra o spinner; a leitura automática é silenciosa.
  async function carregar(manual = false) {
    if (manual === true) botaoAtualizar.classList.add('is-loading');
    try {
      const resposta = await api('/monitor');
      if (!resposta.ok) throw new Error('HTTP ' + resposta.status);
      const dados = await resposta.json();
      ultimosDados = dados;
      aviso.hidden = true;
      marcarPonto('ok', 'Atualizado às ' + new Date().toLocaleTimeString('pt-BR') + ' · a cada 4 s');
      render(dados);
    } catch (erro) {
      marcarPonto('erro', 'Sem resposta da API');
      aviso.hidden = false;
      avisoTexto.textContent = 'Não consegui ler /monitor. A API está no ar? ' + erro.message;
    } finally {
      botaoAtualizar.classList.remove('is-loading');
    }
  }

  // Tamanho da janela ou tema mudou: redesenha com os últimos dados, sem nova leitura.
  let espera = null;
  function redesenhar() {
    clearTimeout(espera);
    espera = setTimeout(() => { if (ultimosDados) render(ultimosDados); }, 120);
  }

  botaoAtualizar.addEventListener('click', () => carregar(true));
  window.addEventListener('resize', redesenhar);
  document.addEventListener('ui:tema', redesenhar);

  carregar();
  setInterval(() => { if (!document.hidden) carregar(); }, 4000);
})();
