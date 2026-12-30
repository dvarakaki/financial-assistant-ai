package br.com.assessoria.app

import android.Manifest
import android.content.Intent
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

@Composable
private fun Pagina(titulo: String, aoVoltar: () -> Unit, conteudo: @Composable () -> Unit) = Column(Modifier.fillMaxSize().imePadding()) {
    Cabecalho(titulo, aoVoltar = aoVoltar)
    Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(16.dp, 4.dp, 16.dp, 32.dp), Arrangement.spacedBy(14.dp)) { conteudo() }
}

@Composable
private fun Item(icone: ImageVector, titulo: String, detalhe: String? = null, perigo: Boolean = false, aoTocar: () -> Unit) = Row(
    Modifier.fillMaxWidth().tocavel(aoTocar = aoTocar).heightIn(min = 60.dp).padding(16.dp, 10.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically,
) {
    Icone(icone, if (perigo) cores.perigo else cores.marcaTexto, 21.dp)
    Column(Modifier.weight(1f)) {
        Text(titulo, style = letras.titleSmall, color = if (perigo) cores.perigo else cores.texto)
        if (detalhe != null) Text(detalhe, style = letras.bodySmall, color = cores.texto2)
    }
    Icone(Icones.ChevronRight, cores.texto3, 18.dp)
}

@Composable
private fun Chave(icone: ImageVector, titulo: String, detalhe: String, ligado: Boolean, aoMudar: (Boolean) -> Unit) = Row(
    Modifier.fillMaxWidth().toggleable(ligado, role = Role.Switch, onValueChange = aoMudar).padding(16.dp, 12.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically,
) {
    Icone(icone, cores.marcaTexto, 21.dp)
    Column(Modifier.weight(1f)) { Text(titulo, style = letras.titleSmall, color = cores.texto); Text(detalhe, style = letras.bodySmall, color = cores.texto2) }
    Switch(ligado, null)
}

@Composable
fun TelaAjustes(app: Estado, aoVoltar: () -> Unit, aoAbrir: (String) -> Unit, pedirDigital: (String, (Boolean) -> Unit) -> Unit, aoSair: () -> Unit) {
    val a = app.ajustes
    val contexto = LocalContext.current
    var sair by remember { mutableStateOf(false) }
    var limpar by remember { mutableStateOf(false) }
    fun ligarLembretes(sim: Boolean) {
        a.lembretes = sim
        Sincronia.ligar(contexto, sim)
        if (sim) app.tentar { Lembretes.atualizar(contexto) } else Lembretes.agendar(contexto)
    }
    val permissao = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        if (it) ligarLembretes(true) else app.avisar("Sem a permissão de notificações o app não consegue lembrar você.")
    }
    Pagina("Configurações", aoVoltar) {
        Cartao(espaco = 0.dp) {
            Item(Icones.UserCircle, app.usuario.nome.ifEmpty { "Sua conta" }, app.usuario.email) { aoAbrir("conta") }
            Item(Icones.Wallet, "Perfil financeiro", "Renda, gastos fixos e jeito de investir") { aoAbrir("perfil") }
        }
        Cartao {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                TituloDeSecao("Aparência")
                Segmentos(listOf("sistema" to "Do aparelho", "claro" to "Claro", "escuro" to "Escuro"), a.tema) { a.tema = it }
            }
        }
        Cartao(espaco = 0.dp) {
            Chave(Icones.Bell, "Lembretes da agenda", "Avisa antes de cada compromisso, mesmo com o app fechado", a.lembretes) {
                if (it && Build.VERSION.SDK_INT >= 33) permissao.launch(Manifest.permission.POST_NOTIFICATIONS) else ligarLembretes(it)
            }
            androidx.compose.animation.AnimatedVisibility(a.lembretes) {
                Column(Modifier.padding(16.dp, 0.dp, 16.dp, 14.dp)) {
                    Segmentos(listOf("0" to "Na hora", "10" to "10 min", "30" to "30 min", "60" to "1 hora"), a.antecedencia.toString()) { a.antecedencia = it.toInt(); Lembretes.agendar(contexto) }
                }
            }
            Chave(Icones.Fingerprint, "Bloquear com digital", "Pede a digital, o rosto ou a senha do aparelho para abrir", a.bloqueio) { sim ->
                pedirDigital(if (sim) "Ativar o bloqueio" else "Desativar o bloqueio") { if (it) a.bloqueio = sim }
            }
        }
        if (app.usuario.dono) DoGoogle(app)
        Cartao(espaco = 0.dp) {
            Item(Icones.Shield, "Política de privacidade") {
                runCatching { contexto.startActivity(Intent(Intent.ACTION_VIEW, (BuildConfig.SERVIDOR + "/privacidade.html").toUri())) }
            }
            Item(Icones.Trash, "Apagar todos os lançamentos", "Para recomeçar as finanças do zero", true) { limpar = true }
            Item(Icones.LogOut, "Sair da conta", perigo = true) { sair = true }
        }
        Text("AssessorIA ${BuildConfig.VERSION_NAME}", Modifier.align(), style = letras.bodySmall, color = cores.texto3)
    }
    if (sair) Confirmar("Sair da conta?", "Você vai precisar do e-mail e da senha para entrar de novo neste aparelho.", "Sair", { sair = false }, aoSair)
    if (limpar) LimparTudo(app) { limpar = false }
}

private fun Modifier.align() = fillMaxWidth().padding(start = 4.dp)

@Composable
private fun DoGoogle(app: Estado) {
    var e by remember { mutableStateOf<EstadoGoogle?>(null) }
    var falha by remember { mutableStateOf<String?>(null) }
    var ocupado by remember { mutableStateOf(false) }
    var desligar by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { try { e = Api.get("/google/estado") } catch (x: ErroApi) { falha = x.message } }
    Cartao {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            TituloDeSecao("Google Agenda")
            val g = e
            when {
                falha != null -> Aviso(falha)
                g == null -> Esqueleto(Modifier.fillMaxWidth().height(18.dp))
                !g.conectado -> Text("Não conectado. A conexão é feita no computador, pelo app local, e passa a valer aqui também.", style = letras.bodyMedium, color = cores.texto2)
                else -> {
                    Text("Conectado como ${g.email.orEmpty()}" + if (g.pendentes > 0) " · ${g.pendentes} por enviar" else "", style = letras.bodyMedium, color = cores.texto2)
                    if (g.situacao == "reconectar") Aviso("O Google pediu para conectar de novo. Faça isso pelo app local, no computador.", perigo = false)
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        Botao("Sincronizar", Modifier.weight(1f), ocupado = ocupado, tipo = "suave") {
                            ocupado = true
                            app.escopo.launch { try { e = Api.enviar("POST", "/google/sincronizar", demorado = true); app.mudouAgenda(); app.avisar("Agenda sincronizada") } catch (x: ErroApi) { app.avisar(x.message ?: "") } finally { ocupado = false } }
                        }
                        Botao("Desconectar", Modifier.weight(1f), tipo = "perigo") { desligar = true }
                    }
                }
            }
        }
    }
    if (desligar) Confirmar("Desconectar o Google Agenda?", "Os eventos de lá deixam de aparecer aqui. Para conectar de novo é preciso o computador.", "Desconectar", { desligar = false }) {
        app.tentar { e = Api.enviar("POST", "/google/desconectar"); app.mudouAgenda() }
    }
}

@Composable
private fun LimparTudo(app: Estado, aoFechar: () -> Unit) = Folha("Apagar todos os lançamentos", aoFechar) {
    var r by remember { mutableStateOf<ResumoLancamentos?>(null) }
    var palavra by remember { mutableStateOf("") }
    var falha by remember { mutableStateOf<String?>(null) }
    var ocupado by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { try { r = Api.get("/financeiro/lancamentos/resumo") } catch (x: ErroApi) { falha = x.message } }
    val resumo = r
    if (resumo == null) { if (falha == null) Esqueleto(Modifier.fillMaxWidth().height(60.dp)) }
    else if (resumo.quantidade == 0) Text("Você não tem lançamentos para apagar.", style = letras.bodyLarge, color = cores.texto2)
    else {
        Text("São ${resumo.quantidade} lançamentos: ${reais(resumo.entradas)} de entradas e ${reais(resumo.saidas)} de saídas. Eles somem do extrato e do painel. O quadro, a agenda e o perfil ficam como estão.", style = letras.bodyLarge, color = cores.texto2)
        Campo("Digite APAGAR para confirmar", palavra, { palavra = it }, certo = palavra == "APAGAR", teclado = KeyboardOptions(KeyboardCapitalization.Characters, false))
        Botao("Apagar ${resumo.quantidade} lançamentos", Modifier.fillMaxWidth(), Icones.Trash, palavra == "APAGAR", ocupado, "perigo") {
            ocupado = true; falha = null
            app.escopo.launch {
                try {
                    // ate_id: só some o que existia quando a pessoa viu os números
                    Api.enviar<JsonObject>("POST", "/financeiro/lancamentos/limpar", buildJsonObject { put("confirmacao", "APAGAR"); put("ate_id", resumo.maiorId) })
                    app.financas++; aoFechar(); app.avisar("Lançamentos apagados")
                } catch (x: ErroApi) { falha = x.message } finally { ocupado = false }
            }
        }
    }
    Aviso(falha)
}

// ================================================================ conta e senha

@Composable
fun TelaDaConta(app: Estado, aoVoltar: () -> Unit) = Pagina("Sua conta", aoVoltar) {
    var nome by remember { mutableStateOf(app.usuario.nome) }
    var email by remember { mutableStateOf(app.usuario.email) }
    var senhaEmail by remember { mutableStateOf("") }
    var falhaConta by remember { mutableStateOf<String?>(null) }
    var salvando by remember { mutableStateOf(false) }
    var atual by remember { mutableStateOf("") }
    var nova by remember { mutableStateOf("") }
    var falhaSenha by remember { mutableStateOf<String?>(null) }
    var trocando by remember { mutableStateOf(false) }
    var sessoes by remember { mutableIntStateOf(1) }
    LaunchedEffect(Unit) { try { sessoes = Api.get<Conta>("/auth/conta").sessoesAtivas } catch (_: ErroApi) { } }
    val mudouEmail = !email.trim().equals(app.usuario.email, true)

    Cartao {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TituloDeSecao("Seus dados")
            val erroNome = if (nome.isBlank()) "Informe seu nome." else null
            val erroEmail = if (mudouEmail) problemaNoCampo("email", email, true) else null
            Campo("Nome", nome, { nome = it }, erro = erroNome, icone = Icones.User, teclado = KeyboardOptions(KeyboardCapitalization.Words))
            Campo("E-mail", email, { email = it }, erro = erroEmail, maximo = 254, icone = Icones.Mail, teclado = KeyboardOptions(KeyboardCapitalization.None, false, KeyboardType.Email))
            androidx.compose.animation.AnimatedVisibility(mudouEmail) { CampoDeSenha("Senha atual, para trocar o e-mail", senhaEmail, { senhaEmail = it }) }
            Aviso(falhaConta)
            Botao("Salvar", Modifier.fillMaxWidth(), ativo = erroNome == null && erroEmail == null && (mudouEmail || nome.trim() != app.usuario.nome), ocupado = salvando) {
                salvando = true; falhaConta = null
                app.escopo.launch {
                    try {
                        val r = Api.enviar<RespostaUsuario>("PATCH", "/auth/conta", buildJsonObject { put("nome", nome.trim()); if (mudouEmail) { put("email", email.trim()); put("senha_atual", senhaEmail) } })
                        app.usuario = r.usuario; Api.usuarioGuardado = r.usuario; nome = r.usuario.nome; email = r.usuario.email; senhaEmail = ""
                        app.avisar("Dados salvos")
                    } catch (x: ErroApi) { falhaConta = x.message } finally { salvando = false }
                }
            }
        }
    }
    Cartao {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TituloDeSecao("Trocar a senha", "Os outros aparelhos saem da conta.")
            CampoDeSenha("Senha atual", atual, { atual = it; falhaSenha = null })
            CampoDeSenha("Senha nova", nova, { nova = it; falhaSenha = null }, nova = true, certo = nova.length >= 8)
            ForcaDaSenha(nova, app.usuario.email)
            Aviso(falhaSenha)
            Botao("Trocar a senha", Modifier.fillMaxWidth(), ativo = atual.isNotEmpty() && nova.length >= 8, ocupado = trocando) {
                trocando = true
                app.escopo.launch {
                    try { Api.texto("POST", "/auth/senha", buildJsonObject { put("senha_atual", atual); put("senha_nova", nova) }); atual = ""; nova = ""; sessoes = 1; app.avisar("Senha trocada") }
                    catch (x: ErroApi) { falhaSenha = x.message } finally { trocando = false }
                }
            }
        }
    }
    Cartao {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TituloDeSecao("Aparelhos conectados", if (sessoes <= 1) "Só este aparelho está na sua conta." else "$sessoes aparelhos estão na sua conta, contando este.")
            if (sessoes > 1) Botao("Sair dos outros aparelhos", Modifier.fillMaxWidth(), Icones.LogOut, tipo = "suave") { app.tentar { Api.texto("POST", "/auth/sair-dos-outros"); sessoes = 1; app.avisar("Os outros aparelhos saíram da conta") } }
        }
    }
}

// ================================================================ perfil financeiro

@Composable
fun TelaDoPerfil(app: Estado, aoVoltar: () -> Unit) = Pagina("Perfil financeiro", aoVoltar) {
    var pronto by remember { mutableStateOf(false) }
    var falha by remember { mutableStateOf<String?>(null) }
    var tentativa by remember { mutableIntStateOf(0) }
    var renda by remember { mutableStateOf("") }
    var fixo by remember { mutableStateOf("") }
    var horizonte by remember { mutableStateOf("") }
    var jeito by remember { mutableStateOf<String?>(null) }
    val restricoes = remember { mutableStateListOf("") }
    var conferir by remember { mutableStateOf(false) }
    var salvando by remember { mutableStateOf(false) }
    LaunchedEffect(tentativa) {
        falha = null
        try {
            Api.get<Perfil?>("/perfil")?.let { p ->
                renda = p.renda?.let(::valorParaCampo).orEmpty(); fixo = p.gastoFixo?.let(::valorParaCampo).orEmpty()
                horizonte = p.horizonte?.toString().orEmpty(); jeito = p.investidor
                if (!p.restricoes.isNullOrEmpty()) { restricoes.clear(); restricoes += p.restricoes }
            }
            pronto = true
        } catch (x: ErroApi) { falha = x.message }
    }
    Text("O assessor usa isto para dar conselhos que cabem na sua vida.", style = letras.bodyMedium, color = cores.texto2)
    if (!pronto) {
        if (falha == null) EsqueletoDeLista(4) else Aviso(falha, acao = "Tentar de novo") { tentativa++ }
        return@Pagina
    }
    val r = lerValor(renda)
    val f = if (fixo.trim().trim('0', ',', '.').isEmpty() && fixo.isNotBlank()) 0.0 else lerValor(fixo)
    val h = horizonte.toIntOrNull()
    val erroRenda = if (r == null) "Informe quanto você ganha por mês." else null
    val erroFixo = if (f == null) "Informe seus gastos fixos (pode ser 0)." else if (r != null && f >= r) "Precisa ser menor que a renda." else null
    val erroH = if (h == null || h !in 1..120) "De 1 a 120 meses." else null
    val frases = restricoes.map { it.trim() }.filter { it.isNotEmpty() }
    val numero = KeyboardOptions(keyboardType = KeyboardType.Decimal)
    Cartao {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Campo("Renda por mês", renda, { renda = it }, erro = erroRenda.takeIf { conferir || renda.isNotEmpty() }, prefixo = "R$ ", maximo = 16, teclado = numero, certo = r != null)
            Campo("Gastos fixos por mês", fixo, { fixo = it }, erro = erroFixo.takeIf { conferir || fixo.isNotEmpty() }, prefixo = "R$ ", maximo = 16, teclado = numero, certo = erroFixo == null)
            Campo("Pensando em quantos meses", horizonte, { horizonte = it.filter(Char::isDigit) }, erro = erroH.takeIf { conferir || horizonte.isNotEmpty() }, maximo = 3, teclado = KeyboardOptions(keyboardType = KeyboardType.Number), certo = erroH == null)
            Text("Jeito de investir", style = letras.titleSmall, color = cores.texto2)
            Opcoes(listOf("conservador" to "Conservador", "moderado" to "Moderado", "arrojado" to "Arrojado"), jeito) { jeito = it }
            if (conferir && jeito == null) Text("Escolha um.", style = letras.bodySmall, color = cores.perigo)
        }
    }
    Cartao {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TituloDeSecao("O que ele precisa respeitar", "De uma a cinco frases, do seu jeito.")
            restricoes.forEachIndexed { i, texto ->
                Campo("Frase ${i + 1}", texto, { restricoes[i] = it }, erro = if (conferir && frases.isEmpty() && i == 0) "Escreva pelo menos uma, como: não quero nada arriscado." else null, maximo = 300,
                    fim = if (restricoes.size > 1) ({ BotaoIcone(Icones.X, "Tirar frase ${i + 1}") { restricoes.removeAt(i) } }) else null)
            }
            if (restricoes.size < 5) Botao("Outra frase", icone = Icones.Plus, tipo = "suave") { restricoes += "" }
        }
    }
    Aviso(falha)
    Botao("Salvar perfil", Modifier.fillMaxWidth(), ocupado = salvando) {
        conferir = true
        if (erroRenda != null || erroFixo != null || erroH != null || jeito == null || frases.isEmpty()) { falha = "Confira os campos marcados."; return@Botao }
        salvando = true; falha = null
        app.escopo.launch {
            try {
                Api.texto("POST", "/perfil", buildJsonObject {
                    put("renda_mensal", r); put("gasto_fixo_mensal", f); put("horizonte_meses", h); put("perfil_investidor", jeito)
                    put("restricoes", buildJsonArray { frases.forEach { add(JsonPrimitive(it)) } })
                })
                app.avisar("Perfil salvo")
            } catch (x: ErroApi) { falha = x.message } finally { salvando = false }
        }
    }
}
