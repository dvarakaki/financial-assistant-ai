"""
As rotas da tela Quadro (quadro.html).

Fino de propósito, como as outras rotas: valida o contrato (app.schemas) e
chama quem sabe fazer o trabalho (app.quadro). Banco fora do ar vira 503 com
uma frase que a tela mostra como está.
"""

import logging
from datetime import date

from fastapi import APIRouter, HTTPException, Response
from psycopg2 import Error as ErroPostgres

from app import quadro
from app.schemas import CartaoEdicao, CartaoNovo, MoverCartao, PontoRequest

log = logging.getLogger(__name__)

router = APIRouter(prefix="/quadro", tags=["quadro"])

_SEM_BANCO = "Não consegui falar com o banco de dados agora. Tente de novo em instantes."


def _banco_indisponivel(erro: Exception) -> HTTPException:
    log.exception("Quadro: falha no Postgres: %s", erro)
    return HTTPException(status_code=503, detail=_SEM_BANCO)


def _nao_encontrado() -> HTTPException:
    return HTTPException(status_code=404, detail="Esse cartão não existe mais. Atualize o quadro.")


@router.get("")
def ler(data: date | None = None) -> dict:
    """O quadro de um dia (padrão: hoje, no horário de Brasília): cartões,
    ponto e os compromissos da agenda naquele dia."""
    dia = data or quadro.hoje()
    try:
        conteudo = quadro.ler_dia(dia)
    except (ErroPostgres, RuntimeError) as erro:
        raise _banco_indisponivel(erro)

    compromissos, aviso = [], None
    try:
        compromissos = quadro.compromissos_do_dia(dia)
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Quadro: falha ao ler a agenda: %s", erro)
        aviso = "Não consegui ler os compromissos da agenda deste dia."

    return {
        "data": dia.isoformat(),
        "hoje": quadro.hoje().isoformat(),
        **conteudo,
        "compromissos": compromissos,
        "aviso_compromissos": aviso,
    }


@router.post("/cartoes", status_code=201)
def criar(cartao: CartaoNovo) -> dict:
    try:
        return quadro.criar_cartao(cartao.model_dump())
    except (ErroPostgres, RuntimeError) as erro:
        raise _banco_indisponivel(erro)


@router.patch("/cartoes/{cartao_id}")
def editar(cartao_id: int, mudancas: CartaoEdicao) -> dict:
    try:
        return quadro.editar_cartao(cartao_id, mudancas.model_dump(exclude_unset=True))
    except quadro.CartaoNaoEncontrado:
        raise _nao_encontrado()
    except (ErroPostgres, RuntimeError) as erro:
        raise _banco_indisponivel(erro)


@router.post("/cartoes/{cartao_id}/mover")
def mover(cartao_id: int, pedido: MoverCartao) -> dict:
    """Muda o cartão de coluna (ou de lugar na mesma coluna)."""
    try:
        return quadro.mover_cartao(cartao_id, pedido.coluna, pedido.ordem, pedido.dia_vista)
    except quadro.CartaoNaoEncontrado:
        raise _nao_encontrado()
    except (ErroPostgres, RuntimeError) as erro:
        raise _banco_indisponivel(erro)


@router.delete("/cartoes/{cartao_id}", status_code=204)
def excluir(cartao_id: int) -> Response:
    try:
        quadro.excluir_cartao(cartao_id)
    except quadro.CartaoNaoEncontrado:
        raise _nao_encontrado()
    except (ErroPostgres, RuntimeError) as erro:
        raise _banco_indisponivel(erro)
    return Response(status_code=204)


@router.put("/ponto/{dia}")
def registrar_ponto(dia: date, pedido: PontoRequest) -> dict:
    """Bate o ponto do dia: com horário, grava esse; sem, grava o de agora."""
    try:
        return {"dia": dia.isoformat(), "entrada": quadro.registrar_ponto(dia, pedido.entrada)}
    except (ErroPostgres, RuntimeError) as erro:
        raise _banco_indisponivel(erro)


@router.delete("/ponto/{dia}", status_code=204)
def apagar_ponto(dia: date) -> Response:
    try:
        quadro.apagar_ponto(dia)
    except (ErroPostgres, RuntimeError) as erro:
        raise _banco_indisponivel(erro)
    return Response(status_code=204)
