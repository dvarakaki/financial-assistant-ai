"""Gráficos do chat, montados a partir do que as tools devolveram no turno.

O modelo não escreve o gráfico. Ele só escolhe a consulta (summarize_transactions,
com group_by, período e, se o usuário pedir, o formato). Os números saem do
artifact da ToolMessage, que é o resultado do Postgres sem passar pelo modelo.
Este módulo valida esses números e decide a forma:

  categoria, uma série   -> barras horizontais, da maior para a menor
  mês ou dia             -> colunas na ordem do tempo (duas séries: lado a lado)
  "pizza" pedida         -> barra de participação (até 6 partes, o resto
                            vira "Demais categorias"); pizza compara mal
                            valores próximos, a barra dá o mesmo recado
  "tabela" pedida        -> só a tabela

O gráfico só vai para a tela se o juiz aprovar a resposta (app/graph.py).
"""
from __future__ import annotations

import math
from datetime import date
from typing import Any

TOOL_DO_GRAFICO = "summarize_transactions"
MAX_PONTOS = 92          # igual ao limite de dias da tool
MAX_PARTES = 6           # barra de participação: 5 maiores + "Demais"
NOME_DA_SERIE = {"entradas": "Entradas", "saidas": "Saídas"}
NOME_DO_GRUPO = {"categoria": "categoria", "mes": "mês", "dia": "dia"}
_MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
_MESES_LONGOS = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]


def _br(iso: str | None) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day:02d}/{d.month:02d}/{d.year}"


def _rotulos(agrupado_por: str, grupo: str) -> tuple[str, str]:
    """Rótulo curto (eixo) e longo (tabela e dica) de um grupo."""
    if agrupado_por == "mes":
        ano, mes = (int(p) for p in grupo.split("-"))
        return f"{_MESES[mes - 1]}/{str(ano)[2:]}", f"{_MESES_LONGOS[mes - 1]} de {ano}"
    if agrupado_por == "dia":
        d = date.fromisoformat(grupo)
        return f"{d.day:02d}/{d.month:02d}", _br(grupo)
    nome = grupo.strip() or "outros"
    nome = nome[:1].upper() + nome[1:]
    return nome, nome


def _subtitulo(resumo: dict) -> str:
    de, ate = resumo.get("de"), resumo.get("ate")
    if de and ate:
        texto = f"{_br(de)} a {_br(ate)}"
    elif de:
        texto = f"Desde {_br(de)}"
    elif ate:
        texto = f"Até {_br(ate)}"
    else:
        texto = "Todo o histórico"
    filtro = (resumo.get("filtro_texto") or "").strip()
    if filtro:
        texto += f" · com “{filtro}”"
    return texto


def _numero(valor: Any) -> float | None:
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return round(numero, 2) if math.isfinite(numero) else None


def _resumos_do_turno(mensagens: list) -> list[dict]:
    """Artifacts de summarize_transactions que deram certo, na ordem do turno."""
    resumos = []
    for mensagem in mensagens:
        if getattr(mensagem, "type", "") != "tool" or getattr(mensagem, "name", "") != TOOL_DO_GRAFICO:
            continue
        artifact = getattr(mensagem, "artifact", None)
        if isinstance(artifact, dict) and artifact.get("status") == "ok":
            resumos.append(artifact)
    return resumos


def montar_grafico(resumo: dict) -> dict | None:
    """Valida um resultado de summarize_transactions e devolve o gráfico, ou
    None quando não há o que desenhar (pedido "nenhum", tudo zero, um grupo só)."""
    pedido = resumo.get("grafico") or "auto"
    agrupado_por = resumo.get("agrupado_por")
    chaves = [s for s in (resumo.get("series") or []) if s in NOME_DA_SERIE][:2]
    linhas = resumo.get("linhas")
    if pedido == "nenhum" or agrupado_por not in NOME_DO_GRUPO or not chaves or not isinstance(linhas, list):
        return None
    if not linhas or len(linhas) > MAX_PONTOS:
        return None

    grupos, valores = [], {chave: [] for chave in chaves}
    for linha in linhas:
        if not isinstance(linha, dict) or not str(linha.get("grupo") or "").strip():
            return None
        numeros = [_numero(linha.get(chave)) for chave in chaves]
        if any(n is None for n in numeros):
            return None
        # Categoria sem valor em nenhuma série não ocupa barra; na linha do
        # tempo o zero fica, porque o vazio também é informação.
        if agrupado_por == "categoria" and not any(numeros):
            continue
        grupos.append(str(linha["grupo"]))
        for chave, numero in zip(chaves, numeros):
            valores[chave].append(numero)

    com_valor = sum(1 for i in range(len(grupos)) if any(valores[c][i] for c in chaves))
    if com_valor == 0:
        return None

    forma = "colunas" if agrupado_por in {"mes", "dia"} else "barras_horizontais"
    pode_participacao = (
        agrupado_por == "categoria" and len(chaves) == 1
        and all(v >= 0 for v in valores[chaves[0]]) and com_valor >= 2
    )
    if pedido == "tabela":
        forma = "tabela"
    elif pedido == "pizza" and pode_participacao:
        forma = "participacao"
    elif com_valor < 2:
        # Um grupo só é um número, não um gráfico: a resposta em texto basta.
        return None

    if forma == "participacao" and len(grupos) > MAX_PARTES:
        chave = chaves[0]
        ordem = sorted(range(len(grupos)), key=lambda i: -valores[chave][i])
        manter, resto = ordem[: MAX_PARTES - 1], ordem[MAX_PARTES - 1:]
        grupos_novos = [grupos[i] for i in manter] + ["__demais__"]
        valores = {chave: [valores[chave][i] for i in manter] + [round(sum(valores[chave][i] for i in resto), 2)]}
        grupos = grupos_novos

    curtos, longos = [], []
    for grupo in grupos:
        if grupo == "__demais__":
            curto = longo = "Demais categorias"
        else:
            curto, longo = _rotulos(agrupado_por, grupo)
        curtos.append(curto)
        longos.append(longo)

    series = [
        {"chave": chave, "nome": NOME_DA_SERIE[chave], "valores": valores[chave]}
        for chave in chaves
    ]
    if len(chaves) == 1:
        titulo = f"{NOME_DA_SERIE[chaves[0]]} por {NOME_DO_GRUPO[agrupado_por]}"
    else:
        titulo = f"Entradas e saídas por {NOME_DO_GRUPO[agrupado_por]}"
    return {
        "forma": forma,
        "titulo": titulo,
        "subtitulo": _subtitulo(resumo),
        "moeda": "BRL",
        "agrupado_por": agrupado_por,
        "rotulos": curtos,
        "rotulos_longos": longos,
        "series": series,
        "totais": [
            {"nome": s["nome"], "valor": round(sum(s["valores"]), 2)} for s in series
        ],
    }


def grafico_do_turno(mensagens: list) -> dict | None:
    """O gráfico do último resumo agrupado deste turno que tenha o que mostrar."""
    for resumo in reversed(_resumos_do_turno(mensagens)):
        try:
            grafico = montar_grafico(resumo)
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            print(f"[graficos] resumo descartado: {type(exc).__name__}: {exc}")
            continue
        if grafico:
            return grafico
    return None
