"""
Tool de memória de longo prazo — consulta conversas ANTERIORES do usuário.
"""

from langchain_core.tools import tool
from langchain_core.runnables import RunnableConfig

from app.memory import recuperar_historico


@tool
def buscar_historico(busca: str, config: RunnableConfig) -> str:
    """Resumos de conversas ANTERIORES do usuário (já encerradas): planos,
    decisões e preferências ditos antes. Não serve para dados do banco
    (gastos, saldos, eventos), que têm tools próprias.

    Args:
        busca: assunto a procurar nos resumos.
    """
    configuravel = (config or {}).get("configurable", {})
    user_id      = configuravel.get("user_id")   # a conta do turno, nunca o session_id

    if not user_id:
        return "Não foi possível identificar o usuário para buscar o histórico."

    historico = recuperar_historico(user_id, busca=busca, limite=3)

    if not historico:
        return "Nenhuma conversa anterior relevante encontrada."

    linhas = []
    for h in historico:
        data = h["iniciada_em"]
        if hasattr(data, "strftime"):
            data_fmt = data.strftime("%d/%m/%Y")
        else:
            data_fmt = str(data)[:10]
        linhas.append(f"[{data_fmt}] {h['resumo']}")
    return "\n\n".join(linhas)


TOOLS_MEMORIA = [buscar_historico]