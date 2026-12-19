"""
As rotas do ciclo de vida da sessão.

Antes: nada no projeto encerrava uma sessão — a versão em API só grava
mensagens no Mongo (via salvar_mensagem, chamado de dentro de graph.py) mas
nunca fecha a conversa. Como recuperar_historico() só enxerga sessões COM
resumo, a memória de longo prazo ficava permanentemente vazia.

Agora: o navegador decide. O botão "nova sessão" chama POST /sessions/{id}/encerrar
antes de sortear um novo UUID.

Este arquivo, como o chat.py, é fino de propósito: recebe o pedido, chama
quem sabe fazer o trabalho (app.memory) e devolve o resultado. Toda a lógica
de resumo mora no memory.py.

O histórico de conversas do menu lateral também passa por aqui: listar,
reabrir (ler as mensagens) e apagar uma conversa.
"""

from fastapi import APIRouter, HTTPException, Path, Query, Request

from app.memory import (
    apagar_conversa,
    encerrar_sessao,
    iniciar_sessao,
    listar_conversas,
    mensagens_da_conversa,
)
from app.schemas import ConversaDetalhe, ConversaResumo, SessionResponse

router = APIRouter(prefix="/sessions", tags=["sessions"])

# Toda rota vale para a conta logada (request.state.usuario, ver app/main.py):
# o session_id vem do navegador e sozinho não dá acesso a conversa nenhuma.
_SESSION_ID = Path(..., min_length=1, max_length=100)


def _conta(request: Request) -> str:
    return request.state.usuario["id"]


@router.get("", response_model=list[ConversaResumo])
def listar(
    request: Request,
    limite: int = Query(50, ge=1, le=200),
) -> list[ConversaResumo]:
    """As conversas do usuário, da mais recente (última mensagem) para a mais
    antiga. Só entram conversas com ao menos uma mensagem."""
    return listar_conversas(_conta(request), limite)


@router.get("/{session_id}/mensagens", response_model=ConversaDetalhe)
def mensagens(request: Request, session_id: str = _SESSION_ID) -> ConversaDetalhe:
    """Reabre uma conversa: todas as mensagens, na ordem. Conversa sem
    mensagens (recém-criada) volta com a lista vazia, não com 404 — é o caso
    de toda página do chat aberta numa conversa nova."""
    return ConversaDetalhe(
        session_id=session_id, mensagens=mensagens_da_conversa(session_id, _conta(request))
    )


@router.delete("/{session_id}", status_code=204)
def apagar(request: Request, session_id: str = _SESSION_ID) -> None:
    """Apaga a conversa do histórico e da memória de longo prazo. Não dá para
    desfazer. 404 se não havia conversa; 503 se o Qdrant não respondeu (aí
    nada é apagado)."""
    try:
        apagou = apagar_conversa(session_id, _conta(request))
    except Exception as exc:
        print(f"[sessions] não consegui apagar {session_id}: {type(exc).__name__}: {exc}")
        raise HTTPException(
            status_code=503,
            detail="Não consegui apagar a conversa agora. Nada foi apagado; tente de novo.",
        ) from exc
    if not apagou:
        raise HTTPException(status_code=404, detail="Conversa não encontrada.")


@router.post("/{session_id}/iniciar", response_model=SessionResponse)
def iniciar(request: Request, session_id: str = _SESSION_ID) -> SessionResponse:
    """
    Abre uma sessão explicitamente.

    Opcional na prática — salvar_mensagem() já abre a sessão sozinho na
    primeira mensagem. Existe para o caso de você querer registrar o acesso
    mesmo que o usuário não chegue a perguntar nada.
    """
    iniciar_sessao(session_id, _conta(request))
    return SessionResponse(session_id=session_id, resumo=None)


@router.post("/{session_id}/encerrar", response_model=SessionResponse)
def encerrar(request: Request, session_id: str = _SESSION_ID) -> SessionResponse:
    """
    Encerra a sessão: gera o resumo via LLM e grava no documento.

    É este resumo que a tool `buscar_historico` vai encontrar depois. Sem
    passar por aqui, a conversa fica guardada no Mongo mas invisível para a
    memória de longo prazo — porque recuperar_historico() filtra por resumo
    não-vazio.

    Devolve resumo=None (e não erro) quando não havia nada a encerrar: sessão
    inexistente ou sem nenhuma mensagem. Encerrar duas vezes é inofensivo.

    Atenção ao custo: esta rota faz uma chamada de LLM para gerar o resumo.
    Não a acione a cada mensagem — só ao fim da conversa.
    """
    resumo = encerrar_sessao(session_id, _conta(request))
    return SessionResponse(session_id=session_id, resumo=resumo or None)
