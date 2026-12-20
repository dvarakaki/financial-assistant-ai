"""
Print do extrato mandado no chat: um turno com caminho próprio.

A mensagem com imagem não passa pelo roteador nem pelos especialistas: eles
reescrevem a resposta com modelos de saída curta, e um extrato longo chegaria
cortado. Aqui o Gemini lê o print (app/print_extrato.py) e o assessor responde
com a lista lida, que a tela mostra num cartão editável.

Nada é gravado neste turno. O lançamento só acontece quando a pessoa confirma
o cartão (POST /chat/print/confirmar), com os valores que ela conferiu. A lista
fica guardada na mensagem do assessor (campo `importacao`), então o cartão
volta ao reabrir a conversa, e o estado dela impede lançar o mesmo duas vezes.
"""
from __future__ import annotations

import logging
import uuid

from app import lancamentos, print_extrato
from app.ao_vivo import AoVivo
from app.guardrail import anonimizar_entrada
from app.infra.db import como_usuario
from app.memory import mudar_importacao, salvar_mensagem

log = logging.getLogger(__name__)

ORIGEM = "Print do extrato"


class JaImportado(Exception):
    """O cartão já foi confirmado (ou não existe nesta conversa). Vira 409."""


def _reais(valor: float) -> str:
    return "R$ " + f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _totais(itens: list[dict]) -> str:
    entradas = sum(i["valor"] for i in itens if i["tipo"] == "entradas")
    saidas = sum(i["valor"] for i in itens if i["tipo"] == "saidas")
    return f"entradas de {_reais(entradas)} e saídas de {_reais(saidas)}"


def _texto_da_leitura(itens: list[dict]) -> str:
    n = len(itens)
    texto = (
        f"Li {n} {'transação' if n == 1 else 'transações'} no print: {_totais(itens)}. "
        "**Nada foi lançado ainda.** Confira no cartão abaixo, corrija o que precisar e confirme."
    )
    repetidos = sum(1 for i in itens if i["repetido"])
    if repetidos:
        texto += (
            f" {repetidos} já {'parece' if repetidos == 1 else 'parecem'} estar no seu extrato "
            f"e {'ficou desmarcada' if repetidos == 1 else 'ficaram desmarcadas'}."
        )
    return texto


def ler_print(imagem: str, texto: str, session_id: str, user_id: str,
              ao_vivo: AoVivo | None = None) -> str:
    """Lê o print e devolve a resposta do assessor. Com transações, emite o
    evento "importacao" para a tela. Falha do modelo sobe (ErroDeLeitura)."""
    ao_vivo = ao_vivo or AoVivo()
    importacao = None
    with como_usuario(user_id):
        try:
            with ao_vivo.etapa("print"):
                mime, bruto = print_extrato.decodificar(imagem)
                itens = print_extrato.ler(mime, bruto, lancamentos.listar_categorias(), observacao=texto)
            if itens:
                with ao_vivo.etapa("repetidos"):
                    lancamentos.marcar_repetidos(itens)
                importacao = {"id": uuid.uuid4().hex, "estado": "pendente", "itens": itens}
                resposta = _texto_da_leitura(itens)
            else:
                resposta = "Não achei transações nesse print. Mande um que mostre a lista do extrato, com valores e datas."
        except print_extrato.LeituraInvalida as erro:
            resposta = str(erro)

        # A imagem não é guardada; só o registro de que ela veio.
        legenda, _ = anonimizar_entrada(texto)
        salvar_mensagem(session_id, "human", f"[Print do extrato]\n{legenda}".strip(), user_id=user_id)
        salvar_mensagem(session_id, "assistant", resposta, user_id=user_id,
                        rota="financeiro", importacao=importacao)
    ao_vivo.avisar({"type": "rota", "rota": "financeiro"})
    if importacao:
        ao_vivo.importacao = importacao
        ao_vivo.avisar({"type": "importacao", "importacao": importacao})
    return resposta


def confirmar(session_id: str, user_id: str, importacao_id: str, itens: list[dict]) -> dict:
    """Grava os lançamentos conferidos no cartão, todos ou nenhum. O estado
    muda antes de gravar: dois cliques (ou duas abas) não lançam em dobro."""
    if not mudar_importacao(session_id, user_id, importacao_id, "pendente", "importada"):
        raise JaImportado
    try:
        registros = lancamentos.criar_varios(itens, origem=ORIGEM)
    except BaseException:
        mudar_importacao(session_id, user_id, importacao_id, "importada", "pendente")
        raise

    n = len(registros)
    resposta = f"Pronto, lancei {n} {'transação' if n == 1 else 'transações'} do print: {_totais(itens)}."
    try:
        salvar_mensagem(session_id, "assistant", resposta, user_id=user_id,
                        rota="financeiro", registros=registros)
    except Exception as erro:  # já está no Postgres: o histórico não pode virar erro
        log.exception("print_chat: lançou, mas não salvou a resposta no histórico: %s", erro)
    return {"criados": n, "resposta": resposta}
