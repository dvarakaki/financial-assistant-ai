"""
Conexão com o Google Agenda (a janela "Google Agenda" da tela Agenda).

O login é a página de consentimento do Google: /google/conectar manda para
lá e o Google devolve em /google/retorno, que guarda a conta e volta para a
agenda. O cliente OAuth é de "app instalado", e esse tipo só aceita voltar
para o próprio computador (127.0.0.1/localhost): no Render a tela explica
que a conexão se faz pelo app local, e ela vale lá também (o banco é o mesmo).
"""

import logging
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from psycopg2 import Error as ErroPostgres

from app import google_agenda
from app.auth import eh_externo

log = logging.getLogger(__name__)

router = APIRouter(prefix="/google", tags=["google"])

_LOCAL = {"127.0.0.1", "localhost", "::1", "[::1]"}
_SEM_BANCO = "Não consegui falar com o banco de dados agora. Tente de novo em instantes."


def _pode_conectar(request: Request) -> bool:
    return not eh_externo(request) and (request.url.hostname or "") in _LOCAL


def _voltar(**params) -> RedirectResponse:
    return RedirectResponse("/agenda.html?" + urlencode(params), status_code=303)


@router.get("/estado")
def estado(request: Request) -> dict:
    try:
        return google_agenda.estado(pode_conectar=_pode_conectar(request))
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Google: estado sem banco: %s", erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)


@router.get("/conectar")
def conectar(request: Request):
    """Abre a página de consentimento do Google."""
    if not _pode_conectar(request):
        return _voltar(google="fora")
    retorno = f"{request.url.scheme}://{request.url.netloc}/google/retorno"
    try:
        return RedirectResponse(google_agenda.link_de_conexao(retorno), status_code=303)
    except google_agenda.GoogleErro as erro:
        return _voltar(google="erro", motivo=str(erro))


@router.get("/retorno")
def retorno(state: str = Query(""), code: str = Query(""), error: str = Query("")):
    """O Google volta para cá com o código (ou com o motivo da recusa)."""
    if error:
        motivo = "Você cancelou a conexão no Google." if error == "access_denied" else f"O Google respondeu: {error}."
        return _voltar(google="erro", motivo=motivo)
    try:
        google_agenda.concluir_conexao(state, code)
    except google_agenda.GoogleErro as erro:
        return _voltar(google="erro", motivo=str(erro))
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Google: conexão sem banco: %s", erro)
        return _voltar(google="erro", motivo=_SEM_BANCO)
    except Exception as erro:   # rede até o Google
        log.exception("Google: conexão falhou: %s", erro)
        return _voltar(google="erro", motivo="Não consegui falar com o Google agora. Tente de novo.")
    return _voltar(google="conectado")


@router.post("/desconectar")
def desconectar(request: Request) -> dict:
    try:
        google_agenda.desconectar()
        return google_agenda.estado(pode_conectar=_pode_conectar(request))
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Google: desconectar sem banco: %s", erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)


@router.post("/sincronizar")
def sincronizar(request: Request) -> dict:
    """Envia agora o que estiver pendente e devolve a situação."""
    try:
        resultado = google_agenda.sincronizar()
        return {**google_agenda.estado(pode_conectar=_pode_conectar(request)), "resultado": resultado}
    except (ErroPostgres, RuntimeError) as erro:
        log.exception("Google: sincronizar sem banco: %s", erro)
        raise HTTPException(status_code=503, detail=_SEM_BANCO)
