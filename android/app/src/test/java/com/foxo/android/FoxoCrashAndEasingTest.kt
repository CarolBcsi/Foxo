package com.foxo.android

import com.foxo.android.ui.design.OutBackEasing
import org.junit.Assert.assertTrue
import org.junit.Test

class FoxoCrashAndEasingTest {

    @Test
    fun outBackEasingOvershootsAboveOneConfirmingNeedToClampColorAlpha() {
        val easing = OutBackEasing(0.95f)
        val peak = (1..99).maxOf { step ->
            easing.transform(step / 100f)
        }
        assertTrue("Expected OutBackEasing(0.95f) to overshoot > 1f, got $peak", peak > 1.0f)

        // When animating 1f -> 0f, lerp(1f, 0f, f) goes negative if f > 1f.
        val reversedAlpha = (1f - peak).coerceIn(0f, 1f)
        assertTrue(reversedAlpha in 0f..1f)
    }

    @Test
    fun formatCrashReportIncludesDiagnosticsAndStackTrace() {
        val err = IllegalStateException("Synthetic emulator fault")
        val report = FoxoCrashHandler.formatCrashReport(
            threadName = "main",
            throwable = err,
            sdkInt = 32,
            abis = listOf("x86_64", "arm64-v8a"),
            deviceInfo = "LDPlayer SM-G998B (samsung)",
            timestampMs = 1_765_000_000_000L,
        )
        assertTrue(report.contains("SDK: 32"))
        assertTrue(report.contains("ABIs: x86_64, arm64-v8a"))
        assertTrue(report.contains("Device: LDPlayer SM-G998B (samsung)"))
        assertTrue(report.contains("Thread: main"))
        assertTrue(report.contains("IllegalStateException: Synthetic emulator fault"))
        assertTrue(report.contains("FoxoCrashAndEasingTest"))
    }
}
