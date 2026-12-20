# Instalação e deploy

- [Rodar localmente](#rodar-localmente)
- [Variáveis de ambiente](#variáveis-de-ambiente)
- [Deploy no Render](#deploy-no-render)
- [Google Agenda](#google-agenda)
- [WhatsApp](#whatsapp)

## Rodar localmente

### O que você precisa

- Python 3.13
- PostgreSQL, com um usuário que possa criar papéis (`CREATEROLE`)
- MongoDB, local ou [Atlas](https://www.mongodb.com/atlas)
- [Qdrant](https://cloud.qdrant.io)
- Chaves do [Gemini](https://aistudio.google.com/), da [Groq](https://console.groq.com/) e da [TypeSafe](https://console.typesafe.ai)

### Passo a passo

```bash
git clone https://github.com/dvarakaki/financial-assistant-ai.git
cd financial-assistant-ai

python -m venv .venv
.venv\Scripts\activate         # Windows
# source .venv/bin/activate    # Linux e macOS

pip install -r requirements.txt
cp .env.example .env           # e preencha com as suas credenciais
```

Na primeira vez, prepare o Qdrant e indexe o PDF do FAQ:

```bash
python -m scripts.preparar_qdrant
python -m scripts.ingest_faq
```

Suba a API:

```bash
python -m uvicorn app.main:app --reload
```

O app abre em `http://127.0.0.1:8000`. As tabelas do Postgres são criadas sozinhas na primeira subida; o [schema.sql](../schema.sql) é só referência do formato antigo. Para conferir se está tudo certo, abra `http://127.0.0.1:8000/health`: o campo `banco` deve dizer `pronto`.

## Variáveis de ambiente

O [.env.example](../.env.example) traz todas, com comentários. As principais:

| Variável | Obrigatória | Para quê |
|---|:---:|---|
| `GEMINI_API_KEY` | sim | Especialistas, embeddings e leitura de prints |
| `GROQ_API_KEY` | sim | Roteador, orquestrador, guardrails e reserva do Gemini |
| `DATABASE_URL` | sim | PostgreSQL |
| `MONGODB_URI` | sim | Conversas e perfil |
| `QDRANT_URL`, `QDRANT_API_KEY` | sim | Memória, FAQ e restrições do perfil |
| `TYPESAFE_API_KEY` | na prática, sim | Juiz de fidelidade. Sem ela o servidor sobe, mas toda resposta vira a frase segura e nada é gravado |
| `ACESSO_WEB_USUARIO`, `ACESSO_WEB_SENHA` | recomendada | Login e primeira senha da conta dona |
| `CADASTRO_ABERTO`, `CADASTRO_CONVITE` | não | Quem pode criar conta |
| `GEMINI_MODELO` | não | Troca o modelo quando a cota diária acaba |
| `GOOGLE_OAUTH_*` | não | Google Agenda |
| `WHATSAPP_*` | não | WhatsApp |
| `LANGSMITH_*` | não | Rastreamento no LangSmith |

## Deploy no Render

O repositório traz um [render.yaml](../render.yaml) (Blueprint) e um `.python-version`.

1. **MongoDB na nuvem.** Crie um cluster gratuito no Atlas, libere o acesso de qualquer IP (o plano gratuito do Render não tem IP fixo) e copie a connection string.
2. **Blueprint.** Em [dashboard.render.com](https://dashboard.render.com), escolha **New → Blueprint**, conecte o repositório e preencha as variáveis pedidas.
3. **Primeiro acesso.** Ao fim do build, o app abre em `https://<nome-do-serviço>.onrender.com`.

Bom saber:

- No plano gratuito o serviço dorme após cerca de 15 minutos sem acesso, e a primeira requisição depois disso leva perto de um minuto.
- A cota gratuita do Gemini é diária e por modelo. Se o log mostrar `429 RESOURCE_EXHAUSTED`, troque `GEMINI_MODELO` no painel.

## Google Agenda

1. No [Google Cloud](https://console.cloud.google.com), ative a Calendar API e crie um cliente OAuth do tipo **App para computador**.
2. Salve o JSON do cliente como `gcp-oauth.keys.json` na raiz do projeto. Ele já está no `.gitignore`.
3. Com o app rodando na sua máquina, entre com a conta dona e clique em **Conectar Google** na Agenda.

A conexão só pode ser feita localmente, porque esse tipo de cliente só aceita voltar para `127.0.0.1`. A permissão fica no Postgres e vale também no Render, que precisa apenas de `GOOGLE_OAUTH_CLIENT_ID` e `GOOGLE_OAUTH_CLIENT_SECRET` do mesmo cliente.

## WhatsApp

1. Em [developers.facebook.com](https://developers.facebook.com), crie um app do tipo *Business* e adicione o produto **WhatsApp**. Em *API Setup*, cadastre o seu celular como destinatário de teste.
2. Preencha as variáveis `WHATSAPP_*`. Em `WHATSAPP_NUMEROS_PERMITIDOS` vai o seu número com `55` e DDD.
3. Para testar localmente, exponha a porta 8000 com um túnel HTTPS:

   ```bash
   cloudflared tunnel --url http://localhost:8000
   ```

4. Em *WhatsApp → Configuration*, use como *Callback URL* `https://<endereço>/webhook/whatsapp` e, como *Verify token*, o valor de `WHATSAPP_VERIFY_TOKEN`. Assine o campo **messages**.
5. Mande uma mensagem do seu celular para o número de teste.

A conversa é encerrada depois de `WHATSAPP_SESSAO_MINUTOS` sem mensagens e vira resumo na memória de longo prazo.
