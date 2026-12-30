package io.kokoro.mobile

import android.database.sqlite.SQLiteDatabase
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], manifest = Config.NONE)
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class MessageCacheTest {
    @get:Rule val folder = TemporaryFolder()
    private val file by lazy { folder.root.resolve("messages.db") }
    private val keys = object : CacheKeys {
        var active: SecretKey? = null
        override fun load() = active ?: KeyGenerator.getInstance("AES").generateKey().also { active = it }
        override fun delete() { active = null }
    }
    private lateinit var cache: MessageCache
    private fun open(pair: String = "first", device: String = "device") {
        if (::cache.isInitialized) cache.close()
        val settings = JSONObject().put("device", device).put("keys", JSONArray(listOf(pair, "second")))
        cache = MessageCache(file, settings, keys).apply { attach() }
    }
    private fun request(action: String, sid: String = "sid-one", before: String? = null, limit: Int = 30) =
        JSONObject().put("action", "cache-$action").put("sid", sid).put("before", before).put("limit", limit)

    private fun index(vararg ids: String = arrayOf("sid-one")) {
        val agents = ids.map { JSONObject().put("sid", it).put("name", "hidden agent") }
        cache.request(request("index").put("agents", JSONArray(agents)))
    }
    private fun list() = cache.request(request("list"))
    private fun save(rows: String, before: String? = null, complete: Boolean = false, text: String = "secret",
                     sid: String = "sid-one"): JSONObject {
        val messages = rows.map { JSONObject().put("record", it.toString()).put("body", text) }
        return cache.request(request("save", sid, before).put("complete", complete).put("messages", JSONArray(messages)))
    }
    private fun read(before: String? = null, limit: Int = 30, sid: String = "sid-one") =
        cache.request(request("read", sid, before, limit))
    private fun records(page: JSONObject): String = page.getJSONArray("messages").let { a ->
        (0 until a.length()).joinToString("") { a.getJSONObject(it).getString("record") }
    }

    @Test fun reconnectWithMultipleGaps() {
        open()
        index("sid-one")
        assertTrue(save("ab", complete = true).getBoolean("complete"))
        assertEquals("f", save("fg").getString("resume"))
        assertFalse(save("jk").getBoolean("complete"))
        open()
        assertEquals("abfgjk", records(read()))
        assertEquals("j", save("jk").getString("resume"))
        assertEquals("h", save("hi", before = "j").getString("resume"))
        assertEquals("f", save("fg", before = "h").getString("resume"))
        assertEquals("d", save("de", before = "f").getString("resume"))
        val done = save("bc", before = "d")
        assertTrue(done.getBoolean("overlap"))
        assertTrue(done.getBoolean("complete"))
        assertTrue(done.isNull("resume"))
        assertEquals("abcdefghijk", records(read()))
        assertEquals("ijk", records(read(limit = 3)))
        assertTrue(read(limit = 3).getBoolean("has_more"))
        assertEquals("fgh", records(read("i", 3)))
        assertFalse(read("a").getBoolean("has_more"))
        assertEquals(done.getLong("synced_at"), read().getLong("synced_at"))
    }

    @Test fun deduplicateAndInsertWithoutReordering() {
        open()
        index("sid-one")
        save("ac")
        save("abcc", text = "edited")
        assertEquals("abc", records(read()))
        assertEquals("edited", read().getJSONArray("messages").getJSONObject(2).getString("body"))
        assertTrue(save("", before = "a", complete = true).getBoolean("complete"))
        assertTrue(runCatching { save("d", before = "missing") }.isFailure)
        assertEquals("abc", records(read()))
    }

    @Test fun selectionRemovalAndPairIsolation() {
        open()
        index("sid-one", "sid-two")
        save("a")
        save("ab", sid = "sid-two")
        cache.request(request("select", "sid-two"))
        open()
        assertEquals("sid-two", list().getString("sid"))
        assertEquals("a", records(read()))
        assertEquals("ab", records(read(sid = "sid-two")))
        index("sid-one")
        assertTrue(runCatching { read(sid = "sid-two") }.isFailure)
        index("sid-one", "sid-two")
        assertEquals("", records(read(sid = "sid-two")))
        open(pair = "new")
        assertNull(keys.active)
        assertEquals(0, list().getJSONArray("agents").length())
        index("sid-one")
        save("ef")
        open(pair = "new", device = "another")
        assertEquals("", list().getString("sid"))
        open()
        assertEquals("", list().getString("sid"))
    }

    @Test fun accessSurvivesRestart() {
        open()
        index("sid-one")
        save("a")
        cache.access("paused")
        open()
        assertEquals("paused", list().getString("access"))
        assertEquals("paused", read().getString("access"))
        assertEquals("paused", save("b").getString("access"))
        cache.access("")
        assertEquals("a", records(read()))
        cache.access("revoked")
        assertNull(keys.active)
        open()
        assertEquals("revoked", list().getString("access"))
        cache.access("")
        assertEquals(0, list().getJSONArray("agents").length())
        cache.close()
        assertTrue(runCatching { list() }.isFailure)
    }

    @Test fun longEncryptedMessageAndAuthentication() {
        open()
        index("sid-one")
        val text = "私密内容".repeat(190_000)
        save("a", text = text)
        open()
        assertEquals(text, read().getJSONArray("messages").getJSONObject(0).getString("body"))
        val bytes = file.readBytes().toString(Charsets.UTF_8)
        for (plain in listOf("sid-one", "hidden agent", "私密内容", "record")) assertFalse(bytes.contains(plain))
        SQLiteDatabase.openOrCreateDatabase(file, null).use {
            it.execSQL("UPDATE items SET body=zeroblob(32) WHERE sid<>''")
        }
        assertTrue(runCatching { read() }.isFailure)
    }
}
