from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from app.routes.chat import router as chat_router
from app.config import validar_config
from app.routes.sessions import router as sessions_router
from app.routes.perfil import router as perfil_router
from app.routes.monitor import router as monitor_router
from app.routes.quadro import router as quadro_router
from app.routes.financeiro import router as financeiro_router
from app.routes.agenda import router as agenda_router
from app.routes.google import router as google_router
from fastapi.middleware.cors import CORSMiddleware
from app.routes.whatsapp import router as whatsapp_router
from app.auth import (
    eh_externo,
    login_configurado,
    router as auth_router,
    usuario_autenticado,
)
from app.config import (
    FRONTEND_DIR,
    PROTEGER_ROTAS_EXTERNAS,
)

for _problema in validar_config():
    print(f"[config] ATENÇÃO: {_problema}")
    
app = FastAPI(
    title="AssessorIA",
    description="Assessor financeiro e de agenda com LangChain e LangGraph",
    version="0.1.0",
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

# /sobre.html e /privacidade.html são a página inicial e a política de
# privacidade que o Google exige, abertas, para publicar o app OAuth.
_ROTAS_PUBLICAS = ("/webhook/whatsapp", "/health", "/sobre.html", "/privacidade.html")
# A tela de login e o que ela carrega (CSS, JS, ícone): abertos para quem
# ainda não entrou, mas só quando o login está configurado.
_ROTAS_DO_LOGIN = ("/auth/", "/assets/", "/login.html", "/favicon.ico")


def _pedir_login(request: Request):
    """Página HTML vai para a tela de login; chamada de API recebe 401.
    Sem o cabeçalho WWW-Authenticate, o navegador não abre a caixa nativa."""
    aceita_html = "text/html" in request.headers.get("accept", "")
    if request.method == "GET" and aceita_html:
        destino = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(f"/login.html?next={quote(destino, safe='')}", status_code=303)
    return JSONResponse(status_code=401, content={"detail": "Login necessário."})


@app.middleware("http")
async def proteger_rotas_externas(request: Request, call_next):
    """Quem chega de fora (túnel ou Render) só passa direto para o webhook do
    WhatsApp e o /health. O resto pede login se ACESSO_WEB_SENHA estiver
    preenchida; sem ela, some (404) enquanto PROTEGER_ROTAS_EXTERNAS valer."""
    caminho = request.url.path
    if eh_externo(request) and not caminho.startswith(_ROTAS_PUBLICAS):
        if login_configurado():
            if not caminho.startswith(_ROTAS_DO_LOGIN) and not usuario_autenticado(request):
                return _pedir_login(request)
        elif PROTEGER_ROTAS_EXTERNAS:
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
    resposta = await call_next(request)
    # Tela (HTML, CSS, JS): o navegador confere a versão a cada carga (um 304
    # barato, pelo ETag). Sem isso, depois de um deploy ele podia juntar um
    # chat.js novo com um chat.css velho do cache.
    if caminho == "/" or caminho.startswith("/assets/") or caminho.endswith(".html"):
        resposta.headers.setdefault("Cache-Control", "no-cache")
    return resposta


@app.get("/health")
def health() -> dict:
    problemas = validar_config()
    return {
        "status": "ok",
        "problemas_de_configuracao": problemas
    }

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

if (FRONTEND_DIR / "index.html").exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
else:
    @app.get("/", tags=["infra"])
    def raiz() -> dict:
        return {"mensagem": "API do Assessor no ar. O frontend ainda não foi criado"}