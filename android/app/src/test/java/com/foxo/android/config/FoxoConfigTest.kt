package com.foxo.android.config

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FoxoConfigTest {

    @Test
    fun defaultPerformanceTierIsHighAndMatchesPcIntervals() {
        val defaults = FoxoSettings()
        assertEquals(PerformanceTier.HIGH, defaults.performanceTier)
        assertEquals(150L, defaults.performanceTier.fullscreenIntervalMs)
        assertEquals(100L, defaults.performanceTier.regionIntervalMs)
        assertEquals(500L, defaults.performanceTier.stableIntervalMs)
        assertEquals(1280, defaults.performanceTier.ocrMaxWidthFull)
        assertEquals(896, defaults.performanceTier.ocrMaxWidthRegion)
    }

    @Test
    fun allElevenAiPresetsMatchPcConfig() {
        assertEquals(11, FOXO_AI_PRESETS.size)
        val first = FOXO_AI_PRESETS.first()
        assertEquals("百炼 Qwen-Flash", first.name)
        assertEquals("qwen-flash", first.model)
        assertTrue(FOXO_AI_PRESETS.any { it.name == "DeepSeek Flash" && it.model == "deepseek-flash" })
        assertTrue(FOXO_AI_PRESETS.any { it.name == "OpenDesign Go" && it.model == "deepseek-v4.1-flash-eco" })
    }

    @Test
    fun settingsJsonRoundTripPreservesAndClampsFields() {
        val original = FoxoSettings(
            language = "en",
            onboardingCompleted = true,
            captureMode = CaptureMode.SINGLE_APP,
            translationMode = TranslationMode.LOCAL,
            performanceTier = PerformanceTier.LOW,
            motionLevel = MotionLevel.BALANCED,
            ai = AiConfig(
                baseUrl = "https://api.deepseek.com/v1",
                apiKey = "test-key",
                model = "deepseek-flash",
                disableThinking = true,
                useGlossary = false,
                turboConcurrency = true,
                maxConcurrency = 99,
                turboChunkSize = 0,
            ),
            activeGamePack = "azur_promilia",
            packFuzzyThreshold = 88,
            opacityPercent = 95,
            regionOverlayAbove = true,
            longPressMs = 1500L,
            autoCheckUpdate = false,
        )

        val serialized = original.toJsonString()
        val decoded = FoxoSettings.fromJsonString(serialized)

        assertEquals("en", decoded.language)
        assertTrue(decoded.onboardingCompleted)
        assertEquals(CaptureMode.SINGLE_APP, decoded.captureMode)
        assertEquals(TranslationMode.LOCAL, decoded.translationMode)
        assertEquals(PerformanceTier.LOW, decoded.performanceTier)
        assertEquals(MotionLevel.BALANCED, decoded.motionLevel)
        assertEquals(32, decoded.ai.maxConcurrency)
        assertEquals(1, decoded.ai.turboChunkSize)
        assertEquals(80, decoded.opacityPercent)
        assertTrue(decoded.regionOverlayAbove)
        assertEquals(1500L, decoded.longPressMs)
        assertFalse(decoded.autoCheckUpdate)
    }
}
