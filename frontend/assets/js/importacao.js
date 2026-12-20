// Conferência das transações lidas de um print: a lista editável e o resumo
// final, usados pelo chat (cartão na conversa) e pela tela Extrato (janela).
//
// Um item é { dados, incluir }, com dados = { tipo, valor, dia, descricao,
// categoria, forma, repetido }. Tudo que veio do print entra por textContent
// ou value, nunca por innerHTML.
(function () {
  'use strict';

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

  window.Importacao = { preparar, marcados, temInvalido, paraEnviar, lerImagem, lerValor, ERRO_CAMPOS };
})();
