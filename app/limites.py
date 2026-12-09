"""
Limites de gasto: um teto por mês para o gasto total ou para uma categoria
("quero gastar no máximo 800 com comida por mês", "meu limite do mês é 3 mil").

Um limite vale para todo mês enquanto estiver ativo, a partir do mês em que
foi criado. O gasto de cada mês sai de transactions (saídas, sem os
lançamentos zerados), por dia no horário de Brasília, com a categoria vista
como no painel: sem categoria conta como "outros".

As contas (quanto resta, percentual, quanto dá para gastar por dia até o fim
do mês, se o gasto está acima do ritmo) ficam aqui, em Python, pelo mesmo
motivo de app/metas.py: os números vão para a resposta, e o juiz só aceita
números que estejam na evidência do turno. O painel (app/painel.py) usa a
mesma função situacao(), então chat e tela mostram os mesmos números.

As escritas vêm da tool limite_gasto (app/tools/limites.py), dentro da
transação do turno: só ficam se o juiz aprovar a resposta.
"""
from __future__ import annotations

import calendar
import threading
import unicodedata
from datetime import date, datetime
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from app.infra.db import get_conn

FUSO = ZoneInfo("America/Sao_Paulo")
TOTAL = "Gasto total"
ATENCAO = Decimal("80")          # a partir de 80% do limite, o status vira "atencao"

# O mesmo texto está no schema.sql. Repetido aqui para o deploy não depender
# de alguém rodar o SQL à mão: a primeira escrita cria a tabela.
# category_id NULL = limite do gasto total do mês. Só um limite ativo por
# categoria (e um para o total): definir de novo altera o valor.
_DDL = """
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
"""

# Jeitos comuns de dizer uma categoria que não é o nome dela no banco.
# Comparados sem acento e em minúsculas.
_SINONIMOS = {
    "alimentacao": "comida", "mercado": "comida", "supermercado": "comida",
    "restaurante": "comida", "restaurantes": "comida", "delivery": "comida",
    "ifood": "comida", "lanche": "comida", "lanches": "comida",
    "uber": "transporte", "gasolina": "transporte", "combustivel": "transporte",
    "aluguel": "moradia", "casa": "moradia",
    "farmacia": "saude", "remedio": "saude", "remedios": "saude",
    "viagem": "ferias", "viagens": "ferias",
    "educacao": "estudo", "estudos": "estudo", "curso": "estudo", "cursos": "estudo",
    "diversao": "lazer", "presentes": "presente", "investimentos": "investimento",
}
_PALAVRAS_DO_TOTAL = {"total", "geral", "tudo", "todos", "todas", "mes", "mensal", "gasto total", "gastos"}

_tabela_pronta = False
_trava = threading.Lock()


def hoje() -> date:
    return datetime.now(FUSO).date()


def garantir_tabela() -> None:
    global _tabela_pronta
    if _tabela_pronta:
        return
    with _trava:
        if _tabela_pronta:
            return
        conn = get_conn()
        try:
            with conn, conn.cursor() as cur:
                cur.execute(_DDL)
        finally:
            conn.close()
        _tabela_pronta = True


def tabela_existe(cur) -> bool:
    """Para leituras: sem tabela ainda, não há limite (e não criamos nada)."""
    cur.execute("SELECT to_regclass('limites_gasto') IS NOT NULL;")
    linha = cur.fetchone()
    return bool(linha[0] if not isinstance(linha, dict) else next(iter(linha.values())))


# ---------------------------------------------------------------- categorias

def _sem_acento(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.strip().lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


def rotulo(categoria: str | None) -> str:
    """"comida" -> "Comida"; None -> "Gasto total"."""
    if not categoria:
        return TOTAL
    return categoria[:1].upper() + categoria[1:]


def resolver_categoria(cur, nome: str | None) -> tuple[int | None, str | None] | str:
    """(category_id, nome no banco) para um nome dito pelo usuário; (None,
    None) para o gasto total. Devolve uma mensagem se a categoria não existe."""
    if nome is None or not str(nome).strip() or _sem_acento(str(nome)) in _PALAVRAS_DO_TOTAL:
        return None, None
    procurado = _sem_acento(str(nome))
    procurado = _SINONIMOS.get(procurado, procurado)
    cur.execute("SELECT id, name FROM categories ORDER BY id;")
    linhas = [(l["id"], l["name"]) if isinstance(l, dict) else (l[0], l[1]) for l in cur.fetchall()]
    for categoria_id, nome_no_banco in linhas:
        if _sem_acento(nome_no_banco) == procurado:
            return int(categoria_id), nome_no_banco
    nomes = ", ".join(n for _, n in linhas)
    return f"A categoria '{nome}' não existe. Use uma destas: {nomes}; ou omita para o gasto total."


# ---------------------------------------------------------------- contas

_CENTAVO = Decimal("0.01")


def _dinheiro(valor) -> Decimal:
    return Decimal(str(valor or 0)).quantize(_CENTAVO, rounding=ROUND_HALF_UP)


def situacao(valor_mensal, gasto, mes: date, dia_de_hoje: date | None = None) -> dict:
    """Como está o limite no mês que começa em `mes`, visto em `dia_de_hoje`.

    status: "ok", "atencao" (80% ou mais) ou "estourou" (passou do limite).
    No mês em curso, também: dias que faltam (contando hoje), quanto dá
    para gastar por dia sem passar do limite, quanto seria o gasto "no
    ritmo" até hoje (limite proporcional aos dias) e se está acima dele."""
    dia_de_hoje = dia_de_hoje or hoje()
    mes = mes.replace(day=1)
    limite = _dinheiro(valor_mensal)
    gasto_ = _dinheiro(gasto)
    sobra = limite - gasto_
    percentual = (gasto_ / limite * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) if limite else Decimal("0")

    if gasto_ > limite:
        status = "estourou"
    elif percentual >= ATENCAO:
        status = "atencao"
    else:
        status = "ok"

    saida: dict = {
        "limite": float(limite),
        "gasto": float(gasto_),
        "restante": float(max(sobra, Decimal("0"))),
        "percentual": float(percentual),
        "status": status,
    }
    if sobra < 0:
        saida["passou"] = float(-sobra)

    if mes == dia_de_hoje.replace(day=1):
        dias_no_mes = calendar.monthrange(mes.year, mes.month)[1]
        dias_restantes = dias_no_mes - dia_de_hoje.day + 1
        no_ritmo = (limite * dia_de_hoje.day / dias_no_mes).quantize(_CENTAVO, rounding=ROUND_HALF_UP)
        saida["dias_restantes"] = dias_restantes
        saida["no_ritmo_ate_hoje"] = float(no_ritmo)
        saida["acima_do_ritmo"] = status != "estourou" and gasto_ > no_ritmo
        if sobra > 0:
            saida["pode_gastar_por_dia"] = float((sobra / dias_restantes).quantize(_CENTAVO, rounding=ROUND_DOWN))
    return saida


# ---------------------------------------------------------------- leitura

_SQL_LIMITES = """
    SELECT l.id, l.category_id, c.name AS categoria, l.valor_mensal, l.criado_em
    FROM limites_gasto l
    LEFT JOIN categories c ON c.id = l.category_id
    WHERE l.ativo
    ORDER BY l.category_id IS NOT NULL, c.name;
"""

_DIA_LOCAL = "(t.occurred_at AT TIME ZONE 'America/Sao_Paulo')::date"
_SQL_GASTOS = f"""
    SELECT LOWER(COALESCE(c.name, 'outros')) AS categoria, SUM(t.amount) AS total
    FROM transactions t
    LEFT JOIN categories c ON c.id = t.category_id
    WHERE t.type = 2 AND t.amount <> 0 AND {_DIA_LOCAL} BETWEEN %s AND %s
    GROUP BY 1;
"""


def _linha(linha) -> dict:
    if isinstance(linha, dict):
        return linha
    return dict(zip(("id", "category_id", "categoria", "valor_mensal", "criado_em"), linha))


def listar(cur) -> list[dict]:
    """Limites ativos: id, category_id, categoria (nome ou None = total),
    valor_mensal e criado_em. O total vem primeiro."""
    cur.execute(_SQL_LIMITES)
    return [_linha(l) for l in cur.fetchall()]


def vale_no_mes(limite: dict, mes: date) -> bool:
    """Um limite conta a partir do mês em que foi criado."""
    criado = limite["criado_em"].astimezone(FUSO).date().replace(day=1)
    return criado <= mes.replace(day=1)


def gastos_por_categoria(cur, de: date, ate: date) -> dict[str, float]:
    """Saídas entre de e ate (dias locais), por categoria em minúsculas."""
    cur.execute(_SQL_GASTOS, (de, ate))
    gastos = {}
    for linha in cur.fetchall():
        categoria, total = (linha["categoria"], linha["total"]) if isinstance(linha, dict) else linha
        gastos[categoria] = float(total or 0)
    return gastos


def gasto_do_limite(limite: dict, gastos: dict[str, float]) -> float:
    if limite.get("categoria") is None:
        return round(sum(gastos.values()), 2)
    return round(gastos.get(limite["categoria"].lower(), 0.0), 2)


def descrever(limite: dict, gastos: dict[str, float], mes: date, dia_de_hoje: date | None = None) -> dict:
    """Um limite no formato da tool e do painel: quem é e como está no mês."""
    return {
        "id": limite["id"],
        "categoria": limite.get("categoria"),
        "nome": rotulo(limite.get("categoria")),
        **situacao(limite["valor_mensal"], gasto_do_limite(limite, gastos), mes, dia_de_hoje),
    }


def limites_do_mes(cur, mes: date, dia_de_hoje: date | None = None, categoria_ids=None) -> list[dict]:
    """Os limites que valem no mês, já com a situação. categoria_ids filtra
    (use None dentro do conjunto para o total)."""
    dia_de_hoje = dia_de_hoje or hoje()
    mes = mes.replace(day=1)
    ate = min(mes.replace(day=calendar.monthrange(mes.year, mes.month)[1]), dia_de_hoje)
    limites = [l for l in listar(cur) if vale_no_mes(l, mes)]
    if categoria_ids is not None:
        limites = [l for l in limites if l["category_id"] in categoria_ids]
    if not limites:
        return []
    gastos = gastos_por_categoria(cur, mes, ate)
    return [descrever(l, gastos, mes, dia_de_hoje) for l in limites]


# ---------------------------------------------------------------- escrita
# Recebem o cursor de quem chama: a tool passa o da transação do turno.

def definir(cur, category_id: int | None, valor_mensal, source_text: str | None) -> tuple[int, float | None]:
    """Cria o limite da categoria (ou do total) ou altera o que já existe.
    Devolve o id e o valor anterior (None se o limite é novo)."""
    cur.execute(
        """
        SELECT id, valor_mensal FROM limites_gasto
        WHERE ativo AND COALESCE(category_id, 0) = COALESCE(%s, 0)
        FOR UPDATE;
        """,
        (category_id,),
    )
    atual = cur.fetchone()
    if atual:
        limite_id, anterior = (atual["id"], atual["valor_mensal"]) if isinstance(atual, dict) else atual
        cur.execute(
            """
            UPDATE limites_gasto SET valor_mensal = %s, source_text = %s, atualizado_em = NOW()
            WHERE id = %s;
            """,
            (_dinheiro(valor_mensal), source_text, limite_id),
        )
        return int(limite_id), float(anterior)
    cur.execute(
        """
        INSERT INTO limites_gasto (category_id, valor_mensal, source_text)
        VALUES (%s, %s, %s) RETURNING id;
        """,
        (category_id, _dinheiro(valor_mensal), source_text),
    )
    linha = cur.fetchone()
    return int(linha["id"] if isinstance(linha, dict) else linha[0]), None


def remover(cur, category_id: int | None) -> float | None:
    """Desativa o limite da categoria (ou do total). Devolve o valor que ele
    tinha, ou None se não havia limite."""
    cur.execute(
        """
        UPDATE limites_gasto SET ativo = FALSE, removido_em = NOW(), atualizado_em = NOW()
        WHERE ativo AND COALESCE(category_id, 0) = COALESCE(%s, 0)
        RETURNING valor_mensal;
        """,
        (category_id,),
    )
    linha = cur.fetchone()
    if not linha:
        return None
    return float(linha["valor_mensal"] if isinstance(linha, dict) else linha[0])
