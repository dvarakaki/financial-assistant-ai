import contextvars
import json
import queue
import threading

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.ao_vivo import AoVivo
from app.graph import executar_fluxo_assessor
from app.schemas import ChatRequest, ChatResponse

# O APIRouter é um "mini fastApi"; junta endpoints relacionados num arquivo.
# o main.py depois pluca esse conjunto na aplicação

router= APIRouter(tags=["chat"])

@router.post("/chat", response_model=ChatResponse)
def conversar(requisicao: ChatRequest) -> ChatResponse:
    """Uma mensagem do usuário, uma resposta do assessor."""
    ao_vivo = AoVivo()  # sem emitir: só guarda os gráficos do turno
    resposta = executar_fluxo_assessor(
        requisicao.pergunta, requisicao.session_id, requisicao.user_id,
        ao_vivo=ao_vivo,
    )
    return ChatResponse(resposta=resposta, graficos=ao_vivo.graficos)


# Sem evento por este tempo, vai uma linha em branco: sinal de vida para o
# navegador e para proxies que fecham conexão parada (Render, túneis).
_PING_SEGUNDOS = 8
_FIM_DO_STREAM = object()


def _eventos(requisicao: ChatRequest):
    """Roda o fluxo numa thread própria e entrega cada evento como uma linha
    de JSON. O fluxo é síncrono e guarda o turno e o nó em atributos de
    thread (app/observabilidade.py), então ele inteiro roda nessa thread; a
    rota só lê a fila.

    Se o navegador fechar a conexão no meio, o turno termina mesmo assim:
    a mensagem é salva e a escrita no Postgres segue o veredito do juiz, como
    no POST /chat."""
    fila: queue.Queue = queue.Queue()

    def produzir():
        ao_vivo = AoVivo(fila.put)
        try:
            resposta = executar_fluxo_assessor(
                requisicao.pergunta, requisicao.session_id, requisicao.user_id,
                ao_vivo=ao_vivo,
            )
            fila.put({"type": "resposta", "texto": resposta})
            fila.put({"type": "fim", "status": ao_vivo.desfecho})
        except Exception as exc:  # depois do 200, o erro só pode virar evento
            print(f"[chat/stream] o fluxo falhou: {type(exc).__name__}: {exc}")
            fila.put({"type": "erro", "mensagem": "Tive um erro interno ao responder. Tente de novo."})
        finally:
            fila.put(_FIM_DO_STREAM)

    threading.Thread(
        target=contextvars.copy_context().run, args=(produzir,),
        name="chat-stream", daemon=True,
    ).start()

    while True:
        try:
            evento = fila.get(timeout=_PING_SEGUNDOS)
        except queue.Empty:
            yield "\n"
            continue
        if evento is _FIM_DO_STREAM:
            return
        yield json.dumps(evento, ensure_ascii=False) + "\n"


@router.post("/chat/stream")
def conversar_ao_vivo(requisicao: ChatRequest) -> StreamingResponse:
    """A mesma conversa do POST /chat, contada enquanto acontece.

    A resposta é NDJSON (um JSON por linha): os passos do fluxo e das tools,
    o resumo do raciocínio do Gemini e, por último, o texto já conferido pelo
    juiz. Os tipos de evento estão em app/ao_vivo.py."""
    return StreamingResponse(
        _eventos(requisicao),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
