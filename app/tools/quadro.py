"""
Tools do quadro do dia (tela quadro.html) para o especialista de agenda.

Com elas o assessor responde "o que eu tenho pra hoje?", bate o ponto e põe
ou move cartões. As consultas são as mesmas da tela (app/quadro.py); a
diferença é que as escritas daqui usam a transação do turno e só ficam
gravadas se o juiz aprovar a resposta (TransacaoTurno, app/infra/db.py).

Compromisso com hora marcada continua sendo add_event (tabela events): ele
aparece no quadro, em "Agenda do dia", sem virar cartão.
"""
import re
from datetime import date, time
from typing import Literal, Optional

from langchain.tools import tool
from langchain_core.runnables import RunnableConfig
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field

from app import quadro
from app.infra.db import transacao_do_turno

NOMES_COLUNAS = {"a_fazer": "A fazer", "fazendo": "Fazendo", "aguardando": "Aguardando", "feito": "Feito"}
Coluna = Literal["a_fazer", "fazendo", "aguardando", "feito"]
Etiqueta = Literal["trabalho", "estudo", "pessoal"]


def _dia(texto: Optional[str]) -> date:
    """Sem data, vale hoje no horário de Brasília (calculado agora, e não na
    subida do servidor, como o contexto temporal dos prompts)."""
    if not texto or not texto.strip():
        return quadro.hoje()
    return date.fromisoformat(texto.strip()[:10])


def _hora(texto: Optional[str]) -> Optional[time]:
    """Aceita "14:33", "14h33", "14h", "9:05" e "14:33:00"."""
    if not texto or not texto.strip():
        return None
    achado = re.fullmatch(r"\s*(\d{1,2})\s*(?:[:hH]\s*(\d{2})?)?(?::\d{2})?\s*", texto)
    if not achado:
        raise ValueError(f"horário inválido: {texto!r} (use HH:MM)")
    return time(int(achado.group(1)), int(achado.group(2) or 0))


def _erro(mensagem: str) -> dict:
    return {"status": "error", "message": mensagem}


# ---------------------------------------------------------------- leitura

class ConsultarQuadroArgs(BaseModel):
    dia: Optional[str] = Field(
        default=None,
        description="Dia local (YYYY-MM-DD). OMITA para hoje.",
    )


@tool("consultar_quadro", args_schema=ConsultarQuadroArgs)
def consultar_quadro(dia: Optional[str] = None) -> dict:
    """Lê o quadro do dia do usuário: os cartões (tarefas) por coluna — A fazer,
    Fazendo, Aguardando (depende de outra pessoa) e Feito —, o horário do ponto
    e os compromissos da agenda nesse dia.

    Use para "o que eu tenho pra hoje?", "o que falta fazer?", "o que está
    esperando alguém?", "a que horas bati o ponto?" e ANTES de mover um cartão,
    para achar o id dele. Cartão com "pendente_desde" veio de um dia anterior
    e ainda não foi concluído.
    """
    try:
        d = _dia(dia)
    except ValueError:
        return _erro("Data inválida. Use YYYY-MM-DD.")
    try:
        conteudo = quadro.ler_dia(d)
    except Exception as exc:
        return _erro(f"Não consegui ler o quadro: {exc}")
    try:
        compromissos = quadro.compromissos_do_dia(d)
    except Exception:
        compromissos = "não consegui ler a agenda deste dia"

    colunas: dict[str, list[dict]] = {nome: [] for nome in NOMES_COLUNAS.values()}
    for cartao in conteudo["cartoes"]:
        item = {"id": cartao["id"], "titulo": cartao["titulo"]}
        if cartao["etiqueta"]:
            item["etiqueta"] = cartao["etiqueta"]
        if cartao["horario"]:
            item["horario"] = cartao["horario"]
        if cartao["coluna"] != "feito" and cartao["dia"] < d.isoformat():
            item["pendente_desde"] = cartao["dia"]
        if cartao["notas"]:
            item["notas"] = cartao["notas"]
        colunas[NOMES_COLUNAS[cartao["coluna"]]].append(item)

    return {
        "status": "ok",
        "dia": d.isoformat(),
        "eh_hoje": d == quadro.hoje(),
        "ponto": conteudo["ponto"] or "não registrado",
        "colunas": colunas,
        "totais": {nome: len(itens) for nome, itens in colunas.items()},
        "compromissos": compromissos,
    }


# ---------------------------------------------------------------- escrita

class BaterPontoArgs(BaseModel):
    horario: Optional[str] = Field(
        default=None,
        description="Hora (HH:MM) que o usuário disse, ex.: 'bati às 14:33'. OMITA para registrar a hora de agora.",
    )
    dia: Optional[str] = Field(default=None, description="Dia local (YYYY-MM-DD). OMITA para hoje.")


@tool("bater_ponto", args_schema=BaterPontoArgs)
def bater_ponto(
    horario: Optional[str] = None,
    dia: Optional[str] = None,
    config: RunnableConfig = None,
) -> dict:
    """Registra o ponto do dia (horário em que o usuário começou o expediente)
    no quadro. "Bate meu ponto" → sem horário: vale a hora de agora.
    "Bati o ponto às 14:33" → horario="14:33".

    Se o dia já tem ponto e nenhum horário foi informado, NADA é gravado: a
    tool devolve status "ja_registrado" com o horário existente, para você
    perguntar ao usuário se quer trocar.
    """
    try:
        d = _dia(dia)
        h = _hora(horario)
    except ValueError as exc:
        return _erro(str(exc))
    try:
        quadro.garantir_tabelas()
        with transacao_do_turno(config).escrita(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT entrada FROM quadro_ponto WHERE dia = %s;", (d,))
            anterior = cur.fetchone()
            anterior = anterior["entrada"].strftime("%H:%M") if anterior else None
            if anterior and h is None:
                return {
                    "status": "ja_registrado",
                    "dia": d.isoformat(),
                    "ponto": anterior,
                    "message": "O ponto deste dia já estava registrado; nada foi alterado.",
                }
            entrada = quadro.gravar_ponto(cur, d, h)
    except Exception as exc:
        return _erro(f"Não consegui registrar o ponto: {exc}")
    resultado = {"status": "ok", "dia": d.isoformat(), "ponto": entrada}
    if anterior:
        resultado["ponto_anterior"] = anterior
    return resultado


class AdicionarCartaoArgs(BaseModel):
    titulo: str = Field(..., min_length=1, max_length=300, description="O que é a tarefa, curto, nas palavras do usuário.")
    coluna: Coluna = Field(
        default="a_fazer",
        description="a_fazer (padrão); fazendo (já começou); aguardando (depende de outra pessoa); feito (já terminou).",
    )
    etiqueta: Optional[Etiqueta] = Field(default=None, description="trabalho, estudo ou pessoal, se der para saber.")
    horario: Optional[str] = Field(default=None, description="Hora HH:MM, só se o usuário disser uma.")
    dia: Optional[str] = Field(default=None, description="Dia local (YYYY-MM-DD) em que o cartão começa a aparecer. OMITA para hoje.")
    notas: Optional[str] = Field(default=None, max_length=2000, description="Detalhes extras, se houver.")


@tool("adicionar_cartao", args_schema=AdicionarCartaoArgs)
def adicionar_cartao(
    titulo: str,
    coluna: Coluna = "a_fazer",
    etiqueta: Optional[Etiqueta] = None,
    horario: Optional[str] = None,
    dia: Optional[str] = None,
    notas: Optional[str] = None,
    config: RunnableConfig = None,
) -> dict:
    """Põe um cartão (tarefa) no quadro do dia. Para afazeres sem hora marcada
    com outras pessoas: "anota no quadro: revisar a PR 151", "hoje preciso
    estudar Stations", "o Maycon vai revisar minha PR" (coluna aguardando).
    Compromisso com hora marcada (consulta, reunião) é add_event, não cartão.
    """
    try:
        dados = {
            "titulo": titulo.strip(),
            "coluna": coluna,
            "etiqueta": etiqueta,
            "horario": _hora(horario),
            "dia": _dia(dia),
            "notas": (notas or "").strip() or None,
        }
    except ValueError as exc:
        return _erro(str(exc))
    if not dados["titulo"]:
        return _erro("O título do cartão não pode ficar vazio.")
    try:
        quadro.garantir_tabelas()
        with transacao_do_turno(config).escrita(cursor_factory=RealDictCursor) as cur:
            cartao = quadro.inserir_cartao(cur, dados)
    except Exception as exc:
        return _erro(f"Não consegui criar o cartão: {exc}")
    return {
        "status": "ok",
        "id": cartao["id"],
        "titulo": cartao["titulo"],
        "coluna": NOMES_COLUNAS[cartao["coluna"]],
        "dia": cartao["dia"],
        "horario": cartao["horario"],
        "etiqueta": cartao["etiqueta"],
    }


class MoverCartaoArgs(BaseModel):
    id: int = Field(..., description="id do cartão, tirado de consultar_quadro NESTE turno. Nunca invente.")
    coluna: Coluna = Field(
        ...,
        description="Destino: a_fazer, fazendo (começou), aguardando (depende de alguém) ou feito (terminou).",
    )


@tool("mover_cartao", args_schema=MoverCartaoArgs)
def mover_cartao(id: int, coluna: Coluna, config: RunnableConfig = None) -> dict:
    """Muda um cartão do quadro de coluna: "terminei a revisão" → feito,
    "comecei o teste em QA" → fazendo, "isso está esperando o Maycon" →
    aguardando. Chame consultar_quadro antes para achar o id certo; se mais
    de um cartão servir, pergunte qual.
    """
    try:
        quadro.garantir_tabelas()
        with transacao_do_turno(config).escrita(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT titulo, coluna FROM quadro_cartoes WHERE id = %s;", (id,))
            antes = cur.fetchone()
            if not antes:
                return _erro(f"Não existe cartão com id {id}. Consulte o quadro de novo.")
            cartao = quadro.mudar_coluna(cur, id, coluna, None, quadro.hoje())
    except Exception as exc:
        return _erro(f"Não consegui mover o cartão: {exc}")
    return {
        "status": "ok",
        "id": cartao["id"],
        "titulo": cartao["titulo"],
        "de": NOMES_COLUNAS[antes["coluna"]],
        "para": NOMES_COLUNAS[cartao["coluna"]],
    }


TOOLS_QUADRO = [consultar_quadro, bater_ponto, adicionar_cartao, mover_cartao]
