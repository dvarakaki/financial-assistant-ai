package br.com.assessoria.app

import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.hardware.biometrics.BiometricManager.Authenticators
import android.hardware.biometrics.BiometricPrompt
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.CancellationSignal
import android.os.SystemClock
import android.util.Base64
import android.view.WindowManager
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.core.content.IntentCompat
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream

/** O que chegou de fora: um atalho, um lembrete ou algo compartilhado. */
class Chegada(val caminho: String? = null, val texto: String? = null, val imagem: Uri? = null)

class MainActivity : ComponentActivity() {
    private lateinit var ajustes: Ajustes
    private var chegada by mutableStateOf<Chegada?>(null)
    private var trancado by mutableStateOf(false)
    private var pedindo = false
    private var saiuEm = 0L

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Api.iniciar(applicationContext)
        ajustes = Ajustes(this)
        trancado = ajustes.bloqueio
        if (savedInstanceState == null) receber(intent)
        enableEdgeToEdge()
        setContent {
            Tema(ajustes) {
                val escuro = cores.escuro
                var abrindo by rememberSaveable { mutableStateOf(true) }
                val claroNaBarra = escuro || abrindo || trancado
                // também quando a abertura termina: o sistema refaz as barras ao tirar a dele
                LaunchedEffect(escuro, abrindo, trancado) {
                    val invisivel = android.graphics.Color.TRANSPARENT
                    val barra = if (claroNaBarra) SystemBarStyle.dark(invisivel) else SystemBarStyle.light(invisivel, invisivel)
                    enableEdgeToEdge(barra, barra)
                }
                // com o bloqueio ligado, a tela também não aparece nos apps recentes nem em prints
                LaunchedEffect(ajustes.bloqueio) {
                    if (ajustes.bloqueio) window.addFlags(WindowManager.LayoutParams.FLAG_SECURE) else window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
                }
                Box(Modifier.fillMaxSize().background(cores.fundo)) {
                    if (!trancado) App(ajustes, chegada, { chegada = null }, ::pedirDigital)
                    AnimatedVisibility(trancado && !abrindo, enter = fadeIn(), exit = fadeOut()) { Trava() }
                    if (abrindo) Abertura { abrindo = false }
                }
            }
        }
    }

    @androidx.compose.runtime.Composable
    private fun Trava() = Box(Modifier.fillMaxSize().background(cores.capa), contentAlignment = Alignment.Center) {
        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(16.dp)) {
            Marca(110.dp, Color.White)
            Text("AssessorIA está bloqueado", style = letras.titleLarge, color = Color.White)
            Botao("Desbloquear", Modifier.padding(top = 8.dp), Icones.Fingerprint, tipo = "suave") { destrancar() }
        }
    }

    // ---------------------------------------------------------------- bloqueio

    override fun onStart() {
        super.onStart()
        if (!ajustes.bloqueio) { trancado = false; return }
        if (saiuEm > 0 && SystemClock.elapsedRealtime() - saiuEm > 60_000) trancado = true
        if (trancado) destrancar()
    }

    override fun onStop() {
        super.onStop()
        if (!isChangingConfigurations && !trancado) saiuEm = SystemClock.elapsedRealtime()
    }

    private fun destrancar() = pedirDigital("Desbloquear o AssessorIA") { if (it) { trancado = false; saiuEm = SystemClock.elapsedRealtime() } }

    /** Digital, rosto ou a senha do aparelho. */
    fun pedirDigital(titulo: String, aoResponder: (Boolean) -> Unit) {
        if (pedindo) return
        pedindo = true
        val pedido = BiometricPrompt.Builder(this).setTitle(titulo)
        if (Build.VERSION.SDK_INT >= 30) pedido.setAllowedAuthenticators(Authenticators.BIOMETRIC_WEAK or Authenticators.DEVICE_CREDENTIAL)
        else @Suppress("DEPRECATION") pedido.setDeviceCredentialAllowed(true)
        pedido.build().authenticate(CancellationSignal(), mainExecutor, object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(resultado: BiometricPrompt.AuthenticationResult?) { pedindo = false; aoResponder(true) }
            override fun onAuthenticationError(codigo: Int, mensagem: CharSequence?) {
                pedindo = false
                if (codigo == BiometricPrompt.BIOMETRIC_ERROR_NO_DEVICE_CREDENTIAL)
                    Toast.makeText(this@MainActivity, "Configure antes um bloqueio de tela no aparelho.", Toast.LENGTH_LONG).show()
                aoResponder(false)
            }
        })
    }

    // ---------------------------------------------------------------- o que vem de fora

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        receber(intent)
    }

    private fun receber(intent: Intent) {
        if (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return
        if (intent.action == Intent.ACTION_SEND) {
            val arquivo = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
            chegada = when {
                intent.type.orEmpty().startsWith("text/") -> Chegada(texto = intent.getCharSequenceExtra(Intent.EXTRA_TEXT)?.toString()?.take(4000))
                // só content://: um file:// poderia apontar para os arquivos do próprio app
                arquivo?.scheme == "content" -> Chegada(imagem = arquivo)
                else -> null
            }
        } else intent.getStringExtra("caminho")?.let { chegada = Chegada(caminho = it) }
    }
}

/** Uma imagem pronta para mandar (data URL) e para mostrar. */
class Foto(val dados: String, val bitmap: Bitmap)

/** Lê e reduz a imagem: o servidor aceita até 8 milhões de caracteres. */
suspend fun lerFoto(contexto: android.content.Context, uri: Uri): Foto? = withContext(Dispatchers.IO) {
    runCatching {
        val original = ImageDecoder.decodeBitmap(ImageDecoder.createSource(contexto.contentResolver, uri)) { d, info, _ ->
            d.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
            val maior = maxOf(info.size.width, info.size.height)
            if (maior > 2400) d.setTargetSize(info.size.width * 2400 / maior, (info.size.height * 2400 / maior).coerceAtLeast(1))
        }
        val bytes = ByteArrayOutputStream().also { original.compress(Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
        val previa = BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = 2 })
        Foto("data:image/jpeg;base64," + Base64.encodeToString(bytes, Base64.NO_WRAP), previa)
    }.getOrNull()
}
