import contextvars
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Optional, List

from langchain.tools import tool
from langchain_core.runnables import RunnableConfig
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, ConfigDict, Field

from app import agenda, google_agenda

# A conexão com o Postgres agora vem de um lugar só (antes era uma get_conn()
# local, idêntica à de financeiro.py). A escrita usa a transação do turno, que
# só é confirmada depois do juiz — ver TransacaoTurno em app/infra/db.py.
from app.infra.db import get_conn, transacao_do_turno

_DIAS_DA_SEMANA = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
                   "sexta-feira", "sábado", "domingo"]


class AddEventArgs(BaseModel):
    title: str = Field(..., description="Título do evento.")
    source_text: str = Field(..., description="Texto original do usuário.")
    start_time: str = Field(..., description="Início em ISO 8601 com fuso (ex.: '2026-06-10T14:00:00-03:00').")
    end_time: Optional[str] = Field(default=None, description="Fim em ISO 8601 com fuso.")
    location: Optional[str] = Field(default=None, description="Local (ex.: 'Sala 3', 'Zoom').")
    notes: Optional[str] = Field(default=None, description="Observações.")


@tool("add_event", args_schema=AddEventArgs)
def add_event(
    title: str,
    source_text: str,
    start_time: str,
    end_time: Optional[str] = None,
    location: Optional[str] = None,
    notes: Optional[str] = None,
    config: RunnableConfig = None,
) -> dict:
    """Insere um evento/compromisso na agenda (tabela events) do banco de dados Postgres."""
    try:
        dados = {
            "titulo": title, "inicio": _momento(start_time),
            "fim": _momento(end_time) if end_time else None,
            "local": location, "notas": notes, "source_text": source_text,
        }
    except ValueError:
        return {"status": "error", "message": "Data ou hora inválida: use ISO 8601 com fuso (2026-09-24T15:00:00-03:00)."}
    try:
        agenda.garantir_colunas()
        turno = transacao_do_turno(config)
        with turno.escrita(cursor_factory=RealDictCursor) as cur:
            novo = agenda.inserir(cur, dados, origem="chat")
        # a cópia no Google Agenda só sai se o juiz aprovar o turno
        turno.ao_confirmar(google_agenda.agendar)
    except agenda.EventoInvalido as e:
        return {"status": "error", "message": str(e)}
    except Exception as e:
        print(f"[agenda] add_event falhou: {type(e).__name__}: {e}")
        return {"status": "error", "message": "Não foi possível registrar o evento no momento."}
    return {
        "status": "ok",
        "id": novo["id"],
        "title": novo["titulo"],
        "start_time": _com_fuso(novo["inicio"]),
        "end_time": None if novo["sem_fim"] else _com_fuso(novo["fim"]),
    }


def _brasilia(momento: datetime) -> str:
    """Horário do banco no relógio de Brasília, com o fuso: o que o modelo
    lê é o que ele repete e manda de volta em alterar_evento."""
    return momento.astimezone(agenda.FUSO).isoformat(timespec="minutes")


def _com_fuso(texto_local: str) -> str:
    """"2026-12-16T14:00" (como app.agenda devolve) -> "2026-12-16T14:00-03:00"."""
    return _brasilia(agenda.para_banco(datetime.fromisoformat(texto_local)))


def _resumo(ev: dict) -> dict:
    return {"titulo": ev["titulo"], "inicio": _com_fuso(ev["inicio"]),
            "fim": None if ev["sem_fim"] else _com_fuso(ev["fim"]), "local": ev["local"]}


def _momento(texto: str) -> datetime:
    """ISO 8601 do modelo ("2026-09-24T15:00:00-03:00", às vezes com Z)."""
    return datetime.fromisoformat(str(texto).strip().replace("Z", "+00:00"))


_pool_google = ThreadPoolExecutor(max_workers=2, thread_name_prefix="agenda-google")


def _ler_google(de: Optional[date], ate: Optional[date], texto: Optional[str], limite: int):
    """Começa a ler o Google em paralelo com o banco. Sem datas (busca por
    texto), olha de 30 dias atrás até um ano à frente."""
    hoje = agenda.hoje()
    de = de or (hoje - timedelta(days=30))
    ate = ate or (de + timedelta(days=365) if not texto or de > hoje else hoje + timedelta(days=365))
    if ate < de:
        return None
    # copy_context: a thread do pool não herda a conta do turno sozinha.
    return _pool_google.submit(contextvars.copy_context().run, google_agenda.buscar, de, ate, texto, limite)


#############
# NOVA TOOL #
#############
class QueryEventsArgs(BaseModel):
    text: Optional[str] = Field(default=None, description="Busca no título, local ou notas (ex.: 'dentista').")
    date_local: Optional[str] = Field(default=None, description="Um dia (YYYY-MM-DD).")
    date_from_local: Optional[str] = Field(default=None, description="Primeiro dia (YYYY-MM-DD), inclusive.")
    date_to_local: Optional[str] = Field(default=None, description="Último dia (YYYY-MM-DD), inclusive.")
    limit: int = Field(default=20, ge=1, le=200)


@tool("query_events", args_schema=QueryEventsArgs)
def query_events(
    text: Optional[str] = None,
    date_local: Optional[str] = None,
    date_from_local: Optional[str] = None,
    date_to_local: Optional[str] = None,
    limit: int = 20,
) -> dict:
    """Consulta eventos ativos da agenda por texto e/ou datas locais, em ordem
    cronológica, com os do Google Agenda (id "g:..."). Horários em Brasília. Use
    ANTES de confirmar disponibilidade, conflito, remarcar ou cancelar (o id vem daqui)."""
    if date_local and (date_from_local or date_to_local):
        return {"status": "error", "message": "Use date_local OU (date_from_local/date_to_local), não ambos."}
    try:
        de = date.fromisoformat((date_local or date_from_local)[:10]) if (date_local or date_from_local) else None
        ate = date.fromisoformat((date_local or date_to_local)[:10]) if (date_local or date_to_local) else None
    except ValueError:
        return {"status": "error", "message": "Datas em YYYY-MM-DD."}
    google = _ler_google(de, ate, text, limit)
    try:
        agenda.garantir_colunas()
        conn = get_conn()
    except Exception as e:
        print(f"[agenda] query_events sem banco: {type(e).__name__}: {e}")
        return {"status": "error", "message": "Não foi possível consultar a agenda no momento."}
    cur = conn.cursor()
    try:
        where_sql = f"WHERE e.{agenda.ATIVO}"
        params: dict = {"limit": limit}

        if text:
            where_sql += (
                " AND (e.title ILIKE %(text_like)s"
                " OR e.location ILIKE %(text_like)s"
                " OR e.notes ILIKE %(text_like)s"
                " OR e.source_text ILIKE %(text_like)s)"
            )
            params["text_like"] = f"%{text}%"

        if date_local:
            where_sql += (
                " AND e.start_time >= (%(date_local)s::date AT TIME ZONE 'America/Sao_Paulo')"
                " AND e.start_time < ((%(date_local)s::date + INTERVAL '1 day') AT TIME ZONE 'America/Sao_Paulo')"
            )
            params["date_local"] = date_local
        else:
            if date_from_local:
                where_sql += " AND e.start_time >= (%(date_from)s::date AT TIME ZONE 'America/Sao_Paulo')"
                params["date_from"] = date_from_local
            if date_to_local:
                where_sql += " AND e.start_time < ((%(date_to)s::date + INTERVAL '1 day') AT TIME ZONE 'America/Sao_Paulo')"
                params["date_to"] = date_to_local

        sql = f"""
            SELECT
                e.id,
                e.title,
                e.start_time,
                e.end_time,
                e.location,
                e.notes,
                e.source_text,
                e.recorded_at,
                e.dia_inteiro,
                e.google_id
            FROM events e
            {where_sql}
            ORDER BY e.start_time ASC
            LIMIT %(limit)s;
        """
        cur.execute(sql, params)
        rows = cur.fetchall()

        results: List[dict] = []
        copias = {r[9] for r in rows if r[9]}
        for r in rows:
            results.append({
                "id": r[0],
                "title": r[1],
                "start_time": _brasilia(r[2]),
                "end_time": _brasilia(r[3]) if r[3] else None,
                "location": r[4],
                "notes": r[5],
                "source_text": r[6],
                "recorded_at": str(r[7]),
                **({"dia_inteiro": True} if r[8] else {}),
            })

        aviso_google = None
        try:
            do_google = google.result(timeout=12) if google else None
        except google_agenda.GoogleErro as e:
            do_google, aviso_google = None, str(e)
        except Exception as e:
            print(f"[agenda] Google na consulta: {type(e).__name__}: {e}")
            do_google, aviso_google = None, "Não consegui ler o Google Agenda agora; a lista mostra só a agenda do app."
        iguais = {(r["title"].strip().lower(), r["start_time"]) for r in results}
        for ev in do_google or []:
            inicio = _com_fuso(ev["inicio"])
            if ev["google_id"] in copias or (ev["titulo"].strip().lower(), inicio) in iguais:
                continue
            results.append({
                "id": ev["id"], "title": ev["titulo"], "start_time": inicio,
                "end_time": None if ev["sem_fim"] else _com_fuso(ev["fim"]),
                "location": ev["local"], "notes": ev["notas"], "google": True,
                **({"dia_inteiro": True} if ev["dia_inteiro"] else {}),
                **({} if ev["editavel"] else {"so_pelo_google": True}),
            })
        results.sort(key=lambda r: r["start_time"])
        results = results[:limit]

        resposta = {"status": "ok", "count": len(results), "results": results}
        if aviso_google:
            resposta["aviso"] = aviso_google
        if date_local:
            # O dia da semana sai daqui, e não da conta do modelo: ele erra
            # "16/12 é terça?" com frequência, e o juiz só aceita o que está
            # na evidência do turno.
            dia = date.fromisoformat(date_local[:10])
            resposta = {"status": "ok", "dia": dia.isoformat(),
                        "dia_da_semana": _DIAS_DA_SEMANA[dia.weekday()], **resposta}
        return resposta
    except Exception as e:
        print(f"[agenda] query_events falhou: {type(e).__name__}: {e}")
        return {"status": "error", "message": "Não foi possível consultar a agenda no momento."}
    finally:
        try:
            cur.close()
            conn.close()
        except Exception:
            pass


class AlterarEventoArgs(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True)
    id: str = Field(..., description='id do evento (de query_events): número, ou "g:..." se for do Google.')
    cancelar: bool = Field(default=False, description="true cancela o evento.")
    title: Optional[str] = Field(default=None, description="Novo título.")
    start_time: Optional[str] = Field(default=None, description="Novo início, ISO 8601 com fuso; sem end_time, mantém a duração.")
    end_time: Optional[str] = Field(default=None, description="Novo fim, ISO 8601 com fuso.")
    location: Optional[str] = Field(default=None, description="Novo local.")


@tool("alterar_evento", args_schema=AlterarEventoArgs)
def alterar_evento(
    id: str, cancelar: bool = False, title: Optional[str] = None,
    start_time: Optional[str] = None, end_time: Optional[str] = None,
    location: Optional[str] = None, config: RunnableConfig = None,
) -> dict:
    """Remarca, renomeia ou cancela um evento da agenda. Devolve o evento antes e depois."""
    mudancas: dict = {}
    try:
        if start_time:
            mudancas["inicio"] = _momento(start_time)
        if end_time:
            mudancas["fim"] = _momento(end_time)
    except ValueError:
        return {"status": "error", "message": "Data ou hora inválida: use ISO 8601 com fuso."}
    if title:
        mudancas["titulo"] = title
    if location:
        mudancas["local"] = location
    if not cancelar and not mudancas:
        return {"status": "error", "message": "Nada para mudar: diga o novo horário, título ou local, ou cancelar=true."}
    id = str(id).strip()
    if id.startswith("g:"):
        return _alterar_no_google(id, mudancas, cancelar, config)
    try:
        id = int(id)
    except ValueError:
        return {"status": "error", "message": f"id inválido: {id}. Use o id que query_events devolveu."}
    try:
        agenda.garantir_colunas()
        turno = transacao_do_turno(config)
        with turno.escrita(cursor_factory=RealDictCursor) as cur:
            antes = agenda.evento(agenda.ler(cur, id))
            depois = agenda.cancelar(cur, id) if cancelar else agenda.atualizar(cur, id, mudancas)
        turno.ao_confirmar(google_agenda.agendar)
    except agenda.EventoNaoEncontrado:
        return {"status": "error", "message": f"Não existe evento ativo com id {id}. Consulte a agenda de novo."}
    except agenda.EventoInvalido as e:
        return {"status": "error", "message": str(e)}
    except Exception as e:
        print(f"[agenda] alterar_evento falhou: {type(e).__name__}: {e}")
        return {"status": "error", "message": "Não foi possível alterar o evento no momento."}
    return {
        "status": "ok",
        "acao": "cancelado" if cancelar else "alterado",
        "id": id,
        "antes": _resumo(antes),
        "depois": None if cancelar else _resumo(depois),
    }


def _alterar_no_google(id: str, mudancas: dict, cancelar: bool, config: RunnableConfig) -> dict:
    """Evento que só existe no Google Agenda: confere agora, muda lá depois
    que o juiz aprovar o turno (como as escritas no banco)."""
    try:
        antes, depois, aplicar = google_agenda.preparar_mudanca(id, mudancas, cancelar)
        transacao_do_turno(config).ao_confirmar(aplicar)
    except (google_agenda.SomenteLeitura, google_agenda.NaoConectado, google_agenda.Reconectar) as e:
        return {"status": "error", "message": str(e)}
    except google_agenda.EventoNaoExiste:
        return {"status": "error", "message": f"O evento {id} não existe mais no Google Agenda. Consulte de novo."}
    except agenda.EventoInvalido as e:
        return {"status": "error", "message": str(e)}
    except Exception as e:
        print(f"[agenda] alterar_evento no Google falhou: {type(e).__name__}: {e}")
        return {"status": "error", "message": "Não consegui falar com o Google Agenda agora."}
    return {
        "status": "ok",
        "acao": "cancelado" if cancelar else "alterado",
        "id": id,
        "google": True,
        "antes": _resumo(antes),
        "depois": None if cancelar else _resumo(depois),
    }


# Exporta a lista de tools
TOOLS_AGENDA = [add_event, query_events, alterar_evento]
