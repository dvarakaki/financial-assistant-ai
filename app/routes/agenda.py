"""
As rotas da tela Agenda (agenda.html).

Finas como as do quadro: validam o contrato (app.schemas) e chamam
app.agenda, que é o mesmo código que as tools do assessor usam. Banco fora
do ar vira 503 com uma frase que a tela mostra como está.

Google Agenda (app.google_agenda): a leitura junta os eventos de lá, lidos em
paralelo com o banco; cada escrita acorda o envio para o Google depois do
commit; e /agenda/google/{id} muda ou apaga um evento que só existe lá.
"""

import logging
from datetime import date

import httpx

from fastapi import APIRouter, HTTPException, Query, Response
from psycopg2 import Error as ErroPostgres

from app import agenda, google_agenda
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
    """Os eventos que tocam os dias de `de` a `ate` (até 100 dias), os daqui
    e os do Google Agenda, se estiver conectado."""
    try:
        agenda.conferir_periodo(de, ate)
    except agenda.EventoInvalido as erro:
        raise HTTPException(status_code=422, detail=str(erro))
    leitura = google_agenda.iniciar_leitura(de, ate)
    try:
        eventos = agenda.listar(de, ate)
    except (ErroPostgres, RuntimeError) as erro:
        raise _banco_indisponivel(erro)
    do_google, google = google_agenda.terminar_leitura(leitura)
    if google.get("conectado"):
        google_agenda.agendar_se_preciso()
    return {
        "de": de.isoformat(), "ate": ate.isoformat(), "hoje": agenda.hoje().isoformat(),
        "eventos": google_agenda.juntar(eventos, do_google), "google": google,
    }


def _escrever(funcao, *args) -> dict:
    try:
        resultado = funcao(*args)
    except agenda.EventoNaoEncontrado:
        raise _nao_encontrado()
    except agenda.EventoInvalido as erro:
        raise HTTPException(status_code=422, detail=str(erro))
    except (ErroPostgres, RuntimeError) as erro:
        raise _banco_indisponivel(erro)
    google_agenda.agendar()   # gravado: a cópia no Google acompanha em segundo plano
    return resultado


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


# ---------------------------------------------------------------- eventos que só existem no Google

def _no_google(funcao, *args) -> dict:
    try:
        return funcao(*args)
    except google_agenda.EventoNaoExiste as erro:
        raise HTTPException(status_code=404, detail=str(erro))
    except google_agenda.SomenteLeitura as erro:
        raise HTTPException(status_code=403, detail=str(erro))
    except (google_agenda.NaoConectado, google_agenda.Reconectar) as erro:
        raise HTTPException(status_code=409, detail=str(erro))
    except agenda.EventoInvalido as erro:
        raise HTTPException(status_code=422, detail=str(erro))
    except google_agenda.GoogleErro as erro:
        raise HTTPException(status_code=502, detail=str(erro))
    except httpx.HTTPError as erro:
        log.warning("Agenda: Google fora do ar: %s", erro)
        raise HTTPException(status_code=502, detail="Não consegui falar com o Google Agenda agora. Tente de novo.")
    except (ErroPostgres, RuntimeError) as erro:
        raise _banco_indisponivel(erro)


@router.patch("/google/{google_id}")
def editar_do_google(google_id: str, mudancas: EventoEdicao) -> dict:
    return _no_google(google_agenda.editar_do_google, google_id, mudancas.model_dump(exclude_unset=True))


@router.delete("/google/{google_id}", status_code=204)
def apagar_do_google(google_id: str) -> Response:
    """Apaga no Google (fica 30 dias na lixeira de lá: dá para desfazer)."""
    _no_google(google_agenda.apagar_do_google, google_id)
    return Response(status_code=204)


@router.post("/google/{google_id}/restaurar")
def restaurar_do_google(google_id: str) -> dict:
    return _no_google(google_agenda.restaurar_do_google, google_id)
