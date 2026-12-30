package io.kokoro.mobile

import android.os.Handler
import computer.iroh.Endpoint
import computer.iroh.EndpointAddr
import computer.iroh.EndpointId
import computer.iroh.EndpointOptions
import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel
import okio.ByteString
import okio.ByteString.Companion.toByteString

/** The desktop public key is pinned at pairing. The relay is only a discovery hint. */
internal class IrohLink(
    private val worker: Handler,
    endpoint: String,
    hint: String,
    login: Boolean,
    ready: () -> Unit,
    receive: (ByteString) -> Unit,
    private val failed: (String) -> Unit,
    route: (String) -> Unit = {},
) : PhoneLink {
    private val outgoing = Channel<ByteString>(32)
    @Volatile private var closed = false
    private val job = CoroutineScope(Dispatchers.IO).launch {
        try {
            val id = requireNotNull(irohEndpoint.matchEntire(endpoint)).groupValues[1]
            require(irohRelay.matches(hint))
            val addr = EndpointAddr(EndpointId.fromString(id), hint, emptyList())
            val protocol = if (login) "kokoro/phone/login/1" else "kokoro/phone/link/1"
            val ep = Endpoint.bind(EndpointOptions())
            try {
                val conn = withTimeout(20_000) { ep.connect(addr, protocol.toByteArray()) }
                try {
                    worker.post { if (!closed) ready() }
                    for (packet in outgoing) {
                        val reply = withTimeout(18_000) {
                            val stream = conn.openBi()
                            val sender = stream.send()
                            sender.writeAll(packet.toByteArray())
                            sender.finish()
                            stream.recv().readToEnd(4_194_304u).toByteString()
                        }
                        val path = conn.paths().firstOrNull { it.isSelected }
                        val label = when {
                            path?.isIp == true -> "iroh 直连"
                            path?.isRelay == true -> "iroh 中继"
                            else -> "iroh 已连接"
                        }
                        worker.post {
                            if (!closed) {
                                route(label)
                                receive(reply)
                            }
                        }
                    }
                } finally {
                    conn.close(0L, byteArrayOf())
                }
            } finally {
                withContext(NonCancellable) { ep.shutdown() }
            }
        } catch (_: Exception) {
            worker.post { if (!closed) failed("iroh 连接失败，请检查电脑和网络后重试") }
        }
    }

    override fun publish(payload: ByteString) {
        if (!closed && !outgoing.trySend(payload).isSuccess) failed("iroh 请求队列已满")
    }

    override fun close() {
        closed = true
        outgoing.close()
        job.cancel()
    }
}
