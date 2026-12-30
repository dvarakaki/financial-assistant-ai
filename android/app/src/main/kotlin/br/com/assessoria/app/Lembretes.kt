package br.com.assessoria.app

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.os.Build
import androidx.core.content.edit
import androidx.core.net.toUri
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.serialization.builtins.ListSerializer
import java.time.LocalDateTime
import java.util.concurrent.TimeUnit

/**
 * Lembretes dos compromissos: um alarme por evento, que toca mesmo com o app
 * fechado e é refeito depois de reiniciar o aparelho ou atualizar o app.
 */
class Lembretes : BroadcastReceiver() {

    override fun onReceive(contexto: Context, intent: Intent) {
        if (intent.data?.scheme != "lembrete") return agendar(contexto)   // o aparelho reiniciou ou o app foi atualizado
        val avisos = contexto.getSystemService(NotificationManager::class.java)
        avisos.createNotificationChannel(NotificationChannel(CANAL, "Compromissos", NotificationManager.IMPORTANCE_HIGH))
        val abrir = Intent(contexto, MainActivity::class.java).putExtra("caminho", "/agenda.html").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val titulo = intent.getStringExtra("titulo")
        val texto = intent.getStringExtra("texto")
        val aviso = Notification.Builder(contexto, CANAL)
            .setSmallIcon(R.drawable.ic_aviso).setColor(contexto.getColor(R.color.marca))
            .setContentTitle(titulo).setContentText(texto)
            .setCategory(Notification.CATEGORY_EVENT).setVisibility(Notification.VISIBILITY_PRIVATE).setAutoCancel(true)
            .setContentIntent(PendingIntent.getActivity(contexto, 0, abrir, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE))
            .build()
        avisos.notify((titulo + texto).hashCode(), aviso)
    }

    companion object {
        private const val CANAL = "compromissos"
        private const val MAXIMO = 60

        fun preferencias(contexto: Context): SharedPreferences = contexto.getSharedPreferences("app", Context.MODE_PRIVATE)

        /** Lê os próximos 30 dias da agenda e refaz os alarmes. */
        suspend fun atualizar(contexto: Context) {
            if (!Api.temSessao || !preferencias(contexto).getBoolean("lembretes", false)) return
            val agenda = Api.enviar<Agenda>("GET", "/agenda/eventos?de=${hoje()}&ate=${hoje().plusDays(30)}", demorado = true)
            val proximos = agenda.eventos.filter { !it.diaInteiro }.sortedBy { it.inicio }
            preferencias(contexto).edit { putString("eventos", json.encodeToString(ListSerializer(Evento.serializer()), proximos)) }
            agendar(contexto)
        }

        fun esquecer(contexto: Context) {
            preferencias(contexto).edit { remove("eventos") }
            agendar(contexto)
        }

        /** Desfaz os alarmes anteriores e agenda os da lista guardada. */
        fun agendar(contexto: Context) {
            val prefs = preferencias(contexto)
            val alarmes = contexto.getSystemService(AlarmManager::class.java)
            repeat(MAXIMO) { i ->
                PendingIntent.getBroadcast(contexto, i, alarme(contexto, i), PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE)?.let { alarmes.cancel(it); it.cancel() }
            }
            if (!prefs.getBoolean("lembretes", false)) return
            val eventos = runCatching { json.decodeFromString<List<Evento>>(prefs.getString("eventos", null) ?: "[]") }.getOrDefault(emptyList())
            val antecedencia = prefs.getInt("antecedencia", 10) * 60_000L
            val agora = System.currentTimeMillis()
            var numero = 0
            for (evento in eventos) {
                if (numero == MAXIMO) break
                // o servidor manda o horário de Brasília, sem o fuso
                val inicio = runCatching { LocalDateTime.parse(evento.inicio).atZone(BRASILIA).toInstant().toEpochMilli() }.getOrNull() ?: continue
                val quando = inicio - antecedencia
                if (quando <= agora) continue
                val hora = "Às " + evento.inicio.substring(11, 16)
                val intent = alarme(contexto, numero).putExtra("titulo", evento.titulo)
                    .putExtra("texto", if (evento.local.isNullOrBlank()) hora else "$hora · ${evento.local}")
                val pendente = PendingIntent.getBroadcast(contexto, numero, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
                if (Build.VERSION.SDK_INT < 31 || alarmes.canScheduleExactAlarms()) alarmes.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, quando, pendente)
                else alarmes.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, quando, pendente)
                numero++
            }
        }

        /** O "data" distingue um alarme do outro (os extras não contam). */
        private fun alarme(contexto: Context, numero: Int) = Intent(contexto, Lembretes::class.java).setData("lembrete:$numero".toUri())
    }
}

/** De tempos em tempos, com o app fechado: traz para os lembretes o que mudou
 *  pelo site ou pelo WhatsApp (e, de quebra, acorda o servidor se ele dormiu). */
class Sincronia(contexto: Context, parametros: WorkerParameters) : CoroutineWorker(contexto, parametros) {
    override suspend fun doWork(): Result {
        Api.iniciar(applicationContext)
        return try { Lembretes.atualizar(applicationContext); Result.success() }
        catch (e: ErroApi) { if (e.status == 401) Result.success() else Result.retry() }
    }

    companion object {
        fun ligar(contexto: Context, ligado: Boolean) {
            val trabalhos = WorkManager.getInstance(contexto)
            if (!ligado) { trabalhos.cancelUniqueWork("sincronia"); return }
            trabalhos.enqueueUniquePeriodicWork("sincronia", ExistingPeriodicWorkPolicy.KEEP,
                PeriodicWorkRequestBuilder<Sincronia>(3, TimeUnit.HOURS)
                    .setConstraints(Constraints(requiredNetworkType = NetworkType.CONNECTED)).build())
        }
    }
}
