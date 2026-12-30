package io.kokoro.mobile

import android.os.Handler
import com.jcraft.jsch.ChannelDirectTCPIP
import com.jcraft.jsch.JSch
import com.jcraft.jsch.JSchException
import okio.ByteString
import okio.ByteString.Companion.toByteString
import org.json.JSONObject
import java.io.DataInputStream
import java.io.DataOutputStream
import java.util.concurrent.Executors
import kotlin.concurrent.thread

internal interface PhoneLink {
    fun publish(payload: ByteString)
    fun close()
}

private val sshEndpoint = Regex("""ssh://([a-zA-Z0-9.-]{1,253}|\[[0-9a-fA-F:]{2,45}]):([0-9]{1,5})/link""")

internal fun checkEndpoint(config: JSONObject) {
    val endpoint = config.getString("endpoint")
    if (config.has("fallback")) {
        require(endpoint.startsWith("ssh://"))
        val backup = config.getJSONObject("fallback")
        require(backup.keys().asSequence().all { it in setOf("endpoint", "channel", "user", "password") })
        require(backup.getString("endpoint").endsWith("/mqtt"))
        require(backup.getString("channel").matches(Regex("kokoro/[0-9a-f]{48}")))
        require(backup.getString("channel") != config.getString("channel"))
        checkEndpoint(backup)
    }
    if (irohEndpoint.matches(endpoint)) {
        require(irohRelay.matches(config.getString("irohRelay")))
        require(!config.has("user") && !config.has("password") && !config.has("hostKey"))
    } else if (endpoint.startsWith("ssh://")) {
        val match = requireNotNull(sshEndpoint.matchEntire(endpoint))
        require(match.groupValues[2].toInt() in 1..65535)
        require(!config.has("user") && !config.has("password"))
        require(config.getString("hostKey").matches(Regex("[A-Za-z0-9+/]{139}=")))
    } else {
        require(!config.has("hostKey") && endpoint.matches(phoneEndpoint))
        require(java.net.URI(endpoint).port.let { it == -1 || it in 1..65535 })
    }
}

/** A single direct-tcpip channel. No phone listener, shell, or OS login. */
internal class SshTunnel(
    private val worker: Handler,
    config: JSONObject,
    private val ready: () -> Unit,
    private val receive: (ByteString) -> Unit,
    private val failed: (String) -> Unit,
) : PhoneLink {
    private val writer = Executors.newSingleThreadExecutor()
    @Volatile private var closed = false
    private lateinit var output: DataOutputStream
    private val session = JSch().run {
        val address = sshEndpoint.matchEntire(config.getString("endpoint"))!!.groupValues
        val pin = config.getString("hostKey")
        setKnownHosts("kokoro ecdsa-sha2-nistp256 $pin\n".byteInputStream())
        getSession("kokoro", address[1].removeSurrounding("[", "]"), address[2].toInt()).apply {
            setHostKeyAlias("kokoro")
            setConfig("StrictHostKeyChecking", "yes")
            setConfig("server_host_key", "ecdsa-sha2-nistp256")
            setConfig("PreferredAuthentications", "password")
            setPassword(config.getString("channel"))
            setServerAliveInterval(20_000)
            setServerAliveCountMax(2)
        }
    }

    init {
        thread(name = "KoKoRoSSH") {
            try {
                session.connect(10_000)
                if (closed) return@thread
                val channel = session.openChannel("direct-tcpip") as ChannelDirectTCPIP
                channel.setHost("127.0.0.1")
                channel.setPort(18781)
                val input = DataInputStream(channel.inputStream)
                output = DataOutputStream(channel.outputStream)
                channel.connect(5_000)
                worker.post { if (!closed) ready() }
                while (!closed) {
                    val size = input.readInt()
                    require(size in 28..4 * 1024 * 1024)
                    val packet = ByteArray(size).also(input::readFully).toByteString()
                    worker.post { if (!closed) receive(packet) }
                }
            } catch (e: Exception) {
                val reason = when {
                    e is JSchException && e.message.orEmpty().contains("hostkey", ignoreCase = true) ->
                        "SSH 主机密钥不符，已拒绝连接。请核对电脑"
                    e is JSchException && e.message.orEmpty().contains("Auth fail") ->
                        "SSH 授权已失效，请重新登录"
                    else -> "SSH 隧道已断开，请检查电脑地址和网络"
                }
                worker.post { if (!closed) failed(reason) }
            } finally {
                session.disconnect()
            }
        }
    }

    override fun publish(payload: ByteString) {
        writer.execute {
            try {
                output.writeInt(payload.size)
                output.write(payload.toByteArray())
                output.flush()
            } catch (_: Exception) {
                worker.post { if (!closed) failed("SSH 发送失败，请检查连接") }
            }
        }
    }

    override fun close() {
        closed = true
        writer.shutdownNow()
        thread(name = "KoKoRoSSHClose") { session.disconnect() }
    }
}
