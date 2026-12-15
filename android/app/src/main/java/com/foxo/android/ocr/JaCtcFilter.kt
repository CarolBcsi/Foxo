package com.foxo.android.ocr

import java.nio.charset.Charset

data class CtcDecodeResult(
    val text: String,
    val score: Float,
)

class JaCtcFilter(dictLines: List<String>) {
    private val characters: List<String> = buildList(dictLines.size + 2) {
        add("") // index 0: CTC blank
        addAll(dictLines)
        add(" ") // trailing space token matching RapidOCR CTCLabelDecode
    }

    private val jaInvalidMask: BooleanArray? = buildMask(characters)

    fun invalidCount(): Int = jaInvalidMask?.count { it } ?: 0

    fun isCharAllowedInJa(ch: String): Boolean {
        if (ch.isEmpty() || ch == " " || ch == "\u3000") return true
        if (ch.length == 1 && ch[0] in EXTRA_ALLOWED_CHARS) return true
        val encoder = MS932_CHARSET?.newEncoder() ?: return true
        return encoder.canEncode(ch)
    }

    fun decodeGreedy(
        logits: FloatArray,
        timeSteps: Int,
        numClasses: Int,
        srcLang: String = "ja",
    ): CtcDecodeResult {
        if (timeSteps <= 0 || numClasses <= 0 || logits.size < timeSteps * numClasses) {
            return CtcDecodeResult("", 0f)
        }
        val mask = if (srcLang == "ja") jaInvalidMask else null
        val sb = StringBuilder()
        var prevIdx = 0
        var scoreSum = 0f
        var tokenCount = 0

        for (t in 0 until timeSteps) {
            val base = t * numClasses
            var bestIdx = 0
            var bestProb = Float.NEGATIVE_INFINITY
            val limit = minOf(numClasses, characters.size)
            for (c in 0 until limit) {
                if (mask != null && c < mask.size && mask[c]) {
                    continue
                }
                val v = logits[base + c]
                if (v > bestProb) {
                    bestProb = v
                    bestIdx = c
                }
            }
            if (bestIdx > 0 && bestIdx != prevIdx) {
                val ch = characters[bestIdx]
                if (ch.isNotEmpty()) {
                    sb.append(ch)
                    scoreSum += bestProb.coerceIn(0f, 1f)
                    tokenCount++
                }
            }
            prevIdx = bestIdx
        }

        val text = sb.toString()
        val avgScore = if (tokenCount > 0) scoreSum / tokenCount.toFloat() else 0f
        return CtcDecodeResult(text = text, score = avgScore)
    }

    companion object {
        private val EXTRA_ALLOWED_CHARS: Set<Char> = "—•·～〜♥♡♦✦✧▶▷►▻▸◂◀◁".toSet()

        private val MS932_CHARSET: Charset? = try {
            Charset.forName("MS932")
        } catch (_: Exception) {
            try {
                Charset.forName("Shift_JIS")
            } catch (_: Exception) {
                null
            }
        }

        fun fromRawDictText(dictText: String): JaCtcFilter {
            val lines = dictText.split('\n').map { it.trimEnd('\r') }
            val trimmed = if (lines.isNotEmpty() && lines.last().isEmpty()) {
                lines.dropLast(1)
            } else {
                lines
            }
            return JaCtcFilter(trimmed)
        }

        private fun buildMask(chars: List<String>): BooleanArray? {
            if (chars.size <= 10000) return null
            val encoder = MS932_CHARSET?.newEncoder() ?: return null
            val mask = BooleanArray(chars.size)
            var anyMasked = false
            for (i in 1 until chars.size) {
                val ch = chars[i]
                if (ch.isEmpty() || ch == " " || ch == "\u3000") continue
                if (ch.length == 1 && ch[0] in EXTRA_ALLOWED_CHARS) continue
                if (!encoder.canEncode(ch)) {
                    mask[i] = true
                    anyMasked = true
                }
            }
            return if (anyMasked) mask else null
        }
    }
}
