"""
O assessor só diz que gravou quando uma tool de escrita gravou.

O histórico de 11/12/2026 mostrou o roteador respondendo sozinho
"Já registrei o pagamento de R$ 30,00..." sem passar pelo especialista, o
único que tem as tools de escrita. O juiz aprovava: a fala do usuário conta
como evidência do que ELE fez, e "paguei 30 pro João" parecia sustentar
"registrei 30 pro João". Nada era gravado. Depois da primeira resposta
falsa, as seguintes da mesma conversa imitavam o histórico.

A regra mora aqui, em código, e não depende do modelo:

  - o roteador nunca grava. Se ele responde sozinho dizendo que gravou, ou se
    a mensagem é claramente um pedido de finanças, o turno vai para o
    especialista (rota_forcada);
  - o especialista só pode dizer que gravou se uma tool de escrita devolveu
    status "ok" neste turno (afirmacao_sem_escrita). Se não, app/graph.py
    pede de novo uma vez e, se ainda assim nada for gravado, responde que
    nada foi gravado (RESPOSTA_SEM_ESCRITA).

O que conta como "dizer que gravou" é um conjunto de verbos na primeira
pessoa ("registrei", "lancei", "apaguei"...). Trechos entre aspas ficam de
fora: "me conta ('guardei 400') que eu anoto" não é afirmação.
"""

from __future__ import annotations

import ast
import json
import re
import unicodedata
from typing import Iterable

# Tools que gravam alguma coisa. limite_gasto só grava com valor_mensal;
# sem ele, só consulta (ver escritas_confirmadas).
TOOLS_DE_ESCRITA = frozenset({
    "add_transaction", "update_transaction", "remove_transaction", "limpar_lancamentos",
    "criar_meta", "registrar_aporte", "atualizar_meta", "limite_gasto",
    "add_event", "alterar_evento",
    "bater_ponto", "adicionar_cartao", "mover_cartao",
})

# Intenções do JSON dos especialistas que só leem. Nelas, "lancei" pode ser
# a resposta a "você lançou meu salário?" depois de conferir o banco.
INTENCOES_DE_LEITURA = frozenset({
    "consultar", "resumo", "listar", "disponibilidade", "conflitos",
})

AVISO_SEM_ESCRITA = (
    "[Aviso automático do sistema, não é uma mensagem do usuário] Sua resposta acima "
    "diz que algo foi gravado, mas nenhuma tool de escrita devolveu status \"ok\" neste "
    "turno: NADA foi gravado. Faça agora o que o usuário pediu chamando a tool certa "
    "(add_transaction, update_transaction, remove_transaction, registrar_aporte, criar_meta, "
    "add_event, alterar_evento, adicionar_cartao...) e responda com o resultado dela. Para "
    "corrigir ou remover um lançamento, use o id dos lançamentos desta conversa ou ache-o com "
    "list_transactions. Se faltar um dado, "
    "pergunte em \"esclarecer\" sem dizer que gravou."
)

RESPOSTA_SEM_ESCRITA = (
    "Não consegui concluir isso agora: nada foi gravado nem alterado. "
    "Pode me mandar o pedido de novo?"
)


def _normalizar(texto: str) -> str:
    """Minúsculas e sem acento: "Lançado" e "lancado" viram a mesma coisa."""
    decomposto = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in decomposto if unicodedata.category(c) != "Mn").lower()


# Aspas retas, curvas e angulares. O texto entre elas é citação, não afirmação.
_CITACAO = re.compile(r"\"[^\"\n]*\"|'[^'\n]*'|“[^”\n]*”|‘[^’\n]*’|«[^»\n]*»")

# Primeira pessoa do pretérito, já sem acento. "inclui" e "exclui" ficam de
# fora: sem acento são também o presente ("o total exclui transferências").
_VERBOS = (
    "registrei", "lancei", "anotei", "adicionei", "salvei", "guardei", "gravei",
    "apaguei", "removi", "deletei", "zerei", "limpei",
    "alterei", "atualizei", "mudei", "corrigi", "troquei", "ajustei",
    "marquei", "agendei", "remarquei", "desmarquei", "cancelei",
    "criei", "movi", "coloquei", "depositei", "aportei", "bati",
)
_PRIMEIRA_PESSOA = re.compile(r"\b(" + "|".join(_VERBOS) + r")\b")
# Estes só contam com o acento, lidos no texto original.
_PRIMEIRA_PESSOA_ACENTUADA = re.compile(r"\b(excluí|incluí)(?!\w)")

# "Esse pagamento já foi lançado", "está tudo registrado". Só para o roteador,
# que não grava nem lê o banco: num especialista, "a meta foi criada em 09/12"
# ou "a consulta está marcada para as 16h" pode ser só a leitura de um dado.
_PARTICIPIOS = (
    r"(registrad|lancad|anotad|adicionad|gravad|guardad|apagad|removid|excluid|"
    r"deletad|zerad|alterad|atualizad|corrigid|criad|cancelad|remarcad|desmarcad|"
    r"contabilizad|batid|marcad|agendad)[oa]s?|salv[oa]s?"
)
_PASSIVA = re.compile(
    r"\b(foi|foram|esta|estao|ficou|ficaram)\s+(ja\s+|todo\s+|tudo\s+|devidamente\s+)?"
    r"(" + _PARTICIPIOS + r")\b"
)

# Negação logo antes do verbo: "não registrei", "nada foi apagado".
_NEGACAO = re.compile(r"\b(nao|nada|nenhum|nenhuma|nunca)\b[^.!?\n]{0,25}$")


def _sem_citacoes(texto: str) -> str:
    return _CITACAO.sub(" ", texto or "")


def _alguma_afirmacao(padrao: re.Pattern, texto: str) -> bool:
    for achado in padrao.finditer(texto):
        if not _NEGACAO.search(_normalizar(texto[: achado.start()])):
            return True
    return False


def afirma_escrita(texto: str, amplo: bool = False) -> bool:
    """O texto diz que o assessor gravou, alterou ou apagou alguma coisa?

    amplo=True inclui a voz passiva ("já foi lançado", "está registrado"):
    use para respostas do roteador, que nunca grava."""
    original = _sem_citacoes(texto).lower()
    normal = _normalizar(original)
    if _alguma_afirmacao(_PRIMEIRA_PESSOA, normal):
        return True
    if _alguma_afirmacao(_PRIMEIRA_PESSOA_ACENTUADA, original):
        return True
    return amplo and _alguma_afirmacao(_PASSIVA, normal)


# --- O que as tools devolveram -------------------------------------------------

def _conteudo_em_texto(conteudo) -> str:
    if isinstance(conteudo, str):
        return conteudo
    if isinstance(conteudo, list):
        partes = []
        for parte in conteudo:
            if isinstance(parte, str):
                partes.append(parte)
            elif isinstance(parte, dict):
                partes.append(str(parte.get("text") or ""))
        return "".join(partes)
    return str(conteudo or "")


_STATUS_NO_TEXTO = re.compile(r"[\"']status[\"']\s*:\s*[\"'](\w+)[\"']")


def _dados(conteudo) -> dict | None:
    """O dict que a tool devolveu. O LangChain o guarda como JSON no content
    da ToolMessage; repr de dict também é aceito."""
    texto = _conteudo_em_texto(conteudo).strip()
    for ler in (json.loads, ast.literal_eval):
        try:
            dados = ler(texto)
        except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
            continue
        if isinstance(dados, dict):
            return dados
    return None


def _status(conteudo) -> str | None:
    dados = _dados(conteudo)
    if dados is not None:
        status = dados.get("status")
        return str(status) if status is not None else None
    achado = _STATUS_NO_TEXTO.search(_conteudo_em_texto(conteudo))
    return achado.group(1) if achado else None


def escritas_confirmadas(mensagens: Iterable) -> list[str]:
    """Nomes das tools de escrita que devolveram status "ok" nestas mensagens."""
    mensagens = list(mensagens or [])
    argumentos: dict[str, dict] = {}
    for mensagem in mensagens:
        if getattr(mensagem, "type", "") == "ai":
            for chamada in getattr(mensagem, "tool_calls", None) or []:
                argumentos[str(chamada.get("id"))] = chamada.get("args") or {}

    feitas = []
    for mensagem in mensagens:
        if getattr(mensagem, "type", "") != "tool":
            continue
        nome = getattr(mensagem, "name", "") or ""
        if nome not in TOOLS_DE_ESCRITA:
            continue
        if nome == "limite_gasto":
            args = argumentos.get(str(getattr(mensagem, "tool_call_id", "")), {})
            if args.get("valor_mensal") is None:
                continue
        if _status(getattr(mensagem, "content", "")) == "ok":
            feitas.append(nome)
    return feitas


# --- Os lançamentos que o turno mexeu, para o histórico ----------------------
#
# O histórico da conversa guarda só o texto das respostas. Sem o id do que foi
# gravado, "essa", "a última" ou "na verdade era entrada" no turno seguinte
# obrigavam o modelo a adivinhar qual lançamento era, e ele se perdia.
# app/graph.py grava estes registros junto da resposta aprovada, e
# app/memory.py os devolve como uma nota no fim dela.

_ACAO_DA_TOOL = {
    "add_transaction": ("registrado", "lancamento"),
    "update_transaction": ("corrigido", "depois"),
    "remove_transaction": ("removido", "removido"),
}


def registros_do_turno(mensagens: Iterable) -> list[dict]:
    """Lançamentos que add/update/remove_transaction mexeram com status "ok"."""
    registros = []
    for mensagem in mensagens or []:
        if getattr(mensagem, "type", "") != "tool":
            continue
        acao_e_campo = _ACAO_DA_TOOL.get(getattr(mensagem, "name", "") or "")
        dados = _dados(getattr(mensagem, "content", "")) if acao_e_campo else None
        if not dados or dados.get("status") != "ok":
            continue
        acao, campo = acao_e_campo
        lancamento = dados.get(campo)
        if not isinstance(lancamento, dict) or lancamento.get("id") is None:
            continue
        registros.append({
            "acao": acao,
            **{chave: lancamento.get(chave) for chave in ("id", "tipo", "valor", "dia", "categoria", "descricao")},
        })
    return registros


def _reais(valor) -> str:
    try:
        texto = f"{float(valor):,.2f}"
    except (TypeError, ValueError):
        return f"R$ {valor}"
    return "R$ " + texto.replace(",", "_").replace(".", ",").replace("_", ".")


def _dia_br(dia) -> str:
    texto = str(dia or "")[:10]
    partes = texto.split("-")
    return f"{partes[2]}/{partes[1]}/{partes[0]}" if len(partes) == 3 else texto


def nota_dos_registros(registros: list[dict] | None) -> str:
    """A nota que vai no fim da resposta, no histórico que os agentes leem."""
    itens = []
    for r in registros or []:
        detalhes = f"{r.get('tipo') or '?'} {_reais(r.get('valor'))} em {_dia_br(r.get('dia'))}"
        if r.get("categoria"):
            detalhes += f", {r['categoria']}"
        if r.get("descricao"):
            detalhes += f', "{r["descricao"]}"'
        itens.append(f"id {r.get('id')} {r.get('acao')}: {detalhes}")
    if not itens:
        return ""
    return "[Lançamentos desta resposta — " + "; ".join(itens) + "]"


# --- O JSON dos especialistas --------------------------------------------------

def _json_do_especialista(texto: str) -> dict | None:
    """O JSON que o especialista manda ao orquestrador (às vezes com cercas de markdown)."""
    texto = (texto or "").strip()
    inicio, fim = texto.find("{"), texto.rfind("}")
    if inicio == -1 or fim <= inicio:
        return None
    try:
        dados = json.loads(texto[inicio: fim + 1])
    except ValueError:
        return None
    return dados if isinstance(dados, dict) else None


def eh_leitura(texto_do_especialista: str) -> bool:
    """O especialista declarou uma intenção só de leitura (consultar, resumo...)."""
    dados = _json_do_especialista(texto_do_especialista)
    if dados is None:
        return False
    return _normalizar(str(dados.get("intencao") or "")).strip() in INTENCOES_DE_LEITURA


def afirmacao_sem_escrita(texto_do_especialista: str, mensagens: Iterable) -> bool:
    """O especialista diz que gravou e nenhuma tool de escrita gravou neste turno.

    Conta como "diz que gravou": o campo "escrita" no JSON, ou um verbo de
    gravação na primeira pessoa fora de uma intenção de leitura."""
    if escritas_confirmadas(mensagens):
        return False
    dados = _json_do_especialista(texto_do_especialista)
    if dados is None:
        return afirma_escrita(texto_do_especialista)
    if dados.get("escrita"):
        return True
    if eh_leitura(texto_do_especialista):
        return False
    falado = " ".join(
        str(dados.get(campo) or "")
        for campo in ("resposta", "recomendacao", "acompanhamento")
    )
    return afirma_escrita(falado)


# --- Mensagens que o roteador não pode responder sozinho -----------------------

_VALOR = re.compile(r"r\$\s*\d|\b\d+(?:[.,]\d+)*\s*(?:reais|real|conto|contos|pila)\b")
_PALAVRAS_DE_FINANCAS = re.compile(
    r"\b("
    r"gastei|paguei|comprei|ganhei|recebi|transferi|depositei|investi|"
    r"lanca|lance|lancar|lancou|registra|registre|registrar|"
    r"transac\w*|lancamentos?|gastos?|despesas?|receitas?|saldo|extrato|"
    r"salario|pensao|pix|cofrinho|aportes?|metas?"
    r")\b"
)
_PALAVRAS_DE_AGENDA = re.compile(
    r"\b("
    r"marca|marque|marcar|marquei|agenda|agende|agendar|agendei|remarca|remarque|"
    r"desmarca|desmarque|compromissos?|consulta|reuniao|eventos?|lembretes?|"
    r"quadro|cartao|cartoes|ponto|tarefas?|dentista|medico|psicolog\w*"
    r")\b"
)


# Pedido de ação na agenda: verbo no imperativo. "minha agenda" sozinho não basta.
_PEDIDO_DE_AGENDA = re.compile(
    r"\b(marca|marque|marcar|agende|agendar|remarca|remarque|remarcar|"
    r"desmarca|desmarque|cancela|cancele|bate|bata|anota|anote)\b"
)


# "apague a última entrada": entrada/saída só contam junto de um verbo de mexer
# num registro, e sem palavra de agenda ("altera a entrada do ponto" é agenda).
_MEXER_EM_ENTRADA_OU_SAIDA = re.compile(
    r"\b(apag|remov|delet|exclu|alter|edit|corrig|muda|mude)\w*\b[^.!?\n]{0,30}\b(entradas?|saidas?)\b"
)


def parece_pedido_financeiro(pergunta: str) -> bool:
    """Valor em reais ou palavra de finanças: é trabalho do especialista."""
    normal = _normalizar(pergunta)
    if _VALOR.search(normal) or _PALAVRAS_DE_FINANCAS.search(normal):
        return True
    return bool(
        _MEXER_EM_ENTRADA_OU_SAIDA.search(normal) and not _PALAVRAS_DE_AGENDA.search(normal)
    )


def _dominio_provavel(*textos: str) -> str:
    normal = _normalizar(" ".join(t or "" for t in textos))
    financas = len(_PALAVRAS_DE_FINANCAS.findall(normal)) + 2 * len(_VALOR.findall(normal))
    agenda = len(_PALAVRAS_DE_AGENDA.findall(normal))
    return "agenda" if agenda > financas else "financeiro"


# Só cumprimento ou agradecimento: o roteador pode responder sozinho mesmo
# logo depois de uma pergunta do especialista.
_SO_CONVERSA = re.compile(
    r"^\W*(oi+|ola|opa|e ?ai|bom dia|boa tarde|boa noite|(muito )?obrigad[oa]|valeu|vlw|tchau|ate mais)\W*$"
)


def rota_forcada(
    pergunta: str,
    resposta_direta: str,
    ultima_rota: str | None = None,
    ultima_resposta: str = "",
) -> str | None:
    """O especialista que deve responder no lugar do roteador, ou None.

    O roteador responde sozinho só saudação, conversa e fora de escopo. Se a
    resposta dele diz que gravou algo, se a pergunta pede finanças ou uma
    ação na agenda, ou se ela responde a uma pergunta que o especialista
    acabou de fazer ("Hirota, 11/12" para "qual lançamento?"), o turno vai
    para o especialista."""
    if afirma_escrita(resposta_direta, amplo=True):
        return _dominio_provavel(pergunta, resposta_direta)
    if parece_pedido_financeiro(pergunta):
        return "financeiro"
    normal = _normalizar(pergunta)
    if _PEDIDO_DE_AGENDA.search(normal):
        return "agenda"
    if (
        ultima_rota in {"financeiro", "agenda"}
        and "?" in (ultima_resposta or "")
        and not _SO_CONVERSA.match(normal)
    ):
        return ultima_rota
    return None
