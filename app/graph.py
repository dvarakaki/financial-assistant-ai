"""Fluxo da conversa usado pela rota POST /chat."""
import re
from langchain.agents import create_agent
from langchain.agents.middleware import ModelRequest, dynamic_prompt
from langchain_core.messages import BaseMessage
from app.ao_vivo import AoVivo
from app.escritas import (
    AVISO_SEM_ESCRITA,
    RESPOSTA_SEM_ESCRITA,
    afirma_escrita,
    afirmacao_sem_escrita,
    eh_leitura,
    escritas_confirmadas,
    registros_do_turno,
    rota_forcada,
)
from app.graficos import grafico_do_turno
from app.guardrail import anonimizar_entrada, guardrail_entrada, guardrail_saida
from app.infra.db import TransacaoTurno, como_usuario
from app.juiz import FRASE_SEGURA, julgar
from app.llms import llm_especialista, llm_rapido
# Só salvar_mensagem entra aqui. iniciar_sessao() é chamada por ela mesma, e
# encerrar_sessao() mudou de camada: virou POST /sessions/{id}/encerrar, em
# app/routes/sessions.py. Este módulo cuida de UM turno; abrir e fechar a
# conversa é evento de outra natureza, disparado pelo usuário — não por uma
# pergunta.
from app.memory import mensagens_recentes, salvar_mensagem
from app.observabilidade import abrir_turno, fechar_turno, no_atual
from app.prompts import (
    AGENDA_PROMPT_COMPLETO,
    FAQ_PROMPT,
    FINANCEIRO_PROMPT_COMPLETO,
    ORQUESTRADOR_PROMPT_COMPLETO,
    ROUTER_PROMPT_COMPLETO,
    com_contexto_temporal,
)
from app.tools.agenda import TOOLS_AGENDA
from app.tools.faq import faq_retriever
from app.tools.financeiro import TOOLS
from app.tools.memoria import TOOLS_MEMORIA
from app.tools.metas import TOOLS_METAS
from app.tools.limites import TOOLS_LIMITES
from app.tools.perfil import TOOLS_PERFIL
from app.tools.quadro import TOOLS_QUADRO


# create_agent executa o ciclo: modelo -> chamada de tool -> resposta final.
#
# TOOLS_MEMORIA (buscar_historico) vai para o roteador e para os especialistas
# que respondem em linguagem natural derivada de dados — financeiro e agenda —
# porque os dois usam a memória para coisas diferentes:
#
#   roteador     -> perguntas que SÓ dependem do passado ("o que eu te falei
#                   sobre a viagem?"). Sem a tool aqui, a pergunta cairia em
#                   fora_escopo, porque não existe especialista para isso.
#   especialista -> perguntas em que o passado é insumo da RESPOSTA
#                   ("lembrando da viagem, quanto preciso separar?").
#
# O roteador e o especialista de agenda passaram a ser create_agent (antes
# eram chamadas diretas de LLM) só para poderem chamar essa tool — o roteiro
# original desta etapa assumia um grafo LangGraph com nós próprios; este
# projeto não tem essa camada, então a conversão para agente é o jeito mínimo
# de dar tool-calling a eles sem reescrever a arquitetura.
#
# O FAQ fica de fora de propósito: ele responde sobre as regras do
# Assessor.AI a partir do PDF, não sobre o que este usuário conversou.
def _prompt_com_data(prompt: str, calendario: bool = True):
    """Middleware que entrega o prompt com a data e a hora DESTA chamada.

    O agente é criado uma vez, na subida do servidor; o contexto temporal
    não pode ser, senão "hoje" e "dia 16" ficam presos ao dia do deploy.
    O prompt guarda um marcador (prompts.MARCADOR_TEMPO), trocado aqui a
    cada chamada de modelo."""
    @dynamic_prompt
    def prompt_do_agente(request: ModelRequest) -> str:
        return com_contexto_temporal(prompt, calendario=calendario)
    return prompt_do_agente


router_agent = create_agent(
    model=llm_rapido,
    tools=TOOLS_MEMORIA,
    middleware=[_prompt_com_data(ROUTER_PROMPT_COMPLETO, calendario=False)],
)
financeiro_agent = create_agent(
    model=llm_especialista,
    tools=TOOLS + TOOLS_METAS + TOOLS_LIMITES + TOOLS_MEMORIA + TOOLS_PERFIL,
    middleware=[_prompt_com_data(FINANCEIRO_PROMPT_COMPLETO)],
)
agenda_agent = create_agent(
    model=llm_especialista,
    tools=TOOLS_AGENDA + TOOLS_QUADRO + TOOLS_MEMORIA,
    middleware=[_prompt_com_data(AGENDA_PROMPT_COMPLETO)],
)
faq_agent = create_agent(
    model=llm_rapido,
    tools=[faq_retriever],
    system_prompt=FAQ_PROMPT,
)


def _texto(resposta) -> str:
    # O Gemini 3 devolve o content em blocos (texto com assinatura e, com
    # include_thoughts, o resumo do raciocínio). .text junta só os de texto;
    # str(content) mandaria a lista crua, raciocínio incluído, adiante.
    texto = str(resposta.text) if isinstance(resposta, BaseMessage) else str(resposta)
    # Proteção adicional para não expor raciocínio caso um provedor o envie em texto.
    return re.sub(r"<think>.*?</think>\s*", "", texto, flags=re.DOTALL).strip()


def _mensagens(historico: list[dict], pergunta: str) -> list[dict]:
    """O que cada agente recebe: as últimas trocas desta conversa e a pergunta.
    Só role e content: a "rota" que o histórico traz não é campo de mensagem."""
    anteriores = [{"role": m["role"], "content": m["content"]} for m in historico]
    return [*anteriores, {"role": "user", "content": pergunta}]


def _ultima_resposta(historico: list[dict]) -> tuple[str | None, str]:
    """Rota e texto da última resposta do assessor nesta conversa."""
    for mensagem in reversed(historico):
        if mensagem["role"] == "assistant":
            return mensagem.get("rota"), mensagem["content"]
    return None, ""


def _pergunta_para_o_juiz(historico: list[dict], pergunta: str) -> str:
    """Para o juiz, o que o usuário disse antes nesta conversa também conta
    como fala dele. Sem isso, "alimentação" (resposta a "qual categoria?")
    viraria um lançamento sem apoio. Falas anteriores do assessor não entram:
    elas não são evidência."""
    anteriores = [m["content"] for m in historico if m["role"] == "user"]
    if not anteriores:
        return pergunta
    linhas = "\n".join(f"- {texto}" for texto in anteriores)
    return (
        "Mensagens anteriores do usuário nesta conversa:\n"
        f"{linhas}\n\n"
        f"Mensagem atual: {pergunta}"
    )


def _identificar_rota(
    pergunta: str, config: dict, historico: list[dict], ao_vivo: AoVivo
) -> tuple[str, str, list]:
    with no_atual("roteador"), ao_vivo.etapa("roteador"):
        resultado = ao_vivo.rodar(
            router_agent, {"messages": _mensagens(historico, pergunta)}, config
        )
    mensagens = resultado["messages"]
    resposta = _texto(mensagens[-1])
    for linha in resposta.splitlines():
        if linha.strip().startswith("ROUTE="):
            rota = linha.split("=", 1)[1].strip().lower()
            if rota in {"financeiro", "agenda", "faq"}:
                return rota, "", mensagens
    return "direta", resposta, mensagens


_ESPECIALISTAS = {"financeiro": financeiro_agent, "agenda": agenda_agent}


def _rodar_especialista(
    rota: str, pergunta: str, config: dict, historico: list[dict], ao_vivo: AoVivo
) -> tuple[str, list]:
    """Roda o especialista. Se ele disser que gravou sem que nenhuma tool de
    escrita tenha gravado (app/escritas.py), ele recebe um aviso e roda de
    novo, uma vez, com o que já fez neste turno à vista."""
    agente = _ESPECIALISTAS[rota]
    with no_atual(rota), ao_vivo.etapa(rota):
        resultado = ao_vivo.rodar(
            agente, {"messages": _mensagens(historico, pergunta)}, config
        )
        mensagens = resultado["messages"]
        resposta = _texto(mensagens[-1])
        if afirmacao_sem_escrita(resposta, mensagens):
            print(f"[escritas] {rota}: disse que gravou sem tool de escrita; pedindo de novo")
            resultado = ao_vivo.rodar(
                agente,
                {"messages": [*mensagens, {"role": "user", "content": AVISO_SEM_ESCRITA}]},
                config,
            )
            mensagens = resultado["messages"]
            resposta = _texto(mensagens[-1])
    return resposta, mensagens


def _responder(
    rota: str, pergunta: str, config: dict, historico: list[dict], ao_vivo: AoVivo
) -> tuple[str, list]:
    if rota == "faq":
        with no_atual("faq"), ao_vivo.etapa("faq"):
            resultado = ao_vivo.rodar(
                faq_agent, {"messages": _mensagens(historico, pergunta)}
            )
        return _texto(resultado["messages"][-1]), resultado["messages"]

    resposta, mensagens = _rodar_especialista(rota, pergunta, config, historico, ao_vivo)
    # Mesmo depois do aviso, nada gravado: o usuário fica sabendo, em vez de
    # ler um "registrei" que não aconteceu.
    if afirmacao_sem_escrita(resposta, mensagens):
        print(f"[escritas] {rota}: de novo sem tool de escrita; respondendo que nada foi gravado")
        return RESPOSTA_SEM_ESCRITA, mensagens

    do_especialista = resposta
    with no_atual("orquestrador"), ao_vivo.etapa("orquestrador"):
        resposta = _texto(llm_rapido.invoke(
            f"{com_contexto_temporal(ORQUESTRADOR_PROMPT_COMPLETO, calendario=False)}\n\nResposta do especialista:\n{resposta}"
        ))
    # O orquestrador só reescreve; ele não pode transformar "quer que eu
    # lance?" em "lancei".
    if (
        not escritas_confirmadas(mensagens)
        and not eh_leitura(do_especialista)
        and afirma_escrita(resposta)
    ):
        print(f"[escritas] o orquestrador afirmou uma gravação que o {rota} não fez")
        return RESPOSTA_SEM_ESCRITA, mensagens
    return resposta, mensagens


def executar_fluxo_assessor(
    pergunta_usuario: str,
    session_id: str,
    user_id: str,
    ao_vivo: AoVivo | None = None,
) -> str:
    """Um turno do assessor em nome da conta `user_id`: tudo o que ele lê e
    grava (Postgres, Mongo, Qdrant) fica preso a essa conta."""
    if not user_id:
        raise ValueError("executar_fluxo_assessor precisa da conta (user_id).")
    with como_usuario(user_id):
        return _executar_turno(pergunta_usuario, session_id, user_id, ao_vivo)


def _executar_turno(
    pergunta_usuario: str,
    session_id: str,
    user_id: str,
    ao_vivo: AoVivo | None,
) -> str:
    # ao_vivo: o POST /chat/stream passa um AoVivo que conta cada passo para a
    # tela (app/ao_vivo.py). O POST /chat e o WhatsApp não passam nada.
    ao_vivo = ao_vivo or AoVivo()
    # O registro abre antes de qualquer chamada de modelo e fecha no finally,
    # inclusive quando algo levanta exceção no meio do fluxo. A rota /monitor
    # só lê o que ficou anotado aqui.
    turno_id = abrir_turno()
    status = "erro"
    rota = ""
    # Toda escrita no Postgres deste turno (add_transaction, update_transaction,
    # add_event e as do quadro do dia) fica nesta transação, sem commit, até o veredito do juiz.
    # As tools a recebem pelo RunnableConfig, como o user_id.
    transacao = TransacaoTurno(user_id)
    try:
        with ao_vivo.etapa("verificacao") as passo:
            pergunta_usuario_anonimizado, mapa_pii = anonimizar_entrada(pergunta_usuario)
            verificacao = guardrail_entrada(pergunta_usuario_anonimizado)
            if verificacao["bloqueado"]:
                passo["fim"] = "Mensagem barrada pela verificação"
        if verificacao["bloqueado"]:
            resposta = verificacao["mensagem"]
            status = "bloqueado"
            ao_vivo.desfecho = "bloqueado"
            salvar_mensagem(session_id, "human",     pergunta_usuario_anonimizado, user_id=user_id)
            salvar_mensagem(session_id, "assistant", resposta, user_id=user_id)
            return resposta

        config = {"configurable": {
            "thread_id": session_id, "user_id": user_id, "transacao": transacao,
        }}
        # Memória de curto prazo: as últimas trocas desta conversa vão junto
        # da pergunta para o roteador e o especialista. É o que dá sentido a
        # "confirmo" ou "alimentação" respondendo a uma pergunta do assessor
        # (o prompt do roteador já conta com esse histórico). Se a leitura
        # falhar, o turno segue sem ele.
        try:
            historico = mensagens_recentes(session_id, user_id)
        except Exception as exc:
            print(f"[memoria] historico da sessao indisponivel: {type(exc).__name__}: {exc}")
            historico = []

        rota, resposta_direta, msgs_roteador = _identificar_rota(
            pergunta_usuario, config, historico, ao_vivo
        )
        # O roteador não tem tools de escrita nem lê o banco. Se ele mesmo
        # respondeu um pedido de finanças ou agenda ("Já registrei..."), a
        # resposta dele é descartada e o especialista assume (app/escritas.py).
        if rota == "direta":
            desvio = rota_forcada(pergunta_usuario, resposta_direta, *_ultima_resposta(historico))
            if desvio:
                print(f"[escritas] o roteador respondeu sozinho; encaminhando para {desvio}")
                rota = desvio
        ao_vivo.avisar({"type": "rota", "rota": rota})
        if rota == "direta":
            resposta, msgs_especialista = resposta_direta, []
        else:
            resposta, msgs_especialista = _responder(
                rota, pergunta_usuario, config, historico, ao_vivo
            )

        with ao_vivo.etapa("revisao"):
            resposta = guardrail_saida(resposta, mapa_pii)["conteudo"]

        # O juiz fala por último, inclusive no FAQ: a evidência é o que as
        # tools devolveram neste turno (roteador + especialista).
        with no_atual("juiz"), ao_vivo.etapa("juiz") as passo:
            resposta = julgar(
                _pergunta_para_o_juiz(historico, pergunta_usuario),
                resposta,
                [*msgs_roteador, *msgs_especialista],
            )
            if resposta == FRASE_SEGURA:
                passo["fim"] = "Os dados não confirmaram a resposta"
                ao_vivo.desfecho = "segura"

        # A fronteira da etapa 8: a escrita só permanece se o juiz aprovou.
        # julgar() devolve a resposta original ou FRASE_SEGURA — esta cobre
        # recusa, juiz sem chave, erro HTTP e timeout. Resposta vazia não foi
        # julgada, então também não confirma. Sem confirmar, o finally fecha
        # a conexão e o Postgres descarta o que as tools gravaram.
        registros = []
        if resposta.strip() and resposta != FRASE_SEGURA:
            transacao.confirmar()
            # Os lançamentos gravados vão junto da resposta para o histórico:
            # no próximo turno, "corrige essa" já sabe o id (app/escritas.py).
            registros = registros_do_turno(msgs_especialista)
            # O gráfico sai do resultado das tools (app/graficos.py) e só
            # aparece junto de uma resposta aprovada. Falhar aqui não pode
            # custar o turno: a resposta já está pronta.
            try:
                grafico = grafico_do_turno(msgs_especialista)
            except Exception as exc:
                print(f"[graficos] falhou: {type(exc).__name__}: {exc}")
                grafico = None
            if grafico:
                ao_vivo.mostrar_grafico(grafico)

        # A rota e os gráficos vão junto da resposta para o histórico da tela
        # reabrir a conversa como ela foi vista (app/memory.py).
        salvar_mensagem(session_id, "human",     pergunta_usuario_anonimizado, user_id=user_id)
        salvar_mensagem(
            session_id, "assistant", resposta, user_id=user_id,
            rota=rota or None, graficos=ao_vivo.graficos, registros=registros or None,
        )

        status = "ok"
        return resposta
    finally:
        transacao.fechar()
        fechar_turno(turno_id, session_id=session_id, rota=rota, status=status)