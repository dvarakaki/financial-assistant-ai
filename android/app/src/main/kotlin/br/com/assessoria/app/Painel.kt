@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package br.com.assessoria.app

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import java.time.YearMonth

@Composable
fun TelaPainel(app: Estado, aoAjustes: () -> Unit) {
    var mes by rememberSaveable { mutableStateOf(YearMonth.from(hoje()).toString()) }
    val e = app.painel
    LaunchedEffect(mes, app.financas) { e.ler("/financeiro/painel?mes=$mes") }
    val atual = YearMonth.parse(mes)
    val primeiro = e.dado?.historico?.primeiroMes?.let { runCatching { YearMonth.parse(it) }.getOrNull() }
    Column(Modifier.fillMaxSize()) {
        Cabecalho("Painel", atual.atDay(1).mesPorExtenso()) {
            BotaoIcone(Icones.ChevronLeft, "Mês anterior", ativo = primeiro == null || atual > primeiro) { mes = atual.minusMonths(1).toString() }
            BotaoIcone(Icones.ChevronRight, "Próximo mês", ativo = atual < YearMonth.from(hoje())) { mes = atual.plusMonths(1).toString() }
            Avatar(app, aoAjustes)
        }
        PullToRefreshBox(e.carregando && e.dado != null, { e.reler() }, Modifier.weight(1f)) {
            val p = e.dado
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 28.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                item { Aviso(e.erro, acao = "Tentar de novo") { e.reler() } }
                if (p != null) blocos(p) else if (e.erro == null) item {
                    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
                        Esqueleto(Modifier.fillMaxWidth().height(190.dp), 26.dp); Esqueleto(Modifier.fillMaxWidth().height(90.dp), 20.dp); Esqueleto(Modifier.fillMaxWidth().height(260.dp), 20.dp)
                    }
                }
            }
        }
    }
}

private fun LazyListScope.bloco(ordem: Int, mostrar: Boolean = true, titulo: String? = null, detalhe: String? = null, conteudo: @Composable () -> Unit) {
    if (mostrar) item {
        Cartao(Modifier.entrar(ordem)) {
            Column(verticalArrangement = Arrangement.spacedBy(14.dp)) { if (titulo != null) TituloDeSecao(titulo, detalhe); conteudo() }
        }
    }
}

private fun LazyListScope.blocos(p: Painel) {
    item { Saldo(p) }
    item {
        Row(Modifier.entrar(1), Arrangement.spacedBy(12.dp)) {
            Numero("Guardou", p.economia?.let { porcento(it) } ?: "–", "do que entrou", Modifier.weight(1f))
            Numero("Por dia", p.media?.let { reais(it) } ?: "–", "gasto médio", Modifier.weight(1f))
        }
    }
    if (p.projecao != null || p.maiorDia != null) item {
        Row(Modifier.entrar(2), Arrangement.spacedBy(12.dp)) {
            p.projecao?.let { Numero("Projeção", reais(it), "gastos até o fim do mês", Modifier.weight(1f)) }
            p.maiorDia?.let { Numero("Dia mais caro", reais(it.valor), dataDe(it.dia)?.curta().orEmpty(), Modifier.weight(1f)) }
        }
    }
    if (p.lancamentos == 0) item { Vazio(Icones.PiggyBank, "Nada lançado neste mês", "Registre pela conversa ou no Extrato e os números aparecem aqui.") }
    bloco(3, p.limites.isNotEmpty(), "Limites de gasto") { p.limites.forEach { UmLimite(it) } }
    bloco(4, p.categorias.isNotEmpty(), "Para onde foi", "Saídas por categoria") {
        val maior = p.categorias.maxOf { it.valor }
        p.categorias.forEach { cat ->
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(cat.nome.maiuscula(), Modifier.weight(1f), style = letras.bodyMedium, color = cores.texto, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(porcento(cat.parte), style = letras.bodySmall, color = cores.texto2)
                    Text(reais(cat.valor), style = letras.titleSmall, color = cores.texto)
                }
                Barra((cat.valor / maior).toFloat(), cores.marca)
            }
        }
    }
    p.graficos.porDia?.let { bloco(5) { GraficoComTitulo(it) } }
    bloco(6, p.metas.isNotEmpty(), "Metas") { p.metas.forEach { UmaMeta(it) } }
    bloco(7, p.maiores.isNotEmpty(), "Maiores gastos") {
        p.maiores.forEach { Linha(it.descricao ?: it.categoria.orEmpty(), listOfNotNull(it.categoria?.maiuscula(), dataDe(it.dia)?.curta()).joinToString(" · "), reais(it.valor)) }
    }
    p.graficos.porMes?.let { bloco(7) { GraficoComTitulo(it) } }
    p.analises.fluxo?.let { bloco(7) { GraficoComTitulo(it) } }
    p.analises.diaDaSemana?.let { bloco(7) { GraficoComTitulo(it) } }
    bloco(7, p.analises.repetidos.isNotEmpty(), "Onde você mais volta", "Gastos que se repetiram no mês") {
        p.analises.repetidos.forEach { Linha(it.nome, "${it.vezes} vezes, ${reais(it.media)} em média", reais(it.total)) }
    }
    bloco(7, p.analises.faixas.any { it.quantidade > 0 }, "Tamanho dos gastos") {
        p.analises.faixas.filter { it.quantidade > 0 }.forEach {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) { Linha(it.rotulo, if (it.quantidade == 1) "1 gasto" else "${it.quantidade} gastos", reais(it.valor)); Barra(it.parte.toFloat(), cores.marca) }
        }
    }
    bloco(7, p.analises.origens?.itens?.isNotEmpty() == true, "De onde veio") {
        p.analises.origens?.itens?.forEach { Linha(it.descricao ?: it.categoria.orEmpty(), porcento(it.parte) + " das entradas", reais(it.valor), cores.ok) }
    }
    bloco(7, (p.analises.mesAMes?.linhas?.size ?: 0) > 1, "Mês a mês", "O que sobrou em cada um") {
        p.analises.mesAMes?.linhas?.forEach { Linha(it.rotulo.maiuscula(), "${reais(it.entradas)} entrou · ${reais(it.saidas)} saiu", reais(it.sobrou), if (it.sobrou < 0) cores.perigo else cores.ok) }
    }
}

@Composable
private fun Saldo(p: Painel) {
    val v = remember { Animatable(if (p.saldo == 0.0) 1f else 0f) }
    val movimento = LocalMovimento.current
    LaunchedEffect(p.mes) { if (movimento) { v.snapTo(0f); v.animateTo(1f, tween(700)) } else v.snapTo(1f) }
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(26.dp)).background(Brush.linearGradient(cores.heroi)).padding(22.dp), Arrangement.spacedBy(4.dp),
    ) {
        Text(if (p.atual) "Saldo do mês até hoje" else "Saldo do mês", style = letras.bodyMedium, color = Color.White.copy(alpha = .85f))
        Text(reais(Math.round(p.saldo * v.value * 100) / 100.0), style = letras.displaySmall, color = Color.White, maxLines = 1)
        p.historico.saldo?.let { Text("${reais(it)} somando tudo desde o começo", style = letras.bodySmall, color = Color.White.copy(alpha = .8f)) }
        Row(Modifier.padding(top = 14.dp), Arrangement.spacedBy(12.dp)) {
            ParteDoSaldo("Entrou", p.entradas, Icones.ArrowDownLeft, Modifier.weight(1f)); ParteDoSaldo("Saiu", p.saidas, Icones.ArrowUpRight, Modifier.weight(1f))
        }
        val ant = p.anterior
        if (ant != null && ant.saidas > 0 && p.saidas > 0) {
            val dif = p.saidas / ant.saidas - 1
            Text(if (kotlin.math.abs(dif) < .005) "Gasto igual ao de ${ant.trecho}" else "${porcento(kotlin.math.abs(dif))} ${if (dif > 0) "a mais" else "a menos"} de gasto que em ${ant.trecho}",
                Modifier.padding(top = 10.dp), style = letras.bodySmall, color = Color.White.copy(alpha = .9f))
        }
    }
}

@Composable
private fun ParteDoSaldo(nome: String, valor: Double, icone: androidx.compose.ui.graphics.vector.ImageVector, modifier: Modifier) = Row(
    modifier.clip(RoundedCornerShape(16.dp)).background(Color.White.copy(alpha = .13f)).padding(12.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically,
) {
    Icone(icone, Color.White, 18.dp)
    Column { Text(nome, style = letras.labelMedium, color = Color.White.copy(alpha = .85f)); Text(reais(valor), style = letras.titleSmall, color = Color.White, maxLines = 1) }
}

@Composable
private fun Numero(nome: String, valor: String, detalhe: String, modifier: Modifier) = Cartao(modifier) {
    Text(nome, style = letras.labelMedium, color = cores.texto2)
    Text(valor, style = letras.titleLarge, color = cores.texto, maxLines = 1)
    Text(detalhe, style = letras.bodySmall, color = cores.texto2)
}

@Composable
private fun UmLimite(l: Limite) {
    val cor = when { l.percentual >= 100 -> cores.perigo; l.status != "ok" || l.percentual >= 80 -> cores.alerta; else -> cores.marca }
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(l.nome.maiuscula(), Modifier.weight(1f), style = letras.titleSmall, color = cores.texto)
            Text("${reais(l.gasto)} de ${reais(l.limite)}", style = letras.bodySmall, color = cores.texto2)
        }
        Barra((l.percentual / 100).toFloat(), cor)
        Text(if (l.gasto > l.limite) "Passou ${reais(l.gasto - l.limite)} do limite" else "Restam ${reais(l.restante)}" + (l.porDia?.let { ", ${reais(it)} por dia" } ?: ""), style = letras.bodySmall, color = if (cor == cores.marca) cores.texto2 else cor)
    }
}

@Composable
private fun UmaMeta(m: Meta) = Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(m.titulo, Modifier.weight(1f), style = letras.titleSmall, color = cores.texto)
        m.percentual?.let { Text("${it.toInt()}%", style = letras.titleSmall, color = cores.marcaTexto) }
    }
    m.percentual?.let { Barra((it / 100).toFloat(), cores.marca) }
    Text(
        if (m.atingida) "Meta atingida" else listOfNotNull(reais(m.guardado) + (m.alvo?.let { " de ${reais(it)}" } ?: " guardados"), dataDe(m.prazo)?.let { "até ${it.cheia()}" }, m.porMes?.let { "${reais(it)} por mês para chegar lá" }).joinToString(" · "),
        style = letras.bodySmall, color = cores.texto2,
    )
}

@Composable
fun Linha(titulo: String, detalhe: String, valor: String, cor: Color = cores.texto) = Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
    Column(Modifier.weight(1f)) {
        Text(titulo, style = letras.bodyMedium, color = cores.texto, maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (detalhe.isNotEmpty()) Text(detalhe, style = letras.bodySmall, color = cores.texto2)
    }
    Text(valor, style = letras.titleSmall, color = cor)
}
