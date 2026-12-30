# Contas e segurança

Cada pessoa cria a própria conta e só vê os próprios lançamentos, eventos, quadro, metas, limites, conversas e perfil.

## Isolamento entre contas

Toda tabela com dados de uma pessoa tem `user_id`, e quem aplica o filtro é o próprio Postgres, com Row-Level Security:

- as consultas do app rodam com o papel `assessoria_app`, sem `BYPASSRLS`, e com `app.user_id` definido na conexão;
- sem conta definida, nenhuma linha aparece e nenhuma é gravada;
- uma consulta que esqueça o `WHERE user_id` continua presa à conta.

A cada subida, `app/infra/schema.py` cria o que falta, migra o que for antigo e confere se o filtro vale de fato. Se a conferência falhar, nenhuma conexão de usuário é aberta. No MongoDB e no Qdrant, o filtro por `user_id` é feito no código.

## Conta dona

É criada na primeira subida, com o login de `ACESSO_WEB_USUARIO` e a primeira senha em `ACESSO_WEB_SENHA`. Depois disso a senha vive no banco e é trocada em Configurações. Só ela usa o WhatsApp, o Google Agenda e o Monitoramento, porque o número e a agenda conectados são de uma pessoa só.

## Senhas e sessões

- **Senhas**: Argon2id, mínimo de 8 caracteres, sem as mais comuns. Trocar a senha encerra a sessão nos outros aparelhos.
- **Sessão**: cookie `HttpOnly`, `SameSite=Lax` e `Secure` no HTTPS, válido por 7 dias (30 no app Android). O banco guarda só o hash do token.
- **Cache no aparelho**: o service worker guarda CSS, JS e o HTML das telas, que não tem dado da conta. Respostas da API nunca são guardadas, e a tela de login apaga as telas.
- **Origem**: requisições que mudam dados precisam vir do próprio site.
- **Tentativas**: login e cadastro têm limite por IP e por e-mail. O contador fica em memória e zera quando o serviço reinicia.
- **Cadastro**: aberto por padrão. `CADASTRO_ABERTO=false` fecha; `CADASTRO_CONVITE=<código>` exige um código.

O app não manda e-mail. Quem esquecer a senha depende de quem cuida do servidor:

```bash
python -m scripts.redefinir_senha pessoa@exemplo.com
```

## Proteções da conversa

| Camada | O que cobre |
|---|---|
| Guardrail de entrada | Prompt injection, pedidos de dados internos, abuso, ilícitos e indicação de ativos |
| Guardrail de saída | Dado pessoal na resposta e promessas de rentabilidade |
| Juiz de fidelidade | Números, datas e afirmações sem apoio no que as tools devolveram |
| Transação do turno | Escrita de uma resposta recusada não permanece |

CPF, CNPJ, telefone, conta e cartão são trocados por marcadores na checagem de entrada e no histórico salvo. Os agentes recebem a mensagem original, porque precisam dela para executar o pedido; portanto, esse texto chega aos provedores dos modelos.

## Segredos

Nenhuma chave fica no repositório. Localmente elas vêm do `.env`, ignorado pelo git; no Render, do painel de variáveis. O token de longo prazo do Google Agenda fica no Postgres, sem criptografia própria.

O webhook do WhatsApp só aceita mensagens com a assinatura da Meta (`X-Hub-Signature-256`) e de números autorizados.
