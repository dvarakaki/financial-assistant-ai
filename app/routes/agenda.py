"""
As rotas da tela Agenda (agenda.html).

Finas como as do quadro: validam o contrato (app.schemas) e chamam
app.agenda, que é o mesmo código que as tools do assessor usam. Banco fora
do ar vira 503 com uma frase que a tela mostra como está.
"""

import logging
from datetime import date

from fastapi import APIRouter, HTTPException, Query, Response
from psycopg2 import Error as ErroPostgres

from app import agenda
from app.schemas import EventoEdicao, EventoNovo

log = logging.getLogger(__name__)

router = APIRouter(prefix="/agenda", tags=["agenda"])

_SEM_BANCO = "Não consegui falar com o banco de dados agora. Tente de novo em instantes."


def _banco_indisponivel(erro: Exception) -> HTTPException:
    log.exception("Agenda: falha no Postgres: %s", erro)
    return HTTPException(status_code=503, detail=_SEM_BANCO)


def _nao_encontrado() -> HTTPException:
    return HTTPException(status_code=404, detail="Esse evento não existe mais. Atualize a agenda.")


@router.get("/eventos")
def listar(
    de: date = Query(..., description="Primeiro dia (AAAA-MM-DD), no horário de Brasília."),
    ate: date = Query(..., description="Último dia, inclusive."),
) -> dict:
    """Os eventos que tocam os dias de `de` a `ate` (até 100 dias)."""
    try:
        eventos = agenda.listar(de, ate)
    except agenda.EventoInvalido as erro:
        raise HTTPException(status_code=422, detail=str(erro))
    except (ErroPostgres, RuntimeError) as erro:
        raise _banco_indisponivel(erro)
    return {"de": de.isoformat(), "ate": ate.isoformat(), "hoje": agenda.hoje().isoformat(), "eventos": eventos}


def _escrever(funcao, *args) -> dict:
    try:
        return funcao(*args)
    except agenda.EventoNaoEncontrado:
        raise _nao_encontrado()
    except agenda.EventoInvalido as erro:
        raise HTTPException(status_code=422, detail=str(erro))
    except (ErroPostgres, RuntimeError) as erro:
        raise _banco_indisponivel(erro)


@router.post("/eventos", status_code=201)
def criar(pedido: EventoNovo) -> dict:
    return _escrever(agenda.criar_pela_tela, pedido.model_dump())


@router.patch("/eventos/{evento_id}")
def editar(evento_id: int, mudancas: EventoEdicao) -> dict:
    return _escrever(agenda.editar_pela_tela, evento_id, mudancas.model_dump(exclude_unset=True))


@router.delete("/eventos/{evento_id}", status_code=204)
def cancelar(evento_id: int) -> Response:
    """Cancela o evento (some da agenda). Dá para desfazer com /restaurar."""
    _escrever(agenda.cancelar_pela_tela, evento_id)
    return Response(status_code=204)


@router.post("/eventos/{evento_id}/restaurar")
def restaurar(evento_id: int) -> dict:
    return _escrever(agenda.restaurar_pela_tela, evento_id)
