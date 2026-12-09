"""
Agenda: os compromissos da tabela events, a mesma que o assessor usa no chat.

A tela agenda.html lê e escreve por aqui (app/routes/agenda.py); as tools
do assessor (app/tools/agenda.py) usam as mesmas funções de escrita, com o
cursor da transação do turno (só confirma depois do juiz). Assim um evento
marcado pela conversa aparece na tela, e um arrastado na tela é o que o
assessor encontra depois.

Horários: a tela fala em "relógio de parede" de Brasília, sem fuso
("2026-12-16T14:00"); o banco guarda timestamptz. A conversão fica aqui.

Dia inteiro: começa à meia-noite do primeiro dia e termina à meia-noite do
dia seguinte ao último (fim exclusivo, como no Google Agenda).

Cancelar não apaga: marca cancelado_em. A tela oferece "Desfazer", e quem
lê a agenda (query_events, o quadro do dia) ignora os cancelados.

Google Agenda: este módulo só marca o que mudou (google_pendente). Quem
leva para o Google, e traz de lá, é app/google_agenda.py.
"""
from __future__ import annotations

import threading
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from psycopg2.extras import RealDictCursor

from app.infra.db import get_conn

FUSO = ZoneInfo("America/Sao_Paulo")
CORES = ("azul", "verde", "roxo", "rosa", "laranja", "amarelo", "cinza")
DURACAO_PADRAO = timedelta(hours=1)    # evento sem fim ocupa 1 hora na tela
MAX_DIAS_NA_LEITURA = 100

# events nasceu no schema.sql sem estas colunas. Elas entram aqui, na
# primeira chamada, para o deploy não depender de alguém rodar SQL à mão.
_DDL = """
ALTER TABLE events ADD COLUMN IF NOT EXISTS dia_inteiro   BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE events ADD COLUMN IF NOT EXISTS cor           TEXT;
ALTER TABLE events ADD COLUMN IF NOT EXISTS origem        TEXT NOT NULL DEFAULT 'chat';
ALTER TABLE events ADD COLUMN IF NOT EXISTS atualizado_em TIMESTAMPTZ;
ALTER TABLE events ADD COLUMN IF NOT EXISTS cancelado_em  TIMESTAMPTZ;
ALTER TABLE events ADD COLUMN IF NOT EXISTS google_id     TEXT;
ALTER TABLE events ADD COLUMN IF NOT EXISTS google_pendente BOOLEAN NOT NULL DEFAULT FALSE;
"""
# google_id: a cópia do evento no Google Agenda. google_pendente: mudou aqui e
# ainda não foi para lá; toda escrita abaixo liga, e app/google_agenda.py
# desliga depois de empurrar (o evento inteiro, no estado em que estiver).
# Filtro para quem lê a agenda: cancelado não aparece.
ATIVO = "cancelado_em IS NULL"

_colunas_prontas = False
_trava = threading.Lock()


class EventoNaoEncontrado(Exception):
    pass


class EventoInvalido(ValueError):
    pass


def hoje() -> date:
    return datetime.now(FUSO).date()


def garantir_colunas() -> None:
    global _colunas_prontas
    if _colunas_prontas:
        return
    with _trava:
        if _colunas_prontas:
            return
        conn = get_conn()
        try:
            with conn, conn.cursor() as cur:
                cur.execute(_DDL)
        finally:
            conn.close()
        _colunas_prontas = True


# ---------------------------------------------------------------- horários

def para_banco(momento: datetime) -> datetime:
    """Relógio de parede de Brasília (sem fuso) -> datetime com fuso."""
    if momento.tzinfo is None:
        return momento.replace(tzinfo=FUSO)
    return momento


def _local(momento: datetime) -> datetime:
    return momento.astimezone(FUSO).replace(tzinfo=None)


def _texto(momento: datetime) -> str:
    return _local(momento).strftime("%Y-%m-%dT%H:%M")


def normalizar(inicio: datetime, fim: datetime | None, dia_inteiro: bool) -> tuple[datetime, datetime | None]:
    """Confere e ajusta o intervalo. Dia inteiro: de meia-noite a meia-noite
    (fim exclusivo; sem fim, um dia). Com hora: o fim, se houver, vem depois
    do início."""
    if dia_inteiro:
        primeiro = datetime.combine(_local(para_banco(inicio)).date(), time())
        ultimo = _local(para_banco(fim)).date() if fim else primeiro.date()
        # a tela manda o fim exclusivo (meia-noite do dia seguinte); se vier
        # um horário dentro do último dia, ele conta como incluído
        if fim and _local(para_banco(fim)).time() != time():
            ultimo += timedelta(days=1)
        fim_exclusivo = datetime.combine(max(ultimo, primeiro.date() + timedelta(days=1)), time())
        return para_banco(primeiro), para_banco(fim_exclusivo)
    inicio = para_banco(inicio)
    if fim is not None:
        fim = para_banco(fim)
        if fim <= inicio:
            raise EventoInvalido("O fim precisa ser depois do início.")
    return inicio, fim


# ---------------------------------------------------------------- leitura

_CAMPOS = """
    id, title, start_time, end_time, location, notes, source_text,
    dia_inteiro, cor, origem, recorded_at, atualizado_em, cancelado_em, google_id
"""


def evento(linha: dict) -> dict:
    """Uma linha de events no formato da tela."""
    inicio = linha["start_time"]
    fim = linha["end_time"]
    return {
        "id": linha["id"],
        "titulo": linha["title"],
        "inicio": _texto(inicio),
        "fim": _texto(fim) if fim else _texto(inicio + DURACAO_PADRAO),
        "sem_fim": fim is None,
        "dia_inteiro": bool(linha.get("dia_inteiro")),
        "local": linha.get("location"),
        "notas": linha.get("notes"),
        "cor": linha.get("cor") or "azul",
        "origem": linha.get("origem") or "chat",
        # o pedido original só interessa para o que veio da conversa
        "pedido": linha.get("source_text") if linha.get("origem", "chat") == "chat" else None,
        "criado_em": linha["recorded_at"].astimezone(FUSO).isoformat() if linha.get("recorded_at") else None,
        "google_id": linha.get("google_id"),
    }


def conferir_periodo(de: date, ate: date) -> None:
    if ate < de:
        raise EventoInvalido("O fim do período vem antes do início.")
    if (ate - de).days > MAX_DIAS_NA_LEITURA:
        raise EventoInvalido(f"Peça no máximo {MAX_DIAS_NA_LEITURA} dias de cada vez.")


def listar(de: date, ate: date) -> list[dict]:
    """Eventos que tocam os dias locais de `de` a `ate` (inclusive), em ordem."""
    conferir_periodo(de, ate)
    garantir_colunas()
    inicio = para_banco(datetime.combine(de, time()))
    fim = para_banco(datetime.combine(ate + timedelta(days=1), time()))
    conn = get_conn()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                f"""
                SELECT {_CAMPOS} FROM events
                WHERE {ATIVO}
                  AND start_time < %(fim)s
                  AND COALESCE(end_time, start_time + INTERVAL '1 hour') > %(inicio)s
                ORDER BY dia_inteiro DESC, start_time, id;
                """,
                {"inicio": inicio, "fim": fim},
            )
            linhas = cur.fetchall()
    finally:
        conn.close()
    return [evento(l) for l in linhas]


def ler(cur, evento_id: int, incluir_cancelado: bool = False) -> dict:
    filtro = "" if incluir_cancelado else f"AND {ATIVO}"
    cur.execute(f"SELECT {_CAMPOS} FROM events WHERE id = %s {filtro};", (evento_id,))
    linha = cur.fetchone()
    if not linha:
        raise EventoNaoEncontrado(evento_id)
    return linha


# ---------------------------------------------------------------- escrita
# O núcleo recebe o cursor (RealDictCursor): a tela usa o seu, que confirma
# na hora; o assessor usa o da transação do turno.

def inserir(cur, dados: dict, origem: str = "agenda") -> dict:
    """dados: titulo, inicio, fim, dia_inteiro, local, notas, cor, source_text."""
    inicio, fim = normalizar(dados["inicio"], dados.get("fim"), bool(dados.get("dia_inteiro")))
    cur.execute(
        f"""
        INSERT INTO events (title, start_time, end_time, location, notes, source_text,
                            dia_inteiro, cor, origem, google_pendente)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
        RETURNING {_CAMPOS};
        """,
        (dados["titulo"].strip(), inicio, fim, dados.get("local"), dados.get("notas"),
         dados.get("source_text") or "Criado na tela da agenda",
         bool(dados.get("dia_inteiro")), dados.get("cor"), origem),
    )
    return evento(cur.fetchone())


_COLUNA = {"titulo": "title", "local": "location", "notas": "notes", "cor": "cor"}


def atualizar(cur, evento_id: int, mudancas: dict) -> dict:
    """mudancas: qualquer um de titulo, inicio, fim, dia_inteiro, local, notas,
    cor. O intervalo é conferido junto com o que já está gravado."""
    atual = ler(cur, evento_id)
    sets, valores = [], []
    if {"inicio", "fim", "dia_inteiro"} & mudancas.keys():
        dia_inteiro = bool(mudancas.get("dia_inteiro", atual["dia_inteiro"]))
        inicio = mudancas.get("inicio") or atual["start_time"]
        fim = mudancas["fim"] if "fim" in mudancas else atual["end_time"]
        if "inicio" in mudancas and "fim" not in mudancas and atual["end_time"] is not None:
            # mudou só o início: o evento anda inteiro, com a mesma duração
            fim = para_banco(inicio) + (atual["end_time"] - atual["start_time"])
        inicio, fim = normalizar(inicio, fim, dia_inteiro)
        sets += ["start_time = %s", "end_time = %s", "dia_inteiro = %s"]
        valores += [inicio, fim, dia_inteiro]
    for campo, coluna in _COLUNA.items():
        if campo in mudancas:
            valor = mudancas[campo]
            if campo == "titulo":
                valor = (valor or "").strip()
                if not valor:
                    raise EventoInvalido("O evento precisa de um título.")
            sets.append(f"{coluna} = %s")
            valores.append(valor)
    if not sets:
        return evento(atual)
    sets += ["atualizado_em = NOW()", "google_pendente = TRUE"]
    cur.execute(
        f"UPDATE events SET {', '.join(sets)} WHERE id = %s RETURNING {_CAMPOS};",
        (*valores, evento_id),
    )
    return evento(cur.fetchone())


def cancelar(cur, evento_id: int) -> dict:
    ler(cur, evento_id)
    cur.execute(
        f"UPDATE events SET cancelado_em = NOW(), atualizado_em = NOW(), google_pendente = TRUE"
        f" WHERE id = %s RETURNING {_CAMPOS};",
        (evento_id,),
    )
    return evento(cur.fetchone())


def restaurar(cur, evento_id: int) -> dict:
    ler(cur, evento_id, incluir_cancelado=True)
    cur.execute(
        f"UPDATE events SET cancelado_em = NULL, atualizado_em = NOW(), google_pendente = TRUE"
        f" WHERE id = %s RETURNING {_CAMPOS};",
        (evento_id,),
    )
    return evento(cur.fetchone())


# ---------------------------------------------------------------- tela
# A tela grava na hora: conexão própria, commit ao sair do with.

def _na_tela(funcao, *args):
    garantir_colunas()
    conn = get_conn()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            return funcao(cur, *args)
    finally:
        conn.close()


def criar_pela_tela(dados: dict) -> dict:
    return _na_tela(inserir, dados)


def editar_pela_tela(evento_id: int, mudancas: dict) -> dict:
    return _na_tela(atualizar, evento_id, mudancas)


def cancelar_pela_tela(evento_id: int) -> dict:
    return _na_tela(cancelar, evento_id)


def restaurar_pela_tela(evento_id: int) -> dict:
    return _na_tela(restaurar, evento_id)
