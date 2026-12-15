package com.foxo.android.translation

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AiTranslatorTest {

    @Test
    fun incrementalJsonExtractorHandlesSplitChunksAndEscapes() {
        val extractor = IncrementalJsonPairExtractor()
        val out = mutableListOf<Pair<String, String>>()

        out += extractor.feed("""{"0": "第一""")
        assertTrue(out.isEmpty())

        out += extractor.feed("""行\"引用\"\n换行", "1": "\u6d4b\u8bd5""")
        assertEquals(1, out.size)
        assertEquals("0", out[0].first)
        assertEquals("第一行\"引用\"\n换行", out[0].second)

        out += extractor.feed("""完成", "meta": {"ignored": 1}, "2": "第三条"}""")
        assertEquals(3, out.size)
        assertEquals("1" to "测试完成", out[1])
        assertEquals("2" to "第三条", out[2])
    }

    @Test
    fun systemPromptAndSpeedOptionsMatchPcRules() {
        val p1 = AiPromptBuilder.buildStaticSystemPrompt("ja", "zh-CN", isBatch = true)
        val p2 = AiPromptBuilder.buildStaticSystemPrompt("ja", "zh-CN", isBatch = true)
        assertEquals(p1, p2)
        assertTrue(p1.contains("Glossary terms"))
        assertTrue(p1.contains("JSON object"))

        val qwenPayload = AiPromptBuilder.applySpeedOptions(
            JSONObject(),
            "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "qwen-flash",
            disableThinking = true,
        )
        assertEquals(false, qwenPayload.getBoolean("enable_thinking"))

        val qwenMtPayload = AiPromptBuilder.applySpeedOptions(
            JSONObject(),
            "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "qwen-mt-flash",
            disableThinking = true,
        )
        assertFalse(qwenMtPayload.has("enable_thinking"))

        val dsFlashPayload = AiPromptBuilder.applySpeedOptions(
            JSONObject(),
            "https://api.deepseek.com/v1",
            "deepseek-flash",
            disableThinking = true,
        )
        assertEquals("disabled", dsFlashPayload.getJSONObject("thinking").getString("type"))

        val dsReasonerPayload = AiPromptBuilder.applySpeedOptions(
            JSONObject(),
            "https://api.deepseek.com/v1",
            "deepseek-reasoner",
            disableThinking = true,
        )
        assertFalse(dsReasonerPayload.has("thinking"))
    }

    @Test
    fun glossaryScannerMatchesAsciiWordBoundariesAndLookalikeKana() {
        val pool = mapOf(
            "HP" to "生命值",
            "ATK" to "攻击力",
            "キボ" to "奇波",
            "アニマ" to "灵子",
            "未登場" to "未登场",
        )
        val texts = listOf("キポの最大HPとア二マ効果", "shaped is not hp")
        val hits = GlossaryScanner.getRelevantGlossary(texts, pool, maxItems = 40)
        val hitMap = hits.toMap()

        assertEquals("生命值", hitMap["HP"])
        assertEquals("奇波", hitMap["キボ"])
        assertEquals("灵子", hitMap["アニマ"])
        assertFalse(hitMap.containsKey("ATK"))
        assertFalse(hitMap.containsKey("未登場"))
    }

    @Test
    fun chunkPlanningAndStrategyAdaptToProxyAndTtft() {
        val direct = AiPromptBuilder.resolveAiChunkStrategy(
            baseUrl = "https://dashscope.aliyuncs.com/compatible-mode/v1",
            lastTtftMs = 450,
            turboMode = true,
            turboChunkSize = 6,
            maxConcurrency = 8,
        )
        assertEquals(6, direct.chunkSize)
        assertEquals(8, direct.maxConcurrency)
        assertEquals(45, direct.longTextLen)

        val proxy = AiPromptBuilder.resolveAiChunkStrategy(
            baseUrl = "https://openrouter.ai/api/v1",
            lastTtftMs = 500,
            turboMode = true,
            turboChunkSize = 6,
            maxConcurrency = 8,
        )
        assertEquals(24, proxy.chunkSize)
        assertEquals(2, proxy.maxConcurrency)
        assertEquals(90, proxy.longTextLen)

        val longStr = "あ".repeat(50)
        val chunks = AiPromptBuilder.planAiChunks(
            texts = listOf("短語1", longStr, "短語2"),
            turboMode = true,
            turboChunkSize = 6,
            longTextLen = 45,
        )
        assertEquals(2, chunks.size)
        assertEquals(1, chunks[0].size)
        assertEquals(1, chunks[0][0].origIndex)
        assertEquals(2, chunks[1].size)

        val parsedFence = AiPromptBuilder.extractJsonObject("```json\n{\"0\":\"测试\"}\n```")
        assertNotNull(parsedFence)
        assertEquals("测试", parsedFence?.getString("0"))
    }
}
