# API

Todas as rotas pedem login, menos `/health`, `/webhook/whatsapp`, as rotas de entrada em `/auth` e as páginas públicas. A conta vem do cookie de sessão. Com uma sessão aberta, a documentação interativa fica em `/docs`.

## Conversa

| Método | Rota | Descrição |
|---|---|---|
| `POST` | `/chat` | Envia `session_id` e `pergunta` (ou `imagem`, um print em data URL) e recebe a resposta, os gráficos e, se houver, as transações lidas do print |
| `POST` | `/chat/stream` | A mesma conversa contada ao vivo em NDJSON. É a rota que o chat web usa |
| `POST` | `/chat/print/confirmar` | Lança as transações conferidas de um print (409 se ele já foi lançado) |
| `GET` | `/sessions?limite=50` | Conversas da conta, da mais recente para a mais antiga |
| `GET` | `/sessions/{id}/mensagens` | Mensagens de uma conversa, com hora, especialista e gráficos |
| `POST` | `/sessions/{id}/iniciar` | Abre uma sessão explicitamente (opcional) |
| `POST` | `/sessions/{id}/encerrar` | Encerra a conversa e grava o resumo na memória |
| `DELETE` | `/sessions/{id}` | Apaga a conversa e os resumos dela |

## Finanças

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/financeiro/painel?mes=AAAA-MM` | Todos os números do painel do mês |
| `GET` | `/financeiro/extrato` | Lançamentos filtrados (`de`, `ate`, `tipo`, `categoria`, `busca`, `pagina`), 50 por página |
| `GET` | `/financeiro/extrato.csv` | O mesmo filtro, em CSV |
| `GET` | `/financeiro/categorias` | Nomes das categorias |
| `POST` | `/financeiro/lancamentos` | Cria um lançamento |
| `PUT` `DELETE` | `/financeiro/lancamentos/{id}` | Edita os campos enviados ou apaga o lançamento |
| `POST` | `/financeiro/importar-print` | Lê um print e devolve as transações, sem gravar |
| `POST` | `/financeiro/lancamentos/lote` | Cria os lançamentos conferidos, todos ou nenhum |
| `GET` | `/financeiro/lancamentos/resumo` | Quantos lançamentos existem e quanto somam |
| `POST` | `/financeiro/lancamentos/limpar` | Apaga todos os lançamentos. Exige `{"confirmacao": "APAGAR"}` e guarda uma cópia |

## Agenda

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/agenda/eventos?de=AAAA-MM-DD&ate=AAAA-MM-DD` | Eventos do período (até 100 dias), no horário de Brasília |
| `POST` | `/agenda/eventos` | Cria um evento. Em dia inteiro, `fim` é a meia-noite do dia seguinte ao último |
| `PATCH` `DELETE` | `/agenda/eventos/{id}` | Edita os campos enviados ou cancela o evento |
| `POST` | `/agenda/eventos/{id}/restaurar` | Desfaz o cancelamento |
| `PATCH` `DELETE` | `/agenda/google/{id}` | Muda ou apaga um evento que só existe no Google |
| `POST` | `/agenda/google/{id}/restaurar` | Desfaz a exclusão no Google |
| `GET` | `/google/estado` | Situação da conexão com o Google Agenda |
| `GET` | `/google/conectar` | Inicia o login OAuth, que volta por `/google/retorno` |
| `POST` | `/google/sincronizar` | Envia agora o que estiver pendente |
| `POST` | `/google/desconectar` | Revoga a permissão |

## Quadro do dia

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/quadro?data=AAAA-MM-DD` | Cartões, ponto e compromissos do dia (padrão: hoje) |
| `POST` | `/quadro/cartoes` | Cria um cartão |
| `PATCH` `DELETE` | `/quadro/cartoes/{id}` | Edita os campos enviados ou exclui o cartão |
| `POST` | `/quadro/cartoes/{id}/mover` | Muda a coluna e a ordem |
| `PUT` `DELETE` | `/quadro/ponto/{dia}` | Bate ou apaga o ponto do dia |

## Conta

| Método | Rota | Descrição |
|---|---|---|
| `POST` | `/auth/cadastro` | Cria uma conta |
| `POST` | `/auth/login` `/auth/logout` | Entra ou sai |
| `GET` | `/auth/sessao` | Quem está logado e se o cadastro está aberto |
| `GET` `PATCH` | `/auth/conta` | Lê ou altera nome e e-mail |
| `POST` | `/auth/senha` | Troca a senha |
| `POST` | `/auth/sair-dos-outros` | Encerra a sessão nos outros aparelhos |
| `POST` | `/perfil` | Grava o perfil financeiro |

## Operação

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/health` | Situação da API, do banco e das variáveis obrigatórias |
| `GET` | `/monitor` | Latência, erros, tokens e custo (só a conta dona) |
| `GET` `POST` | `/webhook/whatsapp` | Verificação e recebimento de mensagens da Meta |
