package com.foxo.android.pack

import android.content.Context
import androidx.compose.runtime.Immutable
import com.foxo.android.BuildConfig
import com.foxo.android.FoxoHttpClient
import com.foxo.android.updater.FoxoUpdater
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.net.URI
import java.security.MessageDigest
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.zip.GZIPInputStream
import java.util.zip.GZIPOutputStream

private val PACK_ID_RE = Regex("""^[a-z0-9][a-z0-9_-]{0,63}$""")
private val REPO_SEGMENT_RE = Regex("""^[A-Za-z0-9_.-]+$""")
private const val MANIFEST_FILENAME = "manifest.json"
private const val MANIFEST_CACHE_FILENAME = "manifest_cache.json"

enum class PackSyncMode {
    SMART_MERGE,
    RESET_OFFICIAL,
}

enum class PackSyncAction {
    INSTALLED,
    UPDATED,
    RESET,
}

@Immutable
data class RemotePackReference(
    val path: String,
    val itemsCount: Int = 0,
    val sizeBytes: Long = 0L,
    val sha256: String = "",
)

@Immutable
data class RemotePackItem(
    val id: String,
    val name: String,
    val srcLang: String = "ja",
    val destLang: String = "zh-CN",
    val version: String = "1.0.0",
    val updatedAt: String = "",
    val archetype: String = "",
    val description: String = "",
    val changelog: String = "",
    val termsCount: Int = 0,
    val entriesCount: Int = 0,
    val path: String = "",
    val sizeBytes: Long = 0L,
    val sha256: String = "",
    val minAppVersion: String = "",
    val reference: RemotePackReference? = null,
)

data class PackCatalogResult(
    val success: Boolean,
    val repoSource: String = "",
    val generatedAt: String = "",
    val packs: List<RemotePackItem> = emptyList(),
    val sourceKey: String = "",
    val sourceLabel: String = "",
    val error: String = "",
    val fromCache: Boolean = false,
)

data class PackMergeStats(
    val addedTerms: Int = 0,
    val updatedTerms: Int = 0,
    val removedTerms: Int = 0,
    val addedEntries: Int = 0,
    val updatedEntries: Int = 0,
    val removedEntries: Int = 0,
    val preservedCustomTerms: Int = 0,
    val preservedCustomEntries: Int = 0,
)

data class PackSyncResult(
    val packId: String,
    val name: String,
    val action: PackSyncAction,
    val oldVersion: String = "",
    val newVersion: String = "",
    val termsCount: Int = 0,
    val entriesCount: Int = 0,
    val mergeStats: PackMergeStats? = null,
    val referenceUpdated: Boolean = false,
    val sourceLabel: String = "",
)

@Immutable
data class OnlinePacksUiState(
    val checking: Boolean = false,
    val syncing: Boolean = false,
    val syncingPackName: String = "",
    val syncingProgressText: String = "",
    val catalog: PackCatalogResult? = null,
    val updates: Map<String, RemotePackItem> = emptyMap(),
    val errorMessage: String = "",
)

class PackStore(
    private val storeDir: File? = null,
    private val client: OkHttpClient = FoxoHttpClient.baseClient.newBuilder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .followRedirects(true)
        .followSslRedirects(false)
        .build(),
) {

    fun loadCachedCatalog(): PackCatalogResult? {
        val dir = storeDir ?: return null
        val cacheFile = File(dir, MANIFEST_CACHE_FILENAME)
        if (!cacheFile.isFile) return null
        return try {
            val raw = cacheFile.readText(Charsets.UTF_8)
            val (repoStr, genAt, packs) = parseManifestJson(raw)
            PackCatalogResult(
                success = true,
                repoSource = repoStr,
                generatedAt = genAt,
                packs = packs,
                sourceKey = "cache",
                sourceLabel = "Local Cache",
                fromCache = true,
            )
        } catch (_: Exception) {
            null
        }
    }

    fun fetchCatalog(
        source: String? = null,
        mirrors: List<String> = FoxoUpdater.GITHUB_MIRRORS,
    ): PackCatalogResult {
        val effSource = source?.trim().orEmpty()
        val (kind, target) = normalizePackRepoSource(effSource)
        if (kind.isEmpty() || target.isEmpty()) {
            return PackCatalogResult(
                success = false,
                repoSource = effSource,
                error = "Invalid custom pack repository source. Use owner/repo or a manifest.json URL.",
            )
        }
        return try {
            val (rawBytes, srcKey, srcLabel) = downloadBytesWithFallback(
                source = effSource,
                relPath = MANIFEST_FILENAME,
                expectedSha256 = "",
                preferredSourceKey = "",
                mirrors = mirrors,
                maxBytes = MAX_MANIFEST_BYTES,
            )
            val text = rawBytes.toString(Charsets.UTF_8).removePrefix("\uFEFF")
            val (repoStr, genAt, packs) = parseManifestJson(text, fallbackRepo = target)
            if (storeDir != null) {
                runCatching {
                    atomicWriteBytes(File(storeDir, MANIFEST_CACHE_FILENAME), rawBytes)
                }
            }
            PackCatalogResult(
                success = true,
                repoSource = repoStr.ifBlank { target },
                generatedAt = genAt,
                packs = packs,
                sourceKey = srcKey,
                sourceLabel = srcLabel,
                fromCache = false,
            )
        } catch (e: Exception) {
            PackCatalogResult(
                success = false,
                repoSource = target,
                error = e.message?.trim().orEmpty().ifBlank { e.javaClass.simpleName },
            )
        }
    }

    fun installOrUpdatePack(
        remoteItem: RemotePackItem,
        gamePackManager: GamePackManager,
        source: String? = null,
        mode: PackSyncMode = PackSyncMode.SMART_MERGE,
        preferredSourceKey: String = "",
        mirrors: List<String> = FoxoUpdater.GITHUB_MIRRORS,
        cancelFlag: AtomicBoolean? = null,
        onProgress: ((downloaded: Long, total: Long, sourceLabel: String) -> Unit)? = null,
    ): PackSyncResult {
        val pid = validatePackId(remoteItem.id)
        val effSource = source?.trim().orEmpty()
        val (rawBytes, srcKey, srcLabel) = downloadBytesWithFallback(
            source = effSource,
            relPath = remoteItem.path.ifBlank { "packs/$pid.json" },
            expectedSha256 = remoteItem.sha256,
            preferredSourceKey = preferredSourceKey,
            mirrors = mirrors,
            cancelFlag = cancelFlag,
            onProgress = onProgress,
        )
        val remoteText = rawBytes.toString(Charsets.UTF_8).removePrefix("\uFEFF")
        val remotePack = GamePack.fromJson(pid, remoteText)
        validateRemotePack(remotePack, pid)

        val userDir = gamePackManager.getUserPacksDir()
        val diskPackFile = userDir?.let { File(it, "$pid.json") }
        val localPack = if (diskPackFile != null && diskPackFile.isFile) {
            GamePack.fromJson(pid, diskPackFile.readText(Charsets.UTF_8))
        } else {
            gamePackManager.getPack(pid)
        }
        val oldVersion = localPack?.meta?.version.orEmpty()

        val finalPack: GamePack
        val action: PackSyncAction
        var mergeStats: PackMergeStats? = null

        if (localPack == null) {
            finalPack = remotePack
            action = PackSyncAction.INSTALLED
        } else if (mode == PackSyncMode.RESET_OFFICIAL) {
            finalPack = remotePack
            action = PackSyncAction.RESET
        } else {
            val basePack = loadOfficialSnapshot(pid, gamePackManager)
            val (merged, stats) = threeWayMergePack(
                localPack = localPack,
                basePack = basePack,
                remotePack = remotePack,
            )
            finalPack = merged
            mergeStats = stats
            action = PackSyncAction.UPDATED
        }

        val packToSave = if (normalizePackRepoSource(effSource) == ("github" to PACKS_REPO)) {
            GamePack(
                packId = finalPack.packId,
                meta = finalPack.meta.copy(origin = PACK_ORIGIN_OFFICIAL),
                termsMap = finalPack.terms,
                entriesList = finalPack.entries,
            )
        } else {
            finalPack
        }
        gamePackManager.saveUserPack(packToSave)
        saveOfficialSnapshot(pid, remotePack)

        var refUpdated = false
        val refMeta = remoteItem.reference
        if (refMeta != null) {
            val refDir = gamePackManager.getReferencesDir()
            val refFile = refDir?.let { File(it, "$pid.json") }
            val needRef = refFile == null || !refFile.isFile ||
                refMeta.sha256.isEmpty() ||
                sha256Hex(refFile.readBytes()) != refMeta.sha256
            if (needRef) {
                val (refBytes, _, _) = downloadBytesWithFallback(
                    source = effSource,
                    relPath = refMeta.path,
                    expectedSha256 = refMeta.sha256,
                    preferredSourceKey = srcKey,
                    mirrors = mirrors,
                    cancelFlag = cancelFlag,
                )
                val refText = refBytes.toString(Charsets.UTF_8).removePrefix("\uFEFF")
                val refObj = JSONObject(refText)
                if (refObj.optJSONArray("items") == null) {
                    throw IllegalArgumentException("Invalid reference JSON: missing items array")
                }
                refUpdated = gamePackManager.saveReferenceJson(pid, refText)
            }
        }

        return PackSyncResult(
            packId = pid,
            name = finalPack.name,
            action = action,
            oldVersion = oldVersion,
            newVersion = finalPack.meta.version,
            termsCount = finalPack.terms.size,
            entriesCount = finalPack.entries.size,
            mergeStats = mergeStats,
            referenceUpdated = refUpdated,
            sourceLabel = srcLabel,
        )
    }

    fun loadOfficialSnapshot(packId: String, gamePackManager: GamePackManager? = null): GamePack? {
        val pid = validatePackId(packId)
        val snapFile = snapshotFile(pid)
        if (snapFile != null && snapFile.isFile) {
            val parsed = runCatching {
                GZIPInputStream(FileInputStream(snapFile)).bufferedReader(Charsets.UTF_8).use { reader ->
                    GamePack.fromJson(pid, reader.readText())
                }
            }.getOrNull()
            if (parsed != null) return parsed
        }
        return gamePackManager?.getBuiltInPack(pid)
    }

    fun saveOfficialSnapshot(packId: String, pack: GamePack): File? {
        val pid = validatePackId(packId)
        val snapFile = snapshotFile(pid) ?: return null
        val parent = snapFile.parentFile ?: return null
        parent.mkdirs()
        val tmpFile = File(parent, "${snapFile.name}.tmp")
        val baos = ByteArrayOutputStream()
        GZIPOutputStream(baos).use { gz ->
            gz.write(pack.toJsonString().toByteArray(Charsets.UTF_8))
        }
        tmpFile.writeBytes(baos.toByteArray())
        if (!tmpFile.renameTo(snapFile)) {
            tmpFile.copyTo(snapFile, overwrite = true)
            tmpFile.delete()
        }
        return snapFile
    }

    private fun snapshotFile(packId: String): File? {
        val dir = storeDir ?: return null
        return File(File(dir, "snapshots"), "$packId.json.gz")
    }

    private fun downloadBytesWithFallback(
        source: String?,
        relPath: String,
        expectedSha256: String,
        preferredSourceKey: String,
        mirrors: List<String>,
        cancelFlag: AtomicBoolean? = null,
        onProgress: ((downloaded: Long, total: Long, sourceLabel: String) -> Unit)? = null,
        maxBytes: Long = MAX_PACK_BYTES,
    ): Triple<ByteArray, String, String> {
        if (cancelFlag?.get() == true) throw CancelledException()
        val candidates = buildCandidateUrls(
            source = source,
            relPath = relPath,
            preferredSourceKey = preferredSourceKey,
            mirrors = mirrors,
        )
        val expectedHash = expectedSha256.trim().lowercase()
        val byteLimit = maxBytes.coerceAtLeast(1024L)
        val errors = ArrayList<String>()

        for ((url, srcKey, srcLabel) in candidates) {
            if (cancelFlag?.get() == true) throw CancelledException()
            try {
                val req = Request.Builder()
                    .url(url)
                    .header("User-Agent", "Foxo-Android/${BuildConfig.VERSION_NAME}")
                    .header("Accept", "application/json, */*")
                    .get()
                    .build()
                client.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) {
                        throw RuntimeException("HTTP ${resp.code}")
                    }
                    val body = resp.body ?: throw RuntimeException("Empty response body")
                    val totalBytes = body.contentLength().coerceAtLeast(0L)
                    if (totalBytes > byteLimit) {
                        throw IllegalArgumentException("Response exceeds size limit ($totalBytes > $byteLimit bytes)")
                    }
                    val out = ByteArrayOutputStream()
                    val buf = ByteArray(16384)
                    var downloaded = 0L
                    body.byteStream().use { input ->
                        while (true) {
                            if (cancelFlag?.get() == true) throw CancelledException()
                            val n = input.read(buf)
                            if (n < 0) break
                            if (n == 0) continue
                            downloaded += n
                            if (downloaded > byteLimit) {
                                throw IllegalArgumentException("Downloaded payload exceeds size limit ($byteLimit bytes)")
                            }
                            out.write(buf, 0, n)
                            onProgress?.invoke(downloaded, totalBytes, srcLabel)
                        }
                    }
                    val bytes = out.toByteArray()
                    if (bytes.isEmpty()) {
                        throw IllegalArgumentException("Downloaded content is empty")
                    }
                    if (expectedHash.isNotEmpty()) {
                        val actual = sha256Hex(bytes)
                        if (actual != expectedHash) {
                            throw IllegalArgumentException(
                                "SHA-256 mismatch (expected ${expectedHash.take(12)}, actual ${actual.take(12)})"
                            )
                        }
                    }
                    return Triple(bytes, srcKey, srcLabel)
                }
            } catch (e: CancelledException) {
                throw e
            } catch (e: Exception) {
                errors.add("$srcLabel: ${e.message ?: e.javaClass.simpleName}")
            }
        }
        throw RuntimeException(errors.joinToString("; ").ifBlank { "All pack sources failed" })
    }

    class CancelledException : RuntimeException("Operation cancelled")

    companion object {
        const val PACKS_REPO = "miaoyu2233/Foxo-Packs"
        const val PACKS_REPO_BRANCH = "main"
        const val MAX_MANIFEST_BYTES = 2L * 1024L * 1024L
        const val MAX_PACK_BYTES = 20L * 1024L * 1024L

        fun fromContext(context: Context): PackStore {
            val dir = File(context.applicationContext.filesDir, "data/.pack_store")
            return PackStore(storeDir = dir)
        }

        fun validatePackId(packId: String): String {
            val pid = packId.trim()
            if (!PACK_ID_RE.matches(pid) || pid in RESERVED_PACK_IDS) {
                throw IllegalArgumentException("Invalid pack_id: $packId")
            }
            return pid
        }

        fun validateRelPath(relPath: String): String {
            val raw = relPath.trim()
            if (raw.isEmpty() || '\\' in raw || raw.startsWith("/") || "://" in raw) {
                throw IllegalArgumentException("Invalid relative path: $relPath")
            }
            if ('?' in raw || '#' in raw || raw.any { it.isWhitespace() || it.code < 32 }) {
                throw IllegalArgumentException("Relative path contains illegal characters: $relPath")
            }
            val low = raw.lowercase()
            if ("%2e" in low || "%2f" in low || "%5c" in low) {
                throw IllegalArgumentException("Relative path contains forbidden encoded segment: $relPath")
            }
            val uri = try {
                URI(raw)
            } catch (_: Exception) {
                throw IllegalArgumentException("Malformed relative path URI: $relPath")
            }
            if (!uri.scheme.isNullOrBlank() || !uri.host.isNullOrBlank()) {
                throw IllegalArgumentException("Relative path must not contain scheme or host: $relPath")
            }
            val parts = raw.split('/').filter { it.isNotEmpty() }
            if (parts.isEmpty() || parts.any { it == "." || it == ".." }) {
                throw IllegalArgumentException("Invalid path segments: $relPath")
            }
            return parts.joinToString("/")
        }

        fun normalizeGithubRepoSlug(repo: String?): String {
            var text = repo?.trim().orEmpty()
            if (text.isEmpty()) return ""
            if (text.startsWith("http://") || text.startsWith("https://")) {
                val uri = runCatching { URI(text) }.getOrNull() ?: return ""
                val host = uri.host?.lowercase().orEmpty()
                if (host != "github.com" && host != "www.github.com") return ""
                text = uri.path.orEmpty()
            } else if (text.lowercase().startsWith("github.com/")) {
                text = text.substring("github.com/".length)
            }
            text = text.trim().trim('/')
            if (text.endsWith(".git")) {
                text = text.dropLast(4)
            }
            val parts = text.split('/').filter { it.isNotEmpty() }
            if (parts.size != 2) return ""
            val owner = parts[0]
            val name = parts[1]
            if (owner == "." || owner == ".." || name == "." || name == "..") return ""
            if (!REPO_SEGMENT_RE.matches(owner) || !REPO_SEGMENT_RE.matches(name)) return ""
            return "$owner/$name"
        }

        fun normalizePackRepoSource(source: String?): Pair<String, String> {
            val raw = source?.trim().orEmpty()
            if (raw.isEmpty()) return "github" to PACKS_REPO
            if (raw.startsWith("http://") || raw.startsWith("https://")) {
                val uri = runCatching { URI(raw) }.getOrNull() ?: return "" to ""
                val host = uri.host?.lowercase().orEmpty()
                val path = uri.path.orEmpty().trim()
                if (host.isEmpty()) return "" to ""
                if ((host == "github.com" || host == "www.github.com") && !path.lowercase().endsWith(".json")) {
                    val slug = normalizeGithubRepoSlug(raw)
                    return if (slug.isNotEmpty()) "github" to slug else "" to ""
                }
                if (path.lowercase().endsWith(".json")) {
                    return "url" to raw
                }
                return "" to ""
            }
            val slug = normalizeGithubRepoSlug(raw)
            return if (slug.isNotEmpty()) "github" to slug else "" to ""
        }

        fun buildCandidateUrls(
            source: String? = null,
            relPath: String = MANIFEST_FILENAME,
            preferredSourceKey: String = "",
            mirrors: List<String> = FoxoUpdater.GITHUB_MIRRORS,
        ): List<Triple<String, String, String>> {
            val cleanRel = validateRelPath(relPath)
            val (kind, target) = normalizePackRepoSource(source)
            if (kind.isEmpty() || target.isEmpty()) {
                throw IllegalArgumentException("Invalid custom pack repository source")
            }

            val candidates = ArrayList<Triple<String, String, String>>()
            if (kind == "github") {
                val rawUrl = "https://raw.githubusercontent.com/$target/$PACKS_REPO_BRANCH/$cleanRel"
                val jsdelivrUrl = "https://cdn.jsdelivr.net/gh/$target@$PACKS_REPO_BRANCH/$cleanRel"
                candidates.add(Triple(rawUrl, "raw", "GitHub Raw"))
                candidates.add(Triple(jsdelivrUrl, "jsdelivr", "jsDelivr CDN"))
                for (m in mirrors) {
                    val prefix = m.trim()
                    if (prefix.isEmpty()) continue
                    candidates.add(
                        Triple(
                            FoxoUpdater.buildMirrorUrl(prefix, rawUrl),
                            "mirror:$prefix",
                            FoxoUpdater.mirrorSourceLabel(prefix),
                        )
                    )
                }
            } else {
                val hostLabel = runCatching { URI(target).host.orEmpty() }.getOrDefault("").ifBlank { "Custom" }
                val resolved = if (cleanRel == MANIFEST_FILENAME) {
                    target
                } else {
                    URI(target).resolve(cleanRel).toString()
                }
                candidates.add(Triple(resolved, "custom", hostLabel))
            }

            val pref = preferredSourceKey.trim()
            val reordered = if (pref.isNotEmpty()) {
                val matched = candidates.filter { it.second == pref }
                val others = candidates.filter { it.second != pref }
                if (matched.isNotEmpty()) matched + others else candidates
            } else {
                candidates
            }

            val seen = HashSet<String>()
            val unique = ArrayList<Triple<String, String, String>>(reordered.size)
            for (item in reordered) {
                if (seen.add(item.first)) {
                    unique.add(item)
                }
            }
            return unique
        }

        fun parseManifestJson(
            rawJson: String,
            fallbackRepo: String = "",
        ): Triple<String, String, List<RemotePackItem>> {
            val root = JSONObject(rawJson.removePrefix("\uFEFF"))
            val schemaVer = root.optInt("schema_version", 1)
            if (schemaVer != 1) {
                throw IllegalArgumentException("Unsupported manifest schema_version: $schemaVer")
            }
            val arr = root.optJSONArray("packs")
                ?: throw IllegalArgumentException("Manifest missing packs array")
            val packs = ArrayList<RemotePackItem>(arr.length())
            val seenIds = HashSet<String>()
            for (i in 0 until arr.length()) {
                val obj = arr.optJSONObject(i) ?: continue
                val pid = validatePackId(obj.optString("id", ""))
                if (!seenIds.add(pid)) continue
                val relPath = validateRelPath(obj.optString("path", "packs/$pid.json").ifBlank { "packs/$pid.json" })
                val refObj = obj.optJSONObject("reference")
                val ref = if (refObj != null) {
                    val rPath = refObj.optString("path", "").trim()
                    if (rPath.isNotEmpty()) {
                        RemotePackReference(
                            path = validateRelPath(rPath),
                            itemsCount = refObj.optInt("items_count", 0).coerceAtLeast(0),
                            sizeBytes = refObj.optLong("size_bytes", 0L).coerceAtLeast(0L),
                            sha256 = refObj.optString("sha256", "").trim().lowercase(),
                        )
                    } else null
                } else null

                packs.add(
                    RemotePackItem(
                        id = pid,
                        name = obj.optString("name", pid).trim().ifBlank { pid },
                        srcLang = obj.optString("src_lang", "ja").trim().ifBlank { "ja" },
                        destLang = obj.optString("dest_lang", "zh-CN").trim().ifBlank { "zh-CN" },
                        version = obj.optString("version", "1.0.0").trim().ifBlank { "1.0.0" },
                        updatedAt = obj.optString("updated_at", "").trim(),
                        archetype = obj.optString("archetype", "").trim(),
                        description = obj.optString("description", "").trim(),
                        changelog = obj.optString("changelog", "").trim(),
                        termsCount = obj.optInt("terms_count", 0).coerceAtLeast(0),
                        entriesCount = obj.optInt("entries_count", 0).coerceAtLeast(0),
                        path = relPath,
                        sizeBytes = obj.optLong("size_bytes", 0L).coerceAtLeast(0L),
                        sha256 = obj.optString("sha256", "").trim().lowercase(),
                        minAppVersion = obj.optString("min_app_version", "").trim(),
                        reference = ref,
                    )
                )
            }
            val repoStr = root.optString("repo", fallbackRepo).trim().ifBlank { fallbackRepo }
            val genAt = root.optString("generated_at", "").trim()
            return Triple(repoStr, genAt, packs)
        }

        fun validateRemotePack(pack: GamePack, expectedPackId: String) {
            validatePackId(expectedPackId)
            if (pack.meta.id.isNotBlank() && pack.meta.id != expectedPackId) {
                throw IllegalArgumentException("Pack meta.id (${pack.meta.id}) does not match $expectedPackId")
            }
        }

        fun computeUpdates(
            catalog: PackCatalogResult?,
            gamePackManager: GamePackManager,
        ): Map<String, RemotePackItem> {
            if (catalog == null || !catalog.success || catalog.packs.isEmpty()) return emptyMap()
            val updates = LinkedHashMap<String, RemotePackItem>()
            for (remote in catalog.packs) {
                val local = gamePackManager.getPack(remote.id) ?: continue
                val localVer = local.meta.version.ifBlank { "0.0.0" }
                if (FoxoUpdater.isNewerVersion(remote.version, localVer)) {
                    updates[remote.id] = remote
                }
            }
            return updates
        }

        private data class EntryContent(val dst: String, val category: String, val title: String)

        private fun entryContent(entry: GamePackEntry): EntryContent = EntryContent(
            dst = entry.dst.trim(),
            category = entry.category.trim().ifEmpty { "skill" },
            title = entry.title.trim(),
        )

        fun threeWayMergePack(
            localPack: GamePack,
            basePack: GamePack?,
            remotePack: GamePack,
        ): Pair<GamePack, PackMergeStats> {
            val pid = validatePackId(remotePack.packId.ifBlank { localPack.packId })
            val baseTerms = basePack?.terms ?: emptyMap()
            val localTerms = localPack.terms
            val remoteTerms = remotePack.terms

            var addedTerms = 0
            var updatedTerms = 0
            var removedTerms = 0
            var addedEntries = 0
            var updatedEntries = 0
            var removedEntries = 0
            var preservedCustomTerms = 0
            var preservedCustomEntries = 0

            val mergedTerms = LinkedHashMap<String, String>()
            for ((k, rVal) in remoteTerms) {
                val inBase = k in baseTerms
                val inLocal = k in localTerms
                when {
                    !inBase && !inLocal -> {
                        mergedTerms[k] = rVal
                        addedTerms++
                    }
                    !inBase && inLocal -> {
                        val lVal = localTerms.getValue(k)
                        mergedTerms[k] = lVal
                        if (lVal != rVal) preservedCustomTerms++
                    }
                    inBase && !inLocal -> {
                        preservedCustomTerms++
                    }
                    else -> {
                        val bVal = baseTerms.getValue(k)
                        val lVal = localTerms.getValue(k)
                        if (lVal == bVal) {
                            mergedTerms[k] = rVal
                            if (rVal != bVal) updatedTerms++
                        } else {
                            mergedTerms[k] = lVal
                            preservedCustomTerms++
                        }
                    }
                }
            }
            for ((k, lVal) in localTerms) {
                if (k in remoteTerms) continue
                if (k !in baseTerms) {
                    mergedTerms[k] = lVal
                    preservedCustomTerms++
                } else {
                    val bVal = baseTerms.getValue(k)
                    if (lVal == bVal) {
                        removedTerms++
                    } else {
                        mergedTerms[k] = lVal
                        preservedCustomTerms++
                    }
                }
            }

            fun indexEntries(items: List<GamePackEntry>): LinkedHashMap<String, GamePackEntry> {
                val map = LinkedHashMap<String, GamePackEntry>()
                for (e in items) {
                    val s = e.src.trim()
                    if (s.isNotEmpty() && !map.containsKey(s)) {
                        map[s] = e
                    }
                }
                return map
            }

            val baseEntries = indexEntries(basePack?.entries ?: emptyList())
            val localEntries = indexEntries(localPack.entries)
            val remoteEntries = indexEntries(remotePack.entries)
            val mergedEntries = ArrayList<GamePackEntry>()

            for ((src, rItem) in remoteEntries) {
                val rContent = entryContent(rItem)
                val inBase = src in baseEntries
                val inLocal = src in localEntries
                when {
                    !inBase && !inLocal -> {
                        mergedEntries.add(
                            GamePackEntry(
                                category = rContent.category,
                                title = rContent.title,
                                src = src,
                                dst = rContent.dst,
                                enabled = rItem.enabled,
                            )
                        )
                        addedEntries++
                    }
                    !inBase && inLocal -> {
                        val lItem = localEntries.getValue(src)
                        val lContent = entryContent(lItem)
                        mergedEntries.add(
                            GamePackEntry(
                                category = lContent.category,
                                title = lContent.title,
                                src = src,
                                dst = lContent.dst,
                                enabled = lItem.enabled,
                            )
                        )
                        if (lContent != rContent || !lItem.enabled) preservedCustomEntries++
                    }
                    inBase && !inLocal -> {
                        preservedCustomEntries++
                    }
                    else -> {
                        val bItem = baseEntries.getValue(src)
                        val lItem = localEntries.getValue(src)
                        val bContent = entryContent(bItem)
                        val lContent = entryContent(lItem)
                        if (lContent == bContent) {
                            mergedEntries.add(
                                GamePackEntry(
                                    category = rContent.category,
                                    title = rContent.title,
                                    src = src,
                                    dst = rContent.dst,
                                    enabled = lItem.enabled,
                                )
                            )
                            if (rContent != bContent) {
                                updatedEntries++
                            } else if (lItem.enabled != bItem.enabled) {
                                preservedCustomEntries++
                            }
                        } else {
                            mergedEntries.add(
                                GamePackEntry(
                                    category = lContent.category,
                                    title = lContent.title,
                                    src = src,
                                    dst = lContent.dst,
                                    enabled = lItem.enabled,
                                )
                            )
                            preservedCustomEntries++
                        }
                    }
                }
            }

            for ((src, lItem) in localEntries) {
                if (src in remoteEntries) continue
                val lContent = entryContent(lItem)
                if (src !in baseEntries) {
                    mergedEntries.add(
                        GamePackEntry(
                            category = lContent.category,
                            title = lContent.title,
                            src = src,
                            dst = lContent.dst,
                            enabled = lItem.enabled,
                        )
                    )
                    preservedCustomEntries++
                } else {
                    val bContent = entryContent(baseEntries.getValue(src))
                    if (lContent == bContent) {
                        removedEntries++
                    } else {
                        mergedEntries.add(
                            GamePackEntry(
                                category = lContent.category,
                                title = lContent.title,
                                src = src,
                                dst = lContent.dst,
                                enabled = lItem.enabled,
                            )
                        )
                        preservedCustomEntries++
                    }
                }
            }

            val mergedPack = GamePack(
                packId = pid,
                meta = remotePack.meta.copy(id = pid),
                termsMap = mergedTerms,
                entriesList = mergedEntries,
            )
            val stats = PackMergeStats(
                addedTerms = addedTerms,
                updatedTerms = updatedTerms,
                removedTerms = removedTerms,
                addedEntries = addedEntries,
                updatedEntries = updatedEntries,
                removedEntries = removedEntries,
                preservedCustomTerms = preservedCustomTerms,
                preservedCustomEntries = preservedCustomEntries,
            )
            return mergedPack to stats
        }

        fun sha256Hex(bytes: ByteArray): String {
            val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
            val sb = StringBuilder(digest.size * 2)
            for (b in digest) {
                val hex = (b.toInt() and 0xFF).toString(16)
                if (hex.length == 1) sb.append('0')
                sb.append(hex)
            }
            return sb.toString()
        }

        private fun atomicWriteBytes(destFile: File, bytes: ByteArray) {
            val parent = destFile.parentFile
            parent?.mkdirs()
            val tmpFile = File(parent, "${destFile.name}.tmp")
            FileOutputStream(tmpFile).use { it.write(bytes) }
            if (!tmpFile.renameTo(destFile)) {
                tmpFile.copyTo(destFile, overwrite = true)
                tmpFile.delete()
            }
        }
    }
}
