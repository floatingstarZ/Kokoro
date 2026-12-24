package io.kokoro.mobile

import android.os.Handler
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.Buffer
import okio.ByteString
import org.json.JSONObject
import java.util.UUID
import java.util.concurrent.TimeUnit

internal val phoneEndpoint = Regex("wss://[a-zA-Z0-9.-]{1,253}(:[0-9]{1,5})?/(link|mqtt)")

/** Direct binary frames or MQTT 3.1.1 over WSS. All callbacks run on worker. */
internal class Relay(
    private val worker: Handler,
    config: JSONObject,
    private val ready: () -> Unit,
    private val receive: (ByteString) -> Unit,
    private val failed: (String) -> Unit,
) : WebSocketListener(), PhoneLink {
    private val incoming = Buffer()
    private val channel = config.getString("channel")
    private val user = config.optString("user")
    private val password = config.optString("password")
    private val endpoint = config.getString("endpoint")
    private val direct = endpoint.endsWith("/link")
    private val request = Request.Builder().url(endpoint).apply {
        if (direct) header("Authorization", "Bearer $channel")
        else header("Sec-WebSocket-Protocol", "mqtt")
    }.build()
    private var socket: WebSocket? = (if (direct) directClient else client).newWebSocket(request, this)
    private var pingPending = false

    private companion object {
        val client = OkHttpClient.Builder().followRedirects(false).build()
        val directClient = client.newBuilder().pingInterval(20, TimeUnit.SECONDS).build()
        const val MAX_PACKET = 4 * 1024 * 1024
    }

    private fun Buffer.field(text: String) {
        val bytes = text.toByteArray()
        require(bytes.size <= 65535)
        writeShort(bytes.size).write(bytes)
    }

    private fun send(type: Int, body: Buffer.() -> Unit = {}) {
        val payload = Buffer().apply(body)
        val packet = Buffer().writeByte(type)
        var n = payload.size.toInt()
        do {
            packet.writeByte((n and 127) or if (n > 127) 128 else 0)
            n = n ushr 7
        } while (n != 0)
        packet.writeAll(payload)
        if (socket?.send(packet.readByteString()) == false) failed("中继连接已断开")
    }

    override fun onOpen(webSocket: WebSocket, response: Response) {
        worker.post {
            if (socket == null) return@post
            if (direct) return@post ready()
            send(0x10) {
                field("MQTT")
                writeByte(4)
                writeByte(if (user.isEmpty()) 2 else if (password.isEmpty()) 130 else 194)
                writeShort(45)
                field("kk" + UUID.randomUUID().toString().replace("-", "").take(20))
                if (user.isNotEmpty()) {
                    field(user)
                    if (password.isNotEmpty()) field(password)
                }
            }
        }
    }

    override fun publish(payload: ByteString) {
        if (direct) {
            if (socket?.send(payload) != true) failed("连接已断开")
        } else send(0x30) {
            field("$channel/in")
            write(payload)
        }
    }

    override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
        worker.post {
            if (socket == null) return@post
            try {
                require(bytes.size <= MAX_PACKET)
                if (direct) return@post receive(bytes)
                incoming.write(bytes)
                while (socket != null && readPacket()) continue
            } catch (_: Exception) {
                failed("中继返回异常，请检查连接配置")
            }
        }
    }

    // MQTT packets may span WebSocket messages or arrive in batches.
    private fun readPacket(): Boolean {
        var length = 0
        for (i in 1..4) {
            if (incoming.size <= i) return false
            val digit = incoming[i.toLong()].toInt()
            length = length or ((digit and 127) shl (7 * (i - 1)))
            require(length <= MAX_PACKET)
            if (digit < 0) continue
            if (incoming.size < 1L + i + length) return false
            val type = incoming.readByte().toInt() and 255
            incoming.skip(i.toLong())
            val body = Buffer()
            body.write(incoming, length.toLong())
            when (type) {
                0x20 -> {
                    require(length == 2)
                    if (body.readShort().toInt() != 0) failed("中继拒绝连接，请检查账号")
                    else send(0x82) { writeShort(1); field("$channel/out"); writeByte(0) }
                }
                0x90 -> {
                    if (length != 3 || body.readShort().toInt() != 1 || body.readByte().toInt() != 0)
                        failed("中继拒绝订阅，请检查设备权限")
                    else {
                        worker.postDelayed(heartbeat, 20_000)
                        ready()
                    }
                }
                0x30 -> {
                    val topic = body.readUtf8(body.readShort().toLong() and 65535L)
                    if (topic == "$channel/out") receive(body.readByteString())
                }
                0xd0 -> pingPending = false
            }
            return true
        }
        error("Invalid packet length")
    }

    private val heartbeat = object : Runnable {
        override fun run() {
            if (socket == null) return
            if (pingPending) return failed("中继连接超时")
            pingPending = true
            send(0xc0)
            worker.postDelayed(this, 20_000)
        }
    }

    override fun onClosing(webSocket: WebSocket, code: Int, reason: String) = disconnected()
    override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) = disconnected()

    private fun disconnected() {
        worker.post { if (socket != null) failed("中继连接已断开，请检查网络") }
    }

    override fun close() {
        worker.removeCallbacks(heartbeat)
        socket?.cancel()
        socket = null
    }
}
