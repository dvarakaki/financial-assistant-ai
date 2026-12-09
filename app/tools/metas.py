"""
Tools de metas de economia para o especialista financeiro.

"Quero comprar um celular de 3.500, vamos fazer uma meta?" vira criar_meta;
"guardei 300 pro celular" vira registrar_aporte; "quanto falta?" vira
consultar_metas. As contas (falta, percentual, quanto por mês, previsão)
vêm prontas de app/metas.py: o modelo só repassa os números, e o juiz os
encontra na evidência do turno.

As escritas usam a transação do turno (TransacaoTurno, app/infra/db.py):
só ficam gravadas se o juiz aprovar a resposta. As leituras também usam o
cursor do turno, para enxergar uma meta criada no mesmo turno.

Os parâmetros são poucos e as descrições curtas de propósito: o esquema das
tools vai em toda chamada do especialista, e o modelo reserva (Groq) aceita
7.000 tokens por pedido. Por isso `meta` aceita o nome ou o id, e `prazo`
aceita uma data ou um número de meses.
"""

import re
from datetime import date
from typing import Literal, Optional

from langchain.tools import tool
from langchain_core.runnables import RunnableConfig
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field

from app import metas
from app.infra.db import transacao_do_turno

_DESCRICAO_META = "Nome (ou parte: 'celular') ou id da meta; omita se o usuário não disse."
_DESCRICAO_PRAZO = "Só se dito: data YYYY-MM-DD ou número de meses ('10')."


def _erro(mensagem: str) -> dict:
    return {"status": "error", "message": mensagem}


def _prazo(prazo: Optional[str]) -> Optional[date]:
    """"2027-07-31" -> essa data; "10" ou "10 meses" -> último dia do 10º
    mês, contando o atual. Prazo no passado é recusado."""
    if prazo is None or not str(prazo).strip():
        return None
    texto = str(prazo).strip()
    meses = re.fullmatch(r"(\d{1,3})(?:\s*m[eê]s(?:es)?)?", texto, flags=re.I)
    if meses:
        return metas.prazo_em_meses(int(meses.group(1)))
    dia = date.fromisoformat(texto[:10])
    if dia < metas.hoje():
        raise ValueError(f"o prazo {dia.isoformat()} já passou")
    return dia


def _resolver_meta(cur, meta: Optional[str]) -> dict | str:
    """A meta pelo id, pelo nome ou, se só houver uma ativa e nada foi dito,
    ela mesma. Devolve a linha ou uma mensagem dizendo o que faltou."""
    nome = str(meta).strip() if meta is not None else ""
    if nome.isdigit():
        linha = metas.ler_meta(cur, int(nome))
        return linha or f"Não existe meta com id {nome}. Consulte as metas de novo."
    if nome:
        achadas = metas.procurar(cur, nome)
        if len(achadas) == 1:
            return achadas[0]
        if len(achadas) > 1:
            nomes = "; ".join(f"id {m['id']}: {m['titulo']}" for m in achadas)
            return f"Mais de uma meta ativa combina com '{nome}': {nomes}. Pergunte ao usuário qual."
    ativas = metas.listar(cur)
    if not ativas:
        return "O usuário não tem nenhuma meta ativa. Ofereça criar uma."
    if len(ativas) == 1 and not nome:
        return ativas[0]
    nomes = "; ".join(f"id {m['id']}: {m['titulo']}" for m in ativas)
    if nome:
        return f"Nenhuma meta ativa se chama '{nome}'. Metas ativas: {nomes}. Pergunte ao usuário qual."
    return f"O usuário tem mais de uma meta ativa: {nomes}. Pergunte qual."


# ---------------------------------------------------------------- criar

class CriarMetaArgs(BaseModel):
    titulo: str = Field(..., description="Nome curto: 'Celular novo'.")
    valor_alvo: float = Field(..., description="Quanto juntar, em reais.")
    source_text: str = Field(..., description="Texto original do usuário.")
    prazo: Optional[str] = Field(default=None, description=_DESCRICAO_PRAZO)
    aporte_mensal: Optional[float] = Field(default=None, description="Quanto vai guardar por mês, se dito.")
    valor_inicial: Optional[float] = Field(default=None, description="Quanto já tem guardado, se dito.")


@tool("criar_meta", args_schema=CriarMetaArgs)
def criar_meta(
    titulo: str, valor_alvo: float, source_text: str,
    prazo: Optional[str] = None, aporte_mensal: Optional[float] = None,
    valor_inicial: Optional[float] = None, config: RunnableConfig = None,
) -> dict:
    """Cria uma meta de economia e devolve o plano: falta, por mês para o
    prazo, previsão com o aporte mensal ou, sem os dois, simulações de 3, 6,
    10 e 12 meses."""
    if valor_alvo is None or valor_alvo <= 0:
        return _erro("O valor da meta precisa ser maior que zero.")
    if aporte_mensal is not None and aporte_mensal <= 0:
        aporte_mensal = None
    try:
        dia_limite = _prazo(prazo)
    except ValueError as exc:
        return _erro(f"Prazo inválido: {exc}.")
    try:
        metas.garantir_tabelas()
        with transacao_do_turno(config).escrita(cursor_factory=RealDictCursor) as cur:
            parecidas = metas.procurar(cur, titulo)
            if parecidas:
                return {
                    "status": "ja_existe",
                    "message": "Já existe uma meta ativa com esse nome. Nada foi criado. "
                               "Pergunte se o usuário quer usar essa ou criar outra com nome diferente.",
                    "meta": metas.descrever(parecidas[0]),
                }
            meta_id = metas.criar(cur, titulo, valor_alvo, dia_limite, aporte_mensal, source_text)
            if valor_inicial and valor_inicial > 0:
                metas.aportar(cur, meta_id, valor_inicial, "valor que o usuário já tinha", source_text)
            linha = metas.ler_meta(cur, meta_id)
    except Exception as exc:
        print(f"[metas] criar_meta falhou: {type(exc).__name__}: {exc}")
        return _erro("Não foi possível criar a meta no momento.")
    return {"status": "ok", "meta": metas.descrever(linha)}


# ---------------------------------------------------------------- aporte

class RegistrarAporteArgs(BaseModel):
    valor: float = Field(..., description="Reais; positivo = guardou, negativo = tirou.")
    source_text: str = Field(..., description="Texto original do usuário.")
    meta: Optional[str] = Field(default=None, description=_DESCRICAO_META)


@tool("registrar_aporte", args_schema=RegistrarAporteArgs)
def registrar_aporte(
    valor: float, source_text: str, meta: Optional[str] = None,
    config: RunnableConfig = None,
) -> dict:
    """Registra dinheiro guardado numa meta ou tirado dela e devolve guardado,
    falta e percentual. Não é gasto nem receita."""
    if not valor:
        return _erro("O valor não pode ser zero.")
    try:
        metas.garantir_tabelas()
        with transacao_do_turno(config).escrita(cursor_factory=RealDictCursor) as cur:
            alvo = _resolver_meta(cur, meta)
            if isinstance(alvo, str):
                return _erro(alvo)
            if alvo["status"] != "ativa":
                return _erro(f"A meta '{alvo['titulo']}' está {alvo['status']}. Pergunte se o usuário quer reativá-la.")
            if valor < 0 and abs(valor) > float(alvo["guardado"]):
                return _erro(f"Não dá para tirar R$ {abs(valor):.2f}: a meta '{alvo['titulo']}' tem R$ {float(alvo['guardado']):.2f} guardados.")
            antes = metas.descrever(alvo)
            aporte_id = metas.aportar(cur, alvo["id"], valor, None, source_text)
            linha = metas.ler_meta(cur, alvo["id"])
    except Exception as exc:
        print(f"[metas] registrar_aporte falhou: {type(exc).__name__}: {exc}")
        return _erro("Não foi possível registrar o valor na meta no momento.")
    depois = metas.descrever(linha)
    resposta = {"status": "ok", "aporte_id": aporte_id, "valor": round(valor, 2), "meta": depois}
    if depois["atingida"] and not antes["atingida"]:
        resposta["acabou_de_atingir"] = True
    return resposta


# ---------------------------------------------------------------- consultar

class ConsultarMetasArgs(BaseModel):
    meta: Optional[str] = Field(default=None, description="Nome ou id; omita para todas as ativas.")
    incluir_encerradas: bool = Field(default=False, description="Incluir concluídas e canceladas.")


@tool("consultar_metas", args_schema=ConsultarMetasArgs)
def consultar_metas(
    meta: Optional[str] = None, incluir_encerradas: bool = False,
    config: RunnableConfig = None,
) -> dict:
    """Metas de economia com guardado, falta, percentual, prazo e previsão.
    Com `meta`, traz também os últimos aportes."""
    try:
        metas.garantir_tabelas()
        # Cursor do turno: enxerga uma meta criada ou alterada neste turno.
        with transacao_do_turno(config).escrita(cursor_factory=RealDictCursor) as cur:
            if meta is not None and str(meta).strip():
                alvo = _resolver_meta(cur, meta)
                if isinstance(alvo, str):
                    return _erro(alvo)
                cur.execute(
                    """
                    SELECT valor, feito_em FROM metas_aportes
                    WHERE meta_id = %s ORDER BY feito_em DESC LIMIT 10;
                    """,
                    (alvo["id"],),
                )
                aportes = [
                    {"valor": float(a["valor"]),
                     "em": a["feito_em"].astimezone(metas.FUSO).date().isoformat()}
                    for a in cur.fetchall()
                ]
                return {"status": "ok", "meta": metas.descrever(alvo), "ultimos_aportes": aportes}
            linhas = metas.listar(cur, incluir_encerradas)
    except Exception as exc:
        print(f"[metas] consultar_metas falhou: {type(exc).__name__}: {exc}")
        return _erro("Não foi possível ler as metas no momento.")
    return {"status": "ok", "count": len(linhas), "metas": [metas.descrever(l) for l in linhas]}


# ---------------------------------------------------------------- atualizar

class AtualizarMetaArgs(BaseModel):
    meta: Optional[str] = Field(default=None, description=_DESCRICAO_META)
    valor_alvo: Optional[float] = Field(default=None)
    prazo: Optional[str] = Field(default=None, description="Data YYYY-MM-DD ou número de meses.")
    aporte_mensal: Optional[float] = Field(default=None, description="Quanto vai guardar por mês.")
    status: Optional[Literal["ativa", "concluida", "cancelada"]] = Field(default=None, description="cancelada = desistiu; concluida = comprou.")


@tool("atualizar_meta", args_schema=AtualizarMetaArgs)
def atualizar_meta(
    meta: Optional[str] = None, valor_alvo: Optional[float] = None,
    prazo: Optional[str] = None, aporte_mensal: Optional[float] = None,
    status: Optional[str] = None, config: RunnableConfig = None,
) -> dict:
    """Muda valor, prazo ou aporte mensal de uma meta, ou a encerra.
    Devolve o plano recalculado."""
    campos: dict = {}
    if valor_alvo is not None:
        if valor_alvo <= 0:
            return _erro("O valor da meta precisa ser maior que zero.")
        campos["valor_alvo"] = valor_alvo
    try:
        novo_prazo = _prazo(prazo)
    except ValueError as exc:
        return _erro(f"Prazo inválido: {exc}.")
    if novo_prazo:
        campos["prazo"] = novo_prazo
    if aporte_mensal is not None:
        campos["aporte_mensal"] = aporte_mensal if aporte_mensal > 0 else None
    if status:
        campos["status"] = status
    if not campos:
        return _erro("Nada para mudar: diga o que alterar na meta.")
    try:
        metas.garantir_tabelas()
        with transacao_do_turno(config).escrita(cursor_factory=RealDictCursor) as cur:
            alvo = _resolver_meta(cur, meta)
            if isinstance(alvo, str):
                return _erro(alvo)
            metas.atualizar(cur, alvo["id"], campos)
            linha = metas.ler_meta(cur, alvo["id"])
    except Exception as exc:
        print(f"[metas] atualizar_meta falhou: {type(exc).__name__}: {exc}")
        return _erro("Não foi possível alterar a meta no momento.")
    return {"status": "ok", "alterado": sorted(campos), "meta": metas.descrever(linha)}


TOOLS_METAS = [criar_meta, registrar_aporte, consultar_metas, atualizar_meta]
