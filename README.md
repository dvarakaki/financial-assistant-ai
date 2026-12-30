<div align="center">

<img alt="AssessorIA: suas finanças e sua agenda, com um assessor que conhece você" src="docs/marca/banner.webp" width="100%">

<br><br>

[![Python](https://img.shields.io/badge/Python-3.13-047857?style=flat-square&logo=python&logoColor=white)](.python-version)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.141-047857?style=flat-square&logo=fastapi&logoColor=white)](requirements.txt)
[![LangChain](https://img.shields.io/badge/LangChain-1.3-047857?style=flat-square&logo=langchain&logoColor=white)](docs/arquitetura.md)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-RLS-047857?style=flat-square&logo=postgresql&logoColor=white)](docs/seguranca.md)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-047857?style=flat-square)](LICENSE)

**[Telas](#telas)** · **[Arquitetura](#arquitetura)** · **[Como rodar](#como-rodar)** · **[Identidade visual](#identidade-visual)** · **[Documentação](#documentação)**

</div>

## O que é

O AssessorIA é um assistente de finanças pessoais e agenda. Você escreve como falaria com alguém ("gastei 48,90 no almoço, no pix"), e um sistema multiagente entende o pedido, consulta ou grava num banco de dados real e responde em português, pelo navegador ou pelo WhatsApp.

O que ele tem de diferente é a conferência. Antes de a resposta aparecer, um **juiz de fidelidade** a compara com o que as ferramentas devolveram. Se os dados não sustentam a resposta, ela não é mostrada e nada do que aquele turno gravou permanece.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/telas/conversa-escuro.webp">
  <img alt="Conversa com a pergunta 'Quanto gastei por categoria este mês?' respondida com um gráfico de barras" src="docs/telas/conversa-claro.webp">
</picture>

## Telas

<table>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/telas/registro-pela-conversa-escuro.webp">
        <img alt="Um gasto lançado e um compromisso remarcado pela conversa" src="docs/telas/registro-pela-conversa-claro.webp">
      </picture>
      <p><b>Registrar conversando</b><br>Lança o gasto, avisa quanto resta do limite e remarca compromissos.</p>
    </td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/telas/print-do-extrato-escuro.webp">
        <img alt="Cartão com as transações lidas de um print, todas editáveis" src="docs/telas/print-do-extrato-claro.webp">
      </picture>
      <p><b>Print do extrato</b><br>Lê o print do banco e só lança depois que você confere e confirma.</p>
    </td>
  </tr>
  <tr>
    <td valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/telas/painel-escuro.webp">
        <img alt="Painel financeiro com entradas, gastos, saldo e ritmo do mês" src="docs/telas/painel-claro.webp">
      </picture>
      <p><b>Painel financeiro</b><br>Resumo do mês, projeção, metas, limites e análises.</p>
    </td>
    <td valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/telas/extrato-escuro.webp">
        <img alt="Extrato com filtros, totais e lançamentos por dia" src="docs/telas/extrato-claro.webp">
      </picture>
      <p><b>Extrato</b><br>Filtros, edição, saldo por dia e exportação em CSV.</p>
    </td>
  </tr>
  <tr>
    <td valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/telas/agenda-escuro.webp">
        <img alt="Agenda na visão de semana" src="docs/telas/agenda-claro.webp">
      </picture>
      <p><b>Agenda</b><br>Dia, semana e mês, com arrastar e soltar e Google Agenda nas duas vias.</p>
    </td>
    <td valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/telas/quadro-escuro.webp">
        <img alt="Quadro do dia com as colunas A fazer, Fazendo, Aguardando e Feito" src="docs/telas/quadro-claro.webp">
      </picture>
      <p><b>Quadro do dia</b><br>Um kanban diário que o assessor também lê e atualiza.</p>
    </td>
  </tr>
</table>

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/telas/celular-escuro.webp">
    <img alt="Conversa, painel e quadro do dia no celular" src="docs/telas/celular-claro.webp" width="760">
  </picture>
  <br>
  <sub>As telas se adaptam ao celular e aos temas claro e escuro. Os dados das imagens são fictícios.</sub>
</div>

<br>

Cada recurso está explicado em [docs/funcionalidades.md](docs/funcionalidades.md).

## No celular

O AssessorIA também é um app. No Android, é um [app nativo](android/README.md) em Kotlin e Jetpack Compose, com envio de prints por "Compartilhar", lembretes e bloqueio por biometria. No iPhone, o site pode ser adicionado à Tela de Início.

## Arquitetura

```mermaid
flowchart TD
    U([Chat web ou WhatsApp]) --> GE{Guardrail<br/>de entrada}
    GE -- barrada --> B([Recusa])
    GE -- aprovada --> R[Roteador]
    R --> F[Financeiro<br/>lançamentos, metas, limites]
    R --> A[Agenda<br/>eventos e quadro do dia]
    R --> Q[FAQ<br/>RAG sobre PDF]
    F & A --> O[Orquestrador]
    O & Q --> GS[Guardrail de saída]
    R -- conversa simples --> GS
    GS --> J{Juiz de<br/>fidelidade}
    J -- apoiada pelos dados --> C[COMMIT] --> OK([Resposta])
    J -- sem evidência --> N[Escritas descartadas] --> S([Frase segura])

    F & A <-.-> PG[(PostgreSQL)]
    R & F & A <-.-> M[(MongoDB e Qdrant<br/>memória)]
    Q <-.-> M

    classDef marca fill:#047857,stroke:#065F46,color:#ffffff
    class R,F,A,Q,O marca
```

| Decisão | Por quê |
|---|---|
| **Uma transação por turno** | As ferramentas gravam sem `COMMIT`. Só a aprovação do juiz confirma; erro, recusa ou queda do processo descartam tudo |
| **Isolamento no banco** | Cada conta só vê os próprios dados por Row-Level Security do PostgreSQL, e não por um `WHERE` que alguém pode esquecer |
| **Contas em Python, não no modelo** | Metas, limites e painel são calculados em código. O modelo escolhe a consulta, e o juiz tem números exatos para conferir |
| **Modelos reservas** | Se o Gemini falha ou fica sem cota, os modelos da Groq assumem |

O fluxo completo, as ferramentas de cada agente e o mapa do código estão em [docs/arquitetura.md](docs/arquitetura.md).

### Stack

| Camada | Tecnologia |
|---|---|
| API | FastAPI, Uvicorn, Pydantic |
| Agentes | LangChain (`create_agent`) |
| Modelos | Google Gemini (especialistas e leitura de imagem), Groq (roteador, orquestrador, guardrails e reservas), TypeSafe (juiz) |
| Dados | PostgreSQL (finanças, agenda e contas), MongoDB (conversas e perfil), Qdrant (memória e FAQ) |
| Integrações | Google Calendar API, WhatsApp Cloud API |
| Frontend | HTML, CSS e JavaScript, sem etapa de build |
| Deploy | Render, por Blueprint |

## Como rodar

Você precisa de Python 3.13, PostgreSQL, MongoDB, Qdrant e chaves do Gemini, da Groq e da TypeSafe.

```bash
git clone https://github.com/dvarakaki/financial-assistant-ai.git
cd financial-assistant-ai

python -m venv .venv
.venv\Scripts\activate                  # Windows
# source .venv/bin/activate             # Linux e macOS

pip install -r requirements.txt
cp .env.example .env                    # preencha com as suas credenciais

python -m scripts.preparar_qdrant       # só na primeira vez
python -m scripts.ingest_faq            # só na primeira vez

python -m uvicorn app.main:app --reload
```

O app abre em `http://127.0.0.1:8000`, e as tabelas do PostgreSQL são criadas na primeira subida. As variáveis de ambiente, o deploy no Render e a configuração do Google Agenda e do WhatsApp estão em [docs/instalacao.md](docs/instalacao.md).

## Estrutura

```text
├── android/        app Android
├── app/            API, agentes e regras de negócio
│   ├── infra/      PostgreSQL e Qdrant
│   ├── routes/     rotas HTTP
│   └── tools/      ferramentas dos agentes
├── frontend/       telas, estilos e scripts
├── scripts/        preparação do Qdrant, ingestão do FAQ e redefinição de senha
├── data/           PDF usado pelo FAQ
├── docs/           documentação, telas e marca
└── render.yaml     deploy
```

## Identidade visual

<img alt="Logo, paleta, cores dos gráficos e tipografia do AssessorIA nos temas claro e escuro" src="docs/marca/identidade.webp">

A marca é um "A" sem travessa, com um ponto no lugar dela: o "i" de IA. Os arquivos e as regras de uso estão em [docs/identidade-visual.md](docs/identidade-visual.md).

## Documentação

| Documento | Conteúdo |
|---|---|
| [Funcionalidades](docs/funcionalidades.md) | O que cada tela faz, exemplos de pedidos e limitações |
| [Arquitetura](docs/arquitetura.md) | Fluxo de um turno, agentes, memória e mapa do código |
| [Instalação e deploy](docs/instalacao.md) | Ambiente local, variáveis, Render, Google Agenda e WhatsApp |
| [API](docs/api.md) | Todas as rotas |
| [Contas e segurança](docs/seguranca.md) | Isolamento, sessões, senhas e proteções da conversa |
| [Identidade visual](docs/identidade-visual.md) | Logo, cores e tipografia |
| [Decisão: o juiz e a escrita](docs/decisoes/juiz-e-escrita.md) | Por que a gravação espera o juiz, com testes |
| [Decisão: perfil do usuário](docs/decisoes/perfil-do-usuario.md) | Onde o perfil é guardado e como é consultado |

## Aviso

O AssessorIA é um projeto de estudo. Ele pode cometer erros, não indica ativos e não substitui um profissional de investimentos.

## Licença

Distribuído sob a licença [MIT](LICENSE). Feito por [Arakaki](https://github.com/dvarakaki).
