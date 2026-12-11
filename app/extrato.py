"""
Extrato: todas as entradas e saídas, com filtros, do mais recente para o mais
antigo. Só leitura.

O painel (app/painel.py) resume um mês; aqui a pessoa vê cada lançamento,
filtra por período, tipo, categoria ou texto e baixa tudo em CSV. Os totais
valem para o filtro inteiro, não só para a página. Cada dia da página leva
também o saldo de todo o histórico ao fim dele, como num extrato de banco:
esse saldo ignora os filtros, porque é o dinheiro que havia naquele dia.

Como no painel, transferências e lançamentos zerados ficam de fora, e o dia
é o do horário de Brasília.
"""
from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass
from datetime import date

from app.infra.db import get_conn

POR_PAGINA = 50
MAX_CSV = 10_000
TIPOS = {"entradas": 1, "saidas": 2}
_TIPO_DO_ID = {1: "entradas", 2: "saidas"}

_DIA = "(t.occurred_at AT TIME ZONE 'America/Sao_Paulo')::date"
_CATEGORIA = "COALESCE(c.name, 'outros')"
_BASE = f"""
    FROM transactions t
    LEFT JOIN categories c ON c.id = t.category_id
    WHERE t.type IN (1, 2) AND t.amount <> 0
"""


@dataclass(frozen=True)
class Filtros:
    de: date | None = None
    ate: date | None = None
    tipo: str | None = None          # "entradas" ou "saidas"
    categoria: str | None = None     # nome, sem diferença de caixa
    busca: str | None = None         # trecho da descrição, do texto original ou da categoria

    def como_dict(self) -> dict:
        return {
            "de": self.de.isoformat() if self.de else None,
            "ate": self.ate.isoformat() if self.ate else None,
            "tipo": self.tipo,
            "categoria": self.categoria,
            "busca": self.busca,
        }


def _escapar_like(texto: str) -> str:
    """% e _ digitados pela pessoa são letras, não curingas."""
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def onde(f: Filtros) -> tuple[str, list]:
    """O trecho do WHERE (depois de _BASE) e os parâmetros dele."""
    sql, params = [], []
    if f.de:
        sql.append(f"AND {_DIA} >= %s")
        params.append(f.de)
    if f.ate:
        sql.append(f"AND {_DIA} <= %s")
        params.append(f.ate)
    if f.tipo in TIPOS:
        sql.append("AND t.type = %s")
        params.append(TIPOS[f.tipo])
    if f.categoria and f.categoria.strip():
        sql.append(f"AND lower({_CATEGORIA}) = lower(%s)")
        params.append(f.categoria.strip())
    if f.busca and f.busca.strip():
        sql.append(f"AND (t.description ILIKE %s OR t.source_text ILIKE %s OR {_CATEGORIA} ILIKE %s)")
        params.extend([f"%{_escapar_like(f.busca.strip())}%"] * 3)
    return " ".join(sql), params


def _rotulo(categoria: str | None) -> str:
    nome = (categoria or "").strip() or "outros"
    return nome[:1].upper() + nome[1:]


def _lancamento(linha) -> dict:
    id_, dia, tipo, valor, categoria, descricao, forma, texto = linha
    return {
        "id": int(id_),
        "dia": dia.isoformat(),
        "tipo": _TIPO_DO_ID[int(tipo)],
        "valor": round(float(valor), 2),
        "categoria": _rotulo(categoria),
        "descricao": (descricao or "").strip() or _rotulo(categoria),
        "forma": (forma or "").strip() or None,
        "texto_original": (texto or "").strip() or None,
    }


_COLUNAS = f"t.id, {_DIA}, t.type, t.amount, {_CATEGORIA}, t.description, t.payment_method, t.source_text"
_ORDEM = f"ORDER BY {_DIA} DESC, t.id DESC"


def ler_extrato(f: Filtros, pagina: int = 1, por_pagina: int = POR_PAGINA) -> dict:
    trecho, params = onde(f)
    pagina = max(1, int(pagina))
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"""SELECT COUNT(*),
                           COALESCE(SUM(t.amount) FILTER (WHERE t.type = 1), 0),
                           COALESCE(SUM(t.amount) FILTER (WHERE t.type = 2), 0)
                    {_BASE} {trecho};""",
                params,
            )
            total, entradas, saidas = cur.fetchone()

            cur.execute(
                f"SELECT {_COLUNAS} {_BASE} {trecho} {_ORDEM} LIMIT %s OFFSET %s;",
                [*params, por_pagina, (pagina - 1) * por_pagina],
            )
            lancamentos = [_lancamento(linha) for linha in cur.fetchall()]

            dias = sorted({date.fromisoformat(l["dia"]) for l in lancamentos})
            por_dia, saldo_ao_fim = {}, {}
            if dias:
                # Totais de cada dia da página com o filtro (um dia pode
                # continuar na página seguinte; o total dele já vem inteiro).
                cur.execute(
                    f"""SELECT {_DIA} AS dia,
                               COALESCE(SUM(t.amount) FILTER (WHERE t.type = 1), 0),
                               COALESCE(SUM(t.amount) FILTER (WHERE t.type = 2), 0),
                               COUNT(*)
                        {_BASE} {trecho} AND {_DIA} = ANY(%s)
                        GROUP BY 1;""",
                    [*params, dias],
                )
                por_dia = {dia: (e, s, n) for dia, e, s, n in cur.fetchall()}
                # Saldo de todo o histórico ao fim de cada dia (sem filtro).
                cur.execute(
                    f"""SELECT dia, acumulado FROM (
                            SELECT dia, SUM(liquido) OVER (ORDER BY dia) AS acumulado
                            FROM (
                                SELECT {_DIA} AS dia,
                                       SUM(CASE WHEN t.type = 1 THEN t.amount ELSE -t.amount END) AS liquido
                                {_BASE}
                                GROUP BY 1
                            ) diario
                        ) saldos
                        WHERE dia = ANY(%s);""",
                    [dias],
                )
                saldo_ao_fim = {dia: acumulado for dia, acumulado in cur.fetchall()}

            cur.execute(f"SELECT DISTINCT lower({_CATEGORIA}) {_BASE} ORDER BY 1;")
            categorias = [_rotulo(nome) for (nome,) in cur.fetchall()]
            cur.execute(f"SELECT MIN({_DIA}) {_BASE};")
            (primeiro_dia,) = cur.fetchone()
    finally:
        conn.close()
    return montar_extrato(f, pagina, por_pagina, int(total), float(entradas), float(saidas),
                          lancamentos, por_dia, saldo_ao_fim, categorias, primeiro_dia)


def montar_extrato(f: Filtros, pagina: int, por_pagina: int, total: int, entradas: float, saidas: float,
                   lancamentos: list[dict], por_dia: dict, saldo_ao_fim: dict,
                   categorias: list[str], primeiro_dia: date | None) -> dict:
    """A resposta da API, sem banco (testável)."""
    paginas = max(1, math.ceil(total / por_pagina)) if total else 1
    dias = []
    for dia in sorted({l["dia"] for l in lancamentos}, reverse=True):
        chave = date.fromisoformat(dia)
        e, s, n = por_dia.get(chave, (0, 0, 0))
        saldo = saldo_ao_fim.get(chave)
        dias.append({
            "dia": dia,
            "entradas": round(float(e), 2),
            "saidas": round(float(s), 2),
            "liquido": round(float(e) - float(s), 2),
            "lancamentos": int(n),
            "saldo_ao_fim": round(float(saldo), 2) if saldo is not None else None,
        })
    return {
        "filtros": f.como_dict(),
        "total": total,
        "entradas": round(entradas, 2),
        "saidas": round(saidas, 2),
        "saldo": round(entradas - saidas, 2),
        "pagina": pagina,
        "por_pagina": por_pagina,
        "paginas": paginas,
        "tem_mais": pagina < paginas,
        "lancamentos": lancamentos,
        "dias": dias,
        "categorias": categorias,
        "primeiro_dia": primeiro_dia.isoformat() if primeiro_dia else None,
    }


def _brl(valor: float) -> str:
    """1234.5 -> "1234,50": o Excel em português lê como número."""
    return f"{valor:.2f}".replace(".", ",")


def gerar_csv(f: Filtros) -> str:
    """Todos os lançamentos do filtro (até MAX_CSV), separados por ";", com
    vírgula decimal e BOM: abre certo no Excel e no Google Planilhas."""
    trecho, params = onde(f)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {_COLUNAS} {_BASE} {trecho} {_ORDEM} LIMIT %s;", [*params, MAX_CSV])
            linhas = [_lancamento(linha) for linha in cur.fetchall()]
    finally:
        conn.close()
    return csv_dos_lancamentos(linhas)


def _texto_seguro(texto: str) -> str:
    """Texto que começa com = + - @ vira fórmula no Excel; um apóstrofo na
    frente o mantém como texto."""
    return f"'{texto}" if texto[:1] in ("=", "+", "-", "@", "\t", "\r") else texto


def csv_dos_lancamentos(linhas: list[dict]) -> str:
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(["Data", "Tipo", "Descrição", "Categoria", "Forma de pagamento", "Valor", "ID"])
    for l in linhas:
        dia = date.fromisoformat(l["dia"])
        sinal = 1 if l["tipo"] == "entradas" else -1
        escritor.writerow([
            dia.strftime("%d/%m/%Y"),
            "Entrada" if l["tipo"] == "entradas" else "Saída",
            _texto_seguro(l["descricao"]),
            _texto_seguro(l["categoria"]),
            _texto_seguro(l["forma"] or ""),
            _brl(sinal * l["valor"]),
            l["id"],
        ])
    return "﻿" + saida.getvalue()
