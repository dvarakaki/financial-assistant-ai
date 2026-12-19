"""
Conexões com o Postgres.

Cada conta só enxerga os próprios dados, e quem garante isso é o próprio
banco (Row-Level Security), não cada consulta do código:

  - get_conn() entra no papel `assessoria_app` e grava o id do usuário da
    requisição em `app.user_id`. As tabelas de dados (transactions, events,
    quadro, metas, limites) têm uma política que só mostra e só aceita
    linhas com esse user_id, e a coluna user_id é preenchida sozinha a partir
    dele. Uma consulta que esqueça o "WHERE user_id" continua presa à conta.
  - Sem usuário definido, `app.user_id` fica vazio: nenhuma linha aparece e
    nenhuma escrita passa. Falha fechada.
  - get_conn_sistema() é a conexão de dono do banco, sem esse filtro. Só
    para o que não é dado de uma conta: migrações, contas e sessões de login,
    a conta do Google Agenda.

O usuário da requisição fica numa ContextVar: o middleware de login define
(app/main.py), e ela acompanha a rota, as tools do assessor (que o LangGraph
roda em threads copiando o contexto) e o streaming do chat. Threads criadas à
mão não herdam: use como_usuario() dentro delas.
"""

import contextvars
import logging
import threading
import uuid
from contextlib import contextmanager

import psycopg2
from langchain_core.runnables import RunnableConfig

from app.config import DATABASE_URL

log = logging.getLogger(__name__)

PAPEL_APP = "assessoria_app"
_TEMPO_LIMITE_CONEXAO = 15   # segundos: banco inalcançável não trava a requisição

_usuario_atual: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "usuario_atual", default=None
)


def usuario_atual() -> str | None:
    """Id (UUID em texto) de quem fez a requisição, ou None."""
    return _usuario_atual.get()


def definir_usuario(usuario_id: str | None) -> contextvars.Token:
    return _usuario_atual.set(str(usuario_id) if usuario_id else None)


def restaurar_usuario(token: contextvars.Token) -> None:
    _usuario_atual.reset(token)


@contextmanager
def como_usuario(usuario_id: str | None):
    """Roda o bloco em nome de uma conta (threads próprias, WhatsApp)."""
    token = definir_usuario(usuario_id)
    try:
        yield
    finally:
        restaurar_usuario(token)


def _conectar():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL não foi configurada nas variáveis de ambiente.")
    return psycopg2.connect(DATABASE_URL, connect_timeout=_TEMPO_LIMITE_CONEXAO)


def get_conn_sistema():
    """Conexão de dono do banco, sem o filtro por conta. Não use para dados
    de usuário (lançamentos, agenda, quadro, metas, limites)."""
    return _conectar()


def get_conn(usuario_id: str | None = None):
    """Conexão presa a uma conta: só lê e só grava as linhas dela.

    Sem `usuario_id`, vale o usuário da requisição (ContextVar)."""
    # Import tardio: schema.py usa get_conn_sistema deste módulo.
    from app.infra.schema import garantir_schema

    garantir_schema()
    uid = str(usuario_id) if usuario_id else usuario_atual()
    if not uid:
        log.warning("get_conn sem usuário definido: a conexão não verá nenhum dado")
    conn = _conectar()
    try:
        with conn.cursor() as cur:
            # SET (sem LOCAL) vale para a conexão inteira; o commit impede que
            # um rollback de quem usa a conexão desfaça a troca de papel.
            cur.execute(
                f"SET ROLE {PAPEL_APP}; SELECT set_config('app.user_id', %s, false);",
                (uid or "",),
            )
        conn.commit()
    except Exception:
        conn.close()
        raise
    return conn


class TransacaoTurno:
    """Uma transação Postgres que dura o turno inteiro (etapa 8).

    As tools de escrita gravam aqui sem commit. Quem decide se a escrita
    permanece é executar_fluxo_assessor (app/graph.py), depois do juiz:
    aprovado -> confirmar(); qualquer outro caso -> fechar() sem confirmar,
    e o Postgres descarta tudo. Se o processo cair no meio do turno, a
    conexão cai junto e o efeito é o mesmo.

    A conexão só abre na primeira escrita: turno de FAQ ou de consulta não
    paga a conexão, e um banco fora do ar continua virando o erro amigável
    da tool, como antes.
    """

    def __init__(self, usuario_id: str | None = None) -> None:
        self._conn = None
        # A conta do turno, guardada aqui: a primeira escrita acontece numa
        # thread de tool, e a conexão abre presa a esta conta.
        self.usuario_id = usuario_id or usuario_atual()
        # Identifica o turno. Tools que pedem confirmação do usuário (ex.:
        # limpar_lancamentos) usam isto para exigir que ela venha num turno
        # seguinte, e não na mesma resposta do modelo.
        self.id = uuid.uuid4().hex
        # O ToolNode roda as tool calls de uma mesma resposta em paralelo
        # (threads). O cursor e a sequência de SAVEPOINT não podem se
        # misturar entre elas, então uma escrita espera a outra terminar.
        self._lock = threading.Lock()
        self._ao_confirmar = []

    def ao_confirmar(self, acao) -> None:
        """Agenda algo que só vale se o turno for aprovado, junto com o commit.

        Ex.: o pedido de limpeza de limpar_lancamentos só fica valendo se o
        usuário de fato viu o resumo; se o juiz trocar a resposta pela frase
        fixa, o pedido some junto com as escritas do turno."""
        self._ao_confirmar.append(acao)

    @contextmanager
    def escrita(self, cursor_factory=None):
        """Cursor para uma escrita, isolada num SAVEPOINT.

        Faz o papel do rollback() que cada tool tinha: um erro desfaz só
        esta escrita, não as anteriores do mesmo turno. cursor_factory
        (ex.: RealDictCursor) é repassado ao psycopg2.
        """
        with self._lock:
            if self._conn is None:
                self._conn = get_conn(self.usuario_id)
            cur = self._conn.cursor(cursor_factory=cursor_factory)
            try:
                cur.execute("SAVEPOINT escrita;")
                yield cur
                cur.execute("RELEASE SAVEPOINT escrita;")
            except Exception:
                cur.execute("ROLLBACK TO SAVEPOINT escrita;")
                raise
            finally:
                cur.close()

    def confirmar(self) -> None:
        if self._conn is not None:
            self._conn.commit()
        acoes, self._ao_confirmar = self._ao_confirmar, []
        for acao in acoes:
            acao()

    def fechar(self) -> None:
        # Fechar sem commit descarta o que não foi confirmado.
        if self._conn is not None:
            self._conn.close()
            self._conn = None


def transacao_do_turno(config: RunnableConfig) -> TransacaoTurno:
    """A transação do turno, que vem no RunnableConfig — mesmo caminho do
    user_id em app/tools/perfil.py. O modelo nunca preenche esse valor."""
    transacao = (config or {}).get("configurable", {}).get("transacao")
    if transacao is None:
        raise RuntimeError("Escrita fora de um turno: sem transação no RunnableConfig.")
    return transacao
