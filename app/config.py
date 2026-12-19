import os
import re
from pathlib import Path
from dotenv import load_dotenv

# BASE_DIR aponta para migracao_fastAPI/. Montado a partir da localização
# do próprio arquivo: não depende da pasta de onde você rodou o uvicorn.
BASE_DIR     = Path(__file__).resolve().parent.parent
DATA_DIR     = BASE_DIR / "data"
FRONTEND_DIR = BASE_DIR / "frontend"

FAQ_PDF_PATH = DATA_DIR / "FAQ_assessor_v1.1.pdf"

# Carrega as chaves do .env ao iniciar a API, independente do diretório atual.
load_dotenv(BASE_DIR / ".env")


def _env(nome: str, padrao: str | None = None) -> str | None:
    """os.getenv que perdoa sobras de copiar e colar no painel do Render:
    espaços e quebras de linha nas pontas, aspas em volta e o "NOME=" junto."""
    valor = os.getenv(nome)
    if valor is None:
        return padrao
    valor = re.sub(rf"^\s*{nome}\s*=", "", valor).strip()
    if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "\"'":
        valor = valor[1:-1].strip()
    return valor or padrao

GEMINI_API_KEY = _env("GEMINI_API_KEY")
# Modelo do especialista (financeiro/agenda). A cota gratuita do Gemini é
# diária e conta por modelo: quando acabar (erro 429 RESOURCE_EXHAUSTED no
# log), troque o valor no .env ou no painel do Render, sem mexer no código.
GEMINI_MODELO  = _env("GEMINI_MODELO", "gemini-3.6-flash")
GROQ_API_KEY   = _env("GROQ_API_KEY")
# Resumo do raciocínio do Gemini, mostrado ao vivo no chat (POST /chat/stream).
# Vale para toda resposta dos especialistas e gasta tokens de saída a mais;
# "off" desliga (os passos continuam aparecendo).
PENSAMENTO_AO_VIVO = (_env("PENSAMENTO_AO_VIVO", "on") or "on").lower() not in {
    "off", "0", "false", "nao", "não",
}
# Juiz de fidelidade (etapa 7). Fora de OBRIGATORIAS: sem a chave o servidor
# sobe e o juiz troca toda resposta pela frase fixa.
TYPESAFE_API_KEY = _env("TYPESAFE_API_KEY")
DATABASE_URL   = _env("DATABASE_URL")
MONGODB_URI    = _env("MONGODB_URI", "mongodb://localhost:27017")
QDRANT_URL     = _env("QDRANT_URL")
QDRANT_API_KEY = _env("QDRANT_API_KEY")

GOOGLE_OAUTH_CREDENTIALS = _env(
    "GOOGLE_OAUTH_CREDENTIALS",
    str(BASE_DIR / "gcp-oauth.keys.json"),
)
GOOGLE_CALENDAR_MCP_URL = _env(
    "GOOGLE_CALENDAR_MCP_URL",
    "https://calendarmcp.googleapis.com/mcp/v1",
)
# Fora da máquina (Render), sem o arquivo acima: o client_id e o client_secret
# do mesmo cliente OAuth, colados no painel. A conta conectada fica no banco.
GOOGLE_OAUTH_CLIENT_ID = _env("GOOGLE_OAUTH_CLIENT_ID")
GOOGLE_OAUTH_CLIENT_SECRET = _env("GOOGLE_OAUTH_CLIENT_SECRET")
# Como as escritas chegam ao Google: "auto" (MCP oficial; se ele não estiver
# ligado no projeto do Google Cloud, a Calendar API), "mcp" ou "rest".
GOOGLE_AGENDA_TRANSPORTE = _env("GOOGLE_AGENDA_TRANSPORTE", "auto")

# WhatsApp (Cloud API da Meta). Fora de OBRIGATORIAS: sem estas variáveis o
# servidor sobe normalmente e só a rota /webhook/whatsapp fica desligada.
WHATSAPP_TOKEN           = _env("WHATSAPP_TOKEN")
WHATSAPP_PHONE_NUMBER_ID = _env("WHATSAPP_PHONE_NUMBER_ID")
WHATSAPP_APP_SECRET      = _env("WHATSAPP_APP_SECRET")
WHATSAPP_VERIFY_TOKEN    = _env("WHATSAPP_VERIFY_TOKEN")
WHATSAPP_GRAPH_VERSION   = _env("WHATSAPP_GRAPH_VERSION", "v23.0")
# Só estes números conversam com o bot (só dígitos, com DDI, separados por vírgula).
WHATSAPP_NUMEROS_PERMITIDOS = {
    "".join(c for c in numero if c.isdigit())
    for numero in _env("WHATSAPP_NUMEROS_PERMITIDOS", "").split(",")
    if numero.strip()
}
# Minutos sem mensagem até a conversa ser encerrada (e virar resumo na memória).
WHATSAPP_SESSAO_MINUTOS = int(_env("WHATSAPP_SESSAO_MINUTOS", "60"))
# Contas (app/auth.py). Toda tela e toda rota pedem login, de qualquer lugar;
# cada conta só vê os próprios dados.
# A conta "dono" fica com os dados de antes das contas existirem, com o
# WhatsApp e com o Google Agenda. O login dela é ACESSO_WEB_USUARIO e a
# PRIMEIRA senha é ACESSO_WEB_SENHA (o login antigo do servidor). Depois disso
# a senha vive no banco e é trocada pela tela Configurações.
ACESSO_WEB_USUARIO = _env("ACESSO_WEB_USUARIO", "assessor")
ACESSO_WEB_SENHA   = _env("ACESSO_WEB_SENHA", "")
# Cadastro de contas novas: aberto por padrão. "false" fecha; com um código em
# CADASTRO_CONVITE, só cria conta quem souber o código.
CADASTRO_ABERTO  = (_env("CADASTRO_ABERTO", "true") or "true").lower() not in {
    "false", "0", "off", "nao", "não",
}
CADASTRO_CONVITE = _env("CADASTRO_CONVITE", "")

OBRIGATORIAS = {
    "GEMINI_API_KEY": GEMINI_API_KEY,
    "GROQ_API_KEY":   GROQ_API_KEY,
    "DATABASE_URL":   DATABASE_URL,
    "MONGODB_URI":    MONGODB_URI,
    "QDRANT_URL":     QDRANT_URL,       
    "QDRANT_API_KEY": QDRANT_API_KEY,   
}

def validar_config() -> list[str]:
    """Devolve a lista de problemas de configuração (vazia = tudo certo)."""
    problemas = []
    for nome, valor in OBRIGATORIAS.items():
        if not valor:
            problemas.append(f"Variável ausente no .env: {nome}")
    if not FAQ_PDF_PATH.exists():
        problemas.append(f"PDF do FAQ não encontrado em: {FAQ_PDF_PATH}")
    if _problema_mongodb_uri():
        problemas.append(_problema_mongodb_uri())
    return problemas


def _problema_mongodb_uri() -> str | None:
    """Explica por que a MONGODB_URI não serve sem mostrar nenhum trecho dela:
    o que vem antes de "mongodb" pode ser a senha colada por engano."""
    uri = MONGODB_URI or ""
    if uri.startswith(("mongodb://", "mongodb+srv://")):
        return None
    pos = uri.find("mongodb")
    if pos > 0:
        antes = uri[:pos]
        return (f"MONGODB_URI tem {pos} caractere(s) antes de 'mongodb' "
                f"({antes.count(chr(10))} quebra(s) de linha). Apague tudo o "
                f"que vem antes de mongodb+srv:// no painel.")
    return (f"MONGODB_URI precisa começar com mongodb+srv:// "
            f"(o valor tem {len(uri)} caracteres e não contém 'mongodb')")


# Avisa já no import: memory.py conecta no Mongo antes de o main.py imprimir
# os problemas de validar_config(), e o erro do pymongo não diz o que veio.
if _problema_mongodb_uri():
    print(f"[config] ATENÇÃO: {_problema_mongodb_uri()}")

