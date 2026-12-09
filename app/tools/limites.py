"""
Tool de limites de gasto para o especialista financeiro.

"Quero gastar no máximo 800 com comida por mês" define o limite; "como estão
meus limites?" consulta; "tira o limite de lazer" (valor 0) remove. Uma tool
só, com três parâmetros, porque o esquema das tools vai em toda chamada do
especialista e o modelo reserva (Groq) aceita 7.000 tokens por pedido.

As contas (gasto do mês, restante, percentual, por dia) vêm prontas de
app/limites.py: o modelo só repassa os números, e o juiz os encontra na
evidência do turno. A escrita usa a transação do turno (só fica se o juiz
aprovar) e a leitura também, para enxergar um limite definido no mesmo turno.
"""

from typing import Optional

from langchain.tools import tool
from langchain_core.runnables import RunnableConfig
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field

from app import limites
from app.infra.db import transacao_do_turno


def _erro(mensagem: str) -> dict:
    return {"status": "error", "message": mensagem}


class LimiteGastoArgs(BaseModel):
    valor_mensal: Optional[float] = Field(default=None, description="Teto por mês em reais; 0 remove; omita para só consultar.")
    categoria: Optional[str] = Field(default=None, description="comida, lazer...; omita para o gasto total (ao consultar: todos).")
    source_text: Optional[str] = Field(default=None, description="Texto original do usuário.")


@tool("limite_gasto", args_schema=LimiteGastoArgs)
def limite_gasto(
    valor_mensal: Optional[float] = None, categoria: Optional[str] = None,
    source_text: Optional[str] = None, config: RunnableConfig = None,
) -> dict:
    """Define, remove ou consulta limites de gasto por mês. Devolve o gasto
    do mês, o restante, o status e quanto dá por dia."""
    if valor_mensal is not None and valor_mensal < 0:
        return _erro("O limite não pode ser negativo.")
    dia = limites.hoje()
    mes = dia.replace(day=1)
    try:
        if valor_mensal is not None:
            limites.garantir_tabela()
        with transacao_do_turno(config).escrita(cursor_factory=RealDictCursor) as cur:
            alvo = limites.resolver_categoria(cur, categoria)
            if isinstance(alvo, str):
                return _erro(alvo)
            categoria_id, nome = alvo

            # ---- consultar
            if valor_mensal is None:
                if not limites.tabela_existe(cur):
                    return {"status": "ok", "limites": [], "message": "Nenhum limite definido. Ofereça criar um."}
                filtro = {categoria_id} if categoria and str(categoria).strip() else None
                situacoes = limites.limites_do_mes(cur, mes, dia, filtro)
                resposta = {"status": "ok", "mes": f"{mes.year:04d}-{mes.month:02d}", "limites": situacoes}
                if not situacoes:
                    resposta["message"] = (f"Não há limite para {limites.rotulo(nome)}. Ofereça criar um."
                                           if filtro else "Nenhum limite definido. Ofereça criar um.")
                return resposta

            # ---- remover
            if valor_mensal == 0:
                anterior = limites.remover(cur, categoria_id)
                if anterior is None:
                    return _erro(f"Não havia limite para {limites.rotulo(nome)}. Nada foi removido.")
                return {"status": "ok", "acao": "removido", "nome": limites.rotulo(nome), "valor_anterior": anterior}

            # ---- definir
            limite_id, anterior = limites.definir(cur, categoria_id, valor_mensal, source_text)
            situacao = limites.limites_do_mes(cur, mes, dia, {categoria_id})
    except Exception as exc:
        print(f"[limites] limite_gasto falhou: {type(exc).__name__}: {exc}")
        return _erro("Não foi possível acessar os limites de gasto no momento.")

    resposta = {
        "status": "ok",
        "acao": "alterado" if anterior is not None else "criado",
        "id": limite_id,
        "limite": situacao[0] if situacao else None,
    }
    if anterior is not None:
        resposta["valor_anterior"] = anterior
    return resposta


def situacao_apos_gasto(cur, category_id: int | None, dia) -> list[dict]:
    """Para add_transaction: os limites tocados por um gasto (o da categoria
    e o total), no mês do gasto. Sem tabela ou sem limite: lista vazia."""
    if not limites.tabela_existe(cur):
        return []
    mes = dia.replace(day=1)
    return limites.limites_do_mes(cur, mes, limites.hoje(), {category_id, None})


TOOLS_LIMITES = [limite_gasto]
