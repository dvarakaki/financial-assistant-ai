import json
from datetime import date, datetime, timedelta
from typing import Literal, Optional, List
from zoneinfo import ZoneInfo

from langchain.tools import tool
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field

# Leitura abre a própria conexão (get_conn). Escrita usa a transação do turno,
# que só é confirmada depois do juiz — ver TransacaoTurno em app/infra/db.py.
from app.infra.db import get_conn, transacao_do_turno


class AddTransactionArgs(BaseModel):
    amount: float = Field(..., description="Valor da transação (use positivo).")
    source_text: str = Field(..., description="Texto original do usuário.")
    occurred_at: Optional[str] = Field(default=None, description="Timestamp ISO 8601 com o fuso de Brasília (-03:00), nunca Z. Dia sem hora informada (ontem, dia 5...): use 12:00 desse dia, ex.: 2026-09-24T12:00:00-03:00. Se ausente, usa NOW().")
    type_id: Optional[int] = Field(default=None, description="ID (1=INCOME, 2=EXPENSES, 3=TRANSFER).")
    type_name: Optional[str] = Field(default=None, description="Nome do tipo: INCOME | EXPENSES | TRANSFER.")
    category_id: Optional[int] = Field(default=None, description="ID da categoria.")
    category_name: Optional[str] = Field(default=None, description="Nome da categoria (comida, lazer, etc).")
    description: Optional[str] = Field(default=None, description="Descrição opcional.")
    payment_method: Optional[str] = Field(default=None, description="Forma de pagamento.")

class QueryTransactionsArgs(BaseModel):
    description: Optional[str] = Field(None, description="Busca por texto na descrição ou no texto original.")
    transaction_type: Optional[str] = Field(None, description="Filtrar por: INCOME ou EXPENSES.")
    date_from: Optional[str] = Field(None, description="Data inicial (YYYY-MM-DD).")
    date_to: Optional[str] = Field(None, description="Data final (YYYY-MM-DD).")

class DailyBalanceArgs(BaseModel):
    date_local: str = Field(..., description="Data para consulta (YYYY-MM-DD).")

# --- MAPEAMENTOS (ALIASES) ---

alias_transaction = {
    "INCOME": "INCOME", "ENTRADA": "INCOME", "SALARIO": "INCOME", "GANHEI": "INCOME", "RECEBA": "INCOME",
    "ENTRADAS": "INCOME", "RECEITA": "INCOME", "RECEITAS": "INCOME",
    "EXPENSE": "EXPENSES", "EXPENSES": "EXPENSES", "DESPESA": "EXPENSES", "PAGO": "EXPENSES", "COMPRA": "EXPENSES", "GASTO": "EXPENSES",
    "GASTOS": "EXPENSES", "DESPESAS": "EXPENSES", "SAIDA": "EXPENSES", "SAIDAS": "EXPENSES", "SAÍDA": "EXPENSES", "SAÍDAS": "EXPENSES",
    "TRANSFER": "TRANSFER", "TRANSFERENCIA": "TRANSFER"
}

alias_category = {
    "comida": "comida", "besteira": "besteira", "estudo": "estudo", "férias": "férias", "transporte": "transporte",
    "moradia": "moradia", "saúde": "saúde", "lazer": "lazer", "contas": "contas",
    "investimento": "investimento", "presente": "presente", "outros": "outros"
}


def _resolve_type_category(cur, category_id: Optional[int], category_name: Optional[str]) -> int:
    if category_name:
        c = category_name.strip().lower()
        c = alias_category.get(c, c)
        cur.execute("SELECT id FROM categories WHERE LOWER(name) = %s LIMIT 1;", (c,))
        row = cur.fetchone()
        if row: return row[0]
    return int(category_id) if category_id else 12

def _resolve_type_transaction(cur, type_id: Optional[int], type_name: Optional[str]) -> Optional[int]:
    if type_name:
        t = type_name.strip().upper()
        t = alias_transaction.get(t, t)
        cur.execute("SELECT id FROM transaction_types WHERE UPPER(type)=%s LIMIT 1;", (t,))
        row = cur.fetchone()
        if row: return row[0]
    return int(type_id) if type_id else None

def _execute_select(query: str, params: tuple = ()) -> Optional[list]:
    """Retorna as linhas da consulta, ou None se a consulta falhar."""
    conn = None
    cur = None
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute(query, params)
        columns = [desc[0] for desc in cur.description]
        return [dict(zip(columns, row)) for row in cur.fetchall()]
    except Exception as e:
        print(f"[financeiro] leitura falhou: {type(e).__name__}: {e}")
        return None
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

def _local_date_filter_sql(field: str = "occurred_at") -> str:
    """
    Retorna um trecho SQL para filtragem por dia local em America/Sao_Paulo.
    Ex.: (occurred_at AT TIME ZONE 'America/Sao_Paulo')::date = %s::date
    """
    return f"(({field} AT TIME ZONE 'America/Sao_Paulo')::date = %s::date)"


# --- FERRAMENTAS (TOOLS) ---

@tool("add_transaction", args_schema=AddTransactionArgs)
def add_transaction(
    amount: float, source_text: str, occurred_at: Optional[str] = None,
    type_id: Optional[int] = None, type_name: Optional[str] = None,
    category_id: Optional[int] = None, category_name: Optional[str] = None,
    description: Optional[str] = None, payment_method: Optional[str] = None,
    config: RunnableConfig = None,
) -> dict:
    """Insere uma transação financeira no banco de dados Postgres."""
    try:
        with transacao_do_turno(config).escrita() as cur:
            resolved_type = _resolve_type_transaction(cur, type_id, type_name)
            if not resolved_type:
                return {"status": "error", "message": "Tipo de transação inválido."}

            resolved_cat = _resolve_type_category(cur, category_id, category_name)

            if occurred_at:
                sql = """INSERT INTO transactions (amount, type, category_id, description, payment_method, occurred_at, source_text)
                         VALUES (%s, %s, %s, %s, %s, %s::timestamptz, %s) RETURNING id, occurred_at;"""
                cur.execute(sql, (amount, resolved_type, resolved_cat, description, payment_method, occurred_at, source_text))
            else:
                sql = """INSERT INTO transactions (amount, type, category_id, description, payment_method, occurred_at, source_text)
                         VALUES (%s, %s, %s, %s, %s, NOW(), %s) RETURNING id, occurred_at;"""
                cur.execute(sql, (amount, resolved_type, resolved_cat, description, payment_method, source_text))

            new_id, occurred = cur.fetchone()
        return {"status": "ok", "id": new_id, "occurred_at": str(occurred)}
    except Exception as e:
        print(f"[financeiro] add_transaction falhou: {type(e).__name__}: {e}")
        return {"status": "error", "message": "Não foi possível registrar a transação no momento."}

@tool("query_transactions", args_schema=QueryTransactionsArgs)
def query_transactions(
    description: Optional[str] = None, transaction_type: Optional[str] = None,
    date_from: Optional[str] = None, date_to: Optional[str] = None
) -> list:
    """Consulta transações com filtros por texto (source_text/description), tipo (type) e datas."""
    order = "ASC" if (date_from and date_to) else "DESC"
    sql = "SELECT SUM(amount) FROM transactions WHERE 1=1"
    params = []

    if description:
        sql += " AND (description ILIKE %s OR source_text ILIKE %s)"
        params.extend([f"%{description}%", f"%{description}%"])
    if transaction_type:
        t = alias_transaction.get(transaction_type.upper(), transaction_type.upper())
        sql += " AND type = (SELECT id FROM transaction_types WHERE type = %s)"
        params.append(t)
    if date_from:
        sql += " AND (occurred_at AT TIME ZONE 'America/Sao_Paulo')::date >= %s"
        params.append(date_from)
    if date_to:
        sql += " AND (occurred_at AT TIME ZONE 'America/Sao_Paulo')::date <= %s"
        params.append(date_to)

    result = _execute_select(sql, tuple(params))
    if result is None:
        return {"status": "error", "message": "Não foi possível consultar as transações no momento."}
    return result

@tool("total_balance")
def total_balance() -> dict:
    """Retorna o saldo total (INCOME - EXPENSES) em todo histórico, ignora TRANSFER."""
    sql = """
        SELECT COALESCE(SUM(CASE WHEN type = 1 THEN amount ELSE 0 END), 0) - 
               COALESCE(SUM(CASE WHEN type = 2 THEN amount ELSE 0 END), 0) as balance
        FROM transactions WHERE type != 3;
    """
    result = _execute_select(sql)
    if result is None:
        return {"status": "error", "message": "Não foi possível consultar o saldo no momento."}

    balance_val = result[0].get('balance', 0) if result else 0
    return {"total_balance": float(balance_val), "currency": "BRL"}


@tool("daily_balance", args_schema=DailyBalanceArgs)
def daily_balance(date_local: str) -> dict:
    """Retorna o saldo (INCOME - EXPENSES) do dia específico informado (YYYY-MM-DD) em America/Sao_Paulo.
       Ignora TRANSFER (type=3)"""
    sql = """
        SELECT COALESCE(SUM(CASE WHEN type = 1 THEN amount ELSE 0 END), 0) - 
               COALESCE(SUM(CASE WHEN type = 2 THEN amount ELSE 0 END), 0) as balance
        FROM transactions WHERE type != 3 AND (occurred_at AT TIME ZONE 'America/Sao_Paulo')::date = %s;
    """
    result = _execute_select(sql, (date_local,))
    if result is None:
        return {"status": "error", "message": "Não foi possível consultar o saldo no momento."}

    balance_val = result[0].get('balance', 0) if result else 0
    return {"date": date_local, "daily_balance": float(balance_val), "currency": "BRL"}


class UpdateTransactionArgs(BaseModel):
    id: Optional[int] = Field(
        default=None,
        description="ID da transação a atualizar. Se ausente, será feita uma busca por (match_text + date_local)."
    )
    match_text: Optional[str] = Field(
        default=None,
        description="Texto para localizar transação quando id não for informado (busca em source_text/description)."
    )
    date_local: Optional[str] = Field(
        default=None,
        description="Data local (YYYY-MM-DD) em America/Sao_Paulo; usado em conjunto com match_text quando id ausente."
    )
    amount: Optional[float] = Field(default=None, description="Novo valor.")
    type_id: Optional[int] = Field(default=None, description="Novo type_id (1/2/3).")
    type_name: Optional[str] = Field(default=None, description="Novo type_name: INCOME | EXPENSES | TRANSFER.")
    category_id: Optional[int] = Field(default=None, description="Nova categoria (id).")
    category_name: Optional[str] = Field(default=None, description="Nova categoria (nome).")
    description: Optional[str] = Field(default=None, description="Nova descrição.")
    payment_method: Optional[str] = Field(default=None, description="Novo meio de pagamento.")
    occurred_at: Optional[str] = Field(default=None, description="Novo timestamp ISO 8601 com o fuso de Brasília (-03:00), nunca Z. Dia sem hora informada: use 12:00 desse dia.")

@tool("update_transaction", args_schema=UpdateTransactionArgs)
def update_transaction(
    id: Optional[int] = None,
    match_text: Optional[str] = None,
    date_local: Optional[str] = None,
    amount: Optional[float] = None,
    type_id: Optional[int] = None,
    type_name: Optional[str] = None,
    category_id: Optional[int] = None,
    category_name: Optional[str] = None,
    description: Optional[str] = None,
    payment_method: Optional[str] = None,
    occurred_at: Optional[str] = None,
    config: RunnableConfig = None,
) -> dict:
    """
    Atualiza uma transação existente.
    Estratégias:
      - Se 'id' for informado: atualiza diretamente por ID.
      - Caso contrário: localiza a transação mais recente que combine (match_text em source_text/description)
        E (date_local em America/Sao_Paulo), então atualiza.
    Retorna: status, rows_affected, id, e o registro atualizado.
    """
    if not any([amount, type_id, type_name, category_id, category_name, description, payment_method, occurred_at]):
        return {"status": "error", "message": "Nada para atualizar: forneça pelo menos um campo (amount, type, category, description, payment_method, occurred_at)."}

    try:
        with transacao_do_turno(config).escrita() as cur:
            # Resolve target_id
            target_id = id
            if target_id is None:
                if not match_text or not date_local:
                    return {"status": "error", "message": "Sem 'id': informe match_text E date_local para localizar o registro."}

                # Buscar o mais recente no dia local informado que combine o texto
                cur.execute(
                    f"""
                    SELECT t.id
                    FROM transactions t
                    WHERE (t.source_text ILIKE %s OR t.description ILIKE %s)
                      AND {_local_date_filter_sql("t.occurred_at")}
                    ORDER BY t.occurred_at DESC
                    LIMIT 1;
                    """,
                    (f"%{match_text}%", f"%{match_text}%", date_local)
                )
                row = cur.fetchone()
                if not row:
                    return {"status": "error", "message": "Nenhuma transação encontrada para os filtros fornecidos."}
                target_id = row[0]

            # Resolver type_id / category_id a partir de nomes, se fornecidos
            resolved_type_id = _resolve_type_transaction(cur, type_id, type_name) if (type_id or type_name) else None
            resolved_category_id = category_id
            if category_name and not category_id:
                resolved_category_id = _resolve_type_category(cur, category_name)

            # Montar SET dinâmico
            sets = []
            params: List[object] = []
            if amount is not None:
                sets.append("amount = %s")
                params.append(amount)
            if resolved_type_id is not None:
                sets.append("type = %s")
                params.append(resolved_type_id)
            if resolved_category_id is not None:
                sets.append("category_id = %s")
                params.append(resolved_category_id)
            if description is not None:
                sets.append("description = %s")
                params.append(description)
            if payment_method is not None:
                sets.append("payment_method = %s")
                params.append(payment_method)
            if occurred_at is not None:
                sets.append("occurred_at = %s::timestamptz")
                params.append(occurred_at)

            if not sets:
                return {"status": "error", "message": "Nenhum campo válido para atualizar."}

            params.append(target_id)

            cur.execute(
                f"UPDATE transactions SET {', '.join(sets)} WHERE id = %s;",
                params
            )
            rows_affected = cur.rowcount

            # Retornar o registro atualizado
            cur.execute(
                """
                SELECT
                  t.id, t.occurred_at, t.amount, tt.type AS type_name,
                  c.name AS category_name, t.description, t.payment_method, t.source_text
                FROM transactions t
                JOIN transaction_types tt ON tt.id = t.type
                LEFT JOIN categories c ON c.id = t.category_id
                WHERE t.id = %s;
                """,
                (target_id,)
            )
            r = cur.fetchone()
            updated = None
            if r:
                updated = {
                    "id": r[0],
                    "occurred_at": str(r[1]),
                    "amount": float(r[2]),
                    "type": r[3],
                    "category": r[4],
                    "description": r[5],
                    "payment_method": r[6],
                    "source_text": r[7],
                }

            return {
                "status": "ok",
                "rows_affected": rows_affected,
                "id": target_id,
                "updated": updated
            }

    except Exception as e:
        print(f"[financeiro] update_transaction falhou: {type(e).__name__}: {e}")
        return {"status": "error", "message": "Não foi possível atualizar a transação no momento."}


# --- RESUMO AGRUPADO (alimenta os gráficos do chat) ---
#
# query_transactions devolve uma soma só. Para "gastos por categoria" o modelo
# chamava a tool uma vez por categoria (chegou a 22 chamadas num turno). Esta
# faz o agrupamento no Postgres, numa consulta. O resultado vai ao modelo como
# texto e, inteiro, no artifact da ToolMessage: é de lá que app/graficos.py
# monta o gráfico, sem passar números pelo modelo.

_FUSO = ZoneInfo("America/Sao_Paulo")
_MAX_DIAS = 92
_DIA_LOCAL = "(t.occurred_at AT TIME ZONE 'America/Sao_Paulo')"
_CHAVE_DO_GRUPO = {
    "categoria": "COALESCE(c.name, 'outros')",
    "mes": f"to_char({_DIA_LOCAL}, 'YYYY-MM')",
    "dia": f"to_char({_DIA_LOCAL}::date, 'YYYY-MM-DD')",
}
_TIPO_ID = {"INCOME": 1, "EXPENSES": 2}
_SERIE_DO_TIPO = {"INCOME": "entradas", "EXPENSES": "saidas"}


class SummarizeTransactionsArgs(BaseModel):
    group_by: Literal["categoria", "mes", "dia"] = Field(
        ...,
        description="Como agrupar: categoria, mes (YYYY-MM) ou dia (YYYY-MM-DD), no horário de Brasília.",
    )
    transaction_type: Optional[str] = Field(
        default=None,
        description="INCOME (só entradas) ou EXPENSES (só saídas/gastos). Ausente: entradas e saídas lado a lado.",
    )
    date_from: Optional[str] = Field(default=None, description="Data inicial (YYYY-MM-DD), inclusive.")
    date_to: Optional[str] = Field(default=None, description="Data final (YYYY-MM-DD), inclusive.")
    description: Optional[str] = Field(default=None, description="Filtro de texto na descrição ou no texto original.")
    grafico: Literal["auto", "barras", "pizza", "tabela", "nenhum"] = Field(
        default="auto",
        description=(
            "Como a tela mostra o resultado. auto: o sistema escolhe. Use pizza, barras ou tabela só "
            "quando o usuário pedir esse formato, e nenhum quando ele disser que não quer gráfico."
        ),
    )


def _data_iso(texto: Optional[str]) -> Optional[date]:
    try:
        return date.fromisoformat(str(texto).strip()[:10])
    except ValueError:
        return None


def _grupos_do_periodo(group_by: str, inicio: date, fim: date) -> list[str]:
    """Todos os meses ou dias entre inicio e fim, para o gráfico não pular os vazios."""
    if group_by == "dia":
        return [(inicio + timedelta(days=i)).isoformat() for i in range((fim - inicio).days + 1)]
    grupos, ano, mes = [], inicio.year, inicio.month
    while (ano, mes) <= (fim.year, fim.month):
        grupos.append(f"{ano:04d}-{mes:02d}")
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return grupos


def _data_do_grupo(group_by: str, grupo: str) -> date:
    return date.fromisoformat(grupo if group_by == "dia" else f"{grupo}-01")


def resumir_transacoes(
    group_by: str,
    transaction_type: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    description: Optional[str] = None,
) -> dict:
    """Entradas e/ou saídas somadas por grupo. Transferências e lançamentos
    zerados (removidos pelo usuário) ficam de fora, como no total_balance."""
    if group_by not in _CHAVE_DO_GRUPO:
        return {"status": "error", "message": "group_by deve ser categoria, mes ou dia."}

    tipo = None
    if transaction_type:
        bruto = transaction_type.strip().upper()
        tipo = alias_transaction.get(bruto, bruto)
        if tipo not in _TIPO_ID:
            return {"status": "error", "message": "transaction_type deve ser INCOME ou EXPENSES; transferências não entram no resumo."}
    series = [_SERIE_DO_TIPO[tipo]] if tipo else ["entradas", "saidas"]

    inicio, fim = _data_iso(date_from), _data_iso(date_to)
    if (date_from and not inicio) or (date_to and not fim):
        return {"status": "error", "message": "Use datas no formato YYYY-MM-DD."}
    if inicio and fim and inicio > fim:
        return {"status": "error", "message": "date_from é depois de date_to."}
    if group_by == "dia" and inicio and fim and (fim - inicio).days + 1 > _MAX_DIAS:
        return {"status": "error", "message": f"Período longo demais para agrupar por dia (máximo {_MAX_DIAS} dias). Agrupe por mes."}

    sql = f"""
        SELECT {_CHAVE_DO_GRUPO[group_by]} AS grupo,
               COALESCE(SUM(t.amount) FILTER (WHERE t.type = 1), 0) AS entradas,
               COALESCE(SUM(t.amount) FILTER (WHERE t.type = 2), 0) AS saidas,
               COUNT(*) AS lancamentos
        FROM transactions t
        LEFT JOIN categories c ON c.id = t.category_id
        WHERE t.type IN (1, 2) AND t.amount <> 0
    """
    params: List[object] = []
    if tipo:
        sql += " AND t.type = %s"
        params.append(_TIPO_ID[tipo])
    if description:
        sql += " AND (t.description ILIKE %s OR t.source_text ILIKE %s)"
        params.extend([f"%{description}%", f"%{description}%"])
    if inicio:
        sql += f" AND {_DIA_LOCAL}::date >= %s"
        params.append(inicio.isoformat())
    if fim:
        sql += f" AND {_DIA_LOCAL}::date <= %s"
        params.append(fim.isoformat())
    sql += " GROUP BY 1"

    linhas_sql = _execute_select(sql, tuple(params))
    if linhas_sql is None:
        return {"status": "error", "message": "Não foi possível consultar as transações no momento."}

    por_grupo = {
        str(linha["grupo"]): {
            **{serie: round(float(linha[serie] or 0), 2) for serie in series},
            "lancamentos": int(linha["lancamentos"] or 0),
        }
        for linha in linhas_sql
    }

    if group_by == "categoria":
        ordem = sorted(por_grupo, key=lambda g: -sum(por_grupo[g][s] for s in series))
    elif por_grupo:
        datas = [_data_do_grupo(group_by, g) for g in por_grupo]
        primeiro = inicio or min(datas)
        # Não inventa dias ou meses futuros vazios ("este mês" no dia 7 para no dia 7).
        ultimo = min(fim or max(datas), max(datetime.now(_FUSO).date(), max(datas)))
        if group_by == "dia" and (ultimo - primeiro).days + 1 > _MAX_DIAS:
            return {"status": "error", "message": f"Período longo demais para agrupar por dia (máximo {_MAX_DIAS} dias). Informe date_from e date_to ou agrupe por mes."}
        ordem = _grupos_do_periodo(group_by, primeiro, ultimo)
    else:
        ordem = []

    vazio = {**{serie: 0.0 for serie in series}, "lancamentos": 0}
    linhas = [{"grupo": grupo, **por_grupo.get(grupo, vazio)} for grupo in ordem]
    return {
        "status": "ok",
        "agrupado_por": group_by,
        "de": inicio.isoformat() if inicio else None,
        "ate": fim.isoformat() if fim else None,
        "filtro_texto": description or None,
        "moeda": "BRL",
        "series": series,
        "linhas": linhas,
        "totais": {serie: round(sum(l[serie] for l in linhas), 2) for serie in series},
    }


@tool(
    "summarize_transactions",
    args_schema=SummarizeTransactionsArgs,
    response_format="content_and_artifact",
)
def summarize_transactions(
    group_by: str,
    transaction_type: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    description: Optional[str] = None,
    grafico: str = "auto",
):
    """Soma entradas e/ou saídas agrupadas por categoria, mês ou dia, numa única consulta.
    Use para distribuição, comparação ou evolução: "gastos por categoria", "mês a mês",
    "entradas e saídas por mês", "gráfico dos meus gastos". Ignora TRANSFER."""
    resumo = resumir_transacoes(group_by, transaction_type, date_from, date_to, description)
    # O modelo lê o texto; o gráfico sai do artifact, que o modelo não vê.
    return json.dumps(resumo, ensure_ascii=False), {**resumo, "grafico": grafico}


TOOLS = [add_transaction, query_transactions, summarize_transactions, total_balance, daily_balance, update_transaction]
