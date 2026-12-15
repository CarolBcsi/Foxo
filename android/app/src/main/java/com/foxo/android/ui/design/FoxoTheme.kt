package com.foxo.android.ui.design

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.LocalTextStyle
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import com.foxo.android.config.MotionLevel

object FoxoColors {
    val BgTop = Color(0xFFFFF8F2)
    val BgMid = Color(0xFFFFF8F2)
    val BgBot = Color(0xFFFFF8F2)
    val BgWindow = Color(0xFFFFF8F2)

    val CardBg = Color(0xFFFFF0E2)
    val SurfaceElevated = Color(0xFFFFFDF9)
    val SurfaceSoft = Color(0xFFFFE7D1)
    val SurfaceMuted = Color(0xFFFCE2C9)
    val TrackOff = Color(0xFFF6D5B8)
    val ThumbPorcelain = Color(0xFFFFFFFE)

    val BorderLight = Color(0xFFF7DEC8)
    val BorderCtrl = Color(0xFFF0CFAF)
    val BorderHover = Color(0xFFFFC980)
    val BorderNeutralHover = Color(0xFFE6BA90)

    val Accent = Color(0xFFFF9500)
    val AccentLight = Color(0xFFFFA933)
    val AccentHover = Color(0xFFF28B00)
    val AccentPressed = Color(0xFFD97A00)
    val AccentDark = Color(0xFFC46A00)
    val AccentDeep = Color(0xFF995200)
    val AccentSoft = Color(0xFFFFC980)
    val AccentBg = Color(0xFFFFEAD4)
    val AccentBgSoft = Color(0xFFFFF3E6)
    val AccentBgPressed = Color(0xFFFFE0C2)
    val AccentBadgeBorder = Color(0xFFF5CCA0)

    val TextPrimary = Color(0xFF1D1D1F)
    val TextSecondary = Color(0xFF57534E)
    val TextMuted = Color(0xFF857467)
    val TextSubtle = Color(0xFFA39284)

    val Danger = Color(0xFFFF3B30)
    val DangerLight = Color(0xFFFF5A52)
    val DangerBg = Color(0xFFFDECEB)
    val DangerBorder = Color(0xFFF5B8B4)

    val Success = Color(0xFF34C759)
    val SuccessBg = Color(0xFFECF7EE)
    val SuccessBorder = Color(0xFFB7E4C1)

    val Warning = Color(0xFFFF9500)
}

@Immutable
data class FoxoMotionProfile(
    val hoverScale: Float,
    val pressedScale: Float,
    val hoverLiftDp: Float,
    val pressOffsetDp: Float,
    val compactHoverScale: Float,
    val compactPressedScale: Float,
    val hoverMs: Int,
    val pressMs: Int,
    val returnMs: Int,
    val tabMs: Int,
    val selectionMs: Int,
    val cascadeStaggerMs: Int,
    val cascadeItemMs: Int,
    val usesSpring: Boolean,
    val springOvershoot: Float,
    val enableSheen: Boolean,
)

val FOXO_MOTION_PROFILES: Map<MotionLevel, FoxoMotionProfile> = mapOf(
    MotionLevel.PERFORMANCE to FoxoMotionProfile(
        hoverScale = 1.0f,
        pressedScale = 0.990f,
        hoverLiftDp = -0.5f,
        pressOffsetDp = 0.6f,
        compactHoverScale = 1.03f,
        compactPressedScale = 0.92f,
        hoverMs = 110,
        pressMs = 65,
        returnMs = 130,
        tabMs = 180,
        selectionMs = 160,
        cascadeStaggerMs = 10,
        cascadeItemMs = 130,
        usesSpring = false,
        springOvershoot = 0.0f,
        enableSheen = false,
    ),
    MotionLevel.BALANCED to FoxoMotionProfile(
        hoverScale = 1.0f,
        pressedScale = 0.986f,
        hoverLiftDp = -1.0f,
        pressOffsetDp = 0.9f,
        compactHoverScale = 1.055f,
        compactPressedScale = 0.88f,
        hoverMs = 160,
        pressMs = 85,
        returnMs = 200,
        tabMs = 250,
        selectionMs = 220,
        cascadeStaggerMs = 18,
        cascadeItemMs = 190,
        usesSpring = false,
        springOvershoot = 0.45f,
        enableSheen = true,
    ),
    MotionLevel.COMFORT to FoxoMotionProfile(
        hoverScale = 1.0f,
        pressedScale = 0.982f,
        hoverLiftDp = -1.5f,
        pressOffsetDp = 1.1f,
        compactHoverScale = 1.07f,
        compactPressedScale = 0.85f,
        hoverMs = 200,
        pressMs = 95,
        returnMs = 260,
        tabMs = 300,
        selectionMs = 280,
        cascadeStaggerMs = 24,
        cascadeItemMs = 230,
        usesSpring = true,
        springOvershoot = 0.95f,
        enableSheen = true,
    ),
)

val LocalFoxoMotionLevel = staticCompositionLocalOf { MotionLevel.COMFORT }
val LocalFoxoMotionProfile = staticCompositionLocalOf {
    FOXO_MOTION_PROFILES.getValue(MotionLevel.COMFORT)
}

@Composable
fun FoxoTheme(
    motionLevel: MotionLevel = MotionLevel.COMFORT,
    content: @Composable () -> Unit,
) {
    val profile = FOXO_MOTION_PROFILES[motionLevel] ?: FOXO_MOTION_PROFILES.getValue(MotionLevel.COMFORT)
    val baseTextStyle = TextStyle(
        color = FoxoColors.TextPrimary,
        fontSize = 14.sp,
        fontWeight = FontWeight.Medium,
    )
    CompositionLocalProvider(
        LocalFoxoMotionLevel provides motionLevel,
        LocalFoxoMotionProfile provides profile,
        LocalContentColor provides FoxoColors.TextPrimary,
        LocalTextStyle provides baseTextStyle,
    ) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(FoxoColors.BgWindow),
        ) {
            content()
        }
    }
}
