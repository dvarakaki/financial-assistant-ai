# Arquitetura

Como o AssessorIA recebe uma mensagem, decide quem responde, mexe nos dados e confere a resposta antes de mostrá-la.

- [Visão do sistema](#visão-do-sistema)
- [Um turno, do começo ao fim](#um-turno-do-começo-ao-fim)
- [Agentes, modelos e tools](#agentes-modelos-e-tools)
- [A escrita só vale depois do juiz](#a-escrita-só-vale-depois-do-juiz)
- [Memória](#memória)
- [Resposta ao vivo e gráficos](#resposta-ao-vivo-e-gráficos)
- [Onde cada dado fica](#onde-cada-dado-fica)
- [Observabilidade](#observabilidade)
- [Mapa do código](#mapa-do-código)

## Visão do sistema

```mermaid
flowchart LR
    subgraph canais[Canais]
        WEB[Chat e telas web]
        WA[WhatsApp]
    end
    subgraph app[FastAPI]
        AUTH[Login e sessão]
        ROTAS[Rotas das telas]
        FLUXO[Fluxo multiagente]
        DOM[Domínio: agenda, quadro,<br/>metas, limites, extrato]
    end
    subgraph ia[Modelos]
        GEM[Gemini]
        GROQ[Groq]
        JEV[Juiz TypeSafe]
    end
    subgraph dados[Dados]
        PG[(PostgreSQL<br/>com RLS)]
        MG[(MongoDB)]
        QD[(Qdrant)]
    end
    WEB --> AUTH
    AUTH --> ROTAS --> DOM
    AUTH --> FLUXO
    WA -- webhook assinado --> FLUXO
    FLUXO --> DOM --> PG
    FLUXO --> GEM & GROQ & JEV
    FLUXO --> MG & QD
    DOM <--> GA[Google Agenda]
```

O frontend é HTML, CSS e JavaScript sem etapa de build, servido pelo próprio FastAPI. Cada rota só valida a entrada e chama o domínio; as tools dos agentes usam as mesmas funções de domínio que as telas. É por isso que um evento marcado na conversa aparece no calendário e um limite mostra os mesmos números no chat e no painel.

## Um turno, do começo ao fim

Tudo acontece em `executar_fluxo_assessor` ([app/graph.py](../app/graph.py)), uma função linear usada pelo chat web e pelo WhatsApp.

```mermaid
flowchart TD
    U([Mensagem do usuário]) --> GE{Guardrail<br/>de entrada}
    GE -- barrada --> B([Mensagem fixa de recusa])
    GE -- aprovada --> R[Roteador]
    R -- finanças --> F[Especialista financeiro]
    R -- agenda --> A[Especialista de agenda]
    R -- regras do app --> Q[FAQ com RAG]
    R -- conversa simples --> GS
    F --> O[Orquestrador]
    A --> O
    O --> GS[Guardrail de saída]
    Q --> GS
    GS --> J{Juiz de<br/>fidelidade}
    J -- apoiada pelos dados --> C[COMMIT no Postgres]
    C --> OK([Resposta e gráfico])
    J -- sem evidência --> N[Escritas do turno descartadas]
    N --> S([Frase segura])

    classDef marca fill:#047857,stroke:#065F46,color:#ffffff
    class R,F,A,Q,O marca
```

| Passo | O que faz |
|---|---|
| **Guardrail de entrada** | Do mais barato ao mais caro: padrões de prompt injection, pedidos de dados internos e, por fim, uma classificação por modelo (ofensivo, perigoso, ilícito, político, indicação de ativo). Trabalha sobre o texto com CPF, CNPJ, telefone, conta e cartão trocados por marcadores |
| **Roteador** | Escolhe o especialista. Se responde sozinho um pedido de finanças ou agenda, a resposta é descartada e o especialista assume |
| **Especialista** | Consulta e grava pelas tools. Se afirma que gravou sem nenhuma tool de escrita ter gravado, recebe um aviso e tenta mais uma vez ([app/escritas.py](../app/escritas.py)) |
| **Orquestrador** | Reescreve o resultado em linguagem natural. Não pode transformar "quer que eu lance?" em "lancei" |
| **Guardrail de saída** | Remove dado pessoal que tenha sobrado e revisa promessas de rentabilidade ou recomendação de ativo |
| **Juiz** | Compara a resposta com o que as tools devolveram no turno. Sem apoio, o usuário recebe "Não tenho evidência para afirmar isso." |

## Agentes, modelos e tools

Cada agente é montado com `langchain.agents.create_agent`. A data, a hora e um calendário curto entram no prompt a cada chamada, por um middleware `dynamic_prompt`, e não uma vez só quando o servidor sobe.

| Agente | Modelo | Tools |
|---|---|---|
| Roteador | Groq | `buscar_historico` |
| Financeiro | Gemini | Lançamentos: `add_transaction`, `query_transactions`, `list_transactions`, `summarize_transactions`, `total_balance`, `daily_balance`, `update_transaction`, `remove_transaction`, `limpar_lancamentos`<br/>Metas: `criar_meta`, `registrar_aporte`, `consultar_metas`, `atualizar_meta`<br/>Limites: `limite_gasto`<br/>Perfil: `consultar_perfil_financeiro`, `buscar_restricoes_perfil`<br/>Memória: `buscar_historico` |
| Agenda | Gemini | Eventos: `add_event`, `query_events`, `alterar_evento`<br/>Quadro: `consultar_quadro`, `bater_ponto`, `adicionar_cartao`, `mover_cartao`<br/>Memória: `buscar_historico` |
| FAQ | Groq | `faq_retriever` |
| Orquestrador e guardrails | Groq | nenhuma |

**Reservas.** Quando o Gemini falha, o especialista passa para o `qwen3.8-27b` na Groq e depois para os `gpt-oss` (120b e 20b). Os passos que já usam o qwen caem direto nos `gpt-oss`. As instâncias estão em [app/llms.py](../app/llms.py).

**Contas fora do modelo.** Plano das metas, ritmo dos limites e números do painel são calculados em Python. O modelo escolhe a consulta; quem soma é o código. Isso também dá ao juiz os números exatos para conferir.

## A escrita só vale depois do juiz

Todas as escritas de um turno entram numa única transação do Postgres (`TransacaoTurno`, em [app/infra/db.py](../app/infra/db.py)), cada uma num `SAVEPOINT`. O `COMMIT` só acontece se o juiz aprovar a resposta; em qualquer outro caso a conexão fecha e o banco descarta tudo.

```mermaid
sequenceDiagram
    participant E as Especialista
    participant T as Tool
    participant P as Postgres
    participant J as Juiz
    E->>T: add_transaction(48,90, almoço)
    T->>P: SAVEPOINT + INSERT (sem commit)
    P-->>T: id real
    T-->>E: status ok
    E->>J: resposta + evidência das tools
    alt apoiada
        J->>P: COMMIT
    else sem evidência, erro ou tempo esgotado
        J->>P: conexão fechada, nada fica
    end
```

O juiz falha fechado: sem chave, com erro HTTP ou com tempo esgotado, nada é gravado. As alternativas consideradas e os testes estão em [decisoes/juiz-e-escrita.md](decisoes/juiz-e-escrita.md).

O envio para o Google Agenda segue a mesma regra: só é agendado depois do commit.

## Memória

| Tipo | O que é | Onde |
|---|---|---|
| **Curto prazo** | As últimas 8 mensagens da conversa vão junto da pergunta. É o que dá sentido a "confirmo" ou "às 14h" | MongoDB |
| **Longo prazo** | Ao encerrar a conversa, um resumo vira embedding. Os agentes o encontram por assunto com `buscar_historico` | MongoDB e Qdrant |
| **Perfil** | Renda, gasto fixo, horizonte e tipo de investidor. As restrições em texto livre são buscadas por significado | MongoDB e Qdrant |

O FAQ não usa memória de propósito: ele responde sobre as regras do app, não sobre o que a pessoa disse antes.

## Resposta ao vivo e gráficos

`POST /chat/stream` devolve NDJSON, um evento por linha: os passos do fluxo, cada tool chamada, o resumo do raciocínio do Gemini e, depois do juiz, o gráfico e o texto. A resposta nunca aparece antes de ser conferida. Os eventos estão descritos em [app/ao_vivo.py](../app/ao_vivo.py).

O modelo não escreve gráficos. Ele escolhe a consulta, e [app/graficos.py](../app/graficos.py) monta barras, colunas, participação ou tabela com os números que vieram do Postgres.

## Onde cada dado fica

| Banco | Conteúdo | Isolamento por conta |
|---|---|---|
| **PostgreSQL** | Lançamentos, categorias, eventos, quadro, metas, limites, contas, sessões de login e a conexão com o Google | Row-Level Security, aplicada pelo próprio banco |
| **MongoDB** | Conversas, resumos, perfil financeiro e controle das mensagens do WhatsApp | Filtro por `user_id` no código |
| **Qdrant** | `memoria_resumos`, `perfil_restricoes` e `faq_chunks` | Filtro por `user_id` no código (o FAQ é comum a todos) |

O esquema do Postgres é criado e migrado na subida do servidor ([app/infra/schema.py](../app/infra/schema.py)). Se a conferência do isolamento falhar, nenhuma conexão de usuário é aberta. Mais em [seguranca.md](seguranca.md).

## Observabilidade

A tela de Monitoramento, visível só para a conta dona do servidor, mostra latência média e p95, taxa de erro, bloqueios, tokens, custo estimado e quantas vezes um modelo reserva assumiu. As metas são p95 de até 8 s e até 5% de erros. Os números ficam na memória do processo e recomeçam quando ele reinicia. O LangSmith é opcional.

## Mapa do código

```text
app/
├── main.py               instancia o FastAPI, exige login e serve o frontend
├── config.py             único lugar que lê o .env
├── graph.py              agentes e fluxo de um turno
├── prompts.py            prompts e exemplos de cada agente
├── llms.py               modelos e reservas
├── guardrail.py          verificações de entrada e saída
├── juiz.py               fidelidade da resposta às evidências
├── escritas.py           confere se o que foi dito foi mesmo gravado
├── ao_vivo.py            eventos do POST /chat/stream
├── graficos.py           gráficos a partir do resultado das tools
├── memory.py             conversas, resumos e histórico
├── observabilidade.py    tokens, custo e latência por turno
├── auth.py · contas.py · senhas.py      login, sessões e senhas
├── agenda.py · google_agenda.py         eventos e sincronização
├── lancamentos.py · extrato.py · painel.py · limites.py · metas.py
├── print_extrato.py · print_chat.py     leitura de print do banco
├── quadro.py · perfil.py · schemas.py
├── infra/                Postgres (RLS, transação do turno, migração) e Qdrant
├── routes/               uma rota por assunto, só valida e chama o domínio
└── tools/                o que os agentes podem fazer
```
