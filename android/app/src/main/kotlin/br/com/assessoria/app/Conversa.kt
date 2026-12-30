package br.com.assessoria.app

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboard
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.toClipEntry
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.core.content.edit
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import java.time.OffsetDateTime
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.UUID

class Passo(val id: String, val filho: Boolean, texto: String) {
    var texto by mutableStateOf(texto)
    var feito by mutableStateOf(false)
    var falhou by mutableStateOf(false)
}

class Mensagem(val minha: Boolean, texto: String = "", val em: ZonedDateTime? = ZonedDateTime.now(BRASILIA), val foto: Foto? = null, rota: String? = null) {
    val chave: String = UUID.randomUUID().toString()
    var texto by mutableStateOf(texto)
    var rota by mutableStateOf(rota)
    var trabalhando by mutableStateOf(false)
    var erro by mutableStateOf<String?>(null)
    var caiu by mutableStateOf(false)   // a conexão caiu: a resposta pode ter saído no servidor
    var pensamento by mutableStateOf("")
    val passos = mutableStateListOf<Passo>()
    val graficos = mutableStateListOf<Grafico>()
    var importacao by mutableStateOf<Importacao?>(null)
}

class EstadoDaConversa(private val app: Estado) {
    private val prefs = Lembretes.preferencias(app.contexto)
    private val chavePref = "conversa_${app.usuario.id}"
    var id: String = prefs.getString(chavePref, null) ?: UUID.randomUUID().toString()
        private set
    val mensagens = mutableStateListOf<Mensagem>()
    var rascunho by mutableStateOf("")
    var foto by mutableStateOf<Foto?>(null)
    var enviando by mutableStateOf(false)
    var abrindo by mutableStateOf(false)
    var falha by mutableStateOf<String?>(null)
    val historico = mutableStateListOf<ConversaResumo>()
    var lendoHistorico by mutableStateOf(false)
    var falhaNoHistorico by mutableStateOf<String?>(null)
    private var leitura: Job? = null

    init { if (prefs.contains(chavePref)) abrir(id) }

    private fun trocar(novo: String) {
        id = novo
        prefs.edit { putString(chavePref, novo) }
        mensagens.clear(); falha = null
    }

    fun abrir(qual: String) {
        if (enviando) return
        trocar(qual)
        leitura?.cancel()
        abrindo = true
        leitura = app.escopo.launch {
            try {
                val lidas = Api.get<ConversaDetalhe>("/sessions/$qual/mensagens").mensagens
                mensagens.clear()
                mensagens += lidas.map { m ->
                    Mensagem(m.papel == "usuario", m.texto, m.em?.let { t -> runCatching { OffsetDateTime.parse(t).atZoneSameInstant(BRASILIA) }.getOrNull() }, rota = m.rota)
                        .also { it.graficos += m.graficos; it.importacao = m.importacao }
                }
            } catch (e: ErroApi) { falha = e.message }
            finally { if (id == qual) abrindo = false }
        }
    }

    /** Começa outra conversa; a anterior é resumida para a memória do assessor. */
    fun nova(encerrar: Boolean = true) {
        if (enviando) return
        val anterior = id
        val tinha = mensagens.isNotEmpty()
        leitura?.cancel(); abrindo = false
        trocar(UUID.randomUUID().toString())
        if (encerrar && tinha) app.escopo.launch { runCatching { Api.texto("POST", "/sessions/$anterior/encerrar", demorado = true) } }
    }

    fun lerHistorico() {
        lendoHistorico = true; falhaNoHistorico = null
        app.escopo.launch {
            try { val lidas = Api.get<List<ConversaResumo>>("/sessions"); historico.clear(); historico += lidas }
            catch (e: ErroApi) { falhaNoHistorico = e.message }
            finally { lendoHistorico = false }
        }
    }

    fun apagar(qual: ConversaResumo) = app.tentar {
        Api.texto("DELETE", "/sessions/${qual.id}")
        historico.remove(qual)
        if (qual.id == id) nova(encerrar = false)
        app.avisar("Conversa apagada")
    }

    fun enviar(sugestao: String? = null) {
        val texto = (sugestao ?: rascunho).trim()
        val imagem = if (sugestao == null) foto else null
        if (enviando || abrindo || (texto.isEmpty() && imagem == null)) return
        if (sugestao == null) { rascunho = ""; foto = null }
        mensagens += Mensagem(true, texto, foto = imagem)
        val resposta = Mensagem(false).also { it.trabalhando = true }
        mensagens += resposta
        enviando = true
        prefs.edit { putString(chavePref, id) }
        app.escopo.launch {
            var terminou = false
            try {
                Api.linhas("/chat/stream", buildJsonObject {
                    put("session_id", id); put("pergunta", texto)
                    if (imagem != null) put("imagem", imagem.dados)
                }) { terminou = receber(resposta, it) || terminou }
                if (!terminou) throw ErroApi("A conexão caiu.")
            } catch (e: ErroApi) {
                // status 0 depois de enviar: o turno pode ter terminado no servidor.
                // Reenviar poderia lançar o gasto duas vezes; reler é seguro.
                resposta.caiu = e.status == 0
                resposta.erro = if (resposta.caiu) "Perdi a conexão antes da resposta. Se era um lançamento, ele pode ter sido gravado: recarregue a conversa antes de repetir." else e.message
            } catch (_: IllegalArgumentException) {
                resposta.erro = "Não entendi a resposta do servidor. Recarregue a conversa."; resposta.caiu = true
            } finally {
                resposta.trabalhando = false
                enviando = false
                app.financas++
                app.mudouAgenda()
            }
        }
    }

    private fun JsonObject.texto(nome: String) = this[nome]?.let { runCatching { it.jsonPrimitive.contentOrNull }.getOrNull() }

    /** Um evento do /chat/stream (app/ao_vivo.py). true: a resposta terminou. */
    private fun receber(m: Mensagem, e: JsonObject): Boolean {
        when (e.texto("type")) {
            "etapa" -> {
                val passo = m.passos.firstOrNull { it.id == e.texto("id") }
                    ?: Passo(e.texto("id").orEmpty(), e.texto("pai") != null, "").also { m.passos += it }
                e.texto("texto")?.let { passo.texto = it }
                if (e.texto("status") == "fim") { passo.feito = true; passo.falhou = e["falhou"]?.jsonPrimitive?.booleanOrNull == true }
            }
            "pensamento" -> m.pensamento += e.texto("delta").orEmpty()
            "rota" -> m.rota = e.texto("rota")
            "grafico" -> e["grafico"]?.let { m.graficos += json.decodeFromJsonElement(Grafico.serializer(), it) }
            "importacao" -> e["importacao"]?.let { m.importacao = json.decodeFromJsonElement(Importacao.serializer(), it) }
            "resposta" -> m.texto = e.texto("texto").orEmpty()
            "erro" -> { m.erro = e.texto("mensagem"); return true }
            "fim" -> return true
        }
        return false
    }
}

// ================================================================ tela

private class Sugestao(val icone: androidx.compose.ui.graphics.vector.ImageVector, val titulo: String, val pergunta: String)
private val SUGESTOES = listOf(
    Sugestao(Icones.Receipt, "Registrar um gasto", "Gastei R$ 50 no mercado hoje"),
    Sugestao(Icones.Wallet, "Ver o saldo", "Qual é o meu saldo este mês?"),
    Sugestao(Icones.Calendar, "Consultar a agenda", "O que tenho na agenda amanhã?"),
    Sugestao(Icones.Lightbulb, "Pedir um conselho", "Como posso montar uma reserva de emergência?"),
)

@Composable
fun TelaConversa(app: Estado, aoAjustes: () -> Unit) {
    val e = app.conversa
    var historico by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().imePadding()) {
        Cabecalho("AssessorIA", if (e.enviando) "Trabalhando na resposta…" else "Seu assessor pessoal") {
            BotaoIcone(Icones.History, "Conversas anteriores") { historico = true; e.lerHistorico() }
            BotaoIcone(Icones.SquarePen, "Nova conversa", ativo = !e.enviando && e.mensagens.isNotEmpty()) { e.nova() }
            Avatar(app, aoAjustes)
        }
        Box(Modifier.weight(1f)) {
            when {
                e.abrindo && e.mensagens.isEmpty() -> Column(Modifier.padding(20.dp), Arrangement.spacedBy(18.dp)) {
                    Esqueleto(Modifier.align(Alignment.End).size(210.dp, 46.dp), 20.dp)
                    repeat(3) { Esqueleto(Modifier.fillMaxWidth(if (it == 2) .5f else .92f).height(15.dp)) }
                    Esqueleto(Modifier.align(Alignment.End).size(150.dp, 46.dp), 20.dp)
                    repeat(2) { Esqueleto(Modifier.fillMaxWidth(if (it == 1) .6f else .85f).height(15.dp)) }
                }
                e.falha != null -> Column(Modifier.padding(20.dp)) { Aviso(e.falha, acao = "Tentar de novo") { e.abrir(e.id) } }
                e.mensagens.isEmpty() -> Inicio(app)
                else -> Mensagens(app)
            }
        }
        Escrever(app)
    }
    if (historico) Historico(app) { historico = false }
}

@Composable
private fun Inicio(app: Estado) = LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
    item {
        val hora = ZonedDateTime.now(BRASILIA).hour
        val nome = app.usuario.nome.trim().substringBefore(' ')
        Column(Modifier.entrar(0).padding(top = 12.dp, bottom = 12.dp)) {
            Text((if (hora < 5) "Boa noite" else if (hora < 12) "Bom dia" else if (hora < 18) "Boa tarde" else "Boa noite") + if (nome.isEmpty()) "" else ", $nome", style = letras.headlineMedium, color = cores.texto)
            Text("Como posso ajudar hoje?", style = letras.bodyLarge, color = cores.texto2)
        }
    }
    items(SUGESTOES.size) { i ->
        val s = SUGESTOES[i]
        Cartao(Modifier.entrar(i + 1), aoTocar = { app.conversa.enviar(s.pergunta) }) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(44.dp).clip(RoundedCornerShape(15.dp)).background(cores.marcaSuave), contentAlignment = Alignment.Center) { Icone(s.icone, cores.marcaTexto) }
                Column(Modifier.weight(1f).padding(horizontal = 14.dp)) {
                    Text(s.titulo, style = letras.titleMedium, color = cores.texto)
                    Text("“${s.pergunta}”", style = letras.bodyMedium, color = cores.texto2)
                }
                Icone(Icones.ArrowUpRight, cores.texto3, 18.dp)
            }
        }
    }
}

@Composable
private fun Mensagens(app: Estado) {
    val e = app.conversa
    val lista = rememberLazyListState()
    val ultima = e.mensagens.lastOrNull()
    LaunchedEffect(e.mensagens.size, ultima?.passos?.size, ultima?.texto, ultima?.importacao, e.id) {
        if (e.mensagens.isNotEmpty()) lista.animateScrollToItem(e.mensagens.size)
    }
    LazyColumn(Modifier.fillMaxSize(), lista, PaddingValues(horizontal = 16.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(20.dp)) {
        items(e.mensagens, { it.chave }) { m ->
            Box(Modifier.animateItem()) { if (m.minha) Minha(m) else DoAssessor(app, m) }
        }
        item { Box(Modifier.size(1.dp)) }
    }
}

private val HORA = DateTimeFormatter.ofPattern("HH:mm")
private val DIA_HORA = DateTimeFormatter.ofPattern("dd/MM, HH:mm")
private fun quando(em: ZonedDateTime?) = em?.format(if (em.toLocalDate() == hoje()) HORA else DIA_HORA).orEmpty()

@Composable
private fun Minha(m: Mensagem) = Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End) {
    Column(
        Modifier.padding(start = 48.dp).clip(RoundedCornerShape(22.dp, 22.dp, 6.dp, 22.dp)).background(if (cores.escuro) Color(0xFF065F46) else cores.marca)
            .padding(if (m.foto != null) 6.dp else 0.dp),
    ) {
        m.foto?.let { Image(it.bitmap.asImageBitmap(), "Print enviado", Modifier.widthIn(max = 220.dp).heightIn(max = 280.dp).clip(RoundedCornerShape(17.dp)), contentScale = ContentScale.Fit) }
        if (m.texto.isNotEmpty()) SelectionContainer { Text(m.texto, Modifier.padding(horizontal = 16.dp, vertical = 11.dp), style = letras.bodyLarge, color = Color.White) }
    }
    if (m.em != null) Text(quando(m.em), Modifier.padding(top = 4.dp, end = 4.dp), style = letras.labelSmall, color = cores.texto3)
}

@Composable
private fun DoAssessor(app: Estado, m: Mensagem) {
    val copia = LocalClipboard.current
    val toque = LocalHapticFeedback.current
    LaunchedEffect(m.trabalhando) { if (!m.trabalhando && m.passos.isNotEmpty()) toque.performHapticFeedback(if (m.erro == null) HapticFeedbackType.Confirm else HapticFeedbackType.Reject) }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(Modifier.size(28.dp).clip(RoundedCornerShape(9.dp)).background(Color(0xFF047857)), contentAlignment = Alignment.Center) { Marca(26.dp, Color.White) }
            Text("AssessorIA", style = letras.titleSmall, color = cores.texto)
            Text(quando(m.em), style = letras.labelSmall, color = cores.texto3)
        }
        if (m.passos.isNotEmpty() || m.trabalhando) Processo(m)
        AnimatedVisibility(m.texto.isNotEmpty()) { SelectionContainer { Prosa(m.texto) } }
        m.graficos.forEach { Cartao { GraficoComTitulo(it) } }
        m.importacao?.let { CartaoDeImportacao(app, m, it) }
        if (m.erro != null) Aviso(m.erro, acao = if (m.caiu) "Recarregar" else null) { app.conversa.abrir(app.conversa.id) }
        if (m.texto.isNotEmpty() && !m.trabalhando) Row(verticalAlignment = Alignment.CenterVertically) {
            BotaoIcone(Icones.Copy, "Copiar resposta", cores.texto3) {
                app.escopo.launch { copia.setClipEntry(android.content.ClipData.newPlainText("AssessorIA", m.texto).toClipEntry()) }
                toque.performHapticFeedback(HapticFeedbackType.Confirm)
                if (android.os.Build.VERSION.SDK_INT < 33) app.avisar("Resposta copiada")
            }
            mapOf("financeiro" to "finanças", "agenda" to "agenda", "faq" to "regras")[m.rota]?.let { Etiqueta(it, cores.marcaTexto) }
        }
    }
}

/** Os passos enquanto acontecem; ao terminar, recolhem em uma linha. */
@Composable
private fun Processo(m: Mensagem) {
    var aberto by remember(m.trabalhando) { mutableStateOf(m.trabalhando) }
    val atual = m.passos.lastOrNull { !it.feito && !it.filho } ?: m.passos.lastOrNull()
    Cartao(espaco = 0.dp, cor = cores.cartao2) {
        Row(Modifier.fillMaxWidth().tocavel("Mostrar os passos") { aberto = !aberto }.heightIn(min = 48.dp).padding(horizontal = 14.dp, vertical = 10.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
            if (m.trabalhando) CircularProgressIndicator(Modifier.size(16.dp), cores.marca, 2.dp) else Icone(if (m.erro == null) Icones.Check else Icones.AlertCircle, if (m.erro == null) cores.ok else cores.perigo, 17.dp)
            AnimatedContent(if (m.trabalhando) atual?.texto ?: "Enviando…" else "${m.passos.count { !it.filho }} passos", Modifier.weight(1f).semantics { liveRegion = LiveRegionMode.Polite }, label = "passo") {
                Text(it, style = letras.titleSmall, color = cores.texto2, modifier = if (m.trabalhando) Modifier.pulsar() else Modifier)
            }
            Icone(Icones.ChevronDown, cores.texto3, 18.dp, Modifier.graphicsLayer { rotationZ = if (aberto) 180f else 0f })
        }
        AnimatedVisibility(aberto && (m.passos.isNotEmpty() || m.pensamento.isNotEmpty())) {
            Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), Arrangement.spacedBy(8.dp)) {
                m.passos.forEach { p ->
                    Row(Modifier.padding(start = if (p.filho) 20.dp else 0.dp), Arrangement.spacedBy(9.dp), Alignment.CenterVertically) {
                        Box(Modifier.size(7.dp).clip(CircleShape).background(if (p.falhou) cores.perigo else if (p.feito) cores.ok else cores.texto3))
                        Text(p.texto, style = letras.bodySmall, color = if (p.falhou) cores.perigo else cores.texto2)
                    }
                }
                if (m.pensamento.isNotBlank()) {
                    Text("Raciocínio (não é conferido)", Modifier.padding(top = 6.dp), style = letras.labelMedium, color = cores.texto3)
                    Text(formatado(m.pensamento.trim()), style = letras.bodySmall, color = cores.texto2)
                }
            }
        }
    }
}

@Composable
private fun Modifier.pulsar(): Modifier {
    if (!LocalMovimento.current) return this
    val a by rememberInfiniteTransition(label = "pulso").animateFloat(1f, .5f, infiniteRepeatable(tween(850, easing = LinearEasing), RepeatMode.Reverse), label = "pulso")
    return graphicsLayer { alpha = a }
}

@Composable
private fun CartaoDeImportacao(app: Estado, m: Mensagem, importacao: Importacao) {
    LaunchedEffect(Unit) { app.lerCategorias() }
    Cartao {
        if (importacao.estado != "pendente") Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icone(Icones.CheckCircle, cores.ok); Text("Lançado no extrato", style = letras.titleSmall, color = cores.texto)
        } else {
            val sessao = remember { app.conversa.id }
            Conferencia(importacao.itens, app.categorias) { itens ->
                try {
                    val r = Api.enviar<JsonObject>("POST", "/chat/print/confirmar", buildJsonObject {
                        put("session_id", sessao); put("importacao_id", importacao.id); put("lancamentos", itens)
                    })
                    m.importacao = importacao.copy(estado = "importada")
                    app.financas++
                    r["resposta"]?.jsonPrimitive?.contentOrNull?.let { if (app.conversa.id == sessao) app.conversa.mensagens += Mensagem(false, it) }
                } catch (e: ErroApi) {
                    if (e.status != 409) throw e
                    m.importacao = importacao.copy(estado = "importada")
                }
            }
        }
    }
}

// ================================================================ escrever

@Composable
private fun Escrever(app: Estado) {
    val e = app.conversa
    val contexto = LocalContext.current
    val toque = LocalHapticFeedback.current
    val escolher = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) app.escopo.launch { lerFoto(contexto, uri)?.let { e.foto = it } ?: app.avisar("Não consegui abrir essa imagem.") }
    }
    val pode = !e.enviando && !e.abrindo && (e.rascunho.isNotBlank() || e.foto != null)
    Column(Modifier.fillMaxWidth().padding(horizontal = 12.dp).padding(bottom = 10.dp, top = 4.dp)) {
        AnimatedVisibility(e.foto != null) {
            e.foto?.let { foto ->
                Box(Modifier.padding(start = 6.dp, bottom = 8.dp)) {
                    Image(foto.bitmap.asImageBitmap(), "Print a enviar", Modifier.size(84.dp).clip(RoundedCornerShape(16.dp)), contentScale = ContentScale.Crop)
                    Box(Modifier.align(Alignment.TopEnd).padding(4.dp).size(28.dp).clip(CircleShape).background(Color.Black.copy(alpha = .6f)).tocavel("Tirar imagem") { e.foto = null }.semantics { contentDescription = "Tirar imagem" }, contentAlignment = Alignment.Center) { Icone(Icones.X, Color.White, 16.dp) }
                }
            }
        }
        val forma = RoundedCornerShape(28.dp)
        Row(Modifier.fillMaxWidth().clip(forma).background(cores.cartao).border(1.dp, cores.bordaForte, forma).padding(4.dp), verticalAlignment = Alignment.Bottom) {
            BotaoIcone(Icones.Image, "Enviar um print do extrato", ativo = !e.enviando) { escolher.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) }
            BasicTextField(
                e.rascunho, { if (it.length <= 4000) e.rascunho = it }, Modifier.weight(1f).heightIn(min = 48.dp).padding(vertical = 13.dp, horizontal = 4.dp).semantics { contentDescription = "Mensagem" },
                textStyle = letras.bodyLarge.copy(color = cores.texto), cursorBrush = SolidColor(cores.marca), maxLines = 5, keyboardOptions = KeyboardOptions(KeyboardCapitalization.Sentences),
                decorationBox = { campo -> Box { if (e.rascunho.isEmpty()) Text(if (e.foto != null) "Quer dizer algo sobre o print?" else "Pergunte ou registre algo", style = letras.bodyLarge, color = cores.texto3, maxLines = 1, overflow = TextOverflow.Ellipsis); campo() } },
            )
            Box(
                Modifier.size(48.dp).clip(CircleShape).background(if (pode) cores.marca else cores.cartao3)
                    .tocavel("Enviar", pode) { toque.performHapticFeedback(HapticFeedbackType.ContextClick); e.enviar() }.semantics { contentDescription = "Enviar" },
                contentAlignment = Alignment.Center,
            ) { if (e.enviando) CircularProgressIndicator(Modifier.size(20.dp), cores.texto3, 2.dp) else Icone(Icones.ArrowUp, if (pode) cores.sobreMarca else cores.texto3, 22.dp) }
        }
    }
}

@Composable
private fun Historico(app: Estado, aoFechar: () -> Unit) {
    val e = app.conversa
    var apagando by remember { mutableStateOf<ConversaResumo?>(null) }
    Folha("Conversas anteriores", aoFechar) {
        Aviso(e.falhaNoHistorico, acao = "Tentar de novo") { e.lerHistorico() }
        if (e.lendoHistorico && e.historico.isEmpty()) EsqueletoDeLista(4)
        else if (e.historico.isEmpty() && e.falhaNoHistorico == null) Vazio(Icones.Message, "Nenhuma conversa ainda", "O que você conversar com o assessor aparece aqui.")
        e.historico.forEach { c ->
            val atual = c.id == e.id
            Cartao(espaco = 0.dp, cor = if (atual) cores.marcaSuave else cores.cartao) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f).tocavel("Abrir") { if (!e.enviando) { if (!atual) e.abrir(c.id); aoFechar() } }.padding(16.dp)) {
                        Text(c.titulo, style = letras.titleSmall, color = cores.texto, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        val dia = runCatching { OffsetDateTime.parse(c.atualizadaEm).atZoneSameInstant(BRASILIA).toLocalDate() }.getOrNull()
                        Text(listOfNotNull(dia?.porExtenso(), "${c.total} mensagens").joinToString(" · "), style = letras.bodySmall, color = cores.texto2)
                    }
                    BotaoIcone(Icones.Trash, "Apagar conversa", cores.texto3) { apagando = c }
                }
            }
        }
    }
    apagando?.let { c -> Confirmar("Apagar esta conversa?", "“${c.titulo}” sai do histórico e da memória do assessor. Não dá para desfazer. Seus lançamentos e compromissos continuam.", "Apagar", { apagando = null }) { e.apagar(c) } }
}

// ================================================================ markdown simples (o mesmo do site)

private val INLINE = Regex("`([^`]+)`|\\*\\*([^*]+)\\*\\*|(?<![*\\w])\\*([^*\\n]+)\\*(?![*\\w])|\\[([^\\]]+)\\]\\((https?://[^\\s)]+)\\)")

@Composable
private fun formatado(texto: String): AnnotatedString {
    val c = cores
    return remember(texto, c) {
        buildAnnotatedString {
            var ate = 0
            for (r in INLINE.findAll(texto)) {
                append(texto.substring(ate, r.range.first))
                val g = r.groupValues
                when {
                    g[1].isNotEmpty() -> withStyle(SpanStyle(fontFamily = FontFamily.Monospace, background = c.cartao3)) { append(g[1]) }
                    g[2].isNotEmpty() -> withStyle(SpanStyle(fontWeight = FontWeight.SemiBold, color = c.texto)) { append(g[2]) }
                    g[3].isNotEmpty() -> withStyle(SpanStyle(fontStyle = FontStyle.Italic)) { append(g[3]) }
                    else -> withLink(LinkAnnotation.Url(g[5], TextLinkStyles(SpanStyle(color = c.marcaTexto, textDecoration = TextDecoration.Underline)))) { append(g[4]) }
                }
                ate = r.range.last + 1
            }
            append(texto.substring(ate))
        }
    }
}

private val ITEM = Regex("^\\s*(?:[-*•]|(\\d+)[.)])\\s+(.*)$")
private val TITULO = Regex("^\\s*#{1,4}\\s+(.*)$")

@Composable
fun Prosa(texto: String) {
    // cada bloco: marcador ("•", "1."), "#" para título ou null para parágrafo
    val blocos = remember(texto) {
        val saida = mutableListOf<Pair<String?, StringBuilder>>()
        var solto = true
        for (linha in texto.lines()) {
            val item = ITEM.matchEntire(linha)
            val titulo = TITULO.matchEntire(linha)
            when {
                item != null -> { saida += (item.groupValues[1].ifEmpty { null }?.let { "$it." } ?: "•") to StringBuilder(item.groupValues[2]); solto = false }
                titulo != null -> { saida += "#" to StringBuilder(titulo.groupValues[1]); solto = true }
                linha.isBlank() -> solto = true
                solto || saida.isEmpty() -> { saida += null to StringBuilder(linha.trim()); solto = false }
                else -> saida.last().second.append('\n').append(linha.trim())
            }
        }
        saida.map { it.first to it.second.toString() }
    }
    Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
        blocos.forEach { (marcador, conteudo) ->
            when (marcador) {
                null -> Text(formatado(conteudo), style = letras.bodyLarge, color = cores.texto)
                "#" -> Text(formatado(conteudo), Modifier.padding(top = 4.dp), style = letras.titleMedium, color = cores.texto)
                else -> Row {
                    Text(marcador, Modifier.widthIn(min = 22.dp), style = letras.bodyLarge, color = cores.marcaTexto)
                    Text(formatado(conteudo), style = letras.bodyLarge, color = cores.texto)
                }
            }
        }
    }
}
