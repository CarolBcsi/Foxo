package com.foxo.android.cache

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TranslateCacheStoreTest {

    @Test
    fun partitionByGamePackAndTierIsolationWork() {
        val backend = InMemoryTranslateCacheBackend()
        val store = TranslateCacheStore(backend, maxEntriesPerPack = 100, l1MaxSize = 64)

        store.put("攻撃力", "攻击力(MT)", "ja", "zh-CN", tier = "mt", gamePack = "azur_promilia")
        store.put("攻撃力", "攻击力(Other)", "ja", "zh-CN", tier = "ai", gamePack = "other_game")

        // Isolated by gamePack
        assertEquals("攻击力(Other)", store.get("攻撃力", "ja", "zh-CN", preferTier = "ai", gamePack = "other_game"))
        // AI mode rejects MT-tier cache in same pack
        assertNull(store.get("攻撃力", "ja", "zh-CN", preferTier = "ai", gamePack = "azur_promilia"))
        // MT / empty preferTier still reads it
        assertEquals("攻击力(MT)", store.get("攻撃力", "ja", "zh-CN", preferTier = "mt", gamePack = "azur_promilia"))

        // Upgrade to AI
        store.put("攻撃力", "攻击力(AI)", "ja", "zh-CN", tier = "ai", gamePack = "azur_promilia")
        assertEquals("攻击力(AI)", store.get("攻撃力", "ja", "zh-CN", preferTier = "ai", gamePack = "azur_promilia"))
    }

    @Test
    fun batchQueryPendingTouchesAndLruEvictionSyncL1() {
        val backend = InMemoryTranslateCacheBackend()
        val store = TranslateCacheStore(backend, maxEntriesPerPack = 5, l1MaxSize = 4)

        val src = listOf("項目1", "項目2", "項目3", "項目4", "項目5", "項目6")
        val dst = listOf("项目1", "项目2", "项目3", "项目4", "项目5", "项目6")
        store.putBatch(src, dst, "ja", "zh-CN", tier = "ai", gamePack = "demo")

        // Max entries 5, wrote 6 -> triggered eviction (evicts oldest 20% = 1 entry)
        val st = store.stats("demo")
        assertTrue(st.entries <= 5)
        assertTrue(store.l1SizeForTest() <= 4)

        val (hits, missed) = store.getBatch(
            listOf("項目6", "未収録テキスト"),
            srcLang = "ja",
            destLang = "zh-CN",
            preferTier = "ai",
            gamePack = "demo",
        )
        assertEquals("项目6", hits[0])
        assertNull(hits[1])
        assertEquals(listOf(1), missed)

        store.clear("demo")
        assertEquals(0, store.stats("demo").entries)
    }

    @Test
    fun formatSizeMatchesExpectedUnits() {
        assertEquals("0 B", formatSizeBytes(0L))
        assertEquals("512 B", formatSizeBytes(512L))
        assertEquals("1.5 KB", formatSizeBytes(1536L))
        assertEquals("2.00 MB", formatSizeBytes(2L * 1024L * 1024L))
    }

    @Test
    fun monotonicTimestampsAndOversizedBatchEvictionCap() {
        val backend = InMemoryTranslateCacheBackend()
        val store = TranslateCacheStore(backend, maxEntriesPerPack = 5, l1MaxSize = 16)

        // Single oversized batch (> 20% over limit) must still evict down to <= maxEntriesPerPack.
        val src = (1..12).map { "項目$it" }
        val dst = (1..12).map { "项目$it" }
        store.putBatch(src, dst, "ja", "zh-CN", tier = "ai", gamePack = "cap_test")
        assertTrue("Expected <= 5 entries, got ${store.stats("cap_test").entries}", store.stats("cap_test").entries <= 5)
        // Most recent entries survive because each row gets a strictly increasing timestamp.
        assertEquals("项目12", store.get("項目12", "ja", "zh-CN", preferTier = "ai", gamePack = "cap_test"))
        assertNull(store.get("項目1", "ja", "zh-CN", preferTier = "ai", gamePack = "cap_test"))
    }
}
