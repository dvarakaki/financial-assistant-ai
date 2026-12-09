"""
Painel financeiro: os números do mês que a pessoa mais quer ver, numa leitura.

Duas consultas, na mesma conexão: os lançamentos da janela (o mês escolhido e
os anteriores que entram na evolução) e os totais de todo o histórico (saldo
acumulado e o primeiro dia com lançamento). O resto é conta em Python, em
montar_painel, que não depende do banco e por isso é testável sem ele.

Transferências e lançamentos zerados (removidos pelo usuário) ficam de fora,
como em summarize_transactions. Os gráficos saem de app.graficos.montar_grafico,
o mesmo formato (e a mesma validação) dos gráficos do chat.

Os objetivos que a pessoa combinou com o assessor também aparecem aqui: as
metas de economia (app/metas.py) e os limites de gasto por mês
(app/limites.py), com as mesmas contas que as tools devolvem no chat. As
tabelas deles só existem depois da primeira meta ou do primeiro limite; até
lá, o painel mostra as listas vazias sem criar nada.
"""
from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from psycopg2.extras import RealDictCursor

from app import limites as limites_de_gasto
from app import metas as metas_de_economia
from app.graficos import montar_grafico
from app.infra.db import get_conn

FUSO = ZoneInfo("America/Sao_Paulo")
MESES_NA_EVOLUCAO = 6
MAX_CATEGORIAS = 7          # as maiores; o resto vira "Demais categorias"
MAX_GASTOS = 5
MAX_RECENTES = 8
DEMAIS = "Demais categorias"
_TIPOS = {1: "entradas", 2: "saidas"}
_MESES = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]

_DIA_LOCAL = "(t.occurred_at AT TIME ZONE 'America/Sao_Paulo')::date"
_SQL_JANELA = f"""
    SELECT t.id, t.type, t.amount, COALESCE(c.name, 'outros'),
           t.description, t.payment_method, {_DIA_LOCAL}
    FROM transactions t
    LEFT JOIN categories c ON c.id = t.category_id
    WHERE t.type IN (1, 2) AND t.amount <> 0
      AND {_DIA_LOCAL} BETWEEN %s AND %s
"""
_SQL_HISTORICO = f"""
    SELECT COALESCE(SUM(t.amount) FILTER (WHERE t.type = 1), 0),
           COALESCE(SUM(t.amount) FILTER (WHERE t.type = 2), 0),
           MIN({_DIA_LOCAL})
    FROM transactions t
    WHERE t.type IN (1, 2) AND t.amount <> 0
"""


@dataclass(frozen=True)
class Lancamento:
    id: int
    tipo: str               # "entradas" ou "saidas"
    valor: float
    categoria: str
    descricao: str | None
    forma: str | None       # forma de pagamento
    dia: date               # dia no horário de Brasília


@dataclass(frozen=True)
class Historico:
    entradas: float
    saidas: float
    primeiro_dia: date | None


@dataclass(frozen=True)
class Objetivos:
    """Linhas cruas do banco: metas (app.metas.listar_do_painel) e limites
    ativos (app.limites.listar)."""
    metas: tuple = ()
    limites: tuple = ()


# --- datas -------------------------------------------------------------------

def _somar_meses(primeiro: date, meses: int) -> date:
    total = primeiro.year * 12 + primeiro.month - 1 + meses
    return date(total // 12, total % 12 + 1, 1)


def _fim_do_mes(dia: date) -> date:
    return dia.replace(day=calendar.monthrange(dia.year, dia.month)[1])


def _nome_do_mes(primeiro: date) -> str:
    return _MESES[primeiro.month - 1]


def _trecho(de: date, ate: date) -> str:
    """'novembro' para o mês inteiro, '1 a 8 de novembro' para um pedaço."""
    if de.day == 1 and ate == _fim_do_mes(de):
        return _nome_do_mes(de)
    if de == ate:
        return f"{de.day} de {_nome_do_mes(de)}"
    return f"{de.day} a {ate.day} de {_nome_do_mes(de)}"


def mes_valido(mes: date, hoje: date) -> date:
    """O primeiro dia do mês pedido, sem passar do mês atual."""
    atual = hoje.replace(day=1)
    primeiro = mes.replace(day=1)
    return min(primeiro, atual)


# --- leitura -----------------------------------------------------------------

def _tabela_existe(cur, nome: str) -> bool:
    cur.execute("SELECT to_regclass(%s) IS NOT NULL AS existe;", (nome,))
    return bool(cur.fetchone()["existe"])


def _ler_objetivos(cur, mes: date, fim: date) -> Objetivos:
    metas = metas_de_economia.listar_do_painel(cur, mes, fim) if _tabela_existe(cur, "metas") else []
    limites = limites_de_gasto.listar(cur) if _tabela_existe(cur, "limites_gasto") else []
    return Objetivos(tuple(metas), tuple(limites))


def ler_dados(inicio: date, fim: date, mes: date | None = None) -> tuple[list[Lancamento], Historico, Objetivos]:
    """Os lançamentos entre inicio e fim (dias locais), os totais do
    histórico e as metas e limites que valem para o mês `mes`."""
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            objetivos = _ler_objetivos(cur, mes or inicio, fim)
        with conn.cursor() as cur:
            cur.execute(_SQL_JANELA, (inicio, fim))
            lancamentos = [
                Lancamento(
                    id=int(id_), tipo=_TIPOS[int(tipo)], valor=round(float(valor), 2),
                    categoria=str(categoria or "outros"), descricao=descricao,
                    forma=forma, dia=dia,
                )
                for id_, tipo, valor, categoria, descricao, forma, dia in cur.fetchall()
            ]
            cur.execute(_SQL_HISTORICO)
            entradas, saidas, primeiro_dia = cur.fetchone()
    finally:
        conn.close()
    historico = Historico(round(float(entradas), 2), round(float(saidas), 2), primeiro_dia)
    return lancamentos, historico, objetivos


def ler_painel(mes: date, hoje: date) -> dict:
    mes = mes_valido(mes, hoje)
    inicio = _somar_meses(mes, -(MESES_NA_EVOLUCAO - 1))
    fim = min(_fim_do_mes(mes), hoje)
    lancamentos, historico, objetivos = ler_dados(inicio, fim, mes)
    return montar_painel(lancamentos, historico, mes, hoje, objetivos)


# --- contas ------------------------------------------------------------------

def _soma(lancamentos, tipo: str) -> float:
    return round(sum(l.valor for l in lancamentos if l.tipo == tipo), 2)


def _rotulo_da_categoria(nome: str) -> str:
    nome = nome.strip() or "outros"
    return nome[:1].upper() + nome[1:]


def _por_categoria(gastos: list[Lancamento]) -> dict[str, float]:
    """Soma das saídas por categoria em minúsculas (a chave de app.limites)."""
    somas: dict[str, float] = defaultdict(float)
    for gasto in gastos:
        somas[(gasto.categoria.strip() or "outros").lower()] += gasto.valor
    return {nome: round(valor, 2) for nome, valor in somas.items()}


def _categorias(gastos: list[Lancamento], anteriores: list[Lancamento] = (),
                limites: list[dict] = ()) -> list[dict]:
    """Saídas por categoria, da maior para a menor; o rabo vira "Demais categorias".
    Cada uma leva quanto saiu no período de comparação (`anterior`) e, se a
    categoria tiver limite de gasto, a situação dele (`limite`)."""
    por_categoria: dict[str, list[Lancamento]] = defaultdict(list)
    for gasto in gastos:
        por_categoria[_rotulo_da_categoria(gasto.categoria)].append(gasto)
    antes = {_rotulo_da_categoria(nome): valor for nome, valor in _por_categoria(list(anteriores)).items()}
    do_limite = {l["categoria"].lower(): l for l in limites if l.get("categoria")}
    total = sum(g.valor for g in gastos)
    linhas = sorted(
        ({"nome": nome, "valor": round(sum(g.valor for g in itens), 2), "lancamentos": len(itens),
          "anterior": antes.get(nome, 0.0)}
         for nome, itens in por_categoria.items()),
        key=lambda linha: (-linha["valor"], linha["nome"]),
    )
    if len(linhas) > MAX_CATEGORIAS:
        manter, resto = linhas[: MAX_CATEGORIAS - 1], linhas[MAX_CATEGORIAS - 1:]
        linhas = manter + [{
            "nome": DEMAIS,
            "valor": round(sum(l["valor"] for l in resto), 2),
            "lancamentos": sum(l["lancamentos"] for l in resto),
            "anterior": round(sum(l["anterior"] for l in resto), 2),
            "categorias": [l["nome"] for l in resto],
        }]
    for linha in linhas:
        linha["parte"] = round(linha["valor"] / total, 4) if total else 0.0
        limite = do_limite.get(linha["nome"].lower())
        if limite and linha["nome"] != DEMAIS:
            linha["limite"] = {k: limite[k] for k in ("limite", "percentual", "status")}
    return linhas


def _ultimos(lancamentos: list[Lancamento]) -> list[dict]:
    """As movimentações mais recentes do período, entradas e saídas."""
    recentes = sorted(lancamentos, key=lambda l: (l.dia.toordinal(), l.id), reverse=True)[:MAX_RECENTES]
    return [
        {
            "id": l.id,
            "tipo": l.tipo,
            "descricao": (l.descricao or "").strip() or _rotulo_da_categoria(l.categoria),
            "categoria": _rotulo_da_categoria(l.categoria),
            "valor": l.valor,
            "dia": l.dia.isoformat(),
            "forma": (l.forma or "").strip() or None,
        }
        for l in recentes
    ]


def _limites(linhas, gastos: list[Lancamento], mes: date, hoje: date) -> list[dict]:
    """Os limites que valem no mês, com o gasto do mês (até hoje, no mês em curso)."""
    somas = _por_categoria(gastos)
    validos = [l for l in linhas if limites_de_gasto.vale_no_mes(l, mes)]
    return [limites_de_gasto.descrever(l, somas, mes, hoje) for l in validos]


def _metas(linhas, hoje: date) -> list[dict]:
    saida = []
    for linha in linhas:
        meta = metas_de_economia.descrever(linha, hoje)
        meta["guardado_no_mes"] = round(float(linha.get("guardado_no_periodo") or 0), 2)
        saida.append(meta)
    return saida


def _maiores_gastos(gastos: list[Lancamento]) -> list[dict]:
    maiores = sorted(gastos, key=lambda g: (-g.valor, -g.dia.toordinal(), -g.id))[:MAX_GASTOS]
    return [
        {
            "id": g.id,
            "descricao": (g.descricao or "").strip() or _rotulo_da_categoria(g.categoria),
            "categoria": _rotulo_da_categoria(g.categoria),
            "valor": g.valor,
            "dia": g.dia.isoformat(),
            "forma": (g.forma or "").strip() or None,
        }
        for g in maiores
    ]


def _grafico_por_dia(gastos: list[Lancamento], de: date, ate: date) -> dict | None:
    por_dia: dict[date, float] = defaultdict(float)
    for gasto in gastos:
        por_dia[gasto.dia] += gasto.valor
    dias = [de + timedelta(days=i) for i in range((ate - de).days + 1)]
    return montar_grafico({
        "agrupado_por": "dia", "de": de.isoformat(), "ate": ate.isoformat(),
        "series": ["saidas"],
        "linhas": [{"grupo": d.isoformat(), "saidas": round(por_dia[d], 2)} for d in dias],
    })


def _grafico_por_mes(lancamentos: list[Lancamento], de: date, ate: date) -> dict | None:
    meses, mes = [], de.replace(day=1)
    while mes <= ate:
        meses.append(mes)
        mes = _somar_meses(mes, 1)
    linhas = []
    for primeiro in meses:
        do_mes = [l for l in lancamentos if (l.dia.year, l.dia.month) == (primeiro.year, primeiro.month)]
        linhas.append({
            "grupo": f"{primeiro.year:04d}-{primeiro.month:02d}",
            "entradas": _soma(do_mes, "entradas"),
            "saidas": _soma(do_mes, "saidas"),
        })
    return montar_grafico({
        "agrupado_por": "mes", "de": de.isoformat(), "ate": ate.isoformat(),
        "series": ["entradas", "saidas"], "linhas": linhas,
    })


def montar_painel(lancamentos: list[Lancamento], historico: Historico, mes: date, hoje: date,
                  objetivos: Objetivos | None = None) -> dict:
    """Os números do painel para o mês `mes` (primeiro dia), vistos em `hoje`."""
    objetivos = objetivos or Objetivos()
    mes = mes_valido(mes, hoje)
    atual = mes == hoje.replace(day=1)
    de = mes
    ate = hoje if atual else _fim_do_mes(mes)
    dias_no_mes = _fim_do_mes(mes).day
    dias_decorridos = (ate - de).days + 1

    do_mes = [l for l in lancamentos if de <= l.dia <= ate]
    gastos = [l for l in do_mes if l.tipo == "saidas"]
    entradas, saidas = _soma(do_mes, "entradas"), _soma(do_mes, "saidas")
    saldo = round(entradas - saidas, 2)

    # Comparação justa: no mês em curso, o mesmo trecho do mês anterior
    # (dia 1 até o mesmo dia); num mês fechado, o mês anterior inteiro.
    anterior_de = _somar_meses(mes, -1)
    anterior_fim = _fim_do_mes(anterior_de)
    anterior_ate = anterior_de.replace(day=min(ate.day, anterior_fim.day)) if atual else anterior_fim
    do_anterior = [l for l in lancamentos if anterior_de <= l.dia <= anterior_ate]

    por_dia: dict[date, float] = defaultdict(float)
    for gasto in gastos:
        por_dia[gasto.dia] += gasto.valor
    maior_dia = max(por_dia.items(), key=lambda item: (item[1], item[0]), default=None)

    # Projeção do mês em curso: o que já saiu mais o que saiu no RESTO do mês
    # anterior (do dia seguinte a hoje até o fim). Uma regra de três jogaria o
    # aluguel pago no dia 7 para o mês inteiro; assim, gasto que já aconteceu
    # não conta duas vezes. Sem lançamentos no mês anterior, não há base.
    projecao = None
    tem_base = any(anterior_de <= l.dia <= anterior_fim for l in lancamentos)
    if atual and ate < _fim_do_mes(mes) and tem_base:
        resto = sum(
            l.valor for l in lancamentos
            if l.tipo == "saidas" and anterior_de <= l.dia <= anterior_fim and l.dia.day > ate.day
        )
        projecao = round(saidas + resto, 2)

    limites = _limites(objetivos.limites, gastos, mes, hoje)
    metas = _metas(objetivos.metas, hoje)
    ativas = [m for m in metas if m["status"] == "ativa"]

    primeiro_mes = historico.primeiro_dia.replace(day=1) if historico.primeiro_dia else None
    evolucao_de = max(_somar_meses(mes, -(MESES_NA_EVOLUCAO - 1)), primeiro_mes or mes)
    evolucao_de = min(evolucao_de, mes)

    return {
        "mes": f"{mes.year:04d}-{mes.month:02d}",
        "nome_do_mes": _nome_do_mes(mes),
        "rotulo": f"{_nome_do_mes(mes)} de {mes.year}",
        "atual": atual,
        "de": de.isoformat(),
        "ate": ate.isoformat(),
        "dias_decorridos": dias_decorridos,
        "dias_no_mes": dias_no_mes,
        "entradas": entradas,
        "saidas": saidas,
        "saldo": saldo,
        "lancamentos": len(do_mes),
        "taxa_de_economia": round(saldo / entradas, 4) if entradas > 0 else None,
        "gasto_sobre_entradas": round(saidas / entradas, 4) if entradas > 0 else None,
        "media_diaria": round(saidas / dias_decorridos, 2),
        "projecao": projecao,
        "maior_dia": {"dia": maior_dia[0].isoformat(), "valor": round(maior_dia[1], 2)} if maior_dia else None,
        "anterior": {
            "mes": f"{anterior_de.year:04d}-{anterior_de.month:02d}",
            "nome_do_mes": _nome_do_mes(anterior_de),
            "trecho": _trecho(anterior_de, anterior_ate),
            "de": anterior_de.isoformat(),
            "ate": anterior_ate.isoformat(),
            "entradas": _soma(do_anterior, "entradas"),
            "saidas": _soma(do_anterior, "saidas"),
        },
        "categorias": _categorias(gastos, [l for l in do_anterior if l.tipo == "saidas"], limites),
        "maiores_gastos": _maiores_gastos(gastos),
        "ultimos_lancamentos": _ultimos(do_mes),
        "limites": limites,
        "metas": metas,
        "metas_resumo": {
            "ativas": len(ativas),
            "guardado_no_mes": round(sum(m["guardado_no_mes"] for m in metas), 2),
            "guardado": round(sum(m["guardado"] for m in ativas), 2),
            "valor_alvo": round(sum(m["valor_alvo"] for m in ativas), 2),
        },
        "graficos": {
            "por_dia": _grafico_por_dia(gastos, de, ate),
            "por_mes": _grafico_por_mes(lancamentos, evolucao_de, ate),
        },
        "historico": {
            "saldo": round(historico.entradas - historico.saidas, 2),
            "primeiro_dia": historico.primeiro_dia.isoformat() if historico.primeiro_dia else None,
            "primeiro_mes": f"{primeiro_mes.year:04d}-{primeiro_mes.month:02d}" if primeiro_mes else None,
        },
        "mes_atual": f"{hoje.year:04d}-{hoje.month:02d}",
    }
