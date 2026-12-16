package com.foxo.android.pack

import com.foxo.android.config.AiConfig
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.TranslationMode
import com.foxo.android.translation.CancelToken
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import okio.Buffer
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.File
import java.nio.file.Files

class PackBuilderTest {

    private data class RecordedRequest(
        val url: String,
        val body: JSONObject,
    )

    private fun buildMockClient(
        handler: (index: Int, req: RecordedRequest) -> Pair<Int, String>,
    ): Pair<OkHttpClient, MutableList<RecordedRequest>> {
        val recorded = ArrayList<RecordedRequest>()
        val interceptor = Interceptor { chain ->
            val request = chain.request()
            val buf = Buffer()
            request.body?.writeTo(buf)
            val bodyJson = try {
                JSONObject(buf.readUtf8())
            } catch (_: Exception) {
                JSONObject()
            }
            val rec = RecordedRequest(request.url.toString(), bodyJson)
            val idx = recorded.size
            recorded.add(rec)
            val (code, respBody) = handler(idx, rec)
            Response.Builder()
                .request(request)
                .protocol(Protocol.HTTP_1_1)
                .code(code)
                .message(if (code in 200..299) "OK" else "Error")
                .body(respBody.toResponseBody("application/json; charset=utf-8".toMediaType()))
                .build()
        }
        val client = OkHttpClient.Builder()
            .addInterceptor(interceptor)
            .build()
        return client to recorded
    }

    private fun chatResponse(
        contentObj: JSONObject,
        promptTokens: Int = 100,
        completionTokens: Int = 50,
    ): String {
        return JSONObject()
            .put(
                "choices",
                JSONArray().put(
                    JSONObject().put(
                        "message",
                        JSONObject().put("content", contentObj.toString()),
                    ),
                ),
            )
            .put(
                "usage",
                JSONObject()
                    .put("prompt_tokens", promptTokens)
                    .put("completion_tokens", completionTokens)
                    .put("total_tokens", promptTokens + completionTokens),
            )
            .toString()
    }

    @Test
    fun providerWhitelistAndQwenMtBorrowing() {
        val qwen = PackBuilder.resolveProvider(
            AiConfig(
                baseUrl = "https://dashscope.aliyuncs.com/compatible-mode/v1",
                apiKey = "sk-test-qwen",
                model = "qwen-flash",
            ),
            TranslationMode.ONLINE,
            isZh = true,
        )
        assertTrue(qwen.supported)
        assertEquals("qwen", qwen.provider)
        assertEquals("qwen-flash", qwen.model)
        assertFalse(qwen.borrowedModel)

        val qwenMt = PackBuilder.resolveProvider(
            AiConfig(
                baseUrl = "https://dashscope.aliyuncs.com/compatible-mode/v1",
                apiKey = "sk-test-qwen",
                model = "qwen-mt-flash",
            ),
            TranslationMode.ONLINE,
            isZh = true,
        )
        assertTrue(qwenMt.supported)
        assertEquals("qwen", qwenMt.provider)
        assertEquals("qwen-flash", qwenMt.model)
        assertTrue(qwenMt.borrowedModel)
        assertTrue("qwen-flash" in qwenMt.reason)

        val qwenBlank = PackBuilder.resolveProvider(
            AiConfig(
                baseUrl = "https://dashscope.aliyuncs.com/compatible-mode/v1",
                apiKey = "sk-test-qwen",
                model = "",
            ),
            TranslationMode.ONLINE,
            isZh = true,
        )
        assertTrue(qwenBlank.supported)
        assertEquals("qwen-flash", qwenBlank.model)

        val ds = PackBuilder.resolveProvider(
            AiConfig(
                baseUrl = "https://api.deepseek.com/v1",
                apiKey = "sk-test-ds",
                model = "",
            ),
            TranslationMode.ONLINE,
            isZh = true,
        )
        assertTrue(ds.supported)
        assertEquals("deepseek", ds.provider)
        assertEquals("deepseek-flash", ds.model)

        val badCases = listOf(
            AiConfig("https://api.openai.com/v1", "sk-x", "gpt-4o-mini") to TranslationMode.ONLINE,
            AiConfig("http://localhost:11434/v1", "", "qwen2.5:7b") to TranslationMode.ONLINE,
            AiConfig("https://openrouter.ai/api/v1", "sk-x", "openai/gpt-4o-mini") to TranslationMode.ONLINE,
            AiConfig("https://api.deepseek.com/v1", "", "deepseek-flash") to TranslationMode.ONLINE,
            AiConfig("https://api.deepseek.com/v1", "sk-x", "deepseek-flash") to TranslationMode.LOCAL,
        )
        for ((cfg, mode) in badCases) {
            val res = PackBuilder.resolveProvider(cfg, mode, isZh = true)
            assertFalse(res.supported)
            assertTrue(res.reason.isNotBlank())
            assertFalse("编程工具" in res.reason)
            assertFalse("Skill" in res.reason)
        }
    }

    @Test
    fun webSearchOptionsAnd400Stripping() {
        val pDs = JSONObject().put("model", "deepseek-flash")
        PackBuilder.applyWebSearchOptions(pDs, "deepseek", enableSearch = true)
        assertEquals("disabled", pDs.getJSONObject("thinking").getString("type"))
        val tools = pDs.getJSONArray("tools")
        assertEquals(2, tools.length())
        assertEquals("deepseek_web_search", tools.getJSONObject(0).getString("name"))
        assertEquals("deepseek_read_url", tools.getJSONObject(1).getString("name"))

        val pReasoner = JSONObject().put("model", "deepseek-reasoner")
        PackBuilder.applyWebSearchOptions(pReasoner, "deepseek", enableSearch = false)
        assertFalse(pReasoner.has("thinking"))
        assertFalse(pReasoner.has("tools"))

        val pQwen = JSONObject().put("model", "qwen-flash")
        PackBuilder.applyWebSearchOptions(pQwen, "qwen", enableSearch = true)
        assertFalse(pQwen.getBoolean("enable_thinking"))
        assertTrue(pQwen.getBoolean("enable_search"))
        assertEquals("turbo", pQwen.getJSONObject("search_options").getString("search_strategy"))

        val pQwenOff = JSONObject().put("model", "qwen-flash")
        PackBuilder.applyWebSearchOptions(pQwenOff, "qwen", enableSearch = false)
        assertFalse(pQwenOff.getBoolean("enable_thinking"))
        assertFalse(pQwenOff.has("enable_search"))
        assertFalse(pQwenOff.has("search_options"))
    }

    @Test
    fun buildStandardFourStagePackWithMockedHttp() {
        val tempDir = Files.createTempDirectory("foxo_builder_std").toFile()
        try {
            val s1 = chatResponse(
                JSONObject()
                    .put("jp_title", "ウマ娘 プリティーダービー")
                    .put("zh_title", "赛马娘")
                    .put("suggested_id", "umamusume")
                    .put("genre", "育成シミュレーション")
                    .put("familiarity", "high")
                    .put("sources", JSONArray().put("https://gamewith.jp/uma-musume/"))
                    .put("description", "赛马娘日服核心术语与直替词库"),
                promptTokens = 120,
                completionTokens = 80,
            )
            val s2 = chatResponse(
                JSONObject().put(
                    "terms",
                    JSONObject()
                        .put("トレセン学園", "特雷森学园")
                        .put("スピード", "速度")
                        .put("スタミナ", "耐力"),
                ),
                promptTokens = 200,
                completionTokens = 150,
            )
            val s3 = chatResponse(
                JSONObject().put(
                    "entries",
                    JSONArray()
                        .put(JSONObject().put("category", "ui").put("title", "主菜单").put("src", "育成開始").put("dst", "开始培育"))
                        .put(JSONObject().put("category", "skill").put("title", "加速").put("src", "速度が{0}%上昇する").put("dst", "速度提升{0}%"))
                        .put(JSONObject().put("category", "skill").put("title", "坏条目").put("src", "速度が上昇する").put("dst", "速度提升{0}%")),
                ),
                promptTokens = 250,
                completionTokens = 180,
            )
            val s4 = chatResponse(
                JSONObject().put(
                    "entries",
                    JSONArray().put(
                        JSONObject().put("category", "skill").put("title", "回复").put("src", "持久力が{0}%回復する").put("dst", "恢复{0}%持久力"),
                    ),
                ),
                promptTokens = 220,
                completionTokens = 140,
            )
            val responses = listOf(s1, s2, s3, s4)
            val (client, recorded) = buildMockClient { idx, _ ->
                200 to responses[idx]
            }

            val mgr = GamePackManager.fromRawPacks(emptyMap(), emptyMap(), userPacksDir = tempDir)
            val settings = FoxoSettings(
                language = "zh",
                translationMode = TranslationMode.ONLINE,
                ai = AiConfig(
                    baseUrl = "https://api.deepseek.com/v1",
                    apiKey = "sk-mock-never-real",
                    model = "deepseek-flash",
                ),
            )
            val builder = PackBuilder(client)
            val progressEvents = ArrayList<Triple<Int, Int, PackBuildStage>>()
            val res = builder.buildGamePackWithAi(
                gameName = "赛马娘",
                settings = settings,
                gamePackManager = mgr,
                tier = "standard",
                enableSearch = true,
                onProgress = { step, total, stage, _, _ ->
                    progressEvents.add(Triple(step, total, stage))
                },
            )

            assertEquals(4, recorded.size)
            val firstTools = recorded[0].body.getJSONArray("tools")
            assertEquals("deepseek_web_search", firstTools.getJSONObject(0).getString("name"))
            assertFalse(res.cancelled)
            assertEquals("umamusume", res.packId)
            assertEquals(3, res.termsCount)
            assertEquals(3, res.entriesCount)
            assertTrue(res.warnings.isNotEmpty())
            assertEquals(200 + 350 + 430 + 360, res.usage.totalTokens)
            assertEquals(4, res.usage.requests)
            assertEquals(4, progressEvents.size)
            assertTrue(File(tempDir, "umamusume.json").isFile)
            assertEquals("开始培育", mgr.lookupGlossaryExact("育成開始", "umamusume"))
        } finally {
            tempDir.deleteRecursively()
        }
    }

    @Test
    fun http400StripsSearchParamsAndRetriesOnce() {
        val tempDir = Files.createTempDirectory("foxo_builder_400").toFile()
        try {
            val responses = listOf(
                400 to """{"error":"enable_search not supported"}""",
                200 to chatResponse(
                    JSONObject()
                        .put("jp_title", "Test")
                        .put("zh_title", "测试游戏")
                        .put("suggested_id", "test_game")
                        .put("familiarity", "high"),
                ),
                200 to chatResponse(JSONObject().put("terms", JSONObject().put("テスト", "测试"))),
                200 to chatResponse(
                    JSONObject().put(
                        "entries",
                        JSONArray().put(JSONObject().put("category", "ui").put("src", "開始").put("dst", "开始")),
                    ),
                ),
            )
            val (client, recorded) = buildMockClient { idx, _ -> responses[idx] }
            val mgr = GamePackManager.fromRawPacks(emptyMap(), emptyMap(), userPacksDir = tempDir)
            val settings = FoxoSettings(
                translationMode = TranslationMode.ONLINE,
                ai = AiConfig(
                    baseUrl = "https://dashscope.aliyuncs.com/compatible-mode/v1",
                    apiKey = "sk-mock",
                    model = "qwen-flash",
                ),
            )
            val res = PackBuilder(client).buildGamePackWithAi(
                gameName = "测试游戏",
                settings = settings,
                gamePackManager = mgr,
                tier = "core",
                enableSearch = true,
            )

            assertEquals(4, recorded.size)
            assertTrue(recorded[0].body.has("enable_search"))
            assertFalse(recorded[1].body.has("enable_search"))
            assertEquals("test_game", res.packId)
            assertEquals(1, res.termsCount)
        } finally {
            tempDir.deleteRecursively()
        }
    }

    @Test
    fun cancelAfterStage2ReturnsPartialPack() {
        val tempDir = Files.createTempDirectory("foxo_builder_cancel").toFile()
        try {
            val cancelToken = CancelToken()
            val s1 = chatResponse(
                JSONObject()
                    .put("jp_title", "Demo")
                    .put("zh_title", "演示游戏")
                    .put("suggested_id", "demo_cancel")
                    .put("familiarity", "medium"),
            )
            val s2 = chatResponse(
                JSONObject().put(
                    "terms",
                    JSONObject().put("攻撃", "攻击").put("スキル", "技能"),
                ),
            )
            val (client, recorded) = buildMockClient { idx, _ ->
                when (idx) {
                    0 -> 200 to s1
                    1 -> 200 to s2
                    else -> {
                        fail("Stage 3 should not run after CancelToken is cancelled")
                        500 to "{}"
                    }
                }
            }
            val mgr = GamePackManager.fromRawPacks(emptyMap(), emptyMap(), userPacksDir = tempDir)
            val settings = FoxoSettings(
                translationMode = TranslationMode.ONLINE,
                ai = AiConfig("https://api.deepseek.com/v1", "sk-mock", "deepseek-flash"),
            )
            val res = PackBuilder(client).buildGamePackWithAi(
                gameName = "演示游戏",
                settings = settings,
                gamePackManager = mgr,
                tier = "core",
                cancelToken = cancelToken,
                onProgress = { step, _, _, _, _ ->
                    if (step == 3) {
                        cancelToken.cancel()
                    }
                },
            )

            assertEquals(2, recorded.size)
            assertTrue(res.cancelled)
            assertNotNull(res.partialPack)
            assertEquals(2, res.partialPack!!.terms.size)
        } finally {
            tempDir.deleteRecursively()
        }
    }

    @Test
    fun galgameArchetypeInferenceAndPromptAdaptation() {
        assertEquals("vn_gal", inferGameArchetype("", "恋愛アドベンチャー / Galgame"))
        assertEquals("vn_gal", inferGameArchetype("", "Visual Novel"))
        assertEquals("rpg_action", inferGameArchetype("", "アクションRPG"))
        assertEquals("slg_strategy", inferGameArchetype("", "戦棋 SLG"))
        assertEquals("other", inferGameArchetype("", "リズムゲーム"))
        assertEquals("vn_gal", inferGameArchetype("vn_gal", "RPG"))

        val tempDir = Files.createTempDirectory("foxo_builder_vn").toFile()
        try {
            val responses = listOf(
                200 to chatResponse(
                    JSONObject()
                        .put("jp_title", "千恋＊万花")
                        .put("zh_title", "千恋万花")
                        .put("suggested_id", "senren_banka")
                        .put("genre", "恋愛アドベンチャー")
                        .put("archetype", "vn_gal")
                        .put("familiarity", "high")
                        .put("sources", JSONArray().put("https://yuzu-soft.com/"))
                        .put("description", "柚子社和风恋爱视觉小说"),
                ),
                200 to chatResponse(
                    JSONObject().put(
                        "terms",
                        JSONObject()
                            .put("朝武芳乃", "朝武芳乃")
                            .put("叢雨", "丛雨")
                            .put("穂織", "穗织"),
                    ),
                ),
                200 to chatResponse(
                    JSONObject().put(
                        "entries",
                        JSONArray()
                            .put(JSONObject().put("category", "ui").put("title", "存档").put("src", "セーブ").put("dst", "存档"))
                            .put(JSONObject().put("category", "system").put("title", "回想").put("src", "バックログ").put("dst", "对话履历")),
                    ),
                ),
                200 to chatResponse(
                    JSONObject().put(
                        "entries",
                        JSONArray()
                            .put(JSONObject().put("category", "location").put("title", "地点").put("src", "建実神社").put("dst", "建实神社"))
                            .put(JSONObject().put("category", "story").put("title", "路线").put("src", "叢雨ルート").put("dst", "丛雨线"))
                            .put(JSONObject().put("category", "dialogue").put("title", "固定提示").put("src", "タイトルに戻りますか？").put("dst", "要返回标题画面吗？")),
                    ),
                ),
            )
            val (client, recorded) = buildMockClient { idx, _ -> responses[idx] }
            val mgr = GamePackManager.fromRawPacks(emptyMap(), emptyMap(), userPacksDir = tempDir)
            val settings = FoxoSettings(
                translationMode = TranslationMode.ONLINE,
                ai = AiConfig("https://api.deepseek.com/v1", "sk-mock", "deepseek-flash"),
            )
            val res = PackBuilder(client).buildGamePackWithAi(
                gameName = "千恋万花",
                settings = settings,
                gamePackManager = mgr,
                tier = "standard",
            )

            assertEquals("vn_gal", res.archetype)
            assertEquals("senren_banka", res.packId)
            val s4UserMsg = recorded[3].body.getJSONArray("messages").getJSONObject(1).getString("content")
            assertTrue("route/chapter" in s4UserMsg)
            assertTrue("Do not invent RPG equipment" in s4UserMsg)

            val savedJson = JSONObject(File(tempDir, "senren_banka.json").readText(Charsets.UTF_8))
            assertEquals("vn_gal", savedJson.getJSONObject("meta").getString("archetype"))
        } finally {
            tempDir.deleteRecursively()
        }
    }

    @Test
    fun incrementalUpdatePreservesExistingAndHandlesBuiltInPack() {
        val tempDir = Files.createTempDirectory("foxo_builder_update").toFile()
        try {
            val builtInDemo = GamePack(
                packId = "demo_rpg",
                meta = GamePackMeta(
                    id = "demo_rpg",
                    name = "演示RPG (Demo RPG)",
                    srcLang = "ja",
                    destLang = "zh-CN",
                    version = "1.2.3",
                    description = "演示词库",
                    archetype = "rpg_action",
                    updatedAt = "2026-10-01",
                ),
                termsMap = mapOf("既存用語" to "用户自定义译名"),
                entriesList = listOf(
                    GamePackEntry(category = "ui", title = "菜单", src = "開始", dst = "开始", enabled = true),
                ),
            )
            val mgr = GamePackManager.fromRawPacks(
                packs = mapOf("demo_rpg" to builtInDemo),
                gameDict = emptyMap(),
                userPacksDir = tempDir,
            )

            val updateResponses = listOf(
                200 to chatResponse(
                    JSONObject()
                        .put("archetype", "rpg_action")
                        .put("update_summary", "新增2.0版本角色与活动")
                        .put("sources", JSONArray().put("https://example.com/v2")),
                    promptTokens = 80,
                    completionTokens = 40,
                ),
                200 to chatResponse(
                    JSONObject().put(
                        "terms",
                        JSONObject()
                            .put("既存用語", "不应覆盖旧译名")
                            .put("新キャラ", "新角色"),
                    ),
                    promptTokens = 100,
                    completionTokens = 50,
                ),
                200 to chatResponse(
                    JSONObject().put(
                        "entries",
                        JSONArray()
                            .put(JSONObject().put("category", "ui").put("src", "開始").put("dst", "不应覆盖"))
                            .put(JSONObject().put("category", "skill").put("src", "新スキル{0}%").put("dst", "新技能{0}%")),
                    ),
                    promptTokens = 110,
                    completionTokens = 60,
                ),
                200 to chatResponse(JSONObject().put("archetype", "rpg_action").put("update_summary", "无新增")),
                200 to chatResponse(JSONObject().put("terms", JSONObject())),
                200 to chatResponse(JSONObject().put("entries", JSONArray())),
            )
            val (client, _) = buildMockClient { idx, _ -> updateResponses[idx] }
            val settings = FoxoSettings(
                translationMode = TranslationMode.ONLINE,
                ai = AiConfig("https://dashscope.aliyuncs.com/compatible-mode/v1", "sk-mock", "qwen-flash"),
            )
            val builder = PackBuilder(client)

            val res1 = builder.updateGamePackWithAi(
                packId = "demo_rpg",
                settings = settings,
                gamePackManager = mgr,
            )
            assertTrue(res1.isUpdate)
            assertFalse(res1.upToDate)
            assertEquals("1.2.4", res1.version)
            assertEquals(1, res1.addedTerms)
            assertEquals(1, res1.addedEntries)
            assertEquals(2, res1.termsCount)
            assertEquals(2, res1.entriesCount)
            assertEquals(440, res1.usage.totalTokens)

            val savedPack = mgr.getPack("demo_rpg")
            assertNotNull(savedPack)
            assertEquals("用户自定义译名", savedPack!!.terms["既存用語"])
            assertEquals("新角色", savedPack.terms["新キャラ"])
            assertEquals("1.2.4", savedPack.meta.version)
            assertEquals("开始", savedPack.match("開始"))
            assertEquals("新技能50%", savedPack.match("新スキル50%"))
            assertTrue(File(tempDir, "demo_rpg.json").isFile)

            val res2 = builder.updateGamePackWithAi(
                packId = "demo_rpg",
                settings = settings,
                gamePackManager = mgr,
            )
            assertTrue(res2.upToDate)
            assertEquals(0, res2.addedTerms)
            assertEquals(0, res2.addedEntries)
        } finally {
            tempDir.deleteRecursively()
        }
    }

    @Test
    fun slugifyValidationAndDeleteProtection() {
        val cnSlug = slugifyPackId("未知中文游戏")
        assertTrue(cnSlug.startsWith("game_"))
        assertEquals(13, cnSlug.length)
        assertEquals("demo_game_2", slugifyPackId("Demo Game", existingIds = setOf("demo_game")))

        try {
            PackBuilder.validateAndNormalizePackData(
                JSONObject()
                    .put("meta", JSONObject().put("name", "empty"))
                    .put("terms", JSONObject())
                    .put("entries", JSONArray()),
            )
            fail("Expected IllegalArgumentException for empty pack")
        } catch (_: IllegalArgumentException) {
            // expected
        }

        val tempDir = Files.createTempDirectory("foxo_builder_del").toFile()
        try {
            val protectedPack = GamePack("azur_promilia", GamePackMeta("azur_promilia", "Azur"), mapOf("A" to "甲"), emptyList())
            val customPack = GamePack("custom_game", GamePackMeta("custom_game", "Custom"), mapOf("B" to "乙"), emptyList())
            val mgr = GamePackManager.fromRawPacks(mapOf("azur_promilia" to protectedPack), emptyMap(), userPacksDir = tempDir)
            mgr.saveUserPack(protectedPack)
            mgr.saveUserPack(customPack)

            assertFalse(mgr.deleteCustomPack("azur_promilia"))
            assertTrue(mgr.deleteCustomPack("custom_game"))
            assertFalse(File(tempDir, "custom_game.json").exists())
            assertNull(mgr.getPack("custom_game"))
            assertFalse(mgr.deleteCustomPack("custom_game"))
        } finally {
            tempDir.deleteRecursively()
        }
    }
}
