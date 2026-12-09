import json
from datetime import date, datetime, timedelta
from typing import Literal, Optional, List
from zoneinfo import ZoneInfo

from langchain.tools import tool
from langchain_core.runnables import RunnableConfig
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field

# Leitura abre a própria conexão (get_conn). Escrita usa a transação do turno,
# que só é confirmada depois do juiz — ver TransacaoTurno em app/infra/db.py.
from app.infra.db import get_conn, transacao_do_turno
from app.tools.limites import situacao_apos_gasto


class AddTransactionArgs(BaseModel):
    amount: float = Field(..., description="Valor da transação (use positivo).")
    source_text: str = Field(..., description="Texto original do usuário.")
    occurred_at: Optional[str] = Field(default=None, description="Timestamp ISO 8601 com o fuso de Brasília (-03:00), nunca Z. Dia sem hora informada (ontem, dia 5...): use 12:00 desse dia, ex.: 2026-09-24T12:00:00-03:00. Se ausente, usa NOW().")
    type_name: Optional[str] = Field(default=None, description="Nome do tipo: INCOME | EXPENSES | TRANSFER.")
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
    except Exception as e:
        print(f"[financeiro] add_transaction falhou: {type(e).__name__}: {e}")
        return {"status": "error", "message": "Não foi possível registrar a transação no momento."}

    resposta = {"status": "ok", "id": new_id, "occurred_at": str(occurred)}
    # Gasto que mexe num limite (da categoria ou do total): a situação vai
    # junto, para o assessor avisar quanto do limite já foi. Num SAVEPOINT
    # separado: se a leitura falhar, o lançamento continua de pé.
    if resolved_type == 2:
        try:
            with transacao_do_turno(config).escrita(cursor_factory=RealDictCursor) as cur:
                tocados = situacao_apos_gasto(cur, resolved_cat, occurred.astimezone(_FUSO).date())
            if tocados:
                resposta["limites"] = tocados
        except Exception as e:
            print(f"[financeiro] limites depois do gasto falharam: {type(e).__name__}: {e}")
    return resposta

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
    id: Optional[int] = Field(default=None, description="ID da transação. Sem id, busca por match_text + date_local.")
    match_text: Optional[str] = Field(default=None, description="Texto para achar a transação sem id (descrição ou texto original).")
    date_local: Optional[str] = Field(default=None, description="Dia local (YYYY-MM-DD) da transação, junto com match_text.")
    amount: Optional[float] = Field(default=None, description="Novo valor.")
    type_name: Optional[str] = Field(default=None, description="Novo tipo: INCOME | EXPENSES | TRANSFER.")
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
    """Atualiza uma transação pelo id ou, sem id, a mais recente que combine
    com match_text e date_local. Devolve o registro atualizado."""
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
                resolved_category_id = _resolve_type_category(cur, None, category_name)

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


# --- LIMPEZA EM MASSA (dois turnos) ---
#
# Apagar vários lançamentos é pedido do usuário ("zera tudo para começar do
# zero"), mas não pode acontecer por engano nem por um texto injetado. Por
# isso a regra está no código, não só no prompt:
#   1º turno: confirmar=false -> só um resumo (quantos, quanto) e um pedido
#             pendente para esta conversa. Nada é apagado. O pedido só passa
#             a valer se o juiz aprovar a resposta (o usuário viu os números).
#   2º turno: confirmar=true -> apaga, se houver pedido pendente desta
#             conversa, criado num turno ANTERIOR, há menos de 10 minutos e
#             com os mesmos filtros. Apaga só o que existia no resumo.
# A escrita vai na transação do turno: se o juiz reprovar a resposta, nada
# sai do banco. As linhas apagadas ficam copiadas em transactions_removidas.

import threading as _threading
import time as _time
import weakref as _weakref

from app import lancamentos

_VALIDADE_PEDIDO_S = 10 * 60
_pedidos_de_limpeza: dict[tuple[str, str], dict] = {}
# Resumos mostrados em cada turno ainda aberto (some junto com o turno).
_previas_por_turno: "_weakref.WeakKeyDictionary" = _weakref.WeakKeyDictionary()
_trava_pedidos = _threading.Lock()


class LimparLancamentosArgs(BaseModel):
    tipo: Optional[Literal["entradas", "saidas"]] = Field(
        default=None,
        description='Só "entradas" (receitas) ou só "saidas" (gastos). Omita para os dois.',
    )
    de: Optional[str] = Field(default=None, description="Primeiro dia (YYYY-MM-DD), inclusive. Omita para desde o início.")
    ate: Optional[str] = Field(default=None, description="Último dia (YYYY-MM-DD), inclusive. Omita para até hoje.")
    confirmar: bool = Field(
        default=False,
        description=(
            "false = só mostra o resumo e registra o pedido (NÃO apaga). "
            "true = apaga, e só funciona num turno SEGUINTE, depois de o usuário confirmar o resumo."
        ),
    )


def _chave_da_conversa(config: RunnableConfig) -> tuple[str, str]:
    conf = (config or {}).get("configurable", {})
    return str(conf.get("user_id", "")), str(conf.get("thread_id", ""))


def _filtros_do_pedido(tipo: Optional[str], de: Optional[str], ate: Optional[str]) -> lancamentos.Filtros:
    tipos = {"entradas": "INCOME", "saidas": "EXPENSES"}
    inicio = date.fromisoformat(de) if de else None
    fim = date.fromisoformat(ate) if ate else None
    if inicio and fim and inicio > fim:
        raise ValueError("A data inicial é depois da final.")
    return lancamentos.Filtros(tipo=tipos.get(tipo) if tipo else None, de=inicio, ate=fim)


def _rotulo(filtros: lancamentos.Filtros) -> str:
    alvo = {"INCOME": "entradas", "EXPENSES": "saídas"}.get(filtros.tipo or "", "entradas e saídas")
    if filtros.de and filtros.ate:
        return f"{alvo} de {filtros.de:%d/%m/%Y} a {filtros.ate:%d/%m/%Y}"
    if filtros.de:
        return f"{alvo} desde {filtros.de:%d/%m/%Y}"
    if filtros.ate:
        return f"{alvo} até {filtros.ate:%d/%m/%Y}"
    return f"todas as {alvo}"


def _registrar_previa(turno, chave: tuple[str, str], previa: dict) -> None:
    """Anota o resumo deste turno. Ele só vira pedido pendente quando o turno
    for aprovado (ver _armar_pedido)."""
    with _trava_pedidos:
        previas = _previas_por_turno.get(turno)
        primeira = previas is None
        if primeira:
            previas = _previas_por_turno[turno] = []
        previas.append(previa)
    if primeira:
        turno.ao_confirmar(lambda: _armar_pedido(turno, chave))


def _armar_pedido(turno, chave: tuple[str, str]) -> None:
    """Roda no commit do turno aprovado. Dois resumos com filtros diferentes
    na mesma resposta (ex.: só entradas e só saídas, em paralelo) deixam
    ambíguo o que o usuário viu: nesse caso nenhum pedido fica valendo, e a
    confirmação dele leva a um resumo novo, não a uma exclusão."""
    with _trava_pedidos:
        previas = _previas_por_turno.pop(turno, [])
        if len({p["filtros"] for p in previas}) != 1:
            _pedidos_de_limpeza.pop(chave, None)
            return
        _pedidos_de_limpeza[chave] = {
            "filtros": previas[0]["filtros"],
            "ate_id": min(p["ate_id"] for p in previas),
            "turno": turno.id,
            "expira": _time.monotonic() + _VALIDADE_PEDIDO_S,
        }


@tool("limpar_lancamentos", args_schema=LimparLancamentosArgs)
def limpar_lancamentos(
    tipo: Optional[str] = None,
    de: Optional[str] = None,
    ate: Optional[str] = None,
    confirmar: bool = False,
    config: RunnableConfig = None,
) -> dict:
    """Apaga VÁRIOS lançamentos de uma vez (todos, só entradas, só saídas e/ou um período),
    em dois turnos: primeiro confirmar=false (resumo, nada é apagado); depois que o usuário
    confirmar numa NOVA mensagem, confirmar=true com os mesmos filtros."""
    try:
        filtros = _filtros_do_pedido(tipo, de, ate)
    except ValueError as erro:
        return {"status": "error", "message": f"Período inválido: {erro}"}

    chave = _chave_da_conversa(config)
    try:
        turno = transacao_do_turno(config)
    except RuntimeError:
        return {"status": "error", "message": "Limpeza indisponível fora de uma conversa."}

    if not confirmar:
        try:
            resumo = lancamentos.ler_resumo(filtros)
        except Exception as erro:
            print(f"[financeiro] limpar_lancamentos (resumo) falhou: {type(erro).__name__}: {erro}")
            return {"status": "error", "message": "Não consegui consultar os lançamentos agora."}
        if resumo["quantidade"] == 0:
            with _trava_pedidos:
                _pedidos_de_limpeza.pop(chave, None)
            return {"status": "vazio", "alvo": _rotulo(filtros),
                    "message": "Não há lançamentos com esses filtros; nada para apagar."}
        _registrar_previa(turno, chave, {"filtros": filtros, "ate_id": resumo["maior_id"]})
        return {
            "status": "confirmacao_necessaria",
            "alvo": _rotulo(filtros),
            "quantidade": resumo["quantidade"],
            "entradas": resumo["entradas"],
            "saidas": resumo["saidas"],
            "primeiro_dia": resumo["primeiro_dia"],
            "ultimo_dia": resumo["ultimo_dia"],
            "aviso": "Não dá para desfazer pelo assessor: depois de apagados, os lançamentos não voltam.",
            "message": (
                "NADA foi apagado. Mostre estes números ao usuário e pergunte se pode apagar. "
                "Só se ele confirmar numa próxima mensagem, chame de novo com confirmar=true e os mesmos filtros."
            ),
        }

    with _trava_pedidos:
        pedido = _pedidos_de_limpeza.get(chave)
        if not pedido or pedido["expira"] < _time.monotonic():
            _pedidos_de_limpeza.pop(chave, None)
            return {"status": "error", "message": (
                "Não há pedido de limpeza pendente nesta conversa (ou ele expirou). NADA foi apagado. "
                "Chame com confirmar=false para mostrar o resumo e pedir a confirmação de novo.")}
        if pedido["turno"] == turno.id:
            return {"status": "error", "message": (
                "A confirmação precisa vir do usuário numa nova mensagem. NADA foi apagado. "
                "Mostre o resumo e aguarde a resposta dele.")}
        if pedido["filtros"] != filtros:
            return {"status": "error", "message": (
                f"O pedido pendente era para {_rotulo(pedido['filtros'])}, não para {_rotulo(filtros)}. "
                "NADA foi apagado. Chame com confirmar=false para mostrar o novo resumo.")}
        del _pedidos_de_limpeza[chave]

    alvo = lancamentos.Filtros(filtros.tipo, filtros.de, filtros.ate, pedido["ate_id"])
    try:
        lancamentos.garantir_lixeira()
        with turno.escrita() as cur:
            resumo = lancamentos.resumo(cur, alvo)
            apagados = lancamentos.apagar(cur, alvo)
    except Exception as erro:
        print(f"[financeiro] limpar_lancamentos falhou: {type(erro).__name__}: {erro}")
        return {"status": "error", "message": "Não consegui apagar os lançamentos agora. NADA foi apagado."}
    return {
        "status": "ok",
        "alvo": _rotulo(filtros),
        "apagados": apagados,
        "entradas_apagadas": resumo["entradas"],
        "saidas_apagadas": resumo["saidas"],
    }


TOOLS = [add_transaction, query_transactions, summarize_transactions, total_balance, daily_balance, update_transaction,
         limpar_lancamentos]
