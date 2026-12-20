"""
=================
Modelagem
---------
Um documento por acesso (sessão = uma conversa completa).
O _id é um UUID gerado internamente.
O session_id identifica a CONVERSA (UUID do front, muda a cada sessão).
O user_id identifica o USUÁRIO (estável entre sessões — necessário para memória).

Documento
---------
{
  "_id":           "uuid-gerado-internamente",
  "session_id":    "uuid-da-conversa",
  "user_id":       "id-da-conta (UUID, app/contas.py)",
  "iniciada_em":   datetime,
  "atualizada_em": datetime,                  # hora da última mensagem
  "encerrada_em":  datetime,                  # só depois de encerrar_sessao()
  "resumo":        "Usuário registrou Pix de R$50...",
  "mensagens":     [
    {"role": "human",     "content": "oi", "em": datetime},
    {"role": "assistant", "content": "Olá!", "em": datetime,
     "rota": "financeiro", "graficos": [...]}     # rota e graficos: opcionais
  ]
}

Uma conversa reaberta pelo histórico depois de encerrada ganha um documento
novo com o MESMO session_id (o encerrado guarda o resumo daquele trecho).
Por isso a conversa, para a tela, é o conjunto dos documentos do session_id.

Funções
----------------
  iniciar_sessao(session_id, user_id)        → cria documento no MongoDB
  salvar_mensagem(session_id, role, content, user_id) → adiciona mensagem na sessão ativa
  mensagens_recentes(session_id, user_id)     → últimas mensagens da conversa (memória de curto prazo)
  encerrar_sessao(session_id, user_id)        → gera resumo e salva no documento + Qdrant
  listar_conversas(user_id)                   → conversas do usuário, da mais recente (histórico da tela)
  mensagens_da_conversa(session_id, user_id)  → todas as mensagens de uma conversa
  apagar_conversa(session_id, user_id)        → apaga a conversa do Mongo e os resumos do Qdrant

Toda função recebe o user_id (o id da conta logada, app/auth.py) e só mexe
em documentos dele: o session_id vem do navegador e não prova nada sozinho.
"""

import uuid
from datetime import datetime, timezone
from app.llms import llm_rapido
from pymongo import MongoClient
from qdrant_client import models
from app.config import MONGODB_URI
from app.escritas import nota_dos_registros
from app.infra.vectorstore import qdrant, gerar_embedding, COLLECTION_MEMORIA

_mongo      = MongoClient(MONGODB_URI)
db          = _mongo["assessor"]
col_sessoes = db["sessoes"]

col_sessoes.create_index("session_id")
col_sessoes.create_index("user_id")
col_sessoes.create_index("iniciada_em")


_PROMPT_RESUMO = """\
Você é um assistente que resume conversas de assessoria financeira e agenda.
Gere um resumo conciso em 2-4 frases capturando:
- O que o usuário fez (transações registradas, eventos agendados)
- O que o usuário perguntou
- Informações relevantes mencionadas (valores, datas, categorias)

Responda APENAS com o resumo, sem introdução ou explicação.

Conversa:
{conversa}
"""
# (user_id, session_id) -> _id do documento aberto da conversa
_sessoes_ativas: dict[tuple[str, str], str] = {}

def _agora() -> datetime:
    return datetime.now(timezone.utc)

def _formatar_conversa(mensagens: list[dict]) -> str:
    """Formata o array de mensagens em texto para o prompt de resumo."""
    linhas = []
    for msg in mensagens:
        linhas.append(f"{msg['role']}: {msg['content']}")
    return "\n".join(linhas)


def _gerar_resumo(mensagens: list[dict]) -> str:
    """Chama o LLM para gerar o resumo da sessão."""
    conversa = _formatar_conversa(mensagens)
    return llm_rapido.invoke(
        _PROMPT_RESUMO.format(conversa=conversa)
    ).content.strip()


def _doc_id_da_sessao(session_id: str, user_id: str) -> str | None:
    chave = (user_id, session_id)
    doc_id = _sessoes_ativas.get(chave)
    if doc_id:
        return doc_id

    doc = col_sessoes.find_one(
        {"session_id": session_id, "user_id": user_id, "resumo": {"$in": ["", None]}},
        {"_id": 1},
        sort=[("iniciada_em", -1)],
    )
    if not doc:
        return None

    _sessoes_ativas[chave] = doc["_id"]
    return doc["_id"]


def iniciar_sessao(session_id: str, user_id: str) -> None:
    if _doc_id_da_sessao(session_id, user_id):
        return

    doc_id = str(uuid.uuid4())
    agora  = _agora()

    col_sessoes.insert_one({
        "_id":           doc_id,
        "session_id":    session_id,
        "user_id":       user_id,
        "iniciada_em":   agora,
        "atualizada_em": agora,
        "resumo":        "",
        "mensagens":     [],
    })

    _sessoes_ativas[(user_id, session_id)] = doc_id


def salvar_mensagem(
    session_id: str,
    role: str,
    content: str,
    user_id: str,
    rota: str | None = None,
    graficos: list[dict] | None = None,
    registros: list[dict] | None = None,
    importacao: dict | None = None,
) -> None:
    """Acrescenta uma mensagem à conversa. `em` guarda a hora para a tela do
    histórico; `rota` e `graficos` (só nas respostas do assessor) deixam a
    conversa reaberta igual à que a pessoa viu: o especialista consultado e os
    gráficos aprovados pelo juiz. `registros` são os lançamentos que a
    resposta gravou (app/escritas.py): a tela não os mostra, mas
    mensagens_recentes os entrega aos agentes no turno seguinte. `importacao` é
    o que foi lido de um print e espera confirmação (app/print_chat.py)."""
    iniciar_sessao(session_id, user_id=user_id)
    doc_id = _doc_id_da_sessao(session_id, user_id)

    agora = _agora()
    mensagem = {"role": role, "content": content, "em": agora}
    if rota:
        mensagem["rota"] = rota
    if graficos:
        mensagem["graficos"] = graficos
    if registros:
        mensagem["registros"] = registros
    if importacao:
        mensagem["importacao"] = importacao

    col_sessoes.update_one(
        {"_id": doc_id},
        {
            "$push": {"mensagens": mensagem},
            "$set":  {"atualizada_em": agora},
        },
    )


def mudar_importacao(session_id: str, user_id: str, importacao_id: str, de: str, para: str) -> bool:
    """Troca o estado de um print lido, numa operação só do Mongo: de dois
    pedidos ao mesmo tempo, um recebe True. False: não existe ou já mudou."""
    feito = col_sessoes.update_one(
        {
            "session_id": session_id, "user_id": user_id,
            "mensagens": {"$elemMatch": {"importacao.id": importacao_id, "importacao.estado": de}},
        },
        {"$set": {"mensagens.$.importacao.estado": para}},
    )
    return feito.modified_count == 1


# Papéis gravados por salvar_mensagem -> papéis que os agentes entendem.
_PAPEIS_DOS_AGENTES = {
    "human": "user", "usuario": "user", "user": "user",
    "assistant": "assistant", "assistente": "assistant",
}


def mensagens_recentes(
    session_id: str, user_id: str, limite: int = 8, max_caracteres: int = 1500
) -> list[dict]:
    """Últimas mensagens da conversa em andamento, prontas para os agentes.

    É a memória de curto prazo. Sem ela, cada pergunta chega sozinha aos
    agentes, e respostas como "confirmo" ou "alimentação" (a uma pergunta do
    próprio assessor) perdem o sentido. A memória de longo prazo — resumos de
    sessões já encerradas — continua com a tool buscar_historico.

    `limite` conta mensagens (8 = as últimas 4 trocas). Mensagens longas são
    cortadas em `max_caracteres` para o contexto não crescer sem controle.
    Respostas do assessor levam também "rota" (quem respondeu); os agentes
    recebem só role e content (app/graph.py).

    Lê todos os documentos do session_id, não só o aberto: quem reabre uma
    conversa antiga pelo histórico e continua escrevendo espera que o
    assessor lembre do que foi dito ali.
    """
    brutas: list[dict] = []
    docs = (
        col_sessoes
        .find({"session_id": session_id, "user_id": user_id}, {"mensagens": {"$slice": -limite}})
        .sort("iniciada_em", -1)
    )
    for doc in docs:
        brutas = doc.get("mensagens", []) + brutas
        if len(brutas) >= limite:
            break

    historico = []
    for msg in brutas[-limite:]:
        papel = _PAPEIS_DOS_AGENTES.get(msg.get("role"))
        conteudo = str(msg.get("content") or "").strip()
        if not papel or not conteudo:
            continue
        if len(conteudo) > max_caracteres:
            conteudo = conteudo[:max_caracteres].rstrip() + " […]"
        # Os ids do que esta resposta gravou, depois do corte: é o que deixa
        # "essa", "a última" ou "era entrada" acharem o lançamento certo.
        nota = nota_dos_registros(msg.get("registros"))
        if nota:
            conteudo = f"{conteudo}\n{nota}"
        item = {"role": papel, "content": conteudo}
        if papel == "assistant" and msg.get("rota"):
            item["rota"] = msg["rota"]
        historico.append(item)

    # O corte pode começar numa resposta do assessor; o histórico sempre abre
    # com uma fala do usuário (alguns provedores de modelo exigem isso).
    while historico and historico[0]["role"] != "user":
        historico.pop(0)
    return historico


def encerrar_sessao(session_id: str, user_id: str) -> str:
    doc_id = _doc_id_da_sessao(session_id, user_id)

    if not doc_id:
        return ""

    doc = col_sessoes.find_one({"_id": doc_id})

    if not doc or not doc.get("mensagens"):
        _sessoes_ativas.pop((user_id, session_id), None)
        return ""

    resumo = _gerar_resumo(doc["mensagens"])

    # encerrada_em, e não atualizada_em: esta é a hora da última mensagem e
    # ordena o histórico da tela. Encerrar ao trocar de conversa não pode
    # jogar uma conversa de ontem para o topo, como se fosse de agora.
    col_sessoes.update_one(
        {"_id": doc_id},
        {"$set": {"resumo": resumo, "encerrada_em": _agora()}},
    )

    # Salva o embedding do resumo no Qdrant para busca semântica futura.
    # O filtro de multitenancy usa user_id (estável entre sessões), não session_id.
    vetor = gerar_embedding(resumo)
    qdrant.upsert(
        collection_name=COLLECTION_MEMORIA,
        points=[
            models.PointStruct(
                id=doc_id,
                vector=vetor,
                payload={
                    "user_id":     user_id,
                    "session_id":  session_id,
                    "resumo":      resumo,
                    "iniciada_em": doc["iniciada_em"].isoformat(),
                },
            )
        ],
    )

    _sessoes_ativas.pop((user_id, session_id), None)

    return resumo


def recuperar_historico(user_id: str, busca: str = "", limite: int = 3) -> list[dict]:
    if busca:
        vetor = gerar_embedding(busca)
        resultados = qdrant.query_points(
            collection_name=COLLECTION_MEMORIA,
            query=vetor,
            query_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="user_id",
                        match=models.MatchValue(value=user_id),
                    )
                ]
            ),
            limit=limite,
        )

        if resultados.points:
            return [
                {
                    "doc_id":      ponto.id,
                    "iniciada_em": ponto.payload.get("iniciada_em", ""),
                    "resumo":      ponto.payload["resumo"],
                }
                for ponto in resultados.points
            ]

    filtro = {"user_id": user_id, "resumo": {"$nin": ["", None]}}
    docs = (
        col_sessoes
        .find(filtro, {"resumo": 1, "iniciada_em": 1})
        .sort("iniciada_em", -1)
        .limit(limite)
    )

    return [
        {"doc_id": d["_id"], "iniciada_em": d["iniciada_em"], "resumo": d["resumo"]}
        for d in docs
    ]


def recuperar_mensagens(doc_id: str) -> list[dict]:
    doc = col_sessoes.find_one({"_id": doc_id}, {"mensagens": 1})
    return doc["mensagens"] if doc else []


# ------------------------------------------------------------ histórico da tela
# O menu lateral do chat lista as conversas e reabre qualquer uma delas.
# Tudo aqui é leitura do que salvar_mensagem já gravou, agrupado por
# session_id (ver a nota no topo: uma conversa pode ter vários documentos).

_TAMANHO_DO_TITULO = 80
_PAPEIS_DA_TELA = {
    "human": "usuario", "usuario": "usuario", "user": "usuario",
    "assistant": "assessor", "assistente": "assessor",
}


def _utc(momento: datetime | None) -> datetime | None:
    """O pymongo devolve datetime sem fuso, mas tudo aqui é gravado em UTC.
    Sem o fuso, o navegador leria a hora como local (3 h de diferença)."""
    if momento is None or momento.tzinfo is not None:
        return momento
    return momento.replace(tzinfo=timezone.utc)


def _titulo(primeira: dict | None) -> str:
    texto = " ".join(str((primeira or {}).get("content") or "").split())
    if not texto:
        return "Conversa sem título"
    if len(texto) > _TAMANHO_DO_TITULO:
        texto = texto[:_TAMANHO_DO_TITULO].rstrip() + "…"
    return texto


def listar_conversas(user_id: str, limite: int = 50) -> list[dict]:
    """Conversas do usuário com ao menos uma mensagem, da mais recente para a
    mais antiga. O título é a primeira mensagem; o resumo, o do último trecho
    encerrado (vazio enquanto a conversa nunca foi encerrada)."""
    pipeline = [
        {"$match": {"user_id": user_id, "mensagens.0": {"$exists": True}}},
        {"$sort": {"iniciada_em": 1}},
        {"$group": {
            "_id":             "$session_id",
            "iniciada_em":     {"$first": "$iniciada_em"},
            "atualizada_em":   {"$max": "$atualizada_em"},
            "primeira":        {"$first": {"$arrayElemAt": ["$mensagens", 0]}},
            "resumos":         {"$push": "$resumo"},
            "total_mensagens": {"$sum": {"$size": "$mensagens"}},
        }},
        {"$sort": {"atualizada_em": -1}},
        {"$limit": limite},
    ]
    conversas = []
    for c in col_sessoes.aggregate(pipeline):
        resumo = next((r for r in reversed(c["resumos"]) if r), None)
        conversas.append({
            "session_id":      c["_id"],
            "titulo":          _titulo(c.get("primeira")),
            "iniciada_em":     _utc(c["iniciada_em"]),
            "atualizada_em":   _utc(c["atualizada_em"]),
            "total_mensagens": c["total_mensagens"],
            "resumo":          resumo,
        })
    return conversas


def mensagens_da_conversa(session_id: str, user_id: str) -> list[dict]:
    """Todas as mensagens da conversa, na ordem em que aconteceram, no formato
    da tela. Conversa de outro usuário (ou inexistente) devolve lista vazia."""
    docs = (
        col_sessoes
        .find({"session_id": session_id, "user_id": user_id}, {"mensagens": 1})
        .sort("iniciada_em", 1)
    )
    mensagens = []
    for doc in docs:
        for msg in doc.get("mensagens", []):
            papel = _PAPEIS_DA_TELA.get(msg.get("role"))
            texto = str(msg.get("content") or "")
            if not papel or not texto.strip():
                continue
            mensagens.append({
                "papel":    papel,
                "texto":    texto,
                "em":       _utc(msg.get("em")),
                "rota":     msg.get("rota"),
                "graficos": msg.get("graficos") or [],
                "importacao": msg.get("importacao"),
            })
    return mensagens


def apagar_conversa(session_id: str, user_id: str) -> bool:
    """Apaga a conversa inteira: os documentos do Mongo e, antes deles, os
    resumos que encerrar_sessao() pôs no Qdrant (o id do ponto é o _id do
    documento). Sem isso, a tool buscar_historico continuaria achando o
    resumo de uma conversa que sumiu da tela.

    Se o Qdrant falhar, a exceção sobe e o Mongo fica intacto: nada apagado
    pela metade. Devolve False quando não havia conversa para apagar."""
    filtro = {"session_id": session_id, "user_id": user_id}
    docs = list(col_sessoes.find(filtro, {"_id": 1, "resumo": 1}))
    if not docs:
        return False

    com_resumo = [d["_id"] for d in docs if d.get("resumo")]
    if com_resumo:
        qdrant.delete(
            collection_name=COLLECTION_MEMORIA,
            points_selector=models.PointIdsList(points=com_resumo),
        )

    col_sessoes.delete_many(filtro)
    _sessoes_ativas.pop((user_id, session_id), None)
    return True


# ------------------------------------------------------------ dados de antes das contas
# Antes das contas, o chat web gravava tudo como "usuario_teste" e o WhatsApp
# como "wa_<telefone>". Esse histórico é do dono do servidor: passa para o id
# da conta dele (Mongo e os resumos no Qdrant). Roda a cada subida; depois da
# primeira vez não encontra mais nada.

def _ids_antigos() -> list[str]:
    antigos = {"usuario_teste"}
    antigos.update(col_sessoes.distinct("user_id", {"user_id": {"$regex": "^wa_"}}))
    return sorted(antigos)


def adotar_dados_antigos(dono_id: str) -> int:
    antigos = _ids_antigos()
    resultado = col_sessoes.update_many({"user_id": {"$in": antigos}}, {"$set": {"user_id": dono_id}})
    # Sem a coleção (nenhum resumo gravado ainda), não há memória para passar.
    if qdrant.collection_exists(COLLECTION_MEMORIA):
        qdrant.set_payload(
            collection_name=COLLECTION_MEMORIA,
            payload={"user_id": dono_id},
            points=models.Filter(must=[
                models.FieldCondition(key="user_id", match=models.MatchAny(any=antigos)),
            ]),
        )
    if resultado.modified_count:
        print(f"[contas] {resultado.modified_count} conversa(s) antigas passaram para a conta do dono")
    return resultado.modified_count
