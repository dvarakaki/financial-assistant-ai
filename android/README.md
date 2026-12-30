# AssessorIA para Android

App nativo (Java, sem bibliotecas de terceiros) sobre o mesmo servidor do site.
As telas rodam numa WebView; o app acrescenta o que um site não faz.

| No app | Como funciona |
|---|---|
| Abertura | A marca se desenha na tela verde e some quando a tela está pronta |
| Telas na hora | O esqueleto da tela aparece antes da resposta do servidor (`frontend/sw.js`) |
| Abas | Conversa, Quadro, Agenda, Painel e Extrato na parte de baixo |
| Compartilhar | Um print do banco (ou um texto) enviado de outro app chega anexado à conversa |
| Lembretes | Notificação antes dos compromissos, mesmo com o app fechado |
| Bloqueio | Digital ou senha do celular ao abrir |
| Extrato | O CSV é salvo em Downloads |
| Atalhos | Segurar o ícone: nova conversa, agenda, quadro e extrato |

Lembretes e bloqueio começam desligados: **Configurações → Aplicativo**.

Os lembretes são atualizados quando o app é aberto ou deixado. Um compromisso
criado em outro lugar (WhatsApp, computador) só ganha lembrete depois disso.

## Compilar

Precisa do Android Studio (SDK 36). Crie `android/local.properties`:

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

Se o build parar em `Unable to establish loopback connection`, defina
`JAVA_TOOL_OPTIONS=-Djdk.net.unixdomain.tmpdir=C:/uma/pasta/curta`.

## iPhone

Não há app nativo (precisa de um Mac e conta de desenvolvedor Apple). O site é
instalável: no Safari, **Compartilhar → Adicionar à Tela de Início**. Abre em
tela cheia, com as mesmas abas.
