package br.com.assessoria.app

import android.content.Context
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Snackbar
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

private class Aba(val rota: String, val nome: String, val icone: ImageVector)
private val ABAS = listOf(
    Aba("conversa", "Conversa", Icones.Message), Aba("quadro", "Quadro", Icones.Kanban), Aba("agenda", "Agenda", Icones.Calendar),
    Aba("painel", "Painel", Icones.LayoutDashboard), Aba("extrato", "Extrato", Icones.Receipt),
)

/** Tudo que as telas de uma conta dividem. Some ao sair da conta. */
class Estado(val escopo: CoroutineScope, val contexto: Context, usuario: Usuario, val ajustes: Ajustes) {
    var usuario by mutableStateOf(usuario)
    val avisos = SnackbarHostState()
    val conversa = EstadoDaConversa(this)
    val painel = Carga(Painel.serializer(), escopo)
    val extrato = EstadoDoExtrato(this)
    val quadro = EstadoDoQuadro(this)
    val agenda = EstadoDaAgenda(this)
    var categorias by mutableStateOf<List<String>>(emptyList())

    /** Sobe quando algum lançamento muda: painel e extrato se releem. */
    var financas by mutableIntStateOf(0)
    var compromissos by mutableIntStateOf(0)

    /** Uma mensagem por vez: a nova substitui a que está na tela. */
    fun avisar(texto: String, acao: String? = null, aoTocar: () -> Unit = {}) {
        escopo.launch {
            avisos.currentSnackbarData?.dismiss()
            if (avisos.showSnackbar(texto, acao, duration = if (acao == null) SnackbarDuration.Short else SnackbarDuration.Long) == SnackbarResult.ActionPerformed) aoTocar()
        }
    }

    /** Roda uma escrita; o erro vira aviso. */
    fun tentar(bloco: suspend () -> Unit) = escopo.launch {
        try { bloco() } catch (e: ErroApi) { avisar(e.message ?: "Não deu certo. Tente de novo.") }
    }

    fun lerCategorias() { if (categorias.isEmpty()) escopo.launch { runCatching { categorias = Api.get<Categorias>("/financeiro/categorias").categorias } } }

    fun mudouAgenda() { compromissos++; escopo.launch { runCatching { Lembretes.atualizar(contexto) } } }
}

@Composable
fun App(ajustes: Ajustes, chegada: Chegada?, aoReceber: () -> Unit, pedirDigital: (String, (Boolean) -> Unit) -> Unit) {
    var usuario by remember { mutableStateOf(if (Api.temSessao) Api.usuarioGuardado else null) }
    var conferindo by remember { mutableStateOf(Api.temSessao && usuario == null) }
    var tentativa by remember { mutableIntStateOf(0) }
    var falha by remember { mutableStateOf<String?>(null) }
    val contexto = LocalContext.current
    val escopo = rememberCoroutineScope()

    fun sair() {
        usuario = null; conferindo = false
        Api.esquecerSessao(); Lembretes.esquecer(contexto); Sincronia.ligar(contexto, false)
    }
    // A conta guardada abre na hora; o servidor confirma em seguida.
    LaunchedEffect(tentativa) {
        if (!Api.temSessao) return@LaunchedEffect
        falha = null
        try {
            val sessao = Api.get<Sessao>("/auth/sessao")
            if (sessao.usuario != null) { usuario = sessao.usuario; Api.usuarioGuardado = sessao.usuario; conferindo = false } else sair()
        } catch (e: ErroApi) { falha = e.message }
    }
    LaunchedEffect(Api.sessaoCaiu) { if (Api.sessaoCaiu) { Api.sessaoCaiu = false; sair() } }

    AnimatedContent(usuario?.id, transitionSpec = { fadeIn(tween(300)) togetherWith fadeOut(tween(180)) }, label = "conta") { id ->
        val atual = usuario
        when {
            id != null && atual != null -> key(id) {
                Logado(ajustes, atual, chegada, aoReceber, pedirDigital) { escopo.launch { runCatching { Api.texto("POST", "/auth/logout") }; sair() } }
            }
            id != null -> Box(Modifier.fillMaxSize())
            conferindo -> Column(Modifier.fillMaxSize().padding(32.dp), Arrangement.spacedBy(16.dp, Alignment.CenterVertically), Alignment.CenterHorizontally) {
                if (falha == null) {
                    CircularProgressIndicator(color = cores.marca)
                    Text(if (Api.lentos > 0) "Acordando o servidor… pode levar até um minuto." else "Entrando…", style = letras.bodyMedium, color = cores.texto2)
                } else { Aviso(falha); Botao("Tentar de novo") { tentativa++ } }
            }
            else -> TelaDeEntrada { usuario = it; Api.usuarioGuardado = it }
        }
    }
}

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
private fun Logado(ajustes: Ajustes, usuario: Usuario, chegada: Chegada?, aoReceber: () -> Unit, pedirDigital: (String, (Boolean) -> Unit) -> Unit, aoSair: () -> Unit) {
    val contexto = LocalContext.current
    val escopo = rememberCoroutineScope()
    val estado = remember { Estado(escopo, contexto.applicationContext, usuario, ajustes) }
    LaunchedEffect(usuario) { estado.usuario = usuario }
    val nav = rememberNavController()
    val rota = nav.currentBackStackEntryAsState().value?.destination?.route
    val toque = LocalHapticFeedback.current

    LaunchedEffect(Unit) {
        Sincronia.ligar(contexto, ajustes.lembretes)
        runCatching { Lembretes.atualizar(contexto) }
    }
    LaunchedEffect(chegada) {
        val c = chegada ?: return@LaunchedEffect
        aoReceber()
        when {
            c.texto != null -> { nav.aba("conversa"); estado.conversa.rascunho = c.texto }
            c.imagem != null -> {
                nav.aba("conversa")
                // fora deste efeito: aoReceber() o reinicia e cancelaria a leitura
                escopo.launch {
                    val foto = lerFoto(contexto, c.imagem)
                    if (foto != null) estado.conversa.foto = foto else estado.avisar("Não consegui abrir essa imagem.")
                }
            }
            c.caminho != null -> {
                if (c.caminho.endsWith("#nova")) estado.conversa.nova()
                nav.aba(ABAS.firstOrNull { it.rota in c.caminho }?.rota ?: "conversa")
            }
        }
    }

    Scaffold(
        containerColor = cores.fundo,
        snackbarHost = {
            // o aviso sobe para não cobrir o botão flutuante nem o campo da conversa
            val acima = rota != "painel" && ABAS.any { it.rota == rota }
            SnackbarHost(estado.avisos, Modifier.padding(bottom = if (acima) 72.dp else 0.dp)) { Snackbar(it, shape = RoundedCornerShape(16.dp)) }
        },
        bottomBar = {
            AnimatedVisibility(ABAS.any { it.rota == rota } && !WindowInsets.isImeVisible, enter = expandVertically() + fadeIn(), exit = shrinkVertically() + fadeOut()) {
                Column {
                    HorizontalDivider(color = cores.borda)
                    NavigationBar(containerColor = cores.cartao) {
                        ABAS.forEach { aba ->
                            NavigationBarItem(
                                rota == aba.rota, { if (rota != aba.rota) { toque.performHapticFeedback(HapticFeedbackType.SegmentTick); nav.aba(aba.rota) } },
                                { Icon(aba.icone, null, Modifier.size(23.dp)) }, label = { Text(aba.nome, style = letras.labelMedium, maxLines = 1) },
                                colors = NavigationBarItemDefaults.colors(
                                    selectedIconColor = cores.marcaTexto, selectedTextColor = cores.marcaTexto, indicatorColor = cores.marcaSuave,
                                    unselectedIconColor = cores.texto3, unselectedTextColor = cores.texto2,
                                ),
                            )
                        }
                    }
                }
            }
        },
    ) { margem ->
        Column(Modifier.fillMaxSize().padding(margem).consumeWindowInsets(margem)) {
            AnimatedVisibility(Api.lentos > 0) {
                Row(Modifier.fillMaxWidth().background(cores.alertaSuave).padding(horizontal = 20.dp, vertical = 10.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
                    CircularProgressIndicator(Modifier.size(16.dp), cores.alerta, 2.dp)
                    Text("Acordando o servidor… pode levar até um minuto.", style = letras.bodySmall, color = cores.alerta)
                }
            }
            NavHost(
                nav, "conversa", Modifier.weight(1f),
                enterTransition = { fadeIn(tween(200, 60)) + scaleIn(tween(240, 40), .985f) }, exitTransition = { fadeOut(tween(90)) },
                popEnterTransition = { fadeIn(tween(200, 60)) }, popExitTransition = { fadeOut(tween(90)) },
            ) {
                val abrirAjustes = { nav.navigate("ajustes") { launchSingleTop = true } }
                composable("conversa") { TelaConversa(estado, abrirAjustes) }
                composable("quadro") { TelaQuadro(estado, abrirAjustes) }
                composable("agenda") { TelaAgenda(estado, abrirAjustes) }
                composable("painel") { TelaPainel(estado, abrirAjustes) }
                composable("extrato") { TelaExtrato(estado, abrirAjustes) }
                val folha: (String, @Composable () -> Unit) -> Unit = { nome, tela ->
                    composable(nome,
                        enterTransition = { slideInHorizontally(tween(280)) { it / 4 } + fadeIn(tween(220)) }, popExitTransition = { slideOutHorizontally(tween(220)) { it / 4 } + fadeOut(tween(160)) },
                    ) { tela() }
                }
                val voltar: () -> Unit = { nav.popBackStack() }
                folha("ajustes") { TelaAjustes(estado, voltar, { nav.navigate(it) { launchSingleTop = true } }, pedirDigital, aoSair) }
                folha("conta") { TelaDaConta(estado, voltar) }
                folha("perfil") { TelaDoPerfil(estado, voltar) }
            }
        }
    }
}

private fun NavHostController.aba(rota: String) = navigate(rota) {
    popUpTo(graph.findStartDestination().id) { saveState = true }
    launchSingleTop = true
    restoreState = true
}

/** As iniciais de quem entrou: abre as configurações. */
@Composable
fun Avatar(estado: Estado, aoTocar: () -> Unit) = Box(
    Modifier.size(48.dp).semantics(true) { contentDescription = "Configurações" }.clip(CircleShape).tocavel(aoTocar = aoTocar), contentAlignment = Alignment.Center,
) {
    Box(Modifier.size(38.dp).clip(CircleShape).background(cores.marcaSuave), contentAlignment = Alignment.Center) {
        val partes = estado.usuario.nome.trim().split(Regex("\\s+")).filter { it.isNotEmpty() }
        Text((partes.take(1) + partes.drop(1).takeLast(1)).joinToString("") { it.take(1) }.uppercase().ifEmpty { "?" }, style = letras.titleSmall, color = cores.marcaTexto)
    }
}
