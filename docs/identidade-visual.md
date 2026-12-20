# Identidade visual

<img alt="Logo, paleta, cores dos gráficos e tipografia do AssessorIA nos temas claro e escuro" src="marca/identidade.webp">

A fonte da verdade é o código: os valores vivem como variáveis em [frontend/assets/css/base.css](../frontend/assets/css/base.css) e, para gráficos, em [graficos.css](../frontend/assets/css/graficos.css).

## Logo

Um "A" sem travessa, com um ponto no lugar dela: o "i" de IA.

<table>
  <tr>
    <td align="center"><img alt="Ícone no tema claro" src="marca/icone-claro.svg" width="96"></td>
    <td align="center"><img alt="Ícone no tema escuro" src="marca/icone-escuro.svg" width="96"></td>
  </tr>
  <tr>
    <td align="center">Tema claro</td>
    <td align="center">Tema escuro</td>
  </tr>
</table>

| Arquivo | Uso |
|---|---|
| [icone-claro.svg](marca/icone-claro.svg) · [icone-escuro.svg](marca/icone-escuro.svg) | Ícone, em qualquer tamanho |
| [logo-claro.png](marca/logo-claro.png) · [logo-escuro.png](marca/logo-escuro.png) | Ícone com o nome, em fundo transparente |
| [banner.webp](marca/banner.webp) | Topo do README |
| [social-preview.png](marca/social-preview.png) | Prévia de link, 1280 × 640 |
| [favicon.svg](../frontend/assets/favicon.svg) | Aba do navegador, com traço mais grosso para ler bem a 16 px |

Regras de uso:

- escreva **AssessorIA**, com "IA" em maiúsculas e na cor da marca;
- use a versão clara em fundo claro e a versão escura em fundo escuro;
- não mude as proporções, as cores nem a posição do ponto.

## Cores

Uma cor de destaque só. O resto da interface é neutro, e verde, âmbar e vermelho ficam para estados.

| Papel | Variável | Claro | Escuro |
|---|---|---|---|
| Marca | `--brand` | `#047857` | `#34D399` |
| Texto sobre a marca | `--brand-ink` | `#FFFFFF` | `#03251C` |
| Links e destaques | `--brand-text` | `#047857` | `#6EE7B7` |
| Fundo | `--bg` | `#F6F7F9` | `#0B0E13` |
| Superfície | `--surface` | `#FFFFFF` | `#12161D` |
| Borda | `--border` | `#E4E7EC` | `#232A35` |
| Texto | `--text` | `#0B1220` | `#ECEFF4` |
| Texto secundário | `--text-2` | `#475467` | `#A6AFBD` |
| Sucesso | `--ok` | `#067647` | `#4ADE80` |
| Atenção | `--warn` | `#B54708` | `#FBBF24` |
| Erro | `--danger` | `#D92D20` | `#F87171` |

Nos gráficos, as séries seguem sempre a mesma ordem: verde, laranja, azul, rosa, amarelo e roxo.

## Tipografia

- **IBM Plex Sans** nos títulos e no texto, com peso 600 e espaçamento levemente fechado nos títulos.
- **IBM Plex Mono** em códigos, horários e identificadores.

## Temas

Claro e escuro usam `light-dark()`. Sem escolha salva, vale o tema do sistema; a escolha manual fica em Configurações.
