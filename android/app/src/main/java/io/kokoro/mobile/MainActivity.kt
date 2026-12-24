package io.kokoro.mobile

import android.app.AlertDialog
import android.app.KeyguardManager
import android.content.pm.ApplicationInfo
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.hardware.biometrics.BiometricManager.Authenticators
import android.hardware.biometrics.BiometricPrompt
import android.os.Build
import android.os.Bundle
import android.os.CancellationSignal
import android.os.SystemClock
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.webkit.*
import android.widget.*
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.core.graphics.toColorInt
import androidx.core.net.toUri
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.WebViewAssetLoader
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import org.json.JSONObject
import java.io.File
import java.security.KeyStore
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

private const val ORIGIN = "https://appassets.androidplatform.net"
private const val HOME = "$ORIGIN/assets/index.html"
private const val ALIAS = "kokoro.pair"
private const val RECONNECT_MINUTES = 30
private const val RECONNECT_MS = RECONNECT_MINUTES * 60_000L
private val backgroundColor = "#15161b".toColorInt()

class MainActivity : ComponentActivity() {
    private lateinit var frame: FrameLayout
    private val record by lazy { File(noBackupFilesDir, "pair.bin") }
    private val secure get() = getSystemService(KeyguardManager::class.java).isDeviceSecure
    private val debug get() = applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0
    private val diagnostics by lazy { if (debug) connectionDebug() else null }
    private val store by lazy { KeyStore.getInstance("AndroidKeyStore").apply { load(null) } }
    private var bridge: NativeBridge? = null
    private var web: WebView? = null
    private var signal: CancellationSignal? = null
    private var unlockOnResume = true
    private var authenticated = false
    private var temporary: String? = null
    private var expiresAt = 0L
    private val expire = Runnable {
        temporary = null
        landing("本次连接已过期，请重新配对")
    }
    private val scan = registerForActivityResult(ScanContract()) { result ->
        result.contents?.let { pair(it) }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!debug) window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        if (Build.VERSION.SDK_INT >= 33) setRecentsScreenshotEnabled(false)
        val bars = SystemBarStyle.dark(Color.TRANSPARENT)
        enableEdgeToEdge(bars, bars)
        frame = FrameLayout(this).apply { setBackgroundColor(backgroundColor) }
        ViewCompat.setOnApplyWindowInsetsListener(frame) { v, insets ->
            val edges = insets.getInsets(WindowInsetsCompat.Type.systemBars() or
                WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
            v.setPadding(edges.left, edges.top, edges.right, edges.bottom)
            WindowInsetsCompat.CONSUMED
        }
        setContentView(frame)
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (web == null) finish()
                else AlertDialog.Builder(this@MainActivity)
                    .setTitle(bridge?.route?.let { "设备管理 · $it" } ?: "设备管理")
                    .setMessage("退出到后台会关闭当前连接。未发送的草稿不会保留。")
                    .apply { diagnostics?.let { setView(it.toggle()) } }
                    .setNegativeButton("返回对话", null)
                    .setNeutralButton("忘记配对") { _, _ -> forget() }
                    .setPositiveButton("断开") { _, _ -> closeSession() }
                    .show()
            }
        })
        landing()
        // Only the debuggable APK accepts an offline import via adb run-as.
        val input = File(filesDir, "pair.json")
        if (debug && input.exists()) {
            val raw = runCatching {
                require(input.length() in 1L..4096L)
                input.readText()
            }.getOrNull()
            if (input.delete() && raw != null) pair(raw) else landing("USB 配对文件读取失败")
        }
    }

    private fun landing(message: String = "") {
        val saved = record.exists()
        val page = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(dp(26), dp(22), dp(26), dp(22))
        }
        fun text(value: String, size: Float, color: String) {
            page.addView(TextView(this).apply {
                text = value
                textSize = size
                setTextColor(color.toColorInt())
                gravity = Gravity.CENTER
                setPadding(0, dp(10), 0, dp(8))
            })
        }
        fun button(label: String, primary: Boolean, action: () -> Unit) {
            val button = Button(this).apply {
                text = label
                textSize = 16f
                setTextColor(if (primary) Color.WHITE else "#b4a5ff".toColorInt())
                background = GradientDrawable().apply {
                    cornerRadius = dp(15).toFloat()
                    setColor(if (primary) "#6856db".toColorInt() else Color.TRANSPARENT)
                }
                setOnClickListener { action() }
            }
            page.addView(button, LinearLayout.LayoutParams(dp(232), dp(52)).apply {
                topMargin = dp(if (primary) 24 else 4)
            })
        }
        page.addView(ImageView(this).apply { setImageResource(R.drawable.heart) }, dp(78), dp(78))
        text("KoKoRo", 30f, "#f1efff")
        text(when {
            saved && debug && !secure -> "继续电脑上的对话"
            saved -> "验证身份，继续电脑上的对话"
            temporary != null -> "连接已暂停，点按继续电脑上的对话"
            else -> "在电脑的「设备管理」中点击配对\n扫描配对码，自动识别 SSH 或中继"
        }, 15f, "#b5b8ca")
        if (!secure) {
            val warning = if (debug && temporary == null)
                "测试版会记住 SSH 配对\n未设锁屏，拿到手机的人也能打开"
            else "未设锁屏，后台保留配对 $RECONNECT_MINUTES 分钟\n退出应用或进程被回收后需重新配对"
            text(warning, 14f, "#ffca8a")
        }
        if (message.isNotEmpty()) text(message, 14f, "#ff9eba")
        if (saved || temporary != null) {
            if (saved) button(if (debug && !secure) "继续连接" else "解锁 KoKoRo", true) { authenticate() }
            else button("继续本次连接", true) {
                if (expired()) expire.run() else temporary?.let { open(it) }
            }
            button("忘记本机配对", false) { forget() }
        } else button("扫码连接", true) {
            scan.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                .setPrompt("扫描电脑上的 KoKoRo 配对码").setBeepEnabled(false))
        }
        diagnostics?.toggle()?.apply {
            setTextColor(0xffb5b8ca.toInt())
            buttonTintList = ColorStateList.valueOf(0xffb4a5ff.toInt())
            page.addView(this, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, dp(48)))
        }
        frame.removeAllViews()
        frame.addView(ScrollView(this).apply { isFillViewport = true; addView(page) })
    }

    private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()

    private fun pair(raw: String) {
        unlockOnResume = false
        try {
            require(raw.length in 1..4096)
            val data = JSONObject(raw)
            require(data.keys().asSequence().all { it in setOf("endpoint", "channel", "keys", "user", "password", "hostKey", "fallback") })
            checkEndpoint(data)
            require(data.getString("channel").matches(Regex("kokoro/[0-9a-f]{48}")))
            val keys = data.getJSONArray("keys")
            require(keys.length() == 2 && keys.getString(0) != keys.getString(1))
            repeat(2) {
                val key = keys.getString(it)
                require(key.matches(Regex("[A-Za-z0-9+/]{43}=")) && Base64.decode(key, Base64.NO_WRAP).size == 32)
            }
            for (field in listOf("user", "password")) {
                if (data.has(field)) require(data.get(field) is String && data.getString(field).length <= 512)
            }
            // Local marker inside the encrypted record. A QR cannot opt a locked device out of authentication.
            val remember = debug && !secure && data.getString("endpoint").startsWith("ssh://")
            if (remember) data.put("debugUnlockedSsh", true)
            val config = data.put("device", UUID.randomUUID().toString()).toString()
            if (secure || remember) save(config) else {
                check(!record.exists() || record.delete())
                temporary = config
            }
            open(config)
        } catch (_: Exception) {
            landing("配对失败，请检查电脑端的配对码")
        }
    }

    private fun save(config: String) {
        val spec = KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
        if (Build.VERSION.SDK_INT >= 35 && secure) spec.setUnlockedDeviceRequired(true)
        val generator = KeyGenerator.getInstance("AES", "AndroidKeyStore")
        generator.init(spec.build())
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, generator.generateKey())
        record.writeBytes(cipher.iv + cipher.doFinal(config.toByteArray()))
    }

    @Suppress("DEPRECATION")
    private fun authenticate() {
        if (signal != null || !record.exists()) return
        if (!secure && debug) return unlock()
        if (!secure) return landing("请先设置系统锁屏密码")
        val cancel = CancellationSignal()
        signal = cancel
        val builder = BiometricPrompt.Builder(this).setTitle("解锁 KoKoRo")
        if (Build.VERSION.SDK_INT >= 30) {
            builder.setAllowedAuthenticators(Authenticators.BIOMETRIC_STRONG or Authenticators.DEVICE_CREDENTIAL)
        } else builder.setDeviceCredentialAllowed(true)
        builder.build().authenticate(cancel, mainExecutor, object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationError(code: Int, error: CharSequence) {
                if (signal !== cancel) return
                signal = null
                landing("未解锁，请重试")
            }
            override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                if (signal !== cancel) return
                signal = null
                authenticated = true
                if (lifecycle.currentState == androidx.lifecycle.Lifecycle.State.RESUMED) unlock()
            }
        })
    }

    private fun unlock() {
        authenticated = false
        try {
            val blob = record.readBytes()
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, store.getKey(ALIAS, null) as SecretKey, GCMParameterSpec(128, blob, 0, 12))
            val config = String(cipher.doFinal(blob, 12, blob.size - 12), Charsets.UTF_8)
            if (!secure) {
                val saved = JSONObject(config)
                check(debug && saved.optBoolean("debugUnlockedSsh") && saved.getString("endpoint").startsWith("ssh://"))
            }
            open(config)
        } catch (_: Exception) {
            landing("无法读取连接信息，请忘记配对后重新扫码")
        }
    }

    private fun forget() {
        AlertDialog.Builder(this).setTitle("忘记本机配对？")
            .setMessage("这会删除手机上的连接信息。请在电脑上解除设备授权。")
            .setNegativeButton("取消", null)
            .setPositiveButton("忘记") { _, _ ->
                closeSession()
                runCatching {
                    store.deleteEntry(ALIAS)
                    check(!record.exists() || record.delete())
                }.onSuccess { landing() }.onFailure { landing("删除失败，请重试") }
            }.show()
    }

    @Suppress("SetJavaScriptEnabled")
    private fun open(config: String) {
        frame.removeCallbacks(expire)
        val loader = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this)).build()
        val files = setOf("index.html", "style.css", "panels.css", "app.js", "panels.js", "native.js")
        WebView.setWebContentsDebuggingEnabled(false)
        val view = WebView(this)
        view.setBackgroundColor(backgroundColor)
        view.settings.apply {
            allowContentAccess = false
            allowFileAccess = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            javaScriptEnabled = true
            cacheMode = WebSettings.LOAD_NO_CACHE
        }
        view.webChromeClient = WebChromeClient()
        view.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
                val url = request.url.toString()
                val file = url.substringAfterLast('/')
                if (request.method == "GET" && file in files &&
                    (url == "$ORIGIN/$file" || url == "$ORIGIN/assets/$file") &&
                    (if (request.isForMainFrame) url == HOME else file != "index.html")) {
                    val response = loader.shouldInterceptRequest("$ORIGIN/assets/$file".toUri())
                    if (response != null) {
                        response.responseHeaders = mapOf("Content-Security-Policy" to
                            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; base-uri 'none'; form-action 'none'")
                        return response
                    }
                }
                return WebResourceResponse("text/plain", "UTF-8", 403, "Forbidden", emptyMap(), null)
            }
        }
        val native = NativeBridge(this, view, config)
        view.addJavascriptInterface(native, "KoKoRo")
        bridge = native
        web = view
        frame.removeAllViews()
        frame.addView(diagnostics?.attach(view, native) ?: view)
        view.loadUrl(HOME)
    }

    // A sleeping device may postpone UI callbacks. Check elapsed time again before use.
    private fun expired() = secure || SystemClock.elapsedRealtime() >= expiresAt

    private fun closeSession(background: Boolean = false) {
        frame.removeCallbacks(expire)
        if (background && temporary != null && !isFinishing) {
            expiresAt = SystemClock.elapsedRealtime() + RECONNECT_MS
            frame.postDelayed(expire, RECONNECT_MS)
        } else temporary = null
        diagnostics?.detach()
        bridge?.close()
        bridge = null
        web?.let {
            (it.parent as? android.view.ViewGroup)?.removeView(it)
            it.removeJavascriptInterface("KoKoRo")
            it.destroy()
        }
        web = null
        landing()
    }

    override fun onPostResume() {
        super.onPostResume()
        if (web == null && temporary != null && expired()) expire.run()
        else if (authenticated) unlock()
        else if (web == null && unlockOnResume && record.exists()) {
            unlockOnResume = false
            authenticate()
        }
    }

    override fun onStop() {
        if (web != null) {
            closeSession(background = true)
            unlockOnResume = true
        }
        super.onStop()
    }

    override fun onDestroy() {
        frame.removeCallbacks(expire)
        temporary = null
        signal?.cancel()
        signal = null
        super.onDestroy()
    }
}
