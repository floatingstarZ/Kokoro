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

    private fun delta(cursor: String, vararg messages: JSONObject) = request("save")
        .put("cursor", cursor).put("messages", JSONArray(messages.toList()))
    private fun row(record: String) = JSONObject().put("record", record)
    private fun cursor() = list().getJSONObject("cursors").getJSONObject("sid-one")

    private fun ciphertexts() = SQLiteDatabase.openOrCreateDatabase(file, null).use { db ->
        db.rawQuery("SELECT hex(body) FROM items WHERE sid<>'' ORDER BY pos", null).use {
            buildList { while (it.moveToNext()) add(it.getString(0)) }
        }
    }

    @Test fun incrementalCursorAndEncryptedPatchesSurviveRestart() {
        open()
        index("sid-one", "sid-two")
        val original = row("a").put("body", "question").put("output", "prefix")
            .put("steps", JSONArray(listOf("step"))).put("activity", "doing")
        cache.request(delta("opaque-first", original).put("complete", true))
        open()
        assertEquals("opaque-first", cursor().getString("cursor"))
        val change = row("a").put("append_output", " suffix").put("omit_body", true).put("state", "done")
        val patch = delta("opaque-second", change, row("b")).put("base_cursor", "opaque-first")
        val result = cache.request(JSONObject(patch.toString()))
        val patched = result.getJSONArray("patched")
        assertEquals(1, patched.length())
        val message = patched.getJSONObject(0)
        assertEquals("question", message.getString("body"))
        assertEquals("prefix suffix", message.getString("output"))
        assertEquals("done", message.getString("state"))
        for (field in listOf("activity", "steps", "omit_body", "append_output")) assertFalse(message.has(field))
        val ciphertext = ciphertexts()
        open()
        cache.request(patch)
        assertEquals(ciphertext, ciphertexts())
        assertEquals("prefix suffix", read().getJSONArray("messages").getJSONObject(0).getString("output"))
        val keep = row("a").put("omit_body", true).put("append_output", "").put("state", "ready")
        cache.request(delta("opaque-third", keep))
        assertEquals("prefix suffix", read().getJSONArray("messages").getJSONObject(0).getString("output"))
        assertFalse(cache.request(delta("opaque-fourth", row("c"))).has("patched"))
        assertEquals("abc", records(read()))
        val cursors = cache.request(request("cursors").put("sids", JSONArray(listOf("sid-one", "unknown"))))
            .getJSONObject("cursors")
        assertEquals(1, cursors.length())
        assertTrue(cursor().getBoolean("complete"))
        assertTrue(cursor().isNull("resume"))
        assertEquals("opaque-fourth", cursors.getJSONObject("sid-one").getString("cursor"))
        assertFalse(file.readBytes().toString(Charsets.UTF_8).contains("opaque-"))
    }

    @Test fun invalidDeltaRollsBackAndResetIsScoped() {
        open()
        index("sid-one", "sid-two")
        cache.request(delta("first", row("a"), row("b")).put("complete", true))
        cache.request(delta("other", row("z")).put("sid", "sid-two").put("complete", true))
        val unchanged = ciphertexts()
        for (invalid in listOf(
            delta("second", row("c")).put("base_cursor", "stale"),
            delta("second", row("b"), row("a").put("output", "bad order")),
            delta("second", row("c"), row("d").put("append_output", "unknown")),
            delta("second", row("a").put("omit_body", true)).put("reset", true),
            delta("x".repeat(4097), row("c"))
        )) {
            assertTrue(runCatching { cache.request(invalid) }.isFailure)
            assertEquals("first", cursor().getString("cursor"))
            assertEquals(unchanged, ciphertexts())
        }
        cache.request(delta("new", row("f")).put("reset", true))
        assertEquals("f", records(read()))
        assertFalse(cursor().getBoolean("complete"))
        assertEquals("f", cursor().getString("resume"))
        assertEquals("z", records(read(sid = "sid-two")))
        index("sid-two")
        index("sid-one", "sid-two")
        assertEquals("", cursor().getString("cursor"))
        assertTrue(cursor().isNull("resume"))
    }

    @Test fun migrationAndHistoricalGapsKeepCiphertextAndCursors() {
        open()
        index("sid-one")
        save("ab", complete = true)
        val initial = ciphertexts()
        cache.close()
        SQLiteDatabase.openOrCreateDatabase(file, null).use { db ->
            db.execSQL("ALTER TABLE items RENAME TO original")
            db.execSQL("CREATE TABLE items (sid TEXT,id TEXT,pos INTEGER,gap INTEGER,body BLOB,PRIMARY KEY(sid,id))")
            db.execSQL("INSERT INTO items SELECT sid,id,pos,gap,body FROM original WHERE id<>'cursors'")
            db.execSQL("DROP TABLE original")
            db.execSQL("CREATE INDEX timeline ON items(sid,pos)")
            db.execSQL("CREATE INDEX gaps ON items(sid,gap,pos)")
            db.version = 1
        }
        open()
        assertTrue(cursor().getBoolean("complete"))
        assertEquals("", cursor().getString("cursor"))
        save("ab", complete = true)
        assertEquals(initial, ciphertexts())
        cache.request(delta("one", row("b").put("body", "secret")))
        cache.request(delta("two", row("f"), row("g")).put("full_page", true))
        cache.request(delta("three", row("h")))
        assertEquals("abfgh", records(read()))
        assertEquals("f", cursor().getString("resume"))
        assertFalse(cursor().getBoolean("complete"))
        save("bcde", before = "f")
        open()
        assertTrue(cursor().getBoolean("complete"))
        assertEquals("three", cursor().getString("cursor"))
        assertEquals("abcdefgh", records(read()))
        assertEquals(initial, ciphertexts().take(2))
    }
}
