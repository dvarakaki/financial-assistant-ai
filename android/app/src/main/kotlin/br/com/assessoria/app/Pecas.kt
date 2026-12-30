@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package br.com.assessoria.app

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.keyframes
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TimePicker
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.error
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import java.text.NumberFormat
import java.time.DayOfWeek
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.roundToInt

// ================================================================ textos e números

val BR: Locale = Locale.forLanguageTag("pt-BR")
val BRASILIA: ZoneId = ZoneId.of("America/Sao_Paulo")
fun hoje(): LocalDate = LocalDate.now(BRASILIA)

private val moeda = object : ThreadLocal<NumberFormat>() {
    override fun initialValue() = NumberFormat.getCurrencyInstance(BR)
}
fun reais(v: Double): String = moeda.get()!!.format(v).replace("-R$", "− R$").replace(' ', ' ')
fun reaisCurto(v: Double): String = when {
    v >= 1_000_000 -> "%.1f mi".format(BR, v / 1_000_000)
    v >= 10_000 -> "%.0f mil".format(BR, v / 1000)
    v >= 1000 -> "%.1f mil".format(BR, v / 1000)
    else -> "%.0f".format(BR, v)
}
fun porcento(fracao: Double) = "${(fracao * 100).roundToInt()}%"
fun String.maiuscula() = replaceFirstChar { it.titlecase(BR) }
fun dataDe(iso: String?): LocalDate? = iso?.let { runCatching { LocalDate.parse(it.take(10)) }.getOrNull() }
private fun fmt(p: String) = DateTimeFormatter.ofPattern(p, BR)
private val F_CURTA = fmt("d 'de' MMM"); private val F_LONGA = fmt("EEEE, d 'de' MMMM"); private val F_CHEIA = fmt("dd/MM/yyyy"); private val F_MES = fmt("MMMM 'de' yyyy")
fun LocalDate.curta(): String = format(F_CURTA).replace(".", "")
fun LocalDate.cheia(): String = format(F_CHEIA)
fun LocalDate.mesPorExtenso(): String = format(F_MES).maiuscula()
fun LocalDate.porExtenso(): String = when (this) {
    hoje() -> "Hoje, ${curta()}"
    hoje().plusDays(1) -> "Amanhã, ${curta()}"
    hoje().minusDays(1) -> "Ontem, ${curta()}"
    else -> format(F_LONGA).maiuscula()
}
fun letraDoDia(d: DayOfWeek) = listOf("SEG", "TER", "QUA", "QUI", "SEX", "SÁB", "DOM")[d.value - 1]

/** "1.234,56", "1234.56" e "32" viram número; qualquer outra coisa, null. */
fun lerValor(texto: String): Double? {
    var t = texto.trim().removePrefix("R$").replace(Regex("\\s"), "")
    if (',' in t) t = t.replace(".", "").replace(',', '.')
    return if (Regex("\\d+(\\.\\d{1,2})?").matches(t)) t.toDouble().takeIf { it > 0 } else null
}
fun valorParaCampo(v: Double): String = "%.2f".format(Locale.ROOT, v).replace('.', ',')

// ================================================================ toque

/** O item afunda de leve sob o dedo e volta com mola. */
fun Modifier.tocavel(rotulo: String? = null, ativo: Boolean = true, papel: Role = Role.Button, aoTocar: () -> Unit) = composed {
    val fonte = remember { MutableInteractionSource() }
    val apertado by fonte.collectIsPressedAsState()
    val movimento = LocalMovimento.current
    val escala by animateFloatAsState(if (apertado && movimento) 0.975f else 1f, spring(0.55f, Spring.StiffnessMedium), label = "toque")
    graphicsLayer { scaleX = escala; scaleY = escala }
        .clickable(fonte, androidx.compose.material3.ripple(), enabled = ativo, onClickLabel = rotulo, role = papel, onClick = aoTocar)
}

@Composable
fun Icone(icone: ImageVector, cor: Color = cores.texto2, tamanho: Dp = 20.dp, modifier: Modifier = Modifier, descricao: String? = null) =
    Icon(icone, descricao, modifier.size(tamanho), tint = cor)

@Composable
fun BotaoIcone(icone: ImageVector, descricao: String, cor: Color = cores.texto2, ativo: Boolean = true, modifier: Modifier = Modifier, aoTocar: () -> Unit) =
    IconButton(aoTocar, modifier.size(48.dp), enabled = ativo) { Icon(icone, descricao, Modifier.size(22.dp), tint = if (ativo) cor else cor.copy(alpha = .35f)) }

@Composable
fun Botao(
    texto: String, modifier: Modifier = Modifier, icone: ImageVector? = null, ativo: Boolean = true,
    ocupado: Boolean = false, tipo: String = "principal", aoTocar: () -> Unit,
) {
    val c = cores
    val fonte = remember { MutableInteractionSource() }
    val apertado by fonte.collectIsPressedAsState()
    val escala by animateFloatAsState(if (apertado && LocalMovimento.current) 0.97f else 1f, spring(0.5f, Spring.StiffnessMedium), label = "botao")
    val toque = LocalHapticFeedback.current
    val (fundo, frente) = when (tipo) {
        "principal" -> c.marca to c.sobreMarca
        "perigo" -> c.perigoSuave to c.perigo
        else -> c.cartao2 to c.texto
    }
    Button(
        onClick = { if (!ocupado) { toque.performHapticFeedback(HapticFeedbackType.ContextClick); aoTocar() } },
        modifier = modifier.heightIn(min = 52.dp).graphicsLayer { scaleX = escala; scaleY = escala },
        enabled = ativo, interactionSource = fonte, shape = RoundedCornerShape(16.dp),
        colors = ButtonDefaults.buttonColors(fundo, frente, disabledContainerColor = c.cartao3, disabledContentColor = c.texto3),
        contentPadding = PaddingValues(horizontal = 18.dp, vertical = 12.dp),
    ) {
        AnimatedContent(ocupado, transitionSpec = { (fadeIn() + scaleIn(initialScale = .8f)) togetherWith fadeOut() }, label = "ocupado") {
            if (it) CircularProgressIndicator(Modifier.size(20.dp), color = frente, strokeWidth = 2.dp)
            else Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (icone != null) Icon(icone, null, Modifier.size(20.dp))
                Text(texto, style = letras.labelLarge, textAlign = TextAlign.Center)
            }
        }
    }
}

// ================================================================ superfícies

@Composable
fun Cartao(modifier: Modifier = Modifier, espaco: Dp = 16.dp, cor: Color = cores.cartao, aoTocar: (() -> Unit)? = null, conteudo: @Composable ColumnScope.() -> Unit) {
    val forma = RoundedCornerShape(20.dp)
    Column(
        modifier.fillMaxWidth().clip(forma).background(cor).border(1.dp, cores.borda, forma)
            .then(if (aoTocar != null) Modifier.tocavel(aoTocar = aoTocar) else Modifier).padding(espaco),
        content = conteudo,
    )
}

@Composable
fun TituloDeSecao(texto: String, detalhe: String? = null, modifier: Modifier = Modifier) = Column(modifier) {
    Text(texto, Modifier.semantics { heading() }, style = letras.titleMedium, color = cores.texto)
    if (!detalhe.isNullOrBlank()) Text(detalhe, style = letras.bodySmall, color = cores.texto2)
}

@Composable
fun Etiqueta(texto: String, cor: Color, modifier: Modifier = Modifier) = Text(
    texto, modifier.clip(CircleShape).background(cor.copy(alpha = .13f)).padding(horizontal = 9.dp, vertical = 3.dp),
    style = letras.labelMedium, color = cor, maxLines = 1,
)

@Composable
fun Pastilha(texto: String, escolhida: Boolean, modifier: Modifier = Modifier, icone: ImageVector? = null, aoTocar: () -> Unit) {
    val c = cores
    val fundo by animateColorAsState(if (escolhida) c.marca else c.cartao, tween(180), label = "fundo")
    val frente by animateColorAsState(if (escolhida) c.sobreMarca else c.texto2, tween(180), label = "frente")
    val toque = LocalHapticFeedback.current
    Box(modifier.heightIn(min = 48.dp).semantics { selected = escolhida }, contentAlignment = Alignment.Center) {
        Row(
            Modifier.clip(CircleShape).background(fundo).border(1.dp, if (escolhida) Color.Transparent else c.borda, CircleShape)
                .tocavel { toque.performHapticFeedback(HapticFeedbackType.SegmentTick); aoTocar() }
                .heightIn(min = 40.dp).padding(horizontal = 15.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            if (icone != null) Icon(icone, null, Modifier.size(17.dp), tint = frente)
            Text(texto, style = letras.titleSmall, color = frente, maxLines = 1)
        }
    }
}

/** Escolha única, com a marca deslizando até a opção tocada. */
@Composable
fun Segmentos(opcoes: List<Pair<String, String>>, atual: String, modifier: Modifier = Modifier, aoEscolher: (String) -> Unit) {
    val c = cores
    val toque = LocalHapticFeedback.current
    val indice = opcoes.indexOfFirst { it.first == atual }.coerceAtLeast(0)
    val posicao by animateFloatAsState(indice.toFloat(), spring(0.8f, 500f), label = "segmento")
    androidx.compose.foundation.layout.BoxWithConstraints(
        modifier.fillMaxWidth().height(48.dp).clip(RoundedCornerShape(14.dp)).background(c.cartao3).padding(4.dp)
    ) {
        val largura = maxWidth / opcoes.size
        Box(Modifier.offset { androidx.compose.ui.unit.IntOffset((largura.toPx() * posicao).roundToInt(), 0) }
            .size(largura, 40.dp).clip(RoundedCornerShape(11.dp)).background(if (c.escuro) c.texto3.copy(alpha = .35f) else c.cartao))
        Row(Modifier.fillMaxWidth()) {
            opcoes.forEach { (id, rotulo) ->
                Box(
                    Modifier.weight(1f).fillMaxHeight().clip(RoundedCornerShape(11.dp)).semantics { selected = id == atual }
                        .clickable(role = Role.Tab) { if (id != atual) { toque.performHapticFeedback(HapticFeedbackType.SegmentTick); aoEscolher(id) } },
                    contentAlignment = Alignment.Center,
                ) { Text(rotulo, style = letras.titleSmall, color = if (id == atual) c.texto else c.texto2, maxLines = 1, overflow = TextOverflow.Ellipsis) }
            }
        }
    }
}

@Composable
fun Barra(fracao: Float, cor: Color, modifier: Modifier = Modifier, altura: Dp = 8.dp) {
    var alvo by remember { mutableStateOf(0f) }
    LaunchedEffect(fracao) { alvo = fracao.coerceIn(0f, 1f) }
    val v by animateFloatAsState(alvo, tween(if (LocalMovimento.current) 700 else 0), label = "barra")
    Box(modifier.fillMaxWidth().height(altura).clip(CircleShape).background(cores.cartao3)) {
        Box(Modifier.fillMaxHeight().fillMaxWidth(v).clip(CircleShape).background(cor))
    }
}

// ================================================================ esqueleto, vazio e erro

@Composable
fun Esqueleto(modifier: Modifier = Modifier, raio: Dp = 10.dp) {
    val c = cores
    val passo = if (LocalMovimento.current)
        rememberInfiniteTransition(label = "brilho").animateFloat(-1f, 2f, infiniteRepeatable(tween(1300, easing = LinearEasing), RepeatMode.Restart), label = "brilho").value
    else 0f
    Box(modifier.clip(RoundedCornerShape(raio)).background(c.cartao3).background(
        Brush.horizontalGradient(listOf(Color.Transparent, c.cartao.copy(alpha = if (c.escuro) .25f else .7f), Color.Transparent), startX = passo * 700f, endX = passo * 700f + 500f)
    ))
}

@Composable
fun EsqueletoDeLista(linhas: Int = 6) = Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
    repeat(linhas) { i ->
        Cartao {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Esqueleto(Modifier.size(42.dp), 14.dp)
                Column(Modifier.padding(start = 12.dp).weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Esqueleto(Modifier.fillMaxWidth(if (i % 2 == 0) .7f else .5f).height(14.dp))
                    Esqueleto(Modifier.fillMaxWidth(.35f).height(11.dp))
                }
                Esqueleto(Modifier.size(64.dp, 14.dp))
            }
        }
    }
}

@Composable
fun Vazio(icone: ImageVector, titulo: String, texto: String, acao: String? = null, aoTocar: () -> Unit = {}) = Column(
    Modifier.fillMaxWidth().padding(vertical = 36.dp, horizontal = 16.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp),
) {
    Box(Modifier.size(64.dp).clip(RoundedCornerShape(22.dp)).background(cores.marcaSuave), contentAlignment = Alignment.Center) { Icone(icone, cores.marcaTexto, 28.dp) }
    Text(titulo, Modifier.padding(top = 8.dp), style = letras.titleMedium, color = cores.texto, textAlign = TextAlign.Center)
    Text(texto, Modifier.widthIn(max = 320.dp), style = letras.bodyMedium, color = cores.texto2, textAlign = TextAlign.Center)
    if (acao != null) Botao(acao, Modifier.padding(top = 8.dp), aoTocar = aoTocar)
}

@Composable
fun Aviso(texto: String?, modifier: Modifier = Modifier, perigo: Boolean = true, acao: String? = null, aoTocar: () -> Unit = {}) =
    AnimatedVisibility(!texto.isNullOrBlank(), modifier, enter = expandVertically() + fadeIn(), exit = shrinkVertically() + fadeOut()) {
        val guardado = remember { mutableStateOf("") }.also { if (!texto.isNullOrBlank()) it.value = texto }
        val (fundo, frente) = if (perigo) cores.perigoSuave to cores.perigo else cores.alertaSuave to cores.alerta
        Row(
            Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(fundo).padding(14.dp).semantics { liveRegion = LiveRegionMode.Polite },
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Icone(Icones.AlertCircle, frente)
            Text(guardado.value, Modifier.weight(1f), style = letras.bodyMedium, color = frente)
            if (acao != null) TextButton(aoTocar) { Text(acao, color = frente, style = letras.titleSmall) }
        }
    }

// ================================================================ formulários

@Composable
fun Campo(
    rotulo: String, valor: String, aoMudar: (String) -> Unit, modifier: Modifier = Modifier, erro: String? = null, certo: Boolean = false,
    ajuda: String? = null, teclado: KeyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
    acoes: KeyboardActions = KeyboardActions.Default, visual: VisualTransformation = VisualTransformation.None, linhas: Int = 1,
    maximo: Int = 200, icone: ImageVector? = null, prefixo: String? = null, fim: (@Composable () -> Unit)? = null,
) {
    val c = cores
    val tremor = remember { Animatable(0f) }
    val movimento = LocalMovimento.current
    LaunchedEffect(erro != null) {
        if (erro != null && movimento) tremor.animateTo(0f, keyframes { durationMillis = 320; -7f at 50; 7f at 110; -4f at 170; 4f at 230; 0f at 320 })
    }
    Column(modifier) {
        OutlinedTextField(
            valor, { if (it.length <= maximo) aoMudar(it) },
            Modifier.fillMaxWidth().graphicsLayer { translationX = tremor.value.dp.toPx() }.semantics { if (erro != null) error(erro) },
            label = { Text(rotulo) }, isError = erro != null, singleLine = linhas == 1, minLines = linhas, maxLines = if (linhas == 1) 1 else 6,
            keyboardOptions = teclado, keyboardActions = acoes, visualTransformation = visual, shape = RoundedCornerShape(16.dp),
            leadingIcon = icone?.let { { Icone(it, if (erro != null) c.perigo else c.texto3) } },
            prefix = prefixo?.let { { Text(it) } },
            trailingIcon = if (fim == null && !certo) null else ({
                Row(verticalAlignment = Alignment.CenterVertically) {
                    AnimatedVisibility(certo, enter = scaleIn(spring(0.45f, 500f)) + fadeIn(), exit = fadeOut()) {
                        Icone(Icones.CheckCircle, c.ok, modifier = Modifier.padding(horizontal = 12.dp), descricao = "Certo")
                    }
                    fim?.invoke()
                }
            }),
            textStyle = letras.bodyLarge,
            colors = OutlinedTextFieldDefaults.colors(
                unfocusedContainerColor = c.cartao, focusedContainerColor = c.cartao, errorContainerColor = c.cartao,
                unfocusedBorderColor = if (certo) c.ok.copy(alpha = .6f) else c.bordaForte, focusedBorderColor = c.marca,
                unfocusedLabelColor = c.texto2, focusedLabelColor = c.marcaTexto,
            ),
        )
        AnimatedVisibility(erro != null || ajuda != null) {
            Text(erro ?: ajuda.orEmpty(), Modifier.padding(start = 14.dp, top = 5.dp).semantics { if (erro != null) liveRegion = LiveRegionMode.Polite },
                style = letras.bodySmall, color = if (erro != null) c.perigo else c.texto2)
        }
    }
}

/** Parece um campo, mas abre um seletor. */
@Composable
fun CampoDeEscolha(rotulo: String, valor: String, modifier: Modifier = Modifier, icone: ImageVector = Icones.ChevronDown, aoTocar: () -> Unit) {
    val forma = RoundedCornerShape(16.dp)
    Row(
        modifier.heightIn(min = 58.dp).clip(forma).background(cores.cartao).border(1.dp, cores.bordaForte, forma).tocavel(aoTocar = aoTocar).padding(horizontal = 14.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(rotulo, style = letras.labelMedium, color = cores.texto2)
            Text(valor, style = letras.bodyLarge, color = cores.texto, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Icone(icone, cores.texto3)
    }
}

@Composable
fun CampoDeData(rotulo: String, valor: LocalDate, modifier: Modifier = Modifier, aoMudar: (LocalDate) -> Unit) {
    var aberto by remember { mutableStateOf(false) }
    CampoDeEscolha(rotulo, valor.cheia(), modifier, Icones.Calendar) { aberto = true }
    if (aberto) EscolherData(valor, { aberto = false }) { aberto = false; aoMudar(it) }
}

@Composable
fun EscolherData(valor: LocalDate, aoFechar: () -> Unit, aoEscolher: (LocalDate) -> Unit) {
    val estado = rememberDatePickerState(valor.atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli())
    DatePickerDialog(aoFechar, confirmButton = {
        TextButton({ estado.selectedDateMillis?.let { aoEscolher(Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate()) } }) { Text("Escolher") }
    }, dismissButton = { TextButton(aoFechar) { Text("Cancelar") } }) { DatePicker(estado) }
}

@Composable
fun CampoDeHora(rotulo: String, valor: LocalTime?, modifier: Modifier = Modifier, podeLimpar: Boolean = false, aoMudar: (LocalTime?) -> Unit) {
    var aberto by remember { mutableStateOf(false) }
    CampoDeEscolha(rotulo, valor?.toString()?.take(5) ?: "Sem horário", modifier, Icones.Clock) { aberto = true }
    if (!aberto) return
    val estado = rememberTimePickerState(valor?.hour ?: LocalTime.now(BRASILIA).hour, valor?.minute ?: 0, true)
    AlertDialog({ aberto = false },
        confirmButton = { TextButton({ aberto = false; aoMudar(LocalTime.of(estado.hour, estado.minute)) }) { Text("Escolher") } },
        dismissButton = {
            if (podeLimpar && valor != null) TextButton({ aberto = false; aoMudar(null) }) { Text("Sem horário") }
            TextButton({ aberto = false }) { Text("Cancelar") }
        },
        text = { TimePicker(estado) })
}

/** Folha que sobe de baixo, com o conteúdo rolando e acompanhando o teclado. */
@Composable
fun Folha(titulo: String, aoFechar: () -> Unit, rolar: Boolean = true, conteudo: @Composable ColumnScope.() -> Unit) {
    ModalBottomSheet(aoFechar, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = cores.fundo) {
        Column(
            Modifier.fillMaxWidth().imePadding().then(if (rolar) Modifier.verticalScroll(rememberScrollState()) else Modifier)
                .padding(horizontal = 20.dp).navigationBarsPadding().padding(bottom = 20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text(titulo, Modifier.semantics { heading() }, style = letras.titleLarge, color = cores.texto)
            conteudo()
        }
    }
}

@Composable
fun Confirmar(titulo: String, texto: String, acao: String, aoFechar: () -> Unit, aoConfirmar: () -> Unit) = AlertDialog(
    aoFechar, title = { Text(titulo, style = letras.titleLarge) }, text = { Text(texto, style = letras.bodyMedium) },
    confirmButton = { TextButton({ aoFechar(); aoConfirmar() }) { Text(acao, color = cores.perigo, style = letras.labelLarge) } },
    dismissButton = { TextButton(aoFechar) { Text("Cancelar", style = letras.labelLarge) } }, containerColor = cores.cartao,
)

@Composable
fun Opcoes(opcoes: List<Pair<String?, String>>, atual: String?, aoEscolher: (String?) -> Unit) =
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        opcoes.forEach { (id, rotulo) -> Pastilha(rotulo, id == atual) { aoEscolher(id) } }
    }

// ================================================================ cabeçalho das telas

@Composable
fun Cabecalho(titulo: String, subtitulo: String? = null, aoVoltar: (() -> Unit)? = null, acoes: @Composable RowScope.() -> Unit = {}) = Row(
    Modifier.fillMaxWidth().heightIn(min = 64.dp).padding(start = if (aoVoltar == null) 20.dp else 4.dp, end = 8.dp), verticalAlignment = Alignment.CenterVertically,
) {
    if (aoVoltar != null) BotaoIcone(Icones.ChevronLeft, "Voltar", cores.texto, aoTocar = aoVoltar)
    Column(Modifier.weight(1f)) {
        Text(titulo, Modifier.semantics { heading() }, style = if (aoVoltar == null) letras.headlineSmall else letras.titleLarge, color = cores.texto, maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (subtitulo != null) Text(subtitulo, style = letras.bodySmall, color = cores.texto2, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
    acoes()
}

/** Os blocos de uma tela entram subindo, um depois do outro. */
fun Modifier.entrar(ordem: Int) = composed {
    if (!LocalMovimento.current) return@composed this
    val v = remember { Animatable(0f) }
    LaunchedEffect(Unit) { kotlinx.coroutines.delay(ordem.coerceAtMost(7) * 40L); v.animateTo(1f, tween(320)) }
    graphicsLayer { alpha = v.value; translationY = (1 - v.value) * 14.dp.toPx() }
}
