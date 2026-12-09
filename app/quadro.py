"""
O quadro do dia (tela /quadro.html): cartões em colunas, no estilo kanban,
mais o horário do ponto. Fica no mesmo Postgres da agenda (tabela events).

Como um cartão aparece num dia:
  - pendente (fora de "feito"): do dia dele em diante, até ser concluído.
    É o que passaria de um dia para o outro numa lousa: o que não terminou
    continua lá, marcado "desde dd/mm".
  - feito: só no dia em que foi concluído.

As escritas daqui são do próprio usuário, pela tela, e por isso não passam
pela transação do turno nem pelo juiz (ver TransacaoTurno em app/infra/db.py):
cada chamada confirma o que fez. As do assessor (app/tools/quadro.py) usam as
mesmas consultas, mas dentro da transação do turno.
"""

import threading
from contextlib import contextmanager
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from psycopg2.extras import RealDictCursor

from app import agenda, google_agenda
from app.infra.db import get_conn

FUSO = ZoneInfo("America/Sao_Paulo")
COLUNAS = ("a_fazer", "fazendo", "aguardando", "feito")
ETIQUETAS = ("trabalho", "estudo", "pessoal")

# O mesmo texto está no schema.sql. Repetido aqui para o deploy não depender
# de alguém rodar o SQL à mão: a primeira chamada cria as tabelas.
_DDL = f"""
CREATE TABLE IF NOT EXISTS quadro_cartoes (
  id            BIGSERIAL PRIMARY KEY,
  titulo        TEXT NOT NULL,
  notas         TEXT,
  coluna        TEXT NOT NULL DEFAULT 'a_fazer'
                CHECK (coluna IN ({", ".join(f"'{c}'" for c in COLUNAS)})),
  etiqueta      TEXT CHECK (etiqueta IN ({", ".join(f"'{e}'" for e in ETIQUETAS)})),
  horario       TIME,
  dia           DATE NOT NULL,
  posicao       DOUBLE PRECISION NOT NULL DEFAULT 0,
  concluido_em  TIMESTAMPTZ,
  criado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_quadro_cartoes_dia ON quadro_cartoes (dia);
CREATE INDEX IF NOT EXISTS idx_quadro_cartoes_coluna ON quadro_cartoes (coluna, posicao);

CREATE TABLE IF NOT EXISTS quadro_ponto (
  dia           DATE PRIMARY KEY,
  entrada       TIME NOT NULL,
  registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

_CAMPOS = "id, titulo, notas, coluna, etiqueta, horario, dia, posicao, concluido_em"

# Quando um cartão entra em "feito", a hora da conclusão decide em que dia
# ele aparece. Concluído olhando o dia de hoje: agora. Olhando outro dia
# (pôr em dia a lousa de ontem): meio-dia daquele dia, para ele ficar lá.
_CONCLUSAO = """
    CASE
      WHEN %(dia_vista)s::date = (NOW() AT TIME ZONE 'America/Sao_Paulo')::date THEN NOW()
      ELSE (%(dia_vista)s::date + TIME '12:00') AT TIME ZONE 'America/Sao_Paulo'
    END
"""

_tabelas_prontas = False
_trava_tabelas = threading.Lock()


class CartaoNaoEncontrado(LookupError):
    pass


def hoje() -> date:
    return datetime.now(FUSO).date()


def garantir_tabelas() -> None:
    global _tabelas_prontas
    if _tabelas_prontas:
        return
    with _trava_tabelas:
        if _tabelas_prontas:
            return
        conn = get_conn()
        try:
            with conn, conn.cursor() as cur:
                cur.execute(_DDL)
        finally:
            conn.close()
        _tabelas_prontas = True


@contextmanager
def _cursor():
    """Cursor de dicionários numa transação: confirma ao sair sem erro."""
    garantir_tabelas()
    conn = get_conn()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            yield cur
    finally:
        conn.close()


def _hhmm(valor: time | None) -> str | None:
    return valor.strftime("%H:%M") if valor else None


def _cartao(linha: dict) -> dict:
    return {
        "id": linha["id"],
        "titulo": linha["titulo"],
        "notas": linha["notas"],
        "coluna": linha["coluna"],
        "etiqueta": linha["etiqueta"],
        "horario": _hhmm(linha["horario"]),
        "dia": linha["dia"].isoformat(),
        "posicao": linha["posicao"],
        "concluido_em": linha["concluido_em"].isoformat() if linha["concluido_em"] else None,
    }


# ---------------------------------------------------------------- leitura

def ler_dia(dia: date) -> dict:
    """Cartões e ponto do dia. Os compromissos vêm à parte (compromissos_do_dia),
    para uma falha na agenda não esconder o quadro."""
    with _cursor() as cur:
        cur.execute(
            f"""
            SELECT {_CAMPOS}
            FROM quadro_cartoes
            WHERE (coluna <> 'feito' AND dia <= %(dia)s)
               OR (coluna = 'feito'
                   AND (concluido_em AT TIME ZONE 'America/Sao_Paulo')::date = %(dia)s)
            ORDER BY posicao, id;
            """,
            {"dia": dia},
        )
        cartoes = [_cartao(linha) for linha in cur.fetchall()]
        cur.execute("SELECT entrada FROM quadro_ponto WHERE dia = %s;", (dia,))
        ponto = cur.fetchone()
    return {"cartoes": cartoes, "ponto": _hhmm(ponto["entrada"]) if ponto else None}


def compromissos_do_dia(dia: date) -> list[dict]:
    """Eventos da agenda (tabela events, a mesma do chat) no dia local, mais os
    do Google Agenda se estiver conectado. Cancelados ficam de fora; os de dia
    inteiro vêm primeiro, sem hora."""
    agenda.garantir_colunas()
    leitura = google_agenda.iniciar_leitura(dia, dia)
    conn = get_conn()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, title, start_time, end_time, location, dia_inteiro, google_id
                FROM events
                WHERE cancelado_em IS NULL
                  AND start_time < ((%(dia)s::date + 1) AT TIME ZONE 'America/Sao_Paulo')
                  AND COALESCE(end_time, start_time + INTERVAL '1 hour')
                      > (%(dia)s::date AT TIME ZONE 'America/Sao_Paulo')
                ORDER BY dia_inteiro DESC, start_time;
                """,
                {"dia": dia},
            )
            linhas = cur.fetchall()
    finally:
        conn.close()
    locais = [
        {
            "id": linha["id"],
            "titulo": linha["title"],
            "inicio": "Dia todo" if linha["dia_inteiro"] else _hhmm(linha["start_time"].astimezone(FUSO).time()),
            "fim": None if linha["dia_inteiro"] or not linha["end_time"] else _hhmm(linha["end_time"].astimezone(FUSO).time()),
            "local": linha["location"],
        }
        for linha in linhas
    ]
    # Google: fora do ar não derruba o quadro (a agenda daqui continua)
    do_google, _ = google_agenda.terminar_leitura(leitura, espera=6.0)
    copias = {linha["google_id"] for linha in linhas if linha["google_id"]}
    iguais = {(c["titulo"].strip().lower(), c["inicio"]) for c in locais}
    extras = []
    for ev in do_google:
        inicio = "Dia todo" if ev["dia_inteiro"] else ev["inicio"][11:16]
        if ev["google_id"] in copias or (ev["titulo"].strip().lower(), inicio) in iguais:
            continue
        extras.append({
            "id": ev["id"], "titulo": ev["titulo"], "inicio": inicio,
            "fim": None if ev["dia_inteiro"] or ev["sem_fim"] or ev["fim"][:10] != ev["inicio"][:10] else ev["fim"][11:16],
            "local": ev["local"], "google": True,
        })
    if not extras:
        return locais
    return sorted(locais + extras, key=lambda c: (c["inicio"] != "Dia todo", c["inicio"]))


# ---------------------------------------------------------------- escritas
# O núcleo de cada escrita recebe o cursor: a tela usa o seu (_cursor, que
# confirma na hora) e o assessor usa o da transação do turno, que só confirma
# depois do juiz (app/tools/quadro.py).

def inserir_cartao(cur, dados: dict) -> dict:
    """Entra no fim da coluna. dados: titulo, coluna, etiqueta, horario, notas, dia."""
    cur.execute(
        f"""
        INSERT INTO quadro_cartoes (titulo, notas, coluna, etiqueta, horario, dia, posicao, concluido_em)
        VALUES (
          %(titulo)s, %(notas)s, %(coluna)s, %(etiqueta)s, %(horario)s, %(dia)s,
          COALESCE((SELECT MAX(posicao) FROM quadro_cartoes WHERE coluna = %(coluna)s), 0) + 1,
          CASE WHEN %(coluna)s = 'feito' THEN {_CONCLUSAO} END
        )
        RETURNING {_CAMPOS};
        """,
        {**dados, "dia_vista": dados["dia"]},
    )
    return _cartao(cur.fetchone())


def mudar_coluna(cur, cartao_id: int, coluna: str, ordem: list[int] | None, dia_vista: date) -> dict:
    """Põe o cartão na coluna.

    ordem: ids da coluna de destino, de cima para baixo, como a tela mostra
    depois de soltar o cartão. Cartões que a tela não mostra (feitos de outro
    dia) mantêm a posição que tinham. Sem ordem (o assessor), o cartão vai
    para o topo de "feito" ou para o fim das outras colunas.
    """
    # No SET, "coluna" e "concluido_em" à direita são os valores antigos.
    cur.execute(
        f"""
        UPDATE quadro_cartoes SET
          concluido_em = CASE
            WHEN %(coluna)s <> 'feito' THEN NULL
            WHEN coluna = 'feito' THEN concluido_em
            ELSE {_CONCLUSAO}
          END,
          posicao = CASE
            WHEN %(com_ordem)s OR coluna = %(coluna)s THEN posicao
            WHEN %(coluna)s = 'feito' THEN
              (SELECT COALESCE(MIN(posicao), 1) - 1 FROM quadro_cartoes WHERE coluna = 'feito')
            ELSE
              (SELECT COALESCE(MAX(posicao), 0) + 1 FROM quadro_cartoes WHERE coluna = %(coluna)s)
          END,
          coluna = %(coluna)s,
          atualizado_em = NOW()
        WHERE id = %(id)s
        RETURNING id;
        """,
        {"id": cartao_id, "coluna": coluna, "dia_vista": dia_vista, "com_ordem": bool(ordem)},
    )
    if not cur.fetchone():
        raise CartaoNaoEncontrado(cartao_id)
    if ordem:
        cur.execute(
            """
            UPDATE quadro_cartoes AS c SET posicao = o.pos
            FROM unnest(%s::bigint[]) WITH ORDINALITY AS o(id, pos)
            WHERE c.id = o.id AND c.coluna = %s;
            """,
            (ordem, coluna),
        )
    cur.execute(f"SELECT {_CAMPOS} FROM quadro_cartoes WHERE id = %s;", (cartao_id,))
    return _cartao(cur.fetchone())


def gravar_ponto(cur, dia: date, entrada: time | None) -> str:
    """Grava o horário do ponto do dia. Sem horário, vale o de agora."""
    cur.execute(
        """
        INSERT INTO quadro_ponto (dia, entrada)
        VALUES (
          %(dia)s,
          COALESCE(%(entrada)s::time,
                   date_trunc('minute', NOW() AT TIME ZONE 'America/Sao_Paulo')::time)
        )
        ON CONFLICT (dia) DO UPDATE
          SET entrada = EXCLUDED.entrada, registrado_em = NOW()
        RETURNING entrada;
        """,
        {"dia": dia, "entrada": entrada},
    )
    return _hhmm(cur.fetchone()["entrada"])


# ---------------------------------------------------------------- pela tela

def criar_cartao(dados: dict) -> dict:
    with _cursor() as cur:
        return inserir_cartao(cur, dados)


def editar_cartao(cartao_id: int, mudancas: dict) -> dict:
    """Troca só os campos enviados (titulo, notas, etiqueta, horario, dia).
    A coluna muda por mover_cartao, que cuida da ordem e da conclusão."""
    permitidos = {k: v for k, v in mudancas.items() if k in {"titulo", "notas", "etiqueta", "horario", "dia"}}
    with _cursor() as cur:
        if permitidos:
            # Os nomes de coluna vêm da lista fixa acima, nunca da requisição.
            atribuicoes = ", ".join(f"{campo} = %({campo})s" for campo in permitidos)
            cur.execute(
                f"""
                UPDATE quadro_cartoes SET {atribuicoes}, atualizado_em = NOW()
                WHERE id = %(id)s
                RETURNING {_CAMPOS};
                """,
                {**permitidos, "id": cartao_id},
            )
        else:
            cur.execute(f"SELECT {_CAMPOS} FROM quadro_cartoes WHERE id = %s;", (cartao_id,))
        linha = cur.fetchone()
    if not linha:
        raise CartaoNaoEncontrado(cartao_id)
    return _cartao(linha)


def mover_cartao(cartao_id: int, coluna: str, ordem: list[int], dia_vista: date) -> dict:
    with _cursor() as cur:
        return mudar_coluna(cur, cartao_id, coluna, ordem, dia_vista)


def excluir_cartao(cartao_id: int) -> None:
    with _cursor() as cur:
        cur.execute("DELETE FROM quadro_cartoes WHERE id = %s RETURNING id;", (cartao_id,))
        if not cur.fetchone():
            raise CartaoNaoEncontrado(cartao_id)


def registrar_ponto(dia: date, entrada: time | None) -> str:
    with _cursor() as cur:
        return gravar_ponto(cur, dia, entrada)


def apagar_ponto(dia: date) -> None:
    with _cursor() as cur:
        cur.execute("DELETE FROM quadro_ponto WHERE dia = %s;", (dia,))
