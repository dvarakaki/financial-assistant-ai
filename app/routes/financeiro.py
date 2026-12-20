"""
Rotas dos lançamentos financeiros fora do chat.

O dia a dia (registrar, consultar, resumir) continua pelo chat. Aqui ficam
o painel do mês (app.painel, só leitura), o extrato completo com filtros e
CSV (app.extrato, só leitura) e o que a pessoa faz de vez em
quando e quer fazer com calma, vendo os números: apagar os lançamentos para
recomeçar do zero (app.lancamentos, que guarda uma cópia do que sai em
transactions_removidas).
"""

import logging
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from starlette.concurrency import run_in_threadpool
from fastapi.responses import Response
from psycopg2 import Error as ErroPostgres

from app import extrato, lancamentos, painel, print_extrato
from app.schemas import LancamentoEdicao, LancamentoNovo, LancamentosLote, LimparLancamentosRequest, PrintExtrato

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


def _filtros_do_extrato(de, ate, tipo, categoria, busca) -> extrato.Filtros:
    if de and ate and de > ate:
        de, ate = ate, de
    return extrato.Filtros(de=de, ate=ate, tipo=tipo, categoria=categoria or None, busca=busca or None)


@router.get("/extrato")
def ler_extrato(
    de: date | None = Query(default=None, description="Primeiro dia (AAAA-MM-DD)."),
    ate: date | None = Query(default=None, description="Último dia (AAAA-MM-DD)."),
    tipo: Literal["entradas", "saidas"] | None = Query(default=None),
    categoria: str | None = Query(default=None, max_length=64),
    busca: str | None = Query(default=None, max_length=80),
    pagina: int = Query(default=1, ge=1, le=10_000),
) -> dict:
    """Todos os lançamentos do filtro, 50 por página, com os totais do filtro
    inteiro e o saldo ao fim de cada dia."""
    try:
        return extrato.ler_extrato(_filtros_do_extrato(de, ate, tipo, categoria, busca), pagina)
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Financeiro: falha ao ler o extrato: %s", erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)


@router.get("/extrato.csv")
def baixar_extrato(
    de: date | None = Query(default=None),
    ate: date | None = Query(default=None),
    tipo: Literal["entradas", "saidas"] | None = Query(default=None),
    categoria: str | None = Query(default=None, max_length=64),
    busca: str | None = Query(default=None, max_length=80),
) -> Response:
    """O mesmo filtro do extrato, em CSV para planilha."""
    filtros = _filtros_do_extrato(de, ate, tipo, categoria, busca)
    try:
        corpo = extrato.gerar_csv(filtros)
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Financeiro: falha ao gerar o CSV do extrato: %s", erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)
    periodo = "-a-".join(d.isoformat() for d in (filtros.de, filtros.ate) if d) or "completo"
    return Response(
        content=corpo,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="extrato-{periodo}.csv"'},
    )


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


@router.get("/categorias")
def categorias() -> dict:
    """Os nomes das categorias, para os formulários."""
    try:
        return {"categorias": lancamentos.listar_categorias()}
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Financeiro: falha ao ler as categorias: %s", erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)


@router.post("/lancamentos", status_code=201)
def criar_lancamento(pedido: LancamentoNovo) -> dict:
    """Cria um lançamento digitado na tela (sem passar pelo chat)."""
    try:
        return lancamentos.criar(**pedido.model_dump())
    except lancamentos.LancamentoInvalido as erro:
        raise HTTPException(status_code=422, detail=str(erro))
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Financeiro: falha ao criar o lançamento: %s", erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)


@router.post("/importar-print")
async def importar_print(pedido: PrintExtrato) -> dict:
    """Lê um print do extrato do banco e devolve as transações encontradas,
    já como entrada ou saída. Não grava nada: a pessoa confere e confirma em
    POST /financeiro/lancamentos/lote."""
    try:
        mime, bruto = print_extrato.decodificar(pedido.imagem)
        categorias = await run_in_threadpool(lancamentos.listar_categorias)
        itens = await run_in_threadpool(print_extrato.ler, mime, bruto, categorias)
        await run_in_threadpool(lancamentos.marcar_repetidos, itens)
    except print_extrato.LeituraInvalida as erro:
        raise HTTPException(status_code=422, detail=str(erro))
    except print_extrato.ErroDeLeitura as erro:
        raise HTTPException(status_code=503, detail=str(erro))
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Financeiro: falha ao importar o print: %s", erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)
    return {"lancamentos": itens}


@router.post("/lancamentos/lote", status_code=201)
def criar_lote(pedido: LancamentosLote) -> dict:
    """Cria de uma vez os lançamentos conferidos de um print (tudo ou nada)."""
    try:
        criados = lancamentos.criar_varios(
            [item.model_dump() for item in pedido.lancamentos], origem="Print do extrato"
        )
    except lancamentos.LancamentoInvalido as erro:
        raise HTTPException(status_code=422, detail=str(erro))
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Financeiro: falha ao criar o lote: %s", erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)
    return {"criados": len(criados)}


@router.put("/lancamentos/{id_}")
def editar_lancamento(id_: int, pedido: LancamentoEdicao) -> dict:
    """Altera os campos enviados de um lançamento."""
    try:
        feito = lancamentos.editar(id_, pedido.model_dump(exclude_unset=True))
    except lancamentos.LancamentoInvalido as erro:
        raise HTTPException(status_code=422, detail=str(erro))
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Financeiro: falha ao editar o lançamento %s: %s", id_, erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)
    if feito is None:
        raise HTTPException(status_code=404, detail="Esse lançamento não existe mais.")
    return feito


@router.delete("/lancamentos/{id_}")
def apagar_lancamento(id_: int) -> dict:
    """Apaga um lançamento (guarda uma cópia em transactions_removidas)."""
    try:
        apagou = lancamentos.apagar_lancamento(id_)
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Financeiro: falha ao apagar o lançamento %s: %s", id_, erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)
    if not apagou:
        raise HTTPException(status_code=404, detail="Esse lançamento não existe mais.")
    return {"apagado": id_}
