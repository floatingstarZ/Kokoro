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
import org.json.JSONObject

class NativeBridge(private val activity: Activity, private val webView: WebView, config: String) {
    private val settings = JSONObject(config)
    private val device = settings.getString("device")
    private fun key(i: Int) = Base64.decode(settings.getJSONArray("keys").getString(i), Base64.DEFAULT)
    private val frames = Frames(key(0), key(1))
    private val worker = Handler(HandlerThread("KoKoRoRelay").apply { start() }.looper)
    private val backup = settings.optJSONObject("fallback")
    private val networks = activity.getSystemService(ConnectivityManager::class.java)
    private var network: Network? = null
    private var generation = 0
    @Volatile internal var route = "连接中"
        private set
    private val iroh = settings.getString("endpoint").startsWith("iroh://")
    private val ssh = settings.getString("endpoint").startsWith("ssh://")
    private var relay: PhoneLink? = null
    private var paired = false
    @Volatile private var closed = false
    private val cache = MessageCache(activity, settings)
    private val cacheWorker = Handler(HandlerThread("KoKoRoMessages").apply { start() }.looper)
    @Volatile private var accessGeneration = 0

    init {
        cacheWorker.post { runCatching { cache.attach() } }
    }

    @JavascriptInterface
    fun supportsCache(): Boolean = true

    @JavascriptInterface
    fun supportsDelta(): Boolean = true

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
                require(id.length in 1..128 && json.length <= 12 * 1024 * 1024)
                // Large local pages are parsed off the relay thread. Never forward one.
                if (json.length > 100_000) return@post local(id, null, json)
                val body = JSONObject(json)
                val action = body.getString("action")
                if (action.startsWith("cache-")) return@post local(id, body, json)
                require(action in setOf("list", "state", "history", "sync", "send", "goal-pause", "goal-resume"))
                if (calls.size >= 32) return@post reject(id, "请求过多，请稍后重试")
                // Change networks between requests. Never cancel or repeat a pending write.
                if (backup != null && paired && calls.isEmpty() && network != networks.activeNetwork) {
                    dropLink()
                }
                val call = prepare(id, body)
                if (paired) relay?.publish(call.packet)
                else if (relay == null) connect()
            } catch (_: Exception) {
                if (calls.values.any { it.id == id }) disconnect("登录信息无效，请重新登录")
                else reject(id, "手机请求无效")
            }
        }
    }

    private fun local(id: String, parsed: JSONObject?, json: String) {
        val connected = paired
        val access = accessGeneration
        cacheWorker.post {
            if (closed) return@post
            try {
                val body = parsed ?: JSONObject(json)
                val action = body.getString("action")
                require(action.startsWith("cache-"))
                if (!connected && action in setOf("cache-index", "cache-save")) {
                    return@post reject(id, "尚未连接电脑")
                }
                if (access != accessGeneration) return@post reject(id, "设备授权已变更")
                respond(id, cache.request(body), access)
            } catch (_: Exception) {
                reject(id, "无法读写本机消息")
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
            relay = when {
                iroh -> IrohLink(worker, settings.getString("endpoint"), settings.getString("irohRelay"),
                    false, ready, message, ::fail) { if (active()) route = it }
                direct -> SshTunnel(worker, settings, ready, message, ::fail)
                else -> Relay(worker, if (useBackup) requireNotNull(backup) else settings, ready, message, ::fail)
            }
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
        val body = JSONObject().put("action", "pair").put("name", Build.MODEL).put("delta", 1)
        body.put("home", calls.values.any { it.home })
        relay?.publish(prepare(null, body).packet)
    }

    private fun prepare(id: String?, body: JSONObject, retry: Boolean = false): Call {
        val packet = frames.seal(body.put("device", device))
        val call = Call(id, packet, body.getString("action") == "list")
        val token = packet.substring(0, 12)
        calls[token] = call
        val action = body.getString("action")
        val foregroundRead = action == "state" || (action == "sync" && body.optBoolean("foreground"))
        if (paired && id != null && foregroundRead && settings.getString("endpoint").endsWith("/link")) {
            call.read = body
            worker.postDelayed({ retryRead(call) }, 5_000)
        }
        worker.postDelayed({
            if (calls.containsKey(token)) {
                disconnect(if (paired) "电脑未响应，请检查连接" else "连接超时，请检查电脑或重新登录", Stage.TIMEOUT)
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
        val result = frames.open(packet) ?: return
        calls.remove(token)
        trace?.invoke(when {
            result.has("error") -> Stage.ERROR
            call.id == null -> Stage.READY
            else -> Stage.REPLY
        }, SystemClock.elapsedRealtime() - call.started, attempts - 1)
        val denial = result.optJSONObject("home")?.takeIf { it.has("access") } ?: result
        val access = denial.optString("access")
        if (access == "paused" || access == "revoked") {
            accessGeneration++
            runCatching { cache.access(access) }
            dropLink()
            call.id?.let { respond(it, denial) }
            calls.values.forEach { pending -> pending.id?.let { respond(it, denial) } }
            calls.clear()
            return
        }
        if (call.id != null) return respond(call.id, result)
        if (!result.optBoolean("ok")) return disconnect(result.optString("error", "设备未授权，请重新登录"))
        runCatching { cache.access("") }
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

    private fun respond(id: String, result: JSONObject, access: Int? = null) {
        val script = "window.mobileResult(${JSONObject.quote(id)},JSON.parse(${JSONObject.quote(result.toString())}))"
        activity.runOnUiThread {
            if (closed) return@runOnUiThread
            if (access != null && access != accessGeneration) reject(id, "设备授权已变更")
            else webView.evaluateJavascript(script, null)
        }
    }

    fun close() {
        closed = true
        cache.close()
        cacheWorker.looper.quit()
        trace = null
        worker.post {
            dropLink()
            calls.clear()
            worker.looper.quit()
        }
    }
}
