package br.com.assessoria.app

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.log10
import kotlin.math.pow

@Composable
fun GraficoComTitulo(g: Grafico) = Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
    TituloDeSecao(g.titulo, g.subtitulo)
    when (g.forma) {
        "colunas", "linhas" -> Eixos(g)
        "barras_horizontais", "participacao" -> BarrasPorNome(g)
        else -> Tabela(g)
    }
}

/** Um teto redondo (1, 2, 2,5 ou 5 vezes 10^n) para o eixo dos valores. */
private fun teto(maior: Double): Double {
    if (maior <= 0) return 1.0
    val base = 10.0.pow(floor(log10(maior)))
    return listOf(1.0, 2.0, 2.5, 5.0, 10.0).first { it * base >= maior * 0.9999 } * base
}

/** Colunas ou linhas no tempo. Tocar ou arrastar mostra o valor do ponto. */
@Composable
private fun Eixos(g: Grafico) {
    val c = cores
    val n = g.rotulos.size
    if (n == 0 || g.series.isEmpty()) return
    var ponto by remember(g) { mutableIntStateOf(-1) }
    val coresDaSerie = if (g.series.size == 1) listOf(c.marca) else g.series.mapIndexed { i, s -> if (s.chave == "saidas") c.series[1] else if (s.chave == "entradas") c.series[0] else c.series[i % 6] }
    val maximo = remember(g) { teto(g.series.maxOf { s -> s.valores.maxOfOrNull { it ?: 0.0 } ?: 0.0 }) }
    val medidor = rememberTextMeasurer()
    val letra = letras.labelSmall.copy(color = c.texto3)
    val sobe = remember(g) { Animatable(0f) }
    val movimento = LocalMovimento.current
    LaunchedEffect(g) { if (movimento) sobe.animateTo(1f, tween(650, easing = FastOutSlowInEasing)) else sobe.snapTo(1f) }

    AnimatedContent(ponto, label = "valor") { p ->
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            if (p >= 0) Text(g.longos.getOrElse(p) { g.rotulos[p] }, style = letras.labelMedium, color = c.texto2, maxLines = 2)
            g.series.forEachIndexed { i, s ->
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                    Box(Modifier.size(9.dp).clip(CircleShape).background(coresDaSerie[i]))
                    Text(s.nome, style = letras.bodySmall, color = c.texto2)
                    val valor = if (p >= 0) s.valores.getOrNull(p) else g.totais.getOrNull(i)?.valor
                    if (valor != null) Text(reais(valor), style = letras.titleSmall, color = c.texto)
                }
            }
        }
    }
    val resumo = g.titulo + ". " + g.totais.joinToString(", ") { "${it.nome} ${reais(it.valor)}" }
    Canvas(
        Modifier.fillMaxWidth().height(190.dp).semantics { contentDescription = resumo }
            .pointerInput(g) { detectTapGestures { o -> val i = indiceEm(o.x, size.width.toFloat(), 46.dp.toPx(), n); ponto = if (i == ponto) -1 else i } }
            .pointerInput(g) { detectHorizontalDragGestures { m, _ -> ponto = indiceEm(m.position.x, size.width.toFloat(), 46.dp.toPx(), n); m.consume() } }
    ) {
        val esquerda = 46.dp.toPx()
        val baixo = size.height - 22.dp.toPx()
        val alto = 8.dp.toPx()
        val area = baixo - alto
        for (i in 0..4) {
            val y = baixo - area * i / 4
            drawLine(c.borda, Offset(esquerda, y), Offset(size.width, y), 1.dp.toPx())
            if (i % 2 == 0) { val t = medidor.measure(reaisCurto(maximo * i / 4), letra); drawText(t, topLeft = Offset(esquerda - t.size.width - 8.dp.toPx(), y - t.size.height / 2)) }
        }
        val passo = (size.width - esquerda) / n
        // rótulos do eixo: só os que cabem
        val largo = medidor.measure(g.rotulos.maxBy { it.length }, letra).size.width + 10.dp.toPx()
        val cada = ceil(largo / passo).toInt().coerceAtLeast(1)
        for (i in 0 until n step cada) {
            val t = medidor.measure(g.rotulos[i], letra)
            val x = (esquerda + passo * (i + .5f) - t.size.width / 2).coerceIn(esquerda - 6.dp.toPx(), size.width - t.size.width)
            drawText(t, topLeft = Offset(x, baixo + 6.dp.toPx()))
        }
        fun y(v: Double) = baixo - (area * (v / maximo) * sobe.value).toFloat()
        if (ponto >= 0) drawRoundRect(c.cartao3, Offset(esquerda + passo * ponto, alto), Size(passo, area), CornerRadius(6.dp.toPx()), alpha = .6f)
        g.series.forEachIndexed { s, serie ->
            val cor = coresDaSerie[s]
            if (g.forma == "linhas") {
                val traco = Path()
                serie.valores.forEachIndexed { i, v -> if (v == null) return@forEachIndexed; val x = esquerda + passo * (i + .5f); if (traco.isEmpty) traco.moveTo(x, y(v)) else traco.lineTo(x, y(v)) }
                drawPath(traco, cor, style = Stroke(2.5.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
                serie.valores.getOrNull(ponto)?.let { drawCircle(c.cartao, 6.dp.toPx(), Offset(esquerda + passo * (ponto + .5f), y(it))); drawCircle(cor, 4.dp.toPx(), Offset(esquerda + passo * (ponto + .5f), y(it))) }
            } else {
                val grupo = passo * .72f
                val larg = (grupo / g.series.size).coerceAtMost(26.dp.toPx())
                val inicio = (passo - larg * g.series.size) / 2
                serie.valores.forEachIndexed { i, v ->
                    if (v != null && v > 0) {
                        val topo = y(v).coerceAtMost(baixo - 2.dp.toPx())
                        val r = CornerRadius(minOf(larg / 2, 5.dp.toPx()))
                        val folga = if (g.series.size > 1) 1.dp.toPx() else 0f
                        drawPath(Path().apply { addRoundRect(androidx.compose.ui.geometry.RoundRect(esquerda + passo * i + inicio + larg * s + folga, topo, esquerda + passo * i + inicio + larg * (s + 1) - folga, baixo, topLeftCornerRadius = r, topRightCornerRadius = r)) },
                            cor, alpha = if (ponto < 0 || ponto == i) 1f else .4f)
                    }
                }
            }
        }
    }
}

private fun indiceEm(x: Float, largura: Float, esquerda: Float, n: Int) = ((x - esquerda) / ((largura - esquerda) / n)).toInt().coerceIn(0, n - 1)

@Composable
private fun BarrasPorNome(g: Grafico) {
    val c = cores
    val maior = g.series.maxOfOrNull { it.valores.maxOfOrNull { v -> v ?: 0.0 } ?: 0.0 } ?: 0.0
    val soma = g.series.firstOrNull()?.valores?.sumOf { it ?: 0.0 } ?: 0.0
    val partes = g.forma == "participacao" && soma > 0
    if (partes) Row(Modifier.fillMaxWidth().height(18.dp).clip(RoundedCornerShape(9.dp)), Arrangement.spacedBy(2.dp)) {
        g.series[0].valores.forEachIndexed { i, v -> if (v != null && v > 0) Box(Modifier.weight(v.toFloat()).fillMaxHeight().background(c.series[i % 6])) }
    }
    g.rotulos.forEachIndexed { i, nome ->
        Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
            g.series.forEachIndexed { s, serie ->
                val v = (serie.valores.getOrNull(i) ?: 0.0)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (partes) Box(Modifier.size(9.dp).clip(CircleShape).background(c.series[i % 6]))
                    Text(if (g.series.size > 1) "$nome · ${serie.nome}" else nome, Modifier.weight(1f), style = letras.bodyMedium, color = c.texto, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    if (partes) Text(porcento(v / soma), style = letras.bodySmall, color = c.texto2)
                    Text(reais(v), style = letras.titleSmall, color = c.texto)
                }
                if (!partes) Barra(if (maior > 0) (v / maior).toFloat() else 0f, if (g.series.size == 1) c.marca else c.series[s])
            }
        }
    }
}

@Composable
private fun Tabela(g: Grafico) = Column {
    g.longos.ifEmpty { g.rotulos }.forEachIndexed { i, nome ->
        if (i > 0) HorizontalDivider(color = cores.borda)
        Row(Modifier.padding(vertical = 10.dp), Arrangement.spacedBy(12.dp)) {
            Text(nome, Modifier.weight(1f), style = letras.bodyMedium, color = cores.texto)
            Column(horizontalAlignment = Alignment.End) {
                g.series.forEach { s -> Text((if (g.series.size > 1) s.nome + "  " else "") + (s.valores.getOrNull(i)?.let(::reais) ?: "—"), style = letras.titleSmall, color = cores.texto) }
            }
        }
    }
}
