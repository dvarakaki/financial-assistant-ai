from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from app.config import GEMINI_API_KEY, GEMINI_MODELO, GROQ_API_KEY, PENSAMENTO_AO_VIVO

MODELOS= {
    # timeout em segundos por tentativa; max_retries conta tentativas (1 = sem
    # repetir). O padrão (6 tentativas, sem limite de tempo) deixava o chat
    # minutos esperando quando o modelo estava sobrecarregado (erro 503/504),
    # antes de passar a vez para o Groq no with_fallbacks lá embaixo.
    #
    # include_thoughts: o Gemini devolve, junto da resposta, um resumo do
    # próprio raciocínio (blocos "thinking" no content). O chat mostra esse
    # resumo ao vivo (app/ao_vivo.py); a resposta final continua sendo só o
    # texto, extraído em graph._texto.
    "gemini":ChatGoogleGenerativeAI(api_key=GEMINI_API_KEY,
                                  model=GEMINI_MODELO,
                                  temperature=0,
                                  timeout=20,
                                  max_retries=2,
                                  include_thoughts=True if PENSAMENTO_AO_VIVO else None),
    "groq": ChatGroq(api_key=GROQ_API_KEY,
                    model="qwen/qwen3.8-27b",
                    temperature=0,
                    reasoning_format="hidden",
                    reasoning_effort="none",
                    max_tokens=512),
    "rapido": ChatGroq(api_key=GROQ_API_KEY,
                        model="qwen/qwen3.8-27b",
                        temperature=0.7,
                        reasoning_format="hidden",
                        reasoning_effort="none",
                        max_tokens=512)
}

# Aliases para app/observabilidade.py, que prende um callback de medição
# nesses três objetos — os mesmos usados por llm_especialista abaixo (não
# são cópias), então o fallback Gemini -> Groq fica coberto também.
llm_gemini = MODELOS["gemini"]
llm_groq   = MODELOS["groq"]

# --- Reservas no Groq ------------------------------------------------------
# A cota gratuita do Groq é por modelo: 200 mil tokens por dia para o qwen.
# Cada mensagem gasta uns 4.500 dele (roteador, orquestrador, guardrails);
# num dia de uso ele acabava, e toda mensagem seguinte morria no roteador com
# "erro interno". Os gpt-oss têm cota própria e assumem quando o qwen recusa.
# reasoning_effort "low": o raciocínio deles vem à parte (reasoning_content),
# fora do texto da resposta.
def _reserva_groq(modelo: str) -> ChatGroq:
    return ChatGroq(api_key=GROQ_API_KEY,
                    model=modelo,
                    temperature=0,
                    reasoning_effort="low",
                    max_tokens=1024,
                    max_retries=0)


RESERVAS_GROQ = [_reserva_groq("openai/gpt-oss-120b"), _reserva_groq("openai/gpt-oss-20b")]

# Se o gemini falhar, o Groq assume; sem cota no qwen, os gpt-oss.
llm_especialista = MODELOS["gemini"].with_fallbacks([MODELOS["groq"], *RESERVAS_GROQ])

# --- Modelo rápido para tarefas de classificação (roteador, orquestrador) ------
llm_rapido_principal = ChatGroq(
    model="qwen/qwen3.8-27b",
    temperature=0.0,
    api_key=GROQ_API_KEY,
    reasoning_format="hidden",
    reasoning_effort="none",
    max_tokens=512,
    # Sem repetir: com a cota do minuto ou do dia no fim, repetir só faria a
    # pessoa esperar; a reserva responde na hora.
    max_retries=0,
)
llm_rapido = llm_rapido_principal.with_fallbacks(RESERVAS_GROQ)

# Os modelos de verdade, para app/observabilidade.py medir cada chamada (o
# with_fallbacks não guarda callbacks próprios).
MODELOS_MEDIDOS = (llm_gemini, llm_groq, llm_rapido_principal, *RESERVAS_GROQ)
