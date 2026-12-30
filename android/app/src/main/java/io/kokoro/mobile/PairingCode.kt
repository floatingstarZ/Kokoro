package io.kokoro.mobile

internal val irohEndpoint = Regex("iroh://([0-9a-f]{64})/link")
internal val irohRelay = Regex("""https://[a-z0-9.-]+\.relay\.n0\.iroh\.link\.?/""")

// The desktop emits a single canonical, compact JSON form. Reject ambiguous keys,
// escaping and trailing data. Don't generate a toString() containing credentials.
internal class PairingCode private constructor(
    val endpoint: String,
    val hint: String,
    val user: String,
    val password: String,
) {
    companion object {
        private val format = Regex(
            """\{"v":"kokoro-pair-1","endpoint":"([^"]+)","hint":"([^"]+)","user":"([a-f0-9]{10})","password":"([A-Za-z0-9_-]{24})"\}"""
        )

        fun parse(text: String): PairingCode? {
            if (text.length > 512) return null
            val (endpoint, hint, user, password) = format.matchEntire(text)?.destructured ?: return null
            if (!irohEndpoint.matches(endpoint) || !irohRelay.matches(hint)) return null
            return PairingCode(endpoint, hint, user, password)
        }
    }
}
