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
    private var locked = ""

    fun close() { closed = true }

    // Serialize old/new WebView workers and explicit account deletion. A retired worker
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
            execSQL("UPDATE account SET access=?", arrayOf(value))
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

    private fun seal(sid: String, id: String, value: JSONObject): ByteArray {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key)
        cipher.updateAAD("$owner/$sid/$id".toByteArray())
        return cipher.iv + cipher.doFinal(value.toString().toByteArray())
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
            "cache-list" -> index()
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
            for (sid in allowed - old) execSQL("INSERT INTO threads VALUES(?,0,0)", arrayOf(sid))
            JSONObject().put("agents", agents).put("synced_at", now())
        }
        val exists = scalar("SELECT sid FROM threads WHERE sid=?", tag("sid/$selected")) != null
        index.put("sid", if (exists) selected else "")
        execSQL("INSERT OR REPLACE INTO items VALUES('','',0,0,?)", arrayOf(seal("", "", index)))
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

    private fun SQLiteDatabase.save(sid: String, body: JSONObject, anchor: Long?): JSONObject {
        val messages = body.getJSONArray("messages")
        val page = linkedMapOf<String, JSONObject>()
        for (i in 0 until messages.length()) {
            val message = messages.getJSONObject(i)
            val record = message.get("record")
            require(record is String && record.isNotEmpty())
            page[tag("$sid/$record")] = message
        }
        val complete = body.optBoolean("complete")
        var overlap = false
        var right = anchor
        if (anchor != null && (complete || page.isNotEmpty())) {
            execSQL("UPDATE items SET gap=0 WHERE sid=? AND pos=?", arrayOf<Any>(sid, anchor))
        }
        for ((id, message) in page.entries.reversed()) {
            val old = position(sid, id)
            if (old != null) {
                require(right == null || old < right)
                overlap = true
            }
            val pos = old ?: insertBefore(sid, right)
            // Only the first record may still have a missing predecessor.
            val gap = when {
                id != page.keys.first() || complete -> 0
                old == null -> 1
                else -> scalar("SELECT gap FROM items WHERE sid=? AND id=?", sid, id)!!.toInt()
            }
            execSQL("INSERT OR REPLACE INTO items VALUES(?,?,?,?,?)", arrayOf(sid, id, pos, gap, seal(sid, id, message)))
            right = pos
        }
        if (anchor == null) execSQL("UPDATE threads SET updated=? WHERE sid=?", arrayOf<Any>(now(), sid))
        if (complete) execSQL("UPDATE threads SET start=1 WHERE sid=?", arrayOf(sid))
        return status(sid).put("overlap", overlap)
    }

    private fun SQLiteDatabase.status(sid: String): JSONObject {
        val gap = scalar("SELECT id FROM items WHERE sid=? AND gap=1 ORDER BY pos DESC LIMIT 1", sid)
        val resume = gap?.let { load(sid, it)!!.getString("record") }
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
