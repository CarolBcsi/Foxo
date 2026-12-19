package com.foxo.android.pack

import com.foxo.android.FoxoHttpClient
import com.foxo.android.config.AiConfig
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.TranslationMode
import com.foxo.android.translation.AiPromptBuilder
import com.foxo.android.translation.CancelToken
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.net.URI
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.TimeUnit
import kotlin.math.max

val ALLOWED_ENTRY_CATEGORIES: Set<String> = setOf(
    "ui",
    "system",
    "story",
    "location",
    "character",
    "dialogue",
    "skill",
    "anima",
    "equipment",
    "item",
    "gift",
    "dish",
    "kibo",
    "saddle",
    "tool",
    "other",
)

val GAME_ARCHETYPES: Set<String> = setOf("vn_gal", "rpg_action", "slg_strategy", "other")

private val VN_GENRE_KEYWORDS = listOf(
    "galgame", "gal", "visual novel", "ビジュアルノベル", "ノベル", "adv",
    "アドベンチャー", "乙女", "恋爱", "文字冒险", "视觉小说", "美少女", "eroge", "恋愛",
)
private val SLG_GENRE_KEYWORDS = listOf(
    "slg", "策略", "战棋", "シミュレーション", "simulation", "模拟经营",
    "rts", "塔防", "战略", "strategy", "4x", "卡牌构筑", "deckbuilder",
)
private val RPG_GENRE_KEYWORDS = listOf(
    "rpg", "arpg", "jrpg", "アクション", "action", "动作", "养成", "育成",
    "抽卡", "gacha", "roguelike", "肉鸽", "狩猎", "mmo", "卡牌", "格斗",
)

private val BAILIAN_HOST_KEYWORDS = listOf(
    "dashscope.aliyuncs.com",
    "dashscope-intl.aliyuncs.com",
    "dashscope-us.aliyuncs.com",
)
private val DEEPSEEK_HOST_KEYWORDS = listOf("api.deepseek.com")

private val RE_SLUG_NON_ALNUM = Regex("""[^a-z0-9]+""")
private val RE_PACK_PLACEHOLDER = Regex("""\{(\d+)\}""")

data class PackBuilderProviderInfo(
    val supported: Boolean,
    val provider: String = "",
    val providerLabel: String = "",
    val baseUrl: String = "",
    val apiKey: String = "",
    val model: String = "",
    val configuredModel: String = "",
    val borrowedModel: Boolean = false,
    val reason: String = "",
)

data class PackBuildUsage(
    val promptTokens: Int = 0,
    val completionTokens: Int = 0,
    val totalTokens: Int = 0,
    val requests: Int = 0,
) {
    operator fun plus(other: PackBuildUsage): PackBuildUsage = PackBuildUsage(
        promptTokens = promptTokens + other.promptTokens,
        completionTokens = completionTokens + other.completionTokens,
        totalTokens = totalTokens + other.totalTokens,
        requests = requests + other.requests,
    )
}

enum class PackBuildStage {
    S1_IDENTIFY,
    S2_TERMS,
    S3_UI_ENTRIES,
    S4_VN_ENTRIES,
    S4_SLG_ENTRIES,
    S4_OTHER_ENTRIES,
    S4_RPG_ENTRIES,
    UPD_S1_SEARCH,
    UPD_S2_TERMS,
    UPD_S3_ENTRIES,
}

data class PackBuildResult(
    val cancelled: Boolean,
    val isUpdate: Boolean = false,
    val upToDate: Boolean = false,
    val packId: String = "",
    val name: String = "",
    val version: String = "1.0.0",
    val archetype: String = "other",
    val filePath: String = "",
    val termsCount: Int = 0,
    val entriesCount: Int = 0,
    val addedTerms: Int = 0,
    val addedEntries: Int = 0,
    val usage: PackBuildUsage = PackBuildUsage(),
    val warnings: List<String> = emptyList(),
    val familiarity: String = "medium",
    val updateSummary: String = "",
    val provider: String = "",
    val model: String = "",
    val partialPack: GamePack? = null,
    val forked: Boolean = false,
    val sourcePackId: String = "",
)

class PackBuildCancelledException : Exception("cancelled")

fun inferGameArchetype(rawArchetype: String = "", genre: String = ""): String {
    val arch = rawArchetype.trim().lowercase()
    if (arch in GAME_ARCHETYPES) return arch
    val g = genre.trim().lowercase()
    if (g.isNotEmpty()) {
        if (VN_GENRE_KEYWORDS.any { it in g }) return "vn_gal"
        if (SLG_GENRE_KEYWORDS.any { it in g }) return "slg_strategy"
        if (RPG_GENRE_KEYWORDS.any { it in g }) return "rpg_action"
    }
    return "other"
}

fun bumpPatchVersion(version: String): String {
    val s = version.trim()
    val parts = s.split('.')
    if (parts.size == 3 && parts.all { it.isNotEmpty() && it.all { ch -> ch.isDigit() } }) {
        val next = parts[2].toIntOrNull()?.plus(1) ?: 1
        return "${parts[0]}.${parts[1]}.$next"
    }
    if (parts.size == 2 && parts.all { it.isNotEmpty() && it.all { ch -> ch.isDigit() } }) {
        return "${parts[0]}.${parts[1]}.1"
    }
    return "1.0.1"
}

fun slugifyPackId(
    gameName: String,
    suggestedId: String = "",
    existingIds: Set<String> = emptySet(),
): String {
    var slug = ""
    for (raw in listOf(suggestedId, gameName)) {
        val s = raw.trim().lowercase()
        if (s.isEmpty()) continue
        val cleaned = RE_SLUG_NON_ALNUM.replace(s, "_").trim('_')
        if (cleaned.length >= 2) {
            slug = cleaned.take(40).trim('_')
            break
        }
    }
    if (slug.isEmpty() || slug in RESERVED_PACK_IDS) {
        val seed = gameName.trim().ifEmpty { suggestedId.trim() }.ifEmpty { "custom_game" }
        val digest = md5Hex8(seed)
        slug = "game_$digest"
    }
    if (slug in RESERVED_PACK_IDS) {
        slug = "${slug}_pack"
    }
    val base = slug
    var idx = 2
    while (slug in existingIds) {
        slug = "${base}_$idx"
        idx++
    }
    return slug
}

private fun md5Hex8(input: String): String {
    val bytes = MessageDigest.getInstance("MD5").digest(input.toByteArray(Charsets.UTF_8))
    val sb = StringBuilder(8)
    for (i in 0 until 4) {
        sb.append(String.format(Locale.US, "%02x", bytes[i].toInt() and 0xFF))
    }
    return sb.toString()
}

private fun todayIso(): String = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())

private fun estimateTokens(text: String): Int {
    if (text.isEmpty()) return 0
    return max(1, (text.length * 0.65).toInt())
}

private fun buildChatCompletionsUrl(baseUrl: String): String {
    val url = baseUrl.trim().trimEnd('/')
    if (url.isEmpty()) return ""
    return if (url.endsWith("/chat/completions")) url else "$url/chat/completions"
}

private fun parseHost(baseUrl: String): String {
    val raw = baseUrl.trim()
    if (raw.isEmpty()) return ""
    return try {
        URI(raw).host?.lowercase().orEmpty()
    } catch (_: Exception) {
        ""
    }
}

class PackBuilder(
    private val httpClient: OkHttpClient = defaultHttpClient(),
) {
    private val jsonMediaType = "application/json; charset=utf-8".toMediaType()

    private fun callBuilderApi(
        providerInfo: PackBuilderProviderInfo,
        systemPrompt: String,
        userPrompt: String,
        enableSearch: Boolean = true,
        maxTokens: Int = 4096,
        cancelToken: CancelToken? = null,
        isZh: Boolean = true,
    ): Pair<JSONObject, PackBuildUsage> {
        if (cancelToken?.isCancelled() == true) {
            throw PackBuildCancelledException()
        }

        val endpoint = buildChatCompletionsUrl(providerInfo.baseUrl)
        val payload = JSONObject().apply {
            put("model", providerInfo.model)
            put(
                "messages",
                JSONArray()
                    .put(JSONObject().put("role", "system").put("content", systemPrompt))
                    .put(JSONObject().put("role", "user").put("content", userPrompt)),
            )
            put("temperature", 0.2)
            put("max_tokens", maxTokens)
        }
        if (!enableSearch) {
            payload.put("response_format", JSONObject().put("type", "json_object"))
        }
        applyWebSearchOptions(payload, providerInfo.provider, enableSearch = enableSearch)

        var lastErr = ""
        for (attempt in 0..1) {
            if (cancelToken?.isCancelled() == true) {
                throw PackBuildCancelledException()
            }

            val req = Request.Builder()
                .url(endpoint)
                .header("Authorization", "Bearer ${providerInfo.apiKey}")
                .header("Content-Type", "application/json")
                .post(payload.toString().toRequestBody(jsonMediaType))
                .build()

            val call = httpClient.newCall(req)
            cancelToken?.register(call)
            var bodyStr = ""
            var statusCode = 0
            try {
                httpClient.let {
                    call.execute().use { resp ->
                        statusCode = resp.code
                        bodyStr = resp.body?.string().orEmpty()
                    }
                }
            } catch (e: Exception) {
                if (cancelToken?.isCancelled() == true) {
                    throw PackBuildCancelledException()
                }
                val msg = e.message?.take(240).orEmpty().ifBlank { e.javaClass.simpleName }
                lastErr = msg
                if (attempt == 0 && "400" in msg && stripUnsupportedParams(payload, msg)) {
                    continue
                }
                throw RuntimeException(msg, e)
            } finally {
                cancelToken?.unregister(call)
            }

            if (statusCode == 400 && attempt == 0) {
                if (stripUnsupportedParams(payload, bodyStr)) {
                    continue
                }
            }
            if (statusCode >= 400) {
                throw RuntimeException("HTTP $statusCode: ${bodyStr.take(240)}")
            }

            val data = try {
                JSONObject(bodyStr)
            } catch (e: Exception) {
                throw RuntimeException(
                    if (isZh) "模型返回内容无法解析为有效 JSON，请稍后重试或切换模型。"
                    else "Model response is not valid JSON; please retry or switch model.",
                    e,
                )
            }

            val choices = data.optJSONArray("choices")
            var content = ""
            if (choices != null && choices.length() > 0) {
                val msgObj = choices.optJSONObject(0)?.optJSONObject("message")
                content = msgObj?.optString("content", "").orEmpty()
            }

            val usageRaw = data.optJSONObject("usage")
            val usage = if (usageRaw != null &&
                (usageRaw.optInt("total_tokens", 0) > 0 || usageRaw.optInt("prompt_tokens", 0) > 0)
            ) {
                val pt = usageRaw.optInt("prompt_tokens", 0)
                val ct = usageRaw.optInt("completion_tokens", 0)
                val tt = usageRaw.optInt("total_tokens", 0).let { if (it > 0) it else pt + ct }
                PackBuildUsage(
                    promptTokens = pt,
                    completionTokens = ct,
                    totalTokens = tt,
                    requests = 1,
                )
            } else {
                val pt = estimateTokens(systemPrompt + userPrompt)
                val ct = estimateTokens(content)
                PackBuildUsage(
                    promptTokens = pt,
                    completionTokens = ct,
                    totalTokens = pt + ct,
                    requests = 1,
                )
            }

            val parsed = AiPromptBuilder.extractJsonObject(content)
                ?: throw RuntimeException(
                    if (isZh) "模型返回内容无法解析为有效 JSON，请稍后重试或切换模型。"
                    else "Model response could not be parsed as valid JSON; please retry or switch model.",
                )
            return parsed to usage
        }

        throw RuntimeException(lastErr.ifBlank { if (isZh) "API 请求失败" else "API request failed" })
    }

    fun buildGamePackWithAi(
        gameName: String,
        settings: FoxoSettings,
        gamePackManager: GamePackManager,
        tier: String = "standard",
        enableSearch: Boolean = true,
        referenceText: String = "",
        mergeExisting: Boolean = true,
        cancelToken: CancelToken? = null,
        onProgress: ((step: Int, total: Int, stage: PackBuildStage, gameName: String, usage: PackBuildUsage) -> Unit)? = null,
    ): PackBuildResult {
        val isZh = !settings.language.lowercase().startsWith("en")
        val gname = gameName.trim()
        if (gname.isEmpty()) {
            throw IllegalArgumentException(
                if (isZh) "请先输入要翻译的游戏名称。" else "Please enter the target game name first.",
            )
        }

        val prov = resolveProvider(settings)
        if (!prov.supported) {
            throw IllegalArgumentException(prov.reason)
        }

        val srcLang = settings.srcLang.ifBlank { "ja" }
        val destLang = settings.destLang.ifBlank { "zh-CN" }
        val tierKey = if (tier.trim().lowercase() == "standard") "standard" else "core"
        val totalSteps = if (tierKey == "standard") 4 else 3
        val refSnippet = referenceText.trim().take(6000)
        var usage = PackBuildUsage()

        fun emit(step: Int, stage: PackBuildStage, titleName: String = gname) {
            onProgress?.invoke(step, totalSteps, stage, titleName, usage)
        }

        // Stage 1: Identify game metadata and official sources
        emit(1, PackBuildStage.S1_IDENTIFY)
        val sysS1 =
            "You are a Japanese-to-Simplified-Chinese game localization researcher building a Foxo game pack. " +
                "Return ONLY a strict JSON object with no extra commentary."
        val userS1 = buildString {
            append("Game: ").append(gname).append('\n')
            append("Pair: ").append(srcLang).append(" -> ").append(destLang).append('\n')
            if (refSnippet.isNotEmpty()) {
                append("Reference:\n").append(refSnippet).append('\n')
            }
            append("Search and verify this game. Return ONLY this JSON object:\n")
            append("{\n")
            append("  \"jp_title\": \"Original Japanese title\",\n")
            append("  \"zh_title\": \"Official or widely accepted Simplified Chinese title\",\n")
            append("  \"suggested_id\": \"lowercase_ascii_snake_case_id e.g. umamusume\",\n")
            append("  \"genre\": \"Game genre\",\n")
            append("  \"archetype\": \"vn_gal | rpg_action | slg_strategy | other (vn_gal=galgame/VN/ADV; rpg_action=RPG/action/gacha/raising; slg_strategy=SLG/tactics/sim; other=rhythm/shooter/puzzle/etc.)\",\n")
            append("  \"familiarity\": \"high | medium | low\",\n")
            append("  \"sources\": [\"Main official/Wiki URLs\"],\n")
            append("  \"description\": \"One-sentence Simplified Chinese summary\"\n")
            append("}")
        }

        val (s1Data, u1) = try {
            callBuilderApi(
                prov, sysS1, userS1,
                enableSearch = enableSearch, maxTokens = 1024, cancelToken = cancelToken, isZh = isZh,
            )
        } catch (_: PackBuildCancelledException) {
            return PackBuildResult(cancelled = true, partialPack = null, usage = usage)
        }
        usage += u1

        val jpTitle = s1Data.optString("jp_title", "").trim().ifEmpty { gname }
        val zhTitle = s1Data.optString("zh_title", "").trim().ifEmpty { gname }
        val displayName = if (jpTitle == zhTitle) zhTitle else "$zhTitle ($jpTitle)"
        val suggestedId = s1Data.optString("suggested_id", "").trim()
        val genre = s1Data.optString("genre", "").trim()
        val archetype = inferGameArchetype(s1Data.optString("archetype", ""), genre)
        val rawFam = s1Data.optString("familiarity", "medium").trim().lowercase()
        val familiarity = if (rawFam in setOf("high", "medium", "low")) rawFam else "medium"
        val sourcesRaw = s1Data.opt("sources")
        val sourcesStr = when (sourcesRaw) {
            is JSONArray -> (0 until sourcesRaw.length())
                .map { sourcesRaw.optString(it, "").trim() }
                .filter { it.isNotEmpty() }
                .joinToString(" | ")
            null, JSONObject.NULL -> ""
            else -> sourcesRaw.toString().trim()
        }
        val description = s1Data.optString("description", "").trim().ifEmpty {
            if (isZh) "$zhTitle 专属游戏词库包" else "$zhTitle Game Pack"
        }

        val packId = slugifyPackId(zhTitle, suggestedId = suggestedId)
        val accumulatedTerms = LinkedHashMap<String, String>()
        val accumulatedEntries = ArrayList<JSONObject>()

        fun buildPartialResult(): GamePack? {
            if (accumulatedTerms.isEmpty() && accumulatedEntries.isEmpty()) return null
            val rawPartial = JSONObject().apply {
                put(
                    "meta",
                    JSONObject().apply {
                        put("id", packId)
                        put("name", displayName)
                        put("src_lang", srcLang)
                        put("dest_lang", destLang)
                        put("version", "1.0.0")
                        put("archetype", archetype)
                        put("source", sourcesStr)
                        put("description", description)
                        put("origin", PACK_ORIGIN_PERSONAL)
                    },
                )
                put("terms", JSONObject(accumulatedTerms as Map<*, *>))
                put("entries", JSONArray(accumulatedEntries))
            }
            return try {
                validateAndNormalizePackData(
                    rawPartial,
                    fallbackName = displayName,
                    fallbackId = packId,
                    srcLang = srcLang,
                    destLang = destLang,
                    isZh = isZh,
                ).first
            } catch (_: IllegalArgumentException) {
                null
            }
        }

        // Stage 2: Core proper nouns (terms)
        emit(2, PackBuildStage.S2_TERMS, displayName)
        val termTarget = if (tierKey == "standard") "80-140" else "50-100"
        val (sysS2, s2Rules) = when (archetype) {
            "vn_gal" -> (
                "You are a JP-to-ZH-CN visual novel / galgame localization expert building Foxo Game Pack terms. " +
                    "Focus on character names, nicknames, honorifics, schools, clubs, locations, and story lore. " +
                    "Do not invent combat stats, equipment, or currencies. Return ONLY strict JSON."
                ) to (
                "1. Focus on character full/short names, nicknames/honorifics, schools/orgs/locations, lore terms, and catchphrases.\n" +
                    "2. This is a visual novel / galgame / ADV: do not invent combat stats, equipment, or currencies.\n" +
                    "3. Keep terms short (no full dialogue lines). Use official/accepted Simplified Chinese names; omit uncertain items."
                )
            "slg_strategy" -> (
                "You are a JP-to-ZH-CN strategy/SLG localization expert building Foxo Game Pack terms. " +
                    "Focus on factions, units, buildings, tech, policies, resources, and core mechanics. Return ONLY strict JSON."
                ) to (
                "1. Focus on factions, units, buildings, tech/policies, resources, and core system terms.\n" +
                    "2. No long descriptions in terms.\n" +
                    "3. Use official/Wiki Simplified Chinese names; omit uncertain items."
                )
            "other" -> (
                "You are a JP-to-ZH-CN game localization expert building Foxo Game Pack terms. " +
                    "Include only verified proper nouns and core gameplay terms that actually exist in this game. " +
                    "Do not invent RPG equipment or skill terms. Return ONLY strict JSON."
                ) to (
                "1. Include only real core characters, world/location names, mode/difficulty/judgment and gameplay proper nouns.\n" +
                    "2. Do not invent nonexistent equipment, skills, or stats; no long sentences in terms.\n" +
                    "3. Use official/Wiki Simplified Chinese names; omit uncertain items."
                )
            else -> (
                "You are a JP-to-ZH-CN game localization expert building Foxo Game Pack terms. " +
                    "Include only verified proper nouns (characters, lore, stats, combat mechanics, currencies). " +
                    "Never put long skill descriptions into terms. Return ONLY strict JSON."
                ) to (
                "1. Include core characters, factions/locations, core gameplay mechanics, stats, rarities, and currencies.\n" +
                    "2. Do not put long skill descriptions into terms.\n" +
                    "3. Use official/Wiki Simplified Chinese names; omit uncertain items."
                )
        }

        val userS2 = buildString {
            append("Game: ").append(displayName)
            append(" (JP: ").append(jpTitle).append(", Genre: ").append(genre.ifEmpty { archetype }).append(")\n")
            append("Target: ").append(termTarget).append(" verified proper nouns.\n")
            if (refSnippet.isNotEmpty()) {
                append("Reference:\n").append(refSnippet).append('\n')
            }
            append("Return ONLY JSON: {\"terms\": {\"Japanese term\": \"Simplified Chinese translation\", ...}}\n")
            append("Rules:\n").append(s2Rules)
        }

        val (s2Data, u2) = try {
            callBuilderApi(
                prov, sysS2, userS2,
                enableSearch = enableSearch, maxTokens = 3072, cancelToken = cancelToken, isZh = isZh,
            )
        } catch (_: PackBuildCancelledException) {
            return PackBuildResult(cancelled = true, partialPack = buildPartialResult(), usage = usage)
        }
        usage += u2
        s2Data.optJSONObject("terms")?.let { tObj ->
            val keys = tObj.keys()
            while (keys.hasNext()) {
                val k = keys.next()
                val v = tObj.optString(k, "").trim()
                if (k.isNotBlank() && v.isNotEmpty()) {
                    accumulatedTerms[k.trim()] = v
                }
            }
        }

        // Stage 3: High-frequency UI & system entries
        emit(3, PackBuildStage.S3_UI_ENTRIES, displayName)
        val sampleTermsObj = JSONObject()
        accumulatedTerms.entries.take(40).forEach { (k, v) -> sampleTermsObj.put(k, v) }
        val termsHint = sampleTermsObj.toString()

        val (sysS3, s3Body) = when (archetype) {
            "vn_gal" -> (
                "Build direct-replacement UI and system dialog entries for a visual novel / galgame Foxo pack. " +
                    "Focus on save/load, backlog, auto/skip, CG/music gallery, config, and confirm prompts. Return ONLY strict JSON."
                ) to (
                "Generate 40-80 high-frequency VN/galgame UI labels, menus, settings, and confirm dialogs as JSON:\n" +
                    "{\"entries\": [{\"category\": \"ui\", \"title\": \"note\", \"src\": \"Japanese text\", \"dst\": \"Simplified Chinese\"}]}\n" +
                    "Rules:\n" +
                    "1. Use category from: ui | system (save/load, quick save, backlog, gallery, auto/skip, audio/text settings, dialogs).\n" +
                    "2. Replace dynamic numbers with {0}, {1} with matching counts in src and dst.\n" +
                    "3. Do not invent nonexistent combat or equipment entries."
                )
            "slg_strategy" -> (
                "Build direct-replacement UI and panel entries for a strategy/SLG Foxo pack. " +
                    "Use {0}, {1} for dynamic numbers. Return ONLY strict JSON."
                ) to (
                "Generate 40-80 high-frequency SLG/strategy UI labels, commands, diplomacy/build/turn/resource prompts as JSON:\n" +
                    "{\"entries\": [{\"category\": \"ui\", \"title\": \"note\", \"src\": \"Japanese text\", \"dst\": \"Simplified Chinese\"}]}\n" +
                    "Rules:\n" +
                    "1. Use category from: ui | system | other.\n" +
                    "2. Replace dynamic numbers with {0}, {1} with matching counts in src and dst.\n" +
                    "3. Include only verified UI and system text."
                )
            "other" -> (
                "Build direct-replacement UI and system entries for a Foxo Game Pack. " +
                    "Use {0}, {1} for dynamic numbers if present. Return ONLY strict JSON."
                ) to (
                "Generate 40-80 high-frequency menus, mode labels, settings, result screens, and system prompts as JSON:\n" +
                    "{\"entries\": [{\"category\": \"ui\", \"title\": \"note\", \"src\": \"Japanese text\", \"dst\": \"Simplified Chinese\"}]}\n" +
                    "Rules:\n" +
                    "1. Use category from: ui | system | other.\n" +
                    "2. Replace dynamic numbers with {0}, {1} with matching counts in src and dst.\n" +
                    "3. Do not invent nonexistent equipment or skill entries."
                )
            else -> (
                "Build direct-replacement UI and status entries for a Foxo Game Pack. " +
                    "Use {0}, {1} for dynamic numbers with matching indices. Return ONLY strict JSON."
                ) to (
                "Generate 40-80 high-frequency UI buttons, menu titles, stat phrases, and status prompts as JSON:\n" +
                    "{\"entries\": [{\"category\": \"ui\", \"title\": \"note\", \"src\": \"Japanese text\", \"dst\": \"Simplified Chinese\"}]}\n" +
                    "Rules:\n" +
                    "1. Use category from: ui | system | skill | equipment | item | dish | kibo.\n" +
                    "2. Replace dynamic numbers with {0}, {1} with matching counts in src and dst.\n" +
                    "3. Do not fabricate uncertain long skill descriptions."
                )
        }

        val userS3 = buildString {
            append("Game: ").append(displayName).append('\n')
            append("Known terms: ").append(termsHint).append('\n')
            if (refSnippet.isNotEmpty()) {
                append("Reference:\n").append(refSnippet).append('\n')
            }
            append(s3Body)
        }

        val (s3Data, u3) = try {
            callBuilderApi(
                prov, sysS3, userS3,
                enableSearch = enableSearch, maxTokens = 3072, cancelToken = cancelToken, isZh = isZh,
            )
        } catch (_: PackBuildCancelledException) {
            return PackBuildResult(cancelled = true, partialPack = buildPartialResult(), usage = usage)
        }
        usage += u3
        s3Data.optJSONArray("entries")?.let { arr ->
            for (i in 0 until arr.length()) {
                arr.optJSONObject(i)?.let { accumulatedEntries.add(it) }
            }
        }

        // Stage 4 (standard tier): Archetype-specific deep direct-replacement entries
        if (tierKey == "standard") {
            val (stage4, sysS4, s4Body) = when (archetype) {
                "vn_gal" -> Triple(
                    PackBuildStage.S4_VN_ENTRIES,
                    "Build route titles, chapter names, recurring location labels, character profile tags, " +
                        "and fixed UI/choice phrases for a VN/galgame Foxo pack. " +
                        "Do not invent RPG skills, equipment, or combat templates. Return ONLY strict JSON.",
                    "Verify online and generate 30-80 real route/chapter titles, recurring location plates, character profile tags, " +
                        "and fixed system/choice phrases as JSON:\n" +
                        "{\"entries\": [{\"category\": \"story\", \"title\": \"note\", \"src\": \"Japanese text\", \"dst\": \"Simplified Chinese\"}]}\n" +
                        "Rules:\n" +
                        "1. Use category from: story | location | character | dialogue | system | ui.\n" +
                        "2. Do not invent RPG equipment, skills, or numerical combat templates.\n" +
                        "3. Keep all names consistent with known terms.",
                )
                "slg_strategy" -> Triple(
                    PackBuildStage.S4_SLG_ENTRIES,
                    "Build verified unit, building, tech, policy, and numerical panel templates for a strategy/SLG Foxo pack. " +
                        "Use {0}, {1} for numbers. Return ONLY strict JSON.",
                    "Verify online and generate 50-100 common unit/building/tech/policy names and numerical panel templates as JSON:\n" +
                        "{\"entries\": [{\"category\": \"system\", \"title\": \"note\", \"src\": \"Japanese text\", \"dst\": \"Simplified Chinese\"}]}\n" +
                        "Rules:\n" +
                        "1. Use category from: system | skill | equipment | item | other.\n" +
                        "2. Replace dynamic numbers (%, turns, yield) with {0}, {1} matching in src and dst.\n" +
                        "3. Keep all proper nouns consistent with known terms.",
                )
                "other" -> Triple(
                    PackBuildStage.S4_OTHER_ENTRIES,
                    "Build verified recurring mode labels, stage/location names, and fixed gameplay/system entries " +
                        "for a Foxo Game Pack. Do not invent RPG equipment or skill templates. Return ONLY strict JSON.",
                    "Verify online and generate 30-80 real mode names, stage/location labels, judgment/achievement tags, or fixed prompts as JSON:\n" +
                        "{\"entries\": [{\"category\": \"system\", \"title\": \"note\", \"src\": \"Japanese text\", \"dst\": \"Simplified Chinese\"}]}\n" +
                        "Rules:\n" +
                        "1. Use category from: ui | system | story | location | other | item.\n" +
                        "2. Use {0}, {1} for dynamic numbers if present; do not invent nonexistent systems.\n" +
                        "3. Keep all proper nouns consistent with known terms.",
                )
                else -> Triple(
                    PackBuildStage.S4_RPG_ENTRIES,
                    "Build verified skill, equipment, and item direct-replacement entries for a Foxo Game Pack. " +
                        "Use {0}, {1} for numerical values. Return ONLY strict JSON.",
                    "Verify online and generate 50-100 common skill/equipment/item/trait names and numerical effect templates as JSON:\n" +
                        "{\"entries\": [{\"category\": \"skill\", \"title\": \"note\", \"src\": \"Japanese text\", \"dst\": \"Simplified Chinese\"}]}\n" +
                        "Rules:\n" +
                        "1. Use category from: skill | anima | equipment | item | gift | dish | kibo | other.\n" +
                        "2. Replace dynamic numbers (%, sec, stacks) with {0}, {1} matching in src and dst.\n" +
                        "3. Keep all proper nouns consistent with known terms.",
                )
            }

            emit(4, stage4, displayName)
            val userS4 = buildString {
                append("Game: ").append(displayName).append('\n')
                append("Known terms: ").append(termsHint).append('\n')
                if (refSnippet.isNotEmpty()) {
                    append("Reference:\n").append(refSnippet).append('\n')
                }
                append(s4Body)
            }

            val (s4Data, u4) = try {
                callBuilderApi(
                    prov, sysS4, userS4,
                    enableSearch = enableSearch, maxTokens = 4096, cancelToken = cancelToken, isZh = isZh,
                )
            } catch (_: PackBuildCancelledException) {
                return PackBuildResult(cancelled = true, partialPack = buildPartialResult(), usage = usage)
            }
            usage += u4
            s4Data.optJSONArray("entries")?.let { arr ->
                for (i in 0 until arr.length()) {
                    arr.optJSONObject(i)?.let { accumulatedEntries.add(it) }
                }
            }
        }

        val rawPack = JSONObject().apply {
            put(
                "meta",
                JSONObject().apply {
                    put("id", packId)
                    put("name", displayName)
                    put("src_lang", srcLang)
                    put("dest_lang", destLang)
                    put("version", "1.0.0")
                    put("archetype", archetype)
                    put("source", sourcesStr)
                    put("description", description)
                    put("updated_at", todayIso())
                    put("origin", PACK_ORIGIN_PERSONAL)
                },
            )
            put("terms", JSONObject(accumulatedTerms as Map<*, *>))
            put("entries", JSONArray(accumulatedEntries))
        }

        val (normalized, warnings) = validateAndNormalizePackData(
            rawPack,
            fallbackName = displayName,
            fallbackId = packId,
            srcLang = srcLang,
            destLang = destLang,
            isZh = isZh,
        )
        val saved = gamePackManager.savePackData(normalized, mergeExisting = mergeExisting)

        return PackBuildResult(
            cancelled = false,
            isUpdate = false,
            upToDate = false,
            packId = saved.packId,
            name = normalized.meta.name,
            version = normalized.meta.version,
            archetype = archetype,
            filePath = saved.file?.absolutePath.orEmpty(),
            termsCount = saved.termsCount,
            entriesCount = saved.entriesCount,
            usage = usage,
            warnings = warnings,
            familiarity = familiarity,
            provider = prov.provider,
            model = prov.model,
        )
    }

    fun updateGamePackWithAi(
        packId: String,
        settings: FoxoSettings,
        gamePackManager: GamePackManager,
        enableSearch: Boolean = true,
        referenceText: String = "",
        cancelToken: CancelToken? = null,
        onProgress: ((step: Int, total: Int, stage: PackBuildStage, gameName: String, usage: PackBuildUsage) -> Unit)? = null,
    ): PackBuildResult {
        val isZh = !settings.language.lowercase().startsWith("en")
        val pid = packId.trim()
        if (pid.isEmpty() || pid in RESERVED_PACK_IDS) {
            throw IllegalArgumentException(
                if (isZh) "未指定有效的游戏词库包。" else "No valid game pack specified.",
            )
        }

        val existing = gamePackManager.getPack(pid)
            ?: throw IllegalArgumentException(
                if (isZh) "找不到词库包：$pid" else "Game pack not found: $pid",
            )

        val prov = resolveProvider(settings)
        if (!prov.supported) {
            throw IllegalArgumentException(prov.reason)
        }

        val oldMeta = existing.meta
        val isFork = isOfficialPack(pid, oldMeta.origin)
        val oldTerms = existing.terms
        val oldEntries = existing.entries
        val oldNt = oldTerms.size
        val oldNe = oldEntries.size

        val displayName = oldMeta.name.ifBlank { pid }
        val srcLang = oldMeta.srcLang.ifBlank { "ja" }
        val destLang = oldMeta.destLang.ifBlank { "zh-CN" }
        val oldVersion = oldMeta.version.ifBlank { "1.0.0" }
        val oldUpdatedAt = oldMeta.updatedAt.trim()
        val oldSource = oldMeta.source.trim()
        val oldDesc = oldMeta.description.trim()
        var archetype = inferGameArchetype(oldMeta.archetype, oldDesc)

        val refSnippet = referenceText.trim().take(6000)
        var usage = PackBuildUsage()
        val totalSteps = 3

        fun emit(step: Int, stage: PackBuildStage) {
            onProgress?.invoke(step, totalSteps, stage, displayName, usage)
        }

        // Stage 1: Search recent updates & missing sources
        emit(1, PackBuildStage.UPD_S1_SEARCH)
        val sysS1 =
            "You are a JP-to-ZH-CN game localization researcher performing an incremental update " +
                "for an existing Foxo Game Pack. Return ONLY strict JSON."
        val userS1 = buildString {
            append("Pack: ").append(displayName).append(" (id=").append(pid).append(", ")
                .append(srcLang).append("->").append(destLang).append(")\n")
            append("Last updated: ").append(oldUpdatedAt.ifEmpty { "unknown" })
                .append(" | Existing: ").append(oldNt).append(" terms, ").append(oldNe).append(" entries\n")
            if (oldSource.isNotEmpty()) {
                append("Sources: ").append(oldSource).append('\n')
            }
            if (refSnippet.isNotEmpty()) {
                append("Reference:\n").append(refSnippet).append('\n')
            }
            append("Search recent game updates or missing verified content. Return ONLY JSON:\n")
            append("{\n")
            append("  \"archetype\": \"vn_gal | rpg_action | slg_strategy | other\",\n")
            append("  \"update_summary\": \"Brief summary of new characters/events/systems/content\",\n")
            append("  \"sources\": [\"New Wiki or official patch-note URLs\"]\n")
            append("}")
        }

        val (s1Data, u1) = try {
            callBuilderApi(
                prov, sysS1, userS1,
                enableSearch = enableSearch, maxTokens = 1024, cancelToken = cancelToken, isZh = isZh,
            )
        } catch (_: PackBuildCancelledException) {
            return PackBuildResult(cancelled = true, isUpdate = true, partialPack = null, usage = usage)
        }
        usage += u1

        if (oldMeta.archetype.isBlank()) {
            archetype = inferGameArchetype(s1Data.optString("archetype", ""), oldDesc)
        }
        val updateSummary = s1Data.optString("update_summary", "").trim()
        val existingSrcs = oldSource.split('|').map { it.trim() }.filter { it.isNotEmpty() }.toMutableList()
        s1Data.optJSONArray("sources")?.let { arr ->
            for (i in 0 until arr.length()) {
                val ns = arr.optString(i, "").trim()
                if (ns.isNotEmpty() && ns !in existingSrcs) {
                    existingSrcs.add(ns)
                }
            }
        }
        val mergedSource = existingSrcs.joinToString(" | ")
        val newVersion = bumpPatchVersion(oldVersion)

        val newTerms = LinkedHashMap<String, String>()
        val newEntries = ArrayList<JSONObject>()

        fun buildStandaloneForkPack(incremental: GamePack): Triple<GamePack, Int, Int> {
            val (targetPid, targetName) = resolveForkPackIdentity(
                sourcePackId = pid,
                sourceName = displayName,
                existingIds = gamePackManager.getPackIds(),
            )
            val mergedTerms = LinkedHashMap<String, String>(oldTerms)
            for ((k, v) in incremental.terms) {
                if (!mergedTerms.containsKey(k) || mergedTerms[k].isNullOrBlank()) {
                    mergedTerms[k] = v
                }
            }
            val mergedEntries = ArrayList<GamePackEntry>(oldEntries)
            val existingKeys = HashSet<String>(oldEntries.size)
            for (e in oldEntries) {
                val srcTrim = e.src.trim()
                if (srcTrim.isNotEmpty()) {
                    existingKeys.add(normalizeForMatch(srcTrim).ifEmpty { srcTrim })
                }
            }
            for (e in incremental.entries) {
                val srcTrim = e.src.trim()
                if (srcTrim.isEmpty()) continue
                val k = normalizeForMatch(srcTrim).ifEmpty { srcTrim }
                if (existingKeys.add(k)) {
                    mergedEntries.add(e)
                }
            }
            val forkedPack = GamePack(
                packId = targetPid,
                meta = GamePackMeta(
                    id = targetPid,
                    name = targetName,
                    srcLang = srcLang,
                    destLang = destLang,
                    version = newVersion,
                    description = oldDesc,
                    archetype = archetype,
                    source = mergedSource,
                    updatedAt = todayIso(),
                    origin = PACK_ORIGIN_PERSONAL,
                    forkedFrom = pid,
                ),
                termsMap = mergedTerms,
                entriesList = mergedEntries,
            )
            val addedT = max(0, mergedTerms.size - oldNt)
            val addedE = max(0, mergedEntries.size - oldNe)
            return Triple(forkedPack, addedT, addedE)
        }

        fun preserveExistingPackId(pack: GamePack): GamePack {
            return if (pack.packId == pid && pack.meta.id == pid) {
                pack
            } else {
                GamePack(
                    packId = pid,
                    meta = pack.meta.copy(id = pid),
                    termsMap = pack.terms,
                    entriesList = pack.entries,
                )
            }
        }

        fun buildPartialUpdate(): GamePack? {
            if (newTerms.isEmpty() && newEntries.isEmpty()) return null
            val rawPartial = JSONObject().apply {
                put(
                    "meta",
                    JSONObject().apply {
                        put("id", pid)
                        put("name", displayName)
                        put("src_lang", srcLang)
                        put("dest_lang", destLang)
                        put("version", newVersion)
                        put("archetype", archetype)
                        put("source", mergedSource)
                        put("description", oldDesc)
                    },
                )
                put("terms", JSONObject(newTerms as Map<*, *>))
                put("entries", JSONArray(newEntries))
            }
            val normalizedPartial = try {
                validateAndNormalizePackData(
                    rawPartial,
                    fallbackName = displayName,
                    fallbackId = pid,
                    srcLang = srcLang,
                    destLang = destLang,
                    isZh = isZh,
                ).first
            } catch (_: IllegalArgumentException) {
                return null
            }
            if (!isFork) return preserveExistingPackId(normalizedPartial)
            val (forkedPartial, addedT, addedE) = buildStandaloneForkPack(normalizedPartial)
            return if (addedT > 0 || addedE > 0) forkedPartial else null
        }

        // Stage 2: Missing new-version proper nouns (terms)
        emit(2, PackBuildStage.UPD_S2_TERMS)
        val existingSample = JSONArray(oldTerms.keys.take(120)).toString()
        val sysS2 =
            "Incrementally update an existing Foxo Game Pack with newly added proper nouns only. " +
                "Do not repeat existing terms. Never invent unverified terms. Return ONLY strict JSON."
        val userS2 = buildString {
            append("Game: ").append(displayName).append(" (archetype=").append(archetype).append(")\n")
            append("Update summary: ").append(updateSummary.ifEmpty { "Add new-version or missing core proper nouns" }).append('\n')
            append("Existing terms sample (do not repeat): ").append(existingSample).append('\n')
            if (refSnippet.isNotEmpty()) {
                append("Reference:\n").append(refSnippet).append('\n')
            }
            append("Return ONLY JSON: {\"terms\": {\"New Japanese term\": \"Simplified Chinese translation\", ...}}\n")
            append("Rules:\n")
            append("1. Output ONLY verified new characters, locations/factions, mechanics, or core proper nouns missing from the pack.\n")
            append("2. If none found, return {\"terms\": {}}. Never fabricate.")
        }

        val (s2Data, u2) = try {
            callBuilderApi(
                prov, sysS2, userS2,
                enableSearch = enableSearch, maxTokens = 2048, cancelToken = cancelToken, isZh = isZh,
            )
        } catch (_: PackBuildCancelledException) {
            return PackBuildResult(cancelled = true, isUpdate = true, partialPack = buildPartialUpdate(), usage = usage)
        }
        usage += u2
        s2Data.optJSONObject("terms")?.let { tObj ->
            val keys = tObj.keys()
            while (keys.hasNext()) {
                val rawKey = keys.next()
                val k = rawKey.trim()
                val v = tObj.optString(rawKey, "").trim()
                if (k.isNotEmpty() && v.isNotEmpty() && !oldTerms.containsKey(k)) {
                    newTerms[k] = v
                }
            }
        }

        // Stage 3: Missing direct-replacement entries
        emit(3, PackBuildStage.UPD_S3_ENTRIES)
        val existingEntryNorms = HashSet<String>(oldEntries.size)
        for (e in oldEntries) {
            val s = e.src.trim()
            if (s.isNotEmpty()) {
                existingEntryNorms.add(normalizeForMatch(s).ifEmpty { s })
            }
        }
        val s3Focus = when (archetype) {
            "vn_gal" ->
                "Focus on new routes/chapters/DLC, location plates, menus, and system prompts; " +
                    "category in ui|system|story|location|character|dialogue. Do not invent equipment or skills."
            "slg_strategy" ->
                "Focus on new units/buildings/tech/policies, UI labels, and numerical panel templates ({0}, {1}); " +
                    "category in ui|system|skill|equipment|item|other."
            "other" ->
                "Focus on new modes/events UI, judgments, or fixed system prompts; " +
                    "category in ui|system|story|location|item|other. Do not invent nonexistent systems."
            else ->
                "Focus on new UI labels, new character skills/equipment/items/traits and numerical effect templates ({0}, {1}); " +
                    "category in ui|system|skill|anima|equipment|item|gift|dish|kibo|other."
        }
        val sysS3 =
            "Incrementally update an existing Foxo Game Pack with newly added direct-replacement entries. " +
                "Output only verified new entries. Return ONLY strict JSON."
        val userS3 = buildString {
            append("Game: ").append(displayName).append(" (archetype=").append(archetype).append(")\n")
            append("Update summary: ").append(updateSummary.ifEmpty { "Add new-version or missing direct-replacement entries" }).append('\n')
            if (refSnippet.isNotEmpty()) {
                append("Reference:\n").append(refSnippet).append('\n')
            }
            append("Return ONLY JSON: {\"entries\": [{\"category\": \"ui\", \"title\": \"note\", \"src\": \"Japanese text\", \"dst\": \"Simplified Chinese\"}]}\n")
            append("Rules:\n1. ").append(s3Focus).append('\n')
            append("2. Match {0}, {1} placeholder counts in src and dst.\n")
            append("3. If none found, return {\"entries\": []}. Never fabricate.")
        }

        val (s3Data, u3) = try {
            callBuilderApi(
                prov, sysS3, userS3,
                enableSearch = enableSearch, maxTokens = 3072, cancelToken = cancelToken, isZh = isZh,
            )
        } catch (_: PackBuildCancelledException) {
            return PackBuildResult(cancelled = true, isUpdate = true, partialPack = buildPartialUpdate(), usage = usage)
        }
        usage += u3
        s3Data.optJSONArray("entries")?.let { arr ->
            for (i in 0 until arr.length()) {
                val item = arr.optJSONObject(i) ?: continue
                val src = (item.optString("src", "").ifBlank {
                    item.optString("jp", "").ifBlank { item.optString("original", "") }
                }).trim()
                val normK = normalizeForMatch(src).ifEmpty { src }
                if (src.isNotEmpty() && normK !in existingEntryNorms) {
                    newEntries.add(item)
                }
            }
        }

        fun upToDateResult(): PackBuildResult = PackBuildResult(
            cancelled = false,
            isUpdate = true,
            upToDate = true,
            packId = pid,
            name = displayName,
            version = oldVersion,
            archetype = archetype,
            termsCount = oldNt,
            entriesCount = oldNe,
            addedTerms = 0,
            addedEntries = 0,
            usage = usage,
            warnings = emptyList(),
            updateSummary = updateSummary,
            provider = prov.provider,
            model = prov.model,
            forked = false,
            sourcePackId = pid,
        )

        if (newTerms.isEmpty() && newEntries.isEmpty()) {
            return upToDateResult()
        }

        val rawUpdate = JSONObject().apply {
            put(
                "meta",
                JSONObject().apply {
                    put("id", pid)
                    put("name", displayName)
                    put("src_lang", srcLang)
                    put("dest_lang", destLang)
                    put("version", newVersion)
                    put("archetype", archetype)
                    put("source", mergedSource)
                    put("description", oldDesc)
                    put("updated_at", todayIso())
                },
            )
            put("terms", JSONObject(newTerms as Map<*, *>))
            put("entries", JSONArray(newEntries))
        }

        val (normalized, warnings) = try {
            validateAndNormalizePackData(
                rawUpdate,
                fallbackName = displayName,
                fallbackId = pid,
                srcLang = srcLang,
                destLang = destLang,
                isZh = isZh,
            )
        } catch (_: IllegalArgumentException) {
            return upToDateResult()
        }

        if (isFork) {
            val (forkedPack, addedT, addedE) = buildStandaloneForkPack(normalized)
            if (addedT == 0 && addedE == 0) {
                return upToDateResult()
            }
            val savedFile = gamePackManager.saveUserPack(forkedPack)
            return PackBuildResult(
                cancelled = false,
                isUpdate = true,
                upToDate = false,
                packId = forkedPack.packId,
                name = forkedPack.meta.name,
                version = newVersion,
                archetype = archetype,
                filePath = savedFile?.absolutePath.orEmpty(),
                termsCount = forkedPack.terms.size,
                entriesCount = forkedPack.entries.size,
                addedTerms = addedT,
                addedEntries = addedE,
                usage = usage,
                warnings = warnings,
                updateSummary = updateSummary,
                provider = prov.provider,
                model = prov.model,
                forked = true,
                sourcePackId = pid,
            )
        }

        val saved = gamePackManager.savePackData(preserveExistingPackId(normalized), mergeExisting = true)
        val addedT = max(0, saved.termsCount - oldNt)
        val addedE = max(0, saved.entriesCount - oldNe)
        return PackBuildResult(
            cancelled = false,
            isUpdate = true,
            upToDate = (addedT == 0 && addedE == 0),
            packId = saved.packId,
            name = displayName,
            version = newVersion,
            archetype = archetype,
            filePath = saved.file?.absolutePath.orEmpty(),
            termsCount = saved.termsCount,
            entriesCount = saved.entriesCount,
            addedTerms = addedT,
            addedEntries = addedE,
            usage = usage,
            warnings = warnings,
            updateSummary = updateSummary,
            provider = prov.provider,
            model = prov.model,
            forked = false,
            sourcePackId = pid,
        )
    }

    companion object {
        fun isOfficialPack(packId: String, origin: String = ""): Boolean {
            val pid = packId.trim()
            return pid in BUILTIN_PROTECTED_PACK_IDS ||
                origin.trim().equals(PACK_ORIGIN_OFFICIAL, ignoreCase = true)
        }

        fun resolveForkPackIdentity(
            sourcePackId: String,
            sourceName: String,
            existingIds: Set<String>,
        ): Pair<String, String> {
            val pid = sourcePackId.trim()
            val name = sourceName.trim().ifEmpty { pid }
            val baseId = "${pid}_personal"
            if (baseId !in existingIds) {
                return baseId to "${name}（个人版）"
            }
            var n = 2
            while ("${pid}_personal_$n" in existingIds) {
                n++
            }
            return "${pid}_personal_$n" to "${name}（个人版 $n）"
        }

        fun defaultHttpClient(): OkHttpClient {
            return FoxoHttpClient.baseClient.newBuilder()
                .connectTimeout(15, TimeUnit.SECONDS)
                .readTimeout(90, TimeUnit.SECONDS)
                .writeTimeout(30, TimeUnit.SECONDS)
                .retryOnConnectionFailure(true)
                .build()
        }

        fun resolveProvider(settings: FoxoSettings): PackBuilderProviderInfo {
            val isZh = !settings.language.lowercase().startsWith("en")
            return resolveProvider(settings.ai, settings.translationMode, isZh = isZh)
        }

        fun resolveProvider(
            aiConfig: AiConfig,
            translationMode: TranslationMode,
            isZh: Boolean = true,
        ): PackBuilderProviderInfo {
            val baseUrl = aiConfig.baseUrl.trim()
            val apiKey = aiConfig.apiKey.trim()
            val configuredModel = aiConfig.model.trim()

            if (translationMode != TranslationMode.ONLINE) {
                return PackBuilderProviderInfo(
                    supported = false,
                    baseUrl = baseUrl,
                    apiKey = apiKey,
                    model = configuredModel,
                    configuredModel = configuredModel,
                    reason = if (isZh) {
                        "当前处于本地词库模式。软件内制作专属词库需要开启「在线 AI」模式并配置阿里云百炼（Qwen）或 DeepSeek 接口。"
                    } else {
                        "Local Pack mode is active. In-app AI pack building requires Online AI mode with Alibaba Bailian (Qwen) or DeepSeek."
                    },
                )
            }

            val host = parseHost(baseUrl)
            val provider: String
            val providerLabel: String
            when {
                BAILIAN_HOST_KEYWORDS.any { it in host } -> {
                    provider = "qwen"
                    providerLabel = if (isZh) "阿里云百炼 (Qwen)" else "Alibaba Bailian (Qwen)"
                }
                DEEPSEEK_HOST_KEYWORDS.any { it in host } -> {
                    provider = "deepseek"
                    providerLabel = "DeepSeek"
                }
                else -> {
                    return PackBuilderProviderInfo(
                        supported = false,
                        baseUrl = baseUrl,
                        apiKey = apiKey,
                        model = configuredModel,
                        configuredModel = configuredModel,
                        reason = if (isZh) {
                            "软件内制作专属词库仅支持阿里云百炼（Qwen）与 DeepSeek 官方接口；请前往「设置 -> 翻译源」切换后再试。"
                        } else {
                            "In-app AI pack building supports only Alibaba Bailian (Qwen) and DeepSeek official endpoints. Switch in Settings -> Translation."
                        },
                    )
                }
            }

            if (apiKey.isEmpty()) {
                return PackBuilderProviderInfo(
                    supported = false,
                    provider = provider,
                    providerLabel = providerLabel,
                    baseUrl = baseUrl,
                    apiKey = apiKey,
                    model = configuredModel,
                    configuredModel = configuredModel,
                    reason = if (isZh) {
                        "尚未填写 $providerLabel 的 API Key，请先前往「设置 -> 翻译源」填写后再制作。"
                    } else {
                        "No API Key configured for $providerLabel. Add it in Settings -> Translation first."
                    },
                )
            }

            var effectiveModel = configuredModel
            var borrowed = false
            if (provider == "qwen") {
                if (effectiveModel.isEmpty()) {
                    effectiveModel = "qwen-flash"
                } else if (effectiveModel.lowercase().startsWith("qwen-mt")) {
                    effectiveModel = "qwen-flash"
                    borrowed = true
                }
            } else if (provider == "deepseek") {
                if (effectiveModel.isEmpty()) {
                    effectiveModel = "deepseek-flash"
                }
            }

            val reason = if (borrowed) {
                if (isZh) {
                    "当前翻译模型 $configuredModel 为专用翻译模型，制作词库将临时借用同账号的 $effectiveModel（不改动日常翻译配置）。"
                } else {
                    "Daily model $configuredModel is translation-only; pack builder will temporarily use $effectiveModel under the same key without changing your translation settings."
                }
            } else {
                ""
            }

            return PackBuilderProviderInfo(
                supported = true,
                provider = provider,
                providerLabel = providerLabel,
                baseUrl = baseUrl,
                apiKey = apiKey,
                model = effectiveModel,
                configuredModel = configuredModel,
                borrowedModel = borrowed,
                reason = reason,
            )
        }

        fun applyWebSearchOptions(
            payload: JSONObject,
            provider: String,
            enableSearch: Boolean = true,
        ): JSONObject {
            val modelL = payload.optString("model", "").lowercase()
            val prov = provider.lowercase()
            if (prov == "deepseek") {
                if ("reasoner" !in modelL) {
                    payload.put("thinking", JSONObject().put("type", "disabled"))
                }
                if (enableSearch) {
                    payload.put(
                        "tools",
                        JSONArray()
                            .put(
                                JSONObject()
                                    .put("type", "deepseek_web_search")
                                    .put("name", "deepseek_web_search"),
                            )
                            .put(
                                JSONObject()
                                    .put("type", "deepseek_read_url")
                                    .put("name", "deepseek_read_url"),
                            ),
                    )
                }
            } else if (prov == "qwen") {
                payload.put("enable_thinking", false)
                if (enableSearch) {
                    payload.put("enable_search", true)
                    payload.put(
                        "search_options",
                        JSONObject()
                            .put("search_strategy", "turbo")
                            .put("forced_search", true),
                    )
                }
            }
            return payload
        }

        fun stripUnsupportedParams(payload: JSONObject, errText: String): Boolean {
            val low = errText.lowercase()
            var removed = false
            val allKeys = listOf("tools", "search_options", "enable_search", "thinking", "enable_thinking", "response_format")
            for (key in allKeys) {
                if (!payload.has(key)) continue
                if (key in low || "search" in low || "tool" in low || "thinking" in low || "response_format" in low) {
                    payload.remove(key)
                    removed = true
                }
            }
            if (!removed) {
                for (key in listOf("tools", "search_options", "enable_search", "response_format")) {
                    if (payload.has(key)) {
                        payload.remove(key)
                        removed = true
                    }
                }
            }
            return removed
        }

        fun validateAndNormalizePackData(
            rawData: JSONObject,
            fallbackName: String = "",
            fallbackId: String = "",
            srcLang: String = "ja",
            destLang: String = "zh-CN",
            isZh: Boolean = true,
        ): Pair<GamePack, List<String>> {
            val warnings = ArrayList<String>()
            val rawMeta = rawData.optJSONObject("meta")
            val rawName = rawMeta?.optString("name", "")?.trim().orEmpty()
            val rawId = rawMeta?.optString("id", "")?.trim().orEmpty()
            var displayName = rawName.ifEmpty { fallbackName.trim() }
            val effectiveFallbackId = rawId.ifEmpty { fallbackId.trim() }
            val packId = slugifyPackId(
                displayName.ifEmpty { effectiveFallbackId },
                suggestedId = effectiveFallbackId,
            )
            if (displayName.isEmpty()) {
                displayName = packId
            }

            val rawArch = rawMeta?.optString("archetype", "")?.trim()?.lowercase().orEmpty()
            val rawOrigin = rawMeta?.optString("origin", "")?.trim()?.lowercase().orEmpty()
            val origin = if (rawOrigin == PACK_ORIGIN_OFFICIAL || rawOrigin == PACK_ORIGIN_PERSONAL) rawOrigin else ""
            val forkedFrom = rawMeta?.optString("forked_from", "")?.trim().orEmpty()
            val meta = GamePackMeta(
                id = packId,
                name = displayName,
                srcLang = rawMeta?.optString("src_lang", "")?.trim()?.ifEmpty { srcLang } ?: srcLang,
                destLang = rawMeta?.optString("dest_lang", "")?.trim()?.ifEmpty { destLang } ?: destLang,
                version = rawMeta?.optString("version", "")?.trim()?.ifEmpty { "1.0.0" } ?: "1.0.0",
                description = rawMeta?.optString("description", "")?.trim().orEmpty(),
                archetype = if (rawArch in GAME_ARCHETYPES) rawArch else "",
                source = rawMeta?.optString("source", "")?.trim().orEmpty(),
                updatedAt = rawMeta?.optString("updated_at", "")?.trim()?.ifEmpty { todayIso() } ?: todayIso(),
                origin = origin,
                forkedFrom = forkedFrom,
            )

            val termsMap = LinkedHashMap<String, String>()
            val rawTerms = rawData.optJSONObject("terms")
            if (rawTerms != null) {
                val keys = rawTerms.keys()
                while (keys.hasNext()) {
                    val k = keys.next()
                    val ks = k.trim()
                    val vs = rawTerms.optString(k, "").trim()
                    if (ks.isEmpty() || vs.isEmpty()) continue
                    if (ks.length > 60 || vs.length > 80) {
                        warnings.add(
                            if (isZh) "跳过过长术语：${ks.take(24)}" else "Skipped overlong term: ${ks.take(24)}",
                        )
                        continue
                    }
                    if (ks == vs) continue
                    termsMap[ks] = vs
                }
            }

            val entriesList = ArrayList<GamePackEntry>()
            val seenSrc = HashSet<String>()
            val rawEntries = rawData.optJSONArray("entries")
            if (rawEntries != null) {
                for (i in 0 until rawEntries.length()) {
                    val item = rawEntries.optJSONObject(i) ?: continue
                    val src = (item.optString("src", "").ifBlank {
                        item.optString("jp", "").ifBlank { item.optString("original", "") }
                    }).trim()
                    val dst = (item.optString("dst", "").ifBlank {
                        item.optString("zh", "").ifBlank { item.optString("translated", "") }
                    }).trim()
                    if (src.isEmpty() || dst.isEmpty() || src == dst) continue

                    val rawCat = item.optString("category", "ui").trim().lowercase()
                    val cat = if (rawCat in ALLOWED_ENTRY_CATEGORIES) rawCat else "ui"
                    val title = item.optString("title", "").trim()
                    val enabled = item.optBoolean("enabled", true)

                    val srcPlaceholders = RE_PACK_PLACEHOLDER.findAll(src)
                        .mapNotNull { it.groupValues[1].toIntOrNull() }
                        .toList()
                    val dstPlaceholders = RE_PACK_PLACEHOLDER.findAll(dst)
                        .mapNotNull { it.groupValues[1].toIntOrNull() }
                        .toList()
                    if (srcPlaceholders.isNotEmpty() || dstPlaceholders.isNotEmpty()) {
                        val (_, srcNums) = extractNumberTemplate(src)
                        val expectedN = max(srcPlaceholders.size, srcNums.size)
                        if (dstPlaceholders.isNotEmpty() && (expectedN == 0 || dstPlaceholders.max() >= expectedN)) {
                            warnings.add(
                                if (isZh) "跳过占位符不匹配词条：${src.take(24)}"
                                else "Skipped mismatched placeholder entry: ${src.take(24)}",
                            )
                            continue
                        }
                    }

                    val normKey = normalizeForMatch(src).ifEmpty { src }
                    if (!seenSrc.add(normKey)) continue

                    entriesList.add(
                        GamePackEntry(
                            category = cat,
                            title = title,
                            src = src,
                            dst = dst,
                            enabled = enabled,
                        ),
                    )
                }
            }

            if (termsMap.isEmpty() && entriesList.isEmpty()) {
                throw IllegalArgumentException(
                    if (isZh) "词库包中未包含有效的 terms 或 entries 词条。"
                    else "Game pack contains no valid terms or entries.",
                )
            }

            return GamePack(
                packId = packId,
                meta = meta,
                termsMap = termsMap,
                entriesList = entriesList,
            ) to warnings
        }
    }
}
