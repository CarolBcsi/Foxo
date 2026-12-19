package com.foxo.android.pack

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.text.Normalizer
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

private val RE_NUM = Regex("""\d+(?:\.\d+)?""")
private val RE_PLACEHOLDER = Regex("""\{(\d+)\}""")
private val RE_NOISE_PUNCT = Regex(
    """[\s\u3000・•·,，.。、!！?？:：;；「」『』【】\[\]\uFF3B\uFF3D()（）~～\-ー―◆◇♦♢●○■□▲△▼▽★☆✦✧❖▶▷►▻▸◂◀◁]+"""
)
private val RE_HAS_KANA = Regex("""[\u3040-\u309F\u30A0-\u30FF]""")
private val RE_REAL_JA_CHAR = Regex(
    """[\u3040-\u3096\u30A1-\u30FA\u31F0-\u31FF\uFF66-\uFF9D\u4E00-\u9FFF\u3400-\u4DBF]"""
)

private val VALID_JA_LEADING_PREFIXES: Set<Char> = (
    "総全大中小超極真偽未非無不反再初各毎自敵他現元前後上下左右内外高低強弱" +
        "長短多少単複半純副主仮追連特最第約計新旧正悪善神魔聖暗光火水風雷氷土草木" +
        "金銀銅鉄星月日空海山森花竜龍鬼王姫男女おごのをにはがでともやへ"
    ).toSet()

private val RE_PASSTHROUGH_LINE = Regex("""^[\d\s.,:%+\-/()\[\]（）Lv\.・•×xX★☆]+$""")
private val RE_SET_BONUS_PREFIX = Regex(
    """^[・•·●○◆◇■□\-ー\s]*(\d+)\s*点?\s*セット(?:効果)?\s*[:：]\s*(.+)$""",
    RegexOption.DOT_MATCHES_ALL,
)
private val RE_SET_BONUS_LINE = Regex(
    """^\s*[・•·●○◆◇■□\-ー]?\s*\d+\s*点?\s*セット(?:効果)?\s*[:：]"""
)
private val RE_ENHANCE_OR_STAT_SUFFIX = Regex("""^(.+?)\s*[+＋]\s*(\d+(?:\.\d+)?[%％]?)\s*$""")
private val RE_LEVEL_SUFFIX = Regex("""^(.+?)\s+(Lv\.?\s*\d+)\s*$""", RegexOption.IGNORE_CASE)

private val RE_OCR_NUM_SPACE = Regex("""(?<=\d)[ \t]+(?=%|\.\d)""")
private val RE_OCR_DOT_SPACE = Regex("""(?<=\d\.)[ \t]+(?=\d)""")
private val RE_OCR_TEN_PCT_SPACE = Regex("""(?<=\d)[ \t](?=\d(?:[ \t]*%))""")
private val RE_PH_OR_NUM = Regex("""(\{\d+\})|(\d+(?:\.\d+)?)""")

private fun isAsciiOnly(s: String): Boolean = s.all { it.code < 128 }

private fun translateFullwidthNums(text: String): String {
    val sb = StringBuilder(text.length)
    for (ch in text) {
        when (ch) {
            in '０'..'９' -> sb.append(('0'.code + (ch.code - '０'.code)).toChar())
            '％' -> sb.append('%')
            '．' -> sb.append('.')
            else -> sb.append(ch)
        }
    }
    return sb.toString()
}

fun isSafeLeadingIconNoiseChar(ch: Char): Boolean {
    if (ch.isWhitespace()) return false
    if (ch.code < 128 && (ch.isLetterOrDigit() || ch == '+' || ch == '-')) return false
    if (ch in '０'..'９' || ch == '＋' || ch == '－' || ch in '\uFF21'..'\uFF3A' || ch in '\uFF41'..'\uFF5A') {
        return false
    }
    if (ch in VALID_JA_LEADING_PREFIXES) return false
    return true
}

fun stripLeadingIconNoiseCandidate(text: String?): String? {
    if (text.isNullOrEmpty()) return null
    val stripped = text.trim()
    if (stripped.length < 4) return null
    if (!isSafeLeadingIconNoiseChar(stripped[0])) return null
    val tail = stripped.substring(1).trimStart()
    if (tail.length < 3) return null
    val jaCount = RE_REAL_JA_CHAR.findAll(tail).count()
    if (jaCount < 2) return null
    return tail
}

fun stripKanaDiacritics(text: String?): String {
    if (text.isNullOrEmpty()) return ""
    val decomposed = Normalizer.normalize(text, Normalizer.Form.NFD)
    val sb = StringBuilder(decomposed.length)
    for (ch in decomposed) {
        if (ch != '\u3099' && ch != '\u309A') {
            sb.append(ch)
        }
    }
    return Normalizer.normalize(sb.toString(), Normalizer.Form.NFC)
}

fun normalizeForMatch(text: String?): String {
    if (text.isNullOrBlank()) return ""
    val nfkc = Normalizer.normalize(text.trim(), Normalizer.Form.NFKC)
    return RE_NOISE_PUNCT.replace(nfkc, "").lowercase()
}

fun charBigrams(text: String?): Set<String> {
    if (text.isNullOrEmpty() || text.length < 2) return emptySet()
    val out = HashSet<String>(text.length)
    for (i in 0 until text.length - 1) {
        out.add(text.substring(i, i + 2))
    }
    return out
}

fun extractNumberTemplate(text: String?): Pair<String, List<String>> {
    if (text.isNullOrEmpty()) return "" to emptyList()
    var cleaned = translateFullwidthNums(text)
    cleaned = RE_OCR_DOT_SPACE.replace(cleaned, "")
    cleaned = RE_OCR_NUM_SPACE.replace(cleaned, "")
    cleaned = RE_OCR_TEN_PCT_SPACE.replace(cleaned, "")
    cleaned = RE_OCR_NUM_SPACE.replace(cleaned, "")

    val nums = mutableListOf<String>()
    val templated = RE_PH_OR_NUM.replace(cleaned) { m ->
        val ph = m.groups[1]?.value
        if (ph != null) {
            ph
        } else {
            val idx = nums.size
            nums.add(m.groups[2]?.value ?: m.value)
            "{$idx}"
        }
    }
    return templated to nums
}

fun buildDstTemplate(srcRaw: String, dstRaw: String): String {
    if (RE_PLACEHOLDER.containsMatchIn(dstRaw)) return dstRaw
    val (_, srcNums) = extractNumberTemplate(srcRaw)
    if (srcNums.isEmpty()) return dstRaw

    val dstMatches = RE_NUM.findAll(dstRaw).toList()
    if (dstMatches.size != srcNums.size) {
        var out = dstRaw
        val usedIdx = HashSet<Int>()
        for ((idx, numStr) in srcNums.withIndex()) {
            if (idx in usedIdx) continue
            val pat = Regex("""(?<!\d)(?<!\{)${Regex.escape(numStr)}(?!\d)(?!\})""")
            if (pat.containsMatchIn(out)) {
                var replaced = false
                out = pat.replace(out) { mr ->
                    if (!replaced) {
                        replaced = true
                        "{$idx}"
                    } else {
                        mr.value
                    }
                }
                usedIdx.add(idx)
            }
        }
        return out
    }

    val srcValPositions = HashMap<String, ArrayDeque<Int>>()
    for ((idx, numStr) in srcNums.withIndex()) {
        srcValPositions.getOrPut(numStr) { ArrayDeque() }.addLast(idx)
    }

    var mappedIndices: MutableList<Int>? = ArrayList(dstMatches.size)
    for (m in dstMatches) {
        val queue = srcValPositions[m.value]
        if (queue != null && queue.isNotEmpty()) {
            mappedIndices!!.add(queue.removeFirst())
        } else {
            mappedIndices = null
            break
        }
    }
    val finalIndices = mappedIndices ?: List(dstMatches.size) { it }

    val sb = StringBuilder(dstRaw.length + 8)
    var last = 0
    for (i in dstMatches.indices) {
        val m = dstMatches[i]
        sb.append(dstRaw, last, m.range.first)
        sb.append('{').append(finalIndices[i]).append('}')
        last = m.range.last + 1
    }
    sb.append(dstRaw, last, dstRaw.length)
    return sb.toString()
}

fun fillTemplate(
    dstTemplate: String,
    nums: List<String>,
    missingPlaceholder: String? = null,
): String {
    if (nums.isEmpty() && missingPlaceholder == null) return dstTemplate
    return RE_PLACEHOLDER.replace(dstTemplate) { m ->
        val idx = m.groupValues[1].toIntOrNull() ?: -1
        if (idx in nums.indices) {
            nums[idx]
        } else {
            missingPlaceholder ?: m.value
        }
    }
}

fun indelNormalizedSimilarity(a: String, b: String, scoreCutoff: Double = 0.0): Double {
    val n = a.length
    val m = b.length
    if (n == 0 && m == 0) return 1.0
    if (n == 0 || m == 0) return 0.0
    val totalLen = n + m
    val upperBound = (2.0 * min(n, m)) / totalLen
    if (upperBound < scoreCutoff) return 0.0
    if (a == b) return 1.0

    val shortStr: String
    val longStr: String
    if (n <= m) {
        shortStr = a
        longStr = b
    } else {
        shortStr = b
        longStr = a
    }
    val slen = shortStr.length
    val llen = longStr.length
    var prev = IntArray(slen + 1)
    var curr = IntArray(slen + 1)
    for (i in 1..llen) {
        val lc = longStr[i - 1]
        for (j in 1..slen) {
            curr[j] = if (lc == shortStr[j - 1]) {
                prev[j - 1] + 1
            } else {
                max(prev[j], curr[j - 1])
            }
        }
        val tmp = prev
        prev = curr
        curr = tmp
    }
    val lcs = prev[slen]
    val ratio = (2.0 * lcs) / totalLen
    return if (ratio >= scoreCutoff) ratio else 0.0
}

val BUILTIN_PROTECTED_PACK_IDS: Set<String> = setOf("azur_promilia")
val RESERVED_PACK_IDS: Set<String> = setOf("none", "__global__", "con", "prn", "aux", "nul")
const val PACK_ORIGIN_OFFICIAL = "official"
const val PACK_ORIGIN_PERSONAL = "personal"

data class GamePackMeta(
    val id: String,
    val name: String,
    val srcLang: String = "ja",
    val destLang: String = "zh-CN",
    val version: String = "1.0.0",
    val description: String = "",
    val archetype: String = "",
    val source: String = "",
    val updatedAt: String = "",
    val origin: String = "",
    val forkedFrom: String = "",
)

data class GamePackEntry(
    val category: String = "skill",
    val title: String = "",
    val src: String,
    val dst: String,
    val enabled: Boolean = true,
)

data class GamePackSummary(
    val id: String,
    val name: String,
    val version: String,
    val termsCount: Int,
    val entriesCount: Int,
    val updatedAt: String = "",
    val canDelete: Boolean = false,
    val canAiUpdate: Boolean = true,
    val origin: String = "",
    val isOfficial: Boolean = false,
)

data class SavedPackInfo(
    val packId: String,
    val file: File?,
    val termsCount: Int,
    val entriesCount: Int,
)

class GamePack(
    val packId: String,
    val meta: GamePackMeta,
    termsMap: Map<String, String>,
    entriesList: List<GamePackEntry>,
) {
    val name: String get() = meta.name.ifBlank { packId }
    val terms: Map<String, String> = LinkedHashMap(termsMap)
    val entries: List<GamePackEntry> = entriesList.toList()

    private val cacheLock = Any()
    private val fuzzyCacheMax = 512
    private val fuzzyCache = object : LinkedHashMap<Pair<String, Int>, String?>(64, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Pair<String, Int>, String?>?): Boolean {
            return size > fuzzyCacheMax
        }
    }
    // Sentinel for cached negative misses (LinkedHashMap stores null values cleanly, distinguish via containsKey)

    private val termsExact = HashMap<String, String>()
    private val termsLower = HashMap<String, String>()
    private val termsNorm = HashMap<String, String>()
    private val termsKanaBase = HashMap<String, String?>()

    private data class SkeletonTarget(val dstTemplate: String, val expectedNumCount: Int)
    private data class FuzzyCandidate(val normSkeleton: String, val dstTemplate: String, val expectedNumCount: Int)

    private val entryExact = HashMap<String, String>()
    private val entrySkel = HashMap<String, SkeletonTarget>()
    private val entryKanaBase = HashMap<String, String?>()
    private val fuzzyCandidates = ArrayList<FuzzyCandidate>()
    private val fuzzyNgramIndex = HashMap<String, MutableList<Int>>()

    init {
        buildIndex()
    }

    private fun buildIndex() {
        synchronized(cacheLock) {
            fuzzyCache.clear()
        }
        termsExact.clear()
        termsLower.clear()
        termsNorm.clear()
        termsKanaBase.clear()

        for ((k, v) in terms) {
            if (k.isBlank() || v.isBlank()) continue
            val ks = k.trim()
            termsExact[ks] = v
            if (isAsciiOnly(ks)) {
                termsLower[ks.lowercase()] = v
            }
            val normK = normalizeForMatch(ks)
            if (normK.length >= 2 && !termsNorm.containsKey(normK)) {
                termsNorm[normK] = v
            }
            if (normK.length >= 3 && RE_HAS_KANA.containsMatchIn(normK)) {
                val baseK = stripKanaDiacritics(normK)
                if (!termsKanaBase.containsKey(baseK)) {
                    termsKanaBase[baseK] = v
                } else if (termsKanaBase[baseK] != v) {
                    termsKanaBase[baseK] = null
                }
            }
        }

        entryExact.clear()
        entrySkel.clear()
        entryKanaBase.clear()
        fuzzyCandidates.clear()
        fuzzyNgramIndex.clear()

        for (item in entries) {
            if (!item.enabled) continue
            val src = item.src.trim()
            val dst = item.dst.trim()
            if (src.isEmpty() || dst.isEmpty()) continue

            entryExact[src] = dst
            val (srcTpl, srcNums) = extractNumberTemplate(src)
            val maxPh = RE_PLACEHOLDER.findAll(srcTpl)
                .mapNotNull { it.groupValues[1].toIntOrNull() }
                .maxOrNull()
            val numCount = max(srcNums.size, if (maxPh != null) maxPh + 1 else 0)
            val dstTpl = buildDstTemplate(src, dst)
            val normSkel = normalizeForMatch(srcTpl)

            if (normSkel.isNotEmpty()) {
                entrySkel[normSkel] = SkeletonTarget(dstTpl, numCount)
                if (numCount == 0 && normSkel.length >= 3 && RE_HAS_KANA.containsMatchIn(normSkel)) {
                    val baseK = stripKanaDiacritics(normSkel)
                    if (!entryKanaBase.containsKey(baseK)) {
                        entryKanaBase[baseK] = dstTpl
                    } else if (entryKanaBase[baseK] != dstTpl) {
                        entryKanaBase[baseK] = null
                    }
                }
                if (normSkel.length >= 6) {
                    val candIdx = fuzzyCandidates.size
                    fuzzyCandidates.add(FuzzyCandidate(normSkel, dstTpl, numCount))
                    for (bg in charBigrams(normSkel)) {
                        fuzzyNgramIndex.getOrPut(bg) { ArrayList(4) }.add(candIdx)
                    }
                }
            }
        }
    }

    fun matchTerm(text: String?): String? {
        if (text.isNullOrBlank()) return null
        val key = text.trim()
        termsExact[key]?.let { return it }
        if (isAsciiOnly(key)) {
            termsLower[key.lowercase()]?.let { return it }
        }
        val normK = normalizeForMatch(key)
        if (normK.length >= 2) {
            termsNorm[normK]?.let { return it }
        }
        if (normK.length >= 3 && RE_HAS_KANA.containsMatchIn(normK)) {
            return termsKanaBase[stripKanaDiacritics(normK)]
        }
        return null
    }

    private fun recallPrefixCandidates(
        qSkel: String,
        qBigrams: Set<String>? = null,
        counts: Map<Int, Int>? = null,
    ): List<FuzzyCandidate> {
        if (fuzzyCandidates.size <= 64) return fuzzyCandidates
        val bigrams = qBigrams ?: charBigrams(qSkel)
        if (bigrams.isEmpty()) return emptyList()
        val hitCounts = counts ?: run {
            val map = HashMap<Int, Int>()
            for (bg in bigrams) {
                val idxs = fuzzyNgramIndex[bg] ?: continue
                for (idx in idxs) {
                    map[idx] = (map[idx] ?: 0) + 1
                }
            }
            map
        }
        if (hitCounts.isEmpty()) return emptyList()
        val minHits = max(4, (bigrams.size * 0.45).toInt())
        return hitCounts.entries
            .asSequence()
            .filter { it.value >= minHits }
            .sortedWith(compareByDescending<Map.Entry<Int, Int>> { it.value }.thenByDescending { it.key })
            .take(48)
            .map { fuzzyCandidates[it.key] }
            .toList()
    }

    private fun matchTruncatedPrefix(
        normSkel: String,
        liveNums: List<String>,
        fuzzyThreshold: Double = 0.86,
        qBigrams: Set<String>? = null,
        counts: Map<Int, Int>? = null,
    ): String? {
        if (normSkel.length < 12 || fuzzyCandidates.isEmpty()) return null
        val minRatio = max(0.86, fuzzyThreshold)

        fun scorePrefix(qSkel: String, qNums: List<String>, cands: List<FuzzyCandidate>): String? {
            val qLen = qSkel.length
            if (qLen < 12 || cands.isEmpty()) return null
            val numLive = qNums.size
            val headLen = min(qLen, max(6, qLen / 3))
            val qHead = qSkel.substring(0, headLen)
            val scored = ArrayList<Pair<Double, String>>()

            for (cand in cands) {
                val candSkel = cand.normSkeleton
                val cLen = candSkel.length
                if (cLen <= qLen) continue
                if (cand.expectedNumCount > 0) {
                    if ((qLen.toDouble() / cLen.toDouble()) < 0.50) continue
                    if (numLive < 1 || numLive > cand.expectedNumCount) continue
                } else {
                    if ((qLen.toDouble() / cLen.toDouble()) < 0.50 && qLen < 18) continue
                }

                val headCand = candSkel.substring(0, min(cLen, headLen + 2))
                if (indelNormalizedSimilarity(headCand, qHead, scoreCutoff = 0.72) < 0.72) {
                    continue
                }

                var bestCandR = 0.0
                for (delta in intArrayOf(0, 1, 2, -1, -2)) {
                    val sl = max(1, min(cLen, qLen + delta))
                    val bodyCand = candSkel.substring(0, sl)
                    val r = indelNormalizedSimilarity(bodyCand, qSkel, scoreCutoff = minRatio)
                    if (r > bestCandR) {
                        bestCandR = r
                        if (bestCandR >= 0.99) break
                    }
                }
                if (bestCandR >= minRatio) {
                    scored.add(bestCandR to cand.dstTemplate)
                }
            }

            if (scored.isEmpty()) return null
            scored.sortByDescending { it.first }
            val (bestR, bestDst) = scored[0]
            var secondR = 0.0
            for (i in 1 until scored.size) {
                if (scored[i].second != bestDst) {
                    secondR = scored[i].first
                    break
                }
            }
            if (secondR >= minRatio && (bestR - secondR) < 0.08) return null
            return fillTemplate(bestDst, qNums, missingPlaceholder = "…")
        }

        val cands1 = recallPrefixCandidates(normSkel, qBigrams = qBigrams, counts = counts)
        scorePrefix(normSkel, liveNums, cands1)?.let { return it }

        if (normSkel.length >= 26) {
            for (frac in doubleArrayOf(0.70, 0.65)) {
                val cut = (normSkel.length * frac).toInt()
                var subQ = normSkel.substring(0, cut)
                val lastOpen = subQ.lastIndexOf('{')
                if (lastOpen != -1 && !subQ.substring(lastOpen).contains('}')) {
                    subQ = subQ.substring(0, lastOpen)
                }
                if (subQ.length >= 18) {
                    val keptPh = RE_PLACEHOLDER.findAll(subQ).mapNotNull { it.groupValues[1].toIntOrNull() }.toList()
                    val subNums = if (keptPh.isNotEmpty()) {
                        val takeCount = min(liveNums.size, (keptPh.maxOrNull() ?: -1) + 1)
                        liveNums.take(takeCount)
                    } else {
                        emptyList()
                    }
                    val cands2 = recallPrefixCandidates(subQ)
                    scorePrefix(subQ, subNums, cands2)?.let { return it }
                }
            }
        }
        return null
    }

    fun matchEntry(text: String?, fuzzyThreshold: Double = 0.86, allowFuzzy: Boolean = true): String? {
        if (text.isNullOrBlank() || entries.isEmpty()) return null
        val s = text.trim()
        if (s.isEmpty()) return null

        entryExact[s]?.let { return it }

        val (srcTpl, liveNums) = extractNumberTemplate(s)
        val normSkel = normalizeForMatch(srcTpl)
        if (normSkel.isEmpty()) return null

        entrySkel[normSkel]?.let { target ->
            if (target.expectedNumCount == 0 || liveNums.size == target.expectedNumCount) {
                return fillTemplate(target.dstTemplate, liveNums)
            }
        }

        if (liveNums.isEmpty() && normSkel.length >= 3 && RE_HAS_KANA.containsMatchIn(normSkel)) {
            entryKanaBase[stripKanaDiacritics(normSkel)]?.let { return it }
        }

        if (!allowFuzzy || normSkel.length < 8 || fuzzyCandidates.isEmpty()) return null

        val threshKey = (fuzzyThreshold * 1000.0).toInt()
        val cacheKey = s to threshKey
        synchronized(cacheLock) {
            if (fuzzyCache.containsKey(cacheKey)) {
                return fuzzyCache[cacheKey]
            }
        }

        val res = matchFuzzyAndPrefix(normSkel, liveNums, fuzzyThreshold)
        synchronized(cacheLock) {
            fuzzyCache[cacheKey] = res
        }
        return res
    }

    private fun matchFuzzyAndPrefix(
        normSkel: String,
        liveNums: List<String>,
        fuzzyThreshold: Double,
    ): String? {
        var qBigrams: Set<String>? = null
        var counts: HashMap<Int, Int>? = null
        val qLen = normSkel.length

        val candidates: List<FuzzyCandidate> = if (fuzzyCandidates.size <= 64) {
            fuzzyCandidates
        } else {
            val bgs = charBigrams(normSkel)
            if (bgs.isEmpty()) return null
            qBigrams = bgs
            val hitMap = HashMap<Int, Int>()
            for (bg in bgs) {
                val idxs = fuzzyNgramIndex[bg] ?: continue
                for (idx in idxs) {
                    hitMap[idx] = (hitMap[idx] ?: 0) + 1
                }
            }
            if (hitMap.isEmpty()) return null
            counts = hitMap
            val minHits = max(2, (bgs.size * 0.35).toInt())
            val lenMatched = hitMap.entries.filter { (idx, _) ->
                val cLen = fuzzyCandidates[idx].normSkeleton.length
                abs(qLen - cLen) <= max(qLen, cLen) * 0.25
            }
            var ranked = lenMatched.filter { it.value >= minHits }
                .sortedWith(compareByDescending<Map.Entry<Int, Int>> { it.value }.thenByDescending { it.key })
            if (ranked.isEmpty()) {
                ranked = lenMatched.sortedWith(compareByDescending<Map.Entry<Int, Int>> { it.value }.thenByDescending { it.key })
            }
            ranked.take(32).map { fuzzyCandidates[it.key] }
        }

        var bestRatio = 0.0
        var bestTpl: String? = null
        for (cand in candidates) {
            val cLen = cand.normSkeleton.length
            if (abs(qLen - cLen) > max(qLen, cLen) * 0.25) continue
            if (cand.expectedNumCount > 0 && liveNums.size != cand.expectedNumCount) continue
            val ratio = indelNormalizedSimilarity(cand.normSkeleton, normSkel, scoreCutoff = fuzzyThreshold)
            if (ratio >= fuzzyThreshold && ratio > bestRatio) {
                bestRatio = ratio
                bestTpl = cand.dstTemplate
            }
        }

        if (bestTpl != null) {
            return fillTemplate(bestTpl, liveNums)
        }

        return matchTruncatedPrefix(
            normSkel = normSkel,
            liveNums = liveNums,
            fuzzyThreshold = fuzzyThreshold,
            qBigrams = qBigrams,
            counts = counts,
        )
    }

    private fun matchSingle(
        text: String,
        fuzzyThreshold: Double = 0.86,
        allowFuzzy: Boolean = true,
        allowLeadingStrip: Boolean = true,
    ): String? {
        matchTerm(text)?.let { return it }
        matchEntry(text, fuzzyThreshold = fuzzyThreshold, allowFuzzy = allowFuzzy)?.let { return it }

        val stripped = text.trim()
        RE_SET_BONUS_PREFIX.matchEntire(stripped)?.let { m ->
            val setNum = m.groupValues[1]
            val body = m.groupValues[2].trim()
            if (body.isNotEmpty()) {
                val bodyHit = matchEntry(body, fuzzyThreshold = fuzzyThreshold, allowFuzzy = allowFuzzy)
                    ?: matchTerm(body)
                if (bodyHit != null) {
                    return "${setNum}件套：$bodyHit"
                }
            }
        }

        RE_ENHANCE_OR_STAT_SUFFIX.matchEntire(stripped)?.let { m ->
            val base = m.groupValues[1].trim()
            val suffix = m.groupValues[2].replace('％', '%')
            if (base.length >= 2 && base.last() !in "。！？、，.:：") {
                val baseHit = matchTerm(base)
                    ?: matchEntry(base, fuzzyThreshold = fuzzyThreshold, allowFuzzy = allowFuzzy)
                if (baseHit != null) return "$baseHit+$suffix"
            }
        }

        RE_LEVEL_SUFFIX.matchEntire(stripped)?.let { m ->
            val base = m.groupValues[1].trim()
            val suffix = m.groupValues[2].replace(Regex("""\s+"""), "")
            if (base.length >= 2 && base.last() !in "。！？、，.:：") {
                val baseHit = matchTerm(base)
                    ?: matchEntry(base, fuzzyThreshold = fuzzyThreshold, allowFuzzy = allowFuzzy)
                if (baseHit != null) return "$baseHit $suffix"
            }
        }

        if (allowLeadingStrip) {
            val tail = stripLeadingIconNoiseCandidate(stripped)
            if (tail != null) {
                matchTerm(tail)?.let { return it }
                matchEntry(tail, allowFuzzy = false)?.let { return it }
            }
        }
        return null
    }

    fun match(
        text: String?,
        fuzzyThreshold: Double = 0.86,
        allowFuzzy: Boolean = true,
        allowLeadingStrip: Boolean = true,
    ): String? {
        if (text.isNullOrEmpty()) return null
        matchSingle(
            text = text,
            fuzzyThreshold = fuzzyThreshold,
            allowFuzzy = allowFuzzy,
            allowLeadingStrip = allowLeadingStrip,
        )?.let { return it }

        if (!text.contains('\n')) return null

        val rawLines = text.lines()
        val segments = if (rawLines.any { RE_SET_BONUS_LINE.containsMatchIn(it) }) {
            groupSetBonusBlocks(rawLines)
        } else {
            rawLines.map { it.trim() }
        }

        val outLines = ArrayList<String>(segments.size)
        var matchedAny = false
        for (seg in segments) {
            if (seg.isEmpty()) {
                outLines.add("")
                continue
            }
            if (RE_PASSTHROUGH_LINE.matches(seg)) {
                outLines.add(seg)
                continue
            }
            val lineHit = matchSingle(
                text = seg,
                fuzzyThreshold = fuzzyThreshold,
                allowFuzzy = allowFuzzy,
                allowLeadingStrip = allowLeadingStrip,
            ) ?: return null
            matchedAny = true
            outLines.add(lineHit)
        }
        return if (matchedAny) outLines.joinToString("\n") else null
    }

    fun enabledEntriesCount(): Int = entries.count { it.enabled }

    fun toJsonString(): String {
        val metaJson = JSONObject().apply {
            put("id", meta.id)
            put("name", meta.name)
            put("src_lang", meta.srcLang)
            put("dest_lang", meta.destLang)
            put("version", meta.version)
            if (meta.archetype.isNotBlank()) put("archetype", meta.archetype)
            if (meta.source.isNotBlank()) put("source", meta.source)
            if (meta.description.isNotBlank()) put("description", meta.description)
            if (meta.updatedAt.isNotBlank()) put("updated_at", meta.updatedAt)
            if (meta.origin.isNotBlank()) put("origin", meta.origin)
            if (meta.forkedFrom.isNotBlank()) put("forked_from", meta.forkedFrom)
        }
        val termsJson = JSONObject()
        for ((k, v) in terms) {
            termsJson.put(k, v)
        }
        val entriesJson = JSONArray()
        for (e in entries) {
            entriesJson.put(JSONObject().apply {
                put("category", e.category)
                put("title", e.title)
                put("src", e.src)
                put("dst", e.dst)
                if (!e.enabled) put("enabled", false)
            })
        }
        return JSONObject().apply {
            put("meta", metaJson)
            put("terms", termsJson)
            put("entries", entriesJson)
        }.toString(2)
    }

    companion object {
        fun groupSetBonusBlocks(lines: List<String>): List<String> {
            val blocks = ArrayList<String>()
            var buf: MutableList<String>? = null
            for (line in lines) {
                val stripped = line.trim()
                if (stripped.isEmpty()) {
                    if (buf != null) {
                        blocks.add(buf.joinToString("\n"))
                        buf = null
                    }
                    blocks.add("")
                } else if (RE_SET_BONUS_LINE.containsMatchIn(stripped)) {
                    if (buf != null) {
                        blocks.add(buf.joinToString("\n"))
                    }
                    buf = mutableListOf(stripped)
                } else if (buf != null) {
                    if (RE_PASSTHROUGH_LINE.matches(stripped)) {
                        blocks.add(buf.joinToString("\n"))
                        buf = null
                        blocks.add(stripped)
                    } else {
                        buf.add(stripped)
                    }
                } else {
                    blocks.add(stripped)
                }
            }
            if (buf != null) {
                blocks.add(buf.joinToString("\n"))
            }
            return blocks
        }

        fun fromJson(packId: String, rawJson: String): GamePack {
            val cleanJson = rawJson.removePrefix("\uFEFF")
            val root = JSONObject(cleanJson)
            val metaObj = root.optJSONObject("meta")
            val meta = GamePackMeta(
                id = metaObj?.optString("id", packId)?.takeIf { it.isNotBlank() } ?: packId,
                name = metaObj?.optString("name", packId)?.takeIf { it.isNotBlank() } ?: packId,
                srcLang = metaObj?.optString("src_lang", "ja") ?: "ja",
                destLang = metaObj?.optString("dest_lang", "zh-CN") ?: "zh-CN",
                version = metaObj?.optString("version", "1.0.0") ?: "1.0.0",
                description = metaObj?.optString("description", "") ?: "",
                archetype = metaObj?.optString("archetype", "") ?: "",
                source = metaObj?.optString("source", "") ?: "",
                updatedAt = metaObj?.optString("updated_at", "") ?: "",
                origin = metaObj?.optString("origin", "")?.trim() ?: "",
                forkedFrom = metaObj?.optString("forked_from", "")?.trim() ?: "",
            )

            val termsMap = LinkedHashMap<String, String>()
            val termsObj = root.optJSONObject("terms")
            if (termsObj != null) {
                val keys = termsObj.keys()
                while (keys.hasNext()) {
                    val k = keys.next()
                    val v = termsObj.optString(k, "").trim()
                    val ks = k.trim()
                    if (ks.isNotEmpty() && v.isNotEmpty()) {
                        termsMap[ks] = v
                    }
                }
            }

            val entriesList = ArrayList<GamePackEntry>()
            val entriesArr = root.optJSONArray("entries")
            if (entriesArr != null) {
                for (i in 0 until entriesArr.length()) {
                    val item = entriesArr.optJSONObject(i) ?: continue
                    val src = item.optString("src", "").trim()
                    val dst = item.optString("dst", "").trim()
                    if (src.isEmpty() || dst.isEmpty()) continue
                    entriesList.add(
                        GamePackEntry(
                            category = item.optString("category", "skill").ifBlank { "skill" },
                            title = item.optString("title", "").trim(),
                            src = src,
                            dst = dst,
                            enabled = item.optBoolean("enabled", true),
                        )
                    )
                }
            }

            return GamePack(packId = packId, meta = meta, termsMap = termsMap, entriesList = entriesList)
        }
    }
}

class GamePackManager private constructor(
    private val builtInLoader: () -> Pair<Map<String, GamePack>, Map<String, String>>,
    private val userPacksDir: File?,
) {
    private val lock = Any()
    private val ioLock = Any()
    private val packs = LinkedHashMap<String, GamePack>()
    private val builtInPacksCache = LinkedHashMap<String, GamePack>()
    private var gameDict: Map<String, String> = emptyMap()

    init {
        reload()
    }

    fun reload() {
        synchronized(ioLock) {
            val (builtInPacks, dict) = builtInLoader()
            val merged = LinkedHashMap<String, GamePack>(builtInPacks)
            if (userPacksDir != null && userPacksDir.isDirectory) {
                userPacksDir.listFiles { f -> f.isFile && f.extension.equals("json", ignoreCase = true) }
                    ?.sortedBy { it.name }
                    ?.forEach { f ->
                        val pid = f.nameWithoutExtension
                        try {
                            merged[pid] = GamePack.fromJson(pid, f.readText(Charsets.UTF_8))
                        } catch (_: Exception) {
                        }
                    }
            }
            synchronized(lock) {
                builtInPacksCache.clear()
                builtInPacksCache.putAll(builtInPacks)
                packs.clear()
                packs.putAll(merged)
                gameDict = dict
            }
        }
    }

    fun listPackSummaries(): List<GamePackSummary> = synchronized(lock) {
        packs.values.map { p ->
            val canDelete = p.packId !in BUILTIN_PROTECTED_PACK_IDS && p.packId !in RESERVED_PACK_IDS
            val canAiUpdate = p.packId !in RESERVED_PACK_IDS
            val isOfficial = p.packId in BUILTIN_PROTECTED_PACK_IDS ||
                p.meta.origin.equals(PACK_ORIGIN_OFFICIAL, ignoreCase = true)
            GamePackSummary(
                id = p.packId,
                name = p.name,
                version = p.meta.version,
                termsCount = p.terms.size,
                entriesCount = p.entries.size,
                updatedAt = p.meta.updatedAt,
                canDelete = canDelete,
                canAiUpdate = canAiUpdate,
                origin = p.meta.origin,
                isOfficial = isOfficial,
            )
        }
    }

    fun getBuiltInPack(packId: String?): GamePack? {
        if (packId.isNullOrBlank()) return null
        return synchronized(lock) { builtInPacksCache[packId] }
    }

    fun getUserPacksDir(): File? = userPacksDir

    fun getReferencesDir(): File? = userPacksDir?.parentFile?.let { File(it, "references") }

    private fun resolveSafeJsonFile(dir: File, rawPackId: String): Pair<String, File> {
        val pid = PackStore.validatePackId(rawPackId)
        val dirCanonical = dir.canonicalFile
        val outFile = File(dirCanonical, "$pid.json").canonicalFile
        if (outFile.parentFile != dirCanonical) {
            throw IllegalArgumentException("Pack path escapes target directory: $rawPackId")
        }
        return pid to outFile
    }

    fun saveReferenceJson(packId: String, rawJson: String): Boolean {
        val refDir = getReferencesDir() ?: return false
        refDir.mkdirs()
        val (pid, outFile) = resolveSafeJsonFile(refDir, packId)
        val tmpFile = File(outFile.parentFile, "$pid.json.tmp")
        tmpFile.writeText(rawJson, Charsets.UTF_8)
        if (!tmpFile.renameTo(outFile)) {
            tmpFile.copyTo(outFile, overwrite = true)
            tmpFile.delete()
        }
        return true
    }

    fun getPackIds(): Set<String> = synchronized(lock) { packs.keys.toSet() }

    fun getPack(packId: String?): GamePack? {
        if (packId.isNullOrBlank() || packId == "none") return null
        return synchronized(lock) { packs[packId] }
    }

    fun getActiveTerms(packId: String?): Map<String, String> = synchronized(lock) {
        val combined = LinkedHashMap<String, String>()
        if (!packId.isNullOrBlank() && packId != "none") {
            packs[packId]?.let { combined.putAll(it.terms) }
        }
        for ((k, v) in gameDict) {
            if (!combined.containsKey(k)) {
                combined[k] = v
            }
        }
        combined
    }

    fun lookupGlossaryExact(
        text: String?,
        activePackId: String?,
        fuzzyThreshold: Int = 86,
        allowFuzzy: Boolean = true,
        allowLeadingStrip: Boolean = true,
    ): String? {
        if (text.isNullOrBlank()) return null
        val pack = getPack(activePackId)
        if (pack != null) {
            val hit = pack.match(
                text = text,
                fuzzyThreshold = fuzzyThreshold.coerceIn(50, 100) / 100.0,
                allowFuzzy = allowFuzzy,
                allowLeadingStrip = allowLeadingStrip,
            )
            if (hit != null) return hit
        }

        val dict = synchronized(lock) { gameDict }
        if (dict.isEmpty()) return null
        val key = text.trim()
        dict[key]?.let { return it }
        if (isAsciiOnly(key)) {
            val low = key.lowercase()
            for ((k, v) in dict) {
                if (isAsciiOnly(k) && k.lowercase() == low) return v
            }
        }
        if (allowLeadingStrip) {
            val tail = stripLeadingIconNoiseCandidate(key)
            if (tail != null && dict.containsKey(tail)) {
                return dict[tail]
            }
        }
        return null
    }

    fun lookupGlossaryFast(
        text: String?,
        activePackId: String?,
        allowLeadingStrip: Boolean = true,
    ): String? = lookupGlossaryExact(
        text = text,
        activePackId = activePackId,
        allowFuzzy = false,
        allowLeadingStrip = allowLeadingStrip,
    )

    fun saveUserPack(pack: GamePack): File? = synchronized(ioLock) {
        val dir = userPacksDir ?: return@synchronized null
        dir.mkdirs()
        val (pid, outFile) = resolveSafeJsonFile(dir, pack.packId)
        val tmpFile = File(outFile.parentFile, "$pid.json.tmp")
        tmpFile.writeText(pack.toJsonString(), Charsets.UTF_8)
        if (!tmpFile.renameTo(outFile)) {
            tmpFile.copyTo(outFile, overwrite = true)
            tmpFile.delete()
        }
        reload()
        outFile
    }

    fun savePackData(pack: GamePack, mergeExisting: Boolean = true): SavedPackInfo = synchronized(ioLock) {
        val safePackId = PackStore.validatePackId(pack.packId)
        var finalPack = if (safePackId == pack.packId) {
            pack
        } else {
            GamePack(safePackId, pack.meta.copy(id = safePackId), pack.terms, pack.entries)
        }
        val dir = userPacksDir
        val diskFile = if (dir != null) resolveSafeJsonFile(dir, safePackId).second else null
        if (mergeExisting) {
            val existing: GamePack? = if (diskFile != null && diskFile.isFile) {
                try {
                    GamePack.fromJson(pack.packId, diskFile.readText(Charsets.UTF_8))
                } catch (_: Exception) {
                    getPack(pack.packId)
                }
            } else {
                getPack(pack.packId)
            }
            if (existing != null) {
                val oldM = existing.meta
                val newM = pack.meta
                val today = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())
                val mergedMeta = GamePackMeta(
                    id = pack.packId,
                    name = newM.name.ifBlank { oldM.name },
                    srcLang = newM.srcLang.ifBlank { oldM.srcLang },
                    destLang = newM.destLang.ifBlank { oldM.destLang },
                    version = newM.version.ifBlank { oldM.version },
                    description = newM.description.ifBlank { oldM.description },
                    archetype = newM.archetype.ifBlank { oldM.archetype },
                    source = newM.source.ifBlank { oldM.source },
                    updatedAt = today,
                    origin = newM.origin.ifBlank { oldM.origin },
                    forkedFrom = newM.forkedFrom.ifBlank { oldM.forkedFrom },
                )

                val mergedTerms = LinkedHashMap<String, String>(existing.terms)
                for ((k, v) in pack.terms) {
                    if (!mergedTerms.containsKey(k) || mergedTerms[k].isNullOrBlank()) {
                        mergedTerms[k] = v
                    }
                }

                val mergedEntries = ArrayList<GamePackEntry>(existing.entries)
                val existingKeys = HashSet<String>(existing.entries.size)
                for (e in existing.entries) {
                    val srcTrim = e.src.trim()
                    if (srcTrim.isNotEmpty()) {
                        existingKeys.add(normalizeForMatch(srcTrim).ifEmpty { srcTrim })
                    }
                }
                for (e in pack.entries) {
                    val srcTrim = e.src.trim()
                    if (srcTrim.isEmpty()) continue
                    val k = normalizeForMatch(srcTrim).ifEmpty { srcTrim }
                    if (k !in existingKeys) {
                        mergedEntries.add(e)
                        existingKeys.add(k)
                    }
                }

                finalPack = GamePack(
                    packId = pack.packId,
                    meta = mergedMeta,
                    termsMap = mergedTerms,
                    entriesList = mergedEntries,
                )
            }
        }
        val savedFile = saveUserPack(finalPack)
        SavedPackInfo(
            packId = finalPack.packId,
            file = savedFile,
            termsCount = finalPack.terms.size,
            entriesCount = finalPack.entries.size,
        )
    }

    fun deleteCustomPack(packId: String): Boolean = synchronized(ioLock) {
        val pid = try {
            PackStore.validatePackId(packId)
        } catch (_: IllegalArgumentException) {
            return@synchronized false
        }
        if (pid in BUILTIN_PROTECTED_PACK_IDS || pid in RESERVED_PACK_IDS) {
            return@synchronized false
        }
        val dir = userPacksDir ?: return@synchronized false
        val target = resolveSafeJsonFile(dir, pid).second
        if (!target.isFile) return@synchronized false
        val deleted = target.delete()
        if (deleted) {
            reload()
        }
        deleted
    }

    fun importPackFromJson(rawJson: String, fallbackPackId: String = "custom_pack"): Pair<GamePack, Int> =
        synchronized(ioLock) {
            val clean = rawJson.removePrefix("\uFEFF").trim()
            val safeFallbackId = PackStore.validatePackId(
                slugifyPackId(fallbackPackId.ifBlank { "custom_pack" })
            )
            val parsed = if (clean.startsWith("[")) {
                val arr = JSONArray(clean)
                val entries = parseEntryArray(arr)
                GamePack(
                    packId = safeFallbackId,
                    meta = GamePackMeta(id = safeFallbackId, name = safeFallbackId),
                    termsMap = emptyMap(),
                    entriesList = entries,
                )
            } else {
                GamePack.fromJson(safeFallbackId, clean)
            }
            val effectiveId = PackStore.validatePackId(parsed.meta.id.ifBlank { safeFallbackId })
            if (effectiveId in BUILTIN_PROTECTED_PACK_IDS) {
                throw IllegalArgumentException("Cannot overwrite protected built-in pack: $effectiveId")
            }
            val normalizedMeta = if (parsed.meta.id == effectiveId) parsed.meta else parsed.meta.copy(id = effectiveId)
            val normalizedPack = GamePack(effectiveId, normalizedMeta, parsed.terms, parsed.entries)
            saveUserPack(normalizedPack)
            normalizedPack to (normalizedPack.terms.size + normalizedPack.entries.size)
        }

    fun importEntriesFromCsvOrTsv(
        targetPackId: String,
        rawText: String,
        isTsv: Boolean,
    ): Int {
        val existing = getPack(targetPackId)
            ?: GamePack(targetPackId, GamePackMeta(targetPackId, targetPackId), emptyMap(), emptyList())
        val terms = LinkedHashMap(existing.terms)
        val entries = ArrayList(existing.entries)
        val srcIndex = HashMap<String, Int>()
        entries.forEachIndexed { idx, e -> srcIndex[e.src.trim()] = idx }

        val delimiter = if (isTsv) '\t' else ','
        val lines = rawText.removePrefix("\uFEFF").lines().filter { it.isNotBlank() }
        if (lines.isEmpty()) return 0

        val headers = parseDelimitedRow(lines[0], delimiter).map { it.trim().lowercase() }
        val srcCol = headers.indexOfFirst { it in listOf("src", "jp", "original") }
        val dstCol = headers.indexOfFirst { it in listOf("dst", "zh", "translated") }
        if (srcCol < 0 || dstCol < 0) return 0
        val catCol = headers.indexOf("category")
        val titleCol = headers.indexOf("title")

        var added = 0
        for (lineIdx in 1 until lines.size) {
            val row = parseDelimitedRow(lines[lineIdx], delimiter)
            val src = row.getOrNull(srcCol)?.trim().orEmpty()
            val dst = row.getOrNull(dstCol)?.trim().orEmpty()
            if (src.isEmpty() || dst.isEmpty()) continue
            val cat = row.getOrNull(catCol)?.trim()?.ifEmpty { "skill" } ?: "skill"
            val title = row.getOrNull(titleCol)?.trim().orEmpty()
            if (cat == "term") {
                terms[src] = dst
            } else {
                val entry = GamePackEntry(category = cat, title = title, src = src, dst = dst, enabled = true)
                val existingIdx = srcIndex[src]
                if (existingIdx != null) {
                    entries[existingIdx] = entry
                } else {
                    srcIndex[src] = entries.size
                    entries.add(entry)
                }
            }
            added++
        }

        if (added > 0) {
            val updated = GamePack(existing.packId, existing.meta, terms, entries)
            saveUserPack(updated)
        }
        return added
    }

    companion object {
        fun fromContext(context: Context): GamePackManager {
            val appCtx = context.applicationContext
            val userDir = File(appCtx.filesDir, "data/packs")
            return GamePackManager(
                builtInLoader = {
                    val assetPacks = LinkedHashMap<String, GamePack>()
                    val am = appCtx.assets
                    val packFiles = try {
                        am.list("data/packs")?.filter { it.endsWith(".json", ignoreCase = true) }?.sorted() ?: emptyList()
                    } catch (_: Exception) {
                        emptyList()
                    }
                    for (fname in packFiles) {
                        val pid = fname.substringBeforeLast('.')
                        try {
                            val json = am.open("data/packs/$fname").bufferedReader(Charsets.UTF_8).use { it.readText() }
                            assetPacks[pid] = GamePack.fromJson(pid, json)
                        } catch (_: Exception) {
                        }
                    }
                    val dict = try {
                        val json = am.open("data/game_dict.json").bufferedReader(Charsets.UTF_8).use { it.readText() }
                        parseGameDictJson(json)
                    } catch (_: Exception) {
                        emptyMap()
                    }
                    assetPacks to dict
                },
                userPacksDir = userDir,
            )
        }

        fun fromRawPacks(
            packs: Map<String, GamePack>,
            gameDict: Map<String, String> = emptyMap(),
            userPacksDir: File? = null,
        ): GamePackManager {
            return GamePackManager(
                builtInLoader = { LinkedHashMap(packs) to LinkedHashMap(gameDict) },
                userPacksDir = userPacksDir,
            )
        }

        fun parseGameDictJson(rawJson: String): Map<String, String> {
            val obj = JSONObject(rawJson.removePrefix("\uFEFF"))
            val out = LinkedHashMap<String, String>()
            val keys = obj.keys()
            while (keys.hasNext()) {
                val k = keys.next()
                val v = obj.optString(k, "").trim()
                if (k.isNotBlank() && v.isNotEmpty()) {
                    out[k.trim()] = v
                }
            }
            return out
        }

        private fun parseEntryArray(arr: JSONArray): List<GamePackEntry> {
            val out = ArrayList<GamePackEntry>()
            for (i in 0 until arr.length()) {
                val item = arr.optJSONObject(i) ?: continue
                val src = (item.optString("src", "").ifBlank {
                    item.optString("jp", "").ifBlank { item.optString("original", "") }
                }).trim()
                val dst = (item.optString("dst", "").ifBlank {
                    item.optString("zh", "").ifBlank { item.optString("translated", "") }
                }).trim()
                if (src.isEmpty() || dst.isEmpty()) continue
                out.add(
                    GamePackEntry(
                        category = item.optString("category", "skill").ifBlank { "skill" },
                        title = item.optString("title", "").trim(),
                        src = src,
                        dst = dst,
                        enabled = item.optBoolean("enabled", true),
                    )
                )
            }
            return out
        }

        private fun parseDelimitedRow(line: String, delimiter: Char): List<String> {
            val cells = ArrayList<String>()
            val sb = StringBuilder()
            var inQuotes = false
            var i = 0
            while (i < line.length) {
                val ch = line[i]
                if (inQuotes) {
                    if (ch == '"') {
                        if (i + 1 < line.length && line[i + 1] == '"') {
                            sb.append('"')
                            i += 2
                            continue
                        } else {
                            inQuotes = false
                        }
                    } else {
                        sb.append(ch)
                    }
                } else {
                    if (ch == '"') {
                        inQuotes = true
                    } else if (ch == delimiter) {
                        cells.add(sb.toString())
                        sb.clear()
                    } else {
                        sb.append(ch)
                    }
                }
                i++
            }
            cells.add(sb.toString())
            return cells
        }
    }
}
