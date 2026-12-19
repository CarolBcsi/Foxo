package com.foxo.android.ocr

import java.nio.charset.Charset
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

object OcrPostProcessor {
    private val RE_CHINESE = Regex("""[\u4E00-\u9FFF\u3400-\u4DBF]""")
    private val RE_ENGLISH = Regex("""[a-zA-Z]""")
    private val RE_KANA = Regex("""[\u3040-\u309F\u30A0-\u30FF\u31F0-\u31FF\uFF65-\uFF9F]""")
    private val RE_JAPANESE_FULL = Regex(
        """[\u3040-\u309F\u30A0-\u30FF\u31F0-\u31FF\uFF65-\uFF9F\u4E00-\u9FFF\u3400-\u4DBF]"""
    )
    private val RE_REAL_JA = Regex(
        """[\u3040-\u3096\u30A1-\u30FA\u31F0-\u31FF\uFF66-\uFF9D\u4E00-\u9FFF\u3400-\u4DBF]"""
    )
    private val RE_KOREAN = Regex("""[\uAC00-\uD7AF\u1100-\u11FF]""")

    private val RE_LEAD_ICON_PUNCT = Regex(
        """^[・•·,，.。、:：*＊?？+＋=＝~～\-ー―々ゞ\)）]+\s*(?=[\u3040-\u30FF\u4E00-\u9FFF])"""
    )
    private val LEAD_GEOM_ICON_CHARS: Set<Char> = "●○◆◇■□▲△▼▽★☆✦✧❖▶▷►▻▸◂◀◁◎〇".toSet()
    private val RE_LEAD_DIGIT_JA = Regex("""^[0-9][\u3040-\u30FF\u4E00-\u9FFF]""")
    private val RE_JA_COUNTER = Regex(
        """^(?:セット|回|日|個|ヶ|ヵ|つ|種|体|枚|人|名|位|章|話|幕|節|層|階|段|級|等|星|連|秒|分|時|週|月|年|倍|万|千|百|本|匹|頭|羽|冊|着|点|件|枠|番|号|式|型|列|行|戦|勝|敗|円|次|撃|重|属|色|弾|発|割|歩|周|度|組|対|品|曲|通|目)"""
    )
    private val RE_TRAIL_90 = Regex("""(ます|です|ました|でした|ません|ください|できる|できます|てきます)[90]$""")
    private val RE_VALID_NUM_UNIT = Regex(
        """^\s*[\+\-]?\d+(?:\.\d+)?\s*(?:円|秒|分|時|日|週|月|年|回|個|つ|体|枚|人|名|位|章|話|階|層|段|級|等|星|連|倍|万|千|百|本|匹|冊|点|件|枠|番|号|戦|勝|敗|種|組|度|周|歩|撃|重|割)\s*$"""
    )
    private val RE_ZERO_RUN = Regex("""(?<![\d.])0{3,}""")
    private val RE_ISO_ZERO = Regex("""(?<!\d)0(?!\d)""")
    private val RE_NOISE_PUNCT = Regex("""[\s・•·,，.。、!！?？:：;；/\\\-ー―~～=+*<>()（）\[\]"'`′〃]""")
    private val RE_NORM_PUNCT = Regex(
        """[\s\u3000・•·,，.。、!！?？:：;；「」『』【】\[\]()（）~～\-ー―◆◇♦♢●○■□▲△▼▽★☆✦✧❖▶▷►▻▸◂◀◁]+"""
    )

    private val RE_SCHEME_URL = Regex("""^(https?|ftp|file)://""", RegexOption.IGNORE_CASE)
    private val RE_WWW_URL = Regex("""^www\.""", RegexOption.IGNORE_CASE)
    private val RE_DOMAIN = Regex("""^[\w-]+(\.[\w-]+)+\w$""")
    private val RE_FILE_PATH = Regex("""[\w]+\.[a-z]{2,4}$""")
    private val RE_EMAIL = Regex("""^[\w.+-]+@[\w-]+\.[\w.-]+$""")
    private val RE_ONLY_SYMBOLS = Regex("""^[=\-#*<>{}()\[\]|/\\~`!@#$%^&+×÷±・•※★☆♪♫]{1,}$""")
    private val RE_ONLY_NUM_SYMBOLS = Regex("""^[\d.,\-+:/%xX×\s()\[\]]+$""")
    private val RE_LV_ID = Regex("""^(Lv\.?|LV\.?|No\.?|ID[:\s]?)\s*\d+$""", RegexOption.IGNORE_CASE)
    private val RE_IDENT = Regex("""^[a-zA-Z][a-zA-Z0-9_]*$""")
    private val RE_FOOTER_COPYRIGHT = Regex(
        """(?:all\s*rights\s*reserved|co\.,?\s*ltd\.?|copyright|trademark|\binc\.)""",
        RegexOption.IGNORE_CASE,
    )

    private val RE_KV_LINE = Regex(
        """^[^:：。、，,.!！?？]{1,12}\s*[:：]\s*(?:[+\-]?\d[\d.,KMBkmb%％/]*|無|なし|あり|有|MAX|MIN)$"""
    )
    private val RE_STAT_DELTA_LINE = Regex(
        """^[^。、，,.!！?？]{2,16}[+\-＋－]\s*\d+(?:\.\d+)?[%％]?$"""
    )
    private val RE_BAD_ZERO_TRANS = Regex("""(?<![\d.])0{4,}""")
    private val RE_ROW_CONT_START = Regex(
        """^(?:[\u3041-\u3096]|[。、，．！？!?,.;:：；)）\]】%％]|[(（]\d|\([^()]{1,16}\)|（[^（）]{1,16}）|[+\-＋－]\s*\d)"""
    )
    private val RE_KEYCAP_NAME = Regex(
        """^(?:F(?:[1-9]|1[0-2])|ESC|TAB|ALT|CTRL|SHIFT|SPACE|ENTER|CAPS|DEL|INS|HOME|END|PGUP|PGDN|LMB|RMB|MMB)$""",
        RegexOption.IGNORE_CASE,
    )

    private val CHINESE_PHRASES = listOf(
        "我的", "你的", "他的", "她的", "是的", "好的", "可以", "不要", "没有",
        "正在", "已经", "完成", "打开", "关闭", "全部", "默认", "自定义", "开始游戏", "返回主菜单",
    )
    private val CHINESE_PARTICLES = "了吗呢吧啊呀么".toSet()

    private val MS932_CHARSET: Charset? = try {
        Charset.forName("MS932")
    } catch (_: Exception) {
        try {
            Charset.forName("Shift_JIS")
        } catch (_: Exception) {
            null
        }
    }

    fun tightenBox(box: OcrBox): OcrBox {
        val w = box.width
        val h = box.height
        if (h >= 16f && w > h * 1.1f) {
            val trimY = min(h * 0.13f, 5.5f)
            val trimX = min(h * 0.08f, 4.0f)
            if ((box.x2 - 2f * trimX >= box.x1 + 4f) && (box.y2 - 2f * trimY >= box.y1 + 8f)) {
                val nx1 = box.x1 + trimX
                val nx2 = box.x2 - trimX
                val ny1 = box.y1 + trimY
                val ny2 = box.y2 - trimY
                return box.copy(
                    x1 = nx1,
                    y1 = ny1,
                    x2 = nx2,
                    y2 = ny2,
                    lineHeight = (ny2 - ny1).coerceAtLeast(1f),
                    anchorCx = (nx1 + nx2) / 2f,
                )
            }
        }
        return box
    }

    fun stripLeadingGeomIcon(text: String?): String {
        val s = text?.trim().orEmpty()
        if (s.length >= 2 && s[0] in LEAD_GEOM_ICON_CHARS && s.last() != s[0]) {
            val afterGeom = s.substring(1).trimStart()
            if (afterGeom.isNotEmpty() && RE_JAPANESE_FULL.containsMatchIn(afterGeom.substring(0, 1))) {
                return afterGeom
            }
        }
        return s
    }

    fun cleanOcrText(
        text: String?,
        srcLang: String = "ja",
        stripLeadingGeom: Boolean = true,
        fastGlossaryHit: Boolean = false,
    ): String {
        val orig = text?.trim().orEmpty()
        if (orig.isEmpty()) return ""
        if (fastGlossaryHit) return orig
        var s = orig
        if (srcLang == "ja" || srcLang == "auto") {
            if (s.length >= 2 && (s[0] == '"' || s[0] == '\'') && !s.substring(1).contains(s[0])) {
                val afterQuote = s.substring(1).trimStart()
                if (afterQuote.isNotEmpty() && RE_JAPANESE_FULL.containsMatchIn(afterQuote.substring(0, 1))) {
                    s = afterQuote
                }
            }
            if (stripLeadingGeom) {
                s = stripLeadingGeomIcon(s)
            }
            s = RE_LEAD_ICON_PUNCT.replace(s, "").trim()
            if (RE_LEAD_DIGIT_JA.containsMatchIn(s)) {
                val rest = s.substring(1)
                if (!RE_JA_COUNTER.containsMatchIn(rest) && RE_REAL_JA.findAll(rest).count() >= 2) {
                    s = rest
                }
            }
            s = RE_TRAIL_90.replace(s) { m -> "${m.groupValues[1]}。" }
        }
        return s
    }

    fun isOcrNoiseGarbage(text: String?): Boolean {
        val s = text?.trim().orEmpty()
        if (s.isEmpty()) return true
        val rja = RE_REAL_JA.findAll(s).count()
        if (rja == 0) return true
        if (RE_ZERO_RUN.containsMatchIn(s) || RE_ISO_ZERO.findAll(s).count() >= 3) return true
        val digits = s.count { it.isDigit() }
        if (digits >= 8 && rja <= 3) return true
        val npct = RE_NOISE_PUNCT.findAll(s).count()
        if (rja == 1 && (digits >= 1 || npct >= 1) && !RE_VALID_NUM_UNIT.matches(s)) return true
        if (s.length >= 6 && rja <= 3 && (digits + npct).toFloat() / s.length.toFloat() >= 0.60f) return true
        return false
    }

    fun isUrlOrMeaningless(text: String?): Boolean {
        val t = text?.trim().orEmpty()
        if (t.isEmpty()) return true
        if (RE_SCHEME_URL.containsMatchIn(t)) return true
        if (RE_WWW_URL.containsMatchIn(t)) return true
        if (RE_DOMAIN.matches(t) && t.contains('.')) return true
        if (RE_FILE_PATH.containsMatchIn(t) && (t.contains('/') || t.contains('\\'))) return true
        if (RE_EMAIL.matches(t)) return true
        if (RE_ONLY_SYMBOLS.matches(t)) return true
        if (RE_ONLY_NUM_SYMBOLS.matches(t)) return true
        if (RE_LV_ID.matches(t)) return true
        if (t.length == 1 && !(t[0].isLetter() || t[0] in '\u3040'..'\u9FFF')) return true
        if (t.contains('_') && RE_IDENT.matches(t) && t.length > 3) return true
        return false
    }

    fun isSimplifiedChineseText(text: String?): Boolean {
        if (text.isNullOrEmpty()) return false
        val encoder = MS932_CHARSET?.newEncoder()
        for (ch in text) {
            if (ch in '\u4E00'..'\u9FFF' && encoder != null && !encoder.canEncode(ch)) {
                return true
            }
            if (ch in CHINESE_PARTICLES) return true
        }
        for (phrase in CHINESE_PHRASES) {
            if (text.contains(phrase)) return true
        }
        return false
    }

    private fun countLangChars(text: String, lang: String): Int = when (lang) {
        "zh-CN" -> RE_CHINESE.findAll(text).count()
        "en" -> RE_ENGLISH.findAll(text).count()
        "ja" -> RE_JAPANESE_FULL.findAll(text).count()
        "ko" -> RE_KOREAN.findAll(text).count()
        else -> text.length
    }

    fun isRedundantIdenticalTranslation(
        origText: String?,
        translated: String?,
        srcLang: String = "ja",
        destLang: String = "zh-CN",
    ): Boolean {
        if (origText.isNullOrBlank() || translated.isNullOrBlank() || srcLang == destLang) return false
        if (RE_KANA.containsMatchIn(translated)) return false
        val nOrig = normalizeOcrText(origText)
        val nTrans = normalizeOcrText(translated)
        return nOrig.isNotEmpty() && nOrig == nTrans
    }

    fun isUntranslatedEcho(
        origText: String?,
        translated: String?,
        srcLang: String = "ja",
        destLang: String = "zh-CN",
    ): Boolean {
        val transS = translated?.trim().orEmpty()
        if (transS.isEmpty()) return true
        if (RE_BAD_ZERO_TRANS.containsMatchIn(transS)) return true
        if (srcLang != destLang && transS == origText?.trim().orEmpty()) {
            if (RE_KANA.containsMatchIn(transS)) return true
        }
        return false
    }

    fun shouldTranslate(
        text: String?,
        srcLang: String = "ja",
        destLang: String = "zh-CN",
        fastGlossaryHit: Boolean = false,
        filterUrlMeaningless: Boolean = true,
    ): Boolean {
        val stripped = text?.trim().orEmpty()
        if (stripped.isEmpty()) return false
        if (filterUrlMeaningless && isUrlOrMeaningless(stripped)) return false
        val total = stripped.length
        if (total < 2) return fastGlossaryHit

        if (srcLang == "auto") {
            if (RE_KANA.containsMatchIn(stripped) || RE_KOREAN.containsMatchIn(stripped)) return true
            val destCount = countLangChars(stripped, destLang)
            if (destCount > 0 && destCount >= max(1, (total * 0.3).toInt())) return false
            return true
        }

        if (srcLang == "ja" && destLang == "zh-CN") {
            if (RE_FOOTER_COPYRIGHT.containsMatchIn(stripped)) return false
            if (anyTrademarkAndEnglish(stripped)) return false
            if (fastGlossaryHit) return true
            if (isOcrNoiseGarbage(stripped)) return false
            val kanaCount = RE_KANA.findAll(stripped).count()
            val kanjiCount = RE_CHINESE.findAll(stripped).count()
            val jaCount = kanaCount + kanjiCount
            val enCount = RE_ENGLISH.findAll(stripped).count()
            if (jaCount == 0) return false
            if (kanaCount == 0 && enCount >= 4 && enCount >= kanjiCount * 2) return false
            if (kanaCount == 0 && isSimplifiedChineseText(stripped)) return false
            return true
        }

        val srcCount = countLangChars(stripped, srcLang)
        val destCount = countLangChars(stripped, destLang)
        if (destCount > 0 && destCount >= max(1, srcCount)) return false
        if (srcCount == 0 && destCount == 0) return false
        if (total > 0 && (srcCount.toDouble() / total.toDouble()) < 0.2 && srcCount < 2) return false
        return true
    }

    private fun anyTrademarkAndEnglish(s: String): Boolean {
        val hasTm = s.any { it == '©' || it == '®' || it == '™' }
        return hasTm && !RE_KANA.containsMatchIn(s) && RE_ENGLISH.findAll(s).count() >= 4
    }

    private fun isStandaloneKeycapFragment(prevRow: OcrBox, curItem: OcrBox, gapX: Float): Boolean {
        val prevT = prevRow.text.trim()
        val curT = curItem.text.trim()
        if (prevT.length < 2 || curT.isEmpty()) return false
        val lastCh = prevT.last()
        if (!(RE_JAPANESE_FULL.matches(lastCh.toString()) || lastCh in "）)]】」』")) return false
        if (!RE_JAPANESE_FULL.containsMatchIn(prevT)) return false
        if (RE_KEYCAP_NAME.matches(curT)) return true
        val curW = max(1f, curItem.width)
        val curH = max(1f, curItem.height)
        val prevH = max(1f, prevRow.height)
        val minH = min(curH, prevH)
        if (curT.length == 1 && curT[0] in 'A'..'Z') {
            return gapX >= max(3f, minH * 0.15f) || curW >= minH * 0.85f || curH >= prevH * 1.15f
        }
        if (curT.length == 1 && curT[0].isDigit()) {
            return gapX >= -2f && curW >= minH * 0.90f
        }
        return false
    }

    fun mergeSameRowFragments(
        items: List<OcrBox>,
        isGlossaryHit: ((String) -> Boolean)? = null,
    ): List<OcrBox> {
        if (items.size <= 1) return items
        val valid = items.filter { it.text.isNotBlank() }
            .sortedWith(compareBy<OcrBox> { it.x1 }.thenBy { it.cy })
        if (valid.size <= 1) return valid

        val rows = ArrayList<OcrBox>()
        for (it in valid) {
            var bestIdx = -1
            var bestCyDiff = Float.MAX_VALUE
            var bestGapAbs = Float.MAX_VALUE
            for (rIdx in rows.indices) {
                val r = rows[rIdx]
                val minH = max(1f, min(it.height, r.height))
                val maxH = max(1f, max(it.height, r.height))
                val cyDiff = abs(it.cy - r.cy)
                if (cyDiff > minH * 0.40f) continue
                if (abs(it.height - r.height) / maxH > 0.40f) continue
                val gapX = it.x1 - r.x2
                if (gapX < -minH * 0.85f || gapX > maxH * 0.50f) continue
                if (isStandaloneKeycapFragment(r, it, gapX)) continue
                if (gapX >= max(3f, maxH * 0.15f)) {
                    val prevT = r.text.trim()
                    val curT = it.text.trim()
                    if (!RE_ROW_CONT_START.containsMatchIn(curT)) {
                        if (prevT.length <= 6 && curT.length <= 6 &&
                            (isGlossaryHit?.invoke(prevT) == true || isGlossaryHit?.invoke(curT) == true)
                        ) {
                            continue
                        }
                        if (gapX >= max(3.5f, maxH * 0.18f) &&
                            prevT.length in 2..4 && curT.length in 2..4
                        ) {
                            continue
                        }
                    }
                }
                if (gapX > maxH * 0.25f) {
                    val prevT = r.text.trim()
                    val curT = it.text.trim()
                    val isCont = RE_ROW_CONT_START.containsMatchIn(curT)
                    if (!isCont) {
                        if (prevT.length <= 6 && isGlossaryHit?.invoke(prevT) == true) continue
                        if (prevT.length <= 6 && curT.length <= 6) continue
                        if (prevT.isNotEmpty() && prevT.last() in "。！？.!?」』】") continue
                        if (prevT.length < 8) continue
                    } else if (
                        prevT.isNotEmpty() && prevT.last() in "。！？.!?」』】" &&
                        curT.isNotEmpty() && curT[0] !in "。、，．！？!?,.;:：；)）]】%％(（"
                    ) {
                        continue
                    }
                }
                val gapAbs = abs(gapX)
                if (cyDiff < bestCyDiff || (cyDiff == bestCyDiff && gapAbs < bestGapAbs)) {
                    bestCyDiff = cyDiff
                    bestGapAbs = gapAbs
                    bestIdx = rIdx
                }
            }
            if (bestIdx >= 0) {
                val r = rows[bestIdx]
                val prevT = r.text
                val curT = it.text
                val gapX = it.x1 - r.x2
                val joined = if (
                    prevT.isNotEmpty() && curT.isNotEmpty() && gapX > 1f &&
                    prevT.last().code < 128 && prevT.last().isLetterOrDigit() &&
                    curT.first().code < 128 && curT.first().isLetterOrDigit()
                ) {
                    "$prevT $curT"
                } else {
                    "$prevT$curT"
                }
                val nx1 = min(r.x1, it.x1)
                val ny1 = min(r.y1, it.y1)
                val nx2 = max(r.x2, it.x2)
                val ny2 = max(r.y2, it.y2)
                rows[bestIdx] = OcrBox(
                    x1 = nx1,
                    y1 = ny1,
                    x2 = nx2,
                    y2 = ny2,
                    text = joined,
                    score = min(r.score, it.score),
                    lineHeight = max(1f, ny2 - ny1),
                    lineCount = 1,
                )
            } else {
                rows.add(it)
            }
        }
        return rows.sortedWith(compareBy<OcrBox> { it.y1 }.thenBy { it.x1 })
    }

    fun isStandaloneKvOrStatLine(text: String?): Boolean {
        val t = text?.trim().orEmpty()
        if (t.isEmpty() || t.length > 28) return false
        return RE_KV_LINE.matches(t) || RE_STAT_DELTA_LINE.matches(t)
    }

    fun isBulletStart(text: String?): Boolean {
        val t = text?.trimStart().orEmpty()
        return t.isNotEmpty() && t[0] in "・•·●○◆◇■□▶▷►"
    }

    private fun endsWithSentence(text: String): Boolean {
        val t = text.trim()
        return t.isNotEmpty() && t.last() in ".!?。！？；;…—」』"
    }

    fun isStackedShortLabelGap(prev: OcrBox, cur: OcrBox, gapRatio: Float): Boolean {
        val pt = prev.text.trim()
        val ct = cur.text.trim()
        if (pt.isEmpty() || ct.isEmpty()) return false
        if (pt.length <= 4 && ct.length <= 4 && gapRatio >= 0.50f) return true
        if (pt.length <= 7 && ct.length <= 7 && gapRatio >= 0.65f) return true
        return false
    }

    fun mergeLinesIntoParagraphs(
        items: List<OcrBox>,
        relGapMax: Float = 1.2f,
        relGapHardCut: Float = 2.0f,
        relIndentMax: Float = 1.5f,
        sizeDiffMax: Float = 0.4f,
        xOverlapMin: Float = 0.45f,
    ): List<OcrBox> {
        if (items.size <= 1) return items
        val linesSorted = items.sortedWith(compareBy<OcrBox> { it.y1 }.thenBy { it.x1 })

        fun isShortTailContinuation(top: OcrBox, bot: OcrBox): Boolean {
            if (bot.width <= 0f || bot.width > top.width) return false
            if (top.text.trim().length < 8) return false
            if (isStandaloneKvOrStatLine(top.text) || isStandaloneKvOrStatLine(bot.text)) return false
            if (endsWithSentence(top.text) || isBulletStart(bot.text)) return false
            val hAvg = (top.height + bot.height) / 2f
            if (hAvg <= 0f) return false
            val relGap = (bot.y1 - top.y2) / hAvg
            if (relGap < -0.3f || relGap > min(relGapMax, 0.95f)) return false
            if (abs(bot.height - top.height) / max(1f, hAvg) > sizeDiffMax) return false
            if (abs(bot.x1 - top.x1) / hAvg > relIndentMax) return false
            val overlap = max(0f, min(top.x2, bot.x2) - max(top.x1, bot.x1))
            return (overlap / bot.width) >= 0.80f
        }

        fun xOverlapRatio(a: OcrBox, b: OcrBox): Float {
            val overlap = max(0f, min(a.x2, b.x2) - max(a.x1, b.x1))
            return min(overlap / a.width, overlap / b.width)
        }

        fun scriptType(t: String): String {
            if (RE_JAPANESE_FULL.containsMatchIn(t) || RE_KOREAN.containsMatchIn(t)) return "cjk"
            if (t.any { it.code < 128 && it.isLetter() }) return "en"
            if (t.any { it.isDigit() }) return "num"
            return "other"
        }

        fun textCompatible(t1: String, t2: String): Boolean {
            if (t1.isEmpty() || t2.isEmpty()) return true
            val s1 = scriptType(t1)
            val s2 = scriptType(t2)
            if (s1 == "num" && s2 == "num") return false
            if (s1 == "num" || s2 == "num") {
                val numT = if (s1 == "num") t1 else t2
                return numT.trim().length <= 3
            }
            if (s1 != s2) {
                val shorter = if (t1.length <= t2.length) t1 else t2
                return shorter.trim().length <= 2
            }
            return true
        }

        val rightAlignedStack = HashSet<Int>()
        if (linesSorted.size >= 3) {
            for (i in linesSorted.indices) {
                val li = linesSorted[i]
                if (isBulletStart(li.text)) continue
                var rSame = 0
                var rJaggedLeft = 0
                var lSame = 0
                for (j in linesSorted.indices) {
                    if (i == j) continue
                    val lj = linesSorted[j]
                    if (isBulletStart(lj.text)) continue
                    val maxH = max(li.height, lj.height)
                    val hAvgIj = (li.height + lj.height) / 2f
                    if (hAvgIj <= 0f || abs(li.height - lj.height) / max(1f, hAvgIj) > sizeDiffMax) continue
                    if (abs(li.cy - lj.cy) > maxH * 10f) continue
                    if (min(li.x2, lj.x2) <= max(li.x1, lj.x1)) continue
                    if (abs(li.x1 - lj.x1) <= max(12f, maxH * 0.55f)) lSame++
                    if (abs(li.x2 - lj.x2) <= max(12f, maxH * 0.55f)) {
                        rSame++
                        if (abs(li.x1 - lj.x1) >= max(14f, maxH * 0.65f)) rJaggedLeft++
                    }
                }
                if (rSame >= 2 && rJaggedLeft >= 2 && rJaggedLeft > lSame) {
                    rightAlignedStack.add(i)
                }
            }
        }

        val groups = ArrayList<MutableList<Pair<Int, OcrBox>>>()
        for ((lineIdx, line) in linesSorted.withIndex()) {
            var bestGroup: MutableList<Pair<Int, OcrBox>>? = null
            var bestGapAbs = Float.MAX_VALUE
            var bestNegOverlap = Float.MAX_VALUE
            var bestIndent = Float.MAX_VALUE

            val lineBullet = isBulletStart(line.text)
            val lineLower = line.text.trimStart().firstOrNull()?.let { it in 'a'..'z' } == true

            for (grp in groups) {
                val (prevIdx, prev) = grp.last()
                val hAvg = (prev.height + line.height) / 2f
                if (hAvg <= 0f) continue
                val lineGap = line.y1 - prev.y2
                val relGap = lineGap / hAvg
                if (relGap < -0.3f || relGap > relGapMax || relGap > relGapHardCut) continue
                val sizeDiff = abs(line.height - prev.height) / max(1f, hAvg)
                if (sizeDiff > sizeDiffMax) continue
                val indentDiff = abs(line.x1 - prev.x1)
                if (indentDiff / hAvg > relIndentMax) continue
                val xOverlap = xOverlapRatio(prev, line)
                if (!(xOverlap >= xOverlapMin || isShortTailContinuation(prev, line))) continue
                if (lineBullet) continue
                if (isStandaloneKvOrStatLine(prev.text) || isStandaloneKvOrStatLine(line.text)) continue
                if (isStackedShortLabelGap(prev, line, relGap)) continue
                if (endsWithSentence(prev.text) && !lineLower) continue
                if (prev.width <= line.width * 0.65f && (line.x1 - prev.x1) >= hAvg * 0.45f) continue
                if (prevIdx in rightAlignedStack && lineIdx in rightAlignedStack) continue
                val dx1 = line.x1 - prev.x1
                val dx2 = line.x2 - prev.x2
                val rightEdgeAligned = abs(dx2) <= max(10f, hAvg * 0.45f)
                val prevBullet = isBulletStart(prev.text)
                if (rightEdgeAligned) {
                    if (dx1 >= max(10f, hAvg * 0.45f) && !prevBullet) continue
                    if (-dx1 >= max(9f, hAvg * 0.40f) && prev.text.trim().length < 10) continue
                } else if (!prevBullet && dx1 >= max(10f, hAvg * 0.55f)) {
                    if (abs(line.cx - prev.cx) > max(14f, hAvg * 0.55f)) continue
                }
                if (!textCompatible(prev.text, line.text)) continue

                val gapAbs = abs(lineGap)
                val negOv = -xOverlap
                val better = bestGroup == null ||
                    gapAbs < bestGapAbs ||
                    (gapAbs == bestGapAbs && negOv < bestNegOverlap) ||
                    (gapAbs == bestGapAbs && negOv == bestNegOverlap && indentDiff < bestIndent)
                if (better) {
                    bestGroup = grp
                    bestGapAbs = gapAbs
                    bestNegOverlap = negOv
                    bestIndent = indentDiff
                }
            }

            if (bestGroup != null) {
                bestGroup.add(lineIdx to line)
            } else {
                groups.add(mutableListOf(lineIdx to line))
            }
        }

        val out = ArrayList<OcrBox>(groups.size)
        for (grp in groups) {
            if (grp.size == 1) {
                val l = grp[0].second
                out.add(l.copy(lineHeight = l.height, lineCount = 1))
            } else {
                val grpBoxes = grp.map { it.second }
                val x1 = grpBoxes.minOf { it.x1 }
                val y1 = grpBoxes.minOf { it.y1 }
                val x2 = grpBoxes.maxOf { it.x2 }
                val y2 = grpBoxes.maxOf { it.y2 }
                val avgLineH = grpBoxes.map { it.height }.average().toFloat().coerceAtLeast(1f)
                val sb = StringBuilder()
                for (l in grpBoxes) {
                    val t = l.text.trim()
                    if (t.isEmpty()) continue
                    if (sb.isEmpty()) {
                        sb.append(t)
                    } else {
                        val prevCh = sb[sb.length - 1]
                        val curCh = t[0]
                        if (prevCh.code < 128 && prevCh.isLetterOrDigit() && curCh.code < 128 && curCh.isLetterOrDigit()) {
                            sb.append(' ')
                        }
                        sb.append(t)
                    }
                }
                out.add(
                    OcrBox(
                        x1 = x1,
                        y1 = y1,
                        x2 = x2,
                        y2 = y2,
                        text = sb.toString(),
                        score = grpBoxes.minOf { it.score },
                        lineHeight = avgLineH,
                        lineCount = grpBoxes.size,
                        anchorCx = (x1 + x2) / 2f,
                    )
                )
            }
        }
        return out.sortedWith(compareBy<OcrBox> { it.y1 }.thenBy { it.x1 })
    }

    fun inferBoxAlignments(items: List<OcrBox>): List<OcrBox> {
        if (items.isEmpty()) return items
        return items.mapIndexed { i, mi ->
            val isMulti = (mi.height > 44f && mi.text.trim().length > 14) || mi.text.contains('\n') || mi.lineCount > 1
            if (isMulti) {
                mi.copy(align = TextAlign.LEFT, anchorCx = mi.cx)
            } else {
                val centerCxs = ArrayList<Float>()
                var centerDiffW = 0
                var leftTotal = 0
                var leftDiff = 0
                var rightTotal = 0
                var rightDiff = 0
                for (j in items.indices) {
                    if (i == j) continue
                    val mj = items[j]
                    val mjMulti = (mj.height > 44f && mj.text.trim().length > 14) || mj.text.contains('\n') || mj.lineCount > 1
                    if (mjMulti) continue
                    val maxH = max(mi.height, mj.height)
                    if (abs(mi.cy - mj.cy) > maxH * 10f) continue
                    val hasXOverlap = min(mi.x2, mj.x2) > max(mi.x1, mj.x1)
                    if (!(hasXOverlap || abs(mi.cx - mj.cx) <= max(mi.width, mj.width) * 1.6f)) continue

                    val edgeTol = max(14f, maxH * 0.55f)
                    val dx1 = abs(mi.x1 - mj.x1)
                    val dx2 = abs(mi.x2 - mj.x2)
                    val dcx = abs(mi.cx - mj.cx)
                    if (dcx <= max(16f, maxH * 0.65f)) {
                        centerCxs.add(mj.cx)
                        if (dx1 > 8f && dx2 > 8f) {
                            centerDiffW++
                        }
                    }
                    if (dx1 <= edgeTol) {
                        leftTotal++
                        if (dcx > 10f) leftDiff++
                    }
                    if (dx2 <= edgeTol) {
                        rightTotal++
                        if (dcx > 10f) rightDiff++
                    }
                }
                when {
                    leftDiff >= 1 && leftTotal >= centerCxs.size && leftDiff > centerDiffW && leftTotal >= rightTotal ->
                        mi.copy(align = TextAlign.LEFT, anchorCx = mi.cx)
                    rightDiff >= 1 && rightTotal >= centerCxs.size && rightDiff > centerDiffW && rightTotal >= leftTotal ->
                        mi.copy(align = TextAlign.RIGHT, anchorCx = mi.cx)
                    else -> {
                        val anchorCx = if (centerCxs.isNotEmpty()) {
                            val vals = (centerCxs + mi.cx).sorted()
                            val mid = vals.size / 2
                            val snapCx = if (vals.size % 2 == 1) vals[mid] else (vals[mid - 1] + vals[mid]) / 2f
                            if (abs(mi.cx - snapCx) <= 14f) snapCx else mi.cx
                        } else {
                            mi.cx
                        }
                        mi.copy(align = TextAlign.CENTER, anchorCx = anchorCx)
                    }
                }
            }
        }
    }

    fun normalizeOcrText(text: String?): String {
        if (text.isNullOrBlank()) return ""
        return RE_NORM_PUNCT.replace(text.trim(), "").lowercase()
    }
}
