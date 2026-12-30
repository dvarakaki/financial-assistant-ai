package br.com.assessoria.app;

import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.text.ParseException;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

/**
 * Lembretes dos compromissos. A tela manda a lista dos próximos eventos
 * (app.js) e o celular agenda um alarme para cada um; eles tocam mesmo com o
 * app fechado e são refeitos depois de reiniciar o aparelho.
 */
public class Lembretes extends BroadcastReceiver {

    private static final String CANAL = "compromissos";
    private static final int MAXIMO = 60;

    static SharedPreferences preferencias(Context contexto) {
        return contexto.getSharedPreferences("app", Context.MODE_PRIVATE);
    }

    static void guardar(Context contexto, String eventos) {
        preferencias(contexto).edit().putString("eventos", eventos).apply();
        agendar(contexto);
    }

    /** Desfaz os alarmes anteriores e agenda os da lista guardada. */
    static void agendar(Context contexto) {
        SharedPreferences prefs = preferencias(contexto);
        AlarmManager alarmes = contexto.getSystemService(AlarmManager.class);
        for (int i = 0; i < MAXIMO; i++) {
            PendingIntent antigo = PendingIntent.getBroadcast(contexto, i, alarme(contexto, i),
                    PendingIntent.FLAG_NO_CREATE | PendingIntent.FLAG_IMMUTABLE);
            if (antigo != null) {
                alarmes.cancel(antigo);
                antigo.cancel();
            }
        }
        if (!prefs.getBoolean("lembretes", false)) return;

        // o servidor manda o horário de Brasília, sem o fuso
        SimpleDateFormat formato = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm", Locale.US);
        formato.setTimeZone(TimeZone.getTimeZone("America/Sao_Paulo"));
        long antecedencia = prefs.getInt("antecedencia", 10) * 60_000L;
        long agora = System.currentTimeMillis();
        try {
            JSONArray eventos = new JSONArray(prefs.getString("eventos", "[]"));
            int numero = 0;
            for (int i = 0; i < eventos.length() && numero < MAXIMO; i++) {
                JSONObject evento = eventos.getJSONObject(i);
                Date inicio = formato.parse(evento.getString("inicio"));
                if (inicio == null) continue;
                long quando = inicio.getTime() - antecedencia;
                if (quando <= agora) continue;

                String hora = evento.getString("inicio").substring(11);
                String local = evento.optString("local");
                Intent intent = alarme(contexto, numero)
                        .putExtra("titulo", evento.getString("titulo"))
                        .putExtra("texto", local.isEmpty() ? "Às " + hora : "Às " + hora + " · " + local);
                PendingIntent pendente = PendingIntent.getBroadcast(contexto, numero, intent,
                        PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
                if (Build.VERSION.SDK_INT < 31 || alarmes.canScheduleExactAlarms()) {
                    alarmes.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, quando, pendente);
                } else {
                    alarmes.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, quando, pendente);
                }
                numero++;
            }
        } catch (JSONException | ParseException erro) {
            android.util.Log.w("Lembretes", "lista de eventos ilegível", erro);
        }
    }

    /** O "data" distingue um alarme do outro (os extras não contam). */
    private static Intent alarme(Context contexto, int numero) {
        return new Intent(contexto, Lembretes.class).setData(Uri.parse("lembrete:" + numero));
    }

    @Override
    public void onReceive(Context contexto, Intent intent) {
        if (intent.getData() == null || !"lembrete".equals(intent.getData().getScheme())) {
            agendar(contexto);   // o aparelho reiniciou ou o app foi atualizado
            return;
        }
        NotificationManager avisos = contexto.getSystemService(NotificationManager.class);
        avisos.createNotificationChannel(new NotificationChannel(
                CANAL, "Compromissos", NotificationManager.IMPORTANCE_HIGH));
        Intent abrir = new Intent(contexto, MainActivity.class)
                .putExtra("caminho", "/agenda.html")
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        int numero = Integer.parseInt(intent.getData().getSchemeSpecificPart());
        Notification aviso = new Notification.Builder(contexto, CANAL)
                .setSmallIcon(R.drawable.ic_aviso)
                .setColor(contexto.getColor(R.color.marca))
                .setContentTitle(intent.getStringExtra("titulo"))
                .setContentText(intent.getStringExtra("texto"))
                .setCategory(Notification.CATEGORY_EVENT)
                .setVisibility(Notification.VISIBILITY_PRIVATE)
                .setAutoCancel(true)
                .setContentIntent(PendingIntent.getActivity(contexto, numero, abrir,
                        PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE))
                .build();
        avisos.notify((intent.getStringExtra("titulo") + intent.getStringExtra("texto")).hashCode(), aviso);
    }
}
