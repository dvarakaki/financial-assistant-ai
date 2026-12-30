"""
Login e cadastro do AssessorIA.

Cada pessoa tem a própria conta (e-mail e senha) e só vê os próprios dados:
o Postgres filtra por conta (app/infra/db.py) e o Mongo/Qdrant recebem o id
da conta em toda leitura e escrita.

  POST /auth/cadastro      cria a conta e já entra
  POST /auth/login         confere e-mail e senha e abre a sessão
  POST /auth/logout        fecha a sessão (o cookie deixa de valer na hora)
  GET  /auth/sessao        quem está logado (a tela pergunta ao abrir)
  GET  /auth/conta         dados da conta para a tela Configurações
  PATCH /auth/conta        muda nome e e-mail (e-mail pede a senha atual)
  POST /auth/senha         troca a senha e fecha as outras sessões
  POST /auth/sair-dos-outros   fecha as sessões dos outros aparelhos

Proteções:
  - senha com Argon2id (app/senhas.py); sessão no banco, só o hash do token;
  - cookie HttpOnly, SameSite=Lax e Secure no HTTPS;
  - pedidos que mudam algo (POST, PUT, PATCH, DELETE) vindos de outro site
    são recusados (Origin / Sec-Fetch-Site), além do SameSite;
  - tentativas erradas limitadas por IP e por e-mail; cadastro limitado por IP;
  - a resposta de login errado é a mesma com e sem conta para o e-mail.

Cadastro aberto por padrão. CADASTRO_ABERTO=false fecha; CADASTRO_CONVITE
exige um código para criar conta (os modelos de IA gratuitos têm cota diária
e quem tem conta gasta dela).
"""

from __future__ import annotations

import secrets
import threading
import time
from collections import defaultdict, deque
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import contas
from app.config import CADASTRO_ABERTO, CADASTRO_CONVITE

COOKIE_SESSAO = "assessoria_sessao"
# Marca que o app Android acrescenta ao User-Agent (android/.../MainActivity.java).
MARCA_DO_APP = "AssessorIAApp"

# Cabeçalhos que túneis (ngrok, cloudflared) e hospedagens (Render, Railway)
# acrescentam. Quem abre o navegador direto em 127.0.0.1 não os tem.
CABECALHOS_DE_PROXY = ("x-forwarded-for", "cf-connecting-ip", "x-real-ip", "forwarded")

_METODOS_SEGUROS = {"GET", "HEAD", "OPTIONS"}


def eh_externo(request: Request) -> bool:
    return any(c in request.headers for c in CABECALHOS_DE_PROXY)


def _https(request: Request) -> bool:
    return (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"
    )


def ip_de(request: Request) -> str:
    encaminhado = request.headers.get("x-forwarded-for", "")
    if encaminhado:
        return encaminhado.split(",")[0].strip()[:64]
    return request.client.host if request.client else "desconhecido"


def token_de(request: Request) -> str | None:
    return request.cookies.get(COOKIE_SESSAO) or None


def usuario_da_requisicao(request: Request) -> dict | None:
    """A conta dona do cookie, ou None (sem cookie, vencido ou encerrado)."""
    return contas.usuario_da_sessao(token_de(request))


def origem_aceita(request: Request) -> bool:
    """Pedido que muda algo precisa vir deste mesmo site.

    O navegador manda Origin em todo POST/PUT/PATCH/DELETE de fetch; ele tem
    de ser este endereço. Sem Origin (curl, apps), vale o Sec-Fetch-Site,
    quando houver."""
    if request.method in _METODOS_SEGUROS:
        return True
    origem = request.headers.get("origin")
    if origem:
        if origem == "null":
            return False
        return urlsplit(origem).netloc.lower() == request.headers.get("host", "").lower()
    return request.headers.get("sec-fetch-site", "same-origin") in ("same-origin", "none")


# ---------------------------------------------------------------- tentativas

class _Limite:
    """Quantas vezes algo pode acontecer por chave numa janela de tempo
    (memória do processo: o Render gratuito roda uma instância só)."""

    def __init__(self, maximo: int, janela_segundos: int) -> None:
        self.maximo = maximo
        self.janela = janela_segundos
        self._eventos: dict[str, deque[float]] = defaultdict(deque)
        self._trava = threading.Lock()

    def _recentes(self, chave: str) -> deque[float]:
        fila = self._eventos[chave]
        limite = time.monotonic() - self.janela
        while fila and fila[0] < limite:
            fila.popleft()
        if not fila:
            self._eventos.pop(chave, None)
        return fila

    def estourou(self, chave: str) -> bool:
        with self._trava:
            return len(self._recentes(chave)) >= self.maximo

    def registrar(self, chave: str) -> None:
        with self._trava:
            self._recentes(chave)
            self._eventos[chave].append(time.monotonic())
            if len(self._eventos) > 20_000:   # nunca cresce sem limite
                self._eventos.clear()

    def limpar(self, chave: str) -> None:
        with self._trava:
            self._eventos.pop(chave, None)


_falhas_por_ip = _Limite(maximo=10, janela_segundos=15 * 60)
_falhas_por_email = _Limite(maximo=8, janela_segundos=15 * 60)
_cadastros_por_ip = _Limite(maximo=5, janela_segundos=60 * 60)
_falhas_de_senha_atual = _Limite(maximo=6, janela_segundos=15 * 60)

_MUITAS_TENTATIVAS = "Muitas tentativas seguidas. Aguarde alguns minutos e tente de novo."


def _erro(status: int, texto: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": texto})


def _validade(request: Request):
    agente = request.headers.get("user-agent", "")
    return contas.VALIDADE_SESSAO_APP if MARCA_DO_APP in agente else contas.VALIDADE_SESSAO


def _com_sessao(resposta: JSONResponse, request: Request, token: str) -> JSONResponse:
    resposta.set_cookie(
        COOKIE_SESSAO,
        token,
        max_age=int(_validade(request).total_seconds()),
        httponly=True,
        samesite="lax",
        secure=_https(request),
        path="/",
    )
    resposta.headers["Cache-Control"] = "no-store"
    return resposta


def _abrir_sessao(request: Request, usuario: dict, status: int = 200) -> JSONResponse:
    token = contas.criar_sessao(
        usuario["id"], ip_de(request), request.headers.get("user-agent"), _validade(request)
    )
    return _com_sessao(JSONResponse(status_code=status, content={"usuario": usuario}), request, token)


# ---------------------------------------------------------------- rotas

router = APIRouter(prefix="/auth", tags=["auth"])

# Rotas daqui que funcionam sem estar logado (o resto pede sessão).
ROTAS_ABERTAS = ("/auth/login", "/auth/cadastro", "/auth/logout", "/auth/sessao")


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=1, max_length=254)
    senha: str = Field(..., min_length=1, max_length=256)


class CadastroRequest(BaseModel):
    nome: str = Field(..., min_length=1, max_length=200)
    email: str = Field(..., min_length=3, max_length=254)
    senha: str = Field(..., min_length=1, max_length=256)
    convite: str | None = Field(default=None, max_length=200)


class ContaRequest(BaseModel):
    nome: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=254)
    senha_atual: str | None = Field(default=None, max_length=256)


class SenhaRequest(BaseModel):
    senha_atual: str = Field(..., min_length=1, max_length=256)
    senha_nova: str = Field(..., min_length=1, max_length=256)


@router.post("/login")
def login(dados: LoginRequest, request: Request) -> JSONResponse:
    ip = ip_de(request)
    email = contas.normalizar_email(dados.email)
    if _falhas_por_ip.estourou(ip) or _falhas_por_email.estourou(email):
        return _erro(429, _MUITAS_TENTATIVAS)
    usuario = contas.autenticar(email, dados.senha)
    if not usuario:
        _falhas_por_ip.registrar(ip)
        _falhas_por_email.registrar(email)
        return _erro(401, "E-mail ou senha incorretos.")
    _falhas_por_email.limpar(email)
    return _abrir_sessao(request, usuario)


@router.post("/cadastro")
def cadastro(dados: CadastroRequest, request: Request) -> JSONResponse:
    if not CADASTRO_ABERTO:
        return _erro(403, "O cadastro de contas novas está fechado neste servidor.")
    if CADASTRO_CONVITE and not secrets.compare_digest(
        (dados.convite or "").strip().encode(), CADASTRO_CONVITE.encode()
    ):
        return _erro(403, "Código de convite inválido.")
    ip = ip_de(request)
    if _cadastros_por_ip.estourou(ip):
        return _erro(429, "Muitas contas criadas daqui agora há pouco. Tente de novo mais tarde.")
    try:
        usuario = contas.criar_conta(dados.nome, dados.email, dados.senha)
    except contas.EmailEmUso as erro:
        return _erro(409, str(erro))
    except contas.ContaInvalida as erro:
        return _erro(422, str(erro))
    _cadastros_por_ip.registrar(ip)
    return _abrir_sessao(request, usuario, status=201)


@router.post("/logout")
def logout(request: Request) -> JSONResponse:
    contas.encerrar_sessao(token_de(request))
    resposta = JSONResponse(content={"ok": True})
    resposta.delete_cookie(COOKIE_SESSAO, path="/", httponly=True, samesite="lax", secure=_https(request))
    return resposta


@router.get("/sessao")
def sessao(request: Request) -> JSONResponse:
    """O que a interface precisa saber ao abrir: quem entrou e se dá para criar conta."""
    usuario = usuario_da_requisicao(request)
    return JSONResponse(
        content={
            "autenticado": usuario is not None,
            "usuario": usuario,
            "cadastro": {"aberto": CADASTRO_ABERTO, "convite": bool(CADASTRO_CONVITE)},
        },
        headers={"Cache-Control": "no-store"},
    )


@router.get("/conta")
def conta(request: Request) -> dict:
    usuario = request.state.usuario
    return {"usuario": usuario, "sessoes_ativas": contas.contar_sessoes(usuario["id"])}


@router.patch("/conta")
def atualizar_conta(dados: ContaRequest, request: Request) -> JSONResponse:
    usuario = request.state.usuario
    chave = usuario["id"]
    trocando_email = dados.email is not None and (
        contas.normalizar_email(dados.email) != contas.normalizar_email(usuario["email"])
    )
    if trocando_email and _falhas_de_senha_atual.estourou(chave):
        return _erro(429, _MUITAS_TENTATIVAS)
    try:
        atualizado = contas.atualizar(chave, nome=dados.nome, email=dados.email, senha_atual=dados.senha_atual)
    except PermissionError as erro:
        _falhas_de_senha_atual.registrar(chave)
        return _erro(403, str(erro))
    except contas.EmailEmUso as erro:
        return _erro(409, str(erro))
    except contas.ContaInvalida as erro:
        return _erro(422, str(erro))
    return JSONResponse(content={"usuario": atualizado})


@router.post("/senha")
def trocar_senha(dados: SenhaRequest, request: Request) -> JSONResponse:
    usuario = request.state.usuario
    chave = usuario["id"]
    if _falhas_de_senha_atual.estourou(chave):
        return _erro(429, _MUITAS_TENTATIVAS)
    try:
        contas.trocar_senha(chave, dados.senha_atual, dados.senha_nova)
    except PermissionError as erro:
        _falhas_de_senha_atual.registrar(chave)
        return _erro(403, str(erro))
    except contas.ContaInvalida as erro:
        return _erro(422, str(erro))
    _falhas_de_senha_atual.limpar(chave)
    # Todas as sessões fecharam (inclusive esta): abre uma nova aqui.
    return _abrir_sessao(request, usuario)


@router.post("/sair-dos-outros")
def sair_dos_outros(request: Request) -> dict:
    usuario = request.state.usuario
    return {"fechadas": contas.encerrar_outras_sessoes(usuario["id"], token_de(request))}
