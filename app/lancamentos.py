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
from app.infra.schema import garantir_schema

_COLUNAS = "id, amount, type, category_id, description, payment_method, occurred_at, source_text"

_trava = threading.Lock()
_pronta = False


def garantir_lixeira() -> None:
    """A tabela de cópias (criada por app/infra/schema.py)."""
    global _pronta
    if _pronta:
        return
    with _trava:
        if _pronta:
            return
        garantir_schema()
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


# --- CRUD manual (tela Extrato) ---------------------------------------------
#
# A pessoa também pode criar, corrigir e apagar um lançamento direto na tela,
# sem passar pelo chat. Valem as mesmas regras do assessor: o sinal fica no
# tipo (valor sempre positivo), o dia é o de Brasília (meio-dia, como o
# assessor faz quando só o dia é informado) e apagar guarda uma cópia em
# transactions_removidas.

from datetime import datetime, timedelta, timezone

from app import extrato

_FUSO_BR = timezone(timedelta(hours=-3))
_TIPO_ID = {"entradas": 1, "saidas": 2}
_ORIGEM_MANUAL = "Lançamento manual"


class LancamentoInvalido(ValueError):
    """Dado que a pessoa mandou e não dá para gravar (vira 422 na rota)."""


def _categoria_id(cur, nome: str | None) -> int:
    nome = (nome or "").strip() or "outros"
    cur.execute("SELECT id FROM categories WHERE lower(name) = lower(%s) LIMIT 1;", (nome,))
    linha = cur.fetchone()
    if not linha:
        raise LancamentoInvalido(f"Categoria desconhecida: {nome}.")
    return int(linha[0])


def _meio_dia(dia: date) -> datetime:
    return datetime(dia.year, dia.month, dia.day, 12, 0, tzinfo=_FUSO_BR)


def _ler(cur, id_: int) -> dict | None:
    cur.execute(
        f"SELECT {extrato._COLUNAS} FROM transactions t "
        "LEFT JOIN categories c ON c.id = t.category_id WHERE t.id = %s;",
        (id_,),
    )
    linha = cur.fetchone()
    return extrato._lancamento(linha) if linha else None


def listar_categorias() -> list[str]:
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT name FROM categories ORDER BY name;")
            return [linha[0] for linha in cur.fetchall()]
    finally:
        conn.close()


def criar(*, tipo: str, valor: float, dia: date, categoria: str | None,
          descricao: str | None, forma: str | None) -> dict:
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cat = _categoria_id(cur, categoria)
            cur.execute(
                """INSERT INTO transactions (amount, type, category_id, description, payment_method, occurred_at, source_text)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id;""",
                (round(valor, 2), _TIPO_ID[tipo], cat, descricao, forma, _meio_dia(dia), _ORIGEM_MANUAL),
            )
            return _ler(cur, cur.fetchone()[0])
    finally:
        conn.close()


def criar_varios(itens: list[dict], origem: str = _ORIGEM_MANUAL) -> list[dict]:
    """Cria vários lançamentos de uma vez, na mesma transação: ou entram todos
    ou nenhum. Cada item tem as chaves de criar(). Devolve os registros criados,
    no formato que o histórico do chat guarda (escritas.nota_dos_registros)."""
    if not itens:
        return []
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cats: dict[str, int] = {}
            registros = []
            for item in itens:
                chave = (item.get("categoria") or "").strip().lower() or "outros"
                if chave not in cats:
                    cats[chave] = _categoria_id(cur, chave)
                cur.execute(
                    """INSERT INTO transactions (amount, type, category_id, description, payment_method, occurred_at, source_text)
                       VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id;""",
                    (round(item["valor"], 2), _TIPO_ID[item["tipo"]], cats[chave],
                     item.get("descricao"), item.get("forma"), _meio_dia(item["dia"]), origem),
                )
                registros.append({
                    "acao": "registrado", "id": cur.fetchone()[0],
                    "tipo": "entrada" if item["tipo"] == "entradas" else "saida",
                    "valor": round(item["valor"], 2), "dia": item["dia"].isoformat(),
                    "categoria": chave, "descricao": item.get("descricao"),
                })
            return registros
    finally:
        conn.close()


def marcar_repetidos(candidatos: list[dict]) -> None:
    """Põe "repetido": True nos candidatos (dicts com tipo, valor, dia ISO) que
    já existem no extrato com o mesmo dia, tipo e valor, para a pessoa não
    importar o mesmo print duas vezes por engano."""
    for c in candidatos:
        c["repetido"] = False
    if not candidatos:
        return
    dias = sorted(c["dia"] for c in candidatos)
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                """SELECT (occurred_at AT TIME ZONE 'America/Sao_Paulo')::date, type, amount
                   FROM transactions
                   WHERE (occurred_at AT TIME ZONE 'America/Sao_Paulo')::date BETWEEN %s AND %s;""",
                (dias[0], dias[-1]),
            )
            existentes = {(d.isoformat(), int(t), round(float(a), 2)) for d, t, a in cur.fetchall()}
    finally:
        conn.close()
    for c in candidatos:
        c["repetido"] = (c["dia"], _TIPO_ID[c["tipo"]], round(c["valor"], 2)) in existentes


def editar(id_: int, campos: dict) -> dict | None:
    """Muda só os campos enviados. None se o lançamento não existe."""
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            atual = _ler(cur, id_)
            if not atual:
                return None
            sets, params = [], []
            if "tipo" in campos:
                sets.append("type = %s"); params.append(_TIPO_ID[campos["tipo"]])
            if "valor" in campos:
                sets.append("amount = %s"); params.append(round(campos["valor"], 2))
            if "categoria" in campos:
                sets.append("category_id = %s"); params.append(_categoria_id(cur, campos["categoria"]))
            if "descricao" in campos:
                sets.append("description = %s"); params.append(campos["descricao"])
            if "forma" in campos:
                sets.append("payment_method = %s"); params.append(campos["forma"])
            # Só mexe na data se o dia mudou: a hora original fica como está.
            if "dia" in campos and campos["dia"].isoformat() != atual["dia"]:
                sets.append("occurred_at = %s"); params.append(_meio_dia(campos["dia"]))
            if sets:
                cur.execute(f"UPDATE transactions SET {', '.join(sets)} WHERE id = %s;", [*params, id_])
            return _ler(cur, id_)
    finally:
        conn.close()


def apagar_lancamento(id_: int) -> bool:
    garantir_lixeira()
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            return apagar_um(cur, id_) > 0
    finally:
        conn.close()
