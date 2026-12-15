package com.foxo.android.ui.design

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.ContentTransform
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.Easing
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.TweenSpec
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.foundation.layout.Box
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import com.foxo.android.config.MotionLevel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private val OutCubicEasing: Easing = CubicBezierEasing(0.33f, 1f, 0.68f, 1f)
private val OutQuartEasing: Easing = CubicBezierEasing(0.25f, 1f, 0.5f, 1f)
private val OutQuintEasing: Easing = CubicBezierEasing(0.22f, 1f, 0.36f, 1f)
private val InCubicEasing: Easing = CubicBezierEasing(0.32f, 0f, 0.67f, 0f)

class OutBackEasing(private val overshoot: Float) : Easing {
    override fun transform(fraction: Float): Float {
        val t = fraction - 1f
        return t * t * ((overshoot + 1f) * t + overshoot) + 1f
    }
}

fun foxoEaseOut(level: MotionLevel): Easing = when (level) {
    MotionLevel.PERFORMANCE -> OutCubicEasing
    MotionLevel.BALANCED -> OutQuartEasing
    MotionLevel.COMFORT -> OutQuintEasing
}

fun foxoReturnEase(level: MotionLevel, profile: FoxoMotionProfile): Easing {
    return if (profile.usesSpring) {
        OutBackEasing(profile.springOvershoot)
    } else {
        foxoEaseOut(level)
    }
}

fun foxoSpringEase(level: MotionLevel, profile: FoxoMotionProfile, overshoot: Float? = null): Easing {
    val ov = overshoot ?: profile.springOvershoot
    return if (profile.usesSpring || ov > 0f) {
        OutBackEasing(ov.coerceAtLeast(0f))
    } else {
        OutQuartEasing
    }
}

fun <T> foxoEaseOutSpec(
    durationMs: Int,
    level: MotionLevel,
    delayMillis: Int = 0,
): TweenSpec<T> = tween(durationMillis = durationMs, delayMillis = delayMillis, easing = foxoEaseOut(level))

fun <T> foxoReturnSpec(
    durationMs: Int,
    level: MotionLevel,
    profile: FoxoMotionProfile,
): TweenSpec<T> = tween(durationMillis = durationMs, easing = foxoReturnEase(level, profile))

fun <T> foxoPressSpec(profile: FoxoMotionProfile): TweenSpec<T> =
    tween(durationMillis = profile.pressMs, easing = OutCubicEasing)

fun <T> foxoCloseSpec(durationMs: Int = 150): TweenSpec<T> =
    tween(durationMillis = durationMs, easing = InCubicEasing)

@Composable
fun Modifier.foxoPressScale(
    pressed: Boolean,
    compact: Boolean = false,
): Modifier {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val targetScale = if (pressed) {
        if (compact) profile.compactPressedScale else profile.pressedScale
    } else {
        1.0f
    }
    val scale by animateFloatAsState(
        targetValue = targetScale,
        animationSpec = if (pressed) {
            foxoPressSpec(profile)
        } else {
            foxoReturnSpec(profile.returnMs, level, profile)
        },
        label = "foxoPressScale",
    )
    return this.graphicsLayer {
        scaleX = scale
        scaleY = scale
    }
}

@Composable
fun <S> FoxoPageTransition(
    targetState: S,
    directionOf: (initial: S, target: S) -> Int,
    modifier: Modifier = Modifier,
    content: @Composable (S) -> Unit,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val slidePx = with(LocalDensity.current) { 24.dp.roundToPx() }
    val ease = foxoEaseOut(level)
    val dur = profile.tabMs

    AnimatedContent(
        targetState = targetState,
        modifier = modifier,
        transitionSpec = {
            val dir = directionOf(initialState, targetState).let { if (it >= 0) 1 else -1 }
            val enterSlide = slideInHorizontally(
                animationSpec = tween(dur, easing = ease),
                initialOffsetX = { dir * slidePx },
            )
            val enterFade = fadeIn(animationSpec = tween(dur, easing = ease))
            val enterScale = if (level == MotionLevel.COMFORT) {
                scaleIn(initialScale = 0.988f, animationSpec = tween(dur, easing = ease))
            } else {
                fadeIn(animationSpec = tween(1))
            }
            val exitSlide = slideOutHorizontally(
                animationSpec = tween(dur, easing = ease),
                targetOffsetX = { -dir * slidePx },
            )
            val exitFade = fadeOut(animationSpec = tween((dur * 0.85f).toInt().coerceAtLeast(60), easing = FastOutSlowInEasing))
            ContentTransform(
                targetContentEnter = enterSlide + enterFade + enterScale,
                initialContentExit = exitSlide + exitFade,
            )
        },
        label = "foxoPageTransition",
    ) { state ->
        content(state)
    }
}

@Composable
fun FoxoCascadeItem(
    index: Int,
    modifier: Modifier = Modifier,
    triggerKey: Any? = Unit,
    onlyOnce: Boolean = false,
    content: @Composable () -> Unit,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val risePx = with(LocalDensity.current) { 12.dp.toPx() }
    var hasPlayed by remember(triggerKey) { mutableStateOf(false) }
    val alphaAnim = remember(triggerKey) { Animatable(if (onlyOnce && hasPlayed) 1f else 0f) }
    val offsetYAnim = remember(triggerKey) { Animatable(if (onlyOnce && hasPlayed) 0f else risePx) }

    LaunchedEffect(triggerKey, index, level) {
        if (onlyOnce && hasPlayed) {
            alphaAnim.snapTo(1f)
            offsetYAnim.snapTo(0f)
            return@LaunchedEffect
        }
        alphaAnim.snapTo(0f)
        offsetYAnim.snapTo(risePx)
        val delayMs = (index.coerceIn(0, 12) * profile.cascadeStaggerMs).toLong()
        if (delayMs > 0L) delay(delayMs)
        val ease = foxoEaseOut(level)
        val dur = profile.cascadeItemMs
        launch {
            alphaAnim.animateTo(1f, tween(durationMillis = dur, easing = ease))
        }
        launch {
            offsetYAnim.animateTo(0f, tween(durationMillis = dur, easing = ease))
        }
        hasPlayed = true
    }

    Box(
        modifier = modifier.graphicsLayer {
            alpha = alphaAnim.value
            translationY = offsetYAnim.value
        },
    ) {
        content()
    }
}
