package br.com.assessoria.app;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.KeyguardManager;
import android.content.ActivityNotFoundException;
import android.content.ContentValues;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.animation.ValueAnimator;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.Animatable;
import android.hardware.biometrics.BiometricManager;
import android.hardware.biometrics.BiometricPrompt;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.os.Environment;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.util.Base64;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.animation.AccelerateInterpolator;
import android.view.animation.DecelerateInterpolator;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Arrays;
import java.util.List;

/**
 * O app: as telas do AssessorIA numa WebView, mais o que só um aplicativo faz
 * (receber prints por "Compartilhar", lembretes, trava por biometria, salvar
 * o CSV em Downloads, botão voltar e atalhos).
 *
 * A página conversa com o app pelo objeto window.AssessorNative (classe Ponte,
 * usada por frontend/assets/js/app.js). Só o endereço do servidor carrega aqui
 * dentro; qualquer outro link abre no navegador.
 */
public class MainActivity extends Activity {

    private static final int PEDIDO_ARQUIVO = 1;
    private static final int PEDIDO_NOTIFICACAO = 2;
    private static final long FOLGA_DO_BLOQUEIO = 60_000;
    private static final int TAMANHO_MAXIMO_PRINT = 15 * 1024 * 1024;
    private static final List<String> ATALHOS =
            Arrays.asList("/index.html#nova", "/agenda.html", "/quadro.html", "/extrato.html");

    private final Uri servidor = Uri.parse(BuildConfig.SERVIDOR);

    private FrameLayout raiz;
    private WebView web;
    private LinearLayout espera;
    private TextView esperaTexto;
    private ProgressBar giro;
    private Button tentar;
    private LinearLayout trava;
    private ValueCallback<Uri[]> escolhaDeArquivo;
    private volatile String compartilhado;
    private boolean falhou;
    private boolean desbloqueado;
    private boolean pedindoDigital;
    private long saiuEm;
    private String ultimaUrl;

    /** A splash fica pelo menos o tempo da marca se desenhar. */
    private static final long ABERTURA = 1150;
    private long abriuEm;
    private boolean abrindo;
    private boolean barraEscura;
    private int barraCor;

    private final Runnable avisoDeDemora = () -> {
        giro.animate().alpha(1).setDuration(200);
        esperaTexto.setText("Acordando o servidor… na primeira vez do dia pode levar até um minuto.");
        esperaTexto.animate().alpha(1).setDuration(200);
    };
    private final Runnable mostrarGiro = () -> giro.animate().alpha(1).setDuration(300);
    private final Runnable sairDaAbertura = this::sairDaAbertura;

    @Override
    protected void onCreate(Bundle estado) {
        super.onCreate(estado);
        montarTela();
        String caminho = receber(getIntent());
        web.loadUrl(BuildConfig.SERVIDOR + (caminho != null ? caminho : "/index.html"));
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        String caminho = receber(intent);
        if (caminho != null) carregar(BuildConfig.SERVIDOR + caminho);
    }

    /** O que abriu o app: um atalho (devolve a tela) ou um "Compartilhar". */
    private String receber(Intent intent) {
        if (intent == null || (intent.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0) return null;
        if (Intent.ACTION_SEND.equals(intent.getAction())) {
            compartilhado = lerCompartilhado(intent);
            return compartilhado != null ? "/index.html" : null;
        }
        String caminho = intent.getStringExtra("caminho");
        return caminho != null && ATALHOS.contains(caminho) ? caminho : null;
    }

    private String lerCompartilhado(Intent intent) {
        try {
            String tipo = intent.getType() == null ? "" : intent.getType();
            if (tipo.startsWith("text/")) {
                CharSequence texto = intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
                return texto == null ? null : new JSONObject().put("texto", texto.toString()).toString();
            }
            @SuppressWarnings("deprecation")
            Uri arquivo = intent.getParcelableExtra(Intent.EXTRA_STREAM);
            // só content://: um file:// poderia apontar para os arquivos do próprio app
            if (arquivo == null || !"content".equals(arquivo.getScheme())) return null;
            String mime = getContentResolver().getType(arquivo);
            if (mime == null || !mime.startsWith("image/")) mime = "image/jpeg";
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            try (InputStream entrada = getContentResolver().openInputStream(arquivo)) {
                if (entrada == null) return null;
                byte[] bloco = new byte[65536];
                for (int n; (n = entrada.read(bloco)) > 0; ) {
                    bytes.write(bloco, 0, n);
                    if (bytes.size() > TAMANHO_MAXIMO_PRINT) {
                        avisar("Essa imagem é grande demais.");
                        return null;
                    }
                }
            }
            String dados = "data:" + mime + ";base64," + Base64.encodeToString(bytes.toByteArray(), Base64.NO_WRAP);
            return new JSONObject().put("imagem", dados).toString();
        } catch (IOException | JSONException | SecurityException erro) {
            avisar("Não consegui abrir o que foi compartilhado.");
            return null;
        }
    }

    // ---------------------------------------------------------------- tela

    @SuppressLint("SetJavaScriptEnabled")
    private void montarTela() {
        raiz = new FrameLayout(this);
        raiz.setBackgroundColor(getColor(R.color.fundo));

        if (BuildConfig.DEBUG) WebView.setWebContentsDebuggingEnabled(true);
        web = new WebView(this);
        web.setBackgroundColor(Color.TRANSPARENT);
        WebSettings ajustes = web.getSettings();
        ajustes.setJavaScriptEnabled(true);
        ajustes.setDomStorageEnabled(true);
        ajustes.setAllowFileAccess(false);
        ajustes.setUserAgentString(ajustes.getUserAgentString() + " AssessorIAApp/" + BuildConfig.VERSION_NAME);
        CookieManager.getInstance().setAcceptCookie(true);
        web.addJavascriptInterface(new Ponte(), "AssessorNative");
        web.setWebViewClient(new Paginas());
        web.setWebChromeClient(new Arquivos());
        web.setDownloadListener((url, agente, disposicao, mime, tamanho) -> baixar(url, agente, disposicao, mime));
        raiz.addView(web, cheio());

        espera = coluna();
        espera.setBackgroundColor(getColor(R.color.capa));
        ImageView marca = new ImageView(this);
        marca.setImageResource(R.drawable.anim_abertura);
        TextView nome = texto("AssessorIA", 28, android.R.color.white);
        nome.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        nome.setPadding(0, 0, 0, dp(28));
        esperaTexto = texto("", 15, android.R.color.white);
        esperaTexto.setMinLines(3);   // o aviso não empurra a marca
        giro = new ProgressBar(this);
        giro.setIndeterminateTintList(ColorStateList.valueOf(Color.WHITE));
        tentar = botao("Tentar de novo", v -> carregar(ultimaUrl));
        tentar.setTextColor(getColor(R.color.marca));
        tentar.setBackgroundResource(R.drawable.botao_claro);
        tentar.setPadding(dp(28), dp(14), dp(28), dp(14));
        espera.addView(marca);
        espera.addView(nome);
        espera.addView(giro, new LinearLayout.LayoutParams(dp(28), dp(28)));
        espera.addView(esperaTexto);
        espera.addView(tentar);
        ((Animatable) marca.getDrawable()).start();
        nome.setAlpha(0);
        nome.setTranslationY(dp(14));
        nome.animate().alpha(1).translationY(0).setStartDelay(520).setDuration(420)
                .setInterpolator(new DecelerateInterpolator(2f));
        raiz.addView(espera, cheio());

        trava = coluna();
        trava.addView(marca());
        trava.addView(texto("AssessorIA bloqueado", 20, R.color.texto));
        trava.addView(botao("Desbloquear", v -> desbloquear()));
        trava.setVisibility(View.GONE);
        raiz.addView(trava, cheio());

        setContentView(raiz);
        mostrarEspera();

        if (Build.VERSION.SDK_INT >= 30) {
            // conteúdo entre as barras do sistema e acima do teclado
            getWindow().setDecorFitsSystemWindows(false);
            raiz.setOnApplyWindowInsetsListener((view, insets) -> {
                android.graphics.Insets i = insets.getInsets(WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(i.left, i.top, i.right, i.bottom);
                return WindowInsets.CONSUMED;
            });
        }
        boolean escuro = (getResources().getConfiguration().uiMode
                & android.content.res.Configuration.UI_MODE_NIGHT_MASK)
                == android.content.res.Configuration.UI_MODE_NIGHT_YES;
        SharedPreferences prefs = Lembretes.preferencias(this);
        barraEscura = prefs.getBoolean("escuro", escuro);
        barraCor = prefs.getInt("cor", getColor(R.color.fundo));
        pintarBarras(true, getColor(R.color.capa));
    }

    private static FrameLayout.LayoutParams cheio() {
        return new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT);
    }

    private int dp(int valor) {
        return Math.round(valor * getResources().getDisplayMetrics().density);
    }

    private LinearLayout coluna() {
        LinearLayout coluna = new LinearLayout(this);
        coluna.setOrientation(LinearLayout.VERTICAL);
        coluna.setGravity(Gravity.CENTER);
        coluna.setPadding(dp(32), dp(32), dp(32), dp(32));
        coluna.setBackgroundColor(getColor(R.color.fundo));
        coluna.setClickable(true);   // não deixa o toque passar para a página atrás
        return coluna;
    }

    private ImageView marca() {
        ImageView imagem = new ImageView(this);
        imagem.setImageResource(R.drawable.ic_marca);
        return imagem;
    }

    private TextView texto(String conteudo, int tamanho, int cor) {
        TextView texto = new TextView(this);
        texto.setText(conteudo);
        texto.setTextSize(tamanho);
        texto.setTextColor(getColor(cor));
        texto.setGravity(Gravity.CENTER);
        texto.setPadding(0, dp(16), 0, dp(8));
        return texto;
    }

    private Button botao(String rotulo, View.OnClickListener aoClicar) {
        Button botao = new Button(this);
        botao.setText(rotulo);
        botao.setAllCaps(false);
        botao.setOnClickListener(aoClicar);
        botao.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        return botao;
    }

    private void cobrir() {
        abrindo = true;
        espera.animate().cancel();
        espera.removeCallbacks(avisoDeDemora);
        espera.removeCallbacks(mostrarGiro);
        espera.removeCallbacks(sairDaAbertura);
        espera.setAlpha(1);
        espera.setScaleX(1);
        espera.setScaleY(1);
        espera.setVisibility(View.VISIBLE);
        pintarBarras(true, getColor(R.color.capa));
    }

    private void mostrarEspera() {
        cobrir();
        abriuEm = SystemClock.elapsedRealtime();
        giro.setVisibility(View.VISIBLE);
        giro.setAlpha(0);
        tentar.setVisibility(View.GONE);
        esperaTexto.setText("");
        espera.postDelayed(mostrarGiro, 1500);
        espera.postDelayed(avisoDeDemora, 4000);
    }

    private void mostrarFalha(String mensagem) {
        falhou = true;
        cobrir();
        esperaTexto.setAlpha(1);
        giro.setVisibility(View.GONE);
        tentar.setVisibility(View.VISIBLE);
        esperaTexto.setText(mensagem);
    }

    /** A página já desenhou: a capa cresce um pouco e some, revelando a tela. */
    private void sairDaAbertura() {
        if (falhou || !abrindo) return;
        long falta = ABERTURA - (SystemClock.elapsedRealtime() - abriuEm);
        espera.removeCallbacks(sairDaAbertura);
        if (falta > 0) {
            espera.postDelayed(sairDaAbertura, falta);
            return;
        }
        abrindo = false;
        espera.removeCallbacks(avisoDeDemora);
        espera.removeCallbacks(mostrarGiro);
        // as barras do sistema mudam de cor junto com a capa, sem piscar
        ValueAnimator cores = ValueAnimator.ofArgb(getColor(R.color.capa), barraCor);
        cores.setDuration(300);
        cores.addUpdateListener(a -> {
            if (!abrindo) pintarBarras(a.getAnimatedFraction() < 0.5f || barraEscura, (int) a.getAnimatedValue());
        });
        cores.start();
        espera.animate().alpha(0).scaleX(1.12f).scaleY(1.12f).setDuration(300)
                .setInterpolator(new AccelerateInterpolator())
                .withEndAction(() -> { if (!abrindo) espera.setVisibility(View.GONE); });
    }

    private void carregar(String url) {
        falhou = false;
        mostrarEspera();
        web.loadUrl(url != null ? url : BuildConfig.SERVIDOR + "/index.html");
    }

    @SuppressWarnings("deprecation")
    private void pintarBarras(boolean escuro, int cor) {
        raiz.setBackgroundColor(cor);
        Window janela = getWindow();
        janela.setStatusBarColor(cor);
        janela.setNavigationBarColor(cor);
        if (Build.VERSION.SDK_INT >= 30) {
            int claras = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                    | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
            WindowInsetsController controle = janela.getInsetsController();
            if (controle != null) controle.setSystemBarsAppearance(escuro ? 0 : claras, claras);
        } else {
            int claras = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
            janela.getDecorView().setSystemUiVisibility(escuro ? 0 : claras);
        }
    }

    // ---------------------------------------------------------------- páginas

    private boolean doServidor(Uri url) {
        return url != null && servidor.getScheme().equals(url.getScheme())
                && servidor.getAuthority().equals(url.getAuthority());
    }

    private void abrirFora(Uri url) {
        String esquema = url.getScheme();
        if (!"https".equals(esquema) && !"http".equals(esquema) && !"mailto".equals(esquema) && !"tel".equals(esquema)) {
            return;
        }
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, url));
        } catch (ActivityNotFoundException erro) {
            avisar("Nenhum app para abrir esse link.");
        }
    }

    private final class Paginas extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest pedido) {
            if (doServidor(pedido.getUrl())) return false;
            abrirFora(pedido.getUrl());
            return true;
        }

        @Override
        public void onPageStarted(WebView view, String url, android.graphics.Bitmap icone) {
            falhou = false;
            ultimaUrl = url;
        }

        @Override
        public void onPageCommitVisible(WebView view, String url) {
            sairDaAbertura();
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            CookieManager.getInstance().flush();
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest pedido, WebResourceError erro) {
            if (pedido.isForMainFrame()) {
                ultimaUrl = pedido.getUrl().toString();
                mostrarFalha("Sem conexão com o servidor. Confira a internet e tente de novo.");
            }
        }

        @Override
        public void onReceivedHttpError(WebView view, WebResourceRequest pedido, WebResourceResponse resposta) {
            if (pedido.isForMainFrame() && resposta.getStatusCode() >= 500) {
                ultimaUrl = pedido.getUrl().toString();
                mostrarFalha("O servidor está indisponível agora. Tente de novo em instantes.");
            }
        }

        @Override
        public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detalhe) {
            recreate();
            return true;
        }
    }

    private final class Arquivos extends WebChromeClient {
        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> retorno, FileChooserParams parametros) {
            if (escolhaDeArquivo != null) escolhaDeArquivo.onReceiveValue(null);
            escolhaDeArquivo = retorno;
            try {
                startActivityForResult(parametros.createIntent(), PEDIDO_ARQUIVO);
            } catch (ActivityNotFoundException erro) {
                escolhaDeArquivo = null;
                return false;
            }
            return true;
        }
    }

    @Override
    protected void onActivityResult(int pedido, int resultado, Intent dados) {
        super.onActivityResult(pedido, resultado, dados);
        if (pedido != PEDIDO_ARQUIVO || escolhaDeArquivo == null) return;
        escolhaDeArquivo.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(resultado, dados));
        escolhaDeArquivo = null;
    }

    /** O CSV do extrato vai para a pasta Downloads. */
    private void baixar(String url, String agente, String disposicao, String mime) {
        if (!doServidor(Uri.parse(url))) {
            abrirFora(Uri.parse(url));
            return;
        }
        String cookie = CookieManager.getInstance().getCookie(url);
        String nome = URLUtil.guessFileName(url, disposicao, mime);
        String tipo = mime == null ? "text/csv" : mime;
        new Thread(() -> {
            Uri destino = null;
            try {
                HttpURLConnection conexao = (HttpURLConnection) new URL(url).openConnection();
                conexao.setInstanceFollowRedirects(false);
                conexao.setConnectTimeout(30_000);
                conexao.setReadTimeout(90_000);
                if (cookie != null) conexao.setRequestProperty("Cookie", cookie);
                conexao.setRequestProperty("User-Agent", agente);
                if (conexao.getResponseCode() != 200) throw new IOException("HTTP " + conexao.getResponseCode());

                ContentValues valores = new ContentValues();
                valores.put(MediaStore.Downloads.DISPLAY_NAME, nome);
                valores.put(MediaStore.Downloads.MIME_TYPE, tipo);
                valores.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
                destino = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, valores);
                if (destino == null) throw new IOException("sem destino");
                try (InputStream entrada = conexao.getInputStream();
                     OutputStream saida = getContentResolver().openOutputStream(destino)) {
                    byte[] bloco = new byte[65536];
                    for (int n; (n = entrada.read(bloco)) > 0; ) saida.write(bloco, 0, n);
                }
                Uri salvo = destino;
                runOnUiThread(() -> ofereceAbrir(salvo, tipo, nome));
            } catch (IOException | RuntimeException erro) {
                if (destino != null) getContentResolver().delete(destino, null, null);
                runOnUiThread(() -> avisar("Não consegui baixar o arquivo."));
            }
        }).start();
    }

    private void ofereceAbrir(Uri arquivo, String tipo, String nome) {
        if (isFinishing()) return;
        new AlertDialog.Builder(this)
                .setTitle("Salvo em Downloads")
                .setMessage(nome)
                .setPositiveButton("Compartilhar", (d, q) -> startActivity(Intent.createChooser(
                        new Intent(Intent.ACTION_SEND).setType(tipo)
                                .putExtra(Intent.EXTRA_STREAM, arquivo)
                                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), null)))
                .setNegativeButton("Fechar", null)
                .show();
    }

    private void avisar(String mensagem) {
        Toast.makeText(this, mensagem, Toast.LENGTH_LONG).show();
    }

    // ---------------------------------------------------------------- voltar

    @SuppressWarnings("deprecation")
    @Override
    public void onBackPressed() {
        if (trava.getVisibility() == View.VISIBLE || espera.getVisibility() == View.VISIBLE) {
            moveTaskToBack(true);
            return;
        }
        web.evaluateJavascript("window.appVoltar ? window.appVoltar() : 'voltar'", resposta -> {
            if ("\"feito\"".equals(resposta)) return;
            if ("\"voltar\"".equals(resposta) && web.canGoBack()) web.goBack();
            else moveTaskToBack(true);
        });
    }

    // ---------------------------------------------------------------- bloqueio

    @Override
    protected void onStart() {
        super.onStart();
        if (!Lembretes.preferencias(this).getBoolean("bloqueio", false)) return;
        if (desbloqueado && SystemClock.elapsedRealtime() - saiuEm < FOLGA_DO_BLOQUEIO) return;
        desbloqueado = false;
        trava.setVisibility(View.VISIBLE);
        web.setVisibility(View.INVISIBLE);
        desbloquear();
    }

    @Override
    protected void onStop() {
        super.onStop();
        // só conta a saída de quem estava dentro: não renova a folga de quem está travado
        if (trava.getVisibility() != View.VISIBLE) saiuEm = SystemClock.elapsedRealtime();
        CookieManager.getInstance().flush();
    }

    private void desbloquear() {
        KeyguardManager guarda = getSystemService(KeyguardManager.class);
        // sem tela de bloqueio no celular não há o que pedir
        if (!guarda.isDeviceSecure()) {
            liberar();
            return;
        }
        pedirDigital("Desbloquear o AssessorIA", this::liberar, () -> { });
    }

    private void liberar() {
        desbloqueado = true;
        trava.setVisibility(View.GONE);
        web.setVisibility(View.VISIBLE);
    }

    @SuppressWarnings("deprecation")
    private void pedirDigital(String titulo, Runnable aoConfirmar, Runnable aoDesistir) {
        if (pedindoDigital) return;
        pedindoDigital = true;
        BiometricPrompt.Builder pedido = new BiometricPrompt.Builder(this).setTitle(titulo);
        if (Build.VERSION.SDK_INT >= 30) {
            pedido.setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_WEAK
                    | BiometricManager.Authenticators.DEVICE_CREDENTIAL);
        } else {
            pedido.setDeviceCredentialAllowed(true);
        }
        pedido.build().authenticate(new CancellationSignal(), getMainExecutor(),
                new BiometricPrompt.AuthenticationCallback() {
                    @Override
                    public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult resultado) {
                        pedindoDigital = false;
                        aoConfirmar.run();
                    }

                    @Override
                    public void onAuthenticationError(int codigo, CharSequence mensagem) {
                        pedindoDigital = false;
                        aoDesistir.run();
                    }
                });
    }

    // ---------------------------------------------------------------- ponte com a página

    private void paginaRelerAjustes() {
        web.evaluateJavascript("window.dispatchEvent(new Event('app:config'))", null);
    }

    @Override
    public void onRequestPermissionsResult(int pedido, String[] permissoes, int[] resultados) {
        super.onRequestPermissionsResult(pedido, permissoes, resultados);
        if (pedido != PEDIDO_NOTIFICACAO) return;
        if (resultados.length == 0 || resultados[0] != PackageManager.PERMISSION_GRANTED) {
            Lembretes.preferencias(this).edit().putBoolean("lembretes", false).apply();
            avisar("Sem a permissão de notificações não dá para lembrar você.");
        }
        Lembretes.agendar(this);
        paginaRelerAjustes();
    }

    /** window.AssessorNative. Os métodos rodam fora da thread da tela. */
    private final class Ponte {
        @JavascriptInterface
        public String config() throws JSONException {
            SharedPreferences prefs = Lembretes.preferencias(MainActivity.this);
            return new JSONObject()
                    .put("lembretes", prefs.getBoolean("lembretes", false))
                    .put("antecedencia", prefs.getInt("antecedencia", 10))
                    .put("bloqueio", prefs.getBoolean("bloqueio", false))
                    .put("podeBloquear", getSystemService(KeyguardManager.class).isDeviceSecure())
                    .put("versao", BuildConfig.VERSION_NAME)
                    .toString();
        }

        @JavascriptInterface
        public void definirLembretes(boolean ligado, int antecedencia) {
            runOnUiThread(() -> {
                Lembretes.preferencias(MainActivity.this).edit()
                        .putBoolean("lembretes", ligado)
                        .putInt("antecedencia", Math.max(0, antecedencia))
                        .apply();
                if (ligado && Build.VERSION.SDK_INT >= 33
                        && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                    requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, PEDIDO_NOTIFICACAO);
                } else {
                    Lembretes.agendar(MainActivity.this);
                    paginaRelerAjustes();
                }
            });
        }

        @JavascriptInterface
        public void definirBloqueio(boolean ligado) {
            // ligar ou desligar pede a digital: um celular aberto não desarma a trava
            runOnUiThread(() -> pedirDigital(ligado ? "Ativar o bloqueio" : "Desativar o bloqueio", () -> {
                Lembretes.preferencias(MainActivity.this).edit().putBoolean("bloqueio", ligado).apply();
                desbloqueado = true;
                paginaRelerAjustes();
            }, MainActivity.this::paginaRelerAjustes));
        }

        @JavascriptInterface
        public void agendarLembretes(String eventos) {
            Lembretes.guardar(MainActivity.this, eventos);
        }

        /** Tela de login: os lembretes da conta que saiu não podem continuar tocando. */
        @JavascriptInterface
        public void limparConta() {
            Lembretes.guardar(MainActivity.this, "[]");
        }

        @JavascriptInterface
        public String pegarCompartilhado() {
            String item = compartilhado;
            compartilhado = null;
            return item;
        }

        @JavascriptInterface
        public void tema(boolean escuro, int r, int g, int b) {
            int cor = Color.rgb(r, g, b);
            runOnUiThread(() -> {
                Lembretes.preferencias(MainActivity.this).edit()
                        .putBoolean("escuro", escuro).putInt("cor", cor).apply();
                barraEscura = escuro;
                barraCor = cor;
                if (!abrindo) pintarBarras(escuro, cor);
            });
        }

        /** Vibração curta de confirmação (respeita o ajuste de toque do celular). */
        @JavascriptInterface
        public void toque() {
            runOnUiThread(() -> web.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY));
        }
    }
}
