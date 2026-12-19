package com.foxo.android.translation

import com.foxo.android.config.AiConfig
import com.foxo.android.config.FoxoSettings
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody
import okio.Buffer
import okio.BufferedSource
import okio.Source
import okio.Timeout
import okio.buffer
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

    @Test
    fun sseCallRemainsRegisteredDuringStreamReadAndCanCancelMidStream() {
        val token = CancelToken()
        var callCancelledWhileStreaming = false
        var activeCallRef: okhttp3.Call? = null

        val sseLines = listOf(
            "data: {\"choices\":[{\"delta\":{\"content\":\"{\\\"0\\\": \\\"你好\\\"\"}}]}\n\n",
            "data: {\"choices\":[{\"delta\":{\"content\":\", \\\"1\\\": \\\"世界\\\"}\"}}]}\n\n",
            "data: [DONE]\n\n",
        )
        var lineIdx = 0
        val source = object : Source {
            override fun read(sink: Buffer, byteCount: Long): Long {
                if (lineIdx == 1) {
                    token.cancel()
                    callCancelledWhileStreaming = activeCallRef?.isCanceled() == true
                    return -1L
                }
                if (lineIdx >= sseLines.size) return -1L
                val bytes = sseLines[lineIdx++].toByteArray(Charsets.UTF_8)
                sink.write(bytes)
                return bytes.size.toLong()
            }

            override fun timeout(): Timeout = Timeout.NONE
            override fun close() {}
        }

        val client = OkHttpClient.Builder()
            .addInterceptor(Interceptor { chain ->
                activeCallRef = chain.call()
                Response.Builder()
                    .request(chain.request())
                    .protocol(Protocol.HTTP_1_1)
                    .code(200)
                    .message("OK")
                    .header("Content-Type", "text/event-stream; charset=utf-8")
                    .body(object : ResponseBody() {
                        override fun contentType() = "text/event-stream; charset=utf-8".toMediaType()
                        override fun contentLength(): Long = -1L
                        override fun source(): BufferedSource = source.buffer()
                    })
                    .build()
            })
            .build()

        val translator = AiTranslator(httpClient = client)
        val settings = FoxoSettings(
            ai = AiConfig(
                baseUrl = "https://api.example.com/v1",
                apiKey = "sk-test",
                model = "qwen-flash",
            )
        )
        val res = translator.translateChunk(
            batch = listOf(IndexedText(0, "こんにちは"), IndexedText(1, "世界")),
            staticSystemPrompt = AiPromptBuilder.buildStaticSystemPrompt("ja", "zh-CN", isBatch = true),
            settings = settings,
            cancelToken = token,
        )
        assertTrue("Expected OkHttp Call to still be registered and cancelled mid-SSE stream", callCancelledWhileStreaming)
        assertTrue(res.translations.isEmpty())
    }

    @Test
    fun translateChunkOmitsStreamOptionsByDefaultAndSizesMaxTokensFromBatch() {
        val capturedBodies = mutableListOf<JSONObject>()
        val client = OkHttpClient.Builder()
            .addInterceptor(Interceptor { chain ->
                val reqBuf = Buffer()
                chain.request().body?.writeTo(reqBuf)
                capturedBodies += JSONObject(reqBuf.readUtf8())
                val sse = "data: {\"choices\":[{\"delta\":{\"content\":\"{\\\"0\\\":\\\"你好\\\"}\"},\"finish_reason\":\"stop\"}]}\n\ndata: [DONE]\n\n"
                Response.Builder()
                    .request(chain.request())
                    .protocol(Protocol.HTTP_1_1)
                    .code(200)
                    .message("OK")
                    .header("Content-Type", "text/event-stream; charset=utf-8")
                    .body(object : ResponseBody() {
                        override fun contentType() = "text/event-stream; charset=utf-8".toMediaType()
                        override fun contentLength(): Long = sse.toByteArray().size.toLong()
                        override fun source(): BufferedSource = Buffer().writeUtf8(sse)
                    })
                    .build()
            })
            .build()

        val translator = AiTranslator(httpClient = client)
        val settings = FoxoSettings(
            ai = AiConfig(baseUrl = "https://api.example.com/v1", apiKey = "sk-test", model = "qwen-flash")
        )
        val bigGlossary = (1..30).map { "用語$it" to "很长的游戏专有名词译文说明$it" }
        val batch = listOf(IndexedText(0, "こんにちは"))
        translator.translateChunk(
            batch = batch,
            staticSystemPrompt = AiPromptBuilder.buildStaticSystemPrompt("ja", "zh-CN", isBatch = true),
            settings = settings,
            relevantGlossary = bigGlossary,
        )
        translator.translateChunk(
            batch = batch,
            staticSystemPrompt = AiPromptBuilder.buildStaticSystemPrompt("ja", "zh-CN", isBatch = true),
            settings = settings,
            relevantGlossary = bigGlossary,
            includeUsage = true,
        )

        assertEquals(2, capturedBodies.size)
        assertFalse(capturedBodies[0].has("stream_options"))
        assertEquals(256, capturedBodies[0].getInt("max_tokens"))
        assertTrue(capturedBodies[1].has("stream_options"))
        assertTrue(capturedBodies[1].getJSONObject("stream_options").getBoolean("include_usage"))
    }

    @Test
    fun fetchModelsReturnsErrorInsteadOfThrowingOnInvalidUrlOrHeader() {
        val translator = AiTranslator(httpClient = OkHttpClient())

        val (modelsBadUrl, errBadUrl) = translator.fetchModels(
            baseUrl = "not-a-valid-url",
            apiKey = "sk-test",
        )
        assertTrue(modelsBadUrl.isEmpty())
        assertNotNull(errBadUrl)

        val (modelsBadHeader, errBadHeader) = translator.fetchModels(
            baseUrl = "https://api.example.com/v1",
            apiKey = "sk-bad\nheader",
        )
        assertTrue(modelsBadHeader.isEmpty())
        assertNotNull(errBadHeader)
    }

    @Test
    fun translateChunkFallsBackToNonStreamingWhenStreamRejectedWithResponseFormat() {
        val capturedBodies = mutableListOf<JSONObject>()
        val client = OkHttpClient.Builder()
            .addInterceptor(Interceptor { chain ->
                val reqBuf = Buffer()
                chain.request().body?.writeTo(reqBuf)
                val body = JSONObject(reqBuf.readUtf8())
                capturedBodies += body
                if (body.optBoolean("stream", false)) {
                    val err = """{"error":{"message":"stream is not supported for this model"}}"""
                    Response.Builder()
                        .request(chain.request())
                        .protocol(Protocol.HTTP_1_1)
                        .code(400)
                        .message("Bad Request")
                        .header("Content-Type", "application/json")
                        .body(object : ResponseBody() {
                            override fun contentType() = "application/json".toMediaType()
                            override fun contentLength(): Long = err.toByteArray().size.toLong()
                            override fun source(): BufferedSource = Buffer().writeUtf8(err)
                        })
                        .build()
                } else {
                    val ok = """{"choices":[{"message":{"content":"{\"0\":\"你好\"}"}}]}"""
                    Response.Builder()
                        .request(chain.request())
                        .protocol(Protocol.HTTP_1_1)
                        .code(200)
                        .message("OK")
                        .header("Content-Type", "application/json")
                        .body(object : ResponseBody() {
                            override fun contentType() = "application/json".toMediaType()
                            override fun contentLength(): Long = ok.toByteArray().size.toLong()
                            override fun source(): BufferedSource = Buffer().writeUtf8(ok)
                        })
                        .build()
                }
            })
            .build()

        val translator = AiTranslator(httpClient = client)
        val settings = FoxoSettings(
            ai = AiConfig(baseUrl = "https://api.example.com/v1", apiKey = "sk-test", model = "custom-model")
        )
        val res = translator.translateChunk(
            batch = listOf(IndexedText(0, "こんにちは")),
            staticSystemPrompt = AiPromptBuilder.buildStaticSystemPrompt("ja", "zh-CN", isBatch = true),
            settings = settings,
        )
        assertEquals(2, capturedBodies.size)
        assertTrue(capturedBodies[0].optBoolean("stream", false))
        assertFalse(capturedBodies[1].has("stream"))
        assertFalse(capturedBodies[1].optBoolean("stream", false))
        assertEquals("你好", res.translations[0])
    }
}
