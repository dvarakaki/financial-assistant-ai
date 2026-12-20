import contextvars
import json
import queue
import threading

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from psycopg2 import Error as ErroPostgres

from app import print_chat
from app.ao_vivo import AoVivo
from app.graph import executar_fluxo_assessor
from app.lancamentos import LancamentoInvalido
from app.print_extrato import ErroDeLeitura
from app.schemas import ChatRequest, ChatResponse, ConfirmarPrint

# O APIRouter é um "mini fastApi"; junta endpoints relacionados num arquivo.
# o main.py depois pluca esse conjunto na aplicação

router= APIRouter(tags=["chat"])

def _turno(requisicao: ChatRequest, usuario_id: str, ao_vivo: AoVivo) -> str:
    """Um print segue o caminho próprio dele; texto, o fluxo do assessor."""
    if requisicao.imagem:
        return print_chat.ler_print(
            requisicao.imagem, requisicao.pergunta, requisicao.session_id, usuario_id, ao_vivo
        )
    return executar_fluxo_assessor(
        requisicao.pergunta, requisicao.session_id, usuario_id, ao_vivo=ao_vivo,
    )


@router.post("/chat", response_model=ChatResponse)
def conversar(requisicao: ChatRequest, request: Request) -> ChatResponse:
    """Uma mensagem do usuário, uma resposta do assessor."""
    ao_vivo = AoVivo()  # sem emitir: só guarda os gráficos do turno
    try:
        resposta = _turno(requisicao, request.state.usuario["id"], ao_vivo)
    except ErroDeLeitura as erro:
        raise HTTPException(status_code=503, detail=str(erro))
    return ChatResponse(resposta=resposta, graficos=ao_vivo.graficos, importacao=ao_vivo.importacao)


_ERRO_INTERNO = "Tive um erro interno ao responder. Tente de novo."
_SEM_COTA = (
    "Os modelos de IA gratuitos que o assessor usa atingiram o limite de uso por agora, "
    "então não consegui responder. Se a mensagem era um lançamento, ele não foi gravado. "
    "Tente de novo daqui a pouco."
)


def _sem_cota(exc: BaseException) -> bool:
    """O erro (ou a causa dele) é limite de uso do provedor: 429 do Groq,
    RESOURCE_EXHAUSTED do Gemini."""
    vistos = set()
    while exc is not None and id(exc) not in vistos:
        vistos.add(id(exc))
        if getattr(exc, "status_code", None) == 429 or "RateLimit" in type(exc).__name__:
            return True
        texto = str(exc)
        if "rate_limit_exceeded" in texto or "RESOURCE_EXHAUSTED" in texto:
            return True
        exc = exc.__cause__ or exc.__context__
    return False


# Sem evento por este tempo, vai uma linha em branco: sinal de vida para o
# navegador e para proxies que fecham conexão parada (Render, túneis).
_PING_SEGUNDOS = 8
_FIM_DO_STREAM = object()


def _eventos(requisicao: ChatRequest, usuario_id: str):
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
            resposta = _turno(requisicao, usuario_id, ao_vivo)
            fila.put({"type": "resposta", "texto": resposta})
            fila.put({"type": "fim", "status": ao_vivo.desfecho})
        except Exception as exc:  # depois do 200, o erro só pode virar evento
            print(f"[chat/stream] o fluxo falhou: {type(exc).__name__}: {exc}")
            mensagem = str(exc) if isinstance(exc, ErroDeLeitura) else _ERRO_INTERNO
            fila.put({"type": "erro", "mensagem": _SEM_COTA if _sem_cota(exc) else mensagem})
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
def conversar_ao_vivo(requisicao: ChatRequest, request: Request) -> StreamingResponse:
    """A mesma conversa do POST /chat, contada enquanto acontece.

    A resposta é NDJSON (um JSON por linha): os passos do fluxo e das tools,
    o resumo do raciocínio do Gemini e, por último, o texto já conferido pelo
    juiz. Os tipos de evento estão em app/ao_vivo.py."""
    return StreamingResponse(
        _eventos(requisicao, request.state.usuario["id"]),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/chat/print/confirmar", status_code=201)
def confirmar_print(pedido: ConfirmarPrint, request: Request) -> dict:
    """Lança as transações de um print, como a pessoa as deixou no cartão."""
    try:
        return print_chat.confirmar(
            pedido.session_id, request.state.usuario["id"], pedido.importacao_id,
            [item.model_dump() for item in pedido.lancamentos],
        )
    except print_chat.JaImportado:
        raise HTTPException(status_code=409, detail="Este print já foi lançado.")
    except LancamentoInvalido as erro:
        raise HTTPException(status_code=422, detail=str(erro))
    except (ErroPostgres, RuntimeError) as erro:
        print(f"[chat/print] não gravou: {type(erro).__name__}: {erro}")
        raise HTTPException(status_code=503, detail="Não consegui gravar agora, nada foi lançado. Tente de novo em instantes.")
