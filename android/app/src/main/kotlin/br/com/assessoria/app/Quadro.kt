@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package br.com.assessoria.app

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.time.LocalDate
import java.time.LocalTime

val COLUNAS = listOf("a_fazer" to "A fazer", "fazendo" to "Fazendo", "aguardando" to "Aguardando", "feito" to "Feito")
private val ETIQUETAS = listOf(null to "Nenhuma", "trabalho" to "Trabalho", "estudo" to "Estudo", "pessoal" to "Pessoal")

class EstadoDoQuadro(private val app: Estado) {
    var dia by mutableStateOf(hoje())
    val carga = Carga(Quadro.serializer(), app.escopo)
    fun ler() { carga.ler("/quadro?data=$dia") }

    fun coluna(id: String) = carga.dado?.cartoes.orEmpty().filter { it.coluna == id }.sortedBy { it.posicao }

    /** A tela muda na hora; se o servidor recusar, volta ao que era. */
    fun mover(cartao: Cartao, coluna: String, ordem: List<Long> = coluna(coluna).filter { it.id != cartao.id }.map { it.id } + cartao.id) {
        val antes = carga.dado ?: return
        carga.dado = antes.copy(cartoes = antes.cartoes.map { c -> (if (c.id == cartao.id) c.copy(coluna = coluna) else c).let { n -> ordem.indexOf(n.id).let { i -> if (i >= 0) n.copy(posicao = i.toDouble()) else n } } })
        app.escopo.launch {
            try {
                Api.texto("POST", "/quadro/cartoes/${cartao.id}/mover", buildJsonObject {
                    put("coluna", coluna); put("ordem", buildJsonArray { ordem.forEach { add(JsonPrimitive(it)) } }); put("dia_vista", dia.toString())
                })
                if (cartao.coluna != coluna) app.avisar("Movido para ${COLUNAS.first { it.first == coluna }.second}", "Desfazer") {
                    carga.dado?.cartoes?.firstOrNull { it.id == cartao.id }?.let { mover(it, cartao.coluna) }
                }
            } catch (e: ErroApi) { carga.dado = antes; app.avisar(e.message ?: ""); ler() }
        }
    }
}

@Composable
fun TelaQuadro(app: Estado, aoAjustes: () -> Unit) {
    val e = app.quadro
    var aberto by remember { mutableStateOf<Cartao?>(null) }
    var novo by remember { mutableStateOf(false) }
    var calendario by remember { mutableStateOf(false) }
    val paginas = rememberPagerState { COLUNAS.size }
    val escopo = rememberCoroutineScope()
    LaunchedEffect(e.dia, app.compromissos) { e.ler() }
    Box(Modifier.fillMaxSize()) {
        Column {
            Cabecalho("Quadro", e.dia.porExtenso()) {
                BotaoIcone(Icones.ChevronLeft, "Dia anterior") { e.dia = e.dia.minusDays(1) }
                BotaoIcone(Icones.Calendar, "Escolher o dia") { calendario = true }
                BotaoIcone(Icones.ChevronRight, "Próximo dia") { e.dia = e.dia.plusDays(1) }
                Avatar(app, aoAjustes)
            }
            Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp)) {
                COLUNAS.forEachIndexed { i, (id, nome) ->
                    val n = e.coluna(id).size
                    Pastilha(if (n > 0) "$nome  $n" else nome, paginas.currentPage == i) { escopo.launch { paginas.animateScrollToPage(i) } }
                }
            }
            PullToRefreshBox(e.carga.carregando && e.carga.dado != null, { e.ler() }, Modifier.weight(1f)) {
                HorizontalPager(paginas, Modifier.fillMaxSize(), verticalAlignment = Alignment.Top) { p ->
                    val (coluna, _) = COLUNAS[p]
                    val cartoes = e.coluna(coluna)
                    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp, 8.dp, 16.dp, 100.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        item { Aviso(e.carga.erro, acao = "Tentar de novo") { e.ler() } }
                        if (p == 0 && e.carga.dado != null) item { DoDia(app) }
                        if (e.carga.dado == null) { if (e.carga.erro == null) item { EsqueletoDeLista(4) } }
                        else if (cartoes.isEmpty()) item {
                            Vazio(if (coluna == "feito") Icones.CheckCircle else Icones.ListChecks, when (coluna) { "a_fazer" -> "Nada por fazer"; "fazendo" -> "Nada em andamento"; "aguardando" -> "Ninguém te devendo resposta"; else -> "Nada concluído ainda" },
                                "Crie um cartão aqui ou peça ao assessor na conversa.")
                        }
                        items(cartoes, { it.id }) { c -> UmCartao(c, Modifier.animateItem(), { aberto = c }) { e.mover(c, if (c.coluna == "feito") "a_fazer" else "feito") } }
                    }
                }
            }
        }
        ExtendedFloatingActionButton({ novo = true }, Modifier.align(Alignment.BottomEnd).padding(18.dp), containerColor = cores.marca, contentColor = cores.sobreMarca, shape = RoundedCornerShape(20.dp)) {
            Icone(Icones.Plus, cores.sobreMarca, 22.dp); Text("Cartão", Modifier.padding(start = 8.dp), style = letras.labelLarge)
        }
    }
    if (calendario) EscolherData(e.dia, { calendario = false }) { calendario = false; e.dia = it }
    if (novo) FolhaDoCartao(app, null, COLUNAS[paginas.currentPage].first) { novo = false }
    aberto?.let { FolhaDoCartao(app, it, it.coluna) { aberto = null } }
}

@Composable
private fun DoDia(app: Estado) {
    val e = app.quadro
    val q = e.carga.dado ?: return
    var editando by remember { mutableStateOf(false) }
    val toque = LocalHapticFeedback.current
    fun bater(hora: LocalTime?) = app.tentar {
        Api.texto("PUT", "/quadro/ponto/${e.dia}", buildJsonObject { if (hora != null) put("entrada", hora.toString().take(5)) })
        toque.performHapticFeedback(HapticFeedbackType.Confirm); editando = false; e.ler(); app.avisar("Ponto registrado")
    }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Cartao {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Icone(Icones.Clock, cores.marcaTexto, 22.dp)
                Column(Modifier.weight(1f)) {
                    Text("Ponto", style = letras.titleSmall, color = cores.texto)
                    Text(q.ponto?.let { "Entrada às $it" } ?: "Ainda não registrado", style = letras.bodySmall, color = cores.texto2)
                }
                if (q.ponto != null || e.dia != hoje()) Botao("Editar", tipo = "suave") { editando = true } else Botao("Bater ponto") { bater(null) }
            }
        }
        if (q.aviso != null) Aviso(q.aviso, perigo = false)
        if (q.compromissos.isNotEmpty()) Cartao {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Na agenda", style = letras.titleSmall, color = cores.texto)
                q.compromissos.forEach { c ->
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        Text(c.inicio.orEmpty(), style = letras.titleSmall, color = cores.marcaTexto)
                        Text(listOfNotNull(c.titulo, c.local).joinToString(" · "), style = letras.bodyMedium, color = cores.texto2, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
        }
    }
    if (editando) Folha("Ponto de ${e.dia.curta()}", { editando = false }) {
        var hora by remember { mutableStateOf(q.ponto?.let { runCatching { LocalTime.parse(it) }.getOrNull() } ?: LocalTime.now(BRASILIA).withSecond(0).withNano(0)) }
        CampoDeHora("Entrada", hora, Modifier.fillMaxWidth()) { it?.let { h -> hora = h } }
        Botao("Salvar", Modifier.fillMaxWidth()) { bater(hora) }
        if (q.ponto != null) Botao("Apagar o ponto", Modifier.fillMaxWidth(), Icones.Trash, tipo = "perigo") { app.tentar { Api.texto("DELETE", "/quadro/ponto/${e.dia}"); editando = false; e.ler() } }
    }
}

@Composable
private fun corDaEtiqueta(e: String?) = when (e) { "trabalho" -> cores.evento("azul"); "estudo" -> cores.evento("roxo"); else -> cores.evento("laranja") }

@Composable
private fun UmCartao(c: Cartao, modifier: Modifier, aoTocar: () -> Unit, aoConcluir: () -> Unit) {
    val feito = c.coluna == "feito"
    val toque = LocalHapticFeedback.current
    Cartao(modifier, 0.dp, aoTocar = aoTocar) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            BotaoIcone(if (feito) Icones.CheckCircle else Icones.Circulo, if (feito) "Reabrir ${c.titulo}" else "Concluir ${c.titulo}", if (feito) cores.ok else cores.texto3, modifier = Modifier.padding(start = 6.dp)) { toque.performHapticFeedback(HapticFeedbackType.Confirm); aoConcluir() }
            Column(Modifier.weight(1f).padding(top = 14.dp, bottom = 14.dp, end = 16.dp, start = 4.dp), Arrangement.spacedBy(5.dp)) {
                Text(c.titulo, style = letras.titleSmall, color = if (feito) cores.texto2 else cores.texto, textDecoration = if (feito) TextDecoration.LineThrough else null)
                if (!c.notas.isNullOrBlank()) Text(c.notas, style = letras.bodySmall, color = cores.texto2, maxLines = 2, overflow = TextOverflow.Ellipsis)
                if (c.etiqueta != null || c.horario != null) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    c.etiqueta?.let { Etiqueta(it.maiuscula(), corDaEtiqueta(it)) }
                    c.horario?.let { Text(it, style = letras.labelMedium, color = cores.texto2) }
                }
            }
        }
    }
}

@Composable
private fun FolhaDoCartao(app: Estado, c: Cartao?, colunaInicial: String, aoFechar: () -> Unit) = Folha(if (c == null) "Novo cartão" else "Editar cartão", aoFechar) {
    val e = app.quadro
    var titulo by remember { mutableStateOf(c?.titulo.orEmpty()) }
    var notas by remember { mutableStateOf(c?.notas.orEmpty()) }
    var etiqueta by remember { mutableStateOf(c?.etiqueta) }
    var hora by remember { mutableStateOf(c?.horario?.let { runCatching { LocalTime.parse(it) }.getOrNull() }) }
    var dia by remember { mutableStateOf<LocalDate>(dataDe(c?.dia) ?: e.dia) }
    var coluna by remember { mutableStateOf(colunaInicial) }
    var erro by remember { mutableStateOf<String?>(null) }
    var falha by remember { mutableStateOf<String?>(null) }
    var salvando by remember { mutableStateOf(false) }
    var apagar by remember { mutableStateOf(false) }

    Campo("O que precisa ser feito", titulo, { titulo = it; erro = null }, erro = erro, maximo = 300)
    Text("Coluna", style = letras.titleSmall, color = cores.texto2)
    Opcoes(COLUNAS, coluna) { coluna = it ?: coluna }
    if (c != null) {
        val ids = e.coluna(c.coluna).map { it.id }
        val i = ids.indexOf(c.id)
        if (ids.size > 1 && i >= 0) Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            fun trocar(para: Int) { e.mover(c, c.coluna, ids.toMutableList().also { it.add(para, it.removeAt(i)) }) }
            Botao("Subir", Modifier.weight(1f), Icones.ArrowUp, i > 0, tipo = "suave") { trocar(i - 1) }
            Botao("Descer", Modifier.weight(1f), Icones.ArrowDown, i < ids.size - 1, tipo = "suave") { trocar(i + 1) }
        }
    }
    Text("Etiqueta", style = letras.titleSmall, color = cores.texto2)
    Opcoes(ETIQUETAS, etiqueta) { etiqueta = it }
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        CampoDeData("Dia", dia, Modifier.weight(1f)) { dia = it }
        CampoDeHora("Horário", hora, Modifier.weight(1f), podeLimpar = true) { hora = it }
    }
    Campo("Notas", notas, { notas = it }, linhas = 3, maximo = 2000)
    Aviso(falha)
    Botao(if (c == null) "Criar cartão" else "Salvar", Modifier.fillMaxWidth(), ocupado = salvando) {
        if (titulo.isBlank()) { erro = "Dê um título ao cartão."; return@Botao }
        salvando = true; falha = null
        app.escopo.launch {
            try {
                val corpo = buildJsonObject {
                    put("titulo", titulo.trim()); put("notas", notas.trim().ifEmpty { null }); put("etiqueta", etiqueta)
                    put("horario", hora?.toString()?.take(5)); put("dia", dia.toString())
                    if (c == null) put("coluna", coluna)
                }
                if (c == null) Api.texto("POST", "/quadro/cartoes", corpo) else {
                    Api.texto("PATCH", "/quadro/cartoes/${c.id}", corpo)
                    if (coluna != c.coluna) Api.texto("POST", "/quadro/cartoes/${c.id}/mover", buildJsonObject {
                        put("coluna", coluna); put("dia_vista", e.dia.toString())
                        put("ordem", buildJsonArray { (e.coluna(coluna).map { it.id } + c.id).forEach { add(JsonPrimitive(it)) } })
                    })
                }
                e.ler(); aoFechar(); app.avisar(if (c == null) "Cartão criado" else "Cartão salvo")
            } catch (x: ErroApi) { falha = x.message } finally { salvando = false }
        }
    }
    if (c != null) Botao("Apagar cartão", Modifier.fillMaxWidth(), Icones.Trash, tipo = "perigo") { apagar = true }
    if (apagar && c != null) Confirmar("Apagar este cartão?", "“${c.titulo}” sai do quadro. Não dá para desfazer.", "Apagar", { apagar = false }) {
        app.tentar { Api.texto("DELETE", "/quadro/cartoes/${c.id}"); e.ler(); aoFechar(); app.avisar("Cartão apagado") }
    }
}
