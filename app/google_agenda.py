"""
Google Agenda ligado à agenda do app, nas duas vias.

App -> Google: toda escrita em `events` (tela ou assessor) liga
google_pendente (app/agenda.py). Depois do commit, agendar() acorda uma
thread que empurra o estado atual de cada evento pendente: cria a cópia no
Google, atualiza ou apaga. A tela e o chat não esperam o Google; no chat, o
empurrão só acontece se o juiz aprovou o turno (TransacaoTurno.ao_confirmar).

Google -> App: ler o período (iniciar_leitura/terminar_leitura) traz os
eventos do Google no formato da tela, menos os que são cópia de um evento
nosso. Eles aparecem na Agenda, no quadro do dia e para o assessor
(query_events), e os que são seus e não têm convidados dá para mudar e apagar
daqui (editar_do_google, apagar_do_google).

Conta: o token OAuth fica no Postgres (google_conta), e não num arquivo.
Local e Render usam o mesmo banco: conectar uma vez vale para os dois.

Conectar: OAuth de "app instalado" (gcp-oauth.keys.json) com PKCE, que volta
para http://127.0.0.1:<porta>/google/retorno. O Google só aceita endereço de
loopback para esse tipo de cliente, então o botão funciona no app rodando na
máquina (no Render, a tela explica isso).

Transporte das escritas: o MCP oficial do Google Calendar
(calendarmcp.googleapis.com, o mesmo da etapa 5.2) quando o serviço
"Calendar MCP API" está ligado no projeto do Google Cloud; senão a Calendar
API (REST), com o mesmo token. Vão sempre pelo REST: ler um período (ele abre
os eventos que se repetem em ocorrências, com singleEvents), desfazer uma
exclusão e limpar um campo (o MCP não apaga local nem descrição).
"""
from __future__ import annotations

import asyncio
import base64
import contextvars
import hashlib
import html
import json
import logging
import re
import secrets
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as TempoEsgotado
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from time import monotonic
from urllib.parse import quote, urlencode

import httpx
from psycopg2.extras import RealDictCursor

from app import agenda
from app.config import (
    BASE_DIR,
    GOOGLE_AGENDA_TRANSPORTE,
    GOOGLE_CALENDAR_MCP_URL,
    GOOGLE_OAUTH_CLIENT_ID,
    GOOGLE_OAUTH_CLIENT_SECRET,
    GOOGLE_OAUTH_CREDENTIALS,
)
from app.contas import dono_id
from app.infra.db import como_usuario, get_conn, get_conn_sistema, usuario_atual
from app.infra.schema import garantir_schema

log = logging.getLogger(__name__)

ESCOPOS = [
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/calendar.events",
]
FUSO_NOME = "America/Sao_Paulo"

_URL_AUTORIZAR = "https://accounts.google.com/o/oauth2/v2/auth"
_URL_TOKEN = "https://oauth2.googleapis.com/token"
_URL_REVOGAR = "https://oauth2.googleapis.com/revoke"
_URL_AGENDA = "https://www.googleapis.com/calendar/v3/calendars/primary"
_URL_EVENTOS = _URL_AGENDA + "/events"

_CACHE_LEITURA = 60        # segundos: o mesmo período não vai ao Google de novo
_CACHE_CONTA = 60          # segundos: quem está conectado (outro processo pode mudar)
_MCP_DESLIGADO = 30 * 60   # segundos sem tentar o MCP depois de ele falhar
_ANTIGO = timedelta(days=7)   # evento que já passou disso não é copiado para o Google

# Cores da tela -> colorId do Google. Azul fica sem colorId: é a cor da
# própria agenda no Google (o "Pavão"), como os eventos criados lá.
_COR_PARA_GOOGLE = {"verde": "10", "roxo": "3", "rosa": "4", "laranja": "6", "amarelo": "5", "cinza": "8"}
_COR_DO_GOOGLE = {"1": "roxo", "2": "verde", "3": "roxo", "4": "rosa", "5": "amarelo", "6": "laranja",
                  "7": "azul", "8": "cinza", "9": "azul", "10": "verde", "11": "rosa"}


class GoogleErro(Exception):
    """Algo que a tela e o assessor podem mostrar como está."""


class NaoConectado(GoogleErro):
    def __init__(self, texto: str = "O Google Agenda não está conectado. Conecte na tela Agenda."):
        super().__init__(texto)


class Reconectar(GoogleErro):
    def __init__(self, texto: str = "A permissão do Google Agenda expirou ou foi retirada. Conecte de novo na tela Agenda."):
        super().__init__(texto)


class EventoNaoExiste(GoogleErro):
    def __init__(self, texto: str = "Esse evento não existe mais no Google Agenda."):
        super().__init__(texto)


class SomenteLeitura(GoogleErro):
    pass


class _UsarRest(Exception):
    """O MCP não deu conta desta chamada: a mesma operação vai pelo REST."""


# ================================================================ conta

# A tabela google_conta (uma linha só) é criada por app/infra/schema.py. Ela é
# da conta dono do servidor: o app OAuth está em modo de teste, com o dono como
# único testador, então só ele conecta. Para as outras contas, a agenda
# funciona sem o Google (_conta() devolve None).


def garantir_tabela() -> None:
    garantir_schema()


def _do_dono() -> str | None:
    """O id do dono se for ele quem está usando agora; senão None."""
    dono = dono_id()
    return dono if dono and usuario_atual() == dono else None


def _cliente() -> tuple[str, str] | None:
    """client_id e client_secret: das variáveis (Render) ou do JSON local."""
    if GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET:
        return GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET
    if not GOOGLE_OAUTH_CREDENTIALS:
        return None
    caminho = Path(GOOGLE_OAUTH_CREDENTIALS)
    if not caminho.is_absolute():
        caminho = BASE_DIR / caminho
    if not caminho.is_file():
        return None
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.warning("Google: não consegui ler %s", caminho.name)
        return None
    bloco = dados.get("installed") or dados.get("web") or {}
    if bloco.get("client_id") and bloco.get("client_secret"):
        return bloco["client_id"], bloco["client_secret"]
    return None


_conta_lida: tuple[float, dict | None] | None = None
_acesso = {"token": None, "expira": 0.0, "de": None}   # access_token em memória
_trava_token = threading.Lock()


def _conta(forcar: bool = False) -> dict | None:
    """A linha de google_conta (ou None), lida no máximo uma vez por minuto.
    Para quem não é o dono, sempre None: a agenda dele não tem Google."""
    global _conta_lida
    if not _do_dono():
        return None
    if not forcar and _conta_lida and monotonic() - _conta_lida[0] < _CACHE_CONTA:
        return _conta_lida[1]
    garantir_tabela()
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM google_conta WHERE id = 1;")
            linha = cur.fetchone()
    finally:
        conn.close()
    _conta_lida = (monotonic(), dict(linha) if linha else None)
    return _conta_lida[1]


def _esquecer_conta() -> None:
    global _conta_lida
    _conta_lida = None
    _acesso.update(token=None, expira=0.0, de=None)
    _limpar_cache()


def _registrar(**campos) -> None:
    """Grava situação, último envio ou último erro em google_conta."""
    if not campos:
        return
    sets = ", ".join(f"{k} = %s" for k in campos)
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"UPDATE google_conta SET {sets} WHERE id = 1;", tuple(campos.values()))
    finally:
        conn.close()
    global _conta_lida
    _conta_lida = None


def _token() -> str:
    """Um access_token válido, renovado com o refresh_token quando vence."""
    conta = _conta()
    if not conta:
        raise NaoConectado()
    if conta["situacao"] == "reconectar":
        raise Reconectar()
    with _trava_token:
        if _acesso["token"] and _acesso["de"] == conta["refresh_token"] and _acesso["expira"] - 60 > monotonic():
            return _acesso["token"]
        cliente = _cliente()
        if not cliente:
            raise GoogleErro("Faltam as credenciais do cliente OAuth (gcp-oauth.keys.json, ou "
                             "GOOGLE_OAUTH_CLIENT_ID e GOOGLE_OAUTH_CLIENT_SECRET).")
        resposta = httpx.post(_URL_TOKEN, timeout=20, data={
            "client_id": cliente[0], "client_secret": cliente[1],
            "refresh_token": conta["refresh_token"], "grant_type": "refresh_token",
        })
        dados = _json(resposta)
        if resposta.status_code >= 400:
            if dados.get("error") == "invalid_grant":
                # revogado, ou os 7 dias do app em "Teste" no Google Cloud
                _registrar(situacao="reconectar", ultimo_erro=str(Reconectar()), ultimo_erro_em=datetime.now(agenda.FUSO))
                raise Reconectar()
            raise GoogleErro(f"O Google recusou renovar o acesso: {dados.get('error_description') or dados.get('error') or resposta.status_code}.")
        _acesso.update(token=dados["access_token"], expira=monotonic() + int(dados.get("expires_in", 3600)),
                       de=conta["refresh_token"])
        return _acesso["token"]


def _json(resposta: httpx.Response) -> dict:
    try:
        dados = resposta.json()
    except ValueError:
        return {}
    return dados if isinstance(dados, dict) else {}


# ================================================================ conectar

_pedidos: dict[str, tuple[str, str, float]] = {}   # state -> (code_verifier, redirect_uri, quando)
_VALIDADE_PEDIDO = 15 * 60


def link_de_conexao(redirect_uri: str) -> str:
    """Endereço da página de consentimento do Google (com PKCE)."""
    cliente = _cliente()
    if not cliente:
        raise GoogleErro("Falta o gcp-oauth.keys.json na raiz do projeto (o cliente OAuth do Google).")
    verificador = secrets.token_urlsafe(64)
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    estado = secrets.token_urlsafe(24)
    agora = monotonic()
    for chave in [k for k, v in _pedidos.items() if agora - v[2] > _VALIDADE_PEDIDO]:
        _pedidos.pop(chave, None)
    _pedidos[estado] = (verificador, redirect_uri, agora)
    return _URL_AUTORIZAR + "?" + urlencode({
        "client_id": cliente[0], "redirect_uri": redirect_uri, "response_type": "code",
        "scope": " ".join(ESCOPOS), "access_type": "offline", "prompt": "consent",
        "state": estado, "code_challenge": desafio, "code_challenge_method": "S256",
    })


def concluir_conexao(estado: str, codigo: str) -> dict:
    """Troca o código pelo token, guarda a conta e manda os eventos futuros."""
    pedido = _pedidos.pop(estado or "", None)
    if not pedido or monotonic() - pedido[2] > _VALIDADE_PEDIDO:
        raise GoogleErro("O pedido de conexão expirou. Clique em conectar de novo.")
    verificador, redirect_uri, _ = pedido
    cliente = _cliente()
    if not cliente:
        raise GoogleErro("Faltam as credenciais do cliente OAuth.")
    resposta = httpx.post(_URL_TOKEN, timeout=20, data={
        "code": codigo, "client_id": cliente[0], "client_secret": cliente[1],
        "redirect_uri": redirect_uri, "grant_type": "authorization_code", "code_verifier": verificador,
    })
    dados = _json(resposta)
    if resposta.status_code >= 400:
        raise GoogleErro(f"O Google recusou a conexão: {dados.get('error_description') or dados.get('error') or resposta.status_code}.")
    escopos = set((dados.get("scope") or "").split())
    if not escopos & set(ESCOPOS):
        raise GoogleErro("A permissão do Google Agenda ficou desmarcada. Conecte de novo e marque a caixa da agenda.")
    if not dados.get("refresh_token"):
        raise GoogleErro("O Google não devolveu a permissão de longo prazo. Conecte de novo.")

    agenda_primaria = httpx.get(_URL_AGENDA, timeout=20, headers={"Authorization": f"Bearer {dados['access_token']}"})
    email = _json(agenda_primaria).get("id")

    dono = _do_dono()
    if not dono:
        raise GoogleErro("Só a conta dona deste servidor conecta o Google Agenda.")
    garantir_tabela()
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT email FROM google_conta WHERE id = 1;")
            antes = cur.fetchone()
            cur.execute(
                """
                INSERT INTO google_conta (id, email, refresh_token, conectado_em, situacao)
                VALUES (1, %s, %s, NOW(), 'ok')
                ON CONFLICT (id) DO UPDATE SET
                  email = EXCLUDED.email, refresh_token = EXCLUDED.refresh_token,
                  conectado_em = NOW(), situacao = 'ok', ultimo_erro = NULL, ultimo_erro_em = NULL;
                """,
                (email, dados["refresh_token"]),
            )
    finally:
        conn.close()
    conn = get_conn(dono)   # os eventos são da conta do dono
    try:
        with conn, conn.cursor() as cur:
            if antes and antes[0] and email and antes[0] != email:
                # outra conta: as cópias antigas são da conta anterior
                cur.execute("UPDATE events SET google_id = NULL WHERE google_id IS NOT NULL;")
            # o que vem pela frente (e o que acabou de passar) vai para o Google
            cur.execute(
                """
                UPDATE events SET google_pendente = TRUE
                WHERE cancelado_em IS NULL
                  AND COALESCE(end_time, start_time + INTERVAL '1 hour') >= NOW() - INTERVAL '1 day';
                """
            )
    finally:
        conn.close()
    _esquecer_conta()
    _acesso.update(token=dados["access_token"], expira=monotonic() + int(dados.get("expires_in", 3600)),
                   de=dados["refresh_token"])
    agendar()
    return {"email": email}


def desconectar() -> None:
    """Revoga a permissão no Google e esquece a conta. As cópias ficam lá."""
    conta = _conta(forcar=True)
    if conta:
        try:
            httpx.post(_URL_REVOGAR, params={"token": conta["refresh_token"]}, timeout=15)
        except httpx.HTTPError:
            pass   # sem rede: a conta some daqui do mesmo jeito
        conn = get_conn_sistema()
        try:
            with conn, conn.cursor() as cur:
                cur.execute("DELETE FROM google_conta WHERE id = 1;")
        finally:
            conn.close()
    _esquecer_conta()


def estado(pode_conectar: bool) -> dict:
    """Para a janela "Google Agenda" da tela."""
    conta = _conta(forcar=True)
    cliente = _cliente() is not None
    info = {
        "conectado": bool(conta), "pode_conectar": pode_conectar and cliente, "credenciais": cliente,
        "transporte": _transporte_atual(),
    }
    if not conta:
        return info
    agenda.garantir_colunas()
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) FROM events
                WHERE google_pendente AND (google_id IS NOT NULL OR
                      (cancelado_em IS NULL AND COALESCE(end_time, start_time + INTERVAL '1 hour') >= NOW() - INTERVAL '7 days'));
                """
            )
            pendentes = cur.fetchone()[0]
    finally:
        conn.close()
    texto = lambda m: m.astimezone(agenda.FUSO).isoformat(timespec="minutes") if m else None
    info.update(
        email=conta["email"], situacao=conta["situacao"], conectado_em=texto(conta["conectado_em"]),
        ultimo_envio=texto(conta["ultimo_envio"]), ultimo_erro=conta["ultimo_erro"],
        ultimo_erro_em=texto(conta["ultimo_erro_em"]), pendentes=pendentes,
    )
    return info


# ================================================================ transporte

_mcp_desligado_ate = 0.0
_ultimo_transporte: str | None = None


def _transporte_atual() -> str:
    modo = (GOOGLE_AGENDA_TRANSPORTE or "auto").lower()
    if modo in ("mcp", "rest"):
        return modo
    if _ultimo_transporte:
        return _ultimo_transporte
    return "auto" if monotonic() >= _mcp_desligado_ate else "rest"   # "auto": nada enviado ainda


def _tentar_mcp() -> bool:
    modo = (GOOGLE_AGENDA_TRANSPORTE or "auto").lower()
    if modo == "rest":
        return False
    return modo == "mcp" or monotonic() >= _mcp_desligado_ate


def _executar(pelo_mcp, pelo_rest):
    """Escrita: MCP se der; senão (ou se ele falhar), a Calendar API."""
    global _mcp_desligado_ate, _ultimo_transporte
    if _tentar_mcp():
        try:
            resultado = pelo_mcp()
            _ultimo_transporte = "mcp"
            return resultado
        except _UsarRest as motivo:
            texto = str(motivo)
            if _servico_fora(texto):
                _mcp_desligado_ate = monotonic() + _MCP_DESLIGADO
                log.info("Google: MCP indisponível (%s); usando a Calendar API por 30 min.", texto[:200])
            else:
                log.info("Google: o MCP não resolveu (%s); refazendo pela Calendar API.", texto[:200])
    resultado = pelo_rest()
    _ultimo_transporte = "rest"
    return resultado


def _servico_fora(texto: str) -> bool:
    texto = texto.lower()
    return any(p in texto for p in (
        "has not been used", "disabled", "permission", "403", "401", "forbidden", "unauthorized",
        "server returned", "connect", "timeout", "timed out", "taskgroup", "httpstatuserror",
    ))


def _motivo(erro: BaseException) -> str:
    if isinstance(erro, BaseExceptionGroup):
        return " | ".join(_motivo(sub) for sub in erro.exceptions)
    texto = str(erro).strip()
    return f"{type(erro).__name__}: {texto}" if texto else type(erro).__name__


async def _mcp_async(nome: str, argumentos: dict, token: str):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    from mcp.shared._httpx_utils import create_mcp_http_client

    cliente = create_mcp_http_client()
    cliente.headers["Authorization"] = f"Bearer {token}"
    async with cliente:
        async with streamable_http_client(GOOGLE_CALENDAR_MCP_URL, http_client=cliente) as canais:
            async with ClientSession(canais[0], canais[1]) as sessao:
                await sessao.initialize()
                return await sessao.call_tool(nome, argumentos)


def _mcp(nome: str, argumentos: dict) -> dict:
    """Chama uma tool do MCP oficial do Google Calendar e devolve o evento."""
    token = _token()
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            resultado = pool.submit(
                lambda: asyncio.run(asyncio.wait_for(_mcp_async(nome, argumentos, token), 30))
            ).result()
    except BaseException as erro:   # anyio junta as falhas num ExceptionGroup
        raise _UsarRest(_motivo(erro))
    conteudo = getattr(resultado, "structuredContent", None) or getattr(resultado, "structured_content", None)
    if not conteudo:
        for bloco in getattr(resultado, "content", None) or []:
            texto = getattr(bloco, "text", None)
            if texto:
                try:
                    conteudo = json.loads(texto)
                except ValueError:
                    conteudo = {"mensagem": texto}
                break
    if getattr(resultado, "isError", False) or getattr(resultado, "is_error", False):
        raise _UsarRest(json.dumps(conteudo, ensure_ascii=False)[:300] if conteudo else f"{nome} falhou")
    return conteudo if isinstance(conteudo, dict) else {}


def _rest(metodo: str, caminho: str = "", *, params: dict | None = None, corpo: dict | None = None,
          _de_novo: bool = False) -> dict | None:
    """Uma chamada à Calendar API na agenda principal da conta."""
    token = _token()
    resposta = httpx.request(metodo, _URL_EVENTOS + caminho, params=params, json=corpo, timeout=20,
                             headers={"Authorization": f"Bearer {token}"})
    if resposta.status_code == 401 and not _de_novo:
        _acesso["token"] = None
        return _rest(metodo, caminho, params=params, corpo=corpo, _de_novo=True)
    if resposta.status_code in (404, 410):
        raise EventoNaoExiste()
    if resposta.status_code == 204 or not resposta.content:
        return None
    dados = _json(resposta)
    if resposta.status_code >= 400:
        mensagem = (dados.get("error") or {}).get("message") if isinstance(dados.get("error"), dict) else None
        mensagem = mensagem or resposta.text[:200]
        if resposta.status_code == 403 and "insufficient" in mensagem.lower():
            raise Reconectar("A permissão do Google Agenda está incompleta. Conecte de novo e marque a caixa da agenda.")
        raise GoogleErro(f"O Google Agenda recusou: {mensagem}")
    return dados


def _caminho(google_id: str) -> str:
    return "/" + quote(google_id, safe="")


# ================================================================ conversão

@dataclass
class Dados:
    """Um evento no relógio de parede de Brasília (fim exclusivo)."""
    titulo: str
    inicio: datetime
    fim: datetime
    dia_inteiro: bool = False
    local: str | None = None
    notas: str | None = None
    cor: str | None = None


def _parede(momento: datetime) -> datetime:
    return momento.astimezone(agenda.FUSO).replace(tzinfo=None) if momento.tzinfo else momento


def dados_da_linha(linha: dict) -> Dados:
    inicio = _parede(linha["start_time"])
    fim = _parede(linha["end_time"]) if linha.get("end_time") else inicio + agenda.DURACAO_PADRAO
    return Dados(linha["title"], inicio, fim, bool(linha.get("dia_inteiro")),
                 linha.get("location"), linha.get("notes"), linha.get("cor"))


def _corpo_rest(d: Dados) -> dict:
    """Evento da Calendar API. Os null limpam o campo num PATCH (e somem no POST)."""
    if d.dia_inteiro:
        inicio = {"date": d.inicio.date().isoformat(), "dateTime": None, "timeZone": None}
        fim = {"date": d.fim.date().isoformat(), "dateTime": None, "timeZone": None}
    else:
        inicio = {"dateTime": d.inicio.strftime("%Y-%m-%dT%H:%M:00"), "timeZone": FUSO_NOME, "date": None}
        fim = {"dateTime": d.fim.strftime("%Y-%m-%dT%H:%M:00"), "timeZone": FUSO_NOME, "date": None}
    return {"summary": d.titulo, "start": inicio, "end": fim, "location": d.local or None,
            "description": d.notas or None, "colorId": _COR_PARA_GOOGLE.get(d.cor or "")}


def _sem_nulos(valor):
    if isinstance(valor, dict):
        return {k: _sem_nulos(v) for k, v in valor.items() if v is not None}
    return valor


def _args_mcp(d: Dados) -> dict:
    """create_event/update_event do MCP: hora local sem fuso + timeZone."""
    args = {"summary": d.titulo, "startTime": d.inicio.strftime("%Y-%m-%dT%H:%M:00"),
            "endTime": d.fim.strftime("%Y-%m-%dT%H:%M:00"), "timeZone": FUSO_NOME, "allDay": d.dia_inteiro}
    if d.local:
        args["location"] = d.local
    if d.notas:
        args["description"] = d.notas
    if _COR_PARA_GOOGLE.get(d.cor or ""):
        args["colorId"] = _COR_PARA_GOOGLE[d.cor]
    return args


def _momento(lado: dict) -> tuple[datetime, bool]:
    """start/end do Google -> (relógio de Brasília, é dia inteiro)."""
    if lado.get("dateTime"):
        momento = datetime.fromisoformat(str(lado["dateTime"]).replace("Z", "+00:00"))
        if momento.tzinfo is None:
            momento = momento.replace(tzinfo=agenda.FUSO)
        return _parede(momento), False
    if lado.get("date"):
        return datetime.combine(date.fromisoformat(str(lado["date"])[:10]), time()), True
    raise ValueError("evento sem início")


def _texto_simples(descricao: str | None) -> str | None:
    """A descrição do Google pode vir em HTML."""
    if not descricao:
        return None
    texto = re.sub(r"<\s*br\s*/?>|</\s*(p|div|li)\s*>", "\n", descricao, flags=re.I)
    texto = html.unescape(re.sub(r"<[^>]+>", "", texto))
    texto = re.sub(r"\n{3,}", "\n\n", texto).strip()
    return texto[:2000] or None


def _nosso(g: dict) -> bool:
    """Cópia de um evento daqui (marcada ao criar pela Calendar API)."""
    return bool(((g.get("extendedProperties") or {}).get("private") or {}).get("assessoriaId"))


def para_tela(g: dict) -> dict | None:
    """Evento do Google no formato da tela (o mesmo de app.agenda.evento)."""
    if not g.get("id") or g.get("status") == "cancelled" or g.get("eventType") == "workingLocation":
        return None
    try:
        inicio, inteiro = _momento(g.get("start") or {})
    except ValueError:
        return None
    sem_fim = False
    try:
        fim, _ = _momento(g.get("end") or {})
    except ValueError:
        fim = None
    if fim is None or fim <= inicio:
        fim = inicio + (timedelta(days=1) if inteiro else agenda.DURACAO_PADRAO)
        sem_fim = not inteiro
    organizador = g.get("organizer") or {}
    convidados = [a for a in (g.get("attendees") or []) if not a.get("self") and not a.get("resource")]
    meu = organizador.get("self", False) or not organizador
    editavel = meu and not convidados and (g.get("eventType") or "default") == "default" and not g.get("locked")
    return {
        "id": "g:" + g["id"],
        "titulo": (g.get("summary") or "").strip() or "(Sem título)",
        "inicio": inicio.strftime("%Y-%m-%dT%H:%M"),
        "fim": fim.strftime("%Y-%m-%dT%H:%M"),
        "sem_fim": sem_fim,
        "dia_inteiro": inteiro,
        "local": g.get("location") or None,
        "notas": _texto_simples(g.get("description")),
        "cor": _COR_DO_GOOGLE.get(str(g.get("colorId") or ""), "azul"),
        "origem": "google",
        "pedido": None,
        "criado_em": g.get("created"),
        "google_id": g["id"],
        "link": g.get("htmlLink"),
        "editavel": editavel,
        "convidados": len(convidados),
        "recorrente": bool(g.get("recurringEventId")),
    }


def _confere(g: dict, d: Dados) -> bool:
    """O que o MCP gravou é o que pedimos? (senão, o REST acerta)"""
    tela = para_tela(g) if g.get("status") != "cancelled" else None
    if not tela:
        return False
    return (
        tela["titulo"] == d.titulo.strip()
        and tela["inicio"] == d.inicio.strftime("%Y-%m-%dT%H:%M")
        and tela["fim"] == d.fim.strftime("%Y-%m-%dT%H:%M")
        and tela["dia_inteiro"] == d.dia_inteiro
        and (tela["local"] or None) == (d.local or None)
        and " ".join((tela["notas"] or "").split()) == " ".join((d.notas or "").split())
        and str(g.get("colorId") or "") == (_COR_PARA_GOOGLE.get(d.cor or "") or "")
    )


# ================================================================ operações

def _criar(d: Dados, id_local: int | None = None) -> str:
    def pelo_mcp():
        g = _mcp("create_event", _args_mcp(d))
        if not g.get("id"):
            raise _UsarRest("create_event sem id")
        if not _confere(g, d):
            _patch(g["id"], d)
        return g["id"]

    def pelo_rest():
        corpo = _sem_nulos(_corpo_rest(d))
        if id_local is not None:
            corpo["extendedProperties"] = {"private": {"assessoriaId": str(id_local)}}
        return _rest("POST", params={"sendUpdates": "none"}, corpo=corpo)["id"]

    return _executar(pelo_mcp, pelo_rest)


def _patch(google_id: str, d: Dados, reativar: bool = False) -> dict:
    corpo = _corpo_rest(d)
    if reativar:
        corpo["status"] = "confirmed"   # desfaz uma exclusão anterior (o Google guarda por 30 dias)
    return _rest("PATCH", _caminho(google_id), params={"sendUpdates": "none"}, corpo=corpo) or {}


def _atualizar(google_id: str, d: Dados, reativar: bool = False) -> dict:
    def pelo_mcp():
        g = _mcp("update_event", {"eventId": google_id, **_args_mcp(d)})
        if not g.get("id") or not _confere(g, d):
            return _patch(google_id, d, reativar)
        return g

    return _executar(pelo_mcp, lambda: _patch(google_id, d, reativar))


def _apagar(google_id: str) -> None:
    def pelo_mcp():
        _mcp("delete_event", {"eventId": google_id})

    def pelo_rest():
        try:
            _rest("DELETE", _caminho(google_id), params={"sendUpdates": "none"})
        except EventoNaoExiste:
            pass   # já não estava lá

    _executar(pelo_mcp, pelo_rest)


def _obter(google_id: str) -> dict:
    return _rest("GET", _caminho(google_id)) or {}


def _listar(inicio: datetime, fim: datetime, texto: str | None = None, limite: int = 1000) -> list[dict]:
    """Eventos do Google que tocam [inicio, fim), com as repetições abertas."""
    params = {"timeMin": inicio.isoformat(), "timeMax": fim.isoformat(), "singleEvents": "true",
              "orderBy": "startTime", "maxResults": 250, "timeZone": FUSO_NOME}
    if texto:
        params["q"] = texto
    eventos: list[dict] = []
    for _ in range(8):
        dados = _rest("GET", params=params) or {}
        eventos += dados.get("items") or []
        proxima = dados.get("nextPageToken")
        if not proxima or len(eventos) >= limite:
            break
        params["pageToken"] = proxima
    return eventos[:limite]


# ================================================================ leitura (Google -> App)

_cache: dict[tuple, tuple[float, list[dict]]] = {}
_trava_cache = threading.Lock()
_leitores = ThreadPoolExecutor(max_workers=4, thread_name_prefix="google-ler")


def _limpar_cache() -> None:
    with _trava_cache:
        _cache.clear()


def _limites(de: date, ate: date) -> tuple[datetime, datetime]:
    return agenda.para_banco(datetime.combine(de, time())), agenda.para_banco(datetime.combine(ate + timedelta(days=1), time()))


def eventos_do_periodo(de: date, ate: date) -> list[dict] | None:
    """Os eventos do Google nos dias de `de` a `ate` (formato da tela), sem as
    cópias dos nossos. None se o Google Agenda não estiver conectado."""
    conta = _conta()
    if not conta:
        return None
    if conta["situacao"] == "reconectar":
        raise Reconectar()
    chave = (de, ate)
    with _trava_cache:
        guardado = _cache.get(chave)
        if guardado and monotonic() - guardado[0] < _CACHE_LEITURA:
            return guardado[1]
    brutos = _listar(*_limites(de, ate))
    eventos = [ev for ev in (para_tela(g) for g in brutos if not _nosso(g)) if ev]
    with _trava_cache:
        _cache[chave] = (monotonic(), eventos)
    return eventos


def iniciar_leitura(de: date, ate: date) -> Future:
    """Começa a ler o Google em paralelo com a leitura do banco."""
    # copy_context: a thread do pool não herda a conta da requisição sozinha.
    return _leitores.submit(contextvars.copy_context().run, eventos_do_periodo, de, ate)


def terminar_leitura(leitura: Future, espera: float = 10.0) -> tuple[list[dict], dict]:
    """(eventos do Google, situação). Falhar o Google não derruba a agenda."""
    info: dict = {"conectado": False}
    try:
        eventos = leitura.result(timeout=espera)
    except TempoEsgotado:
        return [], {"conectado": True, "erro": "O Google Agenda demorou para responder."}
    except Reconectar as erro:
        return [], {"conectado": True, "situacao": "reconectar", "erro": str(erro)}
    except GoogleErro as erro:
        return [], {"conectado": True, "erro": str(erro)}
    except Exception as erro:   # rede, banco
        log.warning("Google: leitura falhou: %s", _motivo(erro))
        return [], {"conectado": True, "erro": "Não consegui ler o Google Agenda agora."}
    if eventos is None:
        return [], info
    conta = _conta_lida[1] if _conta_lida else None
    return eventos, {"conectado": True, "email": (conta or {}).get("email")}


def juntar(locais: list[dict], do_google: list[dict]) -> list[dict]:
    """Os nossos e os do Google numa lista só, sem repetir a cópia de um nosso."""
    copias = {ev.get("google_id") for ev in locais if ev.get("google_id")}
    iguais = {(ev["titulo"].strip().lower(), ev["inicio"], ev["fim"]) for ev in locais}
    extras = [g for g in do_google
              if g["google_id"] not in copias and (g["titulo"].strip().lower(), g["inicio"], g["fim"]) not in iguais]
    return sorted(locais + extras, key=lambda ev: (not ev["dia_inteiro"], ev["inicio"], str(ev["id"])))


def buscar(de: date, ate: date, texto: str | None = None, limite: int = 50) -> list[dict] | None:
    """Para o assessor: eventos do Google no período, opcionalmente por texto."""
    conta = _conta()
    if not conta:
        return None
    if conta["situacao"] == "reconectar":
        raise Reconectar()
    brutos = _listar(*_limites(de, ate), texto=texto, limite=limite)
    return [ev for ev in (para_tela(g) for g in brutos if not _nosso(g)) if ev]


# ================================================================ eventos do Google pela tela e pelo assessor

def _id_google(evento_id: str) -> str:
    texto = str(evento_id)
    return texto[2:] if texto.startswith("g:") else texto


def _editavel(google_id: str) -> dict:
    g = _obter(google_id)
    tela = para_tela(g)
    if not tela:
        raise EventoNaoExiste()
    if not tela["editavel"]:
        motivo = ("Esse evento tem convidados: mude pelo Google Agenda, que avisa todo mundo."
                  if tela["convidados"] else "Esse evento não foi criado por você: só dá para mudar pelo Google Agenda.")
        raise SomenteLeitura(motivo)
    return tela


def aplicar_mudancas(tela: dict, mudancas: dict) -> Dados:
    """As mesmas regras de app.agenda.atualizar: só o início anda com a duração."""
    inicio = datetime.fromisoformat(tela["inicio"])
    fim = datetime.fromisoformat(tela["fim"])
    inteiro = bool(mudancas.get("dia_inteiro", tela["dia_inteiro"]))
    novo_inicio = _parede(mudancas["inicio"]) if mudancas.get("inicio") else inicio
    if "fim" in mudancas:
        novo_fim = _parede(mudancas["fim"]) if mudancas["fim"] else None
    elif "inicio" in mudancas:
        novo_fim = novo_inicio + (fim - inicio)
    else:
        novo_fim = fim
    a, b = agenda.normalizar(novo_inicio, novo_fim, inteiro)
    b = b or a + agenda.DURACAO_PADRAO
    titulo = (mudancas["titulo"] if "titulo" in mudancas else tela["titulo"]) or ""
    if not titulo.strip():
        raise agenda.EventoInvalido("O evento precisa de um título.")
    return Dados(
        titulo=titulo.strip(), inicio=_parede(a), fim=_parede(b), dia_inteiro=inteiro,
        local=mudancas["local"] if "local" in mudancas else tela["local"],
        notas=mudancas["notas"] if "notas" in mudancas else tela["notas"],
        cor=mudancas["cor"] if "cor" in mudancas else tela["cor"],
    )


def editar_do_google(evento_id: str, mudancas: dict) -> dict:
    google_id = _id_google(evento_id)
    tela = _editavel(google_id)
    d = aplicar_mudancas(tela, mudancas)
    g = _atualizar(google_id, d)
    _limpar_cache()
    return para_tela(g) or {**tela, **_tela_de(d)}


def apagar_do_google(evento_id: str) -> dict:
    google_id = _id_google(evento_id)
    tela = _editavel(google_id)
    _apagar(google_id)
    _limpar_cache()
    return tela


def restaurar_do_google(evento_id: str) -> dict:
    google_id = _id_google(evento_id)
    g = _rest("PATCH", _caminho(google_id), params={"sendUpdates": "none"}, corpo={"status": "confirmed"}) or {}
    _limpar_cache()
    tela = para_tela(g)
    if not tela:
        raise EventoNaoExiste("Não deu para restaurar: o Google não tem mais esse evento.")
    return tela


def _tela_de(d: Dados) -> dict:
    return {"titulo": d.titulo, "inicio": d.inicio.strftime("%Y-%m-%dT%H:%M"), "fim": d.fim.strftime("%Y-%m-%dT%H:%M"),
            "dia_inteiro": d.dia_inteiro, "local": d.local, "notas": d.notas, "cor": d.cor or "azul", "sem_fim": False}


def preparar_mudanca(evento_id: str, mudancas: dict, cancelar: bool) -> tuple[dict, dict | None, callable]:
    """Para o assessor: confere agora e devolve (antes, depois, aplicar).
    O `aplicar` só roda depois que o juiz aprova o turno (ao_confirmar)."""
    google_id = _id_google(evento_id)
    tela = _editavel(google_id)
    if cancelar:
        return tela, None, lambda: _em_segundo_plano(_apagar, google_id)
    d = aplicar_mudancas(tela, mudancas)
    return tela, {**tela, **_tela_de(d)}, lambda: _em_segundo_plano(_atualizar, google_id, d)


def _em_segundo_plano(funcao, *args) -> None:
    dono = usuario_atual()   # a thread nova não herda a conta: vai junto

    def rodar():
        try:
            with como_usuario(dono):
                funcao(*args)
            _limpar_cache()
        except Exception as erro:
            log.warning("Google: mudança pedida ao assessor falhou: %s", _motivo(erro))
            try:
                _registrar(ultimo_erro=f"Mudança pedida ao assessor: {erro}", ultimo_erro_em=datetime.now(agenda.FUSO))
            except Exception:
                pass
    threading.Thread(target=rodar, name="google-assessor", daemon=True).start()


# ================================================================ envio (App -> Google)

_trava_envio = threading.Lock()
_rodando = False
_de_novo = False
_ultimo_agendamento = 0.0
_TRAVA_POSTGRES = 727_001   # pg_try_advisory_lock: um processo envia de cada vez


def agendar() -> None:
    """Acorda o envio em segundo plano (chamar depois do commit)."""
    global _rodando, _de_novo, _ultimo_agendamento
    _ultimo_agendamento = monotonic()
    with _trava_envio:
        if _rodando:
            _de_novo = True
            return
        _rodando = True
    threading.Thread(target=_laco, name="google-envio", daemon=True).start()


def agendar_se_preciso() -> None:
    """Na leitura da agenda: no máximo uma vez por minuto, para não ficar
    nada para trás (ex.: o Google estava fora quando o evento mudou)."""
    if monotonic() - _ultimo_agendamento > 60:
        agendar()


def _laco() -> None:
    global _rodando, _de_novo
    while True:
        try:
            with como_usuario(dono_id()):
                sincronizar()
        except Exception as erro:
            log.warning("Google: envio falhou: %s", _motivo(erro))
        with _trava_envio:
            if not _de_novo:
                _rodando = False
                return
            _de_novo = False


def sincronizar(rodadas: int = 5) -> dict:
    """Empurra para o Google os eventos com google_pendente. Devolve quantos."""
    try:
        conta = _conta()
    except Exception as erro:
        log.warning("Google: sem banco para ler a conta: %s", _motivo(erro))
        return {"enviados": 0, "erro": "sem banco"}
    if not conta or conta["situacao"] != "ok":
        return {"enviados": 0}
    agenda.garantir_colunas()
    conn = get_conn(_do_dono())
    enviados, erro, falharam = 0, None, set()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s);", (_TRAVA_POSTGRES,))
            if not cur.fetchone()[0]:
                conn.commit()
                return {"enviados": 0, "ocupado": True}
        conn.commit()
        for _ in range(rodadas):
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT id, title, start_time, end_time, location, notes, dia_inteiro, cor,
                           cancelado_em, atualizado_em, google_id
                    FROM events
                    WHERE google_pendente AND NOT (id = ANY(%s::bigint[]))
                    ORDER BY id LIMIT 50;
                    """,
                    (list(falharam),),
                )
                linhas = cur.fetchall()
            conn.commit()
            if not linhas:
                break
            for linha in linhas:
                try:
                    google_id = _empurrar(linha)
                except (NaoConectado, Reconectar) as e:
                    erro = str(e)
                    return {"enviados": enviados, "erro": erro}
                except Exception as e:
                    falharam.add(linha["id"])
                    erro = f"'{linha['title']}': {e}"
                    log.warning("Google: não consegui enviar o evento %s: %s", linha["id"], _motivo(e))
                    continue
                with conn.cursor() as cur:
                    # mudou de novo enquanto ia para o Google? continua pendente
                    cur.execute(
                        "UPDATE events SET google_id = %s, google_pendente = (atualizado_em IS DISTINCT FROM %s) WHERE id = %s;",
                        (google_id, linha["atualizado_em"], linha["id"]),
                    )
                conn.commit()
                enviados += 1
    finally:
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s);", (_TRAVA_POSTGRES,))
            conn.commit()
        except Exception:
            pass
        conn.close()
        agora = datetime.now(agenda.FUSO)
        campos = {}
        if enviados:
            campos["ultimo_envio"] = agora
            _limpar_cache()
        if erro:
            campos.update(ultimo_erro=erro, ultimo_erro_em=agora)
        elif enviados:
            campos["ultimo_erro"] = None
        try:
            _registrar(**campos)
        except Exception:
            pass
    return {"enviados": enviados, "erro": erro}


def _empurrar(linha: dict) -> str | None:
    """Deixa o Google igual ao evento daqui. Devolve o google_id (ou None)."""
    google_id = linha.get("google_id")
    if linha.get("cancelado_em"):
        if google_id:
            _apagar(google_id)
        return google_id   # guardado: restaurar reaproveita a mesma cópia
    d = dados_da_linha(linha)
    if not google_id:
        if d.fim < datetime.now(agenda.FUSO).replace(tzinfo=None) - _ANTIGO:
            return None
        return _criar(d, id_local=linha["id"])
    try:
        _atualizar(google_id, d, reativar=True)
        return google_id
    except EventoNaoExiste:
        return _criar(d, id_local=linha["id"])   # apagaram lá: volta como cópia nova
