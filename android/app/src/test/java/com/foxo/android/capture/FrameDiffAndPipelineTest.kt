package com.foxo.android.capture

import com.foxo.android.config.CaptureMode
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.PerformanceTier
import com.foxo.android.ocr.BoxColorStyle
import com.foxo.android.ocr.OcrBox
import com.foxo.android.ocr.TextAlign
import com.foxo.android.pipeline.FloatingState
import com.foxo.android.pipeline.FoxoServiceBridge
import com.foxo.android.pipeline.OverlayRenderItem
import com.foxo.android.pipeline.RuntimeSnapshot
import com.foxo.android.pipeline.TranslationPipeline
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class FrameDiffAndPipelineTest {

    private fun solidFrame(width: Int, height: Int, argb: Int): IntArray {
        return IntArray(width * height) { argb }
    }

    private fun fillRect(
        pixels: IntArray,
        width: Int,
        height: Int,
        x1: Int,
        y1: Int,
        x2: Int,
        y2: Int,
        argb: Int,
    ) {
        val sx = x1.coerceIn(0, width)
        val ex = x2.coerceIn(0, width)
        val sy = y1.coerceIn(0, height)
        val ey = y2.coerceIn(0, height)
        for (y in sy until ey) {
            val rowOff = y * width
            for (x in sx until ex) {
                pixels[rowOff + x] = argb
            }
        }
    }

    @Test
    fun identicalFrameHasZeroDiffAndNoChange() {
        val w = 128
        val h = 128
        val frameA = solidFrame(w, h, 0xFF203040.toInt())
        val frameB = frameA.copyOf()

        val hA = FrameDiffDetector.computeHash(frameA, w, h)
        val hB = FrameDiffDetector.computeHash(frameB, w, h)

        assertEquals(FrameDiffDetector.HASH_SIZE, hA.width)
        assertEquals(FrameDiffDetector.HASH_SIZE, hA.height)
        assertEquals(0.0, FrameDiffDetector.meanAbsoluteDiff(hA, hB), 0.0001)
        assertEquals(0.0, FrameDiffDetector.localMaxBlockDiff(hA, hB), 0.0001)
        assertFalse(FrameDiffDetector.hasFrameChanged(hA, hB))
    }

    @Test
    fun globalChangedFrameExceedsThreshold() {
        val w = 128
        val h = 128
        val dark = solidFrame(w, h, 0xFF101010.toInt())
        val bright = solidFrame(w, h, 0xFFE0E0E0.toInt())

        val hDark = FrameDiffDetector.computeHash(dark, w, h)
        val hBright = FrameDiffDetector.computeHash(bright, w, h)

        val mad = FrameDiffDetector.meanAbsoluteDiff(hDark, hBright)
        assertTrue("Expected large MAD, got $mad", mad > 150.0)
        assertTrue(FrameDiffDetector.hasFrameChanged(hDark, hBright))
    }

    @Test
    fun unoccludedDiffIgnoresChangesInsideOverlayRectAndDetectsOutsideChanges() {
        val w = 128
        val h = 128
        val base = solidFrame(w, h, 0xFF303030.toInt())

        val changedInsideOverlayOnly = base.copyOf()
        fillRect(changedInsideOverlayOnly, w, h, 16, 80, 112, 112, 0xFFFFFFFF.toInt())

        val overlayMasks = listOf(MaskRect(left = 16f, top = 80f, right = 112f, bottom = 112f))
        val exclusionMask = FrameDiffDetector.buildExclusionMask(w, h, overlayMasks)
        assertNotNull(exclusionMask)

        val hBase = FrameDiffDetector.computeHash(base, w, h)
        val hOverlayChange = FrameDiffDetector.computeHash(changedInsideOverlayOnly, w, h)

        // Without mask, the overlay change triggers change detection.
        assertTrue(FrameDiffDetector.hasFrameChanged(hBase, hOverlayChange))

        // With exclusion mask covering the overlay rect, unoccluded diff is zero.
        assertEquals(0.0, FrameDiffDetector.meanAbsoluteDiff(hBase, hOverlayChange, exclusionMask), 0.0001)
        assertEquals(0.0, FrameDiffDetector.localMaxBlockDiff(hBase, hOverlayChange, exclusionMask), 0.0001)
        assertFalse(FrameDiffDetector.hasFrameChanged(hBase, hOverlayChange, excludedMask = exclusionMask))

        // Changing a small unoccluded region outside the overlay rect triggers change detection.
        val changedOutside = changedInsideOverlayOnly.copyOf()
        fillRect(changedOutside, w, h, 16, 16, 48, 48, 0xFFF0F0F0.toInt())
        val hOutside = FrameDiffDetector.computeHash(changedOutside, w, h)
        assertTrue(FrameDiffDetector.localMaxBlockDiff(hBase, hOutside, exclusionMask) > 50.0)
        assertTrue(FrameDiffDetector.hasFrameChanged(hBase, hOutside, excludedMask = exclusionMask))
    }

    @Test
    fun foxoServiceBridgeUpdatesSnapshotAndSettingsCleanly() {
        FoxoServiceBridge.bindService(null)
        FoxoServiceBridge.updateSnapshot { RuntimeSnapshot() }

        assertFalse(FoxoServiceBridge.stateFlow.value.serviceRunning)
        assertEquals(FloatingState.IDLE, FoxoServiceBridge.stateFlow.value.floatingState)
        assertEquals(CaptureMode.FULLSCREEN, FoxoServiceBridge.stateFlow.value.activeMode)
        assertEquals(PerformanceTier.HIGH, FoxoServiceBridge.stateFlow.value.activeTier)

        FoxoServiceBridge.updateSettings(
            FoxoSettings(
                captureMode = CaptureMode.REGION,
                performanceTier = PerformanceTier.STANDARD,
            )
        )
        assertEquals(CaptureMode.REGION, FoxoServiceBridge.stateFlow.value.activeMode)
        assertEquals(PerformanceTier.STANDARD, FoxoServiceBridge.stateFlow.value.activeTier)

        FoxoServiceBridge.requestSwitchCaptureMode(CaptureMode.SINGLE_APP)
        assertEquals(CaptureMode.SINGLE_APP, FoxoServiceBridge.stateFlow.value.activeMode)

        FoxoServiceBridge.updateSnapshot {
            it.copy(
                serviceRunning = true,
                floatingState = FloatingState.AUTO_RUNNING,
                lastTtftMs = 210,
                lastTotalMs = 430,
                lastItemCount = 5,
            )
        }
        val snap = FoxoServiceBridge.stateFlow.value
        assertTrue(snap.serviceRunning)
        assertEquals(FloatingState.AUTO_RUNNING, snap.floatingState)
        assertEquals(210, snap.lastTtftMs)
        assertEquals(430, snap.lastTotalMs)
        assertEquals(5, snap.lastItemCount)

        // Reset shared singleton state after test.
        FoxoServiceBridge.updateSnapshot { RuntimeSnapshot() }
    }

    @Test
    fun regionAboveOffsetPlacesItemsCleanlyAboveRegionWithoutOverlap() {
        val style = BoxColorStyle(bgRgb = 0xFF1C2230.toInt(), fgHex = "#F8FAFC", borderRgb = 0xFFFFFFFF.toInt(), luminance = 34.0)
        val items = listOf(
            OverlayRenderItem(
                x1 = 120f,
                y1 = 740f,
                x2 = 820f,
                y2 = 790f,
                translatedText = "第一行对话",
                lineHeight = 50f,
                lineCount = 1,
                align = TextAlign.LEFT,
                anchorCx = 470f,
                style = style,
            ),
            OverlayRenderItem(
                x1 = 120f,
                y1 = 805f,
                x2 = 780f,
                y2 = 855f,
                translatedText = "第二行对话",
                lineHeight = 50f,
                lineCount = 1,
                align = TextAlign.LEFT,
                anchorCx = 450f,
                style = style,
            ),
        )

        val shifted = TranslationPipeline.offsetItemsAboveRegion(
            items = items,
            regionTopPx = 720f,
            regionBottomPx = 940f,
            screenHeightPx = 1000f,
            gapPx = 12f,
            marginPx = 8f,
        )

        assertEquals(2, shifted.size)
        // Bottom-most item sits at regionTopPx - gapPx = 708f
        assertEquals(708f, shifted[1].y2, 0.01f)
        assertEquals(658f, shifted[1].y1, 0.01f)
        // Relative vertical spacing (15f gap) preserved
        assertEquals(643f, shifted[0].y2, 0.01f)
        assertEquals(593f, shifted[0].y1, 0.01f)
        assertTrue(shifted.all { it.y2 <= 708.01f })
    }

    @Test
    fun regionAboveOffsetFallsBackBelowWhenRegionAtTopEdge() {
        val style = BoxColorStyle(bgRgb = 0xFF1C2230.toInt(), fgHex = "#F8FAFC", borderRgb = 0xFFFFFFFF.toInt(), luminance = 34.0)
        val items = listOf(
            OverlayRenderItem(
                x1 = 100f,
                y1 = 30f,
                x2 = 600f,
                y2 = 130f,
                translatedText = "顶部字幕",
                lineHeight = 50f,
                lineCount = 2,
                align = TextAlign.CENTER,
                anchorCx = 350f,
                style = style,
            )
        )

        val shifted = TranslationPipeline.offsetItemsAboveRegion(
            items = items,
            regionTopPx = 20f,
            regionBottomPx = 200f,
            screenHeightPx = 1000f,
            gapPx = 12f,
            marginPx = 8f,
        )

        assertEquals(1, shifted.size)
        assertEquals(212f, shifted[0].y1, 0.01f)
        assertEquals(312f, shifted[0].y2, 0.01f)
    }

    @Test
    fun antiSelfCaptureHideRulesMatchAndroidVersionAndModes() {
        // Android 14+ Single App with genuine single-app projection -> zero-flicker, no hide
        assertFalse(TranslationPipeline.needsAntiSelfCaptureHide(CaptureMode.SINGLE_APP, false, sdkInt = 34, projectionIsSingleApp = true))
        // Android 14+ switched to Single App while projection is still full display -> MUST keep hide
        assertTrue(TranslationPipeline.needsAntiSelfCaptureHide(CaptureMode.SINGLE_APP, false, sdkInt = 34, projectionIsSingleApp = false))
        // Android 13 Single App -> fallback needs hide
        assertTrue(TranslationPipeline.needsAntiSelfCaptureHide(CaptureMode.SINGLE_APP, false, sdkInt = 33))
        // Region with overlay above -> zero-flicker, no hide
        assertFalse(TranslationPipeline.needsAntiSelfCaptureHide(CaptureMode.REGION, true, sdkInt = 30))
        // Region in-place -> needs hide
        assertTrue(TranslationPipeline.needsAntiSelfCaptureHide(CaptureMode.REGION, false, sdkInt = 34))
        // Fullscreen -> needs hide
        assertTrue(TranslationPipeline.needsAntiSelfCaptureHide(CaptureMode.FULLSCREEN, false, sdkInt = 35))
    }

    @Test
    fun anchorBoxesStabilizesJitterWhenNormalizedTextAndDigitsMatch() {
        val prev = listOf(
            OcrBox(x1 = 100f, y1 = 200f, x2 = 300f, y2 = 240f, text = "HP 120", align = TextAlign.LEFT, anchorCx = 200f)
        )
        val jitteredSame = listOf(
            OcrBox(x1 = 103f, y1 = 202f, x2 = 302f, y2 = 241f, text = "HP 120", align = TextAlign.CENTER, anchorCx = 202.5f)
        )
        val anchored = TranslationPipeline.anchorBoxesToPrevious(jitteredSame, prev)
        assertEquals(100f, anchored[0].x1, 0.01f)
        assertEquals(200f, anchored[0].y1, 0.01f)
        assertEquals(TextAlign.LEFT, anchored[0].align)

        // When digits change, use fresh box geometry.
        val changedDigits = listOf(
            OcrBox(x1 = 104f, y1 = 202f, x2 = 304f, y2 = 242f, text = "HP 95", align = TextAlign.CENTER, anchorCx = 204f)
        )
        val notAnchored = TranslationPipeline.anchorBoxesToPrevious(changedDigits, prev)
        assertEquals(104f, notAnchored[0].x1, 0.01f)
        assertEquals(202f, notAnchored[0].y1, 0.01f)
    }
}
