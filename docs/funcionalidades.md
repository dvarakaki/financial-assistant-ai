# Funcionalidades

O que dá para fazer em cada parte do AssessorIA. As imagens usam dados fictícios.

## Conversa

Os especialistas entendem pedidos soltos: deduzem o que a frase deixa claro (título, categoria, "dia 16" como o próximo dia 16) e perguntam só o que falta, numa pergunta só. A resposta seguinte ("às 14h") completa o pedido sem repetir nada.

| Você diz | O que acontece |
|---|---|
| "Gastei 48,90 no almoço hoje, no pix" | Lança o gasto e avisa quanto resta do limite da categoria |
| "Quanto gastei por categoria este mês?" | Responde com um gráfico montado dos seus lançamentos |
| "Quero comprar um celular de 3.500, vamos fazer uma meta?" | Cria a meta e propõe ritmos de 3, 6, 10 e 12 meses |
| "Quero gastar no máximo 800 com comida por mês" | Define um limite mensal para a categoria |
| "Remarca o dentista para quarta às 16h" | Muda o evento na agenda |
| "O que eu tenho pra hoje?" | Lê o quadro do dia e os compromissos |

Enquanto a resposta não chega, a tela mostra cada passo do fluxo e o resumo do raciocínio do modelo. O histórico fica no menu lateral, e uma conversa reaberta volta com os gráficos que você viu.

## Print do extrato

Anexe, cole ou arraste um print do banco para a conversa. O Gemini lê as transações e devolve um cartão em que todo valor pode ser corrigido. **Nada é lançado antes da sua confirmação**, e o que já parece estar no extrato vem desmarcado. Também funciona pela tela Extrato.

Aceita PNG, JPG e WebP de até 5 MB e lê até 60 transações por vez.

## Painel financeiro

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="telas/painel-completo-escuro.webp">
  <img alt="Painel financeiro completo, com resumo do mês, metas, limites, categorias e análises" src="telas/painel-completo-claro.webp">
</picture>

- **Resumo do mês**: entradas, gastos, saldo e o que foi guardado, cada um comparado ao mesmo trecho do mês anterior.
- **Ritmo**: quanto já foi gasto, média por dia e projeção até o fim do mês.
- **Metas e limites**: o progresso de cada meta e quanto ainda cabe em cada limite, por dia, até o mês fechar.
- **Análises**: categorias com variação, maiores gastos, gastos que se repetem, dia da semana e os últimos 6 meses.

## Extrato

Todos os lançamentos, com filtro por período, tipo, categoria e texto, e o saldo ao fim de cada dia. Dá para criar, editar e apagar um lançamento sem passar pelo chat, importar um print e baixar o resultado em CSV.

## Metas de economia

Guardar dinheiro numa meta não é gasto: os aportes ficam à parte e não mexem no saldo. "Consigo guardar 400 por mês" ajusta a previsão, e "guardei 300 pro celular" anota o aporte.

## Limites de gasto

Um teto por mês, para uma categoria ou para o gasto total. Cada gasto que mexe num limite volta com a situação dele: quanto já foi usado, quanto resta e se está acima do ritmo.

## Agenda

Visões de dia, semana e mês, com o mês em miniatura e os próximos compromissos. Clicar ou arrastar num horário vazio cria um evento; arrastar um evento muda o dia e a hora; puxar a borda de baixo muda o fim. Excluir tem "Desfazer". Há eventos de dia inteiro, cores, local e notas.

Atalhos: `T` (hoje), `D` `W` `M` (visões), `J` `K` ou setas (navegar), `C` (novo evento).

### Google Agenda

A sincronização é nas duas vias. O que muda na agenda vai para o Google em segundo plano, e os eventos do Google aparecem na agenda, no quadro do dia e para o assessor. Os que são seus e não têm convidados podem ser editados daqui; os outros são só leitura. Só a conta dona do servidor conecta o Google.

## Quadro do dia

Um kanban com as colunas A fazer, Fazendo, Aguardando e Feito, mais o ponto do dia e os compromissos da agenda. O que não terminou continua no quadro no dia seguinte. O assessor também mexe nele: "bata meu ponto", "terminei a planilha de custos".

## Perfil financeiro

Renda, gasto fixo, horizonte, perfil de investidor e restrições em texto livre, como "preciso de uma reserva para o carro". O assessor consulta esse cadastro para aconselhar, mas nunca o altera pela conversa. O motivo está em [decisoes/perfil-do-usuario.md](decisoes/perfil-do-usuario.md).

## FAQ

Perguntas sobre as regras do próprio AssessorIA são respondidas a partir de um PDF, com busca por significado no Qdrant.

## WhatsApp

O mesmo assessor, com o mesmo fluxo do chat web, pela Cloud API da Meta. Atende só os números autorizados e só mensagens de texto. Tudo o que chega por lá pertence à conta dona do servidor. A configuração está em [instalacao.md](instalacao.md#whatsapp).

## Limitações conhecidas

- **Fechar a aba não gera resumo.** Só "Nova conversa" e a troca de conversa encerram a sessão. Sem isso a conversa fica no histórico, mas fora da memória de longo prazo.
- **Metas e limites só pela conversa.** O painel mostra os dois; criar, alterar e remover é com o assessor.
- **Agenda sem repetição nem convidados.** Os eventos são avulsos e não mandam convite. Num evento do Google que se repete, a mudança vale só para aquele dia.
- **Sem e-mail.** O app não confirma o endereço no cadastro nem tem "esqueci minha senha". Veja [como redefinir uma senha](seguranca.md#senhas-e-sessões).
- **Cota dos modelos.** Nos planos gratuitos, a cota do Gemini é diária. Sem ela, o modelo reserva aceita poucos tokens por minuto e não dá conta de conversas longas.
- **Google em modo de teste.** Enquanto o app OAuth estiver em "Teste" no Google Cloud, a permissão vence a cada 7 dias.
