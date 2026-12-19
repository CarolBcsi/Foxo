package com.foxo.android.updater

import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.os.Build
import androidx.compose.runtime.Immutable
import androidx.core.content.FileProvider
import com.foxo.android.BuildConfig
import com.foxo.android.FoxoHttpClient
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import org.w3c.dom.Element
import org.w3c.dom.Node
import org.xml.sax.InputSource
import java.io.File
import java.io.FileOutputStream
import java.io.StringReader
import java.net.URI
import java.security.MessageDigest
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.zip.ZipFile
import javax.xml.parsers.DocumentBuilderFactory

enum class UpdateStatus {
    IDLE,
    CHECKING,
    UP_TO_DATE,
    UPDATE_AVAILABLE,
    DOWNLOADING,
    READY_TO_INSTALL,
    ERROR,
}

data class ReleaseAsset(
    val name: String,
    val downloadUrl: String,
    val size: Long,
)

@Immutable
data class UpdateInfo(
    val status: UpdateStatus,
    val currentVersion: String,
    val latestVersion: String = "",
    val hasUpdate: Boolean = false,
    val releaseTitle: String = "",
    val releaseNotes: String = "",
    val publishedAt: String = "",
    val releaseUrl: String = "",
    val assetName: String = "",
    val assetUrl: String = "",
    val assetSize: Long = 0L,
    val sourceLabel: String = "",
    val mirrorPrefix: String = "",
    val error: String = "",
)

@Immutable
data class UpdateUiState(
    val status: UpdateStatus = UpdateStatus.IDLE,
    val info: UpdateInfo? = null,
    val downloadedBytes: Long = 0L,
    val totalBytes: Long = 0L,
    val downloadedApkPath: String? = null,
    val errorMessage: String = "",
)

data class ParsedVersion(
    val coreNumbers: List<Int>,
    val releaseFlag: Int,
    val prerelease: String,
)

private sealed class PreToken : Comparable<PreToken> {
    data class Num(val value: Int) : PreToken() {
        override fun compareTo(other: PreToken): Int = when (other) {
            is Num -> value.compareTo(other.value)
            is Str -> -1
        }
    }

    data class Str(val value: String) : PreToken() {
        override fun compareTo(other: PreToken): Int = when (other) {
            is Num -> 1
            is Str -> value.compareTo(other.value)
        }
    }
}

class FoxoUpdater(
    private val client: OkHttpClient = FoxoHttpClient.baseClient.newBuilder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .followRedirects(true)
        .followSslRedirects(false)
        .build(),
) {

    fun checkForUpdates(
        currentVersion: String,
        fallbackNotes: String = defaultLocalReleaseNotes(zh = true),
    ): UpdateInfo {
        val cleanCur = currentVersion.trim().removePrefix("v").removePrefix("V").ifBlank { "0.0.0" }
        val apiUrl = "${GITHUB_API_BASE.trimEnd('/')}/repos/$GITHUB_REPO/releases/latest"

        var lastError = ""
        try {
            val req = Request.Builder()
                .url(apiUrl)
                .header("Accept", "application/vnd.github+json")
                .header("User-Agent", USER_AGENT)
                .get()
                .build()
            client.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (resp.isSuccessful && body.isNotBlank()) {
                    return parseGitHubReleaseJson(
                        rawJson = body,
                        currentVersion = cleanCur,
                        sourceLabel = "GitHub",
                        mirrorPrefix = "",
                        fallbackNotes = fallbackNotes,
                    )
                }
                lastError = "GitHub HTTP ${resp.code}"
            }
        } catch (e: Exception) {
            lastError = e.message?.trim().orEmpty().ifBlank { e.javaClass.simpleName }
        }

        val atomUrl = "${GITHUB_WEB_BASE.trimEnd('/')}/$GITHUB_REPO/releases.atom"
        for (mirror in GITHUB_MIRRORS) {
            val label = mirrorSourceLabel(mirror)
            // Prefer mirror GitHub JSON API so exact asset sizes and metadata stay intact; fall back to Atom feed.
            val mirrorApiUrl = buildMirrorUrl(mirror, apiUrl)
            try {
                val apiReq = Request.Builder()
                    .url(mirrorApiUrl)
                    .header("Accept", "application/vnd.github+json")
                    .header("User-Agent", USER_AGENT)
                    .get()
                    .build()
                client.newCall(apiReq).execute().use { resp ->
                    val body = resp.body?.string().orEmpty()
                    if (resp.isSuccessful && body.trimStart().startsWith("{")) {
                        return parseGitHubReleaseJson(
                            rawJson = body,
                            currentVersion = cleanCur,
                            sourceLabel = label,
                            mirrorPrefix = mirror,
                            fallbackNotes = fallbackNotes,
                        )
                    }
                    lastError = "$label API HTTP ${resp.code}"
                }
            } catch (e: Exception) {
                lastError = "$label: ${e.message?.trim().orEmpty().ifBlank { e.javaClass.simpleName }}"
            }

            val targetUrl = buildMirrorUrl(mirror, atomUrl)
            try {
                val req = Request.Builder()
                    .url(targetUrl)
                    .header("User-Agent", USER_AGENT)
                    .get()
                    .build()
                client.newCall(req).execute().use { resp ->
                    val body = resp.body?.string().orEmpty()
                    if (resp.isSuccessful && body.isNotBlank()) {
                        return parseReleasesAtomXml(
                            atomXml = body,
                            currentVersion = cleanCur,
                            sourceLabel = label,
                            mirrorPrefix = mirror,
                            fallbackNotes = fallbackNotes,
                        )
                    }
                    lastError = "$label HTTP ${resp.code}"
                }
            } catch (e: Exception) {
                lastError = "$label: ${e.message?.trim().orEmpty().ifBlank { e.javaClass.simpleName }}"
            }
        }

        return UpdateInfo(
            status = UpdateStatus.ERROR,
            currentVersion = cleanCur,
            releaseNotes = fallbackNotes,
            error = lastError.ifBlank { "Network error" },
        )
    }

    fun downloadApk(
        info: UpdateInfo,
        targetDir: File,
        cancelFlag: AtomicBoolean,
        onProgress: (downloadedBytes: Long, totalBytes: Long) -> Unit,
    ): Result<File> {
        val rawUrl = info.assetUrl.trim()
        if (rawUrl.isBlank()) {
            return Result.failure(IllegalArgumentException("No APK download URL"))
        }
        val candidates = buildCandidateDownloadUrls(rawUrl, info.mirrorPrefix)
        targetDir.mkdirs()
        cleanUpdateDir(targetDir)

        val rawName = info.assetName.trim().ifBlank { DEFAULT_ANDROID_ASSET_NAME }
        val safeName = rawName.replace(Regex("""[^a-zA-Z0-9._-]"""), "_")
            .let { if (it.endsWith(".apk", ignoreCase = true)) it else "$it.apk" }
        val finalFile = File(targetDir, safeName)
        val partFile = File(targetDir, "$safeName.part")

        var lastException: Throwable? = null
        for (candidateUrl in candidates) {
            if (cancelFlag.get()) {
                partFile.delete()
                return Result.failure(CancelledException())
            }
            val downloadClient = client.newBuilder()
                .readTimeout(60, TimeUnit.SECONDS)
                .build()
            try {
                val req = Request.Builder()
                    .url(candidateUrl)
                    .header("User-Agent", USER_AGENT)
                    .get()
                    .build()
                val call = downloadClient.newCall(req)
                call.execute().use { resp ->
                    if (!resp.isSuccessful) {
                        throw IllegalStateException("HTTP ${resp.code}")
                    }
                    val body = resp.body ?: throw IllegalStateException("Empty response body")
                    val totalBytes = body.contentLength().let { len ->
                        when {
                            len > 0L -> len
                            info.assetSize > 0L -> info.assetSize
                            else -> -1L
                        }
                    }
                    var downloaded = 0L
                    var lastReportMs = 0L
                    partFile.delete()
                    body.byteStream().use { input ->
                        FileOutputStream(partFile).use { output ->
                            val buf = ByteArray(16 * 1024)
                            while (true) {
                                if (cancelFlag.get()) {
                                    call.cancel()
                                    throw CancelledException()
                                }
                                val read = input.read(buf)
                                if (read < 0) break
                                output.write(buf, 0, read)
                                downloaded += read
                                val now = System.currentTimeMillis()
                                if (now - lastReportMs >= 150L) {
                                    lastReportMs = now
                                    onProgress(downloaded, totalBytes)
                                }
                            }
                            output.flush()
                        }
                    }
                    onProgress(downloaded, totalBytes)
                    if (!verifyApkZipIntegrity(partFile)) {
                        partFile.delete()
                        throw IllegalStateException("Invalid APK archive")
                    }
                    if (finalFile.exists()) finalFile.delete()
                    if (!partFile.renameTo(finalFile)) {
                        partFile.copyTo(finalFile, overwrite = true)
                        partFile.delete()
                    }
                    return Result.success(finalFile)
                }
            } catch (e: CancelledException) {
                partFile.delete()
                return Result.failure(e)
            } catch (e: Exception) {
                partFile.delete()
                lastException = e
            }
        }
        return Result.failure(lastException ?: IllegalStateException("Download failed"))
    }

    fun buildInstallIntent(context: Context, apkFile: File): Intent {
        val uri = FileProvider.getUriForFile(
            context,
            "${context.packageName}.fileprovider",
            apkFile,
        )
        return Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
    }

    private fun cleanUpdateDir(targetDir: File) {
        targetDir.listFiles()?.forEach { f ->
            if (f.isFile && (f.name.endsWith(".apk", true) || f.name.endsWith(".part", true))) {
                runCatching { f.delete() }
            }
        }
    }

    class CancelledException : Exception("Download cancelled")

    companion object {
        const val GITHUB_REPO = "miaoyu2233/Foxo"
        const val GITHUB_API_BASE = "https://api.github.com"
        const val GITHUB_WEB_BASE = "https://github.com"
        const val DEFAULT_ANDROID_ASSET_NAME = "Foxo-android-arm64.apk"
        private const val USER_AGENT = "Foxo-Android-Updater"

        val GITHUB_MIRRORS: List<String> = listOf(
            "https://gh-proxy.com/",
            "https://ghfast.top/",
            "https://ghproxy.net/",
        )

        private val VERSION_SPLIT_RE = Regex("""[^0-9A-Za-z]+""")
        private val CORE_SEG_RE = Regex("""^(\d+)(.*)$""")
        private val HTML_TAG_RE = Regex("""<[^>]+>""")
        private val HTML_BR_RE = Regex("""<\s*br\s*/?\s*>""", RegexOption.IGNORE_CASE)
        private val HTML_BLOCK_END_RE = Regex("""</\s*(p|li|div|h\d)\s*>""", RegexOption.IGNORE_CASE)

        fun defaultLocalReleaseNotes(zh: Boolean, versionName: String = BuildConfig.VERSION_NAME): String {
            val ver = versionName.trim().removePrefix("v").removePrefix("V").ifBlank { BuildConfig.VERSION_NAME }
            return if (zh) {
                "Foxo v$ver：\n" +
                    "- 新增在线词库商店（miaoyu2233/Foxo-Packs）、三方智能合并与官方词库 AI 补全自动派生个人副本，词库页统一为「已安装 / 在线词库 / 制作词库」。\n" +
                    "- 新增软件内 AI 制作与增量更新专属词库功能（支持阿里云百炼与 DeepSeek 官方联网搜索）。\n" +
                    "- 安全与稳定性加固：API Key 改用 Android Keystore AES-256-GCM 加密、默认禁用非本地明文 HTTP、更新包校验包名与签名指纹并加固旋转与并发释放。\n" +
                    "- 同步优化横排密集日文工具栏与右对齐菜单 OCR 拆框及对齐算法，全端统一固定「浅暖杏」极简扁平主题。"
            } else {
                "Foxo v$ver:\n" +
                    "- Added Online Pack Store (miaoyu2233/Foxo-Packs) with 3-way smart merge and automatic personal-fork creation when AI-completing official packs.\n" +
                    "- Added in-app AI game pack builder and incremental updater (Bailian Qwen and DeepSeek official web search).\n" +
                    "- Security & stability hardening: Android Keystore AES-256-GCM API key encryption, HTTPS-only policy for remote hosts, APK package/signature verification, and rotation/concurrency fixes.\n" +
                    "- Synced dense horizontal toolbar and right-aligned menu OCR splitting/alignment fixes, with unified Light Warm Apricot flat UI across PC and Android."
            }
        }

        fun parseVersion(versionStr: String?): ParsedVersion {
            var raw = (versionStr ?: "").trim()
            if (raw.startsWith("v", ignoreCase = true)) {
                raw = raw.substring(1).trim()
            }
            raw = raw.substringBefore('+').trim()
            if (raw.isEmpty()) {
                return ParsedVersion(listOf(0), 0, "")
            }
            val dashIdx = raw.indexOf('-')
            val corePart = if (dashIdx >= 0) raw.substring(0, dashIdx) else raw
            var prePart = if (dashIdx >= 0) raw.substring(dashIdx + 1) else ""

            val nums = ArrayList<Int>()
            for (rawSeg in corePart.split('.')) {
                val seg = rawSeg.trim()
                if (seg.isEmpty()) {
                    nums.add(0)
                    continue
                }
                val m = CORE_SEG_RE.matchEntire(seg)
                if (m != null) {
                    nums.add(m.groupValues[1].toIntOrNull() ?: 0)
                    val tail = m.groupValues[2].trim()
                    if (tail.isNotEmpty() && prePart.isEmpty()) {
                        prePart = tail
                    }
                } else {
                    nums.add(0)
                }
            }
            if (nums.isEmpty()) nums.add(0)
            while (nums.size > 1 && nums.last() == 0) {
                nums.removeAt(nums.size - 1)
            }
            val releaseFlag = if (prePart.isEmpty()) 1 else 0
            return ParsedVersion(nums, releaseFlag, prePart)
        }

        private fun parsePrereleaseTokens(prerelease: String): List<PreToken> {
            if (prerelease.isBlank()) return emptyList()
            return VERSION_SPLIT_RE.split(prerelease.lowercase())
                .filter { it.isNotEmpty() }
                .map { part ->
                    val num = part.toIntOrNull()
                    if (num != null) PreToken.Num(num) else PreToken.Str(part)
                }
        }

        fun compareVersions(a: String?, b: String?): Int {
            val pa = parseVersion(a)
            val pb = parseVersion(b)
            val maxLen = maxOf(pa.coreNumbers.size, pb.coreNumbers.size)
            for (i in 0 until maxLen) {
                val va = pa.coreNumbers.getOrElse(i) { 0 }
                val vb = pb.coreNumbers.getOrElse(i) { 0 }
                if (va != vb) return va.compareTo(vb)
            }
            if (pa.releaseFlag != pb.releaseFlag) {
                return pa.releaseFlag.compareTo(pb.releaseFlag)
            }
            val ta = parsePrereleaseTokens(pa.prerelease)
            val tb = parsePrereleaseTokens(pb.prerelease)
            val minPre = minOf(ta.size, tb.size)
            for (i in 0 until minPre) {
                val cmp = ta[i].compareTo(tb[i])
                if (cmp != 0) return cmp
            }
            return ta.size.compareTo(tb.size)
        }

        fun isNewerVersion(latest: String?, current: String?): Boolean {
            return compareVersions(latest, current) > 0
        }

        fun buildMirrorUrl(mirrorPrefix: String, targetUrl: String): String {
            val target = targetUrl.trim()
            val prefix = mirrorPrefix.trim()
            if (prefix.isEmpty() || target.isEmpty()) return target
            val normPrefix = prefix.trimEnd('/') + "/"
            if (target.startsWith(normPrefix)) return target
            return normPrefix + target.trimStart('/')
        }

        fun buildCandidateDownloadUrls(assetUrl: String, preferredMirrorPrefix: String = ""): List<String> {
            val urls = LinkedHashSet<String>()
            val cleanPreferred = preferredMirrorPrefix.trim()
            if (cleanPreferred.isNotEmpty()) {
                urls.add(buildMirrorUrl(cleanPreferred, assetUrl))
                for (m in GITHUB_MIRRORS) {
                    urls.add(buildMirrorUrl(m, assetUrl))
                }
                urls.add(assetUrl)
            } else {
                urls.add(assetUrl)
                for (m in GITHUB_MIRRORS) {
                    urls.add(buildMirrorUrl(m, assetUrl))
                }
            }
            return urls.toList()
        }

        fun mirrorSourceLabel(mirrorPrefix: String): String {
            val host = runCatching { URI(mirrorPrefix).host.orEmpty() }.getOrDefault("")
                .ifBlank { mirrorPrefix.trim().trim('/') }
            return host
        }

        fun selectAndroidReleaseAsset(assets: List<ReleaseAsset>): ReleaseAsset? {
            val apks = assets.filter { asset ->
                asset.name.trim().endsWith(".apk", ignoreCase = true) &&
                    asset.downloadUrl.isNotBlank()
            }
            if (apks.isEmpty()) return null
            return apks.sortedWith(
                compareBy<ReleaseAsset>(
                    { asset ->
                        val lower = asset.name.trim().lowercase()
                        when {
                            lower == DEFAULT_ANDROID_ASSET_NAME.lowercase() -> 0
                            lower.contains("foxo") && lower.contains("arm64") -> 1
                            lower.contains("foxo") && lower.contains("android") -> 2
                            lower.contains("foxo") -> 3
                            else -> 4
                        }
                    },
                    { it.name.length },
                )
            ).first()
        }

        fun stripHtml(text: String?): String {
            if (text.isNullOrBlank()) return ""
            var s = HTML_BR_RE.replace(text, "\n")
            s = HTML_BLOCK_END_RE.replace(s, "\n")
            s = HTML_TAG_RE.replace(s, "")
            s = s.replace("&amp;", "&")
                .replace("&lt;", "<")
                .replace("&gt;", ">")
                .replace("&quot;", "\"")
                .replace("&#39;", "'")
                .replace("&nbsp;", " ")
            return s.lines().joinToString("\n") { it.trimEnd() }.trim()
        }

        fun parseGitHubReleaseJson(
            rawJson: String,
            currentVersion: String,
            sourceLabel: String = "GitHub",
            mirrorPrefix: String = "",
            fallbackNotes: String = "",
        ): UpdateInfo {
            val obj = JSONObject(rawJson)
            val tag = obj.optString("tag_name", "").trim()
            if (tag.isEmpty()) {
                throw IllegalArgumentException("Release JSON missing tag_name")
            }
            val latestVer = tag.trimStart('v', 'V').trim().ifBlank { tag }
            val hasUpdate = isNewerVersion(latestVer, currentVersion)
            val title = obj.optString("name", "").trim().ifBlank { tag }
            val notes = obj.optString("body", "").trim().ifBlank { fallbackNotes }
            val publishedAt = obj.optString("published_at", "").trim()
                .ifBlank { obj.optString("created_at", "").trim() }
            val defaultRelUrl = "${GITHUB_WEB_BASE.trimEnd('/')}/$GITHUB_REPO/releases/tag/$tag"
            val relUrl = sanitizeHttpUrl(obj.optString("html_url", "").trim(), fallback = defaultRelUrl)

            val assetsArr: JSONArray = obj.optJSONArray("assets") ?: JSONArray()
            val assets = ArrayList<ReleaseAsset>(assetsArr.length())
            for (i in 0 until assetsArr.length()) {
                val item = assetsArr.optJSONObject(i) ?: continue
                val name = item.optString("name", "").trim()
                val dl = sanitizeHttpUrl(item.optString("browser_download_url", "").trim())
                val sz = item.optLong("size", 0L).coerceAtLeast(0L)
                if (name.isNotEmpty() && dl.isNotEmpty()) {
                    assets.add(ReleaseAsset(name, dl, sz))
                }
            }
            val best = selectAndroidReleaseAsset(assets)
            return UpdateInfo(
                status = if (hasUpdate) UpdateStatus.UPDATE_AVAILABLE else UpdateStatus.UP_TO_DATE,
                currentVersion = currentVersion,
                latestVersion = latestVer,
                hasUpdate = hasUpdate,
                releaseTitle = title,
                releaseNotes = notes,
                publishedAt = publishedAt,
                releaseUrl = relUrl,
                assetName = best?.name.orEmpty(),
                assetUrl = best?.downloadUrl.orEmpty(),
                assetSize = best?.size ?: 0L,
                sourceLabel = sourceLabel,
                mirrorPrefix = mirrorPrefix,
            )
        }

        fun parseReleasesAtomXml(
            atomXml: String,
            currentVersion: String,
            sourceLabel: String,
            mirrorPrefix: String,
            fallbackNotes: String = "",
        ): UpdateInfo {
            val factory = DocumentBuilderFactory.newInstance().apply {
                isNamespaceAware = true
                runCatching { setFeature("http://apache.org/xml/features/disallow-doctype-decl", true) }
            }
            val doc = factory.newDocumentBuilder().parse(InputSource(StringReader(atomXml)))
            val entries = doc.getElementsByTagNameNS("*", "entry")
            val entry = (if (entries.length > 0) entries.item(0) else doc.getElementsByTagName("entry").item(0))
                as? Element
                ?: throw IllegalArgumentException("releases.atom contains no entry")

            val linkEl = findChildElement(entry, "link")
            val linkHref = linkEl?.getAttribute("href")?.trim().orEmpty()
            val idText = findChildElement(entry, "id")?.textContent?.trim().orEmpty()

            var tag = ""
            for (candidate in listOf(linkHref, idText)) {
                if ("/releases/tag/" in candidate) {
                    tag = candidate.substringAfterLast("/releases/tag/").substringBefore('?').trim('/')
                    break
                }
                if ('/' in candidate) {
                    val tail = candidate.trimEnd('/').substringAfterLast('/')
                    if (tail.isNotEmpty()) {
                        tag = tail
                        break
                    }
                }
            }
            if (tag.isEmpty()) {
                throw IllegalArgumentException("releases.atom entry missing version tag")
            }

            val title = findChildElement(entry, "title")?.textContent?.trim().orEmpty().ifBlank { tag }
            val updated = findChildElement(entry, "updated")?.textContent?.trim().orEmpty()
            val rawContent = findChildElement(entry, "content")?.textContent.orEmpty()
            val notes = stripHtml(rawContent).ifBlank { fallbackNotes }

            val latestVer = tag.trimStart('v', 'V').trim().ifBlank { tag }
            val hasUpdate = isNewerVersion(latestVer, currentVersion)
            val defaultRelUrl = "${GITHUB_WEB_BASE.trimEnd('/')}/$GITHUB_REPO/releases/tag/$tag"
            val relUrl = sanitizeHttpUrl(linkHref, fallback = defaultRelUrl)
            val assetUrl = "${GITHUB_WEB_BASE.trimEnd('/')}/$GITHUB_REPO/releases/download/$tag/$DEFAULT_ANDROID_ASSET_NAME"

            return UpdateInfo(
                status = if (hasUpdate) UpdateStatus.UPDATE_AVAILABLE else UpdateStatus.UP_TO_DATE,
                currentVersion = currentVersion,
                latestVersion = latestVer,
                hasUpdate = hasUpdate,
                releaseTitle = title,
                releaseNotes = notes,
                publishedAt = updated,
                releaseUrl = relUrl,
                assetName = DEFAULT_ANDROID_ASSET_NAME,
                assetUrl = assetUrl,
                assetSize = 0L,
                sourceLabel = sourceLabel,
                mirrorPrefix = mirrorPrefix,
            )
        }

        private fun findChildElement(parent: Element, localName: String): Element? {
            val children = parent.childNodes
            for (i in 0 until children.length) {
                val node = children.item(i)
                if (node.nodeType == Node.ELEMENT_NODE) {
                    val el = node as Element
                    val name = el.localName ?: el.tagName.substringAfter(':')
                    if (name == localName) return el
                }
            }
            return null
        }

        fun sanitizeHttpUrl(url: String?, fallback: String = ""): String {
            val raw = url?.trim().orEmpty()
            if (raw.isNotEmpty()) {
                val uri = runCatching { URI(raw) }.getOrNull()
                val scheme = uri?.scheme?.lowercase().orEmpty()
                if ((scheme == "https" || scheme == "http") && !uri?.host.isNullOrBlank()) {
                    return raw
                }
            }
            return fallback
        }

        fun verifyApkZipIntegrity(file: File): Boolean {
            if (!file.isFile || file.length() < 1024L) return false
            return try {
                ZipFile(file).use { zip ->
                    zip.getEntry("AndroidManifest.xml") != null
                }
            } catch (_: Exception) {
                false
            }
        }

        fun signaturesMatch(installedDigests: Set<String>, apkDigests: Set<String>): Boolean {
            if (installedDigests.isEmpty() || apkDigests.isEmpty()) return false
            return installedDigests.any { it in apkDigests }
        }

        fun verifyApkPackageAndSignature(context: Context, apkFile: File): Boolean {
            if (!verifyApkZipIntegrity(apkFile)) return false
            return try {
                val pm = context.packageManager
                val flags = PackageManager.GET_SIGNING_CERTIFICATES
                val installedInfo: PackageInfo = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                    pm.getPackageInfo(context.packageName, PackageManager.PackageInfoFlags.of(flags.toLong()))
                } else {
                    @Suppress("DEPRECATION")
                    pm.getPackageInfo(context.packageName, flags)
                }
                val archiveInfo: PackageInfo = (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                    pm.getPackageArchiveInfo(apkFile.absolutePath, PackageManager.PackageInfoFlags.of(flags.toLong()))
                } else {
                    @Suppress("DEPRECATION")
                    pm.getPackageArchiveInfo(apkFile.absolutePath, flags)
                }) ?: return false

                if (archiveInfo.packageName != context.packageName) {
                    return false
                }
                val installedDigests = extractSigningDigests(installedInfo)
                val apkDigests = extractSigningDigests(archiveInfo)
                signaturesMatch(installedDigests, apkDigests)
            } catch (_: Exception) {
                false
            }
        }

        private fun extractSigningDigests(info: PackageInfo): Set<String> {
            val signingInfo = info.signingInfo ?: return emptySet()
            val sigs = if (signingInfo.hasMultipleSigners()) {
                signingInfo.apkContentsSigners
            } else {
                signingInfo.signingCertificateHistory
            } ?: return emptySet()
            val out = HashSet<String>(sigs.size)
            for (sig in sigs) {
                val bytes = sig.toByteArray()
                val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
                val sb = StringBuilder(digest.size * 2)
                for (b in digest) {
                    val v = b.toInt() and 0xFF
                    if (v < 16) sb.append('0')
                    sb.append(v.toString(16))
                }
                out.add(sb.toString())
            }
            return out
        }
    }
}
