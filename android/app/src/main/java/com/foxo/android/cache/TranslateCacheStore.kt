package com.foxo.android.cache

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import java.io.File
import java.security.MessageDigest
import java.util.Locale
import kotlin.math.max
import kotlin.math.min

data class CacheKey(
    val textHash: String,
    val srcLang: String,
    val destLang: String,
    val gamePack: String,
)

data class CacheEntryValue(
    val translated: String,
    val tier: String,
)

data class CacheWriteRow(
    val key: CacheKey,
    val original: String,
    val translated: String,
    val timestampSec: Double,
    val tier: String,
)

data class CacheStats(
    val entries: Int,
    val sizeBytes: Long,
    val sizeText: String,
)

interface TranslateCacheBackend {
    fun get(key: CacheKey): CacheEntryValue?
    fun getBatch(hashes: List<String>, srcLang: String, destLang: String, gamePack: String): Map<String, CacheEntryValue>
    fun putBatch(rows: List<CacheWriteRow>)
    fun flushTouches(touches: Map<CacheKey, Double>)
    fun evictExcess(gamePack: String, maxEntries: Int): List<CacheKey>
    fun stats(gamePack: String? = null): CacheStats
    fun clear(gamePack: String? = null)
}

fun formatSizeBytes(sizeBytes: Long): String {
    if (sizeBytes <= 0L) return "0 B"
    if (sizeBytes < 1024L) return "$sizeBytes B"
    val kb = sizeBytes / 1024.0
    if (sizeBytes < 1024L * 1024L) return String.format(Locale.US, "%.1f KB", kb)
    val mb = sizeBytes / (1024.0 * 1024.0)
    if (sizeBytes < 1024L * 1024L * 1024L) return String.format(Locale.US, "%.2f MB", mb)
    val gb = sizeBytes / (1024.0 * 1024.0 * 1024.0)
    return String.format(Locale.US, "%.2f GB", gb)
}

class TranslateCacheStore(
    private val backend: TranslateCacheBackend,
    private val maxEntriesPerPack: Int = 10000,
    private val l1MaxSize: Int = 2048,
) {
    private val lock = Any()
    private val l1Cache = object : LinkedHashMap<CacheKey, CacheEntryValue>(128, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<CacheKey, CacheEntryValue>?): Boolean {
            return size > l1MaxSize
        }
    }
    private val pendingTouches = HashMap<CacheKey, Double>()
    private var writesSinceCleanup = 0
    private var lastAccessSec = 0.0

    private fun nextAccessTimeSecLocked(): Double {
        val now = currentTimeSec()
        lastAccessSec = if (now > lastAccessSec) now else Math.nextUp(lastAccessSec)
        return lastAccessSec
    }

    fun get(
        text: String?,
        srcLang: String,
        destLang: String,
        preferTier: String = "",
        gamePack: String? = null,
    ): String? {
        if (text.isNullOrBlank()) return null
        val h = hashText(text)
        val packKey = resolveGamePack(gamePack)
        val key = CacheKey(h, srcLang, destLang, packKey)

        synchronized(lock) {
            val now = nextAccessTimeSecLocked()
            val l1Hit = l1Cache[key]
            if (l1Hit != null) {
                if (preferTier == "ai" && l1Hit.tier == "mt") return null
                pendingTouches[key] = now
                return l1Hit.translated
            }
            val dbHit = backend.get(key) ?: return null
            l1Cache[key] = dbHit
            if (preferTier == "ai" && dbHit.tier == "mt") return null
            pendingTouches[key] = now
            return dbHit.translated
        }
    }

    fun getBatch(
        texts: List<String>,
        srcLang: String,
        destLang: String,
        preferTier: String = "",
        gamePack: String? = null,
    ): Pair<List<String?>, List<Int>> {
        if (texts.isEmpty()) return emptyList<String?>() to emptyList()
        val cached = arrayOfNulls<String>(texts.size)
        val hashToIndices = LinkedHashMap<String, MutableList<Int>>()
        for (i in texts.indices) {
            val h = hashText(texts[i])
            hashToIndices.getOrPut(h) { ArrayList(2) }.add(i)
        }
        val packKey = resolveGamePack(gamePack)

        synchronized(lock) {
            val dbLookupHashes = ArrayList<String>()
            for (h in hashToIndices.keys) {
                val key = CacheKey(h, srcLang, destLang, packKey)
                val l1Hit = l1Cache[key]
                if (l1Hit != null) {
                    if (preferTier == "ai" && l1Hit.tier == "mt") continue
                    pendingTouches[key] = nextAccessTimeSecLocked()
                    hashToIndices[h]?.forEach { idx -> cached[idx] = l1Hit.translated }
                } else {
                    dbLookupHashes.add(h)
                }
            }

            if (dbLookupHashes.isNotEmpty()) {
                for (start in dbLookupHashes.indices step IN_CHUNK_SIZE) {
                    val end = min(dbLookupHashes.size, start + IN_CHUNK_SIZE)
                    val chunk = dbLookupHashes.subList(start, end)
                    val dbHits = backend.getBatch(chunk, srcLang, destLang, packKey)
                    for ((h, entry) in dbHits) {
                        val key = CacheKey(h, srcLang, destLang, packKey)
                        l1Cache[key] = entry
                        if (preferTier == "ai" && entry.tier == "mt") continue
                        pendingTouches[key] = nextAccessTimeSecLocked()
                        hashToIndices[h]?.forEach { idx -> cached[idx] = entry.translated }
                    }
                }
            }
        }

        val missed = ArrayList<Int>()
        for (i in cached.indices) {
            if (cached[i] == null) missed.add(i)
        }
        return cached.toList() to missed
    }

    fun put(
        text: String?,
        translated: String?,
        srcLang: String,
        destLang: String,
        tier: String = "",
        gamePack: String? = null,
    ) {
        if (text.isNullOrBlank() || translated.isNullOrBlank() || translated == text) return
        putBatch(listOf(text), listOf(translated), srcLang, destLang, tier, gamePack)
    }

    fun putBatch(
        texts: List<String>,
        translations: List<String?>,
        srcLang: String,
        destLang: String,
        tier: String = "",
        gamePack: String? = null,
    ) {
        if (texts.isEmpty()) return
        val packKey = resolveGamePack(gamePack)
        val count = min(texts.size, translations.size)
        val validPairs = ArrayList<Triple<String, String, String>>(count)
        for (i in 0 until count) {
            val orig = texts[i]
            val trans = translations[i]
            if (orig.isNotBlank() && !trans.isNullOrBlank() && trans != orig) {
                validPairs.add(Triple(hashText(orig), orig, trans))
            }
        }
        if (validPairs.isEmpty()) return

        synchronized(lock) {
            val rows = ArrayList<CacheWriteRow>(validPairs.size)
            for ((h, orig, trans) in validPairs) {
                rows.add(
                    CacheWriteRow(
                        key = CacheKey(h, srcLang, destLang, packKey),
                        original = orig,
                        translated = trans,
                        timestampSec = nextAccessTimeSecLocked(),
                        tier = tier,
                    )
                )
            }
            backend.putBatch(rows)
            for (r in rows) {
                l1Cache[r.key] = CacheEntryValue(r.translated, r.tier)
                pendingTouches.remove(r.key)
            }
            if (pendingTouches.isNotEmpty()) {
                backend.flushTouches(HashMap(pendingTouches))
                pendingTouches.clear()
            }
            writesSinceCleanup += rows.size
            val checkEvery = min(50, max(1, maxEntriesPerPack / 5))
            if (writesSinceCleanup >= checkEvery) {
                writesSinceCleanup = 0
                val evicted = backend.evictExcess(packKey, maxEntriesPerPack)
                for (k in evicted) {
                    l1Cache.remove(k)
                    pendingTouches.remove(k)
                }
            }
        }
    }

    fun flushPendingTouches() {
        synchronized(lock) {
            if (pendingTouches.isNotEmpty()) {
                backend.flushTouches(HashMap(pendingTouches))
                pendingTouches.clear()
            }
        }
    }

    fun stats(gamePack: String? = null): CacheStats = synchronized(lock) {
        backend.stats(gamePack?.let { resolveGamePack(it) })
    }

    fun clear(gamePack: String? = null) {
        val resolved = gamePack?.let { resolveGamePack(it) }
        synchronized(lock) {
            if (resolved == null) {
                l1Cache.clear()
                pendingTouches.clear()
            } else {
                l1Cache.keys.removeAll { it.gamePack == resolved }
                pendingTouches.keys.removeAll { it.gamePack == resolved }
            }
            backend.clear(resolved)
        }
    }

    fun l1SizeForTest(): Int = synchronized(lock) { l1Cache.size }

    companion object {
        private const val IN_CHUNK_SIZE = 500
        private val RE_WHITESPACE = Regex("""\s+""")

        fun resolveGamePack(gamePack: String?): String {
            val trimmed = gamePack?.trim().orEmpty()
            return trimmed.ifEmpty { "none" }
        }

        fun hashText(text: String?): String {
            val normalized = RE_WHITESPACE.replace(text.orEmpty().trim(), " ")
            val digest = MessageDigest.getInstance("MD5").digest(normalized.toByteArray(Charsets.UTF_8))
            val sb = StringBuilder(32)
            for (b in digest) {
                val hex = (b.toInt() and 0xFF).toString(16)
                if (hex.length == 1) sb.append('0')
                sb.append(hex)
            }
            return sb.toString()
        }

        private fun currentTimeSec(): Double = System.currentTimeMillis() / 1000.0
    }
}

class InMemoryTranslateCacheBackend : TranslateCacheBackend {
    private data class StoredRow(
        val key: CacheKey,
        val original: String,
        val translated: String,
        val createdAt: Double,
        var lastUsedAt: Double,
        val tier: String,
    )

    private val table = LinkedHashMap<CacheKey, StoredRow>()

    override fun get(key: CacheKey): CacheEntryValue? {
        val row = table[key] ?: return null
        return CacheEntryValue(row.translated, row.tier)
    }

    override fun getBatch(
        hashes: List<String>,
        srcLang: String,
        destLang: String,
        gamePack: String,
    ): Map<String, CacheEntryValue> {
        val out = HashMap<String, CacheEntryValue>()
        for (h in hashes) {
            val row = table[CacheKey(h, srcLang, destLang, gamePack)] ?: continue
            out[h] = CacheEntryValue(row.translated, row.tier)
        }
        return out
    }

    override fun putBatch(rows: List<CacheWriteRow>) {
        for (r in rows) {
            table[r.key] = StoredRow(
                key = r.key,
                original = r.original,
                translated = r.translated,
                createdAt = r.timestampSec,
                lastUsedAt = r.timestampSec,
                tier = r.tier,
            )
        }
    }

    override fun flushTouches(touches: Map<CacheKey, Double>) {
        for ((k, ts) in touches) {
            table[k]?.let { it.lastUsedAt = ts }
        }
    }

    override fun evictExcess(gamePack: String, maxEntries: Int): List<CacheKey> {
        val packRows = table.values.filter { it.key.gamePack == gamePack }
        if (packRows.size <= maxEntries) return emptyList()
        val evictCount = maxOf(1, packRows.size - maxEntries, (packRows.size * 0.2).toInt())
        val victims = packRows.sortedBy { it.lastUsedAt }.take(evictCount)
        val keys = victims.map { it.key }
        for (k in keys) table.remove(k)
        return keys
    }

    override fun stats(gamePack: String?): CacheStats {
        val count = if (gamePack == null) {
            table.size
        } else {
            table.keys.count { it.gamePack == gamePack }
        }
        val estBytes = count.toLong() * 128L
        return CacheStats(entries = count, sizeBytes = estBytes, sizeText = formatSizeBytes(estBytes))
    }

    override fun clear(gamePack: String?) {
        if (gamePack == null) {
            table.clear()
        } else {
            table.keys.removeAll { it.gamePack == gamePack }
        }
    }
}

class SqliteTranslateCacheBackend(context: Context) :
    SQLiteOpenHelper(context.applicationContext, DB_NAME, null, DB_VERSION),
    TranslateCacheBackend {

    private val dbFile: File = context.applicationContext.getDatabasePath(DB_NAME)

    override fun onConfigure(db: SQLiteDatabase) {
        super.onConfigure(db)
        db.enableWriteAheadLogging()
        db.rawQuery("PRAGMA synchronous=NORMAL", null).use { }
    }

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS cache (
                text_hash TEXT NOT NULL,
                src_lang TEXT NOT NULL,
                dest_lang TEXT NOT NULL,
                game_pack TEXT NOT NULL DEFAULT 'none',
                original TEXT NOT NULL,
                translated TEXT NOT NULL,
                created_at REAL NOT NULL,
                last_used_at REAL NOT NULL,
                tier TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (text_hash, src_lang, dest_lang, game_pack)
            )
            """.trimIndent()
        )
        db.execSQL(
            "CREATE INDEX IF NOT EXISTS idx_pack_last_used ON cache (game_pack, last_used_at)"
        )
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        onCreate(db)
    }

    override fun get(key: CacheKey): CacheEntryValue? {
        if (!dbFile.exists()) return null
        val db = readableDatabase
        db.rawQuery(
            "SELECT translated, tier FROM cache WHERE text_hash=? AND src_lang=? AND dest_lang=? AND game_pack=?",
            arrayOf(key.textHash, key.srcLang, key.destLang, key.gamePack),
        ).use { cur ->
            if (!cur.moveToFirst()) return null
            return CacheEntryValue(cur.getString(0), cur.getString(1) ?: "")
        }
    }

    override fun getBatch(
        hashes: List<String>,
        srcLang: String,
        destLang: String,
        gamePack: String,
    ): Map<String, CacheEntryValue> {
        if (hashes.isEmpty() || !dbFile.exists()) return emptyMap()
        val placeholders = hashes.joinToString(",") { "?" }
        val args = Array(hashes.size + 3) { idx ->
            when {
                idx < hashes.size -> hashes[idx]
                idx == hashes.size -> srcLang
                idx == hashes.size + 1 -> destLang
                else -> gamePack
            }
        }
        val out = HashMap<String, CacheEntryValue>()
        val db = readableDatabase
        db.rawQuery(
            "SELECT text_hash, translated, tier FROM cache " +
                "WHERE text_hash IN ($placeholders) AND src_lang=? AND dest_lang=? AND game_pack=?",
            args,
        ).use { cur ->
            while (cur.moveToNext()) {
                out[cur.getString(0)] = CacheEntryValue(cur.getString(1), cur.getString(2) ?: "")
            }
        }
        return out
    }

    override fun putBatch(rows: List<CacheWriteRow>) {
        if (rows.isEmpty()) return
        val db = writableDatabase
        db.beginTransactionNonExclusive()
        try {
            db.compileStatement(
                "INSERT OR REPLACE INTO cache " +
                    "(text_hash, src_lang, dest_lang, game_pack, original, translated, created_at, last_used_at, tier) " +
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
            ).use { stmt ->
                for (r in rows) {
                    stmt.clearBindings()
                    stmt.bindString(1, r.key.textHash)
                    stmt.bindString(2, r.key.srcLang)
                    stmt.bindString(3, r.key.destLang)
                    stmt.bindString(4, r.key.gamePack)
                    stmt.bindString(5, r.original)
                    stmt.bindString(6, r.translated)
                    stmt.bindDouble(7, r.timestampSec)
                    stmt.bindDouble(8, r.timestampSec)
                    stmt.bindString(9, r.tier)
                    stmt.executeInsert()
                }
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    override fun flushTouches(touches: Map<CacheKey, Double>) {
        if (touches.isEmpty() || !dbFile.exists()) return
        val db = writableDatabase
        db.beginTransactionNonExclusive()
        try {
            db.compileStatement(
                "UPDATE cache SET last_used_at=? WHERE text_hash=? AND src_lang=? AND dest_lang=? AND game_pack=?"
            ).use { stmt ->
                for ((k, ts) in touches) {
                    stmt.clearBindings()
                    stmt.bindDouble(1, ts)
                    stmt.bindString(2, k.textHash)
                    stmt.bindString(3, k.srcLang)
                    stmt.bindString(4, k.destLang)
                    stmt.bindString(5, k.gamePack)
                    stmt.executeUpdateDelete()
                }
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    override fun evictExcess(gamePack: String, maxEntries: Int): List<CacheKey> {
        if (!dbFile.exists()) return emptyList()
        val db = writableDatabase
        val count = db.rawQuery("SELECT COUNT(*) FROM cache WHERE game_pack=?", arrayOf(gamePack)).use { cur ->
            if (cur.moveToFirst()) cur.getInt(0) else 0
        }
        if (count <= maxEntries) return emptyList()

        val evictCount = maxOf(1, count - maxEntries, (count * 0.2).toInt())
        val victims = ArrayList<CacheKey>(evictCount)
        db.rawQuery(
            "SELECT text_hash, src_lang, dest_lang, game_pack FROM cache " +
                "WHERE game_pack=? ORDER BY last_used_at ASC LIMIT ?",
            arrayOf(gamePack, evictCount.toString()),
        ).use { cur ->
            while (cur.moveToNext()) {
                victims.add(
                    CacheKey(
                        textHash = cur.getString(0),
                        srcLang = cur.getString(1),
                        destLang = cur.getString(2),
                        gamePack = cur.getString(3),
                    )
                )
            }
        }
        if (victims.isEmpty()) return emptyList()

        db.beginTransactionNonExclusive()
        try {
            db.compileStatement(
                "DELETE FROM cache WHERE text_hash=? AND src_lang=? AND dest_lang=? AND game_pack=?"
            ).use { stmt ->
                for (k in victims) {
                    stmt.clearBindings()
                    stmt.bindString(1, k.textHash)
                    stmt.bindString(2, k.srcLang)
                    stmt.bindString(3, k.destLang)
                    stmt.bindString(4, k.gamePack)
                    stmt.executeUpdateDelete()
                }
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
        return victims
    }

    override fun stats(gamePack: String?): CacheStats {
        if (!dbFile.exists()) return CacheStats(0, 0L, "0 B")
        val db = readableDatabase
        val entries = if (gamePack == null) {
            db.rawQuery("SELECT COUNT(*) FROM cache", null)
        } else {
            db.rawQuery("SELECT COUNT(*) FROM cache WHERE game_pack=?", arrayOf(gamePack))
        }.use { cur ->
            if (cur.moveToFirst()) cur.getInt(0) else 0
        }
        val bytes = diskSizeBytes()
        return CacheStats(entries = entries, sizeBytes = bytes, sizeText = formatSizeBytes(bytes))
    }

    override fun clear(gamePack: String?) {
        if (!dbFile.exists()) return
        val db = writableDatabase
        if (gamePack != null) {
            db.delete("cache", "game_pack=?", arrayOf(gamePack))
            return
        }
        db.delete("cache", null, null)
        db.rawQuery("PRAGMA wal_checkpoint(TRUNCATE)", null).use { }
        db.execSQL("VACUUM")
    }

    private fun diskSizeBytes(): Long {
        val base = dbFile.absolutePath
        var total = 0L
        for (suffix in arrayOf("", "-wal", "-shm")) {
            val f = File(base + suffix)
            if (f.isFile) total += f.length()
        }
        return total
    }

    companion object {
        private const val DB_NAME = "foxo_translate_cache.db"
        private const val DB_VERSION = 1
    }
}
