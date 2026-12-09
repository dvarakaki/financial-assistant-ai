"""
Metas de economia: juntar dinheiro para algo ("um celular de R$ 3.500").

Uma meta tem o valor alvo e, se o usuário quiser, um prazo e/ou quanto ele
pretende guardar por mês. Cada vez que ele separa (ou tira) dinheiro, isso
vira um aporte. O guardado é a soma dos aportes.

Guardar dinheiro numa meta NÃO é gasto: os aportes não entram em
transactions e não mexem no saldo. A meta só acompanha quanto daquele
dinheiro já está reservado.

As contas (quanto falta, quanto por mês, em quantos meses) ficam aqui, em
Python, e não com o modelo: elas vão para a resposta, e o juiz só aceita
números que estejam na evidência do turno.

Mesmo Postgres de transactions e events. As escritas vêm das tools do
assessor (app/tools/metas.py), dentro da transação do turno: só ficam se o
juiz aprovar a resposta.
"""

import threading
from datetime import date, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from app.infra.db import get_conn

FUSO = ZoneInfo("America/Sao_Paulo")
STATUS = ("ativa", "concluida", "cancelada")
# Quando a meta não tem prazo nem aporte mensal, o plano mostra quanto daria
# por mês nestes prazos, para o usuário escolher um ritmo.
MESES_SIMULADOS = (3, 6, 10, 12)

# O mesmo texto está no schema.sql. Repetido aqui para o deploy não depender
# de alguém rodar o SQL à mão: a primeira chamada cria as tabelas.
_DDL = f"""
CREATE TABLE IF NOT EXISTS metas (
  id            BIGSERIAL PRIMARY KEY,
  titulo        TEXT NOT NULL,
  valor_alvo    NUMERIC(12,2) NOT NULL CHECK (valor_alvo > 0),
  prazo         DATE,
  aporte_mensal NUMERIC(12,2) CHECK (aporte_mensal IS NULL OR aporte_mensal > 0),
  status        TEXT NOT NULL DEFAULT 'ativa'
                CHECK (status IN ({", ".join(f"'{s}'" for s in STATUS)})),
  source_text   TEXT,
  criada_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  atualizada_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  encerrada_em  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_metas_status ON metas (status);

CREATE TABLE IF NOT EXISTS metas_aportes (
  id          BIGSERIAL PRIMARY KEY,
  meta_id     BIGINT NOT NULL REFERENCES metas(id) ON DELETE CASCADE,
  valor       NUMERIC(12,2) NOT NULL CHECK (valor <> 0),
  nota        TEXT,
  source_text TEXT,
  feito_em    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_metas_aportes_meta ON metas_aportes (meta_id, feito_em);
"""

_tabelas_prontas = False
_trava_tabelas = threading.Lock()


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


# ---------------------------------------------------------------- contas

_CENTAVO = Decimal("0.01")


def _dinheiro(valor) -> Decimal:
    return Decimal(str(valor)).quantize(_CENTAVO, rounding=ROUND_HALF_UP)


def _por_mes(falta: Decimal, meses: int) -> Decimal:
    """Arredonda para cima: guardando esse valor todo mês, a meta fecha."""
    return (falta / meses).quantize(_CENTAVO, rounding=ROUND_CEILING)


def _somar_meses(dia: date, meses: int) -> tuple[int, int]:
    total = dia.year * 12 + (dia.month - 1) + meses
    return total // 12, total % 12 + 1


def ultimo_dia_do_mes(ano: int, mes: int) -> date:
    ano_seg, mes_seg = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return date(ano_seg, mes_seg, 1) - timedelta(days=1)


def prazo_em_meses(meses: int, a_partir_de: date | None = None) -> date:
    """"Em 10 meses": último dia do 10º mês, contando o mês atual como o
    primeiro (de 08/12 a 30/09 do ano seguinte cabem 10 depósitos mensais).
    meses_ate_o_prazo() devolve o mesmo N para essa data."""
    if meses < 1:
        raise ValueError("o prazo precisa ter pelo menos 1 mês")
    ano, mes = _somar_meses(a_partir_de or hoje(), meses - 1)
    return ultimo_dia_do_mes(ano, mes)


def meses_ate_o_prazo(prazo: date, a_partir_de: date) -> int:
    """Quantos depósitos mensais cabem de hoje até o prazo, contando o mês
    atual. Prazo vencido: 0."""
    if prazo < a_partir_de:
        return 0
    meses = (prazo.year - a_partir_de.year) * 12 + (prazo.month - a_partir_de.month)
    if prazo.day >= a_partir_de.day:
        meses += 1
    return max(meses, 1)


def plano(
    valor_alvo,
    guardado,
    prazo: date | None = None,
    aporte_mensal=None,
    a_partir_de: date | None = None,
) -> dict:
    """Situação da meta e o caminho até ela, com os números já prontos para
    a resposta: falta, percentual, quanto por mês para cumprir o prazo,
    em quantos meses com o aporte combinado e, sem nenhum dos dois, algumas
    simulações de ritmo."""
    a_partir_de = a_partir_de or hoje()
    alvo = _dinheiro(valor_alvo)
    ja = _dinheiro(guardado or 0)
    falta = max(alvo - ja, Decimal("0"))
    percentual = min(ja / alvo * 100, Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

    saida: dict = {
        "valor_alvo": float(alvo),
        "guardado": float(ja),
        "falta": float(falta),
        "percentual": float(percentual),
        "atingida": falta == 0,
    }

    if prazo:
        meses = meses_ate_o_prazo(prazo, a_partir_de)
        saida["prazo"] = prazo.isoformat()
        saida["meses_ate_o_prazo"] = meses
        if meses == 0:
            saida["prazo_vencido"] = True
        elif falta > 0:
            saida["por_mes_para_cumprir_o_prazo"] = float(_por_mes(falta, meses))

    if aporte_mensal:
        aporte = _dinheiro(aporte_mensal)
        saida["aporte_mensal"] = float(aporte)
        if falta > 0:
            meses_necessarios = int((falta / aporte).to_integral_value(rounding=ROUND_CEILING))
            ano, mes = _somar_meses(a_partir_de, meses_necessarios - 1)
            saida["meses_com_o_aporte_mensal"] = meses_necessarios
            saida["previsao_com_o_aporte_mensal"] = f"{ano:04d}-{mes:02d}"
            if prazo and saida.get("meses_ate_o_prazo"):
                saida["aporte_mensal_cumpre_o_prazo"] = meses_necessarios <= saida["meses_ate_o_prazo"]

    if not prazo and not aporte_mensal and falta > 0:
        saida["simulacoes"] = [
            {"meses": m, "por_mes": float(_por_mes(falta, m))} for m in MESES_SIMULADOS
        ]
    return saida


# ---------------------------------------------------------------- leitura

_CAMPOS = """
    m.id, m.titulo, m.valor_alvo, m.prazo, m.aporte_mensal, m.status,
    m.criada_em, m.encerrada_em,
    COALESCE((SELECT SUM(a.valor) FROM metas_aportes a WHERE a.meta_id = m.id), 0) AS guardado,
    (SELECT MAX(a.feito_em) FROM metas_aportes a WHERE a.meta_id = m.id) AS ultimo_aporte_em
"""


def descrever(linha: dict, a_partir_de: date | None = None) -> dict:
    """Uma linha de metas (com guardado) no formato das tools: dados e plano."""
    return {
        "id": linha["id"],
        "titulo": linha["titulo"],
        "status": linha["status"],
        "criada_em": linha["criada_em"].astimezone(FUSO).date().isoformat(),
        "ultimo_aporte_em": (
            linha["ultimo_aporte_em"].astimezone(FUSO).date().isoformat()
            if linha.get("ultimo_aporte_em") else None
        ),
        **plano(linha["valor_alvo"], linha["guardado"], linha["prazo"],
                linha["aporte_mensal"], a_partir_de),
    }


def ler_meta(cur, meta_id: int) -> dict | None:
    cur.execute(f"SELECT {_CAMPOS} FROM metas m WHERE m.id = %s;", (meta_id,))
    return cur.fetchone()


def listar(cur, incluir_encerradas: bool = False) -> list[dict]:
    filtro = "" if incluir_encerradas else "WHERE m.status = 'ativa'"
    cur.execute(f"SELECT {_CAMPOS} FROM metas m {filtro} ORDER BY m.status = 'ativa' DESC, m.criada_em;")
    return cur.fetchall()


def listar_do_painel(cur, de: date, ate: date) -> list[dict]:
    """Para o painel do mês: as metas ativas e as concluídas entre de e ate
    (dias locais), cada uma com o que foi guardado nesse intervalo
    (guardado_no_periodo; tirar dinheiro conta negativo)."""
    cur.execute(
        f"""
        SELECT {_CAMPOS},
               COALESCE((SELECT SUM(a.valor) FROM metas_aportes a
                         WHERE a.meta_id = m.id
                           AND (a.feito_em AT TIME ZONE 'America/Sao_Paulo')::date BETWEEN %s AND %s), 0)
                 AS guardado_no_periodo
        FROM metas m
        WHERE m.status = 'ativa'
           OR (m.status = 'concluida'
               AND (m.encerrada_em AT TIME ZONE 'America/Sao_Paulo')::date BETWEEN %s AND %s)
        ORDER BY m.status = 'ativa' DESC, m.criada_em;
        """,
        (de, ate, de, ate),
    )
    return cur.fetchall()


def procurar(cur, nome: str) -> list[dict]:
    """Metas ativas cujo título contém o nome (sem diferenciar maiúsculas)."""
    cur.execute(
        f"SELECT {_CAMPOS} FROM metas m WHERE m.status = 'ativa' AND m.titulo ILIKE %s ORDER BY m.criada_em;",
        (f"%{nome.strip()}%",),
    )
    return cur.fetchall()


# ---------------------------------------------------------------- escrita
# Recebem o cursor de quem chama: as tools passam o da transação do turno.

def criar(cur, titulo: str, valor_alvo, prazo: date | None, aporte_mensal, source_text: str | None) -> int:
    cur.execute(
        """
        INSERT INTO metas (titulo, valor_alvo, prazo, aporte_mensal, source_text)
        VALUES (%s, %s, %s, %s, %s) RETURNING id;
        """,
        (titulo.strip(), _dinheiro(valor_alvo), prazo,
         _dinheiro(aporte_mensal) if aporte_mensal else None, source_text),
    )
    return cur.fetchone()["id"]


def aportar(cur, meta_id: int, valor, nota: str | None, source_text: str | None) -> int:
    cur.execute(
        """
        INSERT INTO metas_aportes (meta_id, valor, nota, source_text)
        VALUES (%s, %s, %s, %s) RETURNING id;
        """,
        (meta_id, _dinheiro(valor), nota, source_text),
    )
    aporte_id = cur.fetchone()["id"]
    cur.execute("UPDATE metas SET atualizada_em = NOW() WHERE id = %s;", (meta_id,))
    return aporte_id


def atualizar(cur, meta_id: int, campos: dict) -> None:
    """campos: titulo, valor_alvo, prazo, aporte_mensal e/ou status, já
    validados. Status concluida/cancelada marca encerrada_em; ativa limpa."""
    if not campos:
        return
    sets, valores = [], []
    for nome, valor in campos.items():
        if nome in ("valor_alvo", "aporte_mensal") and valor is not None:
            valor = _dinheiro(valor)
        sets.append(f"{nome} = %s")
        valores.append(valor)
    if "status" in campos:
        sets.append("encerrada_em = CASE WHEN %s = 'ativa' THEN NULL ELSE NOW() END")
        valores.append(campos["status"])
    sets.append("atualizada_em = NOW()")
    cur.execute(f"UPDATE metas SET {', '.join(sets)} WHERE id = %s;", (*valores, meta_id))
