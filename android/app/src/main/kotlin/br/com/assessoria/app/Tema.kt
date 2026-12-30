@file:OptIn(androidx.compose.ui.text.ExperimentalTextApi::class)

package br.com.assessoria.app

import android.content.Context
import android.content.SharedPreferences
import android.provider.Settings
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import androidx.core.content.edit

/** As cores do site (assets/css/base.css), claro e escuro. */
@Immutable
class Cores(
    val escuro: Boolean,
    val marca: Color, val sobreMarca: Color, val marcaTexto: Color, val marcaSuave: Color,
    val fundo: Color, val cartao: Color, val cartao2: Color, val cartao3: Color, val borda: Color, val bordaForte: Color,
    val texto: Color, val texto2: Color, val texto3: Color,
    val ok: Color, val alerta: Color, val alertaSuave: Color, val perigo: Color, val perigoSuave: Color,
    val capa: Color, val heroi: List<Color>,
    private val eventos: Map<String, Color>,
) {
    fun evento(cor: String?) = eventos[cor] ?: marca
    val coresDeEvento get() = eventos.keys.toList()
    val series get() = listOf(marca, eventos.getValue("laranja"), eventos.getValue("azul"), eventos.getValue("roxo"), eventos.getValue("rosa"), eventos.getValue("cinza"))
}

private val Claro = Cores(
    escuro = false,
    marca = Color(0xFF047857), sobreMarca = Color.White, marcaTexto = Color(0xFF047857), marcaSuave = Color(0xFFECFDF5),
    fundo = Color(0xFFF6F7F9), cartao = Color.White, cartao2 = Color(0xFFF1F3F6), cartao3 = Color(0xFFE6E9EE),
    borda = Color(0xFFE4E7EC), bordaForte = Color(0xFFCDD2DA),
    texto = Color(0xFF0B1220), texto2 = Color(0xFF475467), texto3 = Color(0xFF667085),
    ok = Color(0xFF067647), alerta = Color(0xFFB54708), alertaSuave = Color(0xFFFFFAEB),
    perigo = Color(0xFFB42318), perigoSuave = Color(0xFFFEF3F2),
    capa = Color(0xFF047857), heroi = listOf(Color(0xFF047857), Color(0xFF065F46)),
    eventos = mapOf(
        "azul" to Color(0xFF2563EB), "verde" to Color(0xFF047857), "roxo" to Color(0xFF7C3AED), "rosa" to Color(0xFFDB2777),
        "laranja" to Color(0xFFEA580C), "amarelo" to Color(0xFFCA8A04), "cinza" to Color(0xFF64748B),
    ),
)

private val Escuro = Cores(
    escuro = true,
    marca = Color(0xFF34D399), sobreMarca = Color(0xFF03251C), marcaTexto = Color(0xFF6EE7B7), marcaSuave = Color(0xFF10251F),
    fundo = Color(0xFF0B0E13), cartao = Color(0xFF12161D), cartao2 = Color(0xFF181D25), cartao3 = Color(0xFF222833),
    borda = Color(0xFF232A35), bordaForte = Color(0xFF333C4A),
    texto = Color(0xFFECEFF4), texto2 = Color(0xFFA6AFBD), texto3 = Color(0xFF8A95A5),
    ok = Color(0xFF4ADE80), alerta = Color(0xFFFBBF24), alertaSuave = Color(0xFF2A2415),
    perigo = Color(0xFFFCA5A5), perigoSuave = Color(0xFF2A191C),
    capa = Color(0xFF062A20), heroi = listOf(Color(0xFF065F46), Color(0xFF064034)),
    eventos = mapOf(
        "azul" to Color(0xFF60A5FA), "verde" to Color(0xFF34D399), "roxo" to Color(0xFFA78BFA), "rosa" to Color(0xFFF472B6),
        "laranja" to Color(0xFFFB923C), "amarelo" to Color(0xFFFACC15), "cinza" to Color(0xFF94A3B8),
    ),
)

val LocalCores = staticCompositionLocalOf { Claro }
val cores: Cores @Composable get() = LocalCores.current

/** false quando a pessoa desligou as animações no aparelho. */
val LocalMovimento = staticCompositionLocalOf { true }

private fun plex(peso: FontWeight) =
    Font(R.font.plex, peso, variationSettings = FontVariation.Settings(FontVariation.weight(peso.weight)))

private val Plex = FontFamily(plex(FontWeight.Normal), plex(FontWeight.Medium), plex(FontWeight.SemiBold), plex(FontWeight.Bold))

private fun estilo(tamanho: Int, linha: Int, peso: FontWeight = FontWeight.Normal, aperto: Double = 0.0) =
    TextStyle(fontFamily = Plex, fontSize = tamanho.sp, lineHeight = linha.sp, fontWeight = peso, letterSpacing = aperto.em, fontFeatureSettings = "tnum")

private val Letras = Typography(
    displaySmall = estilo(34, 42, FontWeight.SemiBold, -0.02),
    headlineMedium = estilo(26, 34, FontWeight.SemiBold, -0.015),
    headlineSmall = estilo(22, 30, FontWeight.SemiBold, -0.015),
    titleLarge = estilo(20, 28, FontWeight.SemiBold, -0.01),
    titleMedium = estilo(16, 24, FontWeight.SemiBold),
    titleSmall = estilo(14, 20, FontWeight.SemiBold),
    bodyLarge = estilo(16, 24),
    bodyMedium = estilo(14, 20),
    bodySmall = estilo(13, 18),
    labelLarge = estilo(15, 20, FontWeight.SemiBold),
    labelMedium = estilo(12, 16, FontWeight.Medium),
    labelSmall = estilo(12, 16, FontWeight.Medium),
)
val letras: Typography @Composable get() = MaterialTheme.typography

/** O que a pessoa escolheu neste aparelho. As chaves vêm da versão 1. */
class Ajustes(contexto: Context) {
    val prefs: SharedPreferences = Lembretes.preferencias(contexto)
    private var _tema by mutableStateOf(prefs.getString("tema", "sistema") ?: "sistema")
    private var _lembretes by mutableStateOf(prefs.getBoolean("lembretes", false))
    private var _antecedencia by mutableStateOf(prefs.getInt("antecedencia", 10))
    private var _bloqueio by mutableStateOf(prefs.getBoolean("bloqueio", false))
    var tema: String
        get() = _tema
        set(v) { _tema = v; prefs.edit { putString("tema", v) } }
    var lembretes: Boolean
        get() = _lembretes
        set(v) { _lembretes = v; prefs.edit { putBoolean("lembretes", v) } }
    var antecedencia: Int
        get() = _antecedencia
        set(v) { _antecedencia = v; prefs.edit { putInt("antecedencia", v) } }
    var bloqueio: Boolean
        get() = _bloqueio
        set(v) { _bloqueio = v; prefs.edit { putBoolean("bloqueio", v) } }
}

@Composable
fun Tema(ajustes: Ajustes, conteudo: @Composable () -> Unit) {
    val escuro = when (ajustes.tema) { "claro" -> false; "escuro" -> true; else -> isSystemInDarkTheme() }
    val c = if (escuro) Escuro else Claro
    val contexto = LocalContext.current
    val movimento = remember {
        Settings.Global.getFloat(contexto.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) > 0f
    }
    val base = if (escuro) darkColorScheme() else lightColorScheme()
    val esquema = base.copy(
        primary = c.marca, onPrimary = c.sobreMarca, primaryContainer = c.marcaSuave, onPrimaryContainer = c.marcaTexto,
        secondary = c.marca, onSecondary = c.sobreMarca, secondaryContainer = c.marcaSuave, onSecondaryContainer = c.marcaTexto,
        tertiary = c.marca, onTertiary = c.sobreMarca, tertiaryContainer = c.marcaSuave, onTertiaryContainer = c.marcaTexto,
        background = c.fundo, onBackground = c.texto, surface = c.fundo, onSurface = c.texto,
        surfaceVariant = c.cartao2, onSurfaceVariant = c.texto2, surfaceTint = c.cartao,
        surfaceContainerLowest = c.cartao, surfaceContainerLow = c.cartao, surfaceContainer = c.cartao,
        surfaceContainerHigh = c.cartao, surfaceContainerHighest = c.cartao2,
        outline = c.bordaForte, outlineVariant = c.borda, error = c.perigo, onError = c.cartao,
        errorContainer = c.perigoSuave, onErrorContainer = c.perigo,
        inverseSurface = if (escuro) c.cartao3 else c.texto, inverseOnSurface = if (escuro) c.texto else Color.White,
        inversePrimary = Color(0xFF6EE7B7),
    )
    CompositionLocalProvider(LocalCores provides c, LocalMovimento provides movimento) {
        MaterialTheme(
            colorScheme = esquema, typography = Letras,
            shapes = Shapes(
                small = RoundedCornerShape(10.dp), medium = RoundedCornerShape(14.dp),
                large = RoundedCornerShape(20.dp), extraLarge = RoundedCornerShape(28.dp),
            ),
            content = conteudo,
        )
    }
}
