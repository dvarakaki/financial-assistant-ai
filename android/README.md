# AssessorIA para Android

App nativo em Kotlin e Jetpack Compose, feito para o Android Studio. As telas são
do Android, sem WebView; os dados vêm da mesma API do site.

| No app | Como funciona |
|---|---|
| Telas | Conversa, Quadro, Agenda, Painel e Extrato na barra de baixo |
| Dados na hora | Cada tela mostra o último resultado guardado enquanto busca o novo, ou o esqueleto na primeira vez |
| Conversa | Resposta ao vivo com os passos, gráficos e a conferência do print antes de lançar |
| Compartilhar | Um print do banco (ou um texto) enviado de outro app chega anexado à conversa |
| Lembretes | Notificação antes dos compromissos, mesmo com o app fechado |
| Bloqueio | Digital, rosto ou senha do celular ao abrir |
| Extrato | O CSV é salvo em Downloads |
| Atalhos | Segurar o ícone: nova conversa, agenda, quadro e extrato |

Lembretes e bloqueio começam desligados: toque nas suas iniciais, no alto da tela.

A agenda dos lembretes é atualizada ao abrir o app e, com eles ligados, a cada 3
horas. Um compromisso criado em outro lugar (WhatsApp, computador) para dali a
pouco pode ficar sem aviso.

## Código

Tudo em `app/src/main/kotlin/br/com/assessoria/app/`:

| Arquivo | O que tem |
|---|---|
| `MainActivity.kt` | Entrada do app, bloqueio e o que chega de outros apps |
| `App.kt` | Navegação entre as telas e o estado de uma conta |
| `Rede.kt`, `Modelos.kt` | Chamadas à API, sessão, respostas guardadas |
| `Tema.kt`, `Pecas.kt`, `Icones.kt`, `Graficos.kt` | Cores, componentes, ícones (Lucide) e gráficos |
| `Entrada.kt`, `Conversa.kt`, `Quadro.kt`, `Agenda.kt`, `Painel.kt`, `Extrato.kt`, `Configuracoes.kt` | Uma tela cada |
| `Lembretes.kt` | Alarmes e atualização em segundo plano |

A fonte é a IBM Plex Sans (licença SIL OFL 1.1), reduzida aos caracteres latinos.

## Compilar

Abra a pasta `android/` no Android Studio (SDK 37). Crie `android/local.properties`:

```properties
sdk.dir=C\:/Users/voce/AppData/Local/Android/Sdk
assessoria.url=https://seu-servidor.exemplo
```

Para assinar a versão de instalação, `android/keystore.properties` aponta para a
chave (`arquivo`, `apelido`, `senha`). Os dois arquivos e a chave ficam fora do
repositório. **Guarde a chave**: sem ela, uma versão nova não atualiza a
instalada.

```powershell
.\gradlew assembleRelease
```

O APK sai em `~/.assessoria-build/app/outputs/apk/release/`. A cada versão nova,
aumente `versionCode` em `app/build.gradle`.

A variante `debug` aceita `http://localhost` para testar com o servidor local:

```powershell
.\gradlew assembleDebug "-Passessoria.url=http://localhost:8000"
adb reverse tcp:8000 tcp:8000
```

Com `-Pr8`, a variante `debug` passa pela mesma otimização da versão final. Teste
assim antes de publicar.

Se o build parar em `Unable to establish loopback connection`, defina
`JAVA_TOOL_OPTIONS=-Djdk.net.unixdomain.tmpdir=C:/uma/pasta/curta`.

## iPhone

Não há app nativo (precisa de um Mac e conta de desenvolvedor Apple). O site é
instalável: no Safari, **Compartilhar → Adicionar à Tela de Início**. Abre em
tela cheia, com as mesmas abas.
