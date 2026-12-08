"""
Rotas dos lançamentos financeiros fora do chat.

O dia a dia (registrar, consultar, resumir) continua pelo chat. Aqui ficam
o painel do mês (app.painel, só leitura) e o que a pessoa faz de vez em
quando e quer fazer com calma, vendo os números: apagar os lançamentos para
recomeçar do zero (app.lancamentos, que guarda uma cópia do que sai em
transactions_removidas).
"""

import logging
from datetime import date, datetime

from fastapi import APIRouter, HTTPException, Query
from psycopg2 import Error as ErroPostgres

from app import lancamentos, painel
from app.schemas import LimparLancamentosRequest

log = logging.getLogger(__name__)

router = APIRouter(prefix="/financeiro", tags=["financeiro"])

_SEM_BANCO = "Não consegui falar com o banco de dados agora. Tente de novo em instantes."


@router.get("/painel")
def ler_painel(
    mes: str | None = Query(default=None, pattern=r"^(19|20)\d{2}-(0[1-9]|1[0-2])$",
                            description="Mês no formato AAAA-MM (padrão: o mês atual)."),
) -> dict:
    """Os números do mês: gastos, entradas, saldo, categorias, maiores gastos,
    gastos por dia e a evolução dos últimos meses. Um mês futuro vira o atual."""
    hoje = datetime.now(painel.FUSO).date()
    escolhido = date(int(mes[:4]), int(mes[5:]), 1) if mes else hoje
    try:
        return painel.ler_painel(escolhido, hoje)
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Financeiro: falha ao montar o painel: %s", erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)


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
