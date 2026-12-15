package com.foxo.android.ocr

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class OcrPostProcessorAndFilterTest {

    private fun resolveRepoFile(relPath: String): File {
        var cur: File? = File(System.getProperty("user.dir") ?: ".").absoluteFile
        for (i in 0..4) {
            if (cur == null) break
            val cand = File(cur, relPath)
            if (cand.exists()) return cand
            cur = cur.parentFile
        }
        error("Could not locate repo file: $relPath")
    }

    @Test
    fun jaCtcFilterBlocksSimplifiedOnlyCharsAndPreservesJapanese() {
        val dictText = resolveRepoFile("models/ocr/ppocrv5_dict.txt").readText(Charsets.UTF_8)
        val filter = JaCtcFilter.fromRawDictText(dictText)

        assertTrue(filter.invalidCount() > 1000)
        assertFalse(filter.isCharAllowedInJa("术"))
        assertFalse(filter.isCharAllowedInJa("值"))
        assertTrue(filter.isCharAllowedInJa("術"))
        assertTrue(filter.isCharAllowedInJa("ボ"))
        assertTrue(filter.isCharAllowedInJa("偵"))
        assertTrue(filter.isCharAllowedInJa("察"))
        assertTrue(filter.isCharAllowedInJa("◆"))
    }

    @Test
    fun ctcDecodeGreedyMasksSimplifiedCharsInJaModeOnly() {
        // Fake tiny dict > 10000 not needed for unit decode unless mask built; build real dict filter
        val lines = MutableList(10010) { "あ" }
        lines[0] = "キ"
        lines[1] = "术"
        lines[2] = "ボ"
        val filter = JaCtcFilter(lines)

        // Dict indices: 0=blank, 1="キ", 2="术", 3="ボ", ...
        val numClasses = lines.size + 2
        val timeSteps = 2
        val logits = FloatArray(timeSteps * numClasses) { 0.001f }
        // t=0: "キ" highest
        logits[0 * numClasses + 1] = 0.95f
        // t=1: "术" highest (0.90) vs "ボ" second (0.80)
        logits[1 * numClasses + 2] = 0.90f
        logits[1 * numClasses + 3] = 0.80f

        val jaDecoded = filter.decodeGreedy(logits, timeSteps, numClasses, srcLang = "ja")
        assertEquals("キボ", jaDecoded.text)

        val zhDecoded = filter.decodeGreedy(logits, timeSteps, numClasses, srcLang = "zh-CN")
        assertEquals("キ术", zhDecoded.text)
    }

    @Test
    fun postProcessorCleansMergesAndIsolatesColumnsAndStatLines() {
        // Symmetric ◆...◆ preserved vs single leading ◆ stripped
        assertEquals("◆農園本部◆", OcrPostProcessor.cleanOcrText("◆農園本部◆", srcLang = "ja"))
        assertEquals("探索任務", OcrPostProcessor.cleanOcrText("◆探索任務", srcLang = "ja"))
        assertEquals("イベント", OcrPostProcessor.cleanOcrText("*イベント", srcLang = "ja"))
        assertEquals("完了しました。", OcrPostProcessor.cleanOcrText("完了しました9", srcLang = "ja"))

        // Tighten DBNet box
        val rawBox = OcrBox(100f, 100f, 300f, 130f, "攻撃力")
        val tight = OcrPostProcessor.tightenBox(rawBox)
        assertTrue(tight.y1 > rawBox.y1 && tight.y2 < rawBox.y2)

        // Same-row fragment merge
        val frag1 = OcrBox(10f, 50f, 120f, 74f, "探索へ派遣す")
        val frag2 = OcrBox(122f, 50f, 180f, 74f, "る(19/20)")
        val rowMerged = OcrPostProcessor.mergeSameRowFragments(listOf(frag1, frag2))
        assertEquals(1, rowMerged.size)
        assertEquals("探索へ派遣する(19/20)", rowMerged[0].text)

        // Paragraph merge isolates stat line & dual columns, while merging wrapped description
        val items = listOf(
            OcrBox(20f, 100f, 300f, 124f, "所持数：0"),
            OcrBox(20f, 132f, 300f, 156f, "攻撃力が120%上昇し"),
            OcrBox(20f, 160f, 180f, 184f, "8秒間継続する。"),
            OcrBox(500f, 132f, 720f, 156f, "右カラムのスキル説明"),
        )
        val merged = OcrPostProcessor.mergeLinesIntoParagraphs(items)
        assertEquals(3, merged.size)
        assertEquals("所持数：0", merged[0].text)
        assertEquals("攻撃力が120%上昇し8秒間継続する。", merged[1].text)
        assertEquals("右カラムのスキル説明", merged[2].text)

        // Pure kanji JA UI kept; 000000 noise & simplified Chinese dropped
        assertTrue(OcrPostProcessor.shouldTranslate("装備編成", srcLang = "ja", destLang = "zh-CN"))
        assertFalse(OcrPostProcessor.shouldTranslate("は0000009", srcLang = "ja", destLang = "zh-CN"))
        assertFalse(OcrPostProcessor.shouldTranslate("开始游戏", srcLang = "ja", destLang = "zh-CN"))
    }

    @Test
    fun colorSamplerSelectsHighContrastForegroundAndFallsBackOnNoisyRing() {
        val w = 120
        val h = 60
        // Light panel background (#F2EBE6) -> dark text #1A1F29
        val lightPixels = IntArray(w * h) { (0xFF shl 24) or (0xF2 shl 16) or (0xEB shl 8) or 0xE6 }
        val box = OcrBox(20f, 15f, 100f, 45f, "ボタン")
        val lightStyle = ColorSampler.sampleBoxStyle(lightPixels, w, h, box)
        assertEquals("#1A1F29", lightStyle.fgHex)

        // Dark panel with noisy high-contrast outer ring -> inner corners consistent dark
        val darkCard = IntArray(w * h) { yx ->
            val y = yx / w
            val x = yx % w
            val inside = x in 20..100 && y in 15..45
            if (inside) {
                (0xFF shl 24) or (22 shl 16) or (26 shl 8) or 34
            } else if ((x + y) % 2 == 0) {
                (0xFF shl 24) or (255 shl 16) or (255 shl 8) or 255
            } else {
                (0xFF shl 24) or (10 shl 16) or (10 shl 8) or 10
            }
        }
        val darkStyle = ColorSampler.sampleBoxStyle(darkCard, w, h, box)
        assertEquals("#F8FAFC", darkStyle.fgHex)
    }
}
