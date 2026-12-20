// Conferência das transações lidas de um print: a lista editável e o resumo
// final, usados pelo chat (cartão na conversa) e pela tela Extrato (janela).
//
// Um item é { dados, incluir }, com dados = { tipo, valor, dia, descricao,
// categoria, forma, repetido }. Tudo que veio do print entra por textContent
// ou value, nunca por innerHTML.
(function () {
  'use strict';

  const DATA_VALIDA = /^\d{4}-\d{2}-\d{2}$/;
  const TIPOS = { entradas: 'Entrada', saidas: 'Saída' };

  function no(tag, classe, texto) {
    const el = document.createElement(tag);
    if (classe) el.className = classe;
    if (texto != null) el.textContent = texto;
    return el;
  }
  const maiuscula = (t) => (t ? t[0].toUpperCase() + t.slice(1) : '');

  // "1.234,56", "1234.56" e "32" viram número; qualquer outra coisa, NaN.
  function lerValor(texto) {
    let t = texto.trim().replace(/^R\$\s*/i, '').replace(/\s/g, '');
    if (!t) return NaN;
    if (t.includes(',')) t = t.replace(/\./g, '').replace(',', '.');
    return /^\d+(\.\d{1,2})?$/.test(t) ? Number(t) : NaN;
  }

  const preparar = (lista) => lista.map((dados) => ({ dados: { ...dados }, incluir: !dados.repetido }));
  const marcados = (itens) => itens.filter((i) => i.incluir);
  const temInvalido = (itens) => marcados(itens).some((i) => i.valorInvalido || i.diaInvalido);
  const paraEnviar = (itens) => marcados(itens).map(({ dados: d }) => ({
    tipo: d.tipo, valor: d.valor, dia: d.dia, categoria: d.categoria, descricao: d.descricao, forma: d.forma,
  }));

  function linhaEditavel(item, categorias, aoMudar) {
    const d = item.dados;
    const li = no('li', `print__item print__item--edit${item.incluir ? '' : ' is-fora'}`);

    const caixa = no('input');
    caixa.type = 'checkbox';
    caixa.checked = item.incluir;
    caixa.setAttribute('aria-label', `Importar ${d.descricao || 'lançamento'}`);
    caixa.addEventListener('change', () => {
      item.incluir = caixa.checked;
      li.classList.toggle('is-fora', !item.incluir);
      aoMudar?.();
    });

    const campo = (rotulo, el, classe = '') => {
      const caixaDoCampo = no('label', `print__campo ${classe}`);
      caixaDoCampo.append(no('span', null, rotulo), el);
      return caixaDoCampo;
    };

    const descricao = no('input', 'input');
    descricao.maxLength = 200;
    descricao.value = d.descricao || '';
    descricao.addEventListener('input', () => { d.descricao = descricao.value.trim() || null; });

    const valor = no('input', 'input num');
    valor.inputMode = 'decimal';
    valor.value = d.valor.toFixed(2).replace('.', ',');
    valor.addEventListener('input', () => {
      const lido = lerValor(valor.value);
      item.valorInvalido = !(lido > 0);
      valor.setAttribute('aria-invalid', String(item.valorInvalido));
      if (lido > 0) d.valor = lido;
    });

    const dia = no('input', 'input num');
    dia.type = 'date';
    dia.value = d.dia;
    dia.addEventListener('input', () => {
      item.diaInvalido = !DATA_VALIDA.test(dia.value);
      dia.setAttribute('aria-invalid', String(item.diaInvalido));
      if (!item.diaInvalido) d.dia = dia.value;
    });

    const nomes = categorias.length ? categorias : [d.categoria || 'outros'];
    const categoria = no('select', 'input');
    categoria.append(...nomes.map((n) => new Option(maiuscula(n), n)));
    categoria.value = nomes.find((n) => n.toLowerCase() === (d.categoria || '').toLowerCase()) || 'outros';
    d.categoria = categoria.value || null;
    categoria.addEventListener('change', () => { d.categoria = categoria.value; });

    const tipo = no('button');
    tipo.type = 'button';
    tipo.title = 'Clique para trocar entre entrada e saída';
    const pintarTipo = () => { tipo.textContent = TIPOS[d.tipo]; tipo.className = `print__tipo print__tipo--${d.tipo}`; };
    tipo.addEventListener('click', () => { d.tipo = d.tipo === 'entradas' ? 'saidas' : 'entradas'; pintarTipo(); });
    pintarTipo();

    li.append(caixa, campo('Descrição', descricao, 'print__campo--descricao'), campo('Valor (R$)', valor),
      campo('Dia', dia), campo('Categoria', categoria), campo('Tipo', tipo));
    if (d.repetido) li.append(no('small', 'print__repetido', 'Já existe no extrato com o mesmo dia, tipo e valor.'));
    return li;
  }

  // A lista em que cada campo pode ser corrigido. aoMudar: marcou/desmarcou.
  function editor(itens, categorias, aoMudar) {
    const ul = no('ul', 'print__lista');
    ul.append(...itens.map((item) => linhaEditavel(item, categorias, aoMudar)));
    const caixa = no('div', 'print');
    caixa.append(ul);
    return caixa;
  }

  // Confere tipo e tamanho e devolve a imagem como data URL.
  async function lerImagem(arquivo) {
    if (!/^image\/(png|jpeg|webp)$/.test(arquivo.type)) throw new Error('Use um print em PNG, JPG ou WebP.');
    if (arquivo.size > 5 * 1024 * 1024) throw new Error('A imagem passa de 5 MB. Recorte só as transações.');
    return new Promise((resolve, reject) => {
      const leitor = new FileReader();
      leitor.onload = () => resolve(leitor.result);
      leitor.onerror = () => reject(new Error('Não consegui abrir esse arquivo.'));
      leitor.readAsDataURL(arquivo);
    });
  }

  const ERRO_CAMPOS = 'Há um valor ou dia inválido. Informe um valor maior que zero (como 32,50) e uma data válida.';

  window.Importacao = { preparar, marcados, temInvalido, paraEnviar, editor, lerImagem, lerValor, ERRO_CAMPOS };
})();
