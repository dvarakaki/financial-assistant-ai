"""
O WhatsApp como mais uma porta de entrada do Assessor.

    WhatsApp -> Meta (Cloud API) -> POST /webhook/whatsapp -> executar_fluxo_assessor
                                                         -> resposta pela Graph API

Nada de agente muda: esta rota só traduz o formato da Meta para o mesmo fluxo
que o POST /chat usa, e devolve a resposta pela API da Meta.

Cuidados que o navegador não exigia:
  - Assinatura: todo POST da Meta vem assinado (X-Hub-Signature-256) com o
    App Secret. Sem assinatura válida, a mensagem é descartada.
  - Pressa: a Meta espera 200 em poucos segundos, e o fluxo (vários LLMs +
    juiz) demora mais. A rota responde na hora e processa em segundo plano.
  - Repetição: se o 200 atrasa, a Meta reenvia a mesma mensagem. O id dela
    fica gravado no Mongo e uma segunda entrega é ignorada — senão um gasto
    seria registrado duas vezes.
  - Quem fala: só os números de WHATSAPP_NUMEROS_PERMITIDOS, e o que eles
    dizem vale para a conta do dono do servidor (app/contas.py): os mesmos
    lançamentos, a mesma agenda e o mesmo histórico do chat web dele.
  - Sessão: no WhatsApp não existe botão "nova conversa". A conversa é
    encerrada depois de WHATSAPP_SESSAO_MINUTOS parada — é isso que gera o
    resumo que a memória de longo prazo procura.
"""
import hashlib
import hmac
import threading
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response
from pymongo.errors import DuplicateKeyError

from app.config import (
    WHATSAPP_APP_SECRET,
    WHATSAPP_GRAPH_VERSION,
    WHATSAPP_NUMEROS_PERMITIDOS,
    WHATSAPP_PHONE_NUMBER_ID,
    WHATSAPP_SESSAO_MINUTOS,
    WHATSAPP_TOKEN,
    WHATSAPP_VERIFY_TOKEN,
)
from app.contas import dono_id
from app.graph import executar_fluxo_assessor
from app.memory import db, encerrar_sessao

router = APIRouter(prefix="/webhook/whatsapp", tags=["whatsapp"])

col_conversas = db["whatsapp_conversas"]   # telefone -> session_id atual
col_recebidas = db["whatsapp_mensagens"]   # ids já processados (deduplicação)
# A Meta só reenvia por alguns dias; depois disso o id pode sair do banco.
col_recebidas.create_index("recebida_em", expireAfterSeconds=7 * 24 * 3600)

LIMITE_TEXTO = 4096  # máximo de caracteres de uma mensagem de texto no WhatsApp
MSG_SO_TEXTO = "Por enquanto eu só entendo mensagens de texto. 🙂"
MSG_ERRO = "Tive um problema para responder agora. Pode tentar de novo em instantes?"

# Um lock por telefone: duas mensagens seguidas da mesma pessoa são
# processadas em ordem, sem disputar a mesma sessão.
_locks: dict[str, threading.Lock] = {}
_locks_guarda = threading.Lock()


def _lock_do(telefone: str) -> threading.Lock:
    with _locks_guarda:
        return _locks.setdefault(telefone, threading.Lock())


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _configurado() -> bool:
    return all([WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_APP_SECRET, WHATSAPP_VERIFY_TOKEN])


def _variantes(numero: str) -> set[str]:
    """Celular brasileiro chega da Meta às vezes sem o nono dígito
    (5511 9xxxx-xxxx vira 5511 xxxx-xxxx). As duas formas valem."""
    digitos = "".join(c for c in numero if c.isdigit())
    formas = {digitos}
    if digitos.startswith("55"):
        if len(digitos) == 13 and digitos[4] == "9":
            formas.add(digitos[:4] + digitos[5:])
        elif len(digitos) == 12:
            formas.add(digitos[:4] + "9" + digitos[4:])
    return formas


def chave_do_telefone(numero: str) -> str:
    """Uma forma só por pessoa (com o nono dígito), para sessão e user_id não
    se dividirem conforme o formato em que a Meta mandou o número."""
    return max(_variantes(numero), key=len)


def numero_permitido(numero: str) -> bool:
    permitidos = set().union(*(_variantes(n) for n in WHATSAPP_NUMEROS_PERMITIDOS)) if WHATSAPP_NUMEROS_PERMITIDOS else set()
    return bool(_variantes(numero) & permitidos)


def assinatura_valida(corpo: bytes, assinatura: str | None) -> bool:
    if not WHATSAPP_APP_SECRET or not assinatura or not assinatura.startswith("sha256="):
        return False
    esperada = hmac.new(WHATSAPP_APP_SECRET.encode(), corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada, assinatura.removeprefix("sha256="))


def _sessao_atual(telefone: str, conta: str) -> str:
    """Reaproveita a conversa se ela está ativa; senão encerra a antiga
    (gerando o resumo) e abre outra."""
    agora = _agora()
    doc = col_conversas.find_one({"_id": telefone})
    if doc:
        ultima = doc["ultima_em"]
        if ultima.tzinfo is None:  # o pymongo devolve datas sem fuso
            ultima = ultima.replace(tzinfo=timezone.utc)
        if agora - ultima < timedelta(minutes=WHATSAPP_SESSAO_MINUTOS):
            col_conversas.update_one({"_id": telefone}, {"$set": {"ultima_em": agora}})
            return doc["session_id"]
        try:
            encerrar_sessao(doc["session_id"], conta)
        except Exception as erro:  # o resumo falhar não pode travar a conversa nova
            print(f"[whatsapp] não consegui encerrar {doc['session_id']}: {erro}")

    session_id = f"wa-{uuid.uuid4()}"
    col_conversas.update_one(
        {"_id": telefone},
        {"$set": {"session_id": session_id, "ultima_em": agora}},
        upsert=True,
    )
    return session_id


def _partes(texto: str) -> list[str]:
    partes = []
    while len(texto) > LIMITE_TEXTO:
        corte = texto.rfind("\n", 0, LIMITE_TEXTO)
        if corte <= 0:
            corte = LIMITE_TEXTO
        partes.append(texto[:corte])
        texto = texto[corte:].lstrip("\n")
    partes.append(texto)
    return [p for p in partes if p.strip()]


def enviar_texto(telefone: str, texto: str) -> None:
    url = f"https://graph.facebook.com/{WHATSAPP_GRAPH_VERSION}/{WHATSAPP_PHONE_NUMBER_ID}/messages"
    for parte in _partes(texto):
        resposta = httpx.post(
            url,
            headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}"},
            json={
                "messaging_product": "whatsapp",
                "to": telefone,
                "type": "text",
                "text": {"body": parte, "preview_url": False},
            },
            timeout=30,
        )
        if resposta.status_code >= 400:
            print(f"[whatsapp] envio falhou ({resposta.status_code}): {resposta.text}")
            return


def processar_mensagem(mensagem: dict) -> None:
    """Roda em segundo plano, depois que a Meta já recebeu o 200."""
    telefone = mensagem["from"]          # a resposta vai para o número como a Meta mandou
    chave = chave_do_telefone(telefone)  # sessão, user_id e lock usam a forma única
    with _lock_do(chave):
        if mensagem.get("type") != "text":
            enviar_texto(telefone, MSG_SO_TEXTO)
            return
        texto = mensagem["text"]["body"].strip()
        if not texto:
            return
        try:
            conta = dono_id()
            if not conta:
                raise RuntimeError("o servidor ainda não tem a conta do dono")
            session_id = _sessao_atual(chave, conta)
            resposta = executar_fluxo_assessor(texto, session_id, user_id=conta)
        except Exception as erro:
            print(f"[whatsapp] erro no fluxo: {erro!r}")
            resposta = MSG_ERRO
        enviar_texto(telefone, resposta or MSG_ERRO)


def _primeira_vez(id_mensagem: str) -> bool:
    try:
        col_recebidas.insert_one({"_id": id_mensagem, "recebida_em": _agora()})
        return True
    except DuplicateKeyError:
        return False


@router.get("")
def verificar(
    modo: str = Query(None, alias="hub.mode"),
    token: str = Query(None, alias="hub.verify_token"),
    desafio: str = Query(None, alias="hub.challenge"),
) -> Response:
    """A Meta chama isto uma vez, ao cadastrar o webhook, e espera de volta
    o hub.challenge em texto puro."""
    if WHATSAPP_VERIFY_TOKEN and modo == "subscribe" and token == WHATSAPP_VERIFY_TOKEN:
        return Response(content=desafio or "", media_type="text/plain")
    raise HTTPException(status_code=403, detail="Verificação recusada.")


@router.post("")
async def receber(request: Request, tarefas: BackgroundTasks) -> dict:
    if not _configurado():
        raise HTTPException(status_code=503, detail="WhatsApp não configurado no .env.")

    corpo = await request.body()
    if not assinatura_valida(corpo, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(status_code=401, detail="Assinatura inválida.")

    dados = await request.json()
    for entrada in dados.get("entry", []):
        for mudanca in entrada.get("changes", []):
            # "statuses" (enviado, entregue, lido, falhou) também chega aqui. Só a
            # falha interessa: a Meta aceita o envio e só avisa depois que não entregou.
            for status in mudanca.get("value", {}).get("statuses", []):
                if status.get("status") == "failed":
                    print(f"[whatsapp] entrega falhou para {status.get('recipient_id')}: {status.get('errors')}")
            for mensagem in mudanca.get("value", {}).get("messages", []):
                if not numero_permitido(mensagem.get("from", "")):
                    print(f"[whatsapp] ignorando número fora da lista: {mensagem.get('from')}")
                    continue
                if not _primeira_vez(mensagem["id"]):
                    continue
                tarefas.add_task(processar_mensagem, mensagem)
    return {"status": "ok"}
