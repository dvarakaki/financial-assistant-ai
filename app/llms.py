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

# Se o gemini falhar , o GroqAssume
llm_especialista = MODELOS["gemini"].with_fallbacks([MODELOS["groq"]])

# --- Modelo rápido para tarefas de classificação (roteador, orquestrador) ------
llm_rapido = ChatGroq(
    model="qwen/qwen3.8-27b",
    temperature=0.0,
    api_key=GROQ_API_KEY,
    reasoning_format="hidden",
    reasoning_effort="none",
    max_tokens=512,
)
