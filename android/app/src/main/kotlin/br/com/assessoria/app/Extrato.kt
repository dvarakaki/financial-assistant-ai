@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class, androidx.compose.foundation.ExperimentalFoundationApi::class)

package br.com.assessoria.app

import android.content.ContentValues
import android.content.Intent
import android.provider.MediaStore
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.IOException
import java.net.URLEncoder
import java.time.LocalDate

class EstadoDoExtrato(private val app: Estado) {
    var periodo by mutableStateOf("mes")
    var de by mutableStateOf(hoje().withDayOfMonth(1))
    var ate by mutableStateOf(hoje())
    var tipo by mutableStateOf<String?>(null)
    var categoria by mutableStateOf<String?>(null)
    var busca by mutableStateOf("")
    val carga = Carga(Extrato.serializer(), app.escopo)
    val lancamentos = mutableStateListOf<Lancamento>()
    val saldos = mutableStateListOf<DiaDoExtrato>()
    var pagina = 1
    var temMais by mutableStateOf(false)
    var lendoMais by mutableStateOf(false)

    fun datas(): Pair<LocalDate?, LocalDate?> {
        val inicio = hoje().withDayOfMonth(1)
        return when (periodo) {
            "mes" -> inicio to inicio.plusMonths(1).minusDays(1)
            "passado" -> inicio.minusMonths(1) to inicio.minusDays(1)
            "90" -> hoje().minusDays(89) to hoje()
            "tudo" -> null to null
            else -> de to ate
        }
    }

    fun filtros(): String {
        val (d, a) = datas()
        return listOf("de" to d, "ate" to a, "tipo" to tipo, "categoria" to categoria, "busca" to busca.trim().ifEmpty { null })
            .filter { it.second != null }.joinToString("&") { "${it.first}=${URLEncoder.encode(it.second.toString(), "UTF-8")}" }
    }

    fun ler() { carga.ler("/financeiro/extrato?${filtros()}") }

    fun mostrar(e: Extrato?) {
        lancamentos.clear(); saldos.clear()
        pagina = 1; temMais = e?.temMais == true
        if (e != null) { lancamentos += e.lancamentos; saldos += e.dias }
    }

    fun mais() {
        if (lendoMais || !temMais) return
        lendoMais = true
        val f = filtros()
        app.escopo.launch {
            try {
                val e = Api.get<Extrato>("/financeiro/extrato?$f&pagina=${pagina + 1}")
                if (f == filtros()) {
                    pagina++; temMais = e.temMais
                    lancamentos += e.lancamentos.filter { n -> lancamentos.none { it.id == n.id } }
                    saldos += e.dias.filter { n -> saldos.none { it.dia == n.dia } }
                }
            } catch (e: ErroApi) { temMais = false; app.avisar(e.message ?: "") }
            finally { lendoMais = false }
        }
    }
}

@Composable
fun TelaExtrato(app: Estado, aoAjustes: () -> Unit) {
    val e = app.extrato
    val contexto = LocalContext.current
    var menu by remember { mutableStateOf(false) }
    var editando by remember { mutableStateOf<Lancamento?>(null) }
    var novo by remember { mutableStateOf(false) }
    var escolhendo by remember { mutableStateOf(false) }
    var lendoPrint by remember { mutableStateOf(false) }
    var lidos by remember { mutableStateOf<List<ItemLido>?>(null) }
    LaunchedEffect(e.periodo, e.de, e.ate, e.tipo, e.categoria, app.financas) { e.ler() }
    LaunchedEffect(e.busca) { if (e.carga.dado != null) { delay(400); e.ler() } }
    LaunchedEffect(e.carga.dado) { e.mostrar(e.carga.dado) }
    LaunchedEffect(Unit) { app.lerCategorias() }

    val escolher = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) app.escopo.launch {
            val foto = lerFoto(contexto, uri) ?: return@launch app.avisar("Não consegui abrir essa imagem.")
            lendoPrint = true
            try {
                val itens = Api.enviar<LancamentosLidos>("POST", "/financeiro/importar-print", buildJsonObject { put("imagem", foto.dados) }, demorado = true).lancamentos
                if (itens.isEmpty()) app.avisar("Não achei transações nesse print.") else lidos = itens
            } catch (erro: ErroApi) { app.avisar(erro.message ?: "") }
            finally { lendoPrint = false }
        }
    }

    Box(Modifier.fillMaxSize()) {
        Column {
            Cabecalho("Extrato", e.carga.dado?.let { if (it.total == 1) "1 lançamento" else "${it.total} lançamentos" }) {
                Box {
                    BotaoIcone(Icones.MoreVertical, "Mais opções") { menu = true }
                    DropdownMenu(menu, { menu = false }, containerColor = cores.cartao, shape = RoundedCornerShape(18.dp)) {
                        DropdownMenuItem({ Text("Importar um print do banco") }, { menu = false; escolher.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) }, leadingIcon = { Icone(Icones.Image) }, enabled = !lendoPrint)
                        DropdownMenuItem({ Text("Baixar em CSV") }, { menu = false; baixarCsv(app) }, leadingIcon = { Icone(Icones.Download) })
                    }
                }
                Avatar(app, aoAjustes)
            }
            Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp)) {
                listOf("mes" to "Este mês", "passado" to "Mês passado", "90" to "90 dias", "tudo" to "Tudo").forEach { (id, nome) -> Pastilha(nome, e.periodo == id) { e.periodo = id } }
                Pastilha(if (e.periodo == "datas") "${e.de.curta()} a ${e.ate.curta()}" else "Escolher datas", e.periodo == "datas", icone = Icones.Calendar) { escolhendo = true }
            }
            PullToRefreshBox(e.carga.carregando && e.carga.dado != null, { e.ler() }, Modifier.weight(1f)) {
                LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp, 8.dp, 16.dp, 100.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    item { Aviso(e.carga.erro, acao = "Tentar de novo") { e.ler() } }
                    e.carga.dado?.let { d -> item { Totais(d) } }
                    item {
                        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            Segmentos(listOf("" to "Tudo", "entradas" to "Entradas", "saidas" to "Saídas"), e.tipo.orEmpty()) { e.tipo = it.ifEmpty { null } }
                            Campo("Buscar", e.busca, { e.busca = it }, maximo = 80, icone = Icones.Search,
                                fim = if (e.busca.isEmpty()) null else ({ BotaoIcone(Icones.X, "Limpar busca") { e.busca = "" } }))
                            val categorias = e.carga.dado?.categorias.orEmpty()
                            if (categorias.isNotEmpty()) Row(Modifier.horizontalScroll(rememberScrollState()), Arrangement.spacedBy(8.dp)) {
                                categorias.forEach { c -> Pastilha(c, e.categoria == c) { e.categoria = if (e.categoria == c) null else c } }
                            }
                        }
                    }
                    if (lendoPrint) item {
                        Cartao { Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            CircularProgressIndicator(Modifier.size(20.dp), cores.marca, 2.dp); Text("Lendo o print…", style = letras.titleSmall, color = cores.texto)
                        } }
                    }
                    if (e.carga.dado == null) { if (e.carga.erro == null) item { EsqueletoDeLista() } }
                    else if (e.carga.dado?.total == 0) item { Vazio(Icones.Receipt, "Nada por aqui", "Nenhum lançamento com esses filtros.", "Novo lançamento") { novo = true } }
                    e.lancamentos.groupBy { it.dia }.forEach { (dia, itens) ->
                        item(key = dia) {
                            Row(Modifier.animateItem().padding(top = 8.dp, start = 4.dp, end = 4.dp)) {
                                Text(dataDe(dia)?.porExtenso() ?: dia, Modifier.weight(1f), style = letras.titleSmall, color = cores.texto2)
                                e.saldos.firstOrNull { it.dia == dia }?.saldo?.let { Text("Saldo ${reais(it)}", style = letras.bodySmall, color = cores.texto2) }
                            }
                        }
                        items(itens, { it.id }) { l -> UmLancamento(l, Modifier.animateItem()) { editando = l } }
                    }
                    if (e.temMais) item {
                        LaunchedEffect(e.pagina, e.lancamentos.size) { e.mais() }
                        Box(Modifier.fillMaxWidth().padding(16.dp), Alignment.Center) { CircularProgressIndicator(Modifier.size(24.dp), cores.marca, 2.dp) }
                    }
                }
            }
        }
        ExtendedFloatingActionButton({ novo = true }, Modifier.align(Alignment.BottomEnd).padding(18.dp), containerColor = cores.marca, contentColor = cores.sobreMarca, shape = RoundedCornerShape(20.dp)) {
            Icone(Icones.Plus, cores.sobreMarca, 22.dp); Text("Lançar", Modifier.padding(start = 8.dp), style = letras.labelLarge)
        }
    }
    if (novo) FolhaDeLancamento(app, null) { novo = false }
    editando?.let { FolhaDeLancamento(app, it) { editando = null } }
    if (escolhendo) Folha("Escolher datas", { escolhendo = false }) {
        var de by remember { mutableStateOf(e.datas().first ?: e.de) }
        var ate by remember { mutableStateOf(e.datas().second ?: e.ate) }
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) { CampoDeData("De", de, Modifier.weight(1f)) { de = it }; CampoDeData("Até", ate, Modifier.weight(1f)) { ate = it } }
        Botao("Ver este período", Modifier.fillMaxWidth()) { e.de = minOf(de, ate); e.ate = maxOf(de, ate); e.periodo = "datas"; escolhendo = false }
    }
    lidos?.let { itens ->
        Folha("Conferir o print", { lidos = null }) {
            Conferencia(itens, app.categorias) { lista ->
                Api.texto("POST", "/financeiro/lancamentos/lote", buildJsonObject { put("lancamentos", lista) })
                lidos = null; app.financas++
                app.avisar(if (lista.size == 1) "1 lançamento criado" else "${lista.size} lançamentos criados")
            }
        }
    }
}

@Composable
private fun Totais(e: Extrato) = Cartao {
    Row {
        listOf(Triple("Entrou", e.entradas, cores.ok), Triple("Saiu", e.saidas, cores.texto), Triple("Sobrou", e.saldo, if (e.saldo < 0) cores.perigo else cores.marcaTexto)).forEach { (nome, v, cor) ->
            Column(Modifier.weight(1f)) {
                Text(nome, style = letras.labelMedium, color = cores.texto2)
                AnimatedContent(v, label = nome) { Text(reais(it), style = letras.titleSmall, color = cor, maxLines = 1) }
            }
        }
    }
}

@Composable
private fun UmLancamento(l: Lancamento, modifier: Modifier, aoTocar: () -> Unit) = Cartao(modifier, 14.dp, aoTocar = aoTocar) {
    val entrou = l.tipo == "entradas"
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(42.dp).clip(RoundedCornerShape(14.dp)).background(if (entrou) cores.marcaSuave else cores.cartao2), contentAlignment = Alignment.Center) {
            Icone(if (entrou) Icones.ArrowDownLeft else Icones.ArrowUpRight, if (entrou) cores.marcaTexto else cores.texto2)
        }
        Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
            Text(l.descricao ?: l.categoria?.maiuscula() ?: "Lançamento", style = letras.titleSmall, color = cores.texto, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(listOfNotNull(l.categoria?.maiuscula(), l.forma).joinToString(" · "), style = letras.bodySmall, color = cores.texto2, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Text((if (entrou) "+ " else "− ") + reais(l.valor), style = letras.titleSmall, color = if (entrou) cores.ok else cores.texto)
    }
}

private fun corpoDo(tipo: String, valor: Double, dia: LocalDate, categoria: String?, descricao: String, forma: String?) = buildJsonObject {
    put("tipo", tipo); put("valor", valor); put("dia", dia.toString())
    put("categoria", categoria); put("descricao", descricao.trim().ifEmpty { null }); put("forma", forma?.trim()?.ifEmpty { null })
}

@Composable
private fun FolhaDeLancamento(app: Estado, l: Lancamento?, aoFechar: () -> Unit) = Folha(if (l == null) "Novo lançamento" else "Editar lançamento", aoFechar) {
    var tipo by remember { mutableStateOf(l?.tipo ?: "saidas") }
    var valor by remember { mutableStateOf(l?.let { valorParaCampo(it.valor) }.orEmpty()) }
    var descricao by remember { mutableStateOf(l?.descricao.orEmpty()) }
    var dia by remember { mutableStateOf(dataDe(l?.dia) ?: hoje()) }
    var categoria by remember { mutableStateOf(l?.categoria?.lowercase()) }
    var forma by remember { mutableStateOf(l?.forma.orEmpty()) }
    var erro by remember { mutableStateOf<String?>(null) }
    var falha by remember { mutableStateOf<String?>(null) }
    var salvando by remember { mutableStateOf(false) }
    var apagar by remember { mutableStateOf(false) }
    val toque = LocalHapticFeedback.current

    Segmentos(listOf("saidas" to "Saída", "entradas" to "Entrada"), tipo) { tipo = it }
    Campo("Valor", valor, { valor = it; erro = null }, erro = erro, certo = lerValor(valor) != null, prefixo = "R$ ", maximo = 16, teclado = KeyboardOptions(keyboardType = KeyboardType.Decimal))
    Campo("Descrição", descricao, { descricao = it })
    CampoDeData("Dia", dia, Modifier.fillMaxWidth()) { dia = it }
    Text("Categoria", style = letras.titleSmall, color = cores.texto2)
    Opcoes((app.categorias.map { it.lowercase() } + listOfNotNull(categoria)).distinct().map { it to it.maiuscula() }, categoria) { categoria = if (categoria == it) null else it }
    Campo("Forma de pagamento", forma, { forma = it }, maximo = 32, ajuda = "Opcional: pix, crédito, dinheiro…", teclado = KeyboardOptions(KeyboardCapitalization.None))
    Aviso(falha)
    Botao(if (l == null) "Lançar" else "Salvar", Modifier.fillMaxWidth(), ocupado = salvando) {
        val v = lerValor(valor)
        if (v == null) { erro = "Informe um valor maior que zero, como 32,50."; toque.performHapticFeedback(HapticFeedbackType.Reject); return@Botao }
        salvando = true; falha = null
        app.escopo.launch {
            try {
                val corpo = corpoDo(tipo, v, dia, categoria, descricao, forma)
                if (l == null) Api.texto("POST", "/financeiro/lancamentos", corpo) else Api.texto("PUT", "/financeiro/lancamentos/${l.id}", corpo)
                toque.performHapticFeedback(HapticFeedbackType.Confirm)
                app.financas++; app.avisar(if (l == null) "Lançamento criado" else "Lançamento salvo"); aoFechar()
            } catch (e: ErroApi) { falha = e.message } finally { salvando = false }
        }
    }
    if (l != null) Botao("Apagar lançamento", Modifier.fillMaxWidth(), Icones.Trash, tipo = "perigo") { apagar = true }
    if (apagar && l != null) Confirmar("Apagar este lançamento?", "${l.descricao ?: l.categoria.orEmpty()}, ${reais(l.valor)}, sai do extrato e dos totais.", "Apagar", { apagar = false }) {
        app.tentar { Api.texto("DELETE", "/financeiro/lancamentos/${l.id}"); app.financas++; app.avisar("Lançamento apagado"); aoFechar() }
    }
}

// ================================================================ print: conferir antes de gravar

private class ItemEditavel(i: ItemLido) {
    var incluir by mutableStateOf(!i.repetido)
    val repetido = i.repetido
    var tipo by mutableStateOf(i.tipo)
    var valor by mutableStateOf(valorParaCampo(i.valor))
    var dia by mutableStateOf(dataDe(i.dia) ?: hoje())
    var descricao by mutableStateOf(i.descricao.orEmpty())
    var categoria by mutableStateOf(i.categoria)
    val forma = i.forma
    var aberto by mutableStateOf(false)
}

/** A lista lida do print, toda editável; depois o resumo; só o último botão grava. */
@Composable
fun Conferencia(lidos: List<ItemLido>, categorias: List<String>, aoGravar: suspend (JsonArray) -> Unit) {
    val itens = remember(lidos) { lidos.map(::ItemEditavel) }
    var revisando by remember { mutableStateOf(false) }
    var gravando by remember { mutableStateOf(false) }
    var falha by remember { mutableStateOf<String?>(null) }
    val escopo = rememberCoroutineScope()
    val marcados = itens.filter { it.incluir }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        TituloDeSecao(if (revisando) "Confirme o que vai ser lançado" else "Confira e corrija o que foi lido", if (revisando) null else "Toque em um item para editar. Nada foi gravado ainda.")
        (if (revisando) marcados else itens).forEach { i -> key(i) { if (revisando) Linha(i.descricao.ifEmpty { "Sem descrição" }, "${i.dia.cheia()} · ${i.categoria.orEmpty().maiuscula()}", (if (i.tipo == "entradas") "+ " else "− ") + reais(lerValor(i.valor) ?: 0.0), if (i.tipo == "entradas") cores.ok else cores.texto) else Editavel(i, categorias) } }
        if (revisando) {
            fun soma(t: String) = marcados.filter { it.tipo == t }.sumOf { lerValor(it.valor) ?: 0.0 }
            Text("Entradas ${reais(soma("entradas"))} · Saídas ${reais(soma("saidas"))}", style = letras.titleSmall, color = cores.texto2)
        }
        Aviso(falha)
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            if (revisando) Botao("Voltar", tipo = "suave", ativo = !gravando) { revisando = false }
            Botao(if (revisando) "Lançar ${marcados.size}" else "Revisar", Modifier.weight(1f), ativo = marcados.isNotEmpty(), ocupado = gravando) {
                falha = null
                val ruim = marcados.firstOrNull { lerValor(it.valor) == null }
                if (ruim != null) { ruim.aberto = true; revisando = false; falha = "Há um valor inválido em “${ruim.descricao}”."; return@Botao }
                if (!revisando) { revisando = true; return@Botao }
                gravando = true
                escopo.launch {
                    try {
                        aoGravar(buildJsonArray { marcados.forEach { add(corpoDo(it.tipo, lerValor(it.valor)!!, it.dia, it.categoria, it.descricao, it.forma)) } })
                    } catch (e: ErroApi) { falha = e.message } finally { gravando = false }
                }
            }
        }
    }
}

@Composable
private fun Editavel(i: ItemEditavel, categorias: List<String>) = Column(
    Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(cores.cartao2).padding(end = 12.dp, bottom = if (i.aberto) 12.dp else 0.dp),
) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Checkbox(i.incluir, { i.incluir = it }, Modifier.semantics { contentDescription = "Importar ${i.descricao}" })
        Row(Modifier.weight(1f).tocavel("Editar") { i.aberto = !i.aberto }.padding(vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(i.descricao.ifEmpty { "Sem descrição" }, style = letras.titleSmall, color = if (i.incluir) cores.texto else cores.texto3, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text("${i.dia.curta()} · ${i.categoria.orEmpty().maiuscula()}", style = letras.bodySmall, color = cores.texto2, maxLines = 1)
                if (i.repetido) Text("Parece já estar no extrato", style = letras.bodySmall, color = cores.alerta)
            }
            Text((if (i.tipo == "entradas") "+ " else "− ") + "R$ " + i.valor, style = letras.titleSmall, color = if (i.tipo == "entradas") cores.ok else cores.texto)
        }
    }
    AnimatedVisibility(i.aberto) {
        Column(Modifier.padding(start = 12.dp), Arrangement.spacedBy(10.dp)) {
            Segmentos(listOf("saidas" to "Saída", "entradas" to "Entrada"), i.tipo) { i.tipo = it }
            Campo("Descrição", i.descricao, { i.descricao = it })
            Campo("Valor", i.valor, { i.valor = it }, prefixo = "R$ ", maximo = 16, teclado = KeyboardOptions(keyboardType = KeyboardType.Decimal), erro = if (lerValor(i.valor) == null) "Informe um valor maior que zero." else null)
            CampoDeData("Dia", i.dia, Modifier.fillMaxWidth()) { i.dia = it }
            Row(Modifier.horizontalScroll(rememberScrollState()), Arrangement.spacedBy(8.dp)) {
                (categorias + listOfNotNull(i.categoria)).distinctBy { it.lowercase() }.forEach { c -> Pastilha(c.maiuscula(), c.equals(i.categoria, true)) { i.categoria = c } }
            }
        }
    }
}

// ================================================================ CSV

private fun baixarCsv(app: Estado) = app.tentar {
    val bytes = Api.bytes("GET", "/financeiro/extrato.csv?${app.extrato.filtros()}")
    val uri = withContext(Dispatchers.IO) {
        val pasta = app.contexto.contentResolver
        try {
            pasta.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, "extrato-${hoje()}.csv"); put(MediaStore.Downloads.MIME_TYPE, "text/csv")
            })?.also { pasta.openOutputStream(it)!!.use { s -> s.write(bytes) } }
        } catch (_: IOException) { null }
    } ?: throw ErroApi("Não consegui salvar em Downloads. Confira o espaço livre.")
    app.avisar("Extrato salvo em Downloads", "Compartilhar") {
        val enviar = Intent(Intent.ACTION_SEND).setType("text/csv").putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        enviar.clipData = android.content.ClipData.newRawUri(null, uri)
        app.contexto.startActivity(Intent.createChooser(enviar, null).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_GRANT_READ_URI_PERMISSION))
    }
}
