import base64
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from app.routes.chat import router as chat_router
from app.config import validar_config  
from app.routes.sessions import router as sessions_router
from app.routes.perfil import router as perfil_router
from app.routes.monitor import router as monitor_router
from fastapi.middleware.cors import CORSMiddleware
from app.routes.whatsapp import router as whatsapp_router
from app.config import (
    ACESSO_WEB_SENHA,
    ACESSO_WEB_USUARIO,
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
app.include_router(whatsapp_router)

# Cabeçalhos que túneis (ngrok, cloudflared) e hospedagens (Render, Railway)
# acrescentam. Quem abre o navegador direto em 127.0.0.1 não os tem.
_CABECALHOS_DE_PROXY = ("x-forwarded-for", "cf-connecting-ip", "x-real-ip", "forwarded")
_ROTAS_PUBLICAS = ("/webhook/whatsapp", "/health")


def _login_valido(request: Request) -> bool:
    """Confere o usuário e a senha que o navegador manda (HTTP Basic)."""
    tipo, _, valor = request.headers.get("authorization", "").partition(" ")
    if tipo.lower() != "basic":
        return False
    try:
        usuario, _, senha = base64.b64decode(valor).decode("utf-8").partition(":")
    except (ValueError, UnicodeDecodeError):
        return False
    usuario_ok = secrets.compare_digest(usuario.encode(), ACESSO_WEB_USUARIO.encode())
    senha_ok = secrets.compare_digest(senha.encode(), ACESSO_WEB_SENHA.encode())
    return usuario_ok and senha_ok


@app.middleware("http")
async def proteger_rotas_externas(request: Request, call_next):
    """Quem chega de fora (túnel ou Render) só passa direto para o webhook do
    WhatsApp e o /health. O resto pede login se ACESSO_WEB_SENHA estiver
    preenchida; sem ela, some (404) enquanto PROTEGER_ROTAS_EXTERNAS valer."""
    externo = any(c in request.headers for c in _CABECALHOS_DE_PROXY)
    if externo and not request.url.path.startswith(_ROTAS_PUBLICAS):
        if ACESSO_WEB_SENHA:
            if not _login_valido(request):
                return Response(
                    status_code=401,
                    headers={"WWW-Authenticate": 'Basic realm="AssessorIA", charset="UTF-8"'},
                )
        elif PROTEGER_ROTAS_EXTERNAS:
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
    return await call_next(request)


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