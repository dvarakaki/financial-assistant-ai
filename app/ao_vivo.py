"""
Passos e raciocínio do assessor, contados enquanto acontecem (POST /chat/stream).

O fluxo de app/graph.py recebe um AoVivo e marca cada passo com ele:
verificar a mensagem, entender o pedido, consultar os dados, organizar e
conferir a resposta. Cada tool que um agente chama vira um passo filho, e o
resumo do raciocínio do Gemini chega em pedaços enquanto o modelo pensa.

O texto da resposta NÃO passa por aqui: a rota só o manda depois do juiz,
então ninguém lê uma frase que o juiz trocaria. O raciocínio sai antes e não
é conferido; a tela avisa isso.

Sem `emitir` (POST /chat, WhatsApp), tudo aqui vira no-op e os agentes rodam
com .invoke, como sempre rodaram.

Eventos, um dict por linha de NDJSON:
    etapa       id, status (inicio|fim), texto[, pai][, falhou]
    pensamento  delta[, pai]
    rota        rota (financeiro|agenda|faq|direta)
    grafico     grafico (formato em app/graficos.py; só depois do juiz aprovar)
    importacao  importacao {id, estado, itens} (print lido; app/print_chat.py)
    resposta    texto                          (pela rota, depois do juiz)
    fim         status (aprovado|segura|bloqueado)
    erro        mensagem
"""
from __future__ import annotations

import re
import threading
from contextlib import contextmanager
from typing import Any, Callable, Iterator

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessageChunk

Emitir = Callable[[dict], None]

# Passo do fluxo -> (texto enquanto roda, texto ao terminar).
PASSOS: dict[str, tuple[str, str]] = {
    "verificacao":  ("Verificando a mensagem…", "Mensagem verificada"),
    "print":        ("Lendo o print do extrato…", "Print lido"),
    "repetidos":    ("Procurando lançamentos repetidos…", "Repetidos conferidos"),
    "roteador":     ("Entendendo o pedido…", "Pedido entendido"),
    "financeiro":   ("Consultando suas finanças…", "Finanças consultadas"),
    "agenda":       ("Consultando sua agenda…", "Agenda consultada"),
    "faq":          ("Lendo as regras do assessor…", "Regras consultadas"),
    "orquestrador": ("Organizando a resposta…", "Resposta organizada"),
    "revisao":      ("Revisando o texto da resposta…", "Texto revisado"),
    "juiz":         ("Conferindo a resposta com os dados…", "Resposta conferida com os dados"),
}

# Tool -> (texto enquanto roda, texto ao terminar). As de escrita dizem
# "preparando": o Postgres só confirma depois do juiz (TransacaoTurno).
PASSOS_DAS_TOOLS: dict[str, tuple[str, str]] = {
    "query_transactions":          ("Buscando seus lançamentos…", "Lançamentos consultados"),
    "list_transactions":           ("Listando seus lançamentos…", "Lançamentos listados"),
    "summarize_transactions":      ("Agrupando seus lançamentos…", "Lançamentos agrupados"),
    "total_balance":               ("Calculando o saldo…", "Saldo calculado"),
    "daily_balance":               ("Calculando o saldo do dia…", "Saldo do dia calculado"),
    "add_transaction":             ("Preparando o lançamento…", "Lançamento preparado"),
    "update_transaction":          ("Preparando a alteração…", "Alteração preparada"),
    "remove_transaction":          ("Preparando a remoção…", "Remoção preparada"),
    "limpar_lancamentos":          ("Conferindo os lançamentos para limpar…", "Limpeza conferida"),
    "add_event":                   ("Preparando o compromisso…", "Compromisso preparado"),
    "query_events":                ("Buscando seus compromissos…", "Compromissos consultados"),
    "alterar_evento":              ("Preparando a mudança na agenda…", "Mudança na agenda preparada"),
    "consultar_quadro":            ("Lendo seu quadro do dia…", "Quadro do dia lido"),
    "bater_ponto":                 ("Preparando o ponto…", "Ponto preparado"),
    "adicionar_cartao":            ("Preparando o cartão…", "Cartão preparado"),
    "mover_cartao":                ("Preparando a mudança no quadro…", "Mudança no quadro preparada"),
    "criar_meta":                  ("Preparando a meta…", "Meta preparada"),
    "registrar_aporte":            ("Preparando o valor da meta…", "Valor da meta preparado"),
    "consultar_metas":             ("Lendo suas metas…", "Metas consultadas"),
    "atualizar_meta":              ("Preparando a mudança na meta…", "Mudança na meta preparada"),
    "limite_gasto":                ("Conferindo seus limites de gasto…", "Limites de gasto conferidos"),
    "buscar_historico":            ("Lembrando conversas anteriores…", "Conversas anteriores consultadas"),
    "consultar_perfil_financeiro": ("Lendo seu perfil financeiro…", "Perfil financeiro lido"),
    "buscar_restricoes_perfil":    ("Conferindo suas restrições…", "Restrições conferidas"),
    "faq_retriever":               ("Procurando nas regras do assessor…", "Regras encontradas"),
}
PASSO_GENERICO = ("Consultando dados…", "Dados consultados")

# Tipos de bloco que trazem raciocínio: "thinking" é o do Gemini;
# "reasoning" é o bloco padrão do LangChain, para outro provedor que o use.
_BLOCOS_DE_PENSAMENTO = {"thinking": "thinking", "reasoning": "reasoning"}


def _texto_de_falha(texto_de_inicio: str) -> str:
    """ "Buscando seus lançamentos…" -> "Buscando seus lançamentos: não concluído".
    O passo que falhou continua dizendo o que era."""
    return f"{texto_de_inicio.rstrip('…').rstrip()}: não concluído"


def _mascarar_pii(texto: str) -> str:
    """Os mesmos padrões que o guardrail de saída tira da resposta (CPF,
    cartão etc.). Vale por pedaço: o Gemini manda o resumo em frases
    inteiras, então um dado raramente fica partido entre dois pedaços."""
    from app.guardrail import PII

    for tipo, padrao in PII:
        texto = re.sub(padrao, f"[{tipo} OMITIDO]", texto)
    return texto


def pensamento_do_pedaco(mensagem: Any) -> str:
    """O raciocínio que veio num pedaço do stream; texto e tool_calls ficam de fora."""
    if not isinstance(mensagem, AIMessageChunk) or not isinstance(mensagem.content, list):
        return ""
    return "".join(
        str(bloco.get(_BLOCOS_DE_PENSAMENTO[bloco["type"]]) or "")
        for bloco in mensagem.content
        if isinstance(bloco, dict) and bloco.get("type") in _BLOCOS_DE_PENSAMENTO
    )


class _ObservadorDeTools(BaseCallbackHandler):
    """Cada tool chamada vira um passo filho do passo do fluxo em andamento.

    O ToolNode do LangGraph pode rodar tools em outras threads; por isso o
    registro dos nomes tem trava, e `emitir` precisa ser thread-safe
    (queue.Queue.put é)."""

    raise_error = False

    def __init__(self, ao_vivo: "AoVivo"):
        self._ao_vivo = ao_vivo
        self._nomes: dict[str, str] = {}
        self._trava = threading.Lock()

    def on_tool_start(self, serialized: dict | None, input_str: str, *, run_id, **kwargs: Any) -> None:
        nome = (serialized or {}).get("name") or kwargs.get("name") or ""
        with self._trava:
            self._nomes[str(run_id)] = nome
        texto = PASSOS_DAS_TOOLS.get(nome, PASSO_GENERICO)[0]
        self._ao_vivo.avisar(self._ao_vivo.evento_de_etapa(str(run_id), "inicio", texto, filho=True))

    def on_tool_end(self, output: Any, *, run_id, **kwargs: Any) -> None:
        with self._trava:
            nome = self._nomes.pop(str(run_id), "")
        texto = PASSOS_DAS_TOOLS.get(nome, PASSO_GENERICO)[1]
        self._ao_vivo.avisar(self._ao_vivo.evento_de_etapa(str(run_id), "fim", texto, filho=True))

    def on_tool_error(self, error: BaseException, *, run_id, **kwargs: Any) -> None:
        with self._trava:
            nome = self._nomes.pop(str(run_id), "")
        texto = _texto_de_falha(PASSOS_DAS_TOOLS.get(nome, PASSO_GENERICO)[0])
        self._ao_vivo.avisar(
            self._ao_vivo.evento_de_etapa(str(run_id), "fim", texto, filho=True, falhou=True)
        )


class AoVivo:
    """O que o fluxo de um turno conta para a tela. Sem `emitir`, não conta nada."""

    def __init__(self, emitir: Emitir | None = None):
        self._emitir = emitir
        self._passo_atual: str | None = None
        self._observador = _ObservadorDeTools(self) if emitir else None
        # Como o turno terminou, para a rota mandar no evento "fim".
        self.desfecho = "aprovado"
        # Gráficos aprovados no turno. Ficam guardados mesmo sem `emitir`:
        # o POST /chat os devolve junto da resposta.
        self.graficos: list[dict] = []
        # O que foi lido de um print, à espera da confirmação (app/print_chat.py).
        self.importacao: dict | None = None

    @property
    def ligado(self) -> bool:
        return self._emitir is not None

    def avisar(self, evento: dict) -> None:
        if self._emitir is None:
            return
        try:
            self._emitir(evento)
        except Exception as exc:  # contar o progresso nunca pode derrubar o turno
            print(f"[ao_vivo] evento perdido: {type(exc).__name__}: {exc}")

    def mostrar_grafico(self, grafico: dict) -> None:
        self.graficos.append(grafico)
        self.avisar({"type": "grafico", "grafico": grafico})

    def evento_de_etapa(self, id_: str, status: str, texto: str, *, filho: bool = False, falhou: bool = False) -> dict:
        evento = {"type": "etapa", "id": id_, "status": status, "texto": texto}
        if filho and self._passo_atual:
            evento["pai"] = self._passo_atual
        if falhou:
            evento["falhou"] = True
        return evento

    @contextmanager
    def etapa(self, nome: str) -> Iterator[dict]:
        """Um passo do fluxo. Quem roda o passo pode trocar o texto final:
        `with ao_vivo.etapa("juiz") as passo: ... passo["fim"] = "..."`."""
        inicio, fim = PASSOS[nome]
        passo = {"fim": fim}
        anterior = self._passo_atual
        self._passo_atual = nome
        self.avisar(self.evento_de_etapa(nome, "inicio", inicio))
        try:
            yield passo
        except BaseException:
            self.avisar(self.evento_de_etapa(nome, "fim", _texto_de_falha(inicio), falhou=True))
            raise
        else:
            self.avisar(self.evento_de_etapa(nome, "fim", passo["fim"]))
        finally:
            self._passo_atual = anterior

    def rodar(self, agente: Any, entrada: dict, config: dict | None = None) -> dict:
        """agente.invoke(...). Ao vivo, o mesmo agente roda pelo stream do
        LangGraph, que entrega o raciocínio do modelo em pedaços enquanto ele
        trabalha; o estado final é o mesmo que o invoke devolveria."""
        if not self.ligado:
            return agente.invoke(entrada, config=config) if config is not None else agente.invoke(entrada)

        from app.observabilidade import marcas_da_thread

        config = dict(config or {})
        config["callbacks"] = [*(config.get("callbacks") or []), self._observador]
        # No stream o modelo roda noutra thread: nó e turno do monitor vão junto.
        config["metadata"] = {**(config.get("metadata") or {}), **marcas_da_thread()}
        final: dict | None = None
        for modo, parte in agente.stream(entrada, config=config, stream_mode=["messages", "values"]):
            if modo == "values":
                final = parte
            elif modo == "messages" and isinstance(parte, tuple) and parte:
                delta = pensamento_do_pedaco(parte[0])
                if delta:
                    evento = {"type": "pensamento", "delta": _mascarar_pii(delta)}
                    if self._passo_atual:
                        evento["pai"] = self._passo_atual
                    self.avisar(evento)
        if final is None:
            raise RuntimeError("O agente terminou sem devolver estado.")
        return final
