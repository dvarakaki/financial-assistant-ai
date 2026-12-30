package br.com.assessoria.app

import android.os.Build
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.autofill.ContentType
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusDirection
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathMeasure
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.contentType
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** O "A" da marca; traco e ponto vão de 0 a 1 enquanto ele se desenha. */
@Composable
fun Marca(tamanho: Dp, cor: Color, traco: Float = 1f, ponto: Float = 1f, modifier: Modifier = Modifier) = Canvas(modifier.size(tamanho)) {
    val u = size.width / 32f
    val inteiro = Path().apply { moveTo(9.5f * u, 22.5f * u); lineTo(16f * u, 9.5f * u); lineTo(22.5f * u, 22.5f * u) }
    val parte = if (traco >= 1f) inteiro else Path().also { p ->
        PathMeasure().apply { setPath(inteiro, false); getSegment(0f, length * traco, p, true) }
    }
    if (traco > 0f) drawPath(parte, cor, style = Stroke(3.2f * u, cap = StrokeCap.Round, join = StrokeJoin.Round))
    drawCircle(cor, 1.9f * u * ponto, Offset(16f * u, 19.6f * u))
}

/** A abertura: a marca se completa, cresce e some, revelando o app por baixo.
 *  No Android 12+ o traço já veio da abertura do sistema (ic_abertura.xml). */
@Composable
fun Abertura(aoTerminar: () -> Unit) {
    val jaTracado = Build.VERSION.SDK_INT >= 31
    val traco = remember { Animatable(if (jaTracado) 1f else 0f) }
    val ponto = remember { Animatable(0f) }
    val saida = remember { Animatable(0f) }
    val movimento = LocalMovimento.current
    LaunchedEffect(Unit) {
        if (movimento) {
            launch { delay(if (jaTracado) 120 else 480); ponto.animateTo(1f, spring(0.45f, Spring.StiffnessMediumLow)) }
            if (!jaTracado) traco.animateTo(1f, tween(620, 60, FastOutSlowInEasing))
            delay(if (jaTracado) 620 else 330)
            saida.animateTo(1f, tween(300))
        } else { traco.snapTo(1f); ponto.snapTo(1f); delay(350) }
        aoTerminar()
    }
    Box(Modifier.fillMaxSize().graphicsLayer { alpha = 1f - saida.value }.background(cores.capa), contentAlignment = Alignment.Center) {
        Marca(132.dp, Color.White, traco.value, ponto.value, Modifier.graphicsLayer { val e = 1f + saida.value * .9f; scaleX = e; scaleY = e })
    }
}

// ================================================================ entrar e criar conta

private val EMAIL = Regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]{2,}$")
private const val NOME = "nome"; private const val MAIL = "email"; private const val SENHA = "senha"; private const val CONVITE = "convite"

/** As mesmas regras e frases do site (assets/js/login.js). null: tudo certo. */
fun problemaNoCampo(campo: String, valor: String, criando: Boolean): String? {
    val v = valor.trim()
    return when (campo) {
        NOME -> if (v.isEmpty()) "Informe seu nome." else null
        CONVITE -> if (v.isEmpty()) "Informe o código de convite." else null
        // entrando, a conta dona do servidor usa um nome de usuário, sem "@"
        MAIL -> when {
            v.isEmpty() -> "Informe o e-mail."
            (criando || '@' in v) && !EMAIL.matches(v) ->
                if ('@' in v) "Falta completar o e-mail: algo como nome@exemplo.com." else "O e-mail precisa ter um @: algo como nome@exemplo.com."
            else -> null
        }
        else -> {
            val faltam = 8 - valor.codePointCount(0, valor.length)
            if (valor.isEmpty()) "Informe a senha."
            else if (criando && faltam > 0) "A senha precisa ter pelo menos 8 caracteres (${if (faltam == 1) "falta 1" else "faltam $faltam"})."
            else null
        }
    }
}

private val COMUNS = setOf("senha", "password", "admin", "qwerty", "qwertyuiop", "asdfgh", "iloveyou", "teamo", "brasil", "flamengo", "corinthians",
    "palmeiras", "saopaulo", "futebol", "amor", "mudar", "trocar", "acesso", "entrar", "login", "usuario", "teste", "segredo", "assessor", "assessoria", "financeiro", "dinheiro")
private val SEQUENCIAS = listOf("abcdefghijklmnopqrstuvwxyz", "01234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm")

/** Nível de 1 (fraca) a 4 (forte) e o próximo passo que mais ajuda. */
fun forcaDaSenha(senha: String, email: String): Pair<Int, String> {
    if (senha.isEmpty()) return 0 to "Use 8 caracteres ou mais; uma frase curta funciona bem."
    val n = senha.length
    val baixa = senha.lowercase()
    val tipos = listOf("[a-z]", "[A-Z]", "\\d", "[^A-Za-z0-9]").count { Regex(it).containsMatchIn(senha) }
    val distintos = baixa.toSet().size
    val comum = baixa.filter { it in 'a'..'z' } in COMUNS || (senha.all { it.isDigit() } && n < 12)
    val local = email.substringBefore('@').lowercase()
    val temEmail = local.length >= 3 && local in baixa
    val sequencia = baixa.windowed(4).any { t -> SEQUENCIAS.any { t in it || t.reversed() in it } }
    val repete = Regex("(.)\\1\\1").containsMatchIn(senha)
    var pontos = listOf(8, 12, 16, 20).count { n >= it } + (tipos - 1).coerceAtLeast(0)
    if (sequencia) pontos--
    if (repete) pontos--
    if (temEmail) pontos -= 2
    var nivel = if (pontos <= 1) 1 else if (pontos <= 3) 2 else if (pontos == 4) 3 else 4
    if (n < 8 || comum || distintos < 4) nivel = 1 else if (n < 10) nivel = minOf(nivel, 2) else if (n < 12) nivel = minOf(nivel, 3)
    return nivel to when {
        n < 8 -> "Use pelo menos 8 caracteres."
        comum -> "É uma senha muito comum, fácil de adivinhar."
        temEmail -> "Evite usar o seu e-mail na senha."
        distintos < 4 || repete -> "Evite repetir o mesmo caractere."
        sequencia -> "Evite sequências como 1234 ou abcd."
        nivel == 4 -> "Ótima senha."
        n < 12 -> "Senhas com 12 caracteres ou mais são bem mais seguras."
        tipos < 3 -> "Misture maiúsculas, números ou símbolos."
        else -> "Quase lá: alguns caracteres a mais e ela fica forte."
    }
}

@Composable
fun ForcaDaSenha(senha: String, email: String) {
    val (nivel, dica) = forcaDaSenha(senha, email)
    val c = cores
    Column(Modifier.padding(horizontal = 4.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            repeat(4) { i ->
                val cor by animateColorAsState(if (i >= nivel) c.cartao3 else listOf(c.perigo, c.alerta, c.marca, c.ok)[nivel - 1], tween(220), label = "forca")
                Box(Modifier.weight(1f).height(5.dp).clip(CircleShape).background(cor))
            }
        }
        AnimatedContent(listOf("Força da senha", "Fraca", "Razoável", "Boa", "Forte")[nivel] to dica, transitionSpec = { fadeIn() togetherWith fadeOut() }, label = "dica") { (rotulo, texto) ->
            Text("$rotulo · $texto", style = letras.bodySmall, color = c.texto2)
        }
    }
}

@Composable
fun CampoDeSenha(rotulo: String, valor: String, aoMudar: (String) -> Unit, modifier: Modifier = Modifier, erro: String? = null, certo: Boolean = false, nova: Boolean = false, fim: () -> Unit = {}) {
    var visivel by remember { mutableStateOf(false) }
    Campo(
        rotulo, valor, aoMudar, modifier.semantics { contentType = if (nova) ContentType.NewPassword else ContentType.Password }, erro, certo, maximo = 256, icone = Icones.Lock,
        teclado = KeyboardOptions(KeyboardCapitalization.None, false, KeyboardType.Password, ImeAction.Done), acoes = KeyboardActions { fim() },
        visual = if (visivel) VisualTransformation.None else PasswordVisualTransformation(),
        fim = { BotaoIcone(if (visivel) Icones.EyeOff else Icones.Eye, if (visivel) "Ocultar senha" else "Mostrar senha") { visivel = !visivel } },
    )
}

@Composable
fun TelaDeEntrada(aoEntrar: (Usuario) -> Unit) {
    val c = cores
    var criando by rememberSaveable { mutableStateOf(false) }
    var cadastro by remember { mutableStateOf(Cadastro()) }
    val valores = remember { mutableStateMapOf(NOME to "", MAIL to "", SENHA to "", CONVITE to "") }
    val erros = remember { mutableStateMapOf<String, String>() }
    val digitados = remember { mutableStateMapOf<String, Int>() }
    var geral by remember { mutableStateOf<String?>(null) }
    var enviando by remember { mutableStateOf(false) }
    val escopo = rememberCoroutineScope()
    val foco = LocalFocusManager.current
    val toque = LocalHapticFeedback.current

    // também acorda o servidor enquanto a pessoa digita
    LaunchedEffect(Unit) { runCatching { cadastro = Api.get<Sessao>("/auth/sessao").cadastro } }

    fun conferir(campo: String): Boolean {
        val problema = problemaNoCampo(campo, valores.getValue(campo), criando)
        if (problema == null) erros.remove(campo) else erros[campo] = problema
        return problema == null
    }

    fun campos() = buildList { if (criando) add(NOME); add(MAIL); add(SENHA); if (criando && cadastro.convite) add(CONVITE) }

    fun enviar() {
        if (enviando) return
        geral = null
        if (campos().map { conferir(it) }.any { !it }) { toque.performHapticFeedback(HapticFeedbackType.Reject); return }
        enviando = true
        escopo.launch {
            try {
                val resposta = Api.enviar<RespostaUsuario>("POST", if (criando) "/auth/cadastro" else "/auth/login", buildJsonObject {
                    if (criando) put("nome", valores.getValue(NOME).trim())
                    put("email", valores.getValue(MAIL).trim())
                    put("senha", valores.getValue(SENHA))
                    if (criando && cadastro.convite) put("convite", valores.getValue(CONVITE).trim())
                })
                toque.performHapticFeedback(HapticFeedbackType.Confirm)
                aoEntrar(resposta.usuario)
            } catch (e: ErroApi) {
                toque.performHapticFeedback(HapticFeedbackType.Reject)
                geral = e.message
            } finally { enviando = false }
        }
    }

    @Composable
    fun campo(id: String, conteudo: @Composable (String, (String) -> Unit, Modifier, String?, Boolean) -> Unit) {
        val valor = valores.getValue(id)
        // acerto aparece na hora; erro espera a pessoa parar de digitar
        LaunchedEffect(digitados[id]) { if (digitados[id] != null) { delay(700); conferir(id) } }
        val certo = digitados[id] != null && !(id == SENHA && !criando) && problemaNoCampo(id, valor, criando) == null
        conteudo(valor, { valores[id] = it; erros.remove(id); geral = null; digitados[id] = (digitados[id] ?: 0) + 1 },
            Modifier.onFocusChanged { if (!it.hasFocus && digitados[id] != null) conferir(id) }, erros[id], certo)
    }

    Box(Modifier.fillMaxSize().background(c.fundo).systemBarsPadding().imePadding(), contentAlignment = Alignment.TopCenter) {
        Column(Modifier.widthIn(max = 460.dp).verticalScroll(rememberScrollState()).padding(24.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Box(Modifier.entrar(0).padding(top = 20.dp).size(68.dp).clip(RoundedCornerShape(22.dp)).background(Color(0xFF047857)), contentAlignment = Alignment.Center) { Marca(60.dp, Color.White) }
            Column(Modifier.entrar(1).padding(bottom = 4.dp)) {
                AnimatedContent(criando, transitionSpec = { fadeIn(tween(220)) togetherWith fadeOut(tween(120)) }, label = "titulo") {
                    Column {
                        Text(if (it) "Criar conta" else "Bom ver você", style = letras.headlineMedium, color = c.texto)
                        Text(if (it) "Seu assessor começa do zero, só com os seus dados." else "Entre com o e-mail e a senha da sua conta.", style = letras.bodyLarge, color = c.texto2)
                    }
                }
            }
            if (cadastro.aberto) Segmentos(listOf("entrar" to "Entrar", "criar" to "Criar conta"), if (criando) "criar" else "entrar", Modifier.entrar(2)) {
                criando = it == "criar"; erros.clear(); geral = null
            }
            AnimatedVisibility(criando, enter = expandVertically() + fadeIn(), exit = shrinkVertically() + fadeOut()) {
                campo(NOME) { v, mudar, m, erro, certo ->
                    Campo("Nome", v, mudar, m.semantics { contentType = ContentType.PersonFullName }, erro, certo, icone = Icones.User,
                        teclado = KeyboardOptions(KeyboardCapitalization.Words, imeAction = ImeAction.Next))
                }
            }
            Box(Modifier.entrar(3)) {
                campo(MAIL) { v, mudar, m, erro, certo ->
                    Campo("E-mail", v, mudar, m.semantics { contentType = ContentType.Username + ContentType.EmailAddress }, erro, certo, maximo = 254, icone = Icones.Mail,
                        teclado = KeyboardOptions(KeyboardCapitalization.None, false, KeyboardType.Email, ImeAction.Next), acoes = KeyboardActions { foco.moveFocus(FocusDirection.Down) })
                }
            }
            Box(Modifier.entrar(4)) {
                campo(SENHA) { v, mudar, m, erro, certo -> CampoDeSenha("Senha", v, mudar, m, erro, certo, criando) { if (!(criando && cadastro.convite)) enviar() } }
            }
            AnimatedVisibility(criando) { ForcaDaSenha(valores.getValue(SENHA), valores.getValue(MAIL).trim()) }
            AnimatedVisibility(criando && cadastro.convite) {
                campo(CONVITE) { v, mudar, m, erro, certo -> Campo("Código de convite", v, mudar, m, erro, certo, icone = Icones.Key, teclado = KeyboardOptions(KeyboardCapitalization.None, false)) }
            }
            Aviso(geral)
            Botao(if (criando) "Criar conta" else "Entrar", Modifier.entrar(5).fillMaxWidth(), ocupado = enviando) { foco.clearFocus(); enviar() }
            AnimatedVisibility(enviando && Api.lentos > 0) {
                Text("Acordando o servidor… pode levar até um minuto.", Modifier.fillMaxWidth(), style = letras.bodySmall, color = c.texto2)
            }
        }
    }
}
