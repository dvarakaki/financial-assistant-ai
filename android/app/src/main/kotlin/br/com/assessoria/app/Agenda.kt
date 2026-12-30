@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package br.com.assessoria.app

import android.content.Intent
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.net.URLEncoder
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.temporal.TemporalAdjusters

private fun LocalDate.segunda() = with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY))
private fun quando(iso: String?) = iso?.let { runCatching { LocalDateTime.parse(it) }.getOrNull() }

/** Do Google só dá para mexer no que é da pessoa e não tem convidados. */
val Evento.doGoogle get() = origem == "google"
val Evento.podeMudar get() = !doGoogle || editavel
private val Evento.caminho get() = if (doGoogle) "/agenda/google/" + URLEncoder.encode(id.removePrefix("g:"), "UTF-8") else "/agenda/eventos/$id"

private fun Evento.toca(dia: LocalDate): Boolean {
    val i = quando(inicio) ?: return false
    val f = quando(fim) ?: i
    // o fim é exclusivo: um dia inteiro termina na meia-noite do dia seguinte
    return i.toLocalDate() == dia || (i.toLocalDate() < dia && f > dia.atStartOfDay())
}

class EstadoDaAgenda(private val app: Estado) {
    var dia by mutableStateOf(hoje())
    var mensal by mutableStateOf(false)
    val carga = Carga(Agenda.serializer(), app.escopo)

    /** A grade do mês do dia aberto, com uma folga para a lista do que vem depois. */
    fun inicio(): LocalDate = dia.withDayOfMonth(1).segunda()
    fun ler() { carga.ler("/agenda/eventos?de=${inicio()}&ate=${inicio().plusDays(55)}") }
    fun doDia(d: LocalDate) = carga.dado?.eventos.orEmpty().filter { it.toca(d) }.sortedWith(compareBy({ !it.diaInteiro }, { it.inicio }))
}

@Composable
fun TelaAgenda(app: Estado, aoAjustes: () -> Unit) {
    val e = app.agenda
    var aberto by remember { mutableStateOf<Evento?>(null) }
    var novo by remember { mutableStateOf(false) }
    LaunchedEffect(e.inicio(), app.compromissos) { e.ler() }
    Box(Modifier.fillMaxSize()) {
        Column {
            Cabecalho("Agenda", e.dia.mesPorExtenso()) {
                AnimatedVisibility(e.dia != hoje(), enter = fadeIn(), exit = fadeOut()) { Pastilha("Hoje", false) { e.dia = hoje() } }
                BotaoIcone(if (e.mensal) Icones.ListChecks else Icones.Calendar, if (e.mensal) "Ver a semana" else "Ver o mês") { e.mensal = !e.mensal }
                Avatar(app, aoAjustes)
            }
            Calendario(e)
            PullToRefreshBox(e.carga.carregando && e.carga.dado != null, { e.ler() }, Modifier.weight(1f)) {
                val dados = e.carga.dado
                LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp, 12.dp, 16.dp, 100.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    item { Aviso(e.carga.erro, acao = "Tentar de novo") { e.ler() } }
                    if (dados?.google?.erro != null) item { Aviso(dados.google.erro, perigo = false) }
                    if (dados == null) { if (e.carga.erro == null) item { EsqueletoDeLista(4) } }
                    else {
                        item(key = "dia") { Text(e.dia.porExtenso(), Modifier.padding(start = 4.dp), style = letras.titleMedium, color = cores.texto) }
                        val doDia = e.doDia(e.dia)
                        if (doDia.isEmpty()) item { Vazio(Icones.Calendar, "Dia livre", "Nenhum compromisso marcado.", "Marcar algo") { novo = true } }
                        items(doDia, { "d" + it.id }) { ev -> UmEvento(ev, Modifier.animateItem()) { aberto = ev } }
                        val limite = dataDe(dados.ate) ?: e.dia
                        val proximos = generateSequence(e.dia.plusDays(1)) { it.plusDays(1) }.takeWhile { it <= limite }.map { d -> d to e.doDia(d).filter { dataDe(it.inicio) == d } }.filter { it.second.isNotEmpty() }.take(8).toList()
                        if (proximos.isNotEmpty()) item(key = "depois") { Text("Depois", Modifier.padding(start = 4.dp, top = 14.dp), style = letras.titleMedium, color = cores.texto) }
                        proximos.forEach { (d, eventos) ->
                            item(key = "p$d") { Text(d.porExtenso(), Modifier.animateItem().padding(start = 4.dp, top = 6.dp), style = letras.titleSmall, color = cores.texto2) }
                            items(eventos, { "$d" + it.id }) { ev -> UmEvento(ev, Modifier.animateItem()) { aberto = ev } }
                        }
                    }
                }
            }
        }
        ExtendedFloatingActionButton({ novo = true }, Modifier.align(Alignment.BottomEnd).padding(18.dp), containerColor = cores.marca, contentColor = cores.sobreMarca, shape = RoundedCornerShape(20.dp)) {
            Icone(Icones.Plus, cores.sobreMarca, 22.dp); Text("Evento", Modifier.padding(start = 8.dp), style = letras.labelLarge)
        }
    }
    if (novo) FolhaDoEvento(app, null) { novo = false }
    aberto?.let { FolhaDoEvento(app, it) { aberto = null } }
}

/** Semana ou mês; arrastar para os lados (ou as setas) troca o período. */
@Composable
private fun Calendario(e: EstadoDaAgenda) {
    val toque = LocalHapticFeedback.current
    fun andar(n: Long) { e.dia = if (e.mensal) e.dia.plusMonths(n) else e.dia.plusWeeks(n); toque.performHapticFeedback(HapticFeedbackType.SegmentTick) }
    val inicio = if (e.mensal) e.inicio() else e.dia.segunda()
    Row(verticalAlignment = Alignment.CenterVertically) {
        BotaoIcone(Icones.ChevronLeft, if (e.mensal) "Mês anterior" else "Semana anterior", cores.texto3, modifier = Modifier.width(32.dp)) { andar(-1) }
        AnimatedContent(
            inicio to e.mensal,
            Modifier.weight(1f).pointerInput(e.mensal) {
                var soma = 0f
                detectHorizontalDragGestures({ soma = 0f }, { if (soma > 60.dp.toPx()) andar(-1) else if (soma < -60.dp.toPx()) andar(1) }) { m, d -> soma += d; m.consume() }
            },
            transitionSpec = {
                val lado = if (targetState.first >= initialState.first) 1 else -1
                (slideInHorizontally(tween(260)) { it / 3 * lado } + fadeIn(tween(220))) togetherWith (slideOutHorizontally(tween(200)) { -it / 3 * lado } + fadeOut(tween(120)))
            }, label = "periodo",
        ) { (de, mensal) ->
            Column {
                Row { (0..6L).forEach { Text(letraDoDia(de.plusDays(it).dayOfWeek), Modifier.weight(1f), style = letras.labelSmall, color = cores.texto3, textAlign = TextAlign.Center) } }
                val semanas = if (!mensal) 1 else if (de.plusDays(35).month == de.plusDays(10).month) 6 else 5
                repeat(semanas) { s -> Row { (0..6L).forEach { d -> Dia(e, de.plusDays(s * 7L + d), !mensal || de.plusDays(s * 7L + d).month == de.plusDays(10).month, Modifier.weight(1f)) } } }
            }
        }
        BotaoIcone(Icones.ChevronRight, if (e.mensal) "Próximo mês" else "Próxima semana", cores.texto3, modifier = Modifier.width(32.dp)) { andar(1) }
    }
}

@Composable
private fun Dia(e: EstadoDaAgenda, d: LocalDate, doMes: Boolean, modifier: Modifier) {
    val escolhido = d == e.dia
    val eventos = e.doDia(d)
    val fundo by animateColorAsState(if (escolhido) cores.marca else if (d == hoje()) cores.marcaSuave else cores.fundo, tween(180), label = "dia")
    Column(
        modifier.height(if (e.mensal) 48.dp else 60.dp).padding(2.dp).clip(RoundedCornerShape(15.dp)).background(fundo)
            .semantics(true) { selected = escolhido; contentDescription = d.porExtenso() + if (eventos.isEmpty()) "" else if (eventos.size == 1) ", 1 compromisso" else ", ${eventos.size} compromissos" }
            .tocavel { e.dia = d },
        Arrangement.Center, Alignment.CenterHorizontally,
    ) {
        Text("${d.dayOfMonth}", style = letras.titleSmall, color = if (escolhido) cores.sobreMarca else if (d == hoje()) cores.marcaTexto else if (doMes) cores.texto else cores.texto3)
        Row(Modifier.height(8.dp).padding(top = 3.dp), Arrangement.spacedBy(2.dp)) {
            eventos.take(3).forEach { Box(Modifier.size(5.dp).clip(CircleShape).background(if (escolhido) cores.sobreMarca else cores.evento(it.cor))) }
        }
    }
}

@Composable
private fun UmEvento(ev: Evento, modifier: Modifier, aoTocar: () -> Unit) = Cartao(modifier, 0.dp, aoTocar = aoTocar) {
    Row(Modifier.height(IntrinsicSize.Min)) {
        Box(Modifier.width(5.dp).fillMaxHeight().background(cores.evento(ev.cor)))
        Row(Modifier.padding(14.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
            Column(Modifier.width(48.dp)) {
                if (ev.diaInteiro) Text("Dia todo", style = letras.titleSmall, color = cores.texto)
                else {
                    Text(ev.inicio.drop(11), style = letras.titleSmall, color = cores.texto)
                    if (!ev.semFim && ev.fim != null) Text(ev.fim.drop(11), style = letras.bodySmall, color = cores.texto2)
                }
            }
            Column(Modifier.weight(1f)) {
                Text(ev.titulo, style = letras.titleSmall, color = cores.texto, maxLines = 2, overflow = TextOverflow.Ellipsis)
                val detalhe = listOfNotNull(ev.local, if (ev.doGoogle) "Google Agenda" else null).joinToString(" · ")
                if (detalhe.isNotEmpty()) Text(detalhe, style = letras.bodySmall, color = cores.texto2, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

@Composable
private fun FolhaDoEvento(app: Estado, ev: Evento?, aoFechar: () -> Unit) = Folha(if (ev == null) "Novo evento" else if (ev.podeMudar) "Editar evento" else ev.titulo, aoFechar) {
    val e = app.agenda
    if (ev != null && !ev.podeMudar) {
        Text(listOfNotNull(dataDe(ev.inicio)?.porExtenso(), if (ev.diaInteiro) "dia todo" else ev.inicio.drop(11) + (ev.fim?.let { " às ${it.drop(11)}" } ?: "")).joinToString(", "), style = letras.bodyLarge, color = cores.texto)
        ev.local?.let { Text(it, style = letras.bodyMedium, color = cores.texto2) }
        ev.notas?.let { Text(it, style = letras.bodyMedium, color = cores.texto2) }
        Aviso(if (ev.convidados > 0) "Tem convidados: mude pelo Google Agenda, que avisa todo mundo." else "Não foi você que criou: só dá para mudar pelo Google Agenda.", perigo = false)
        ev.link?.takeIf { it.startsWith("https://") }?.let { link ->
            Botao("Abrir no Google Agenda", Modifier.fillMaxWidth(), Icones.ArrowUpRight, tipo = "suave") {
                runCatching { app.contexto.startActivity(Intent(Intent.ACTION_VIEW, link.toUri()).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
            }
        }
        return@Folha
    }
    val base = remember {
        quando(ev?.inicio) ?: e.dia.atTime(if (e.dia == hoje()) LocalTime.now(BRASILIA).plusHours(1).withMinute(0).withSecond(0).withNano(0) else LocalTime.of(9, 0))
    }
    var titulo by remember { mutableStateOf(ev?.titulo.orEmpty()) }
    var inteiro by remember { mutableStateOf(ev?.diaInteiro == true) }
    var inicio by remember { mutableStateOf(base) }
    var fim by remember { mutableStateOf(quando(ev?.fim)?.let { if (ev?.diaInteiro == true) it.minusDays(1) else it } ?: base.plusHours(1)) }
    var local by remember { mutableStateOf(ev?.local.orEmpty()) }
    var notas by remember { mutableStateOf(ev?.notas.orEmpty()) }
    var cor by remember { mutableStateOf(ev?.cor) }
    var erro by remember { mutableStateOf<String?>(null) }
    var falha by remember { mutableStateOf<String?>(null) }
    var salvando by remember { mutableStateOf(false) }
    // mudou o início: o fim anda junto, com a mesma duração
    fun comecar(novo: LocalDateTime) { fim = novo.plus(java.time.Duration.between(inicio, fim)); inicio = novo; falha = null }

    if (ev?.recorrente == true) Aviso("Este evento se repete: o que mudar aqui vale só para este dia.", perigo = false)
    Campo("Título", titulo, { titulo = it; erro = null }, erro = erro)
    Row(Modifier.fillMaxWidth().toggleable(inteiro, role = Role.Switch) { inteiro = it }, verticalAlignment = Alignment.CenterVertically) {
        Text("Dia inteiro", Modifier.weight(1f), style = letras.bodyLarge, color = cores.texto)
        Switch(inteiro, null, Modifier.padding(vertical = 8.dp))
    }
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        CampoDeData("Começa", inicio.toLocalDate(), Modifier.weight(1.2f)) { comecar(it.atTime(inicio.toLocalTime())) }
        if (!inteiro) CampoDeHora("Às", inicio.toLocalTime(), Modifier.weight(1f)) { h -> h?.let { comecar(inicio.toLocalDate().atTime(it)) } }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        CampoDeData("Termina", fim.toLocalDate(), Modifier.weight(1.2f)) { fim = it.atTime(fim.toLocalTime()); falha = null }
        if (!inteiro) CampoDeHora("Às", fim.toLocalTime(), Modifier.weight(1f)) { h -> h?.let { fim = fim.toLocalDate().atTime(it); falha = null } }
    }
    Campo("Local", local, { local = it }, icone = Icones.MapPin)
    Campo("Notas", notas, { notas = it }, linhas = 3, maximo = 2000)
    Text("Cor", style = letras.titleSmall, color = cores.texto2)
    Row {
        cores.coresDeEvento.forEach { nome ->
            Box(Modifier.weight(1f).height(48.dp).clip(CircleShape).semantics { contentDescription = nome; selected = cor == nome }.tocavel { cor = if (cor == nome) null else nome }, Alignment.Center) {
                Box(Modifier.size(32.dp).clip(CircleShape).background(cores.evento(nome)), Alignment.Center) { if (cor == nome) Icone(Icones.Check, if (cores.escuro) cores.fundo else androidx.compose.ui.graphics.Color.White, 18.dp) }
            }
        }
    }
    Aviso(falha)
    Botao(if (ev == null) "Marcar" else "Salvar", Modifier.fillMaxWidth(), ocupado = salvando) {
        if (titulo.isBlank()) { erro = "Dê um título ao evento."; return@Botao }
        if (if (inteiro) fim.toLocalDate() < inicio.toLocalDate() else fim <= inicio) { falha = "O fim precisa ser depois do começo."; return@Botao }
        salvando = true; falha = null
        app.escopo.launch {
            try {
                val corpo = buildJsonObject {
                    put("titulo", titulo.trim()); put("dia_inteiro", inteiro)
                    put("inicio", (if (inteiro) inicio.toLocalDate().atStartOfDay() else inicio).toString().take(16))
                    put("fim", (if (inteiro) fim.toLocalDate().plusDays(1).atStartOfDay() else fim).toString().take(16))
                    put("local", local.trim().ifEmpty { null }); put("notas", notas.trim().ifEmpty { null }); put("cor", cor)
                }
                if (ev == null) Api.texto("POST", "/agenda/eventos", corpo) else Api.texto("PATCH", ev.caminho, corpo)
                e.dia = inicio.toLocalDate(); app.mudouAgenda(); aoFechar()
                app.avisar(if (ev == null) "Evento marcado" else "Evento salvo")
            } catch (x: ErroApi) { falha = x.message } finally { salvando = false }
        }
    }
    if (ev != null) Botao("Excluir evento", Modifier.fillMaxWidth(), Icones.Trash, tipo = "perigo") {
        app.tentar {
            Api.texto("DELETE", ev.caminho)
            aoFechar(); app.mudouAgenda()
            app.avisar("Evento excluído", "Desfazer") { app.tentar { Api.enviar<JsonObject>("POST", ev.caminho + "/restaurar"); app.mudouAgenda() } }
        }
    }
}
