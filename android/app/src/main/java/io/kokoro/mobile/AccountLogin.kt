package io.kokoro.mobile

import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import okio.ByteString
import okio.ByteString.Companion.toByteString
import org.json.JSONObject
import java.security.SecureRandom
import java.util.zip.InflaterInputStream
import javax.crypto.Cipher
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.PBEKeySpec
import javax.crypto.spec.SecretKeySpec

/** Both sign-in and ordinary requests use the same authenticated frame format. */
internal class Frames(tx: ByteArray, rx: ByteArray) {
    private val outgoing = SecretKeySpec(tx, "AES")
    private val incoming = SecretKeySpec(rx, "AES")
    private val random = SecureRandom()

    fun seal(body: JSONObject): ByteString {
        val nonce = ByteArray(12).apply { random.nextBytes(this) }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, outgoing, GCMParameterSpec(128, nonce))
        body.put("sent", System.currentTimeMillis() / 1000)
        return (nonce + cipher.doFinal(body.toString().toByteArray())).toByteString()
    }

    fun open(packet: ByteString): JSONObject? {
        if (packet.size < 28) return null
        val compressed = try {
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, incoming, GCMParameterSpec(128, packet.substring(0, 12).toByteArray()))
            cipher.doFinal(packet.substring(12).toByteArray())
        } catch (_: java.security.GeneralSecurityException) {
            return null // Ignore unrelated packets on a public broker.
        }
        return InflaterInputStream(compressed.inputStream()).bufferedReader().use { JSONObject(it.readText()) }
    }
}

internal class AccountLogin(private val result: (JSONObject?, String) -> Unit) {
    private val worker = Handler(HandlerThread("KoKoRoLogin").apply { start() }.looper)
    private val main = Handler(Looper.getMainLooper())
    private var relay: Relay? = null
    @Volatile private var closed = false

    fun start(user: String, password: String, device: String) {
        worker.post {
            try {
                val spec = PBEKeySpec(password.toCharArray(), "kokoro-login-v1/$user".toByteArray(), 600_000, 512)
                val keys = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).encoded
                spec.clearPassword()
                val frames = Frames(keys.copyOfRange(0, 32), keys.copyOfRange(32, 64))
                keys.fill(0)
                val topic = "kokoro/login/" + user.toByteArray().toByteString().sha256().hex()
                val route = JSONObject().put("endpoint", "wss://broker.emqx.io:8084/mqtt").put("channel", topic)
                val body = JSONObject().put("action", "login").put("device", device).put("name", Build.MODEL)
                val pending = mutableSetOf<ByteString>()
                fun send() {
                    val packet = frames.seal(body)
                    pending.add(packet.substring(0, 12))
                    relay?.publish(packet)
                }
                if (closed) return@post
                relay = Relay(worker, route, {
                    send()
                    worker.postDelayed({ if (!closed) send() }, 3500)
                }, { packet ->
                    if (packet.size >= 28 && packet.substring(0, 12) in pending) {
                        frames.open(packet)?.let {
                            finish(it.optJSONObject("config")?.put("device", device), it.optString("error", "登录失败"))
                        }
                    }
                }, { finish(null, it) })
                worker.postDelayed({ finish(null, "请检查用户名、密码和电脑端连接") }, 14_000)
            } catch (_: Exception) {
                finish(null, "登录失败，请检查网络后重试")
            }
        }
    }

    private fun finish(config: JSONObject?, message: String) {
        if (closed) return
        close()
        main.post { result(config, message) }
    }

    fun close() {
        closed = true
        worker.post {
            relay?.close()
            worker.looper.quit()
        }
    }
}
