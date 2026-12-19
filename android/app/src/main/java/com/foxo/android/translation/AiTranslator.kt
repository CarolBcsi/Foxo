package com.foxo.android.translation

import com.foxo.android.FoxoHttpClient
import com.foxo.android.config.FoxoSettings
import okhttp3.Call
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.net.URI
import java.text.Normalizer
import java.util.Collections
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.random.Random

data class AiLatencyMetrics(
    val model: String = "",
    val ttftMs: Int? = null,
    val totalMs: Int? = null,
    val outputTokens: Int = 0,
    val tokensPerSec: Double? = null,
    val tokensEstimated: Boolean = true,
    val isStream: Boolean = true,
    val timestampMs: Long = 0L,
)

data class AiChunkStrategy(
    val turboMode: Boolean,
    val chunkSize: Int,
    val longTextLen: Int,
    val maxConcurrency: Int,
)

data class IndexedText(
    val origIndex: Int,
    val text: String,
)

data class AiChunkResult(
    val translations: Map<Int, String>,
    val error: String = "",
    val metrics: AiLatencyMetrics? = null,
)

class CancelToken {
    private val cancelled = AtomicBoolean(false)
    private val calls = Collections.newSetFromMap(ConcurrentHashMap<Call, Boolean>())

    fun isCancelled(): Boolean = cancelled.get()

    fun cancel() {
        cancelled.set(true)
        for (call in calls.toList()) {
            try {
                call.cancel()
            } catch (_: Exception) {
            }
        }
        calls.clear()
    }

    internal fun register(call: Call) {
        if (cancelled.get()) {
            try {
                call.cancel()
            } catch (_: Exception) {
            }
            return
        }
        calls.add(call)
        if (cancelled.get()) {
            calls.remove(call)
            try {
                call.cancel()
            } catch (_: Exception) {
            }
        }
    }

    internal fun unregister(call: Call) {
        calls.remove(call)
    }

    fun sleepCancelable(delayMs: Long): Boolean {
        val step = 25L
        var remaining = delayMs
        while (remaining > 0L) {
            if (cancelled.get()) return true
            val chunk = min(step, remaining)
            try {
                Thread.sleep(chunk)
            } catch (_: InterruptedException) {
                return true
            }
            remaining -= chunk
        }
        return cancelled.get()
    }
}

object GlossaryScanner {
    private val RE_KANA_IN_KEY = Regex("""[\u3040-\u309F\u30A0-\u30FF\uFF65-\uFF9F]""")
    private val LOOKALIKE_MAP = mapOf(
        '二' to 'ニ',
        '一' to 'ー',
        '力' to 'カ',
        '口' to 'ロ',
        '工' to 'エ',
        '夕' to 'タ',
        '卜' to 'ト',
        '三' to 'ミ',
    )

    private val asciiReLock = Any()
    private val asciiReCache = object : LinkedHashMap<List<String>, Regex>(16, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<List<String>, Regex>?): Boolean {
            return size > 16
        }
    }

    fun normalizeJaGlossaryScan(text: String?): String {
        if (text.isNullOrEmpty()) return ""
        val decomposed = Normalizer.normalize(text, Normalizer.Form.NFD)
        val noDakuten = StringBuilder(decomposed.length)
        for (ch in decomposed) {
            if (ch != '\u3099' && ch != '\u309A') {
                noDakuten.append(ch)
            }
        }
        val nfc = Normalizer.normalize(noDakuten.toString(), Normalizer.Form.NFC)
        val out = StringBuilder(nfc.length)
        for (ch in nfc) {
            out.append(LOOKALIKE_MAP[ch] ?: ch)
        }
        return out.toString()
    }

    private fun getAsciiGlossaryRegex(keysSortedLongestFirst: List<String>): Regex? {
        if (keysSortedLongestFirst.isEmpty()) return null
        synchronized(asciiReLock) {
            asciiReCache[keysSortedLongestFirst]?.let { return it }
        }
        val pattern = "(?<![a-z0-9_])(?:" +
            keysSortedLongestFirst.joinToString("|") { Regex.escape(it) } +
            ")(?![a-z0-9_])"
        val compiled = Regex(pattern)
        synchronized(asciiReLock) {
            asciiReCache[keysSortedLongestFirst] = compiled
        }
        return compiled
    }

    fun getRelevantGlossary(
        sourceTexts: List<String>,
        termPool: Map<String, String>,
        maxItems: Int = 40,
    ): List<Pair<String, String>> {
        if (sourceTexts.isEmpty() || termPool.isEmpty()) return emptyList()
        val haystack = sourceTexts.filter { it.isNotEmpty() }.joinToString("\n")
        if (haystack.isEmpty()) return emptyList()
        val haystackLow = haystack.lowercase()
        var normHaystack: String? = null

        val matched = ArrayList<Pair<String, String>>()
        val asciiMap = LinkedHashMap<String, Pair<String, String>>()

        for ((kRaw, vRaw) in termPool) {
            if (kRaw.isBlank() || vRaw.isBlank()) continue
            val isAscii = kRaw.all { it.code < 128 }
            if (isAscii) {
                val kLow = kRaw.lowercase()
                if (kLow.isNotEmpty() && !asciiMap.containsKey(kLow)) {
                    asciiMap[kLow] = kRaw to vRaw
                }
            } else if (haystack.contains(kRaw)) {
                matched.add(kRaw to vRaw)
            } else {
                val isKanaTerm = (kRaw.length >= 3 && RE_KANA_IN_KEY.containsMatchIn(kRaw)) ||
                    (kRaw.length >= 2 && kRaw.all { it in '\u30A0'..'\u30FF' })
                if (isKanaTerm) {
                    if (normHaystack == null) {
                        normHaystack = normalizeJaGlossaryScan(haystack)
                    }
                    val normK = normalizeJaGlossaryScan(kRaw)
                    if (normK.isNotEmpty() && normHaystack.contains(normK)) {
                        matched.add(kRaw to vRaw)
                    }
                }
            }
        }

        if (asciiMap.isNotEmpty()) {
            val keysTuple = asciiMap.keys.sortedWith(compareByDescending<String> { it.length }.thenBy { it })
            val asciiRe = getAsciiGlossaryRegex(keysTuple)
            if (asciiRe != null) {
                val seenAscii = HashSet<String>()
                for (m in asciiRe.findAll(haystackLow)) {
                    val mk = m.value
                    if (seenAscii.add(mk)) {
                        asciiMap[mk]?.let { matched.add(it) }
                    }
                }
            }
        }

        val capped = if (matched.size > maxItems) {
            matched.sortedWith(compareByDescending<Pair<String, String>> { it.first.length }.thenBy { it.first })
                .take(maxItems)
        } else {
            matched
        }
        return capped.sortedBy { it.first }
    }
}

class IncrementalJsonPairExtractor {
    private enum class State {
        SEEK,
        EXPECT_KEY,
        EXPECT_COLON,
        EXPECT_VAL,
        EXPECT_COMMA,
        SKIP_NESTED,
        SKIP_SCALAR,
        DONE,
    }

    private var started = false
    private var state = State.SEEK
    private var inStr = false
    private var strEscape = false
    private var strTargetKey = true
    private val strBuf = StringBuilder()
    private var curKey: String? = null
    private var skipDepth = 0
    private var skipInStr = false
    private var skipEscape = false

    fun feed(text: String?): List<Pair<String, String>> {
        if (text.isNullOrEmpty() || state == State.DONE) return emptyList()
        val pairs = ArrayList<Pair<String, String>>()

        for (ch in text) {
            if (!started) {
                if (ch == '{') {
                    started = true
                    state = State.EXPECT_KEY
                }
                continue
            }
            if (state == State.DONE) break

            if (inStr) {
                strBuf.append(ch)
                if (strEscape) {
                    strEscape = false
                } else if (ch == '\\') {
                    strEscape = true
                } else if (ch == '"') {
                    inStr = false
                    val rawLit = strBuf.toString()
                    strBuf.setLength(0)
                    val decoded = decodeJsonStringLiteral(rawLit)
                    if (strTargetKey) {
                        curKey = decoded
                        state = State.EXPECT_COLON
                    } else {
                        curKey?.let { k -> pairs.add(k to decoded) }
                        curKey = null
                        state = State.EXPECT_COMMA
                    }
                }
                continue
            }

            if (state == State.SKIP_NESTED) {
                if (skipInStr) {
                    if (skipEscape) {
                        skipEscape = false
                    } else if (ch == '\\') {
                        skipEscape = true
                    } else if (ch == '"') {
                        skipInStr = false
                    }
                } else {
                    when (ch) {
                        '"' -> {
                            skipInStr = true
                            skipEscape = false
                        }
                        '{', '[' -> skipDepth++
                        '}', ']' -> {
                            skipDepth--
                            if (skipDepth <= 0) {
                                curKey = null
                                state = State.EXPECT_COMMA
                            }
                        }
                    }
                }
                continue
            }

            if (state == State.SKIP_SCALAR) {
                if (ch == ',') {
                    curKey = null
                    state = State.EXPECT_KEY
                } else if (ch == '}') {
                    curKey = null
                    state = State.DONE
                }
                continue
            }

            if (ch.isWhitespace()) continue

            when (state) {
                State.EXPECT_KEY -> {
                    when (ch) {
                        '"' -> {
                            inStr = true
                            strEscape = false
                            strTargetKey = true
                            strBuf.setLength(0)
                            strBuf.append('"')
                        }
                        ',' -> {}
                        '}' -> state = State.DONE
                        '{', '[' -> {
                            skipDepth = 1
                            skipInStr = false
                            skipEscape = false
                            state = State.SKIP_NESTED
                        }
                    }
                }
                State.EXPECT_COLON -> {
                    when (ch) {
                        ':' -> state = State.EXPECT_VAL
                        '}' -> {
                            curKey = null
                            state = State.DONE
                        }
                        ',' -> {
                            curKey = null
                            state = State.EXPECT_KEY
                        }
                    }
                }
                State.EXPECT_VAL -> {
                    when (ch) {
                        '"' -> {
                            inStr = true
                            strEscape = false
                            strTargetKey = false
                            strBuf.setLength(0)
                            strBuf.append('"')
                        }
                        '{', '[' -> {
                            skipDepth = 1
                            skipInStr = false
                            skipEscape = false
                            state = State.SKIP_NESTED
                        }
                        '}' -> {
                            curKey = null
                            state = State.DONE
                        }
                        ',' -> {
                            curKey = null
                            state = State.EXPECT_KEY
                        }
                        else -> state = State.SKIP_SCALAR
                    }
                }
                State.EXPECT_COMMA -> {
                    when (ch) {
                        ',' -> state = State.EXPECT_KEY
                        '}' -> state = State.DONE
                        '"' -> {
                            inStr = true
                            strEscape = false
                            strTargetKey = true
                            strBuf.setLength(0)
                            strBuf.append('"')
                        }
                    }
                }
                else -> {}
            }
        }
        return pairs
    }

    private fun decodeJsonStringLiteral(rawLit: String): String {
        return try {
            JSONArray("[$rawLit]").getString(0)
        } catch (_: Exception) {
            if (rawLit.length >= 2) rawLit.substring(1, rawLit.length - 1) else rawLit
        }
    }
}

object AiPromptBuilder {
    private val LANG_NAME_MAP = mapOf(
        "auto" to "the source language",
        "en" to "English",
        "ja" to "Japanese",
        "ko" to "Korean",
        "zh-CN" to "Simplified Chinese",
        "fr" to "French",
        "de" to "German",
        "es" to "Spanish",
    )

    private val HIGH_TTFT_PROXY_HOSTS = listOf("open-design.ai", "openrouter.ai")
    private val RE_JSON_FENCE = Regex("""```(?:json)?\s*(\{.*?\})\s*```""", RegexOption.DOT_MATCHES_ALL)

    fun buildStaticSystemPrompt(srcLang: String = "ja", destLang: String = "zh-CN", isBatch: Boolean = true): String {
        val srcName = LANG_NAME_MAP[srcLang] ?: srcLang
        val destName = LANG_NAME_MAP[destLang] ?: destLang
        val rule3 = if (isBatch) {
            "3. Input is a JSON object {id: text}. Return ONLY a valid JSON object " +
                "with identical keys and translated values, no markdown fences or notes."
        } else {
            "3. Output ONLY the translated text without quotes or notes."
        }
        return listOf(
            "You are a video game localizer translating $srcName into natural $destName.",
            "Rules:",
            "1. Keep UI labels/buttons/stats concise to fit UI slots; preserve tone and mechanics in dialogue/descriptions.",
            "2. Preserve real game numbers, symbols (+, -, %, /), and abbreviations (HP, MP, Lv, ATK); " +
                "strip obvious leading OCR icon noise (isolated 0/9, stray punctuation, or a single semantically unrelated " +
                "kanji/kana misread from a UI icon before a label/sentence such as \"省イベント\", \"当イベント\", " +
                "or \"紳レベルが上がると\", and 000000 garbage), and tolerate minor OCR kana dakuten or lookalike typos " +
                "(e.g. キポ -> キボ, ア二マ -> アニマ) using Glossary terms.",
            rule3,
        ).joinToString("\n")
    }

    fun buildBatchJsonPayload(batch: List<IndexedText>): String {
        val payloadObj = JSONObject()
        for (j in batch.indices) {
            payloadObj.put(j.toString(), batch[j].text)
        }
        return payloadObj.toString()
    }

    fun buildUserPayloadText(
        batch: List<IndexedText>,
        relevantGlossary: List<Pair<String, String>>,
    ): String {
        val jsonPayload = buildBatchJsonPayload(batch)
        if (relevantGlossary.isEmpty()) return jsonPayload
        val glossaryBlock = relevantGlossary.joinToString("\n") { (k, v) -> "- $k => $v" }
        return "Glossary:\n$glossaryBlock\n\n$jsonPayload"
    }

    fun applySpeedOptions(
        payload: JSONObject,
        baseUrl: String,
        model: String,
        disableThinking: Boolean = true,
    ): JSONObject {
        if (!disableThinking) return payload
        val urlL = baseUrl.lowercase()
        val modelL = model.lowercase()
        when {
            "dashscope.aliyuncs.com" in urlL && ("qwen" in modelL && "mt" !in modelL) -> {
                payload.put("enable_thinking", false)
            }
            "openrouter.ai" in urlL -> {
                if (!payload.has("reasoning")) {
                    payload.put("reasoning", JSONObject().put("enabled", false))
                }
            }
            "open-design.ai" in urlL -> {
                if (!payload.has("reasoning_effort")) {
                    payload.put("reasoning_effort", "none")
                }
            }
            "ark.cn-beijing.volces.com" in urlL -> {
                if (!payload.has("thinking")) {
                    payload.put("thinking", JSONObject().put("type", "disabled"))
                }
            }
            "api.deepseek.com" in urlL && "reasoner" !in modelL -> {
                if (!payload.has("thinking")) {
                    payload.put("thinking", JSONObject().put("type", "disabled"))
                }
            }
            "generativelanguage.googleapis.com" in urlL && "gemini-2.5" in modelL -> {
                if (!payload.has("reasoning_effort")) {
                    payload.put("reasoning_effort", "none")
                }
            }
        }
        return payload
    }

    fun extractJsonObject(content: String?): JSONObject? {
        if (content.isNullOrBlank()) return null
        val raw = content.trim()
        val fenceMatch = RE_JSON_FENCE.find(raw)
        val jsonStr = if (fenceMatch != null) {
            fenceMatch.groupValues[1].trim()
        } else {
            val first = raw.indexOf('{')
            val last = raw.lastIndexOf('}')
            if (first != -1 && last > first) raw.substring(first, last + 1) else raw
        }
        return try {
            JSONObject(jsonStr)
        } catch (_: Exception) {
            null
        }
    }

    fun parseBatchResponse(content: String?, expectedCount: Int): List<String?> {
        val obj = extractJsonObject(content) ?: return List(expectedCount) { null }
        val result = MutableList<String?>(expectedCount) { null }
        for (i in 0 until expectedCount) {
            val key = i.toString()
            if (obj.has(key) && !obj.isNull(key)) {
                val valStr = obj.optString(key, "").trim()
                if (valStr.isNotEmpty()) result[i] = valStr
            }
        }
        if (result.all { it == null } && expectedCount > 0) {
            // Fallback for 1-based JSON keys returned by some models
            var shiftedMatched = true
            val shifted = MutableList<String?>(expectedCount) { null }
            for (i in 0 until expectedCount) {
                val key = (i + 1).toString()
                if (obj.has(key) && !obj.isNull(key)) {
                    val v = obj.optString(key, "").trim()
                    if (v.isNotEmpty()) shifted[i] = v else shiftedMatched = false
                } else {
                    shiftedMatched = false
                }
            }
            if (shiftedMatched) return shifted
        }
        return result
    }

    fun resolveAiChunkStrategy(
        baseUrl: String,
        lastTtftMs: Int? = null,
        turboMode: Boolean = true,
        batchLimit: Int = 12,
        turboChunkSize: Int = 6,
        maxConcurrency: Int = 8,
    ): AiChunkStrategy {
        val urlL = baseUrl.lowercase()
        val isHighTtft = HIGH_TTFT_PROXY_HOSTS.any { it in urlL } || (lastTtftMs != null && lastTtftMs >= 1200)
        if (!turboMode) {
            return AiChunkStrategy(
                turboMode = false,
                chunkSize = batchLimit,
                longTextLen = 45,
                maxConcurrency = maxConcurrency.coerceIn(2, 4),
            )
        }
        if (isHighTtft) {
            val effChunk = max(16, min(24, max(batchLimit, max(turboChunkSize, 24))))
            return AiChunkStrategy(
                turboMode = true,
                chunkSize = effChunk,
                longTextLen = 90,
                maxConcurrency = 2,
            )
        }
        return AiChunkStrategy(
            turboMode = true,
            chunkSize = turboChunkSize.coerceIn(1, 12),
            longTextLen = 45,
            maxConcurrency = maxConcurrency.coerceIn(2, 32),
        )
    }

    fun planAiChunks(
        texts: List<String>,
        turboMode: Boolean = true,
        maxItems: Int = 12,
        turboChunkSize: Int = 6,
        longTextLen: Int = 45,
        maxChars: Int = 1600,
    ): List<List<IndexedText>> {
        if (texts.isEmpty()) return emptyList()
        if (!turboMode) {
            val effItems = if (texts.size >= 8) min(maxItems, 6) else maxItems
            val effChars = if (texts.size >= 8) min(maxChars, 900) else maxChars
            return splitBatches(texts, effItems, effChars)
        }

        val cSize = turboChunkSize.coerceIn(1, 24)
        val effCharLimit = if (cSize >= 16) max(maxChars, 2400) else maxChars
        val shortCharLimit = min(effCharLimit, max(420, cSize * 120))

        val longChunks = ArrayList<List<IndexedText>>()
        val shortItems = ArrayList<IndexedText>()
        for (i in texts.indices) {
            val s = texts[i]
            if (s.length >= longTextLen) {
                longChunks.add(listOf(IndexedText(i, s)))
            } else {
                shortItems.add(IndexedText(i, s))
            }
        }
        longChunks.sortByDescending { it[0].text.length }

        val shortChunks = ArrayList<List<IndexedText>>()
        var curBatch = ArrayList<IndexedText>()
        var curChars = 0
        for (item in shortItems) {
            val sLen = item.text.length
            if ((curBatch.size >= cSize || curChars + sLen > shortCharLimit) && curBatch.isNotEmpty()) {
                shortChunks.add(curBatch)
                curBatch = ArrayList()
                curChars = 0
            }
            curBatch.add(item)
            curChars += sLen + 12
        }
        if (curBatch.isNotEmpty()) {
            shortChunks.add(curBatch)
        }
        return longChunks + shortChunks
    }

    private fun splitBatches(texts: List<String>, maxItems: Int, maxChars: Int): List<List<IndexedText>> {
        val batches = ArrayList<List<IndexedText>>()
        var cur = ArrayList<IndexedText>()
        var curChars = 0
        for (i in texts.indices) {
            val s = texts[i]
            if ((cur.size >= maxItems || curChars + s.length > maxChars) && cur.isNotEmpty()) {
                batches.add(cur)
                cur = ArrayList()
                curChars = 0
            }
            cur.add(IndexedText(i, s))
            curChars += s.length + 12
        }
        if (cur.isNotEmpty()) batches.add(cur)
        return batches
    }

    fun estimateTokenCount(text: String?): Int {
        if (text.isNullOrBlank()) return 0
        var cjk = 0
        var other = 0
        for (ch in text) {
            val code = ch.code
            if (code in 0x3000..0x9FFF || code in 0xF900..0xFAFF || code in 0xFF00..0xFFEF || code in 0xAC00..0xD7AF) {
                cjk++
            } else {
                other++
            }
        }
        return max(1, (cjk + other * 0.25).roundToInt())
    }

    fun computeTokenSpeed(outputTokens: Int, ttftMs: Int?, totalMs: Int, isStream: Boolean = true): Double {
        if (outputTokens <= 0 || totalMs <= 0) return 0.0
        if (isStream && ttftMs != null && outputTokens > 1) {
            val decodeMs = totalMs - ttftMs
            if (decodeMs >= 20) {
                val raw = (outputTokens - 1) / (decodeMs / 1000.0)
                return (raw * 10.0).roundToInt() / 10.0
            }
        }
        val raw = outputTokens / (max(totalMs, 1) / 1000.0)
        return (raw * 10.0).roundToInt() / 10.0
    }
}

class AiTranslator(
    private val httpClient: OkHttpClient = defaultHttpClient(),
) {
    private val jsonMediaType = "application/json; charset=utf-8".toMediaType()
    private val warmupLock = Any()
    private val warmedOrigins = HashMap<String, Long>()
    private val jsonModeLock = Any()
    private val jsonModeUnsupported = HashSet<String>()
    private val latencyLock = Any()
    private var lastLatency = AiLatencyMetrics()

    fun getLastLatency(): AiLatencyMetrics = synchronized(latencyLock) { lastLatency }

    private fun recordLatency(metrics: AiLatencyMetrics) {
        synchronized(latencyLock) {
            lastLatency = metrics
        }
    }

    fun warmupConnection(baseUrl: String) {
        val url = baseUrl.trim()
        if (url.isEmpty()) return
        val uri = try {
            URI(url)
        } catch (_: Exception) {
            return
        }
        val scheme = uri.scheme?.lowercase() ?: return
        if (scheme != "http" && scheme != "https") return
        val host = uri.host?.lowercase() ?: return
        if (host == "localhost" || host == "127.0.0.1" || host == "::1") return
        val authority = uri.rawAuthority ?: return
        val origin = "$scheme://$authority"
        val now = System.currentTimeMillis()
        synchronized(warmupLock) {
            val prev = warmedOrigins[origin] ?: 0L
            if (now - prev < 60_000L) return
            warmedOrigins[origin] = now
        }
        Thread {
            try {
                val req = Request.Builder().url("$origin/").head().build()
                httpClient.newCall(req).execute().use { resp ->
                    resp.body?.close()
                }
            } catch (_: Exception) {
            }
        }.apply {
            isDaemon = true
            name = "foxo-ai-warmup"
            start()
        }
    }

    fun fetchModels(baseUrl: String, apiKey: String = ""): Pair<List<String>, String> {
        val url = baseUrl.trim().trimEnd('/')
        if (url.isEmpty()) return emptyList<String>() to "请先填写接口地址"
        val endpoint = when {
            url.endsWith("/chat/completions") -> url.removeSuffix("/chat/completions") + "/models"
            url.endsWith("/models") -> url
            else -> "$url/models"
        }
        return try {
            val reqBuilder = Request.Builder()
                .url(endpoint)
                .header("Accept", "application/json")
                .get()
            if (apiKey.isNotBlank()) {
                reqBuilder.header("Authorization", "Bearer ${apiKey.trim()}")
            }
            httpClient.newCall(reqBuilder.build()).execute().use { resp ->
                if (resp.code == 401 || resp.code == 403) {
                    return emptyList<String>() to "认证失败，请检查 API Key 是否正确"
                }
                val bodyStr = resp.body?.string().orEmpty()
                if (resp.code >= 400) {
                    return emptyList<String>() to extractHttpError(resp.code, bodyStr)
                }
                val data = JSONObject(bodyStr)
                val rawItems = data.optJSONArray("data") ?: data.optJSONArray("models")
                    ?: return emptyList<String>() to "未返回可用模型列表"
                val isGemini = "generativelanguage.googleapis.com" in endpoint.lowercase()
                val seen = LinkedHashSet<String>()
                for (i in 0 until rawItems.length()) {
                    val elem = rawItems.opt(i)
                    var mid = when (elem) {
                        is String -> elem.trim()
                        is JSONObject -> (elem.optString("id", "").ifBlank { elem.optString("name", "") }).trim()
                        else -> ""
                    }
                    if (mid.isEmpty()) continue
                    if (isGemini && mid.startsWith("models/")) {
                        mid = mid.removePrefix("models/")
                    }
                    seen.add(mid)
                }
                val sorted = seen.sortedBy { it.lowercase() }
                sorted to if (sorted.isEmpty()) "未返回可用模型列表" else ""
            }
        } catch (e: Exception) {
            emptyList<String>() to "网络请求失败: ${e.message.orEmpty().take(120)}"
        }
    }

    fun translateChunk(
        batch: List<IndexedText>,
        staticSystemPrompt: String,
        settings: FoxoSettings,
        relevantGlossary: List<Pair<String, String>> = emptyList(),
        onItem: ((origIndex: Int, translated: String) -> Unit)? = null,
        cancelToken: CancelToken? = null,
        includeUsage: Boolean = false,
    ): AiChunkResult {
        if (batch.isEmpty() || cancelToken?.isCancelled() == true) {
            return AiChunkResult(emptyMap())
        }
        val model = settings.ai.model.trim()
        if (model.isEmpty()) return AiChunkResult(emptyMap(), "未配置 AI 模型")

        val urlNorm = settings.ai.baseUrl.ifBlank { "https://api.openai.com/v1" }.trim().trimEnd('/')
        val isLocal = "localhost" in urlNorm || "127.0.0.1" in urlNorm
        val apiKey = settings.ai.apiKey.trim()
        if (apiKey.isEmpty() && !isLocal) {
            return AiChunkResult(emptyMap(), "未配置 AI API Key")
        }

        val endpoint = if (urlNorm.endsWith("/chat/completions")) urlNorm else "$urlNorm/chat/completions"
        val batchJsonLen = AiPromptBuilder.buildBatchJsonPayload(batch).length
        val userContent = AiPromptBuilder.buildUserPayloadText(batch, relevantGlossary)
        val maxTokCap = if (batch.size >= 12) 4096 else 2048
        val initMaxTokens = min(maxTokCap, max(256, batchJsonLen * 3))

        var payload = JSONObject().apply {
            put("model", model)
            put(
                "messages",
                JSONArray()
                    .put(JSONObject().put("role", "system").put("content", staticSystemPrompt))
                    .put(JSONObject().put("role", "user").put("content", userContent))
            )
            put("temperature", 0.1)
            put("max_tokens", initMaxTokens)
            put("stream", true)
            if (includeUsage) {
                put("stream_options", JSONObject().put("include_usage", true))
            }
        }

        val jsonModeOk = synchronized(jsonModeLock) { endpoint !in jsonModeUnsupported }
        if (jsonModeOk && "json" in staticSystemPrompt.lowercase()) {
            payload.put("response_format", JSONObject().put("type", "json_object"))
        }
        AiPromptBuilder.applySpeedOptions(payload, urlNorm, model, settings.ai.disableThinking)

        val speedOptKeys = listOf("thinking", "reasoning", "reasoning_effort", "enable_thinking")
        var emptyRetryDone = false

        while (true) {
            if (cancelToken?.isCancelled() == true) return AiChunkResult(emptyMap())

            val streamedOut = HashMap<Int, String>()
            var firstKeySeen: Int? = null
            var zeroBasedConfirmed = batch.size == 1

            fun dispatchPair(kStr: String, vStr: String) {
                if (cancelToken?.isCancelled() == true) return
                val j = kStr.trim().toIntOrNull() ?: return
                if (firstKeySeen == null) {
                    firstKeySeen = j
                    if (j == 0) zeroBasedConfirmed = true
                }
                if (!zeroBasedConfirmed || j !in batch.indices) return
                val origIdx = batch[j].origIndex
                val valClean = vStr.trim()
                if (valClean.isEmpty() || streamedOut.containsKey(origIdx)) return
                streamedOut[origIdx] = valClean
                onItem?.invoke(origIdx, valClean)
            }

            var activeCall: okhttp3.Call? = null
            var resp: okhttp3.Response? = null

            fun closeActive() {
                val c = activeCall
                activeCall = null
                val r = resp
                resp = null
                if (c != null) cancelToken?.unregister(c)
                if (r != null) {
                    try {
                        r.close()
                    } catch (_: Exception) {
                    }
                }
            }

            fun openPost(reqPayload: JSONObject): okhttp3.Response {
                closeActive()
                val pair = executePost(endpoint, apiKey, reqPayload, cancelToken)
                activeCall = pair.first
                resp = pair.second
                return pair.second
            }

            try {
                var t0Ns = System.nanoTime()
                var r = openPost(payload)

                if (r.code == 429) {
                    closeActive()
                    val delayMs = Random.nextLong(350L, 700L)
                    if (cancelToken?.sleepCancelable(delayMs) == true) return AiChunkResult(emptyMap())
                    t0Ns = System.nanoTime()
                    r = openPost(payload)
                }

                if (r.code == 400 && (
                        payload.has("stream_options") ||
                            payload.has("response_format") ||
                            payload.optBoolean("stream", false) ||
                            speedOptKeys.any { payload.has(it) }
                        )
                ) {
                    val errBody = r.body?.string().orEmpty()
                    val errLow = extractHttpError(r.code, errBody).lowercase()
                    val dropStreamOpt = payload.has("stream_options") &&
                        listOf("stream_options", "usage", "unknown", "extra", "invalid", "unsupported").any { it in errLow }
                    val dropRespFmt = payload.has("response_format") &&
                        listOf("response_format", "json_object", "json_schema").any { it in errLow }
                    val dropSpeedOpts = if (listOf("thinking", "reasoning", "enable_thinking").any { it in errLow }) {
                        speedOptKeys.filter { payload.has(it) }
                    } else {
                        emptyList()
                    }
                    val dropStream = payload.optBoolean("stream", false) &&
                        !dropStreamOpt &&
                        "stream" in errLow
                    if (dropStreamOpt || dropRespFmt || dropSpeedOpts.isNotEmpty() || dropStream) {
                        closeActive()
                        if (cancelToken?.isCancelled() == true) return AiChunkResult(emptyMap())
                        payload = JSONObject(payload.toString())
                        if (dropStreamOpt) payload.remove("stream_options")
                        if (dropStream) {
                            payload.remove("stream")
                            payload.remove("stream_options")
                        }
                        if (dropRespFmt) {
                            payload.remove("response_format")
                            synchronized(jsonModeLock) { jsonModeUnsupported.add(endpoint) }
                        }
                        for (sk in dropSpeedOpts) payload.remove(sk)
                        t0Ns = System.nanoTime()
                        r = openPost(payload)
                    } else {
                        val code400 = r.code
                        closeActive()
                        return AiChunkResult(emptyMap(), extractHttpError(code400, errBody))
                    }
                }

                if (r.code == 400 && payload.optBoolean("stream", false)) {
                    val errBody = r.body?.string().orEmpty()
                    val errMsg = extractHttpError(r.code, errBody)
                    closeActive()
                    if ("stream" in errMsg.lowercase()) {
                        if (cancelToken?.isCancelled() == true) return AiChunkResult(emptyMap())
                        payload = JSONObject(payload.toString()).apply {
                            remove("stream")
                            remove("stream_options")
                        }
                        t0Ns = System.nanoTime()
                        r = openPost(payload)
                    } else {
                        return AiChunkResult(emptyMap(), errMsg)
                    }
                }

                fun nextPayloadForEmptyRetry(hasReasoning: Boolean, finishReason: String?): JSONObject? {
                    if (emptyRetryDone || cancelToken?.isCancelled() == true) return null
                    if (hasReasoning && finishReason == "length") {
                        emptyRetryDone = true
                        val curMax = payload.optInt("max_tokens", 256)
                        return JSONObject(payload.toString()).apply {
                            put("max_tokens", min(8192, max(curMax * 4, 2048)))
                        }
                    }
                    if (payload.has("response_format")) {
                        emptyRetryDone = true
                        return JSONObject(payload.toString()).apply { remove("response_format") }
                    }
                    return null
                }

                try {
                    if (r.code >= 400) {
                        val errBody = r.body?.string().orEmpty()
                        return AiChunkResult(emptyMap(), extractHttpError(r.code, errBody))
                    }

                    val ctype = r.header("Content-Type").orEmpty().lowercase()
                    if ("text/event-stream" in ctype) {
                        val stats = parseSseStream(
                            resp = r,
                            t0Ns = t0Ns,
                            onPair = if (onItem != null) ::dispatchPair else null,
                            cancelToken = cancelToken,
                        )
                        if (cancelToken?.isCancelled() == true) return AiChunkResult(emptyMap())
                        val totalMs = ((System.nanoTime() - t0Ns) / 1_000_000L).toInt().coerceAtLeast(1)
                        val ttftMs = stats.ttftMs ?: totalMs
                        if (stats.apiError.isNotEmpty()) {
                            return AiChunkResult(emptyMap(), stats.apiError)
                        }
                        if (stats.content.isNotEmpty()) {
                            val out = LinkedHashMap(streamedOut)
                            val parsed = AiPromptBuilder.parseBatchResponse(stats.content, batch.size)
                            for (j in batch.indices) {
                                val origIdx = batch[j].origIndex
                                val pv = parsed.getOrNull(j)
                                if (!pv.isNullOrEmpty() && !out.containsKey(origIdx)) {
                                    out[origIdx] = pv
                                }
                            }
                            val tokensEst = stats.usageCompletionTokens == null
                            val outTokens = stats.usageCompletionTokens
                                ?: AiPromptBuilder.estimateTokenCount(stats.rawOutputText.ifEmpty { stats.content })
                            val tps = AiPromptBuilder.computeTokenSpeed(outTokens, ttftMs, totalMs, isStream = true)
                            val metrics = AiLatencyMetrics(
                                model = model,
                                ttftMs = ttftMs,
                                totalMs = totalMs,
                                outputTokens = outTokens,
                                tokensPerSec = tps,
                                tokensEstimated = tokensEst,
                                isStream = true,
                                timestampMs = System.currentTimeMillis(),
                            )
                            recordLatency(metrics)
                            return AiChunkResult(out, "", metrics)
                        }

                        val retryPayload = nextPayloadForEmptyRetry(stats.hasReasoning, stats.finishReason)
                        if (retryPayload != null) {
                            payload = retryPayload
                            continue
                        }
                        val errLabel = if (stats.hasReasoning && stats.finishReason == "length") {
                            "AI 思考耗时超限，未输出译文"
                        } else {
                            "AI 返回为空"
                        }
                        return AiChunkResult(emptyMap(), errLabel)
                    } else {
                        val rawBody = r.body?.string().orEmpty()
                        if (cancelToken?.isCancelled() == true) return AiChunkResult(emptyMap())
                        val totalMs = ((System.nanoTime() - t0Ns) / 1_000_000L).toInt().coerceAtLeast(1)
                        val data = JSONObject(rawBody)
                        val choices = data.optJSONArray("choices")
                        if (choices != null && choices.length() > 0) {
                            val choice0 = choices.optJSONObject(0) ?: JSONObject()
                            val msg0 = choice0.optJSONObject("message") ?: JSONObject()
                            val content = msg0.optString("content", "").trim()
                            val hasReasoning = msg0.optString("reasoning_content", "").isNotBlank()
                            val finishReason = choice0.optString("finish_reason", "")
                            if (content.isEmpty()) {
                                val retryPayload = nextPayloadForEmptyRetry(hasReasoning, finishReason)
                                if (retryPayload != null) {
                                    payload = retryPayload
                                    continue
                                }
                                val errLabel = if (hasReasoning && finishReason == "length") {
                                    "AI 思考耗时超限，未输出译文"
                                } else {
                                    "AI 返回为空"
                                }
                                return AiChunkResult(emptyMap(), errLabel)
                            }
                            val parsed = AiPromptBuilder.parseBatchResponse(content, batch.size)
                            val out = LinkedHashMap<Int, String>()
                            for (j in batch.indices) {
                                val pv = parsed.getOrNull(j)
                                if (!pv.isNullOrEmpty()) out[batch[j].origIndex] = pv
                            }
                            val usageObj = data.optJSONObject("usage")
                            val ct = usageObj?.optInt("completion_tokens", 0)?.takeIf { it > 0 }
                            val outTokens = ct ?: AiPromptBuilder.estimateTokenCount(content)
                            val tps = AiPromptBuilder.computeTokenSpeed(outTokens, totalMs, totalMs, isStream = false)
                            val metrics = AiLatencyMetrics(
                                model = model,
                                ttftMs = totalMs,
                                totalMs = totalMs,
                                outputTokens = outTokens,
                                tokensPerSec = tps,
                                tokensEstimated = ct == null,
                                isStream = false,
                                timestampMs = System.currentTimeMillis(),
                            )
                            recordLatency(metrics)
                            return AiChunkResult(out, "", metrics)
                        }
                        if (data.has("error")) {
                            val errObj = data.opt("error")
                            val detail = if (errObj is JSONObject) errObj.optString("message", "") else errObj?.toString().orEmpty()
                            return AiChunkResult(emptyMap(), "API 错误: ${detail.take(140)}")
                        }
                        return AiChunkResult(emptyMap(), "AI 返回为空")
                    }
                } finally {
                    closeActive()
                }
            } catch (e: Exception) {
                closeActive()
                if (cancelToken?.isCancelled() == true) return AiChunkResult(emptyMap())
                return AiChunkResult(emptyMap(), e.message.orEmpty().take(160).ifEmpty { "请求异常" })
            }
        }
    }

    private fun executePost(
        endpoint: String,
        apiKey: String,
        payload: JSONObject,
        cancelToken: CancelToken?,
    ): Pair<okhttp3.Call, okhttp3.Response> {
        val builder = Request.Builder()
            .url(endpoint)
            .header("Content-Type", "application/json")
            .post(payload.toString().toRequestBody(jsonMediaType))
        if (apiKey.isNotEmpty()) {
            builder.header("Authorization", "Bearer $apiKey")
        }
        val call = httpClient.newCall(builder.build())
        cancelToken?.register(call)
        return try {
            val response = call.execute()
            Pair(call, response)
        } catch (t: Throwable) {
            cancelToken?.unregister(call)
            throw t
        }
    }

    private data class SseParseResult(
        val content: String,
        val ttftMs: Int?,
        val apiError: String,
        val usageCompletionTokens: Int?,
        val rawOutputText: String,
        val finishReason: String?,
        val hasReasoning: Boolean,
    )

    private fun parseSseStream(
        resp: okhttp3.Response,
        t0Ns: Long,
        onPair: ((String, String) -> Unit)?,
        cancelToken: CancelToken?,
    ): SseParseResult {
        val contentParts = StringBuilder()
        val reasoningParts = StringBuilder()
        var usageTokens: Int? = null
        var ttftMs: Int? = null
        var finishReason: String? = null
        var apiError = ""
        val pairExtractor = if (onPair != null) IncrementalJsonPairExtractor() else null

        val source = resp.body?.source()
        if (source != null) {
            while (!source.exhausted()) {
                if (cancelToken?.isCancelled() == true) break
                val rawLine = source.readUtf8Line() ?: break
                val line = rawLine.trim()
                if (!line.startsWith("data:")) continue
                val payloadStr = line.substring(5).trim()
                if (payloadStr.isEmpty() || payloadStr == "[DONE]") continue
                val ev = try {
                    JSONObject(payloadStr)
                } catch (_: Exception) {
                    continue
                }
                if (ev.has("error") && !ev.isNull("error")) {
                    val errObj = ev.opt("error")
                    val detail = if (errObj is JSONObject) errObj.optString("message", "") else errObj?.toString().orEmpty()
                    apiError = "API 错误: ${detail.take(140)}"
                    break
                }
                ev.optJSONObject("usage")?.let { usage ->
                    val ct = usage.optInt("completion_tokens", 0)
                    if (ct > 0) usageTokens = ct
                }
                val choices = ev.optJSONArray("choices") ?: continue
                if (choices.length() == 0) continue
                val choice0 = choices.optJSONObject(0) ?: continue
                choice0.optString("finish_reason", "").takeIf { it.isNotEmpty() && it != "null" }?.let {
                    finishReason = it
                }
                val delta = choice0.optJSONObject("delta") ?: continue
                val dText = if (delta.isNull("content")) "" else delta.optString("content", "")
                val dReason = if (delta.isNull("reasoning_content")) "" else delta.optString("reasoning_content", "")
                if (ttftMs == null && (dText.isNotEmpty() || dReason.isNotEmpty())) {
                    ttftMs = ((System.nanoTime() - t0Ns) / 1_000_000L).toInt().coerceAtLeast(1)
                }
                if (dReason.isNotEmpty()) {
                    reasoningParts.append(dReason)
                }
                if (dText.isNotEmpty()) {
                    contentParts.append(dText)
                    if (pairExtractor != null && onPair != null) {
                        for ((kStr, vStr) in pairExtractor.feed(dText)) {
                            if (cancelToken?.isCancelled() == true) break
                            onPair(kStr, vStr)
                        }
                    }
                }
            }
        }

        val content = contentParts.toString().trim()
        val rawOutput = contentParts.toString() + reasoningParts.toString()
        return SseParseResult(
            content = content,
            ttftMs = ttftMs,
            apiError = apiError,
            usageCompletionTokens = usageTokens,
            rawOutputText = rawOutput,
            finishReason = finishReason,
            hasReasoning = reasoningParts.isNotEmpty(),
        )
    }

    private fun extractHttpError(code: Int, bodyStr: String): String {
        var detail = ""
        if (bodyStr.isNotBlank()) {
            try {
                val obj = JSONObject(bodyStr)
                val errObj = obj.opt("error")
                detail = if (errObj is JSONObject) errObj.optString("message", "").trim() else errObj?.toString()?.trim().orEmpty()
            } catch (_: Exception) {
            }
        }
        val msg = "HTTP $code" + if (detail.isNotEmpty()) ": $detail" else ""
        return msg.take(160)
    }

    companion object {
        fun defaultHttpClient(): OkHttpClient = FoxoHttpClient.baseClient.newBuilder()
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(25, TimeUnit.SECONDS)
            .writeTimeout(15, TimeUnit.SECONDS)
            .build()
    }
}
