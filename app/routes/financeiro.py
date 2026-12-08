"""
Rotas de manutenção dos lançamentos financeiros (tela Configurações).

O dia a dia (registrar, consultar, resumir) continua pelo chat. Aqui fica só
o que a pessoa faz de vez em quando e quer fazer com calma, vendo os números:
apagar os lançamentos para recomeçar do zero. O trabalho é de app.lancamentos
(que guarda uma cópia do que sai em transactions_removidas).
"""

import logging

from fastapi import APIRouter, HTTPException
from psycopg2 import Error as ErroPostgres

from app import lancamentos
from app.schemas import LimparLancamentosRequest

log = logging.getLogger(__name__)

router = APIRouter(prefix="/financeiro", tags=["financeiro"])

_SEM_BANCO = "Não consegui falar com o banco de dados agora. Tente de novo em instantes."


@router.get("/lancamentos/resumo")
def resumo() -> dict:
    """Quantos lançamentos existem e quanto somam (para a janela de confirmação)."""
    try:
        return lancamentos.ler_resumo(lancamentos.Filtros())
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Financeiro: falha ao ler o resumo: %s", erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)


@router.post("/lancamentos/limpar")
def limpar(pedido: LimparLancamentosRequest) -> dict:
    """Apaga todas as entradas e saídas (até ate_id, se veio). O quadro, a
    agenda e o perfil financeiro não são tocados."""
    try:
        apagados = lancamentos.limpar(lancamentos.Filtros(ate_id=pedido.ate_id))
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Financeiro: falha ao limpar os lançamentos: %s", erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)
    return {"apagados": apagados}
