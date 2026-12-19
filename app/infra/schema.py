"""
O esquema do Postgres num lugar só, criado e migrado na subida do servidor.

Antes cada módulo criava a própria tabela na primeira chamada. Agora todas
nascem aqui, porque a separação por conta precisa conhecer todas elas:

1. contas: `usuarios` e `sessoes_login` (só a conexão de sistema as vê);
2. dados: as tabelas de sempre, se ainda não existirem (banco novo);
3. dono: a conta que fica com os dados de antes das contas existirem. É o
   login antigo do servidor: e-mail = ACESSO_WEB_USUARIO ("assessor") e a
   primeira senha = ACESSO_WEB_SENHA. Depois a senha vive no banco e é
   trocada pela tela Configurações;
4. user_id em cada tabela de dados, preenchido com o dono nas linhas antigas
   e, nas novas, pelo próprio banco a partir de `app.user_id`;
5. Row-Level Security: o papel `assessoria_app`, que a conexão das
   requisições assume (app/infra/db.py), só vê e só grava linhas da conta
   definida em `app.user_id`.

Tudo é idempotente e roda dentro de um advisory lock: duas instâncias
subindo juntas (deploy do Render) não migram ao mesmo tempo. Se a conferência
final falhar, nenhuma conexão de usuário é aberta (get_conn levanta erro):
melhor o app sem dados do que uma conta vendo a outra.
"""

from __future__ import annotations

import logging
import threading
import uuid

from app.config import ACESSO_WEB_SENHA, ACESSO_WEB_USUARIO
from app.infra.db import PAPEL_APP, get_conn_sistema

log = logging.getLogger(__name__)

_TRAVA_MIGRACAO = 727_002   # pg_advisory_xact_lock (727_001 é o envio ao Google)

# Tabelas com dados de uma conta. Uma tabela nova de dados entra aqui.
TABELAS_DA_CONTA = (
    "transactions",
    "transactions_removidas",
    "events",
    "quadro_cartoes",
    "quadro_ponto",
    "metas",
    "metas_aportes",
    "limites_gasto",
)
# Compartilhadas, só leitura para as contas.
TABELAS_COMUNS = ("categories", "transaction_types")

# A conta da conexão: o id gravado por get_conn, ou NULL sem conta.
USUARIO_DA_CONEXAO = "NULLIF(current_setting('app.user_id', true), '')::uuid"

_DDL_CONTAS = """
CREATE TABLE IF NOT EXISTS usuarios (
  id               UUID PRIMARY KEY,
  email            TEXT NOT NULL,
  nome             TEXT NOT NULL,
  senha_hash       TEXT,
  dono             BOOLEAN NOT NULL DEFAULT FALSE,
  criado_em        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  atualizado_em    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  senha_trocada_em TIMESTAMPTZ,
  ultimo_login_em  TIMESTAMPTZ
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_usuarios_email ON usuarios (lower(email));
CREATE UNIQUE INDEX IF NOT EXISTS uq_usuarios_dono ON usuarios (dono) WHERE dono;

-- O cookie leva um token aleatório; aqui fica só o SHA-256 dele. Quem ler
-- esta tabela não consegue entrar como ninguém.
CREATE TABLE IF NOT EXISTS sessoes_login (
  token_hash    TEXT PRIMARY KEY,
  usuario_id    UUID NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  criada_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  expira_em     TIMESTAMPTZ NOT NULL,
  ultimo_uso_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  ip            TEXT,
  agente        TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessoes_login_usuario ON sessoes_login (usuario_id);
CREATE INDEX IF NOT EXISTS idx_sessoes_login_expira ON sessoes_login (expira_em);
"""

# O que era o schema.sql e os _DDL de cada módulo. Num banco que já existe,
# nada disto muda coisa alguma (IF NOT EXISTS); os dados iniciais só entram
# com a tabela vazia, para não ressuscitar categoria apagada.
_DDL_DADOS = """
CREATE TABLE IF NOT EXISTS categories (
  id           SERIAL PRIMARY KEY,
  name         VARCHAR(64) NOT NULL UNIQUE,
  description  TEXT,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
INSERT INTO categories (name)
SELECT unnest(ARRAY['comida', 'besteira', 'estudo', 'férias', 'transporte', 'moradia',
                    'saúde', 'lazer', 'contas', 'investimento', 'presente', 'outros'])
WHERE NOT EXISTS (SELECT 1 FROM categories);

CREATE TABLE IF NOT EXISTS transaction_types (
  id      SERIAL PRIMARY KEY,
  type    TEXT NOT NULL UNIQUE
);
INSERT INTO transaction_types (type)
SELECT unnest(ARRAY['INCOME', 'EXPENSES', 'TRANSFER'])
WHERE NOT EXISTS (SELECT 1 FROM transaction_types);

CREATE TABLE IF NOT EXISTS transactions (
  id             BIGSERIAL PRIMARY KEY,
  amount         NUMERIC(14,2) NOT NULL,
  type           INT NOT NULL REFERENCES transaction_types(id) DEFAULT 2,
  category_id    INT REFERENCES categories(id) ON DELETE SET NULL,
  description    TEXT,
  payment_method VARCHAR(32),
  occurred_at    TIMESTAMPTZ NOT NULL,
  source_text    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_transactions_occurred_at ON transactions (occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_transactions_category_time ON transactions (category_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_transactions_localday
  ON transactions ( ((occurred_at AT TIME ZONE 'America/Sao_Paulo')::date) );

-- Cópia do que foi apagado (app/lancamentos.py): só para recuperar à mão.
CREATE TABLE IF NOT EXISTS transactions_removidas (
  id             BIGINT        NOT NULL,
  amount         NUMERIC(14,2) NOT NULL,
  type           INT           NOT NULL,
  category_id    INT,
  description    TEXT,
  payment_method VARCHAR(32),
  occurred_at    TIMESTAMPTZ   NOT NULL,
  source_text    TEXT          NOT NULL,
  removido_em    TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_transactions_removidas_em ON transactions_removidas (removido_em DESC);

-- Agenda (app/agenda.py). Dia inteiro: da meia-noite do primeiro dia à do
-- dia seguinte ao último. Cancelar não apaga: marca cancelado_em.
CREATE TABLE IF NOT EXISTS events (
  id          BIGSERIAL PRIMARY KEY,
  title       TEXT NOT NULL,
  start_time  TIMESTAMPTZ NOT NULL,
  end_time    TIMESTAMPTZ,
  location    TEXT,
  notes       TEXT,
  recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  source_text TEXT NOT NULL
);
ALTER TABLE events ADD COLUMN IF NOT EXISTS dia_inteiro     BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE events ADD COLUMN IF NOT EXISTS cor             TEXT;
ALTER TABLE events ADD COLUMN IF NOT EXISTS origem          TEXT NOT NULL DEFAULT 'chat';
ALTER TABLE events ADD COLUMN IF NOT EXISTS atualizado_em   TIMESTAMPTZ;
ALTER TABLE events ADD COLUMN IF NOT EXISTS cancelado_em    TIMESTAMPTZ;
ALTER TABLE events ADD COLUMN IF NOT EXISTS google_id       TEXT;
ALTER TABLE events ADD COLUMN IF NOT EXISTS google_pendente BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS idx_events_start_time ON events (start_time DESC);

-- A conta do Google Agenda conectada (uma só, a do dono; app/google_agenda.py).
CREATE TABLE IF NOT EXISTS google_conta (
  id             SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  email          TEXT,
  refresh_token  TEXT NOT NULL,
  conectado_em   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  situacao       TEXT NOT NULL DEFAULT 'ok',
  ultimo_envio   TIMESTAMPTZ,
  ultimo_erro    TEXT,
  ultimo_erro_em TIMESTAMPTZ
);

-- Quadro do dia (app/quadro.py).
CREATE TABLE IF NOT EXISTS quadro_cartoes (
  id            BIGSERIAL PRIMARY KEY,
  titulo        TEXT NOT NULL,
  notas         TEXT,
  coluna        TEXT NOT NULL DEFAULT 'a_fazer'
                CHECK (coluna IN ('a_fazer', 'fazendo', 'aguardando', 'feito')),
  etiqueta      TEXT CHECK (etiqueta IN ('trabalho', 'estudo', 'pessoal')),
  horario       TIME,
  dia           DATE NOT NULL,
  posicao       DOUBLE PRECISION NOT NULL DEFAULT 0,
  concluido_em  TIMESTAMPTZ,
  criado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_quadro_cartoes_dia ON quadro_cartoes (dia);
CREATE INDEX IF NOT EXISTS idx_quadro_cartoes_coluna ON quadro_cartoes (coluna, posicao);

CREATE TABLE IF NOT EXISTS quadro_ponto (
  dia           DATE NOT NULL,
  entrada       TIME NOT NULL,
  registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Metas de economia (app/metas.py). Aporte negativo = dinheiro tirado da meta.
CREATE TABLE IF NOT EXISTS metas (
  id            BIGSERIAL PRIMARY KEY,
  titulo        TEXT NOT NULL,
  valor_alvo    NUMERIC(12,2) NOT NULL CHECK (valor_alvo > 0),
  prazo         DATE,
  aporte_mensal NUMERIC(12,2) CHECK (aporte_mensal IS NULL OR aporte_mensal > 0),
  status        TEXT NOT NULL DEFAULT 'ativa'
                CHECK (status IN ('ativa', 'concluida', 'cancelada')),
  source_text   TEXT,
  criada_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  atualizada_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  encerrada_em  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_metas_status ON metas (status);

CREATE TABLE IF NOT EXISTS metas_aportes (
  id          BIGSERIAL PRIMARY KEY,
  meta_id     BIGINT NOT NULL REFERENCES metas(id) ON DELETE CASCADE,
  valor       NUMERIC(12,2) NOT NULL CHECK (valor <> 0),
  nota        TEXT,
  source_text TEXT,
  feito_em    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_metas_aportes_meta ON metas_aportes (meta_id, feito_em);

-- Limites de gasto por mês (app/limites.py). category_id NULL = limite do
-- gasto total. Um limite ativo por categoria em cada conta (índice abaixo).
CREATE TABLE IF NOT EXISTS limites_gasto (
  id            BIGSERIAL PRIMARY KEY,
  category_id   INT REFERENCES categories(id) ON DELETE CASCADE,
  valor_mensal  NUMERIC(12,2) NOT NULL CHECK (valor_mensal > 0),
  ativo         BOOLEAN NOT NULL DEFAULT TRUE,
  source_text   TEXT,
  criado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  removido_em   TIMESTAMPTZ
);
"""

# Depois do user_id: chaves e índices que passam a valer por conta.
_DDL_POR_CONTA = """
-- Um limite ativo por categoria valia para o banco inteiro; agora é por conta.
DROP INDEX IF EXISTS uq_limites_gasto_ativo;
CREATE UNIQUE INDEX IF NOT EXISTS uq_limites_gasto_ativo_conta
  ON limites_gasto (user_id, (COALESCE(category_id, 0))) WHERE ativo;

CREATE INDEX IF NOT EXISTS idx_transactions_conta_dia ON transactions (user_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_transactions_removidas_conta ON transactions_removidas (user_id);
CREATE INDEX IF NOT EXISTS idx_events_conta_inicio ON events (user_id, start_time DESC);
CREATE INDEX IF NOT EXISTS idx_quadro_cartoes_conta_dia ON quadro_cartoes (user_id, dia);
CREATE INDEX IF NOT EXISTS idx_metas_conta ON metas (user_id, status);
CREATE INDEX IF NOT EXISTS idx_metas_aportes_conta ON metas_aportes (user_id);
CREATE INDEX IF NOT EXISTS idx_limites_gasto_conta ON limites_gasto (user_id);
"""


_pronto = False
_trava = threading.Lock()


class IsolamentoInativo(RuntimeError):
    """A conferência final achou uma tabela de dados sem o filtro por conta."""


# O que o /health mostra sobre o banco: "preparando", "pronto" ou o erro.
estado = "preparando"


def _descrever(erro: Exception) -> str:
    """Erro curto para o /health: o tipo e, se o próprio Postgres recusou
    (tem pgcode), a primeira linha da mensagem dele. Erros de conexão ficam só
    com o tipo, porque a mensagem traz o endereço do servidor."""
    codigo = getattr(erro, "pgcode", None)
    if codigo:
        primeira = str(erro).strip().splitlines()[0][:160]
        return f"erro: {type(erro).__name__} [{codigo}] {primeira}"
    if isinstance(erro, IsolamentoInativo):
        return f"erro: {erro}"
    return f"erro: {type(erro).__name__}"


def garantir_schema() -> None:
    """Cria e migra o esquema uma vez por processo. Levanta erro se não der:
    sem o isolamento por conta, nenhuma conexão de usuário pode abrir."""
    global _pronto, estado
    if _pronto:
        return
    with _trava:
        if _pronto:
            return
        try:
            migrar()
        except Exception as erro:
            estado = _descrever(erro)
            raise
        _pronto = True
        estado = "pronto"


def migrar() -> None:
    conn = get_conn_sistema()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s);", (_TRAVA_MIGRACAO,))
            cur.execute(_DDL_CONTAS)
            cur.execute(_DDL_DADOS)
            dono = _garantir_dono(cur)
            for tabela in TABELAS_DA_CONTA:
                _coluna_da_conta(cur, tabela, dono)
            _chave_do_ponto(cur)
            cur.execute(_DDL_POR_CONTA)
            _ligar_isolamento(cur)
        _conferir(conn)
    finally:
        conn.close()


# ---------------------------------------------------------------- dono

def _garantir_dono(cur) -> str:
    """A conta que herda os dados antigos. Criada uma vez; a senha vem de
    ACESSO_WEB_SENHA só enquanto ela ainda não tiver nenhuma."""
    from app.senhas import gerar_hash   # argon2 só quando precisar

    cur.execute("SELECT id, senha_hash FROM usuarios WHERE dono;")
    linha = cur.fetchone()
    if linha:
        dono_id, senha_hash = str(linha[0]), linha[1]
        if not senha_hash and ACESSO_WEB_SENHA:
            cur.execute(
                "UPDATE usuarios SET senha_hash = %s, senha_trocada_em = NOW() WHERE id = %s;",
                (gerar_hash(ACESSO_WEB_SENHA), dono_id),
            )
            log.info("[contas] a conta do dono recebeu a senha de ACESSO_WEB_SENHA")
        return dono_id

    login = (ACESSO_WEB_USUARIO or "assessor").strip().lower()
    cur.execute("SELECT id FROM usuarios WHERE lower(email) = %s;", (login,))
    existente = cur.fetchone()
    if existente:
        # Alguém já tem esse login: ele vira o dono (não cria um segundo).
        cur.execute("UPDATE usuarios SET dono = TRUE WHERE id = %s;", (existente[0],))
        return str(existente[0])

    dono_id = str(uuid.uuid4())
    senha_hash = gerar_hash(ACESSO_WEB_SENHA) if ACESSO_WEB_SENHA else None
    cur.execute(
        """
        INSERT INTO usuarios (id, email, nome, senha_hash, dono, senha_trocada_em)
        VALUES (%s, %s, %s, %s, TRUE, CASE WHEN %s THEN NOW() END);
        """,
        (dono_id, login, login.split("@")[0].capitalize() or "Dono", senha_hash, senha_hash is not None),
    )
    log.info("[contas] conta do dono criada (login %s)", login)
    return dono_id


# ---------------------------------------------------------------- user_id

def _coluna_da_conta(cur, tabela: str, dono: str) -> None:
    cur.execute(
        """
        SELECT is_nullable, column_default FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = %s AND column_name = 'user_id';
        """,
        (tabela,),
    )
    linha = cur.fetchone()
    if linha and linha[0] == "NO" and linha[1] and "app.user_id" in linha[1]:
        return   # já migrada
    cur.execute(
        f"ALTER TABLE {tabela} ADD COLUMN IF NOT EXISTS user_id UUID "
        "REFERENCES usuarios(id) ON DELETE CASCADE;"
    )
    cur.execute(f"UPDATE {tabela} SET user_id = %s WHERE user_id IS NULL;", (dono,))
    if cur.rowcount:
        log.info("[contas] %s: %s linha(s) antigas ficaram com a conta do dono", tabela, cur.rowcount)
    cur.execute(f"ALTER TABLE {tabela} ALTER COLUMN user_id SET DEFAULT {USUARIO_DA_CONEXAO};")
    cur.execute(f"ALTER TABLE {tabela} ALTER COLUMN user_id SET NOT NULL;")


def _chave_do_ponto(cur) -> None:
    """O ponto do quadro era um por dia no banco; agora é um por dia em cada conta."""
    cur.execute(
        """
        SELECT c.conname, array_agg(a.attname::text ORDER BY a.attname)
        FROM pg_constraint c
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
        WHERE c.conrelid = 'quadro_ponto'::regclass AND c.contype = 'p'
        GROUP BY c.conname;
        """
    )
    linha = cur.fetchone()
    if linha and sorted(linha[1]) == ["dia", "user_id"]:
        return
    if linha:
        cur.execute(f'ALTER TABLE quadro_ponto DROP CONSTRAINT "{linha[0]}";')
    cur.execute("ALTER TABLE quadro_ponto ADD PRIMARY KEY (user_id, dia);")


# ---------------------------------------------------------------- RLS

def _ligar_isolamento(cur) -> None:
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s;", (PAPEL_APP,))
    if not cur.fetchone():
        cur.execute(f"CREATE ROLE {PAPEL_APP} NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;")
        log.info("[contas] papel %s criado", PAPEL_APP)
    # Quem conecta precisa poder assumir o papel (SET ROLE). No Postgres 16+,
    # criar um papel dá ao criador só a ADMIN OPTION, sem o direito de SET:
    # a concessão precisa pedi-lo explicitamente.
    cur.execute("SELECT current_setting('server_version_num')::int >= 160000;")
    pg16 = cur.fetchone()[0]
    cur.execute(
        "SELECT pg_has_role(current_user, %s, %s);", (PAPEL_APP, "SET" if pg16 else "MEMBER")
    )
    if not cur.fetchone()[0]:
        cur.execute(f"GRANT {PAPEL_APP} TO CURRENT_USER{' WITH SET TRUE' if pg16 else ''};")

    cur.execute(f"GRANT USAGE ON SCHEMA public TO {PAPEL_APP};")
    cur.execute(f"GRANT SELECT ON {', '.join(TABELAS_COMUNS)} TO {PAPEL_APP};")
    cur.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(TABELAS_DA_CONTA)} TO {PAPEL_APP};")
    cur.execute(
        """
        SELECT s.relname FROM pg_class s
        JOIN pg_depend d ON d.objid = s.oid AND d.deptype IN ('a', 'i')
        JOIN pg_class t ON t.oid = d.refobjid
        WHERE s.relkind = 'S' AND t.relname = ANY(%s);
        """,
        (list(TABELAS_DA_CONTA),),
    )
    sequencias = [linha[0] for linha in cur.fetchall()]
    if sequencias:
        cur.execute(f"GRANT USAGE, SELECT ON SEQUENCE {', '.join(sequencias)} TO {PAPEL_APP};")

    cur.execute(
        "SELECT relname, relrowsecurity FROM pg_class "
        "WHERE relnamespace = current_schema()::regnamespace AND relname = ANY(%s);",
        (list(TABELAS_DA_CONTA),),
    )
    sem_rls = [nome for nome, ligado in cur.fetchall() if not ligado]
    for tabela in sem_rls:
        cur.execute(f"ALTER TABLE {tabela} ENABLE ROW LEVEL SECURITY;")

    cur.execute(
        "SELECT tablename FROM pg_policies WHERE schemaname = current_schema() AND policyname = 'por_conta';"
    )
    com_politica = {linha[0] for linha in cur.fetchall()}
    for tabela in TABELAS_DA_CONTA:
        if tabela not in com_politica:
            cur.execute(
                f"CREATE POLICY por_conta ON {tabela} FOR ALL TO {PAPEL_APP} "
                f"USING (user_id = {USUARIO_DA_CONEXAO}) "
                f"WITH CHECK (user_id = {USUARIO_DA_CONEXAO});"
            )


def _conferir(conn) -> None:
    """Confere, assumindo o papel das requisições, que o filtro vale de fato."""
    with conn, conn.cursor() as cur:
        cur.execute(f"SET LOCAL ROLE {PAPEL_APP};")
        cur.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user;")
        super_, ignora_rls = cur.fetchone()
        if super_ or ignora_rls:
            raise IsolamentoInativo(f"O papel {PAPEL_APP} ignora Row-Level Security.")
        cur.execute(
            """
            SELECT c.relname FROM pg_class c
            WHERE c.relnamespace = current_schema()::regnamespace AND c.relname = ANY(%s)
              AND (NOT c.relrowsecurity OR NOT EXISTS (
                     SELECT 1 FROM pg_policies p
                     WHERE p.tablename = c.relname AND p.policyname = 'por_conta'));
            """,
            (list(TABELAS_DA_CONTA),),
        )
        abertas = [linha[0] for linha in cur.fetchall()]
        if abertas:
            raise IsolamentoInativo(f"Tabelas sem o filtro por conta: {', '.join(abertas)}.")
        # Sem conta definida, nada aparece.
        cur.execute("SELECT set_config('app.user_id', '', true);")
        cur.execute("SELECT COUNT(*) FROM transactions;")
        if cur.fetchone()[0] != 0:
            raise IsolamentoInativo("Sem conta definida, a conexão ainda via lançamentos.")
