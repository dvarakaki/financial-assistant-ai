CREATE TABLE IF NOT EXISTS categories (
  id           SERIAL PRIMARY KEY,
  name         VARCHAR(64) NOT NULL UNIQUE,
  description  TEXT,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO categories (name) VALUES
  ('comida'),
  ('besteira'),
  ('estudo'),
  ('férias'),
  ('transporte'),
  ('moradia'),
  ('saúde'),
  ('lazer'),
  ('contas'),
  ('investimento'),
  ('presente'),
  ('outros')
ON CONFLICT (name) DO NOTHING;

CREATE TABLE IF NOT EXISTS transaction_types (
  id      SERIAL PRIMARY KEY,
  type    TEXT NOT NULL UNIQUE
);

INSERT INTO transaction_types (type) VALUES
  ('INCOME'),
  ('EXPENSES'),
  ('TRANSFER')
ON CONFLICT (type) DO NOTHING;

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

-- Índices úteis para consultas comuns
CREATE INDEX IF NOT EXISTS idx_transactions_occurred_at
  ON transactions (occurred_at DESC);

CREATE INDEX IF NOT EXISTS idx_transactions_category_time
  ON transactions (category_id, occurred_at DESC);

CREATE INDEX IF NOT EXISTS idx_transactions_localday
  ON transactions ( ((occurred_at AT TIME ZONE 'America/Sao_Paulo')::date) );

-- Cópia do que a limpeza em massa apagou (app/lancamentos.py, que também cria
-- esta tabela na primeira limpeza). Não é lida pelo assessor: serve para
-- recuperar dados à mão se alguém apagar por engano.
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

CREATE INDEX IF NOT EXISTS idx_transactions_removidas_em
  ON transactions_removidas (removido_em DESC);

-- Agenda (tela agenda.html e tools do assessor). As sete últimas colunas
-- entram sozinhas na primeira chamada (app/agenda.py, garantir_colunas).
-- Dia inteiro: start_time é a meia-noite do primeiro dia e end_time a do dia
-- seguinte ao último. Cancelar não apaga: marca cancelado_em.
CREATE TABLE IF NOT EXISTS events (
  id            BIGSERIAL PRIMARY KEY,
  title         TEXT NOT NULL,
  start_time    TIMESTAMPTZ NOT NULL,
  end_time      TIMESTAMPTZ,
  location      TEXT,
  notes         TEXT,
  recorded_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  source_text   TEXT NOT NULL,
  dia_inteiro   BOOLEAN NOT NULL DEFAULT FALSE,
  cor           TEXT,                            -- azul, verde, roxo, rosa, laranja, amarelo, cinza
  origem        TEXT NOT NULL DEFAULT 'chat',    -- chat (assessor) ou agenda (tela)
  atualizado_em TIMESTAMPTZ,
  cancelado_em  TIMESTAMPTZ,
  google_id     TEXT,                            -- a cópia no Google Agenda
  google_pendente BOOLEAN NOT NULL DEFAULT FALSE -- mudou aqui, ainda não foi para lá
);

CREATE INDEX IF NOT EXISTS idx_events_start_time
  ON events (start_time DESC);

-- A conta do Google Agenda conectada (uma só). app/google_agenda.py cria
-- esta tabela sozinho. situacao = 'reconectar' quando o Google recusa o token.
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

-- Quadro do dia (tela quadro.html). app/quadro.py cria estas tabelas sozinho
-- na primeira chamada; o texto aqui é o mesmo, para referência.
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
  dia           DATE PRIMARY KEY,
  entrada       TIME NOT NULL,
  registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Metas de economia (app/metas.py cria estas tabelas na primeira chamada).
-- Guardar dinheiro numa meta não é gasto: os aportes não entram em
-- transactions. Aporte negativo = dinheiro tirado da meta.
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

-- Limites de gasto por mês (app/limites.py cria esta tabela na primeira
-- escrita). category_id NULL = limite do gasto total do mês. Só um limite
-- ativo por categoria: definir de novo altera o valor; remover desativa.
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
CREATE UNIQUE INDEX IF NOT EXISTS uq_limites_gasto_ativo
  ON limites_gasto ((COALESCE(category_id, 0))) WHERE ativo;
