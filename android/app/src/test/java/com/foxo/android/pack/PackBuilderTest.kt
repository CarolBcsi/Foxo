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
            assertEquals(PACK_ORIGIN_PERSONAL, mgr.getPack("umamusume")!!.meta.origin)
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

    @Test
    fun forkIdentityAndOriginMetadataRoundTrip() {
        assertTrue(PackBuilder.isOfficialPack("azur_promilia"))
        assertTrue(PackBuilder.isOfficialPack("custom_official", PACK_ORIGIN_OFFICIAL))
        assertTrue(PackBuilder.isOfficialPack("custom_official", "OFFICIAL"))
        assertFalse(PackBuilder.isOfficialPack("custom_game", PACK_ORIGIN_PERSONAL))
        assertFalse(PackBuilder.isOfficialPack("custom_game", ""))

        assertEquals(
            "azur_promilia_personal" to "蓝色星原（个人版）",
            PackBuilder.resolveForkPackIdentity("azur_promilia", "蓝色星原", emptySet()),
        )
        assertEquals(
            "azur_promilia_personal_2" to "蓝色星原（个人版 2）",
            PackBuilder.resolveForkPackIdentity(
                "azur_promilia",
                "蓝色星原",
                setOf("azur_promilia_personal"),
            ),
        )
        assertEquals(
            "azur_promilia_personal_3" to "蓝色星原（个人版 3）",
            PackBuilder.resolveForkPackIdentity(
                "azur_promilia",
                "蓝色星原",
                setOf("azur_promilia_personal", "azur_promilia_personal_2"),
            ),
        )

        val packWithOrigin = GamePack(
            packId = "azur_promilia_personal",
            meta = GamePackMeta(
                id = "azur_promilia_personal",
                name = "蓝色星原（个人版）",
                origin = PACK_ORIGIN_PERSONAL,
                forkedFrom = "azur_promilia",
            ),
            termsMap = mapOf("星臨者" to "星临者"),
            entriesList = emptyList(),
        )
        val jsonStr = packWithOrigin.toJsonString()
        val metaObj = JSONObject(jsonStr).getJSONObject("meta")
        assertEquals(PACK_ORIGIN_PERSONAL, metaObj.getString("origin"))
        assertEquals("azur_promilia", metaObj.getString("forked_from"))
        val parsed = GamePack.fromJson("azur_promilia_personal", jsonStr)
        assertEquals(PACK_ORIGIN_PERSONAL, parsed.meta.origin)
        assertEquals("azur_promilia", parsed.meta.forkedFrom)

        val plainPack = GamePack(
            packId = "plain",
            meta = GamePackMeta(id = "plain", name = "Plain"),
            termsMap = mapOf("A" to "甲"),
            entriesList = emptyList(),
        )
        val plainMeta = JSONObject(plainPack.toJsonString()).getJSONObject("meta")
        assertFalse(plainMeta.has("origin"))
        assertFalse(plainMeta.has("forked_from"))
    }

    @Test
    fun updateOfficialPackForksAndLeavesOriginalUntouched() {
        val tempDir = Files.createTempDirectory("foxo_builder_fork").toFile()
        try {
            val officialPack = GamePack(
                packId = "azur_promilia",
                meta = GamePackMeta(
                    id = "azur_promilia",
                    name = "蓝色星原",
                    version = "1.6.2",
                    archetype = "rpg_action",
                    updatedAt = "2026-10-01",
                ),
                termsMap = mapOf("キボ" to "奇波"),
                entriesList = listOf(
                    GamePackEntry(category = "ui", title = "开始", src = "開始", dst = "开始"),
                ),
            )
            val mgr = GamePackManager.fromRawPacks(
                packs = mapOf("azur_promilia" to officialPack),
                gameDict = emptyMap(),
                userPacksDir = tempDir,
            )
            val settings = FoxoSettings(
                translationMode = TranslationMode.ONLINE,
                ai = AiConfig("https://dashscope.aliyuncs.com/compatible-mode/v1", "sk-mock", "qwen-flash"),
            )

            // Run 1: new term + new entry -> creates fork, leaves azur_promilia untouched
            val responses1 = listOf(
                200 to chatResponse(JSONObject().put("archetype", "rpg_action").put("update_summary", "新增角色")),
                200 to chatResponse(JSONObject().put("terms", JSONObject().put("新キャラ", "新角色"))),
                200 to chatResponse(
                    JSONObject().put(
                        "entries",
                        JSONArray().put(JSONObject().put("category", "ui").put("src", "図鑑").put("dst", "图鉴")),
                    ),
                ),
                // Run 2: 0 new items -> upToDate, no fork created
                200 to chatResponse(JSONObject().put("archetype", "rpg_action").put("update_summary", "无新增")),
                200 to chatResponse(JSONObject().put("terms", JSONObject())),
                200 to chatResponse(JSONObject().put("entries", JSONArray())),
            )
            val (client, _) = buildMockClient { idx, _ -> responses1[idx] }
            val builder = PackBuilder(client)

            val res1 = builder.updateGamePackWithAi("azur_promilia", settings, mgr)
            assertFalse(res1.cancelled)
            assertTrue(res1.isUpdate)
            assertFalse(res1.upToDate)
            assertTrue(res1.forked)
            assertEquals("azur_promilia", res1.sourcePackId)
            assertEquals("azur_promilia_personal", res1.packId)
            assertEquals("蓝色星原（个人版）", res1.name)
            assertEquals("1.6.3", res1.version)
            assertEquals(1, res1.addedTerms)
            assertEquals(1, res1.addedEntries)
            assertEquals(2, res1.termsCount)
            assertEquals(2, res1.entriesCount)

            assertFalse(File(tempDir, "azur_promilia.json").exists())
            assertTrue(File(tempDir, "azur_promilia_personal.json").isFile)
            val original = mgr.getPack("azur_promilia")!!
            assertEquals(1, original.terms.size)
            assertEquals(1, original.entries.size)
            assertEquals("1.6.2", original.meta.version)

            val forked = mgr.getPack("azur_promilia_personal")!!
            assertEquals(PACK_ORIGIN_PERSONAL, forked.meta.origin)
            assertEquals("azur_promilia", forked.meta.forkedFrom)
            assertEquals("奇波", forked.terms["キボ"])
            assertEquals("新角色", forked.terms["新キャラ"])
            assertEquals(2, forked.entries.size)

            val res2 = builder.updateGamePackWithAi("azur_promilia", settings, mgr)
            assertTrue(res2.upToDate)
            assertFalse(res2.forked)
            assertFalse(File(tempDir, "azur_promilia_personal_2.json").exists())
            assertEquals(2, mgr.getPackIds().size)
        } finally {
            tempDir.deleteRecursively()
        }
    }

    @Test
    fun cancelOfficialPackUpdateProducesStandaloneForkPartial() {
        val tempDir = Files.createTempDirectory("foxo_builder_fork_cancel").toFile()
        try {
            val officialPack = GamePack(
                packId = "azur_promilia",
                meta = GamePackMeta(id = "azur_promilia", name = "蓝色星原", version = "1.6.2"),
                termsMap = mapOf("キボ" to "奇波"),
                entriesList = listOf(GamePackEntry(category = "ui", src = "開始", dst = "开始")),
            )
            val mgr = GamePackManager.fromRawPacks(mapOf("azur_promilia" to officialPack), emptyMap(), userPacksDir = tempDir)
            val cancelToken = CancelToken()
            val (client, _) = buildMockClient { idx, _ ->
                when (idx) {
                    0 -> 200 to chatResponse(JSONObject().put("archetype", "rpg_action").put("update_summary", "新增"))
                    1 -> 200 to chatResponse(JSONObject().put("terms", JSONObject().put("新用語", "新术语")))
                    else -> {
                        fail("Stage 3 should not run after cancel")
                        500 to "{}"
                    }
                }
            }
            val settings = FoxoSettings(
                translationMode = TranslationMode.ONLINE,
                ai = AiConfig("https://api.deepseek.com/v1", "sk-mock", "deepseek-flash"),
            )
            val res = PackBuilder(client).updateGamePackWithAi(
                packId = "azur_promilia",
                settings = settings,
                gamePackManager = mgr,
                cancelToken = cancelToken,
                onProgress = { step, _, _, _, _ ->
                    if (step == 3) cancelToken.cancel()
                },
            )
            assertTrue(res.cancelled)
            val partial = res.partialPack
            assertNotNull(partial)
            assertEquals("azur_promilia_personal", partial!!.packId)
            assertEquals(PACK_ORIGIN_PERSONAL, partial.meta.origin)
            assertEquals("azur_promilia", partial.meta.forkedFrom)
            assertEquals(2, partial.terms.size)
            assertEquals(1, partial.entries.size)

            mgr.savePackData(partial, mergeExisting = true)
            assertFalse(File(tempDir, "azur_promilia.json").exists())
            assertTrue(File(tempDir, "azur_promilia_personal.json").isFile)
        } finally {
            tempDir.deleteRecursively()
        }
    }

    @Test
    fun longOfficialPackIdForkAndSubsequentInPlaceUpdateNotTruncated() {
        val tempDir = Files.createTempDirectory("foxo_builder_long_id").toFile()
        try {
            val officialId = "a".repeat(40)
            val expectedForkId = "${officialId}_personal"
            val officialPack = GamePack(
                packId = officialId,
                meta = GamePackMeta(
                    id = officialId,
                    name = "长名称官方词库",
                    version = "1.0.0",
                    origin = PACK_ORIGIN_OFFICIAL,
                ),
                termsMap = mapOf("基本" to "基础"),
                entriesList = emptyList(),
            )
            val mgr = GamePackManager.fromRawPacks(
                packs = mapOf(officialId to officialPack),
                gameDict = emptyMap(),
                userPacksDir = tempDir,
            )
            val settings = FoxoSettings(
                translationMode = TranslationMode.ONLINE,
                ai = AiConfig("https://api.deepseek.com/v1", "sk-mock", "deepseek-flash"),
            )

            // 1) Fork 40-char official pack -> 49-char _personal
            // 2) Subsequent in-place update on 49-char _personal
            // 3) Cancelled partial update on 49-char _personal
            val responses = listOf(
                200 to chatResponse(JSONObject().put("archetype", "rpg_action").put("update_summary", "fork")),
                200 to chatResponse(JSONObject().put("terms", JSONObject().put("新語1", "新词1"))),
                200 to chatResponse(JSONObject().put("entries", JSONArray())),
                200 to chatResponse(JSONObject().put("archetype", "rpg_action").put("update_summary", "inplace")),
                200 to chatResponse(JSONObject().put("terms", JSONObject().put("新語2", "新词2"))),
                200 to chatResponse(JSONObject().put("entries", JSONArray())),
                200 to chatResponse(JSONObject().put("archetype", "rpg_action").put("update_summary", "partial")),
                200 to chatResponse(JSONObject().put("terms", JSONObject().put("新語3", "新词3"))),
            )
            val (client, _) = buildMockClient { idx, _ -> responses[idx] }
            val builder = PackBuilder(client)

            val forkRes = builder.updateGamePackWithAi(officialId, settings, mgr)
            assertTrue(forkRes.forked)
            assertEquals(expectedForkId, forkRes.packId)
            assertEquals(officialId, forkRes.sourcePackId)
            assertFalse(File(tempDir, "$officialId.json").exists())
            assertTrue(File(tempDir, "$expectedForkId.json").isFile)

            val inPlaceRes = builder.updateGamePackWithAi(expectedForkId, settings, mgr)
            assertFalse(inPlaceRes.forked)
            assertFalse(inPlaceRes.upToDate)
            assertEquals(expectedForkId, inPlaceRes.packId)
            assertEquals(3, inPlaceRes.termsCount)
            assertFalse(File(tempDir, "$officialId.json").exists())
            val updatedFork = mgr.getPack(expectedForkId)!!
            assertEquals(expectedForkId, updatedFork.meta.id)
            assertEquals(PACK_ORIGIN_PERSONAL, updatedFork.meta.origin)
            assertEquals(officialId, updatedFork.meta.forkedFrom)
            assertEquals("新词2", updatedFork.terms["新語2"])

            val cancelToken = CancelToken()
            val partialRes = builder.updateGamePackWithAi(
                packId = expectedForkId,
                settings = settings,
                gamePackManager = mgr,
                cancelToken = cancelToken,
                onProgress = { step, _, _, _, _ -> if (step == 3) cancelToken.cancel() },
            )
            assertTrue(partialRes.cancelled)
            val partial = partialRes.partialPack!!
            assertEquals(expectedForkId, partial.packId)
            assertEquals(expectedForkId, partial.meta.id)
            mgr.savePackData(partial, mergeExisting = true)
            assertFalse(File(tempDir, "$officialId.json").exists())
            assertEquals("新词3", mgr.getPack(expectedForkId)!!.terms["新語3"])
        } finally {
            tempDir.deleteRecursively()
        }
    }
}
