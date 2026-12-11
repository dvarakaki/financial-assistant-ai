"""
Limpeza dos lançamentos financeiros (tabela transactions).

Quem usa:
  - a tool `limpar_lancamentos` (chat), em dois turnos: um resumo, e a
    limpeza só depois que o usuário confirma numa nova mensagem;
  - a tool `remove_transaction` (chat), para UM lançamento (apagar_um);
  - a rota POST /financeiro/limpar (tela Configurações).

Apagar não tem "desfazer" na interface, então nada some de verdade: antes do
DELETE as linhas são copiadas para `transactions_removidas` (com a hora da
remoção). Se for preciso recuperar, é um INSERT ... SELECT direto no banco.

As funções que escrevem recebem o cursor de quem chama, para a mesma regra
valer no chat (transação do turno, confirmada só depois do juiz) e na rota
(transação própria).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import date

from app.infra.db import get_conn

_COLUNAS = "id, amount, type, category_id, description, payment_method, occurred_at, source_text"

_DDL = """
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
"""

_trava = threading.Lock()
_pronta = False


def garantir_lixeira() -> None:
    """Cria a tabela de cópias uma vez por processo (conexão própria, fora
    da transação do turno, para duas limpezas simultâneas não disputarem o
    CREATE TABLE)."""
    global _pronta
    if _pronta:
        return
    with _trava:
        if _pronta:
            return
        conn = get_conn()
        try:
            with conn, conn.cursor() as cur:
                cur.execute(_DDL)
        finally:
            conn.close()
        _pronta = True


@dataclass(frozen=True)
class Filtros:
    """O que limpar. Tudo vazio = todos os lançamentos.

    tipo: "INCOME" (entradas) ou "EXPENSES" (saídas); de/ate: dias no
    horário de Brasília, inclusive; ate_id: só linhas que já existiam quando
    o resumo foi mostrado (o que entrar depois não é apagado junto).
    """

    tipo: str | None = None
    de: date | None = None
    ate: date | None = None
    ate_id: int | None = None

    def sem_limite(self) -> "Filtros":
        return Filtros(self.tipo, self.de, self.ate, None)


def _onde(filtros: Filtros) -> tuple[str, list]:
    partes, params = [], []
    if filtros.tipo:
        partes.append("t.type = (SELECT id FROM transaction_types WHERE type = %s)")
        params.append(filtros.tipo)
    if filtros.de:
        partes.append("(t.occurred_at AT TIME ZONE 'America/Sao_Paulo')::date >= %s")
        params.append(filtros.de)
    if filtros.ate:
        partes.append("(t.occurred_at AT TIME ZONE 'America/Sao_Paulo')::date <= %s")
        params.append(filtros.ate)
    if filtros.ate_id is not None:
        partes.append("t.id <= %s")
        params.append(filtros.ate_id)
    return (" WHERE " + " AND ".join(partes)) if partes else "", params


def resumo(cur, filtros: Filtros) -> dict:
    """Quantos lançamentos os filtros pegam, quanto somam e o maior id
    (que vira o ate_id da limpeza). Não altera nada."""
    onde, params = _onde(filtros)
    cur.execute(
        f"""
        SELECT COUNT(*),
               COALESCE(SUM(t.amount) FILTER (WHERE tt.type = 'INCOME'), 0),
               COALESCE(SUM(t.amount) FILTER (WHERE tt.type = 'EXPENSES'), 0),
               MIN((t.occurred_at AT TIME ZONE 'America/Sao_Paulo')::date),
               MAX((t.occurred_at AT TIME ZONE 'America/Sao_Paulo')::date),
               MAX(t.id)
        FROM transactions t
        JOIN transaction_types tt ON tt.id = t.type
        {onde};
        """,
        params,
    )
    quantidade, entradas, saidas, primeiro, ultimo, maior_id = cur.fetchone()
    return {
        "quantidade": int(quantidade),
        "entradas": float(entradas),
        "saidas": float(saidas),
        "primeiro_dia": primeiro.isoformat() if primeiro else None,
        "ultimo_dia": ultimo.isoformat() if ultimo else None,
        "maior_id": int(maior_id) if maior_id is not None else None,
    }


def apagar(cur, filtros: Filtros) -> int:
    """Copia para transactions_removidas e apaga. Devolve quantas linhas saíram."""
    onde, params = _onde(filtros)
    cur.execute(
        f"INSERT INTO transactions_removidas ({_COLUNAS}) SELECT {_COLUNAS} FROM transactions t{onde};",
        params,
    )
    cur.execute(f"DELETE FROM transactions t{onde};", params)
    return cur.rowcount


def apagar_um(cur, id_: int) -> int:
    """Copia UM lançamento para transactions_removidas e o apaga (tool
    remove_transaction). Devolve quantas linhas saíram (0 ou 1)."""
    cur.execute(
        f"INSERT INTO transactions_removidas ({_COLUNAS}) SELECT {_COLUNAS} FROM transactions WHERE id = %s;",
        (id_,),
    )
    cur.execute("DELETE FROM transactions WHERE id = %s;", (id_,))
    return cur.rowcount


def ler_resumo(filtros: Filtros) -> dict:
    """resumo() numa conexão própria de leitura."""
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            return resumo(cur, filtros)
    finally:
        conn.close()


def limpar(filtros: Filtros) -> int:
    """apagar() numa transação própria (rota da tela Configurações)."""
    garantir_lixeira()
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            return apagar(cur, filtros)
    finally:
        conn.close()
