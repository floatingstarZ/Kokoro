package io.kokoro.mobile

import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.RGBLuminanceSource
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import com.google.zxing.qrcode.QRCodeWriter
import org.junit.Assert.*
import org.junit.Test

class PairingCodeTest {
    private val id = "ab".repeat(32)
    private val endpoint = "iroh://$id/link"
    private val hint = "https://use1-1.relay.n0.iroh.link./"
    private val user = "ab01234567"
    private val password = "aZ-1_2".repeat(4)
    private val code = """{"v":"kokoro-pair-1","endpoint":"$endpoint","hint":"$hint","user":"$user","password":"$password"}"""

    @Test fun decodeOffline() {
        val size = 512
        val qr = QRCodeWriter().encode(code, BarcodeFormat.QR_CODE, size, size)
        val pixels = IntArray(size * size) { if (qr[it % size, it / size]) 0 else 0xffffff }
        val source = RGBLuminanceSource(size, size, pixels)
        val text = QRCodeReader().decode(BinaryBitmap(HybridBinarizer(source))).text
        val pair = requireNotNull(PairingCode.parse(text))
        assertEquals(endpoint, pair.endpoint)
        assertEquals(hint, pair.hint)
        assertEquals(user, pair.user)
        assertEquals(password, pair.password)
        assertFalse(pair.toString().contains(password))
        assertNotNull(PairingCode.parse(code.replace("link./", "link/")))
    }

    @Test fun rejectOtherCodes() {
        val invalid = listOf(
            "", endpoint, code + "\n", code + code, code.replace("pair-1", "pair-2"),
            code.replace("{", """{"user":"$user","""),
            code.replace("}", ""","fallback":{}}"""),
            code.replace(endpoint, "wss://example.org/mqtt"),
            code.replace(id, id.uppercase()), code.replace(id, id.drop(1)),
            code.replace("/link", "/link?query"), code.replace("https:", "http:"),
            code.replace("iroh.link.", "iroh.link.example.org."),
            code.replace(hint, ""), code.replace(user, user.uppercase()),
            code.replace(user, user.drop(1)), code.replace(user, "g".repeat(10)),
            code.replace(password, password.drop(1)), code.replace("_", "+"),
            code.replace("-1_2", "-1=2")
        )
        invalid.forEachIndexed { index, input -> assertNull("case $index", PairingCode.parse(input)) }
    }
}
