package br.com.assessoria.app

import android.content.Context
import android.content.SharedPreferences
import android.os.Build
import android.webkit.CookieManager
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.edit
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.serialization.KSerializer
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import okhttp3.Call
import okhttp3.Callback
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import java.io.File
import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** O que deu errado, já em uma frase para a tela. status 0: não chegou ao servidor. */
class ErroApi(mensagem: String, val status: Int = 0) : IOException(mensagem)

val json = Json {
    ignoreUnknownKeys = true
    coerceInputValues = true
    isLenient = true   // o id dos eventos vem como número (daqui) ou texto (do Google)
    explicitNulls = false
}

object Api {
    private lateinit var prefs: SharedPreferences
    private lateinit var cache: File
    private val raiz: HttpUrl = BuildConfig.SERVIDOR.toHttpUrl()
    private const val COOKIE = "assessoria_sessao"

    /** Pedidos esperando há mais de 4 s: o servidor pode estar acordando. */
    var lentos by mutableIntStateOf(0)
        private set

    /** O servidor recusou a sessão guardada. */
    var sessaoCaiu by mutableStateOf(false)

    fun iniciar(contexto: Context) {
        if (::prefs.isInitialized) return
        prefs = contexto.getSharedPreferences("sessao", Context.MODE_PRIVATE)
        cache = File(contexto.cacheDir, "telas")
        herdarSessaoAntiga(contexto)
    }

    /** Até a 1.1 o app era uma WebView: aproveita o login que ficou nela. */
    private fun herdarSessaoAntiga(contexto: Context) {
        if (prefs.getBoolean("herdou", false)) return
        prefs.edit { putBoolean("herdou", true) }
        if (!File(contexto.dataDir, "app_webview").exists()) return
        runCatching {
            val cookies = CookieManager.getInstance()
            cookies.getCookie(BuildConfig.SERVIDOR)?.split(";")?.map { it.trim() }
                ?.firstOrNull { it.startsWith("$COOKIE=") }?.substringAfter("=")
                ?.let { prefs.edit { putString("token", it) } }
            cookies.removeAllCookies(null)
        }
    }

    val temSessao get() = prefs.getString("token", null) != null

    fun esquecerSessao() {
        prefs.edit { remove("token"); remove("usuario") }
        cache.deleteRecursively()
    }

    var usuarioGuardado: Usuario?
        get() = prefs.getString("usuario", null)?.let { runCatching { json.decodeFromString<Usuario>(it) }.getOrNull() }
        set(valor) = prefs.edit { putString("usuario", valor?.let { json.encodeToString(Usuario.serializer(), it) }) }

    private object Biscoitos : CookieJar {
        override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) {
            val sessao = cookies.lastOrNull { it.name == COOKIE } ?: return
            val vale = sessao.expiresAt > System.currentTimeMillis() && sessao.value.isNotBlank()
            prefs.edit { if (vale) putString("token", sessao.value) else remove("token") }
        }

        override fun loadForRequest(url: HttpUrl): List<Cookie> {
            val token = prefs.getString("token", null) ?: return emptyList()
            if (url.host != raiz.host) return emptyList()
            return listOf(Cookie.Builder().name(COOKIE).value(token).hostOnlyDomain(raiz.host).build())
        }
    }

    private val cliente by lazy {
        OkHttpClient.Builder()
            .cookieJar(Biscoitos)
            .connectTimeout(20, TimeUnit.SECONDS)
            .readTimeout(100, TimeUnit.SECONDS)   // o Render segura o pedido enquanto o servidor sobe
            .writeTimeout(60, TimeUnit.SECONDS)
            .followRedirects(false)
            .addInterceptor {
                it.proceed(
                    it.request().newBuilder()
                        // "AssessorIAApp" vale sessão de 30 dias (app/auth.py)
                        .header("User-Agent", "AssessorIAApp/${BuildConfig.VERSION_NAME} (Android ${Build.VERSION.RELEASE})")
                        .header("Accept", "application/json").build()
                )
            }.build()
    }

    private fun pedido(metodo: String, caminho: String, corpo: JsonElement?): Request {
        val dados = corpo?.toString()?.toRequestBody("application/json".toMediaType())
            ?: if (metodo == "GET" || metodo == "DELETE") null else ByteArray(0).toRequestBody()
        return Request.Builder().url(raiz.resolve(caminho)!!).method(metodo, dados).build()
    }

    private suspend fun Call.esperar(): Response = suspendCancellableCoroutine { espera ->
        espera.invokeOnCancellation { cancel() }
        enqueue(object : Callback {
            override fun onFailure(call: Call, e: IOException) {
                if (espera.isActive) espera.resumeWithException(ErroApi("Não consegui falar com o servidor. Confira a internet e tente de novo."))
            }

            override fun onResponse(call: Call, response: Response) =
                espera.resume(response) { _, sobra, _ -> sobra.close() }
        })
    }

    private fun conferir(resposta: Response, caminho: String) {
        if (resposta.isSuccessful) return
        val texto = runCatching { resposta.body.string() }.getOrDefault("")
        if (resposta.code == 401 && !caminho.startsWith("/auth/login")) {
            sessaoCaiu = true
            throw ErroApi("Sua sessão terminou. Entre de novo.", 401)
        }
        // "detail" em texto já vem pronto para a tela; em lista, é a validação do Pydantic
        val detalhe = runCatching { ((json.parseToJsonElement(texto) as JsonObject)["detail"] as JsonPrimitive).contentOrNull }.getOrNull()
        throw ErroApi(
            detalhe ?: when (resposta.code) {
                422 -> "Confira os campos e tente de novo."
                502, 503, 504 -> "O servidor está subindo ou fora do ar. Tente de novo em instantes."
                else -> "Algo deu errado no servidor (${resposta.code}). Tente de novo."
            },
            resposta.code,
        )
    }

    private suspend fun <T> avisandoDemora(silencioso: Boolean, bloco: suspend () -> T): T = coroutineScope {
        val aviso = if (silencioso) null else launch(Dispatchers.Main) {
            delay(4000)
            lentos++
            try { awaitCancellation() } finally { lentos-- }
        }
        try { bloco() } finally { aviso?.cancel() }
    }

    suspend fun texto(metodo: String, caminho: String, corpo: JsonElement? = null, demorado: Boolean = false) =
        bytes(metodo, caminho, corpo, demorado).decodeToString()

    suspend fun bytes(metodo: String, caminho: String, corpo: JsonElement? = null, demorado: Boolean = false): ByteArray =
        avisandoDemora(demorado) {
            withContext(Dispatchers.IO) {
                cliente.newCall(pedido(metodo, caminho, corpo)).esperar().use {
                    conferir(it, caminho)
                    try { it.body.bytes() } catch (_: IOException) { throw ErroApi("A conexão caiu no meio. Tente de novo.") }
                }
            }
        }

    suspend inline fun <reified T> get(caminho: String): T = json.decodeFromString(texto("GET", caminho))

    suspend inline fun <reified T> enviar(metodo: String, caminho: String, corpo: JsonElement? = null, demorado: Boolean = false): T =
        json.decodeFromString(texto(metodo, caminho, corpo, demorado))

    /** NDJSON: um evento por linha; linha em branco é só sinal de vida. */
    suspend fun linhas(caminho: String, corpo: JsonElement, aoReceber: suspend (JsonObject) -> Unit) = withContext(Dispatchers.IO) {
        cliente.newCall(pedido("POST", caminho, corpo)).esperar().use { resposta ->
            conferir(resposta, caminho)
            val fonte = resposta.body.source()
            while (true) {
                currentCoroutineContext().ensureActive()
                val linha = try { fonte.readUtf8Line() } catch (_: IOException) { throw ErroApi("A conexão caiu.") } ?: break
                if (linha.isBlank()) continue
                val evento = json.parseToJsonElement(linha) as JsonObject
                withContext(Dispatchers.Main) { aoReceber(evento) }
            }
        }
    }

    // ------------------------------------------------ última resposta de cada tela

    private fun arquivo(caminho: String) = File(cache, caminho.replace(Regex("[^A-Za-z0-9]"), "_").take(120))

    suspend fun guardada(caminho: String): String? = withContext(Dispatchers.IO) {
        runCatching { arquivo(caminho).takeIf { it.exists() }?.readText() }.getOrNull()
    }

    suspend fun guardar(caminho: String, texto: String) = withContext(Dispatchers.IO) {
        runCatching { cache.mkdirs(); arquivo(caminho).writeText(texto) }
        Unit
    }
}

/**
 * Os dados de uma tela: mostra na hora o que ficou da última vez e troca pelo
 * que vier do servidor. Sem nada guardado, a tela mostra o esqueleto.
 */
class Carga<T>(private val formato: KSerializer<T>, private val escopo: CoroutineScope) {
    var dado by mutableStateOf<T?>(null)
    var erro by mutableStateOf<String?>(null)
    var carregando by mutableStateOf(false)
        private set
    private var caminho: String? = null
    private var trabalho: Job? = null
    private var vez = 0

    fun ler(novo: String, aoChegar: (T) -> Unit = {}): Job {
        val mudou = novo != caminho
        caminho = novo
        trabalho?.cancel()
        val minha = ++vez
        carregando = true
        erro = null
        return escopo.launch {
            try {
                if (mudou) {
                    dado = null
                    Api.guardada(novo)?.let { dado = runCatching { json.decodeFromString(formato, it) }.getOrNull() }
                }
                val texto = Api.texto("GET", novo)
                val lido = json.decodeFromString(formato, texto)
                dado = lido
                aoChegar(lido)
                Api.guardar(novo, texto)
            } catch (e: ErroApi) {
                erro = e.message
            } catch (_: IllegalArgumentException) {
                erro = "Não entendi a resposta do servidor. Tente de novo."
            } finally {
                if (minha == vez) carregando = false
            }
        }.also { trabalho = it }
    }

    fun reler() = caminho?.let { ler(it) }
}
