package com.foxo.android.pack

import com.foxo.android.updater.FoxoUpdater
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files

class PackStoreTest {

    @Test
    fun normalizeAndBuildCandidateUrlsHandlesVariantsAndPreferredOrder() {
        assertEquals("github" to "miaoyu2233/Foxo-Packs", PackStore.normalizePackRepoSource(""))
        assertEquals("github" to "owner/repo", PackStore.normalizePackRepoSource("https://github.com/owner/repo.git"))
        assertEquals(
            "url" to "https://cdn.example.com/foxo/manifest.json",
            PackStore.normalizePackRepoSource("https://cdn.example.com/foxo/manifest.json"),
        )
        assertEquals("" to "", PackStore.normalizePackRepoSource("bad_single_word"))

        val urls = PackStore.buildCandidateUrls(
            source = "",
            relPath = "packs/azur_promilia.json",
            preferredSourceKey = "jsdelivr",
            mirrors = listOf("https://gh-proxy.com/"),
        )
        assertEquals("jsdelivr", urls[0].second)
        assertTrue(urls.any { it.second == "raw" && it.first.startsWith("https://raw.githubusercontent.com/") })
        assertTrue(urls.any { it.second == "mirror:https://gh-proxy.com/" })
    }

    @Test
    fun parseManifestJsonExtractsPackAndReferenceMetadata() {
        val raw = """
            {
              "schema_version": 1,
              "repo": "miaoyu2233/Foxo-Packs",
              "generated_at": "2026-12-17T10:00:00Z",
              "packs": [
                {
                  "id": "azur_promilia",
                  "name": "蓝色星原",
                  "src_lang": "ja",
                  "dest_lang": "zh-CN",
                  "version": "1.7.0",
                  "terms_count": 528,
                  "entries_count": 1777,
                  "path": "packs/azur_promilia.json",
                  "size_bytes": 453075,
                  "sha256": "${"a".repeat(64)}",
                  "reference": {
                    "path": "references/azur_promilia.json",
                    "items_count": 1758,
                    "size_bytes": 794185,
                    "sha256": "${"b".repeat(64)}"
                  }
                }
              ]
            }
        """.trimIndent()
        val (repo, genAt, packs) = PackStore.parseManifestJson(raw)
        assertEquals("miaoyu2233/Foxo-Packs", repo)
        assertEquals("2026-12-17T10:00:00Z", genAt)
        assertEquals(1, packs.size)
        val p = packs.first()
        assertEquals("azur_promilia", p.id)
        assertEquals("1.7.0", p.version)
        assertNotNull(p.reference)
        assertEquals(1758, p.reference?.itemsCount)
    }

    @Test
    fun threeWayMergePreservesUserCustomizationsAndDisabledEntries() {
        val base = GamePack(
            packId = "demo",
            meta = GamePackMeta(id = "demo", name = "Demo", version = "1.0.0"),
            termsMap = mapOf(
                "T1" to "旧T1",
                "T2" to "原T2",
                "T3" to "用户删除",
                "T4" to "官方删除",
            ),
            entriesList = listOf(
                GamePackEntry(category = "skill", title = "A", src = "S1", dst = "旧S1"),
                GamePackEntry(category = "skill", title = "B", src = "S2", dst = "原S2"),
                GamePackEntry(category = "skill", title = "C", src = "S3", dst = "旧S3"),
            ),
        )
        val local = GamePack(
            packId = "demo",
            meta = GamePackMeta(id = "demo", name = "Demo", version = "1.0.0"),
            termsMap = mapOf(
                "T1" to "旧T1",
                "T2" to "玩家T2",
                "T4" to "官方删除",
                "T_USER" to "玩家自加",
            ),
            entriesList = listOf(
                GamePackEntry(category = "skill", title = "A", src = "S1", dst = "旧S1"),
                GamePackEntry(category = "skill", title = "B", src = "S2", dst = "玩家改S2"),
                GamePackEntry(category = "skill", title = "C", src = "S3", dst = "旧S3", enabled = false),
                GamePackEntry(category = "ui", title = "U", src = "S_USER", dst = "玩家条目", enabled = false),
            ),
        )
        val remote = GamePack(
            packId = "demo",
            meta = GamePackMeta(id = "demo", name = "Demo", version = "1.1.0"),
            termsMap = mapOf(
                "T1" to "新T1",
                "T2" to "官方新T2",
                "T3" to "用户删除",
                "T_NEW" to "官方新词",
            ),
            entriesList = listOf(
                GamePackEntry(category = "skill", title = "A", src = "S1", dst = "官方新S1"),
                GamePackEntry(category = "skill", title = "B", src = "S2", dst = "官方新S2"),
                GamePackEntry(category = "skill", title = "C", src = "S3", dst = "官方修正S3"),
                GamePackEntry(category = "skill", title = "N", src = "S_NEW", dst = "官方新增S"),
            ),
        )

        val (merged, stats) = PackStore.threeWayMergePack(local, base, remote)
        assertEquals("1.1.0", merged.meta.version)
        assertEquals("新T1", merged.terms["T1"])
        assertEquals("玩家T2", merged.terms["T2"])
        assertFalse(merged.terms.containsKey("T3"))
        assertFalse(merged.terms.containsKey("T4"))
        assertEquals("官方新词", merged.terms["T_NEW"])
        assertEquals("玩家自加", merged.terms["T_USER"])
        assertEquals(1, stats.addedTerms)
        assertEquals(1, stats.updatedTerms)
        assertEquals(1, stats.removedTerms)

        val bySrc = merged.entries.associateBy { it.src }
        assertEquals("官方新S1", bySrc["S1"]?.dst)
        assertEquals("玩家改S2", bySrc["S2"]?.dst)
        assertEquals("官方修正S3", bySrc["S3"]?.dst)
        assertEquals(false, bySrc["S3"]?.enabled)
        assertEquals("官方新增S", bySrc["S_NEW"]?.dst)
        assertEquals("玩家条目", bySrc["S_USER"]?.dst)
        assertEquals(false, bySrc["S_USER"]?.enabled)
    }

    @Test
    fun builtinAzurPromiliaAllowsAiUpdateAndDisablesDelete() {
        val pack = GamePack(
            packId = "azur_promilia",
            meta = GamePackMeta(id = "azur_promilia", name = "蓝色星原", version = "1.6.2"),
            termsMap = mapOf("A" to "B"),
            entriesList = emptyList(),
        )
        val mgr = GamePackManager.fromRawPacks(mapOf("azur_promilia" to pack))
        val summary = mgr.listPackSummaries().first()
        assertTrue(summary.canAiUpdate)
        assertFalse(summary.canDelete)
        assertTrue(summary.isOfficial)

        assertTrue(FoxoUpdater.isNewerVersion("1.7.0", "1.6.2"))
        assertEquals(
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            PackStore.sha256Hex("abc".toByteArray(Charsets.UTF_8)),
        )
    }

    @Test
    fun installFromOfficialRepoStampsOfficialOriginWithoutBreakingSha256() {
        val tempDir = Files.createTempDirectory("foxo_store_origin").toFile()
        try {
            val packsDir = File(tempDir, "packs")
            val storeDir = File(tempDir, "store")
            val payload = """
                {
                  "meta": {"id": "star_rail", "name": "崩坏：星穹铁道", "version": "1.0.0"},
                  "terms": {"開拓者": "开拓者"},
                  "entries": []
                }
            """.trimIndent().toByteArray(Charsets.UTF_8)
            val sha = PackStore.sha256Hex(payload)
            val client = OkHttpClient.Builder()
                .addInterceptor(Interceptor { chain ->
                    Response.Builder()
                        .request(chain.request())
                        .protocol(Protocol.HTTP_1_1)
                        .code(200)
                        .message("OK")
                        .body(payload.toResponseBody("application/json; charset=utf-8".toMediaType()))
                        .build()
                })
                .build()
            val mgr = GamePackManager.fromRawPacks(emptyMap(), emptyMap(), userPacksDir = packsDir)
            val store = PackStore(storeDir = storeDir, client = client)
            val item = RemotePackItem(
                id = "star_rail",
                name = "崩坏：星穹铁道",
                version = "1.0.0",
                path = "packs/star_rail.json",
                sha256 = sha,
            )
            store.installOrUpdatePack(item, mgr, source = "", mirrors = emptyList())
            val installed = mgr.getPack("star_rail")
            assertNotNull(installed)
            assertEquals(PACK_ORIGIN_OFFICIAL, installed!!.meta.origin)
            val summary = mgr.listPackSummaries().first { it.id == "star_rail" }
            assertTrue(summary.isOfficial)
            assertTrue(summary.canAiUpdate)
            assertTrue(summary.canDelete)
        } finally {
            tempDir.deleteRecursively()
        }
    }

    @Test
    fun validateRelPathFailsClosedAndDownloadEnforcesSizeLimit() {
        val badPaths = listOf(
            "https://evil.com/a b.json",
            "packs/a?x=1.json",
            "packs/a#frag.json",
            "packs/%2e%2e/secret.json",
            "packs/sub folder/a.json",
        )
        for (bad in badPaths) {
            var threw = false
            try {
                PackStore.validateRelPath(bad)
            } catch (_: IllegalArgumentException) {
                threw = true
            }
            assertTrue("Expected rejection for $bad", threw)
        }

        val oversized = ByteArray(PackStore.MAX_MANIFEST_BYTES.toInt() + 1024) { 'a'.code.toByte() }
        val client = OkHttpClient.Builder()
            .addInterceptor(Interceptor { chain ->
                Response.Builder()
                    .request(chain.request())
                    .protocol(Protocol.HTTP_1_1)
                    .code(200)
                    .message("OK")
                    .body(oversized.toResponseBody("application/json".toMediaType()))
                    .build()
            })
            .build()
        val store = PackStore(storeDir = null, client = client)
        val res = store.fetchCatalog(source = "", mirrors = emptyList())
        assertFalse(res.success)
        assertTrue(res.error.contains("size limit", ignoreCase = true))
    }
}
