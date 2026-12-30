package io.kokoro.mobile

import android.app.KeyguardManager
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import okio.ByteString.Companion.encodeUtf8
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

private const val ALIAS = "kokoro.messages"
private const val STEP = 1_000_000L
private const val CHUNK = 512 * 1024

internal interface CacheKeys {
    fun load(): SecretKey
    fun delete()
}

private class DeviceKeys(private val context: Context) : CacheKeys {
    private val store by lazy { KeyStore.getInstance("AndroidKeyStore").apply { load(null) } }

    override fun load(): SecretKey {
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val spec = KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
        if (Build.VERSION.SDK_INT >= 35 && context.getSystemService(KeyguardManager::class.java).isDeviceSecure) {
            spec.setUnlockedDeviceRequired(true)
        }
        return KeyGenerator.getInstance("AES", "AndroidKeyStore").run {
            init(spec.build())
            generateKey()
        }
    }

    override fun delete() = store.deleteEntry(ALIAS)
}

/** Called on the bridge worker. No endpoint dependency: a transport upgrade preserves the pairing. */
internal class MessageCache(private val file: File, settings: JSONObject, private val keys: CacheKeys) {
    constructor(context: Context, settings: JSONObject) : this(path(context), settings, DeviceKeys(context))

    companion object {
        private fun path(context: Context) = File(context.noBackupFilesDir, "messages.db")
        fun erase(context: Context) = synchronized(this) {
            DeviceKeys(context).delete()
            val file = path(context)
            check(!file.exists() || SQLiteDatabase.deleteDatabase(file))
        }
    }

    private val namespace = ("kokoro/messages/1/" + settings.getString("device") +
        "/" + settings.getJSONArray("keys")).encodeUtf8().sha256()
    private fun tag(value: String) = value.encodeUtf8().hmacSha256(namespace).hex()
    private val owner = tag("pair")
    private var cachedKey: SecretKey? = null
    private val key get() = cachedKey ?: keys.load().also { cachedKey = it }
    @Volatile private var closed = false
    @Volatile private var locked = ""

    fun close() { closed = true }

    // Serialize old/new cache workers and explicit account deletion. A retired worker
    // must never recreate the database after logout.
    private fun <T> transaction(block: SQLiteDatabase.() -> T): T = synchronized(Companion) {
        check(!closed)
        SQLiteDatabase.openOrCreateDatabase(file, null).use { db ->
            db.beginTransaction()
            try {
                if (db.version == 0) {
                    db.execSQL("CREATE TABLE account (owner TEXT, access TEXT)")
                    db.execSQL("CREATE TABLE threads (sid TEXT PRIMARY KEY, updated INTEGER, start INTEGER)")
                    db.execSQL("CREATE TABLE items (sid TEXT, id TEXT, pos INTEGER, gap INTEGER, body BLOB, PRIMARY KEY(sid,id))")
                    db.execSQL("CREATE INDEX timeline ON items(sid,pos)")
                    db.execSQL("CREATE INDEX gaps ON items(sid,gap,pos)")
                    db.version = 1
                }
                if (db.version == 1) {
                    // Existing records keep their ciphertext and acquire a keyed digest lazily.
                    db.execSQL("ALTER TABLE items ADD COLUMN fingerprint TEXT")
                    db.version = 2
                }
                val current = db.scalar("SELECT owner FROM account")
                if (current != owner) {
                    if (current != null) {
                        db.purge()
                        db.execSQL("DELETE FROM account")
                    }
                    db.execSQL("INSERT INTO account VALUES(?, '')", arrayOf(owner))
                }
                db.block().also { db.setTransactionSuccessful() }
            } finally {
                db.endTransaction()
            }
        }
    }

    fun attach() = transaction { locked = scalar("SELECT access FROM account").orEmpty() }

    fun access(value: String) {
        if (value.isNotEmpty()) locked = value
        transaction {
            if (value == "revoked") purge()
            execSQL("UPDATE account SET access=? WHERE access<>?", arrayOf(value, value))
        }
        locked = value
    }

    private fun SQLiteDatabase.purge() {
        cachedKey = null
        keys.delete()
        execSQL("DELETE FROM items")
        execSQL("DELETE FROM threads")
    }

    private fun SQLiteDatabase.scalar(sql: String, vararg args: String): String? =
        rawQuery(sql, args).use { if (it.moveToFirst()) it.getString(0) else null }

    private fun seal(sid: String, id: String, value: String): ByteArray {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key)
        cipher.updateAAD("$owner/$sid/$id".toByteArray())
        return cipher.iv + cipher.doFinal(value.toByteArray())
    }

    // SQLite's Android CursorWindow cannot hold a multi-megabyte row.
    private fun SQLiteDatabase.load(sid: String, id: String): JSONObject? {
        val size = scalar("SELECT length(body) FROM items WHERE sid=? AND id=?", sid, id)?.toInt() ?: return null
        val data = ByteArray(size)
        for (offset in 0 until size step CHUNK) {
            rawQuery("SELECT substr(body,${offset+1},$CHUNK) FROM items WHERE sid=? AND id=?", arrayOf(sid, id)).use {
                check(it.moveToFirst())
                it.getBlob(0).copyInto(data, offset)
            }
        }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, data, 0, 12))
        cipher.updateAAD("$owner/$sid/$id".toByteArray())
        return JSONObject(String(cipher.doFinal(data, 12, size - 12), Charsets.UTF_8))
    }

    fun request(body: JSONObject): JSONObject = transaction {
        val access = locked.ifEmpty { scalar("SELECT access FROM account").orEmpty() }
        if (access.isNotEmpty()) {
            val message = if (access == "paused") "电脑已暂停此设备" else "电脑已解除此设备的授权"
            return@transaction JSONObject().put("error", message).put("access", access)
        }
        when (body.getString("action")) {
            "cache-list", "cache-cursors" -> {
                val index = index()
                val selected = body.optJSONArray("sids")?.let { names ->
                    (0 until names.length()).map { names.getString(it) }.toSet()
                }
                val cursors = cursors(index.getJSONArray("agents"), selected)
                val result = if (body.getString("action") == "cache-list") index else JSONObject()
                result.put("cursors", cursors)
            }
            "cache-index", "cache-select" -> updateIndex(body)
            "cache-read", "cache-save" -> {
                val sid = tag("sid/" + body.getString("sid"))
                require(scalar("SELECT sid FROM threads WHERE sid=?", sid) != null)
                val before = if (body.isNull("before")) "" else body.getString("before")
                val anchor = if (before.isEmpty()) null else {
                    requireNotNull(position(sid, tag("$sid/$before")))
                }
                if (body.getString("action") == "cache-save") save(sid, body, anchor)
                else read(sid, anchor, body.optInt("limit", 30).coerceIn(1, 100))
            }
            else -> error("Unknown cache operation")
        }
    }

    private fun SQLiteDatabase.index() = load("", "") ?: JSONObject()
        .put("agents", JSONArray()).put("sid", "").put("synced_at", 0)

    // One authenticated directory read at startup instead of a Keystore call per session.
    // Never include the directory in the agents record sent to cache-select.
    private fun SQLiteDatabase.cursors(agents: JSONArray, selected: Set<String>?): JSONObject {
        val directory = load("", "cursors")
        val result = JSONObject()
        for (i in 0 until agents.length()) {
            val sid = agents.getJSONObject(i).getString("sid")
            if (selected != null && sid !in selected) continue
            val entry = directory?.optJSONObject(sid) ?: summary("", status(tag("sid/$sid")))
            result.put(sid, entry)
        }
        return result
    }

    private fun summary(cursor: String, status: JSONObject) = JSONObject().put("cursor", cursor)
        .put("complete", status.getBoolean("complete")).put("resume", status.get("resume"))

    private fun SQLiteDatabase.storeDirectory(directory: JSONObject) {
        execSQL("INSERT OR REPLACE INTO items(sid,id,pos,gap,body) VALUES('','cursors',0,0,?)",
            arrayOf(seal("", "cursors", directory.toString())))
    }

    private fun SQLiteDatabase.updateIndex(body: JSONObject): JSONObject {
        val selected = if (body.isNull("sid")) "" else body.getString("sid")
        val index = if (body.getString("action") == "cache-select") index() else {
            val agents = body.getJSONArray("agents")
            val allowed = (0 until agents.length()).map {
                tag("sid/" + agents.getJSONObject(it).getString("sid"))
            }.toSet()
            val old = rawQuery("SELECT sid FROM threads", null).use {
                buildSet { while (it.moveToNext()) add(it.getString(0)) }
            }
            for (sid in old - allowed) {
                delete("items", "sid=?", arrayOf(sid))
                delete("threads", "sid=?", arrayOf(sid))
            }
            if (!allowed.containsAll(old)) {
                load("", "cursors")?.let { directory ->
                    directory.keys().asSequence().toList().filter { tag("sid/$it") !in allowed }
                        .forEach { directory.remove(it) }
                    storeDirectory(directory)
                }
            }
            for (sid in allowed - old) execSQL("INSERT INTO threads VALUES(?,0,0)", arrayOf(sid))
            JSONObject().put("agents", agents).put("synced_at", now())
        }
        val exists = scalar("SELECT sid FROM threads WHERE sid=?", tag("sid/$selected")) != null
        index.put("sid", if (exists) selected else "")
        val fingerprint = tag("index/" + index.getJSONArray("agents") + "/" + index.getString("sid"))
        if (scalar("SELECT fingerprint FROM items WHERE sid='' AND id=''") != fingerprint) {
            execSQL("INSERT OR REPLACE INTO items VALUES('','',0,0,?,?)",
                arrayOf(seal("", "", index.toString()), fingerprint))
        }
        return JSONObject()
    }

    private fun now() = System.currentTimeMillis() / 1000
    private fun SQLiteDatabase.position(sid: String, id: String) =
        scalar("SELECT pos FROM items WHERE sid=? AND id=?", sid, id)?.toLong()

    // A new, disjoint latest page keeps the old segment readable. Leave space between
    // segments for backfill. Only shift a prefix if a page exhausts that space.
    private fun SQLiteDatabase.insertBefore(sid: String, right: Long?): Long {
        if (right == null) return (scalar("SELECT max(pos) FROM items WHERE sid=?", sid)?.toLong() ?: 0) + STEP
        val pos = right - 1
        if (scalar("SELECT id FROM items WHERE sid=? AND pos=?", sid, pos.toString()) != null) {
            execSQL("UPDATE items SET pos=pos-$STEP WHERE sid=? AND pos<=?", arrayOf<Any>(sid, pos))
        }
        return pos
    }

    private data class Item(val pos: Long, val gap: Int, val fingerprint: String?)

    private fun SQLiteDatabase.item(sid: String, id: String) =
        rawQuery("SELECT pos,gap,fingerprint FROM items WHERE sid=? AND id=?", arrayOf(sid, id)).use {
            if (it.moveToFirst()) Item(it.getLong(0), it.getInt(1), it.getString(2)) else null
        }

    private fun SQLiteDatabase.upsert(sid: String, id: String, old: Item?, pos: Long, gap: Int, message: JSONObject) {
        val text = message.toString()
        val fingerprint = tag("message/$sid/$id/$text")
        if (old != null && (old.fingerprint == fingerprint ||
                (old.fingerprint == null && load(sid, id)?.toString() == text))) {
            if (old.gap != gap || old.fingerprint == null) {
                execSQL("UPDATE items SET gap=?,fingerprint=? WHERE sid=? AND id=?", arrayOf<Any>(gap, fingerprint, sid, id))
            }
            return
        }
        execSQL("INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?)",
            arrayOf(sid, id, pos, gap, seal(sid, id, text), fingerprint))
    }

    // A patch is a replacement record except for the explicitly omitted long fields.
    // Missing activity/steps, for example, must not reappear from a previous revision.
    private fun SQLiteDatabase.patch(sid: String, id: String, delta: JSONObject, replay: Boolean): JSONObject {
        val old = requireNotNull(load(sid, id))
        if (replay) return old
        val message = JSONObject()
        for (field in delta.keys()) {
            if (field != "omit_body" && field != "append_output") message.put(field, delta.get(field))
        }
        if (!message.has("body") && old.has("body")) message.put("body", old.get("body"))
        if (delta.has("append_output")) {
            require(!delta.has("output"))
            val suffix = delta.get("append_output")
            require(suffix is String)
            val prefix = if (old.isNull("output")) "" else old.getString("output")
            message.put("output", prefix + suffix)
        }
        return message
    }

    private fun SQLiteDatabase.save(sid: String, body: JSONObject, anchor: Long?): JSONObject {
        val name = body.getString("sid")
        val directory = load("", "cursors") ?: JSONObject()
        val previous = directory.optJSONObject(name)
        val current = previous?.getString("cursor").orEmpty()
        val reset = body.optBoolean("reset")
        require(!reset || anchor == null)
        val cursor = if (body.isNull("cursor")) {
            if (reset) "" else current
        } else {
            val value = body.get("cursor")
            require(value is String && value.length <= 4096)
            value
        }
        val replay = !reset && anchor == null && cursor.isNotEmpty() && cursor == current && !body.isNull("cursor")
        if (!body.isNull("base_cursor") && !replay) require(body.get("base_cursor") == current)
        val incremental = !reset && !body.optBoolean("full_page") && anchor == null &&
            !body.isNull("cursor") && current.isNotEmpty() && cursor.isNotEmpty()
        if (reset) {
            delete("items", "sid=?", arrayOf(sid))
            execSQL("UPDATE threads SET start=0,updated=0 WHERE sid=?", arrayOf(sid))
        }
        val messages = body.getJSONArray("messages")
        val page = linkedMapOf<String, JSONObject>()
        val patched = JSONArray()
        for (i in 0 until messages.length()) {
            val message = messages.getJSONObject(i)
            val record = message.get("record")
            require(record is String && record.isNotEmpty())
            val id = tag("$sid/$record")
            page[id] = if (message.has("append_output") || message.optBoolean("omit_body")) {
                patch(sid, id, message, replay).also { patched.put(it) }
            } else message
        }
        val complete = body.optBoolean("complete")
        var overlap = false
        var right = anchor
        if (anchor != null && (complete || page.isNotEmpty())) {
            execSQL("UPDATE items SET gap=0 WHERE sid=? AND pos=? AND gap=1", arrayOf<Any>(sid, anchor))
        }
        for ((id, message) in page.entries.reversed()) {
            val old = item(sid, id)
            if (old != null) {
                require(right == null || old.pos < right)
                overlap = true
            }
            val pos = old?.pos ?: insertBefore(sid, right)
            val gap = when {
                incremental -> old?.gap ?: 0 // New tail entries are contiguous. Preserve older gaps.
                id != page.keys.first() || complete -> 0
                else -> old?.gap ?: 1
            }
            upsert(sid, id, old, pos, gap, message)
            right = pos
        }
        if (anchor == null) execSQL("UPDATE threads SET updated=? WHERE sid=?", arrayOf<Any>(now(), sid))
        if (complete) execSQL("UPDATE threads SET start=1 WHERE sid=? AND start=0", arrayOf(sid))
        val result = status(sid, page, previous?.opt("resume") as? String)
            .put("overlap", overlap).put("cursor", cursor)
        val entry = summary(cursor, result)
        if (previous?.toString() != entry.toString()) storeDirectory(directory.put(name, entry))
        if (patched.length() > 0) result.put("patched", patched)
        return result
    }

    private fun SQLiteDatabase.status(sid: String, page: Map<String, JSONObject> = emptyMap(),
                                      previousResume: String? = null): JSONObject {
        val gap = scalar("SELECT id FROM items WHERE sid=? AND gap=1 ORDER BY pos DESC LIMIT 1", sid)
        // The boundary message can be megabytes long. Reuse its authenticated record ID.
        val resume = gap?.let { id ->
            page[id]?.getString("record") ?: previousResume?.takeIf { tag("$sid/$it") == id }
                ?: load(sid, id)!!.getString("record")
        }
        val synced = scalar("SELECT updated FROM threads WHERE sid=?", sid)!!.toLong()
        val complete = gap == null && scalar("SELECT start FROM threads WHERE sid=?", sid) == "1"
        return JSONObject().put("synced_at", synced).put("complete", complete).put("resume", resume ?: JSONObject.NULL)
    }

    private fun SQLiteDatabase.read(sid: String, anchor: Long?, limit: Int): JSONObject {
        val messages = mutableListOf<JSONObject>()
        var bytes = 0L
        val more = rawQuery("SELECT id,length(body) FROM items WHERE sid=? AND pos<? ORDER BY pos DESC LIMIT ?",
            arrayOf(sid, (anchor ?: Long.MAX_VALUE).toString(), (limit + 1).toString())).use {
            while (it.moveToNext()) {
                val size = it.getLong(1)
                if (messages.size >= limit || (messages.isNotEmpty() && bytes + size > 4 * 1024 * 1024)) return@use true
                messages.add(requireNotNull(load(sid, it.getString(0))))
                bytes += size
            }
            false
        }
        return status(sid).put("messages", JSONArray(messages.asReversed())).put("has_more", more)
    }
}
