import hashlib
import json
import logging
import threading
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from app import acordado
from app.routes.chat import router as chat_router
from app.config import validar_config
from app.routes.sessions import router as sessions_router
from app.routes.perfil import router as perfil_router
from app.routes.monitor import router as monitor_router
from app.routes.quadro import router as quadro_router
from app.routes.financeiro import router as financeiro_router
from app.routes.agenda import router as agenda_router
from app.routes.google import router as google_router
from app.routes.whatsapp import router as whatsapp_router
from app.auth import (
    ROTAS_ABERTAS,
    origem_aceita,
    router as auth_router,
    usuario_da_requisicao,
)
from app.config import FRONTEND_DIR
from app.infra.db import definir_usuario, restaurar_usuario

log = logging.getLogger(__name__)

for _problema in validar_config():
    print(f"[config] ATENÇÃO: {_problema}")


def _preparar_banco() -> None:
    """Migra o Postgres (contas e isolamento por conta) e passa para a conta
    do dono as conversas e o perfil gravados antes das contas existirem.
    Numa thread: o servidor sobe mesmo com o banco demorando, e a primeira
    requisição que precisar do Postgres espera a migração terminar."""
    try:
        from app.contas import dono_id
        from app.infra.schema import garantir_schema

        garantir_schema()
        dono = dono_id()
        print("[contas] esquema pronto; isolamento por conta ativo")
    except Exception as erro:
        print(f"[contas] ATENÇÃO: migração do Postgres falhou: {type(erro).__name__}: {erro}")
        return
    if not dono:
        return
    try:
        from app.memory import adotar_dados_antigos
        from app.perfil import adotar_perfil_antigo

        adotar_dados_antigos(dono)
        adotar_perfil_antigo(dono)
    except Exception as erro:
        print(f"[contas] dados antigos do Mongo/Qdrant não migraram agora: {type(erro).__name__}: {erro}")


@asynccontextmanager
async def _ciclo(_app: FastAPI):
    threading.Thread(target=_preparar_banco, name="preparar-banco", daemon=True).start()
    cutucoes = acordado.iniciar()
    yield
    if cutucoes:
        cutucoes.set()


app = FastAPI(
    title="AssessorIA",
    description="Assessor financeiro e de agenda com LangChain e LangGraph",
    version="0.2.0",
    lifespan=_ciclo,
)

app.include_router(chat_router)
app.include_router(sessions_router)
app.include_router(perfil_router)
app.include_router(monitor_router)
app.include_router(quadro_router)
app.include_router(financeiro_router)
app.include_router(agenda_router)
app.include_router(google_router)
app.include_router(whatsapp_router)
app.include_router(auth_router)

# Abertas sem login. /sobre.html e /privacidade.html são a página inicial e a
# política de privacidade que o Google exige, abertas, para publicar o app
# OAuth. A tela de login e o que ela carrega (CSS, JS, ícone) também.
_ROTAS_PUBLICAS = (
    "/health", "/webhook/whatsapp", "/sobre.html", "/privacidade.html",
    "/login.html", "/assets/", "/favicon.ico", *ROTAS_ABERTAS,
    # o que o navegador busca para instalar o site como app (PWA)
    "/manifest.webmanifest", "/sw.js", "/offline.html",
)


def _publica(caminho: str) -> bool:
    for rota in _ROTAS_PUBLICAS:
        if rota.endswith("/"):
            if caminho.startswith(rota):
                return True
        elif caminho in (rota, rota + "/"):
            return True
    return False


def _pedir_login(request: Request):
    """Página HTML vai para a tela de login; chamada de API recebe 401.
    Sem o cabeçalho WWW-Authenticate, o navegador não abre a caixa nativa."""
    aceita_html = "text/html" in request.headers.get("accept", "")
    if request.method == "GET" and aceita_html:
        destino = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(f"/login.html?next={quote(destino, safe='')}", status_code=303)
    return JSONResponse(status_code=401, content={"detail": "Login necessário."})


_CABECALHOS_DE_SEGURANCA = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


@app.middleware("http")
async def exigir_login(request: Request, call_next):
    """Toda rota e toda tela pedem uma sessão válida, de qualquer lugar (o
    acesso local sem senha acabou: cada conta tem os próprios dados).

    A conta da sessão vai para request.state.usuario e para a ContextVar que
    app/infra/db.py usa para prender a conexão do Postgres a essa conta."""
    caminho = request.url.path
    if not caminho.startswith("/webhook/") and not origem_aceita(request):
        return JSONResponse(status_code=403, content={"detail": "Pedido recusado: veio de outro site."})

    usuario = None
    if not _publica(caminho):
        try:
            usuario = await run_in_threadpool(usuario_da_requisicao, request)
        except Exception as erro:
            log.exception("login: não consegui conferir a sessão: %s", erro)
            return JSONResponse(
                status_code=503,
                content={"detail": "Não consegui conferir o seu login agora. Tente de novo em instantes."},
            )
        if not usuario:
            return _pedir_login(request)
    request.state.usuario = usuario

    marca = definir_usuario(usuario["id"] if usuario else None)
    try:
        resposta = await call_next(request)
    finally:
        restaurar_usuario(marca)

    for nome, valor in _CABECALHOS_DE_SEGURANCA.items():
        resposta.headers.setdefault(nome, valor)
    if request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https":
        resposta.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    # Tela (HTML, CSS, JS): o navegador confere a versão a cada carga (um 304
    # barato, pelo ETag). Sem isso, depois de um deploy ele podia juntar um
    # chat.js novo com um chat.css velho do cache.
    if caminho == "/" or caminho.startswith("/assets/") or caminho.endswith((".html", ".js", ".webmanifest")):
        resposta.headers.setdefault("Cache-Control", "no-cache")
    elif usuario:
        # Resposta com dados de uma conta não fica em cache compartilhado.
        resposta.headers.setdefault("Cache-Control", "private, no-store")
    return resposta


@app.get("/health")
def health() -> dict:
    from app.infra import schema

    problemas = validar_config()
    return {
        "status": "ok",
        "banco": schema.estado,
        "problemas_de_configuracao": problemas
    }


@app.get("/sw.js", include_in_schema=False)
def service_worker() -> Response:
    """O service worker com a versão e a lista dos arquivos da tela. Mudou
    qualquer arquivo, muda este texto, e o navegador monta um cache novo."""
    versao = hashlib.sha256()
    arquivos = []
    for arquivo in sorted(FRONTEND_DIR.rglob("*")):
        if not arquivo.is_file():
            continue
        info = arquivo.stat()
        caminho = arquivo.relative_to(FRONTEND_DIR).as_posix()
        versao.update(f"{caminho}:{info.st_size}:{info.st_mtime_ns};".encode())
        if caminho.startswith("assets/") and arquivo.suffix in (".css", ".js", ".svg"):
            arquivos.append(f"/{caminho}")
    texto = (FRONTEND_DIR / "sw.js").read_text(encoding="utf-8")
    texto = texto.replace("__VERSAO__", versao.hexdigest()[:12]).replace("/*__ARQUIVOS__*/", json.dumps(arquivos)[1:-1])
    return Response(texto, media_type="text/javascript")


if (FRONTEND_DIR / "index.html").exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
else:
    @app.get("/", tags=["infra"])
    def raiz() -> dict:
        return {"mensagem": "API do Assessor no ar. O frontend ainda não foi criado"}
