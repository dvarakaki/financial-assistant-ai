"""
Contas e sessões de login, no Postgres (tabelas usuarios e sessoes_login,
criadas por app/infra/schema.py).

Sessão: o navegador recebe um token aleatório de 256 bits num cookie
HttpOnly; o banco guarda só o SHA-256 dele. Sair apaga a linha, então o
cookie deixa de valer na hora (diferente de um cookie só assinado). Trocar a
senha encerra as outras sessões da conta.

Cada requisição confere a sessão. Para não ir ao banco toda vez, a resposta
fica 60 s em memória; sair e trocar a senha limpam essa memória na hora (o
Render gratuito roda uma instância só).

Tudo aqui usa a conexão de sistema: são tabelas sem dado de conta e o papel
das requisições não tem acesso a elas.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import threading
import time
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone

from psycopg2.errors import UniqueViolation
from psycopg2.extras import RealDictCursor

from app import senhas
from app.infra.db import get_conn_sistema
from app.infra.schema import garantir_schema

VALIDADE_SESSAO = timedelta(days=7)
# App instalado no celular (ver app/auth.py): não faz sentido pedir a senha toda
# semana num aparelho pessoal, que ainda pode ter a trava por biometria.
VALIDADE_SESSAO_APP = timedelta(days=30)
_CACHE_SEGUNDOS = 60
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
TAMANHO_MAXIMO_NOME = 80


class ContaInvalida(ValueError):
    """Dado de cadastro que não dá para aceitar (vira 422 com o texto)."""


class EmailEmUso(ValueError):
    pass


# ---------------------------------------------------------------- formatos

def normalizar_email(email: str) -> str:
    return unicodedata.normalize("NFKC", (email or "").strip()).lower()


def validar_email(email: str) -> str:
    email = normalizar_email(email)
    if len(email) > 254 or not _EMAIL.match(email):
        raise ContaInvalida("Informe um e-mail válido, como nome@exemplo.com.")
    return email


def validar_nome(nome: str) -> str:
    nome = " ".join(unicodedata.normalize("NFKC", nome or "").split())
    if not nome:
        raise ContaInvalida("Informe seu nome.")
    if len(nome) > TAMANHO_MAXIMO_NOME:
        raise ContaInvalida(f"O nome pode ter no máximo {TAMANHO_MAXIMO_NOME} caracteres.")
    if any(unicodedata.category(c) in ("Cc", "Cf") for c in nome):
        raise ContaInvalida("O nome tem caracteres inválidos.")
    return nome


def _publico(linha: dict) -> dict:
    """O que a tela pode saber de uma conta (nunca o hash)."""
    return {
        "id": str(linha["id"]),
        "nome": linha["nome"],
        "email": linha["email"],
        "dono": bool(linha["dono"]),
    }


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------- contas

def criar_conta(nome: str, email: str, senha: str) -> dict:
    garantir_schema()
    nome = validar_nome(nome)
    email = validar_email(email)
    problema = senhas.problema_da_senha(senha, email=email, nome=nome)
    if problema:
        raise ContaInvalida(problema)
    hash_ = senhas.gerar_hash(senha)
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                INSERT INTO usuarios (id, email, nome, senha_hash, senha_trocada_em, ultimo_login_em)
                VALUES (%s, %s, %s, %s, NOW(), NOW())
                RETURNING id, nome, email, dono;
                """,
                (str(uuid.uuid4()), email, nome, hash_),
            )
            return _publico(cur.fetchone())
    except UniqueViolation as erro:
        raise EmailEmUso("Já existe uma conta com esse e-mail.") from erro
    finally:
        conn.close()


def autenticar(email: str, senha: str) -> dict | None:
    """A conta, se e-mail e senha conferem; None em qualquer outro caso.
    O tempo é o mesmo com e sem conta para o e-mail (não revela cadastros)."""
    garantir_schema()
    email = normalizar_email(email)
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT id, nome, email, dono, senha_hash FROM usuarios WHERE lower(email) = %s;",
                (email,),
            )
            linha = cur.fetchone()
            if not linha or not linha["senha_hash"]:
                senhas.gastar_o_mesmo_tempo(senha)
                return None
            if not senhas.confere(linha["senha_hash"], senha):
                return None
            novo_hash = senhas.gerar_hash(senha) if senhas.precisa_refazer(linha["senha_hash"]) else None
            cur.execute(
                "UPDATE usuarios SET ultimo_login_em = NOW(), senha_hash = COALESCE(%s, senha_hash) WHERE id = %s;",
                (novo_hash, linha["id"]),
            )
            return _publico(linha)
    finally:
        conn.close()


def buscar(usuario_id: str) -> dict | None:
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id, nome, email, dono FROM usuarios WHERE id = %s;", (usuario_id,))
            linha = cur.fetchone()
            return _publico(linha) if linha else None
    finally:
        conn.close()


def atualizar(usuario_id: str, *, nome: str | None = None, email: str | None = None,
              senha_atual: str | None = None) -> dict:
    """Muda nome e/ou e-mail. Trocar o e-mail (o login) pede a senha atual."""
    garantir_schema()
    campos: dict[str, str] = {}
    if nome is not None:
        campos["nome"] = validar_nome(nome)
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id, nome, email, dono, senha_hash FROM usuarios WHERE id = %s FOR UPDATE;",
                        (usuario_id,))
            linha = cur.fetchone()
            if not linha:
                raise ContaInvalida("Conta não encontrada.")
            if email is not None and normalizar_email(email) != normalizar_email(linha["email"]):
                novo = validar_email(email)
                if not senhas.confere(linha["senha_hash"], senha_atual or ""):
                    raise PermissionError("Senha atual incorreta.")
                campos["email"] = novo
            if not campos:
                return _publico(linha)
            sets = ", ".join(f"{k} = %s" for k in campos)
            cur.execute(
                f"UPDATE usuarios SET {sets}, atualizado_em = NOW() WHERE id = %s "
                "RETURNING id, nome, email, dono;",
                (*campos.values(), usuario_id),
            )
            atualizado = _publico(cur.fetchone())
    except UniqueViolation as erro:
        raise EmailEmUso("Já existe uma conta com esse e-mail.") from erro
    finally:
        conn.close()
    _esquecer_usuario(usuario_id)
    return atualizado


def trocar_senha(usuario_id: str, senha_atual: str, senha_nova: str) -> None:
    """Confere a atual, grava a nova e encerra todas as sessões da conta
    (quem chamou abre uma sessão nova em seguida)."""
    garantir_schema()
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT email, nome, senha_hash FROM usuarios WHERE id = %s FOR UPDATE;", (usuario_id,))
            linha = cur.fetchone()
            if not linha or not senhas.confere(linha["senha_hash"], senha_atual):
                raise PermissionError("Senha atual incorreta.")
            if senha_nova == senha_atual:
                raise ContaInvalida("A senha nova precisa ser diferente da atual.")
            problema = senhas.problema_da_senha(senha_nova, email=linha["email"], nome=linha["nome"])
            if problema:
                raise ContaInvalida(problema)
            cur.execute(
                "UPDATE usuarios SET senha_hash = %s, senha_trocada_em = NOW(), atualizado_em = NOW() WHERE id = %s;",
                (senhas.gerar_hash(senha_nova), usuario_id),
            )
            cur.execute("DELETE FROM sessoes_login WHERE usuario_id = %s;", (usuario_id,))
    finally:
        conn.close()
    _esquecer_usuario(usuario_id)


def redefinir_senha(email: str, senha_nova: str) -> str:
    """Para quem esqueceu a senha (o app não manda e-mail): grava a nova sem
    pedir a atual e encerra as sessões. Só é chamada pelo script de terminal
    scripts/redefinir_senha.py, nunca por uma rota. Devolve o id da conta."""
    garantir_schema()
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT id, email, nome FROM usuarios WHERE lower(email) = %s FOR UPDATE;",
                (normalizar_email(email),),
            )
            linha = cur.fetchone()
            if not linha:
                raise LookupError("Nenhuma conta com esse e-mail.")
            problema = senhas.problema_da_senha(senha_nova, email=linha["email"], nome=linha["nome"])
            if problema:
                raise ContaInvalida(problema)
            usuario_id = str(linha["id"])
            cur.execute(
                "UPDATE usuarios SET senha_hash = %s, senha_trocada_em = NOW(), atualizado_em = NOW() WHERE id = %s;",
                (senhas.gerar_hash(senha_nova), usuario_id),
            )
            cur.execute("DELETE FROM sessoes_login WHERE usuario_id = %s;", (usuario_id,))
    finally:
        conn.close()
    _esquecer_usuario(usuario_id)
    return usuario_id


_dono: tuple[float, str | None] | None = None


def dono_id() -> str | None:
    """A conta dona do servidor (herdou os dados antigos, recebe o WhatsApp e
    o Google Agenda). Lida no máximo uma vez por minuto."""
    global _dono
    if _dono and time.monotonic() - _dono[0] < _CACHE_SEGUNDOS:
        return _dono[1]
    garantir_schema()
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM usuarios WHERE dono;")
            linha = cur.fetchone()
    finally:
        conn.close()
    _dono = (time.monotonic(), str(linha[0]) if linha else None)
    return _dono[1]


# ---------------------------------------------------------------- sessões

_cache: dict[str, tuple[float, dict, datetime]] = {}   # hash -> (quando, conta, expira_em)
_trava_cache = threading.Lock()


def criar_sessao(
    usuario_id: str,
    ip: str | None = None,
    agente: str | None = None,
    validade: timedelta = VALIDADE_SESSAO,
) -> str:
    """Abre uma sessão e devolve o token (vai no cookie; o banco guarda o hash)."""
    token = secrets.token_urlsafe(32)
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO sessoes_login (token_hash, usuario_id, expira_em, ip, agente)
                VALUES (%s, %s, %s, %s, %s);
                """,
                (_hash_token(token), usuario_id, _agora() + validade,
                 (ip or "")[:64] or None, (agente or "")[:300] or None),
            )
            # Limpeza de passagem: sessões vencidas de qualquer conta.
            cur.execute("DELETE FROM sessoes_login WHERE expira_em < NOW();")
    finally:
        conn.close()
    return token


def usuario_da_sessao(token: str | None) -> dict | None:
    if not token or len(token) > 200:
        return None
    chave = _hash_token(token)
    agora = time.monotonic()
    with _trava_cache:
        guardado = _cache.get(chave)
    if guardado and agora - guardado[0] < _CACHE_SEGUNDOS and guardado[2] > _agora():
        return guardado[1]

    garantir_schema()
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                UPDATE sessoes_login s SET ultimo_uso_em = NOW()
                FROM usuarios u
                WHERE s.token_hash = %s AND s.expira_em > NOW() AND u.id = s.usuario_id
                RETURNING u.id, u.nome, u.email, u.dono, s.expira_em;
                """,
                (chave,),
            )
            linha = cur.fetchone()
    finally:
        conn.close()
    with _trava_cache:
        if not linha:
            _cache.pop(chave, None)
            return None
        conta = _publico(linha)
        if len(_cache) > 5000:   # nunca cresce sem limite
            _cache.clear()
        _cache[chave] = (agora, conta, linha["expira_em"])
    return conta


def encerrar_sessao(token: str | None) -> None:
    if not token:
        return
    chave = _hash_token(token)
    with _trava_cache:
        _cache.pop(chave, None)
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("DELETE FROM sessoes_login WHERE token_hash = %s;", (chave,))
    finally:
        conn.close()


def encerrar_outras_sessoes(usuario_id: str, token_atual: str | None) -> int:
    """Sai de todos os outros aparelhos. Devolve quantas sessões fecharam."""
    manter = _hash_token(token_atual) if token_atual else ""
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM sessoes_login WHERE usuario_id = %s AND token_hash <> %s;",
                (usuario_id, manter),
            )
            fechadas = cur.rowcount
    finally:
        conn.close()
    _esquecer_usuario(usuario_id)
    return fechadas


def contar_sessoes(usuario_id: str) -> int:
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM sessoes_login WHERE usuario_id = %s AND expira_em > NOW();",
                (usuario_id,),
            )
            return int(cur.fetchone()[0])
    finally:
        conn.close()


def _esquecer_usuario(usuario_id: str) -> None:
    """Tira a conta da memória: a próxima requisição relê do banco (sessão
    fechada some; nome ou e-mail novos aparecem)."""
    with _trava_cache:
        for chave in [c for c, (_, conta, _) in _cache.items() if conta["id"] == str(usuario_id)]:
            _cache.pop(chave, None)
