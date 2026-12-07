"""
Login do chat web quando ele roda fora da máquina (Render, túnel).

Antes o navegador mostrava a caixa nativa do HTTP Basic, que não dá para
estilizar. Agora a tela /login.html manda usuário e senha para
POST /auth/login, que devolve um cookie assinado (HttpOnly). O middleware em
main.py aceita esse cookie e continua aceitando HTTP Basic, para quem usa
curl ou scripts.

Não há variável nova: a chave que assina o cookie é derivada de
ACESSO_WEB_USUARIO + ACESSO_WEB_SENHA. Trocar a senha no Render derruba todas
as sessões abertas.
"""

import base64
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from functools import lru_cache

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.config import ACESSO_WEB_SENHA, ACESSO_WEB_USUARIO

COOKIE_SESSAO = "assessoria_sessao"
VALIDADE_SEGUNDOS = 7 * 24 * 60 * 60

# Cabeçalhos que túneis (ngrok, cloudflared) e hospedagens (Render, Railway)
# acrescentam. Quem abre o navegador direto em 127.0.0.1 não os tem.
CABECALHOS_DE_PROXY = ("x-forwarded-for", "cf-connecting-ip", "x-real-ip", "forwarded")

# Limite de tentativas erradas por IP, para a senha não ser adivinhada no braço.
_MAX_FALHAS = 8
_JANELA_FALHAS_SEGUNDOS = 15 * 60
_falhas: dict[str, deque[float]] = defaultdict(deque)


def eh_externo(request: Request) -> bool:
    return any(c in request.headers for c in CABECALHOS_DE_PROXY)


def login_configurado() -> bool:
    return bool(ACESSO_WEB_SENHA)


def credenciais_validas(usuario: str, senha: str) -> bool:
    if not login_configurado():
        return False
    usuario_ok = secrets.compare_digest(usuario.encode(), ACESSO_WEB_USUARIO.encode())
    senha_ok = secrets.compare_digest(senha.encode(), ACESSO_WEB_SENHA.encode())
    return usuario_ok and senha_ok


# ---------------------------------------------------------------- cookie

@lru_cache(maxsize=1)
def _chave() -> bytes:
    # PBKDF2 (lento de propósito): quem copiar um cookie não consegue testar
    # senhas candidatas contra a assinatura em ritmo de força bruta.
    segredo = f"{ACESSO_WEB_USUARIO}:{ACESSO_WEB_SENHA}".encode()
    return hashlib.pbkdf2_hmac("sha256", segredo, b"assessoria-sessao-v1", 200_000)


def _assinar(corpo: str) -> str:
    return hmac.new(_chave(), corpo.encode(), hashlib.sha256).hexdigest()


def criar_token(usuario: str) -> str:
    expira = int(time.time()) + VALIDADE_SEGUNDOS
    corpo = base64.urlsafe_b64encode(f"{usuario}|{expira}".encode()).decode()
    return f"{corpo}.{_assinar(corpo)}"


def usuario_do_cookie(request: Request) -> str | None:
    if not login_configurado():
        return None
    corpo, _, assinatura = request.cookies.get(COOKIE_SESSAO, "").partition(".")
    if not corpo or not assinatura:
        return None
    if not hmac.compare_digest(assinatura, _assinar(corpo)):
        return None
    try:
        usuario, _, expira = base64.urlsafe_b64decode(corpo.encode()).decode().rpartition("|")
        if int(expira) < time.time():
            return None
    except (ValueError, UnicodeDecodeError):
        return None
    return usuario or None


def usuario_do_basic(request: Request) -> str | None:
    """Usuário e senha no cabeçalho Authorization (curl, scripts)."""
    tipo, _, valor = request.headers.get("authorization", "").partition(" ")
    if tipo.lower() != "basic":
        return None
    try:
        usuario, _, senha = base64.b64decode(valor).decode("utf-8").partition(":")
    except (ValueError, UnicodeDecodeError):
        return None
    return usuario if credenciais_validas(usuario, senha) else None


def usuario_autenticado(request: Request) -> str | None:
    return usuario_do_cookie(request) or usuario_do_basic(request)


# ---------------------------------------------------------------- tentativas

def _ip(request: Request) -> str:
    encaminhado = request.headers.get("x-forwarded-for", "")
    if encaminhado:
        return encaminhado.split(",")[0].strip()
    return request.client.host if request.client else "desconhecido"


def _falhas_recentes(ip: str) -> deque[float]:
    fila = _falhas[ip]
    limite = time.monotonic() - _JANELA_FALHAS_SEGUNDOS
    while fila and fila[0] < limite:
        fila.popleft()
    if not fila:
        _falhas.pop(ip, None)
        return deque()
    return fila


# ---------------------------------------------------------------- rotas

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    usuario: str = Field(..., min_length=1, max_length=200)
    senha: str = Field(..., min_length=1, max_length=500)


def _https(request: Request) -> bool:
    return (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"
    )


@router.post("/login")
def login(dados: LoginRequest, request: Request) -> JSONResponse:
    """Confere usuário e senha e devolve o cookie da sessão (7 dias)."""
    ip = _ip(request)
    if len(_falhas_recentes(ip)) >= _MAX_FALHAS:
        return JSONResponse(
            status_code=429,
            content={"detail": "Muitas tentativas seguidas. Aguarde alguns minutos e tente de novo."},
        )
    if not login_configurado():
        return JSONResponse(
            status_code=503,
            content={"detail": "O login não está configurado neste servidor (falta ACESSO_WEB_SENHA)."},
        )
    if not credenciais_validas(dados.usuario, dados.senha):
        _falhas[ip].append(time.monotonic())
        return JSONResponse(status_code=401, content={"detail": "Usuário ou senha incorretos."})

    _falhas.pop(ip, None)
    resposta = JSONResponse(content={"usuario": dados.usuario})
    resposta.set_cookie(
        COOKIE_SESSAO,
        criar_token(dados.usuario),
        max_age=VALIDADE_SEGUNDOS,
        httponly=True,
        samesite="lax",
        secure=_https(request),
        path="/",
    )
    return resposta


@router.post("/logout")
def logout() -> JSONResponse:
    resposta = JSONResponse(content={"ok": True})
    resposta.delete_cookie(COOKIE_SESSAO, path="/")
    return resposta


@router.get("/sessao")
def sessao(request: Request) -> dict:
    """O que a interface precisa saber: se esta conexão exige login e quem entrou."""
    usuario = usuario_autenticado(request)
    return {
        "protegido": eh_externo(request) and login_configurado(),
        "autenticado": usuario is not None,
        "usuario": usuario,
    }
