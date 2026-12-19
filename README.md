# AssessorIA

Assessor virtual de finanças pessoais e agenda, construído com FastAPI e um sistema multiagente em LangChain. Recebe mensagens em linguagem natural, decide qual especialista deve responder, opera um banco de dados real por trás e devolve uma resposta em português — com guardrails de segurança e compliance em toda a entrada e saída.

![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688)
![License](https://img.shields.io/badge/license-MIT-green)

## Visão geral

- **Financeiro**: registra, consulta, atualiza e resume transações (receitas/despesas) num Postgres real.
- **Metas de economia**: "quero comprar um celular de 3.500, vamos fazer uma meta?" cria a meta na hora e propõe ritmos (3, 6, 10 e 12 meses, comparados com a sobra do perfil financeiro); "consigo guardar 400 por mês" ajusta a previsão; "guardei 300 pro celular" anota o aporte. Guardar numa meta não é gasto: os aportes ficam em `metas_aportes`, fora de `transactions`. As contas são feitas em Python (`app/metas.py`), para o juiz achar os números na evidência.
- **Limites de gasto**: "quero gastar no máximo 800 com comida por mês" ou "meu limite do mês é 3 mil" define um teto mensal (por categoria ou para o gasto total) com a tool `limite_gasto`, que também consulta e remove. Cada gasto lançado que mexe num limite volta com a situação dele, e o assessor avisa quanto já foi usado. As contas (restante, percentual, quanto dá por dia até o fim do mês, se está acima do ritmo) ficam em `app/limites.py`, as mesmas no chat e no painel.
- **Painel financeiro**: os números do mês (entradas, gastos, saldo e o guardado nas metas, cada um comparado ao mesmo trecho do mês anterior), o ritmo do mês com projeção, gastos por dia, as metas de economia e os limites de gasto combinados com o assessor (com exemplos de pedido quando não há nenhum), categorias com variação e marca do limite, maiores gastos, evolução de 6 meses e as movimentações recentes.
- **Pedidos em linguagem solta**: os especialistas deduzem o que a frase deixa claro (título, "dia 16" = o próximo dia 16, categoria) e perguntam só o que falta, numa pergunta só; a resposta seguinte ("às 14h") completa o pedido sem repetir nada. A data e um calendário curto entram no prompt a cada chamada de modelo (middleware `dynamic_prompt` em `app/graph.py`), e não mais uma vez só quando o servidor sobe.
- **Agenda**: um calendário no estilo do Google Agenda, com visões de dia, semana e mês, o mês em miniatura e os próximos compromissos. Clicar ou arrastar num horário vazio cria um evento; arrastar um evento muda o dia e a hora; puxar a borda de baixo muda o fim; excluir tem "Desfazer". Eventos de dia inteiro (de um ou vários dias), cores, local e notas. O assessor usa a mesma tabela `events`: o que ele marca pela conversa aparece no calendário (com o pedido original), e "remarca o dentista para sexta às 10h" ou "cancela a reunião de amanhã" mexem no evento com a tool `alterar_evento`. Atalhos: T (hoje), D/W/M (visões), J/K ou setas (navegar), C (novo evento).
- **Google Agenda, nas duas vias**: o botão "Conectar Google" da Agenda faz o login OAuth na página do Google e guarda a permissão no Postgres (tabela `google_conta`), então vale no app local e no Render. Daí em diante, tudo o que muda na agenda (pela tela ou pelo assessor) vai para o Google em segundo plano, depois do commit (no chat, só se o juiz aprovou o turno), e os eventos do Google aparecem na Agenda (com um "G" antes do título), no quadro do dia e para o assessor (`query_events` devolve ids `g:...`, que `alterar_evento` também aceita). Os do Google que são seus e não têm convidados dá para arrastar, editar e excluir daqui; os outros só se leem. As escritas vão pelo [MCP oficial do Google Calendar](https://developers.google.com/workspace/calendar/api/guides/configure-mcp-server) quando o serviço está ligado no projeto do Google Cloud, e pela Calendar API caso contrário; ler um período, desfazer uma exclusão e limpar um campo vão sempre pela Calendar API (`app/google_agenda.py`).
- **Configurações**: o cartão do usuário, no rodapé do menu, abre a conta, o tema e as telas de Perfil financeiro e Monitoramento (que saíram do menu principal). A barra de endereço mostra só o domínio em todas as telas; a página e os parâmetros ficam no histórico do navegador, então recarregar e voltar continuam funcionando.
- **Quadro do dia**: um kanban no estilo da lousa (A fazer · Fazendo · Aguardando · Feito), com o ponto do dia e os compromissos da agenda. Funciona no computador, tablet e celular, e o assessor lê e mexe nele pela conversa ("o que eu tenho pra hoje?", "bata meu ponto", "terminei o teste em QA").
- **FAQ**: responde sobre as regras do próprio AssessorIA a partir de um PDF, via RAG (FAISS + embeddings do Gemini).
- **Memória de longo prazo**: cada sessão de conversa vira um resumo ao ser encerrada; sessões futuras conseguem recuperar esse resumo por meio de uma tool dedicada.
- **Guardrails**: anonimização de PII, bloqueio de prompt injection/abuso na entrada, e revisão de compliance financeiro (CVM/ANBIMA) na saída.

## Arquitetura

```mermaid
flowchart TD
    U[Usuário] -->|"POST /chat"| GE["guardrail_entrada<br/>anonimiza PII · bloqueia injeção/abuso/pedidos ilícitos"]
    GE -->|bloqueado| GS
    GE -->|aprovado| R[roteador]
    R -->|responde direto| GS
    R -->|ROUTE=financeiro| F["financeiro<br/>+ tools Postgres"]
    R -->|ROUTE=agenda| A[agenda]
    R -->|ROUTE=faq| Q["faq<br/>RAG sobre PDF"]
    F --> O["orquestrador<br/>reescreve o JSON do especialista em linguagem natural"]
    A --> O
    Q --> GS
    O --> GS["guardrail_saida<br/>remove PII · revisão de compliance"]
    GS --> RESP[Resposta final]
```

Roteador, financeiro e agenda têm acesso a uma tool de memória (`buscar_historico`) que consulta resumos de conversas **anteriores já encerradas** do mesmo `session_id` — não o histórico da conversa atual. O FAQ fica de fora de propósito: ele responde sobre regras do sistema, não sobre o que o usuário disse antes.

Cada agente é montado com `langchain.agents.create_agent`; os especialistas financeiro e agenda usam Gemini como modelo principal, com fallback automático para um modelo da Groq caso o Gemini falhe. Roteador, orquestrador e FAQ usam um modelo Groq mais rápido, sem fallback.

## Stack

| Camada | Tecnologia |
|---|---|
| API | FastAPI + Uvicorn |
| Orquestração de agentes | LangChain (`create_agent`) |
| LLMs | Google Gemini (principal) · Groq (roteador/orquestrador e fallback) |
| Banco transacional | PostgreSQL (transações, categorias) |
| Memória de sessão | MongoDB (histórico de mensagens e resumos) |
| RAG do FAQ | FAISS + `GoogleGenerativeAIEmbeddings` |
| Frontend | HTML/CSS/JS estático, servido pelo próprio FastAPI |

## Estrutura do projeto

```
fastAPI/
├── app/
│   ├── main.py             # instancia o FastAPI, exige login, rotas e serve o frontend
│   ├── auth.py             # contas do chat web: /auth/login, /auth/cadastro, /auth/logout, /auth/sessao, /auth/conta, /auth/senha
│   ├── contas.py           # cadastro, login e sessões (tabelas usuarios e sessoes_login)
│   ├── senhas.py           # Argon2id e as regras de senha
│   ├── config.py           # único lugar que lê o .env
│   ├── llms.py             # instâncias dos modelos (Gemini, Groq) e fallback
│   ├── graph.py            # monta os agentes e o fluxo de uma pergunta (executar_fluxo_assessor)
│   ├── guardrail.py        # anonimização de PII, guardrails de entrada e saída
│   ├── memory.py           # ciclo de vida da sessão no MongoDB (iniciar/salvar/encerrar/recuperar)
│   ├── perfil.py           # domínio do perfil financeiro (Mongo + Qdrant)
│   ├── quadro.py           # domínio do quadro do dia (cartões e ponto, Postgres)
│   ├── agenda.py           # domínio da agenda (tabela events): ler por período, criar, editar, cancelar, restaurar
│   ├── google_agenda.py    # Google Agenda: conta (OAuth no Postgres), MCP/Calendar API, envio e leitura
│   ├── metas.py            # metas de economia: tabelas, contas do plano (falta, por mês, previsão)
│   ├── limites.py          # limites de gasto por mês: tabela, contas (restante, por dia, ritmo)
│   ├── lancamentos.py      # limpeza em massa dos lançamentos (resumo, cópia em transactions_removidas, DELETE)
│   ├── painel.py           # números do painel financeiro (duas consultas; as contas ficam em Python)
│   ├── prompts.py          # prompts e few-shots de cada agente
│   ├── schemas.py          # contratos Pydantic da API
│   ├── infra/              # clientes de storage externo, reaproveitados por várias tools
│   │   ├── db.py           # get_conn() — Postgres
│   │   └── vectorstore.py  # cliente Qdrant + embeddings
│   ├── routes/             # chat.py, sessions.py, perfil.py, quadro.py, agenda.py, google.py, financeiro.py — cada rota só chama o domínio
│   └── tools/              # financeiro.py, metas.py, limites.py, agenda.py, quadro.py,
│                           # faq.py, memoria.py, perfil.py
├── scripts/
│   └── ingest_faq.py       # roda uma vez (ou quando o PDF mudar): python -m scripts.ingest_faq
├── frontend/                # HTML/CSS/JS puro, sem build step
│   ├── index.html           # conversa · quadro.html · agenda.html · painel.html · conta.html (Configurações → perfil.html, monitor.html) · login.html
│   └── assets/              # css/ (base.css = sistema de design, graficos.css = gráficos, uma folha por tela), js/ (ui.js = menu, tema, ícones)
├── data/                    # PDF usado pela tool de FAQ
├── docs/
│   └── roteiros/            # HTML das aulas/etapas — material de estudo, não roda no servidor
├── schema.sql               # schema do Postgres (tabelas + seeds)
├── requirements.txt
└── .env.example
```

## Como rodar

### Pré-requisitos
- Python 3.11+
- Uma instância PostgreSQL acessível (ex.: [Aiven](https://aiven.io), Supabase, ou local)
- Uma instância MongoDB acessível (local ou Atlas)
- Chaves de API: [Gemini](https://aistudio.google.com/) e [Groq](https://console.groq.com/)

### Passo a passo

```bash
git clone https://github.com/dvarakaki/financial-assistant-ai.git
cd financial-assistant-ai

python -m venv .venv
.venv\Scripts\activate       # Windows
# source .venv/bin/activate  # Linux/Mac

pip install -r requirements.txt
```

Copie `.env.example` para `.env` e preencha com suas credenciais:

```bash
cp .env.example .env
```

Crie o schema no Postgres:

```bash
psql "$DATABASE_URL" -f schema.sql
```

(ou rode o conteúdo de `schema.sql` pelo cliente de sua preferência — pgAdmin, DBeaver, etc.)

Suba a API:

```bash
python -m uvicorn app.main:app --reload
```

O chat abre em `http://127.0.0.1:8000/`, e a documentação interativa (Swagger) em `http://127.0.0.1:8000/docs`.

## Endpoints

| Método | Rota | Descrição |
|---|---|---|
| `POST` | `/chat` | Envia uma pergunta (`session_id` + `pergunta`) e recebe a resposta do assessor e, quando houver, os gráficos (`graficos`, formato em `app/graficos.py`) |
| `POST` | `/chat/stream` | Mesma conversa, contada ao vivo em NDJSON: passos do fluxo e das tools, resumo do raciocínio do Gemini e, depois do juiz, o gráfico (se houver) e a resposta (eventos em `app/ao_vivo.py`). É a rota que o chat web usa |
| `POST` | `/sessions/{session_id}/iniciar` | Abre uma sessão explicitamente (opcional — `/chat` já abre sozinho) |
| `POST` | `/sessions/{session_id}/encerrar` | Encerra a sessão: gera o resumo via LLM e grava no Mongo |
| `GET` | `/sessions?limite=50` | Histórico de conversas do menu lateral: título (primeira mensagem), datas, total de mensagens e resumo, da mais recente para a mais antiga |
| `GET` | `/sessions/{session_id}/mensagens` | Todas as mensagens de uma conversa, com hora, especialista e gráficos (lista vazia para conversa nova) |
| `DELETE` | `/sessions/{session_id}` | Apaga a conversa do Mongo e os resumos dela do Qdrant (404 se não existe; 503 se o Qdrant falhar, e aí nada é apagado) |
| `GET` | `/quadro?data=AAAA-MM-DD` | Quadro de um dia (padrão: hoje): cartões visíveis, ponto e compromissos da agenda. Um cartão pendente aparece do seu dia em diante até ir para "Feito" |
| `POST` | `/quadro/cartoes` | Cria um cartão (`titulo`, `coluna`, `etiqueta`, `horario`, `notas`, `dia`) |
| `PATCH` / `DELETE` | `/quadro/cartoes/{id}` | Edita só os campos enviados / exclui o cartão |
| `POST` | `/quadro/cartoes/{id}/mover` | Muda a coluna e a ordem (`coluna`, `ordem` com os ids da coluna de destino, `dia_vista`) |
| `PUT` / `DELETE` | `/quadro/ponto/{dia}` | Bate o ponto (`entrada` em `HH:MM`, ou `null` para a hora atual) / apaga o ponto do dia |
| `GET` | `/agenda/eventos?de=AAAA-MM-DD&ate=AAAA-MM-DD` | Eventos que tocam esses dias (até 100), no relógio de Brasília (`"2026-12-16T14:00"`), com `dia_inteiro`, `cor`, `origem` (`chat` ou `agenda`) e o pedido original dos que vieram da conversa |
| `POST` | `/agenda/eventos` | Cria um evento (`titulo`, `inicio`, `fim`, `dia_inteiro`, `local`, `notas`, `cor`). Dia inteiro: `fim` é a meia-noite do dia seguinte ao último |
| `PATCH` / `DELETE` | `/agenda/eventos/{id}` | Edita só os campos enviados (só `inicio` move o evento mantendo a duração) / cancela o evento |
| `POST` | `/agenda/eventos/{id}/restaurar` | Desfaz o cancelamento |
| `PATCH` / `DELETE` | `/agenda/google/{id}` | Muda / apaga um evento que só existe no Google Agenda (403 se ele tem convidados ou é de outra pessoa) |
| `POST` | `/agenda/google/{id}/restaurar` | Desfaz a exclusão no Google (ele guarda por 30 dias) |
| `GET` | `/google/estado` | Conta conectada, situação, último envio, último erro, quantas mudanças esperam envio e o caminho usado (MCP ou Calendar API) |
| `GET` | `/google/conectar` → `/google/retorno` | Login OAuth (PKCE) na página do Google; volta para a Agenda. Só no app local: o cliente OAuth de "app instalado" só aceita voltar para 127.0.0.1/localhost |
| `POST` | `/google/sincronizar` / `/google/desconectar` | Envia agora o que estiver pendente / revoga a permissão e esquece a conta |
| `GET` | `/financeiro/painel?mes=AAAA-MM` | Painel do mês (padrão: o atual): gastos, entradas, saldo, variação contra o mesmo trecho do mês anterior, projeção, categorias (com variação e limite), maiores gastos, movimentações recentes, metas de economia, limites de gasto, gráficos por dia e dos últimos 6 meses e o saldo de todo o histórico |
| `GET` | `/financeiro/lancamentos/resumo` | Quantos lançamentos existem, totais de entradas e saídas, primeiro e último dia e o maior `id` (usado pela tela Configurações antes de apagar) |
| `POST` | `/financeiro/lancamentos/limpar` | Apaga todos os lançamentos. Exige `{"confirmacao": "APAGAR"}`; com `ate_id`, apaga só até esse id (o que estava no resumo mostrado). As linhas vão antes para `transactions_removidas` |
| `GET` | `/health` | Status da API e checagem de variáveis de ambiente obrigatórias |
| `GET` / `POST` | `/webhook/whatsapp` | Verificação e recebimento de mensagens da Cloud API do WhatsApp |

## WhatsApp

O bot no WhatsApp usa o mesmo fluxo do `/chat`. A rota fica em `app/routes/whatsapp.py`.

1. Em [developers.facebook.com](https://developers.facebook.com), crie um app do tipo *Business* e adicione o produto **WhatsApp**. Em *API Setup*, cadastre o seu celular como destinatário de teste.
2. Preencha no `.env` as variáveis `WHATSAPP_*` (ver `.env.example`). Em `WHATSAPP_NUMEROS_PERMITIDOS` vai o seu número com `55` e DDD.
3. Suba a API e exponha a porta 8000 com um túnel HTTPS:

   ```bash
   python -m uvicorn app.main:app
   cloudflared tunnel --url http://localhost:8000
   ```

4. Em *WhatsApp → Configuration*, use como *Callback URL* `https://<endereço-do-túnel>/webhook/whatsapp` e, como *Verify token*, o mesmo valor de `WHATSAPP_VERIFY_TOKEN`. Depois, assine o campo **messages**.
5. Mande uma mensagem do seu celular para o número de teste.

Comportamento:
- Só os números da lista são atendidos; os outros são ignorados.
- Só mensagens de texto por enquanto (áudio, foto etc. recebem um aviso).
- A conversa é encerrada após `WHATSAPP_SESSAO_MINUTOS` sem mensagens, e vira resumo na memória de longo prazo. Tudo o que chega pelo WhatsApp é da conta dona do servidor (ver [Contas](#contas)).
- O webhook é a única rota aberta além de `/health` e das telas de login; o resto exige uma conta.

## Deploy no Render

O repositório traz um `render.yaml` (Blueprint) e um `.python-version`.

1. **MongoDB na nuvem**: o Render não enxerga o Mongo do seu computador. Crie um cluster gratuito (M0) no [MongoDB Atlas](https://www.mongodb.com/atlas), libere o acesso de qualquer IP (`0.0.0.0/0`, o plano gratuito do Render não tem IP fixo) e copie a connection string (`mongodb+srv://...`).
2. Em [dashboard.render.com](https://dashboard.render.com): **New → Blueprint**, conecte este repositório e preencha as variáveis pedidas (as mesmas do `.env`, mais `MONGODB_URI` do Atlas e uma `ACESSO_WEB_SENHA` à sua escolha, que vira a primeira senha da conta dona).
3. Ao fim do build, o chat abre em `https://<nome-do-serviço>.onrender.com/login.html`, onde dá para entrar ou criar uma conta (ver [Contas](#contas)).

Observações:
- No plano gratuito o serviço dorme após ~15 min sem acesso; a primeira requisição depois disso leva perto de um minuto.
- A cota gratuita do Gemini é diária e por modelo. Se o log mostrar `429 RESOURCE_EXHAUSTED` (e o chat responder "Não tenho evidência para afirmar isso."), crie/troque a variável `GEMINI_MODELO` no Render (ex.: `gemini-3.8-flash`) e salve com deploy.
- Google Agenda: conecte pelo app local (botão na Agenda); a permissão fica no Postgres e vale no Render, que só precisa de `GOOGLE_OAUTH_CLIENT_ID` e `GOOGLE_OAUTH_CLIENT_SECRET` (os do `gcp-oauth.keys.json`).
- Para o WhatsApp, troque a *Callback URL* da Meta por `https://<nome-do-serviço>.onrender.com/webhook/whatsapp` e dispense o túnel.

## Contas

Cada pessoa cria a própria conta em `/login.html` (nome, e-mail e senha) e só vê os próprios lançamentos, eventos, quadro, metas, limites, conversas e perfil.

- **Isolamento no banco**: toda tabela com dados de uma pessoa tem `user_id`, e o Postgres aplica Row-Level Security. As consultas do app rodam com o papel `assessoria_app` (sem `BYPASSRLS`) e com `app.user_id` da sessão; sem conta definida, nenhuma linha aparece e nenhuma é gravada. O MongoDB (conversas e perfil) e o Qdrant (memória) filtram por `user_id` no código.
- **Migração automática**: ao subir, `app/infra/schema.py` cria o que falta, cria a **conta dona** (login `ACESSO_WEB_USUARIO`, primeira senha `ACESSO_WEB_SENHA`), passa para ela todos os dados de antes das contas e liga o isolamento. Rodar de novo não muda nada. O `schema.sql` da raiz é só referência do formato antigo.
- **Conta dona**: é a única que usa o WhatsApp, o Google Agenda e o Monitoramento, porque o número e a agenda conectados são de uma pessoa só.
- **Senhas**: Argon2id; mínimo de 8 caracteres, sem as senhas mais comuns. Trocar a senha encerra a sessão nos outros aparelhos.
- **Sessão**: cookie `HttpOnly`, `SameSite=Lax` e `Secure` no HTTPS, válido por 7 dias; o banco guarda só o hash do token. Requisições que mudam dados precisam vir do próprio site (`Origin`), e login e cadastro têm limite de tentativas por IP e por e-mail.
- **Cadastro**: aberto por padrão. `CADASTRO_ABERTO=false` fecha; `CADASTRO_CONVITE=<código>` exige o código para criar conta.

## Limitações conhecidas

- **Fechar a aba não gera resumo**: só o botão "nova conversa" e a troca de conversa pelo histórico chamam `POST /sessions/{id}/encerrar`. Sem isso, a conversa fica salva (e aparece no histórico) mas invisível para a memória de longo prazo.
- **Histórico**: o menu lista as conversas da conta que entrou. Mensagens gravadas antes do histórico existir abrem sem hora e sem gráfico.
- **Tamanho dos prompts**: quando a cota do Gemini acaba, o especialista cai no Groq (`qwen/qwen3.8-27b`), que aceita 7.000 tokens de entrada por minuto. O pedido do especialista (prompt + esquema das tools) já ocupa uns 6.500, então o reserva só dá conta do primeiro passo de um turno curto; conversa longa ou turno com várias tools esbarra no limite. Ao mexer nos prompts ou nas tools, meça o tamanho antes.
- **Metas e limites só pela conversa**: o painel mostra as metas e os limites, mas criar, alterar e remover é pelo assessor (os cartões abrem a conversa com o pedido escrito).
- **Agenda sem repetição nem convidados**: os eventos são avulsos (nada de "toda segunda") e não mandam convite. Excluir só cancela (some da agenda e do assessor, mas a linha fica com `cancelado_em`).
- **Contas sem e-mail de confirmação**: o app não manda e-mail, então não confirma o endereço no cadastro nem tem "esqueci minha senha". Quem esquecer a senha depende de quem cuida do servidor: `python -m scripts.redefinir_senha <e-mail>`, com o `DATABASE_URL` do banco em uso.
- **Limites de tentativa em memória**: o contador de tentativas de login zera quando o serviço reinicia (no plano gratuito do Render, ao acordar).
- **Google Agenda**: enquanto o app OAuth estiver em "Teste" no Google Cloud, o Google derruba a permissão a cada 7 dias (a Agenda avisa e pede para conectar de novo); em "Em produção" ela não vence. Evento do Google com convidados, ou criado por outra pessoa, só se lê aqui. De um evento que se repete, o que muda aqui vale só para aquele dia. Eventos que já tinham passado há mais de 7 dias quando a conta foi conectada não vão para o Google. O token de longo prazo fica no Postgres, sem criptografia própria.

## Licença

[MIT](LICENSE)
