package io.kokoro.mobile

import android.app.Activity
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import android.util.Base64
import android.webkit.JavascriptInterface
import android.webkit.WebView
import okio.ByteString
import okio.ByteString.Companion.toByteString
import org.json.JSONObject
import java.security.SecureRandom
import java.util.zip.InflaterInputStream
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

class NativeBridge(private val activity: Activity, private val webView: WebView, config: String) {
    private val settings = JSONObject(config)
    private val device = settings.getString("device")
    private fun key(i: Int) = SecretKeySpec(
        Base64.decode(settings.getJSONArray("keys").getString(i), Base64.DEFAULT), "AES"
    )
    private val tx = key(0)
    private val rx = key(1)
    private val random = SecureRandom()
    private val worker = Handler(HandlerThread("KoKoRoRelay").apply { start() }.looper)
    private val backup = settings.optJSONObject("fallback")
    private val networks = activity.getSystemService(ConnectivityManager::class.java)
    private var network: Network? = null
    private var generation = 0
    @Volatile internal var route = "连接中"
        private set
    private val ssh = settings.getString("endpoint").startsWith("ssh://")
    private var relay: PhoneLink? = null
    private var paired = false
    @Volatile private var closed = false

    internal enum class Stage(val label: String) {
        CONNECT("连接中"), PAIR("验证设备"), READY("已连接"), REPLY("已响应"),
        ERROR("请求失败"), TIMEOUT("超时"), LOST("已断开")
    }
    @Volatile internal var trace: ((Stage, Long, Int) -> Unit)? = null
    private var attempts = 0

    // An entry with no JavaScript ID is the native handshake. Never retry a write on reconnect.
    private class Call(val id: String?, val packet: ByteString, val home: Boolean) {
        val started = SystemClock.elapsedRealtime()
        var read: JSONObject? = null
    }
    private val calls = mutableMapOf<ByteString, Call>()

    @JavascriptInterface
    fun request(id: String, json: String) {
        worker.post {
            if (closed) return@post
            try {
                require(id.length in 1..128 && json.length <= 100_000)
                val body = JSONObject(json)
                require(body.getString("action") in setOf("list", "state", "send", "goal-pause", "goal-resume"))
                if (calls.size >= 32) return@post reject(id, "请求过多，请稍后重试")
                // Change networks between requests. Never cancel or repeat a pending write.
                if (backup != null && paired && calls.isEmpty() && network != networks.activeNetwork) {
                    dropLink()
                }
                val call = prepare(id, body)
                if (paired) relay?.publish(call.packet)
                else if (relay == null) connect()
            } catch (_: Exception) {
                if (calls.values.any { it.id == id }) disconnect("配对信息无效，请重新配对")
                else reject(id, "手机请求无效")
            }
        }
    }

    private fun connect() {
        checkEndpoint(settings)
        if (backup != null) network = networks.activeNetwork
        val cellular = network?.let { networks.getNetworkCapabilities(it) }
            ?.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) == true
        dial(useBackup = cellular, alternate = backup != null)
    }

    private fun dial(useBackup: Boolean, alternate: Boolean) {
        val current = ++generation
        fun active() = !closed && current == generation
        val direct = ssh && !useBackup
        route = if (direct) "SSH 隧道" else if (useBackup) "跨网中继" else "加密连接"
        trace?.invoke(Stage.CONNECT, 0, attempts++)
        fun fail(reason: String) {
            if (!active()) return
            if (alternate && !paired) {
                // Only the pair handshake has left the phone. Generate a fresh nonce on the next path.
                dropLink()
                calls.entries.removeAll { it.value.id == null }
                dial(!useBackup, false)
            } else if (!retryRead(calls.values.singleOrNull())) {
                disconnect(if (!paired && backup != null) "直连和中继暂不可用，正在重试" else reason)
            }
        }
        val ready = {
            if (active()) {
                handshake()
                // MQTT QoS 0 can lose the first pair request while the desktop resubscribes.
                if (useBackup) worker.postDelayed({
                    if (active() && !paired && calls.entries.removeAll { it.value.id == null }) handshake()
                }, 2500)
            }
            Unit
        }
        val message = { packet: ByteString -> if (active()) receive(packet) }
        try {
            relay = if (direct) SshTunnel(worker, settings, ready, message, ::fail)
                    else Relay(worker, if (useBackup) requireNotNull(backup) else settings, ready, message, ::fail)
        } catch (_: Exception) {
            return fail("无法建立连接")
        }
        if (backup != null) {
            val timeout = if (direct) 2800L else 9000L
            worker.postDelayed({ if (active() && !paired) fail("连接暂不可用，正在重试") }, timeout)
        }
    }

    private fun dropLink() {
        generation++
        relay?.close()
        relay = null
        paired = false
        route = "等待重连"
    }

    private fun handshake() {
        if (paired || calls.values.any { it.id == null }) return
        trace?.invoke(Stage.PAIR, 0, attempts - 1)
        val body = JSONObject().put("action", "pair").put("name", Build.MODEL)
        body.put("home", calls.values.any { it.home })
        relay?.publish(prepare(null, body).packet)
    }

    private fun prepare(id: String?, body: JSONObject, retry: Boolean = false): Call {
        body.put("sent", System.currentTimeMillis() / 1000).put("device", device)
        val nonce = ByteArray(12).apply { random.nextBytes(this) }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, tx, GCMParameterSpec(128, nonce))
        val payload = nonce + cipher.doFinal(body.toString().toByteArray())
        val call = Call(id, payload.toByteString(), body.getString("action") == "list")
        val token = nonce.toByteString()
        calls[token] = call
        if (paired && id != null && body.getString("action") == "state" &&
            settings.getString("endpoint").endsWith("/link")) {
            call.read = body
            worker.postDelayed({ retryRead(call) }, 5_000)
        }
        worker.postDelayed({
            if (calls.containsKey(token)) {
                disconnect(if (paired) "电脑未响应，请检查连接" else "配对超时，请检查电脑或重新扫码", Stage.TIMEOUT)
            }
        }, if (retry) 15_000 else if (paired) 20_000 else 45_000)
        return call
    }

    // One fresh handshake and read. A write or another pending call must never be disturbed.
    private fun retryRead(call: Call?): Boolean {
        val id = call?.id ?: return false
        val body = call.read ?: return false
        if (closed || !paired || calls.values.singleOrNull() !== call) return false
        calls.clear()
        dropLink()
        try {
            prepare(id, body, retry = true)
            connect()
        } catch (_: Exception) {
            calls.clear()
            reject(id, "重连失败，请检查连接")
        }
        return true
    }

    private fun receive(packet: ByteString) {
        if (packet.size < 28) return
        val token = packet.substring(0, 12)
        val call = calls[token] ?: return
        val compressed = try {
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, rx, GCMParameterSpec(128, token.toByteArray()))
            cipher.doFinal(packet.substring(12).toByteArray())
        } catch (_: java.security.GeneralSecurityException) {
            return // A public relay can forward unrelated data. Keep waiting for our reply.
        }
        val result = InflaterInputStream(compressed.inputStream()).bufferedReader().use { JSONObject(it.readText()) }
        calls.remove(token)
        trace?.invoke(when {
            result.has("error") -> Stage.ERROR
            call.id == null -> Stage.READY
            else -> Stage.REPLY
        }, SystemClock.elapsedRealtime() - call.started, attempts - 1)
        if (call.id != null) return respond(call.id, result)
        if (!result.optBoolean("ok")) return disconnect(result.optString("error", "设备未授权，请重新配对"))
        paired = true
        val home = result.optJSONObject("home")
        for ((token, waiting) in calls.toMap()) {
            if (waiting.home && home != null && waiting.id != null) {
                calls.remove(token)
                respond(waiting.id, home)
            } else relay?.publish(waiting.packet)
        }
    }

    private fun disconnect(reason: String, stage: Stage = Stage.LOST) {
        trace?.invoke(stage, 0, (attempts - 1).coerceAtLeast(0))
        dropLink()
        calls.values.forEach { it.id?.let { id -> reject(id, reason) } }
        calls.clear()
        // The next foreground poll opens a fresh connection and authenticates again.
    }

    private fun reject(id: String, reason: String) = respond(id, JSONObject().put("error", reason))

    private fun respond(id: String, result: JSONObject) {
        val script = "window.mobileResult(${JSONObject.quote(id)},JSON.parse(${JSONObject.quote(result.toString())}))"
        activity.runOnUiThread {
            if (!closed) webView.evaluateJavascript(script, null)
        }
    }

    fun close() {
        closed = true
        trace = null
        worker.post {
            dropLink()
            calls.clear()
            worker.looper.quit()
        }
    }
}
