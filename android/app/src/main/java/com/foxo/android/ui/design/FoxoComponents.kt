package com.foxo.android.ui.design

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.foxo.android.config.AiPreset
import com.foxo.android.config.CaptureMode
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.net.URI
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.round
import kotlin.math.sin

// ---------------------------------------------------------------------------
// Top Tab Bar (PC RinoTopTabBar)
// ---------------------------------------------------------------------------

@Composable
fun FoxoTopTabBar(
    tabs: List<Pair<String, String>>,
    selectedKey: String,
    onSelect: (String) -> Unit,
    modifier: Modifier = Modifier,
    trailingContent: (@Composable RowScope.() -> Unit)? = null,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current

    Row(
        modifier = modifier
            .fillMaxWidth()
            .height(52.dp)
            .background(FoxoColors.BgWindow)
            .padding(horizontal = 16.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        FoxoLogoVector(
            modifier = Modifier.size(28.dp),
            strokeColor = FoxoColors.Accent,
        )
        Spacer(modifier = Modifier.width(12.dp))

        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            tabs.forEach { (key, label) ->
                val isSelected = key == selectedKey
                val interaction = remember { MutableInteractionSource() }
                val pressed by interaction.collectIsPressedAsState()
                val selectP by animateFloatAsState(
                    targetValue = if (isSelected) 1f else 0f,
                    animationSpec = foxoEaseOutSpec(profile.selectionMs, level),
                    label = "topTabSelect",
                )
                val sp = selectP.coerceIn(0f, 1f)
                val fgColor = lerp(FoxoColors.TextMuted, FoxoColors.TextPrimary, sp)

                Box(
                    modifier = Modifier
                        .height(44.dp)
                        .widthIn(min = 66.dp)
                        .foxoPressScale(pressed = pressed, compact = false)
                        .clip(RoundedCornerShape(9.dp))
                        .background(
                            if (pressed && !isSelected) FoxoColors.SurfaceSoft else Color.Transparent
                        )
                        .clickable(
                            interactionSource = interaction,
                            indication = null,
                        ) {
                            if (!isSelected) onSelect(key)
                        }
                        .padding(horizontal = 12.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    Text(
                        text = label,
                        color = fgColor,
                        fontSize = 15.sp,
                        fontWeight = if (selectP > 0.45f) FontWeight.Bold else FontWeight.Medium,
                        maxLines = 1,
                        modifier = Modifier.padding(bottom = 3.dp),
                    )
                    if (selectP > 0.02f) {
                        Canvas(
                            modifier = Modifier.matchParentSize(),
                        ) {
                            val maxLineW = size.width.coerceAtLeast(24.dp.toPx()).coerceAtMost(54.dp.toPx())
                            val lineW = maxLineW * sp
                            val lineH = 3.dp.toPx()
                            val startX = (size.width - lineW) / 2f
                            drawRoundRect(
                                color = FoxoColors.Accent.copy(alpha = sp),
                                topLeft = Offset(startX, size.height - lineH),
                                size = Size(lineW, lineH),
                                cornerRadius = CornerRadius(lineH / 2f, lineH / 2f),
                            )
                        }
                    }
                }
            }
        }

        Spacer(modifier = Modifier.weight(1f))
        if (trailingContent != null) {
            trailingContent()
        }
    }
}

// ---------------------------------------------------------------------------
// Section Divider & Card & Badge
// ---------------------------------------------------------------------------

@Composable
fun FoxoSectionDivider(
    title: String,
    modifier: Modifier = Modifier,
    trailing: (@Composable () -> Unit)? = null,
) {
    Row(
        modifier = modifier
            .fillMaxWidth()
            .padding(top = 4.dp, bottom = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text(
            text = title,
            color = FoxoColors.TextPrimary,
            fontSize = 14.sp,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
        Box(
            modifier = Modifier
                .weight(1f)
                .height(1.dp)
                .background(FoxoColors.BorderLight),
        )
        if (trailing != null) {
            trailing()
        }
    }
}

@Composable
fun FoxoCard(
    modifier: Modifier = Modifier,
    elevated: Boolean = false,
    contentPadding: PaddingValues = PaddingValues(14.dp),
    content: @Composable ColumnScope.() -> Unit,
) {
    val shape = RoundedCornerShape(14.dp)
    val bg = if (elevated) FoxoColors.SurfaceElevated else FoxoColors.CardBg
    Column(
        modifier = modifier
            .fillMaxWidth()
            .clip(shape)
            .background(bg)
            .border(1.dp, FoxoColors.BorderLight, shape)
            .padding(contentPadding),
        content = content,
    )
}

@Composable
fun FoxoBadgePill(
    text: String,
    modifier: Modifier = Modifier,
    bgColor: Color = FoxoColors.AccentBg,
    textColor: Color = FoxoColors.AccentDark,
    borderColor: Color = FoxoColors.AccentBadgeBorder,
) {
    val shape = RoundedCornerShape(999.dp)
    Box(
        modifier = modifier
            .clip(shape)
            .background(bgColor)
            .border(1.dp, borderColor, shape)
            .padding(horizontal = 9.dp, vertical = 3.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = text,
            color = textColor,
            fontSize = 11.sp,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

// ---------------------------------------------------------------------------
// Custom Slider (PC NoWheelSlider)
// ---------------------------------------------------------------------------

@Composable
fun FoxoSlider(
    value: Float,
    valueRange: ClosedFloatingPointRange<Float>,
    onValueChange: (Float) -> Unit,
    modifier: Modifier = Modifier,
    stepSize: Float = 1f,
    enabled: Boolean = true,
    onValueChangeFinished: (() -> Unit)? = null,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val haptic = LocalHapticFeedback.current
    val scope = rememberCoroutineScope()

    val minVal = valueRange.start
    val maxVal = valueRange.endInclusive.coerceAtLeast(minVal + 0.0001f)
    val clampedVal = value.coerceIn(minVal, maxVal)

    var isPressed by remember { mutableStateOf(false) }
    var isDragging by remember { mutableStateOf(false) }
    val displayAnim = remember { Animatable(clampedVal) }

    val latestOnChange by rememberUpdatedState(onValueChange)
    val latestOnFinished by rememberUpdatedState(onValueChangeFinished)
    val latestEnabled by rememberUpdatedState(enabled)

    LaunchedEffect(clampedVal, isDragging) {
        if (isDragging) {
            displayAnim.snapTo(clampedVal)
        } else {
            displayAnim.animateTo(
                targetValue = clampedVal,
                animationSpec = tween(durationMillis = 135, easing = foxoEaseOut(level)),
            )
        }
    }

    val pressP by animateFloatAsState(
        targetValue = if (isPressed && enabled) 1f else 0f,
        animationSpec = if (isPressed) foxoPressSpec(profile) else foxoReturnSpec(profile.returnMs, level, profile),
        label = "sliderPress",
    )

    fun snapValue(raw: Float): Float {
        val clamped = raw.coerceIn(minVal, maxVal)
        if (stepSize <= 0f) return clamped
        val stepsFromMin = round((clamped - minVal) / stepSize)
        return (minVal + stepsFromMin * stepSize).coerceIn(minVal, maxVal)
    }

    var lastSnapped by remember { mutableStateOf(clampedVal) }
    LaunchedEffect(clampedVal) {
        lastSnapped = clampedVal
    }

    Box(
        modifier = modifier
            .fillMaxWidth()
            .height(30.dp)
            .pointerInput(minVal, maxVal, stepSize) {
                val padPx = 11.dp.toPx()
                val touchSlop = viewConfiguration.touchSlop

                fun xToSnapped(x: Float): Float {
                    val trackW = (size.width - padPx * 2f).coerceAtLeast(1f)
                    val ratio = ((x - padPx) / trackW).coerceIn(0f, 1f)
                    return snapValue(minVal + ratio * (maxVal - minVal))
                }

                awaitEachGesture {
                    val down = awaitFirstDown(requireUnconsumed = false)
                    if (!latestEnabled) return@awaitEachGesture
                    isPressed = true
                    isDragging = false
                    var horizLocked = false
                    var movedBeyondSlop = false
                    val startPos = down.position

                    while (true) {
                        val event = awaitPointerEvent()
                        val change = event.changes.firstOrNull { it.id == down.id } ?: break
                        if (!change.pressed) {
                            if (!movedBeyondSlop) {
                                val next = xToSnapped(change.position.x)
                                if (next != lastSnapped) {
                                    lastSnapped = next
                                    haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                    latestOnChange(next)
                                }
                                change.consume()
                            }
                            isPressed = false
                            isDragging = false
                            latestOnFinished?.invoke()
                            break
                        }
                        val dx = abs(change.position.x - startPos.x)
                        val dy = abs(change.position.y - startPos.y)
                        if (!movedBeyondSlop && (dx > touchSlop || dy > touchSlop)) {
                            movedBeyondSlop = true
                            if (dx >= dy) {
                                horizLocked = true
                                isDragging = true
                            } else {
                                // Vertical scroll gesture: release slider cleanly
                                isPressed = false
                                isDragging = false
                                break
                            }
                        }
                        if (horizLocked) {
                            change.consume()
                            val next = xToSnapped(change.position.x)
                            if (next != lastSnapped) {
                                lastSnapped = next
                                haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                latestOnChange(next)
                                scope.launch { displayAnim.snapTo(next) }
                            }
                        }
                    }
                }
            },
        contentAlignment = Alignment.Center,
    ) {
        Canvas(modifier = Modifier.fillMaxSize()) {
            val cy = size.height / 2f
            val pad = 11.dp.toPx()
            val trackW = (size.width - pad * 2f).coerceAtLeast(4f)
            val trackH = 4.dp.toPx()
            val ratio = ((displayAnim.value - minVal) / (maxVal - minVal)).coerceIn(0f, 1f)
            val kx = pad + trackW * ratio

            // Inactive track
            drawRoundRect(
                color = FoxoColors.SurfaceMuted,
                topLeft = Offset(pad, cy - trackH / 2f),
                size = Size(trackW, trackH),
                cornerRadius = CornerRadius(trackH / 2f, trackH / 2f),
            )

            // Active fill
            val fillW = (kx - pad).coerceAtLeast(0f)
            if (fillW > 1f) {
                drawRoundRect(
                    color = if (enabled) FoxoColors.Accent else FoxoColors.AccentSoft,
                    topLeft = Offset(pad, cy - trackH / 2f),
                    size = Size(fillW, trackH),
                    cornerRadius = CornerRadius(trackH / 2f, trackH / 2f),
                )
            }

            // Double warm-orange press halo
            val pressClamped = pressP.coerceIn(0f, 1f)
            if (pressClamped > 0.02f && enabled) {
                val outerR = (11.dp + 2.dp * pressClamped).toPx()
                val innerR = (9.2.dp + 1.dp * pressClamped).toPx()
                drawCircle(
                    color = FoxoColors.Accent.copy(alpha = 0.095f * pressClamped),
                    radius = outerR,
                    center = Offset(kx, cy),
                )
                drawCircle(
                    color = FoxoColors.Accent.copy(alpha = 0.16f * pressClamped),
                    radius = innerR,
                    center = Offset(kx, cy),
                )
            }

            // Subtle contact shadow
            val thumbR = (7.2.dp + 0.9.dp * pressClamped).toPx()
            drawCircle(
                color = FoxoColors.TextPrimary.copy(alpha = 0.10f + 0.05f * pressClamped),
                radius = thumbR,
                center = Offset(kx, cy + 1.dp.toPx()),
            )

            // Porcelain thumb fill + animated ring
            val ringCol = if (!enabled) {
                FoxoColors.BorderLight
            } else {
                lerp(FoxoColors.BorderCtrl, FoxoColors.Accent, pressClamped)
            }
            drawCircle(
                color = FoxoColors.ThumbPorcelain,
                radius = thumbR - 1.dp.toPx(),
                center = Offset(kx, cy),
            )
            drawCircle(
                color = ringCol,
                radius = thumbR - 1.dp.toPx(),
                center = Offset(kx, cy),
                style = Stroke(width = 1.8.dp.toPx()),
            )
        }
    }
}

// ---------------------------------------------------------------------------
// Custom Toggle Switch (PC AnimatedToggleSwitch)
// ---------------------------------------------------------------------------

@Composable
fun FoxoToggleSwitch(
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()

    val offset by animateFloatAsState(
        targetValue = if (checked) 1f else 0f,
        animationSpec = tween(
            durationMillis = profile.selectionMs,
            easing = foxoSpringEase(level, profile, if (profile.usesSpring) 0.75f else 0f),
        ),
        label = "toggleOffset",
    )

    val pressStretch by animateFloatAsState(
        targetValue = if (pressed && enabled) 1f else 0f,
        animationSpec = if (pressed) {
            tween(durationMillis = min(85, profile.pressMs), easing = foxoEaseOut(level))
        } else {
            tween(durationMillis = 180, easing = OutBackEasing(if (profile.usesSpring) 0.85f else 0f))
        },
        label = "toggleStretch",
    )

    Box(
        modifier = modifier
            .size(width = 44.dp, height = 24.dp)
            .clickable(
                interactionSource = interaction,
                indication = null,
                enabled = enabled,
            ) {
                onCheckedChange(!checked)
            },
        contentAlignment = Alignment.Center,
    ) {
        Canvas(modifier = Modifier.fillMaxSize()) {
            val w = size.width
            val h = size.height
            val margin = 3.dp.toPx()
            if (w <= margin * 2f + 1f || h <= margin * 2f + 1f) return@Canvas
            val r = h / 2f
            val clampedOff = offset.coerceIn(0f, 1f)

            val offTrack = if (enabled) FoxoColors.TrackOff else FoxoColors.BorderLight
            val onTrack = if (enabled) FoxoColors.Accent else FoxoColors.AccentSoft
            val trackCol = lerp(offTrack, onTrack, clampedOff)

            drawRoundRect(
                color = trackCol,
                topLeft = Offset.Zero,
                size = Size(w, h),
                cornerRadius = CornerRadius(r, r),
            )

            val thumbD = h - margin * 2f
            val motionStretch = sin(clampedOff * PI.toFloat()) * 4.dp.toPx()
            val pStretch = pressStretch * 3.5.dp.toPx()
            val thumbW = (thumbD + maxOf(motionStretch, pStretch)).coerceAtMost(w - margin * 2f)
            val travel = (w - thumbW - margin * 2f).coerceAtLeast(0f)
            val rawX = margin + travel * offset
            val x = rawX.coerceIn(margin - 0.6.dp.toPx(), w - margin - thumbW + 0.6.dp.toPx())
            val tr = thumbD / 2f

            // Subtle drop shadow
            drawRoundRect(
                color = FoxoColors.TextPrimary.copy(alpha = 0.095f),
                topLeft = Offset(x, margin + 0.9.dp.toPx()),
                size = Size(thumbW, thumbD),
                cornerRadius = CornerRadius(tr, tr),
            )

            // Porcelain thumb
            drawRoundRect(
                color = FoxoColors.ThumbPorcelain,
                topLeft = Offset(x, margin),
                size = Size(thumbW, thumbD),
                cornerRadius = CornerRadius(tr, tr),
            )
        }
    }
}

// ---------------------------------------------------------------------------
// Segmented Control (PC AnimatedSegmentedControl) & Category Pill Bar
// ---------------------------------------------------------------------------

@Composable
fun FoxoSegmentedControl(
    options: List<Pair<String, String>>,
    selectedKey: String,
    onSelect: (String) -> Unit,
    modifier: Modifier = Modifier,
    height: Dp = 42.dp,
    enabled: Boolean = true,
) {
    if (options.isEmpty()) return
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val currentIdx = options.indexOfFirst { it.first == selectedKey }.let { if (it >= 0) it else 0 }

    val thumbPos by animateFloatAsState(
        targetValue = currentIdx.toFloat(),
        animationSpec = tween(
            durationMillis = profile.selectionMs,
            easing = foxoSpringEase(level, profile, if (profile.usesSpring) 0.7f else 0f),
        ),
        label = "segmentedThumb",
    )

    val radius = 12.dp
    val pad = if (height <= 36.dp) 3.dp else 4.dp

    Box(
        modifier = modifier
            .fillMaxWidth()
            .height(height)
            .clip(RoundedCornerShape(radius))
            .background(FoxoColors.SurfaceMuted)
            .border(1.dp, Color(0xFFF2D2B4), RoundedCornerShape(radius)),
    ) {
        val count = options.size
        Canvas(modifier = Modifier.fillMaxSize()) {
            val padPx = pad.toPx()
            if (size.width <= padPx * 2f + 1f || size.height <= padPx * 2f + 1f) return@Canvas
            val innerR = (radius - pad + 0.5.dp).coerceAtLeast(4.dp).toPx()
            val segW = (size.width - padPx * 2f) / count
            val travelDelta = abs(thumbPos - round(thumbPos))
            val stretchX = (travelDelta * 10.dp.toPx()).coerceAtMost(6.dp.toPx())
            val rawX = padPx + segW * thumbPos - stretchX * 0.5f
            val minThumbX = padPx - 1.dp.toPx()
            val maxThumbX = (size.width - padPx - segW + 1.dp.toPx()).coerceAtLeast(minThumbX)
            val thumbX = rawX.coerceIn(minThumbX, maxThumbX)
            val thumbW = (segW + stretchX).coerceAtMost(size.width - padPx * 2f)
            val thumbH = size.height - padPx * 2f

            // Subtle thumb shadow
            drawRoundRect(
                color = FoxoColors.TextPrimary.copy(alpha = 0.065f),
                topLeft = Offset(thumbX, padPx + 1.dp.toPx()),
                size = Size(thumbW, thumbH),
                cornerRadius = CornerRadius(innerR, innerR),
            )
            // Elevated porcelain thumb
            drawRoundRect(
                color = FoxoColors.SurfaceElevated,
                topLeft = Offset(thumbX, padPx),
                size = Size(thumbW, thumbH),
                cornerRadius = CornerRadius(innerR, innerR),
            )
            drawRoundRect(
                color = Color(0xFFF4D7BC),
                topLeft = Offset(thumbX, padPx),
                size = Size(thumbW, thumbH),
                cornerRadius = CornerRadius(innerR, innerR),
                style = Stroke(width = 1.dp.toPx()),
            )
        }

        Row(
            modifier = Modifier
                .fillMaxSize()
                .padding(pad),
        ) {
            options.forEachIndexed { idx, (key, label) ->
                val interaction = remember { MutableInteractionSource() }
                val activeW = (1f - abs(thumbPos - idx)).coerceIn(0f, 1f)
                val fg = if (!enabled) {
                    FoxoColors.TextSubtle
                } else {
                    lerp(FoxoColors.TextSecondary, FoxoColors.TextPrimary, activeW)
                }
                Box(
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxHeight()
                        .clickable(
                            interactionSource = interaction,
                            indication = null,
                            enabled = enabled,
                        ) {
                            if (key != selectedKey) onSelect(key)
                        },
                    contentAlignment = Alignment.Center,
                ) {
                    Text(
                        text = label,
                        color = fg,
                        fontSize = 13.sp,
                        fontWeight = if (activeW > 0.45f) FontWeight.Bold else FontWeight.Medium,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.padding(horizontal = 4.dp),
                    )
                }
            }
        }
    }
}

@Composable
fun FoxoCategoryPillBar(
    tabs: List<Pair<String, String>>,
    selectedKey: String,
    onSelect: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    FoxoSegmentedControl(
        options = tabs,
        selectedKey = selectedKey,
        onSelect = onSelect,
        modifier = modifier,
        height = 38.dp,
    )
}

// ---------------------------------------------------------------------------
// Mode Card (PC AnimatedModeCard)
// ---------------------------------------------------------------------------

@Composable
fun FoxoModeCard(
    mode: CaptureMode,
    title: String,
    description: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    badgeText: String? = null,
    enabled: Boolean = true,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()

    val selectP by animateFloatAsState(
        targetValue = if (selected) 1f else 0f,
        animationSpec = foxoEaseOutSpec(profile.selectionMs, level),
        label = "modeCardSelect",
    )

    val sp = selectP.coerceIn(0f, 1f)
    val baseBg = lerp(FoxoColors.CardBg, FoxoColors.SurfaceElevated, sp)
    val bgCol = if (pressed && enabled) lerp(baseBg, FoxoColors.SurfaceSoft, 0.7f) else baseBg
    val borderCol = lerp(FoxoColors.BorderLight, FoxoColors.Accent, sp)
    val borderWidth = (1.0f + 0.25f * sp).dp
    val pillBg = lerp(FoxoColors.SurfaceMuted, FoxoColors.AccentBg, sp)
    val iconFg = lerp(FoxoColors.TextSecondary, FoxoColors.Accent, sp)
    val shape = RoundedCornerShape(14.dp)

    Box(
        modifier = modifier
            .fillMaxWidth()
            .foxoPressScale(pressed = pressed && enabled)
            .clip(shape)
            .background(bgCol)
            .border(borderWidth, borderCol, shape)
            .clickable(
                interactionSource = interaction,
                indication = null,
                enabled = enabled,
            ) { onClick() }
            .padding(vertical = 12.dp, horizontal = 12.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            // Left vertical orange capsule indicator
            Box(
                modifier = Modifier
                    .width(6.dp)
                    .height(30.dp),
                contentAlignment = Alignment.CenterStart,
            ) {
                if (selectP > 0.02f) {
                    Canvas(modifier = Modifier.fillMaxSize()) {
                        val barH = 26.dp.toPx() * selectP
                        val barW = 3.dp.toPx()
                        drawRoundRect(
                            color = FoxoColors.Accent.copy(alpha = sp),
                            topLeft = Offset(0f, (size.height - barH) / 2f),
                            size = Size(barW, barH),
                            cornerRadius = CornerRadius(barW / 2f, barW / 2f),
                        )
                    }
                }
            }

            Spacer(modifier = Modifier.width(6.dp))

            // Mode vector icon pill
            Box(
                modifier = Modifier
                    .size(40.dp)
                    .clip(RoundedCornerShape(11.dp))
                    .background(pillBg),
                contentAlignment = Alignment.Center,
            ) {
                Canvas(modifier = Modifier.size(26.dp)) {
                    drawCaptureModeIcon(mode = mode, color = iconFg)
                }
            }

            Spacer(modifier = Modifier.width(12.dp))

            // Title + optional badge + description
            Column(modifier = Modifier.weight(1f)) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Text(
                        text = title,
                        color = if (enabled) FoxoColors.TextPrimary else FoxoColors.TextMuted,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Bold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    if (!badgeText.isNullOrBlank()) {
                        FoxoBadgePill(text = badgeText)
                    }
                }
                Spacer(modifier = Modifier.height(2.dp))
                Text(
                    text = description,
                    color = FoxoColors.TextMuted,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Medium,
                    lineHeight = 16.sp,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }

            Spacer(modifier = Modifier.width(10.dp))

            // Right animated checkmark circle
            Canvas(modifier = Modifier.size(22.dp)) {
                val r = 9.dp.toPx()
                val center = Offset(size.width / 2f, size.height / 2f)
                if (selectP > 0.05f) {
                    drawCircle(
                        color = lerp(FoxoColors.SurfaceElevated, FoxoColors.Accent, sp),
                        radius = r,
                        center = center,
                    )
                    drawCircle(
                        color = lerp(FoxoColors.BorderCtrl, FoxoColors.Accent, sp),
                        radius = r,
                        center = center,
                        style = Stroke(width = 1.5.dp.toPx()),
                    )
                    val tickP = ((selectP - 0.25f) / 0.75f).coerceIn(0f, 1f)
                    if (tickP > 0.02f) {
                        drawAnimatedCheckmark(
                            center = center,
                            scale = 1.0f,
                            progress = tickP,
                            color = Color.White,
                            strokeWidth = 1.9.dp.toPx(),
                        )
                    }
                } else {
                    drawCircle(
                        color = FoxoColors.BorderCtrl,
                        radius = r,
                        center = center,
                        style = Stroke(width = 1.5.dp.toPx()),
                    )
                }
            }
        }
    }
}

private fun DrawScope.drawCaptureModeIcon(mode: CaptureMode, color: Color) {
    val cx = size.width / 2f
    val cy = size.height / 2f
    val strokeW = 1.9.dp.toPx()
    val stroke = Stroke(width = strokeW, cap = StrokeCap.Round, join = StrokeJoin.Round)

    when (mode) {
        CaptureMode.FULLSCREEN -> {
            val rw = 20.dp.toPx()
            val rh = 13.dp.toPx()
            drawRoundRect(
                color = color,
                topLeft = Offset(cx - rw / 2f, cy - 8.dp.toPx()),
                size = Size(rw, rh),
                cornerRadius = CornerRadius(2.8.dp.toPx(), 2.8.dp.toPx()),
                style = stroke,
            )
            drawLine(
                color = color,
                start = Offset(cx, cy + 5.dp.toPx()),
                end = Offset(cx, cy + 8.5.dp.toPx()),
                strokeWidth = strokeW,
                cap = StrokeCap.Round,
            )
            drawLine(
                color = color,
                start = Offset(cx - 4.5.dp.toPx(), cy + 8.5.dp.toPx()),
                end = Offset(cx + 4.5.dp.toPx(), cy + 8.5.dp.toPx()),
                strokeWidth = strokeW,
                cap = StrokeCap.Round,
            )
        }
        CaptureMode.SINGLE_APP -> {
            val rw = 20.dp.toPx()
            val rh = 16.dp.toPx()
            val top = cy - rh / 2f
            val left = cx - rw / 2f
            drawRoundRect(
                color = color,
                topLeft = Offset(left, top),
                size = Size(rw, rh),
                cornerRadius = CornerRadius(3.dp.toPx(), 3.dp.toPx()),
                style = stroke,
            )
            val barY = top + 5.2.dp.toPx()
            drawLine(
                color = color,
                start = Offset(left, barY),
                end = Offset(left + rw, barY),
                strokeWidth = strokeW * 0.85f,
            )
            val dotR = 1.05.dp.toPx()
            val dotY = top + 2.7.dp.toPx()
            for (offsetDp in floatArrayOf(3.5f, 6.6f, 9.7f)) {
                drawCircle(
                    color = color,
                    radius = dotR,
                    center = Offset(left + offsetDp.dp.toPx(), dotY),
                )
            }
        }
        CaptureMode.REGION -> {
            val innerW = 14.dp.toPx()
            val innerH = 12.dp.toPx()
            drawRect(
                color = color.copy(alpha = 0.45f),
                topLeft = Offset(cx - innerW / 2f, cy - innerH / 2f),
                size = Size(innerW, innerH),
                style = Stroke(
                    width = 1.2.dp.toPx(),
                    pathEffect = PathEffect.dashPathEffect(floatArrayOf(5f, 4f), 0f),
                ),
            )
            val x1 = cx - 9.5.dp.toPx()
            val y1 = cy - 8.dp.toPx()
            val x2 = cx + 9.5.dp.toPx()
            val y2 = cy + 8.dp.toPx()
            val len = 4.5.dp.toPx()
            val corners = listOf(
                Offset(x1, y1) to Offset(x1 + len, y1),
                Offset(x1, y1) to Offset(x1, y1 + len),
                Offset(x2, y1) to Offset(x2 - len, y1),
                Offset(x2, y1) to Offset(x2, y1 + len),
                Offset(x1, y2) to Offset(x1 + len, y2),
                Offset(x1, y2) to Offset(x1, y2 - len),
                Offset(x2, y2) to Offset(x2 - len, y2),
                Offset(x2, y2) to Offset(x2, y2 - len),
            )
            for ((s, e) in corners) {
                drawLine(color = color, start = s, end = e, strokeWidth = strokeW, cap = StrokeCap.Round)
            }
        }
    }
}

internal fun DrawScope.drawAnimatedCheckmark(
    center: Offset,
    scale: Float,
    progress: Float,
    color: Color,
    strokeWidth: Float,
) {
    val p = progress.coerceIn(0f, 1f)
    if (p <= 0.01f) return
    val p0 = Offset(center.x - 4.2.dp.toPx() * scale, center.y + 0.2.dp.toPx() * scale)
    val p1 = Offset(center.x - 1.2.dp.toPx() * scale, center.y + 3.2.dp.toPx() * scale)
    val p2 = Offset(center.x + 4.4.dp.toPx() * scale, center.y - 3.0.dp.toPx() * scale)

    val path = Path()
    path.moveTo(p0.x, p0.y)
    if (p <= 0.42f) {
        val t = p / 0.42f
        path.lineTo(p0.x + (p1.x - p0.x) * t, p0.y + (p1.y - p0.y) * t)
    } else {
        val t = (p - 0.42f) / 0.58f
        path.lineTo(p1.x, p1.y)
        path.lineTo(p1.x + (p2.x - p1.x) * t, p1.y + (p2.y - p1.y) * t)
    }
    drawPath(
        path = path,
        color = color,
        style = Stroke(width = strokeWidth, cap = StrokeCap.Round, join = StrokeJoin.Round),
    )
}

// ---------------------------------------------------------------------------
// Buttons (PC AnimatedPrimaryButton / AnimatedSecondaryButton / Danger)
// ---------------------------------------------------------------------------

@Composable
fun FoxoPrimaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    isDanger: Boolean = false,
    minHeight: Dp = 44.dp,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val sheenAnim = remember { Animatable(-0.3f) }

    LaunchedEffect(pressed, profile.enableSheen) {
        if (pressed && enabled && profile.enableSheen) {
            sheenAnim.snapTo(-0.25f)
            sheenAnim.animateTo(1.25f, tween(durationMillis = 360, easing = foxoEaseOut(level)))
            sheenAnim.snapTo(-0.3f)
        }
    }

    val targetFill = when {
        !enabled -> FoxoColors.SurfaceMuted
        isDanger && pressed -> Color(0xFFCC2920)
        isDanger -> FoxoColors.Danger
        pressed -> FoxoColors.AccentPressed
        else -> FoxoColors.Accent
    }
    val fillCol by animateColorAsState(
        targetValue = targetFill,
        animationSpec = foxoEaseOutSpec(profile.selectionMs, level),
        label = "primaryBtnFill",
    )
    val shape = RoundedCornerShape(12.dp)

    Box(
        modifier = modifier
            .defaultMinSize(minWidth = 88.dp, minHeight = minHeight)
            .foxoPressScale(pressed = pressed && enabled)
            .clip(shape)
            .background(fillCol)
            .clickable(
                interactionSource = interaction,
                indication = null,
                enabled = enabled,
            ) { onClick() },
        contentAlignment = Alignment.Center,
    ) {
        if (enabled) {
            Canvas(modifier = Modifier.matchParentSize()) {
                if (size.width <= 2.dp.toPx() || size.height <= 2.dp.toPx()) return@Canvas
                val r = 12.dp.toPx()
                drawRoundRect(
                    color = Color.White.copy(alpha = 0.18f),
                    topLeft = Offset(0.6.dp.toPx(), 0.6.dp.toPx()),
                    size = Size(size.width - 1.2.dp.toPx(), size.height - 1.2.dp.toPx()),
                    cornerRadius = CornerRadius(r - 0.6.dp.toPx(), r - 0.6.dp.toPx()),
                    style = Stroke(width = 1.dp.toPx()),
                )
                val sp = sheenAnim.value
                if (sp in -0.2f..1.2f) {
                    val bandW = (size.width * 0.28f).coerceAtLeast(28.dp.toPx())
                    val sx = -bandW + (size.width + bandW * 2f) * sp
                    drawRect(
                        brush = Brush.linearGradient(
                            colors = listOf(
                                Color.White.copy(alpha = 0f),
                                Color.White.copy(alpha = 0.18f),
                                Color.White.copy(alpha = 0f),
                            ),
                            start = Offset(sx, 0f),
                            end = Offset(sx + bandW, size.height),
                        ),
                    )
                }
            }
        }
        Text(
            text = text,
            color = if (enabled) Color.White else FoxoColors.TextSubtle,
            fontSize = 14.sp,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
        )
    }
}

@Composable
fun FoxoSecondaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    accentSoft: Boolean = false,
    minHeight: Dp = 40.dp,
) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val shape = RoundedCornerShape(10.dp)

    val bgCol = when {
        !enabled -> FoxoColors.CardBg
        accentSoft && pressed -> FoxoColors.AccentBgPressed
        accentSoft -> FoxoColors.AccentBg
        pressed -> FoxoColors.SurfaceSoft
        else -> FoxoColors.BgWindow
    }
    val borderCol = when {
        !enabled -> FoxoColors.BorderLight
        accentSoft -> FoxoColors.AccentBadgeBorder
        else -> FoxoColors.BorderCtrl
    }
    val fgCol = when {
        !enabled -> FoxoColors.TextSubtle
        accentSoft -> FoxoColors.AccentDark
        else -> FoxoColors.TextPrimary
    }

    Box(
        modifier = modifier
            .defaultMinSize(minWidth = 64.dp, minHeight = minHeight)
            .foxoPressScale(pressed = pressed && enabled)
            .clip(shape)
            .background(bgCol)
            .border(1.dp, borderCol, shape)
            .clickable(
                interactionSource = interaction,
                indication = null,
                enabled = enabled,
            ) { onClick() }
            .padding(horizontal = 14.dp, vertical = 8.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = text,
            color = fgCol,
            fontSize = 13.sp,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
fun FoxoDangerButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    minHeight: Dp = 40.dp,
) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val shape = RoundedCornerShape(10.dp)

    val bgCol = when {
        !enabled -> FoxoColors.CardBg
        pressed -> Color(0xFFFAD8D6)
        else -> FoxoColors.DangerBg
    }
    val borderCol = if (enabled) FoxoColors.DangerBorder else FoxoColors.BorderLight
    val fgCol = if (enabled) FoxoColors.Danger else FoxoColors.TextSubtle

    Box(
        modifier = modifier
            .defaultMinSize(minWidth = 64.dp, minHeight = minHeight)
            .foxoPressScale(pressed = pressed && enabled)
            .clip(shape)
            .background(bgCol)
            .border(1.dp, borderCol, shape)
            .clickable(
                interactionSource = interaction,
                indication = null,
                enabled = enabled,
            ) { onClick() }
            .padding(horizontal = 14.dp, vertical = 8.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = text,
            color = fgCol,
            fontSize = 13.sp,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

// ---------------------------------------------------------------------------
// TextField & SearchBar (Built on foundation.text.BasicTextField)
// ---------------------------------------------------------------------------

@Composable
fun FoxoTextField(
    value: String,
    onValueChange: (String) -> Unit,
    modifier: Modifier = Modifier,
    label: String? = null,
    placeholder: String = "",
    isPassword: Boolean = false,
    enabled: Boolean = true,
    singleLine: Boolean = true,
    minHeight: Dp = 44.dp,
    maxLines: Int = if (singleLine) 1 else Int.MAX_VALUE,
    keyboardOptions: KeyboardOptions = KeyboardOptions.Default,
    trailingContent: (@Composable () -> Unit)? = null,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val interaction = remember { MutableInteractionSource() }
    val focused by interaction.collectIsFocusedAsState()
    var passwordVisible by remember { mutableStateOf(false) }

    val bgCol by animateColorAsState(
        targetValue = if (focused) FoxoColors.SurfaceElevated else FoxoColors.CardBg,
        animationSpec = foxoEaseOutSpec(profile.hoverMs, level),
        label = "textFieldBg",
    )
    val borderCol by animateColorAsState(
        targetValue = if (focused) FoxoColors.Accent else FoxoColors.BorderCtrl,
        animationSpec = foxoEaseOutSpec(profile.hoverMs, level),
        label = "textFieldBorder",
    )
    val borderW by animateDpAsState(
        targetValue = if (focused) 1.35.dp else 1.dp,
        animationSpec = foxoEaseOutSpec(profile.hoverMs, level),
        label = "textFieldBorderW",
    )

    Column(modifier = modifier.fillMaxWidth()) {
        if (!label.isNullOrBlank()) {
            Text(
                text = label,
                color = FoxoColors.TextSecondary,
                fontSize = 12.sp,
                fontWeight = FontWeight.Bold,
                modifier = Modifier.padding(bottom = 6.dp),
            )
        }
        val shape = RoundedCornerShape(10.dp)
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .heightIn(min = minHeight)
                .clip(shape)
                .background(bgCol)
                .border(borderW, borderCol, shape)
                .padding(horizontal = 12.dp, vertical = 10.dp),
            verticalAlignment = if (singleLine) Alignment.CenterVertically else Alignment.Top,
        ) {
            Box(
                modifier = Modifier.weight(1f),
                contentAlignment = if (singleLine) Alignment.CenterStart else Alignment.TopStart,
            ) {
                if (value.isEmpty() && placeholder.isNotEmpty()) {
                    Text(
                        text = placeholder,
                        color = FoxoColors.TextMuted,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        maxLines = if (singleLine) 1 else 3,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                BasicTextField(
                    value = value,
                    onValueChange = onValueChange,
                    modifier = Modifier.fillMaxWidth(),
                    enabled = enabled,
                    singleLine = singleLine,
                    maxLines = maxLines,
                    interactionSource = interaction,
                    keyboardOptions = keyboardOptions,
                    cursorBrush = SolidColor(FoxoColors.Accent),
                    textStyle = TextStyle(
                        color = if (enabled) FoxoColors.TextPrimary else FoxoColors.TextMuted,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                    ),
                    visualTransformation = if (isPassword && !passwordVisible) {
                        PasswordVisualTransformation()
                    } else {
                        VisualTransformation.None
                    },
                )
            }

            if (isPassword) {
                Spacer(modifier = Modifier.width(6.dp))
                val eyeInteraction = remember { MutableInteractionSource() }
                val eyePressed by eyeInteraction.collectIsPressedAsState()
                Box(
                    modifier = Modifier
                        .size(28.dp)
                        .foxoPressScale(pressed = eyePressed, compact = true)
                        .clip(RoundedCornerShape(7.dp))
                        .background(if (eyePressed) FoxoColors.SurfaceSoft else Color.Transparent)
                        .clickable(interactionSource = eyeInteraction, indication = null) {
                            passwordVisible = !passwordVisible
                        },
                    contentAlignment = Alignment.Center,
                ) {
                    Canvas(modifier = Modifier.size(18.dp)) {
                        val fg = if (passwordVisible) FoxoColors.AccentDark else FoxoColors.TextMuted
                        val cx = size.width / 2f
                        val cy = size.height / 2f
                        val sw = 1.6.dp.toPx()
                        val path = Path().apply {
                            moveTo(1.5.dp.toPx(), cy)
                            quadraticTo(cx, cy - 6.dp.toPx(), size.width - 1.5.dp.toPx(), cy)
                            quadraticTo(cx, cy + 6.dp.toPx(), 1.5.dp.toPx(), cy)
                        }
                        drawPath(path, fg, style = Stroke(sw, cap = StrokeCap.Round, join = StrokeJoin.Round))
                        drawCircle(color = fg, radius = 2.2.dp.toPx(), center = Offset(cx, cy))
                        if (!passwordVisible) {
                            drawLine(
                                color = fg,
                                start = Offset(2.5.dp.toPx(), size.height - 2.5.dp.toPx()),
                                end = Offset(size.width - 2.5.dp.toPx(), 2.5.dp.toPx()),
                                strokeWidth = sw,
                                cap = StrokeCap.Round,
                            )
                        }
                    }
                }
            }

            if (trailingContent != null) {
                Spacer(modifier = Modifier.width(6.dp))
                trailingContent()
            }
        }
    }
}

@Composable
fun FoxoSearchBar(
    query: String,
    onQueryChange: (String) -> Unit,
    placeholder: String,
    modifier: Modifier = Modifier,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val interaction = remember { MutableInteractionSource() }
    val focused by interaction.collectIsFocusedAsState()

    val bgCol by animateColorAsState(
        targetValue = if (focused) FoxoColors.SurfaceElevated else FoxoColors.CardBg,
        animationSpec = foxoEaseOutSpec(profile.hoverMs, level),
        label = "searchBg",
    )
    val borderCol by animateColorAsState(
        targetValue = if (focused) FoxoColors.Accent else FoxoColors.BorderCtrl,
        animationSpec = foxoEaseOutSpec(profile.hoverMs, level),
        label = "searchBorder",
    )
    val shape = RoundedCornerShape(12.dp)

    Row(
        modifier = modifier
            .fillMaxWidth()
            .height(42.dp)
            .clip(shape)
            .background(bgCol)
            .border(if (focused) 1.25.dp else 1.dp, borderCol, shape)
            .padding(horizontal = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Canvas(modifier = Modifier.size(16.dp)) {
            val fg = if (focused) FoxoColors.Accent else FoxoColors.TextMuted
            val sw = 1.7.dp.toPx()
            val c = Offset(size.width * 0.42f, size.height * 0.42f)
            val r = size.width * 0.30f
            drawCircle(color = fg, radius = r, center = c, style = Stroke(sw))
            drawLine(
                color = fg,
                start = Offset(c.x + r * 0.72f, c.y + r * 0.72f),
                end = Offset(size.width - 1.5.dp.toPx(), size.height - 1.5.dp.toPx()),
                strokeWidth = sw,
                cap = StrokeCap.Round,
            )
        }
        Spacer(modifier = Modifier.width(8.dp))
        Box(modifier = Modifier.weight(1f), contentAlignment = Alignment.CenterStart) {
            if (query.isEmpty()) {
                Text(
                    text = placeholder,
                    color = FoxoColors.TextMuted,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            BasicTextField(
                value = query,
                onValueChange = onQueryChange,
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                interactionSource = interaction,
                cursorBrush = SolidColor(FoxoColors.Accent),
                textStyle = TextStyle(
                    color = FoxoColors.TextPrimary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                ),
            )
        }
        if (query.isNotEmpty()) {
            Spacer(modifier = Modifier.width(6.dp))
            val clrInteraction = remember { MutableInteractionSource() }
            val clrPressed by clrInteraction.collectIsPressedAsState()
            Box(
                modifier = Modifier
                    .size(24.dp)
                    .foxoPressScale(pressed = clrPressed, compact = true)
                    .clip(RoundedCornerShape(999.dp))
                    .background(FoxoColors.SurfaceMuted)
                    .clickable(interactionSource = clrInteraction, indication = null) {
                        onQueryChange("")
                    },
                contentAlignment = Alignment.Center,
            ) {
                Canvas(modifier = Modifier.size(10.dp)) {
                    val sw = 1.6.dp.toPx()
                    val pad = 1.5.dp.toPx()
                    drawLine(
                        color = FoxoColors.TextSecondary,
                        start = Offset(pad, pad),
                        end = Offset(size.width - pad, size.height - pad),
                        strokeWidth = sw,
                        cap = StrokeCap.Round,
                    )
                    drawLine(
                        color = FoxoColors.TextSecondary,
                        start = Offset(size.width - pad, pad),
                        end = Offset(pad, size.height - pad),
                        strokeWidth = sw,
                        cap = StrokeCap.Round,
                    )
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Dropdown, Modal Popover, Collapsible Bar, AI Preset List
// ---------------------------------------------------------------------------

@Composable
fun FoxoDropdown(
    label: String?,
    options: List<Pair<String, String>>,
    selectedKey: String,
    onSelect: (String) -> Unit,
    modifier: Modifier = Modifier,
    modalTitle: String = label.orEmpty(),
    enabled: Boolean = true,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    var expanded by remember { mutableStateOf(false) }
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()

    val selectedLabel = options.firstOrNull { it.first == selectedKey }?.second
        ?: options.firstOrNull()?.second.orEmpty()

    val arrowRot by animateFloatAsState(
        targetValue = if (expanded) 180f else 0f,
        animationSpec = foxoEaseOutSpec(170, level),
        label = "dropdownArrow",
    )
    val borderCol by animateColorAsState(
        targetValue = if (expanded) FoxoColors.Accent else FoxoColors.BorderCtrl,
        animationSpec = foxoEaseOutSpec(profile.hoverMs, level),
        label = "dropdownBorder",
    )

    Column(modifier = modifier.fillMaxWidth()) {
        if (!label.isNullOrBlank()) {
            Text(
                text = label,
                color = FoxoColors.TextSecondary,
                fontSize = 12.sp,
                fontWeight = FontWeight.Bold,
                modifier = Modifier.padding(bottom = 6.dp),
            )
        }
        val shape = RoundedCornerShape(10.dp)
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(44.dp)
                .foxoPressScale(pressed = pressed && enabled)
                .clip(shape)
                .background(if (expanded) FoxoColors.SurfaceElevated else FoxoColors.CardBg)
                .border(if (expanded) 1.25.dp else 1.dp, borderCol, shape)
                .clickable(
                    interactionSource = interaction,
                    indication = null,
                    enabled = enabled,
                ) { expanded = true }
                .padding(horizontal = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = selectedLabel,
                color = if (enabled) FoxoColors.TextPrimary else FoxoColors.TextMuted,
                fontSize = 13.sp,
                fontWeight = FontWeight.Bold,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            Spacer(modifier = Modifier.width(8.dp))
            FoxoChevronIcon(
                rotationDeg = arrowRot,
                color = if (expanded) FoxoColors.AccentDark else FoxoColors.TextSecondary,
            )
        }
    }

    FoxoDropdownModal(
        visible = expanded,
        title = modalTitle,
        options = options,
        selectedKey = selectedKey,
        onSelect = { key ->
            expanded = false
            onSelect(key)
        },
        onDismiss = { expanded = false },
    )
}

@Composable
fun FoxoDropdownModal(
    visible: Boolean,
    title: String,
    options: List<Pair<String, String>>,
    selectedKey: String,
    onSelect: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    if (!visible) return
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val scope = rememberCoroutineScope()
    val risePx = with(LocalDensity.current) { 12.dp.toPx() }
    val dropPx = with(LocalDensity.current) { 10.dp.toPx() }
    val alphaAnim = remember { Animatable(0f) }
    val offsetYAnim = remember { Animatable(risePx) }
    var dismissing by remember { mutableStateOf(false) }

    fun dismissWithAnimation(after: () -> Unit = onDismiss) {
        if (dismissing) return
        dismissing = true
        scope.launch {
            launch { alphaAnim.animateTo(0f, foxoCloseSpec(140)) }
            launch { offsetYAnim.animateTo(dropPx, foxoCloseSpec(140)) }
            delay(145L)
            after()
        }
    }

    LaunchedEffect(Unit) {
        launch { alphaAnim.animateTo(1f, foxoEaseOutSpec(profile.cascadeItemMs, level)) }
        launch { offsetYAnim.animateTo(0f, foxoEaseOutSpec(profile.cascadeItemMs, level)) }
    }

    Dialog(
        onDismissRequest = { dismissWithAnimation() },
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .drawBehind {
                    drawRect(FoxoColors.TextPrimary.copy(alpha = 0.28f * alphaAnim.value.coerceIn(0f, 1f)))
                }
                .pointerInput(Unit) {
                    detectTapGestures(onTap = { dismissWithAnimation() })
                }
                .padding(horizontal = 22.dp, vertical = 32.dp),
            contentAlignment = Alignment.Center,
        ) {
            val shape = RoundedCornerShape(16.dp)
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .widthIn(max = 420.dp)
                    .heightIn(max = 480.dp)
                    .graphicsLayer {
                        alpha = alphaAnim.value
                        translationY = offsetYAnim.value
                    }
                    .clip(shape)
                    .background(FoxoColors.SurfaceElevated)
                    .border(1.dp, FoxoColors.BorderCtrl, shape)
                    .pointerInput(Unit) {
                        detectTapGestures { /* consume clicks inside popover */ }
                    }
                    .padding(14.dp),
            ) {
                if (title.isNotBlank()) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(bottom = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = title,
                            color = FoxoColors.TextPrimary,
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.weight(1f),
                        )
                        FoxoCloseGhostButton(onClick = { dismissWithAnimation() })
                    }
                }

                LazyColumn(
                    modifier = Modifier.fillMaxWidth(),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    items(
                        items = options,
                        key = { it.first },
                    ) { (key, label) ->
                        val isActive = key == selectedKey
                        val rowInteraction = remember { MutableInteractionSource() }
                        val rowPressed by rowInteraction.collectIsPressedAsState()
                        val rowShape = RoundedCornerShape(10.dp)
                        val rowBg = when {
                            isActive -> FoxoColors.AccentBg
                            rowPressed -> FoxoColors.SurfaceSoft
                            else -> Color.Transparent
                        }

                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .heightIn(min = 42.dp)
                                .foxoPressScale(pressed = rowPressed)
                                .clip(rowShape)
                                .background(rowBg)
                                .clickable(interactionSource = rowInteraction, indication = null) {
                                    dismissWithAnimation { onSelect(key) }
                                }
                                .padding(horizontal = 10.dp, vertical = 8.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            if (isActive) {
                                Box(
                                    modifier = Modifier
                                        .width(3.dp)
                                        .height(16.dp)
                                        .clip(RoundedCornerShape(999.dp))
                                        .background(FoxoColors.Accent),
                                )
                                Spacer(modifier = Modifier.width(8.dp))
                            }
                            Text(
                                text = label,
                                color = if (isActive) FoxoColors.AccentDark else FoxoColors.TextPrimary,
                                fontSize = 13.sp,
                                fontWeight = if (isActive) FontWeight.Bold else FontWeight.Medium,
                                modifier = Modifier.weight(1f),
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                            if (isActive) {
                                Spacer(modifier = Modifier.width(8.dp))
                                Canvas(modifier = Modifier.size(16.dp)) {
                                    drawAnimatedCheckmark(
                                        center = Offset(size.width / 2f, size.height / 2f),
                                        scale = 1.0f,
                                        progress = 1f,
                                        color = FoxoColors.Accent,
                                        strokeWidth = 2.dp.toPx(),
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun FoxoCollapsibleBar(
    title: String,
    subtitle: String,
    badge: String,
    expanded: Boolean,
    onToggle: () -> Unit,
    modifier: Modifier = Modifier,
    content: @Composable ColumnScope.() -> Unit,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()

    val expandP by animateFloatAsState(
        targetValue = if (expanded) 1f else 0f,
        animationSpec = foxoEaseOutSpec(profile.selectionMs, level),
        label = "collapsibleExpand",
    )
    val ep = expandP.coerceIn(0f, 1f)
    val bgCol = if (pressed) {
        FoxoColors.SurfaceSoft
    } else {
        lerp(FoxoColors.CardBg, FoxoColors.SurfaceElevated, ep)
    }
    val borderCol = lerp(FoxoColors.BorderLight, FoxoColors.Accent, ep)
    val shape = RoundedCornerShape(12.dp)

    Column(modifier = modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .foxoPressScale(pressed = pressed)
                .clip(shape)
                .background(bgCol)
                .border((1f + 0.25f * ep).dp, borderCol, shape)
                .clickable(interactionSource = interaction, indication = null) { onToggle() }
                .padding(horizontal = 14.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = title,
                    color = FoxoColors.TextPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.Bold,
                )
                if (subtitle.isNotBlank()) {
                    Spacer(modifier = Modifier.height(2.dp))
                    Text(
                        text = subtitle,
                        color = FoxoColors.TextMuted,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
            if (badge.isNotBlank()) {
                Spacer(modifier = Modifier.width(8.dp))
                FoxoBadgePill(text = badge)
            }
            Spacer(modifier = Modifier.width(8.dp))
            FoxoChevronIcon(
                rotationDeg = 180f * ep,
                color = lerp(FoxoColors.TextMuted, FoxoColors.AccentDark, ep),
            )
        }

        AnimatedVisibility(
            visible = expanded,
            enter = expandVertically(animationSpec = foxoEaseOutSpec(profile.selectionMs, level)) +
                fadeIn(animationSpec = foxoEaseOutSpec(profile.selectionMs, level)),
            exit = shrinkVertically(animationSpec = foxoCloseSpec(160)) +
                fadeOut(animationSpec = foxoCloseSpec(140)),
        ) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(top = 8.dp),
                content = content,
            )
        }
    }
}

@Composable
fun FoxoPresetList(
    presets: List<AiPreset>,
    activeBaseUrl: String,
    activeModel: String,
    onSelect: (AiPreset) -> Unit,
    modifier: Modifier = Modifier,
) {
    val normActiveUrl = activeBaseUrl.trim().trimEnd('/').lowercase()
    val normActiveModel = activeModel.trim().lowercase()

    Column(
        modifier = modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        presets.forEach { preset ->
            val isSelected = preset.baseUrl.trim().trimEnd('/').lowercase() == normActiveUrl &&
                preset.model.trim().lowercase() == normActiveModel
            val interaction = remember { MutableInteractionSource() }
            val pressed by interaction.collectIsPressedAsState()
            val shape = RoundedCornerShape(12.dp)
            val bg = when {
                isSelected -> FoxoColors.SurfaceElevated
                pressed -> FoxoColors.SurfaceSoft
                else -> FoxoColors.CardBg
            }
            val border = if (isSelected) FoxoColors.Accent else FoxoColors.BorderLight
            val host = remember(preset.baseUrl) { compactHostOf(preset.baseUrl) }

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(min = 52.dp)
                    .foxoPressScale(pressed = pressed)
                    .clip(shape)
                    .background(bg)
                    .border(if (isSelected) 1.25.dp else 1.dp, border, shape)
                    .clickable(interactionSource = interaction, indication = null) {
                        onSelect(preset)
                    }
                    .padding(horizontal = 12.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (isSelected) {
                    Box(
                        modifier = Modifier
                            .width(3.dp)
                            .height(24.dp)
                            .clip(RoundedCornerShape(999.dp))
                            .background(FoxoColors.Accent),
                    )
                    Spacer(modifier = Modifier.width(8.dp))
                }

                Column(modifier = Modifier.weight(1f)) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        Text(
                            text = preset.name,
                            color = FoxoColors.TextPrimary,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Bold,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        FoxoBadgePill(
                            text = preset.model,
                            bgColor = FoxoColors.AccentBg,
                            textColor = FoxoColors.AccentDark,
                            borderColor = FoxoColors.AccentBadgeBorder,
                        )
                    }
                    Spacer(modifier = Modifier.height(2.dp))
                    Text(
                        text = host,
                        color = FoxoColors.TextMuted,
                        fontSize = 11.sp,
                        fontWeight = FontWeight.Medium,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }

                if (isSelected) {
                    Spacer(modifier = Modifier.width(8.dp))
                    Canvas(modifier = Modifier.size(18.dp)) {
                        drawAnimatedCheckmark(
                            center = Offset(size.width / 2f, size.height / 2f),
                            scale = 1.0f,
                            progress = 1f,
                            color = FoxoColors.Accent,
                            strokeWidth = 2.dp.toPx(),
                        )
                    }
                }
            }
        }
    }
}

private fun compactHostOf(url: String): String {
    return try {
        val uri = URI(url)
        val host = uri.host.orEmpty()
        val port = if (uri.port > 0) ":${uri.port}" else ""
        val path = uri.path.orEmpty().trimEnd('/')
        if (host.isNotEmpty()) "$host$port$path" else url
    } catch (_: Exception) {
        url
    }
}

// ---------------------------------------------------------------------------
// Pulse Status Dot (PC PulseStatusDot)
// ---------------------------------------------------------------------------

@Composable
fun FoxoPulseStatusDot(
    active: Boolean,
    modifier: Modifier = Modifier,
    activeColor: Color = FoxoColors.Success,
    inactiveColor: Color = Color(0xFFB8AEA8),
) {
    val targetColor = if (active) activeColor else inactiveColor
    val dotColor by animateColorAsState(
        targetValue = targetColor,
        animationSpec = tween(durationMillis = 240),
        label = "pulseDotColor",
    )

    val phase = if (active) {
        val transition = rememberInfiniteTransition(label = "pulseTransition")
        val p by transition.animateFloat(
            initialValue = 0f,
            targetValue = 1f,
            animationSpec = infiniteRepeatable(
                animation = tween(durationMillis = 1650, easing = LinearEasing),
                repeatMode = RepeatMode.Restart,
            ),
            label = "pulsePhase",
        )
        p
    } else {
        0f
    }

    Canvas(modifier = modifier.size(18.dp)) {
        val center = Offset(size.width / 2f, size.height / 2f)
        if (active) {
            val waves = arrayOf(0f to 0.42f, 0.5f to 0.30f)
            for ((offset, baseAlpha) in waves) {
                val wave = (phase + offset) % 1f
                val haloR = (4.dp + 4.4.dp * wave).toPx()
                val alpha = baseAlpha * (1f - wave).pow(1.35f)
                drawCircle(
                    color = dotColor.copy(alpha = alpha.coerceIn(0f, 1f)),
                    radius = haloR,
                    center = center,
                )
            }
        }
        drawCircle(
            color = dotColor,
            radius = 4.dp.toPx(),
            center = center,
        )
    }
}

// ---------------------------------------------------------------------------
// Dialog (PC FoxoMessageDialog)
// ---------------------------------------------------------------------------

@Composable
fun FoxoDialog(
    visible: Boolean,
    title: String,
    message: String,
    confirmText: String,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
    cancelText: String? = null,
    isDanger: Boolean = false,
    content: (@Composable ColumnScope.() -> Unit)? = null,
) {
    if (!visible) return
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val scope = rememberCoroutineScope()
    val risePx = with(LocalDensity.current) { 12.dp.toPx() }
    val dropPx = with(LocalDensity.current) { 10.dp.toPx() }
    val alphaAnim = remember { Animatable(0f) }
    val offsetYAnim = remember { Animatable(risePx) }
    var dismissing by remember { mutableStateOf(false) }

    fun dismissWithAnimation(after: () -> Unit = onDismiss) {
        if (dismissing) return
        dismissing = true
        scope.launch {
            launch { alphaAnim.animateTo(0f, foxoCloseSpec(140)) }
            launch { offsetYAnim.animateTo(dropPx, foxoCloseSpec(140)) }
            delay(145L)
            after()
        }
    }

    LaunchedEffect(Unit) {
        launch { alphaAnim.animateTo(1f, foxoEaseOutSpec(profile.cascadeItemMs, level)) }
        launch { offsetYAnim.animateTo(0f, foxoEaseOutSpec(profile.cascadeItemMs, level)) }
    }

    Dialog(
        onDismissRequest = { dismissWithAnimation() },
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .drawBehind {
                    drawRect(FoxoColors.TextPrimary.copy(alpha = 0.30f * alphaAnim.value.coerceIn(0f, 1f)))
                }
                .pointerInput(Unit) {
                    detectTapGestures(onTap = { dismissWithAnimation() })
                }
                .padding(horizontal = 24.dp),
            contentAlignment = Alignment.Center,
        ) {
            val shape = RoundedCornerShape(18.dp)
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .widthIn(max = 420.dp)
                    .graphicsLayer {
                        alpha = alphaAnim.value
                        translationY = offsetYAnim.value
                    }
                    .clip(shape)
                    .background(FoxoColors.BgWindow)
                    .border(1.dp, FoxoColors.BorderLight, shape)
                    .pointerInput(Unit) {
                        detectTapGestures { /* consume */ }
                    }
                    .padding(18.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Canvas(modifier = Modifier.size(34.dp)) {
                        val center = Offset(size.width / 2f, size.height / 2f)
                        val r = 15.dp.toPx()
                        val bg = if (isDanger) FoxoColors.DangerBg else FoxoColors.AccentBg
                        val bd = if (isDanger) FoxoColors.DangerBorder else FoxoColors.AccentBadgeBorder
                        val fg = if (isDanger) FoxoColors.Danger else FoxoColors.AccentDark
                        drawCircle(color = bg, radius = r, center = center)
                        drawCircle(color = bd, radius = r, center = center, style = Stroke(1.2.dp.toPx()))
                        drawLine(
                            color = fg,
                            start = Offset(center.x, center.y - 5.5.dp.toPx()),
                            end = Offset(center.x, center.y + 1.5.dp.toPx()),
                            strokeWidth = 2.2.dp.toPx(),
                            cap = StrokeCap.Round,
                        )
                        drawCircle(
                            color = fg,
                            radius = 1.4.dp.toPx(),
                            center = Offset(center.x, center.y + 5.4.dp.toPx()),
                        )
                    }

                    Text(
                        text = title,
                        color = FoxoColors.TextPrimary,
                        fontSize = 16.sp,
                        fontWeight = FontWeight.Bold,
                        modifier = Modifier.weight(1f),
                    )
                    FoxoCloseGhostButton(onClick = { dismissWithAnimation() })
                }

                if (message.isNotBlank()) {
                    Text(
                        text = message,
                        color = FoxoColors.TextSecondary,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        lineHeight = 19.sp,
                    )
                }

                if (content != null) {
                    content()
                }

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.End,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    if (!cancelText.isNullOrBlank()) {
                        FoxoSecondaryButton(
                            text = cancelText,
                            onClick = { dismissWithAnimation() },
                            minHeight = 38.dp,
                        )
                        Spacer(modifier = Modifier.width(8.dp))
                    }
                    if (isDanger) {
                        FoxoDangerButton(
                            text = confirmText,
                            onClick = { dismissWithAnimation(onConfirm) },
                            minHeight = 38.dp,
                        )
                    } else {
                        FoxoPrimaryButton(
                            text = confirmText,
                            onClick = { dismissWithAnimation(onConfirm) },
                            minHeight = 38.dp,
                        )
                    }
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Toast (PC FoxoToastPopup)
// ---------------------------------------------------------------------------

enum class FoxoToastTone {
    INFO,
    SUCCESS,
    ERROR,
}

@Immutable
data class FoxoToastMessage(
    val id: Long = System.nanoTime(),
    val text: String,
    val tone: FoxoToastTone = FoxoToastTone.INFO,
)

@Composable
fun FoxoToast(
    message: FoxoToastMessage?,
    onDismiss: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val risePx = with(LocalDensity.current) { 12.dp.toPx() }
    val dropPx = with(LocalDensity.current) { 10.dp.toPx() }

    var displayed by remember { mutableStateOf<FoxoToastMessage?>(null) }
    val alphaAnim = remember { Animatable(0f) }
    val offsetYAnim = remember { Animatable(risePx) }

    LaunchedEffect(message?.id) {
        if (message != null) {
            displayed = message
            alphaAnim.snapTo(0f)
            offsetYAnim.snapTo(risePx)
            launch { alphaAnim.animateTo(1f, foxoEaseOutSpec(profile.cascadeItemMs, level)) }
            launch { offsetYAnim.animateTo(0f, foxoEaseOutSpec(profile.cascadeItemMs, level)) }
            delay(2600L)
            launch { alphaAnim.animateTo(0f, foxoCloseSpec(150)) }
            launch { offsetYAnim.animateTo(dropPx, foxoCloseSpec(150)) }
            delay(160L)
            if (displayed?.id == message.id) {
                displayed = null
                onDismiss()
            }
        } else if (displayed != null) {
            launch { alphaAnim.animateTo(0f, foxoCloseSpec(140)) }
            launch { offsetYAnim.animateTo(dropPx, foxoCloseSpec(140)) }
            delay(150L)
            displayed = null
        }
    }

    val current = displayed ?: return
    val accentColor = when (current.tone) {
        FoxoToastTone.SUCCESS -> FoxoColors.Success
        FoxoToastTone.ERROR -> FoxoColors.Danger
        FoxoToastTone.INFO -> FoxoColors.Accent
    }
    val shape = RoundedCornerShape(14.dp)

    Box(
        modifier = modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 12.dp),
        contentAlignment = Alignment.BottomCenter,
    ) {
        Row(
            modifier = Modifier
                .widthIn(max = 460.dp)
                .graphicsLayer {
                    alpha = alphaAnim.value
                    translationY = offsetYAnim.value
                }
                .clip(shape)
                .background(FoxoColors.SurfaceElevated)
                .border(1.dp, FoxoColors.BorderCtrl, shape)
                .clickable(
                    interactionSource = remember { MutableInteractionSource() },
                    indication = null,
                ) { onDismiss() }
                .padding(horizontal = 14.dp, vertical = 11.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Box(
                modifier = Modifier
                    .width(3.5.dp)
                    .height(22.dp)
                    .clip(RoundedCornerShape(999.dp))
                    .background(accentColor),
            )
            Text(
                text = current.text,
                color = FoxoColors.TextPrimary,
                fontSize = 13.sp,
                fontWeight = FontWeight.Bold,
                lineHeight = 18.sp,
                modifier = Modifier.weight(1f, fill = false),
            )
        }
    }
}

// ---------------------------------------------------------------------------
// Shared Small Primitives (Chevron, Close Button, Setting Rows)
// ---------------------------------------------------------------------------

@Composable
fun FoxoChevronIcon(
    rotationDeg: Float,
    color: Color,
    modifier: Modifier = Modifier,
) {
    Canvas(modifier = modifier.size(16.dp)) {
        rotate(degrees = rotationDeg) {
            val cx = size.width / 2f
            val cy = size.height / 2f
            val path = Path().apply {
                moveTo(cx - 4.dp.toPx(), cy - 2.dp.toPx())
                lineTo(cx, cy + 2.dp.toPx())
                lineTo(cx + 4.dp.toPx(), cy - 2.dp.toPx())
            }
            drawPath(
                path = path,
                color = color,
                style = Stroke(width = 1.7.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round),
            )
        }
    }
}

@Composable
fun FoxoCloseGhostButton(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    Box(
        modifier = modifier
            .size(30.dp)
            .foxoPressScale(pressed = pressed, compact = true)
            .clip(RoundedCornerShape(8.dp))
            .background(if (pressed) FoxoColors.DangerBg else Color.Transparent)
            .clickable(interactionSource = interaction, indication = null) { onClick() },
        contentAlignment = Alignment.Center,
    ) {
        Canvas(modifier = Modifier.size(12.dp)) {
            val fg = if (pressed) FoxoColors.Danger else FoxoColors.TextSecondary
            val sw = 1.7.dp.toPx()
            val pad = 1.5.dp.toPx()
            drawLine(fg, Offset(pad, pad), Offset(size.width - pad, size.height - pad), sw, StrokeCap.Round)
            drawLine(fg, Offset(size.width - pad, pad), Offset(pad, size.height - pad), sw, StrokeCap.Round)
        }
    }
}

@Composable
fun FoxoSettingToggleRow(
    title: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
    modifier: Modifier = Modifier,
    description: String? = null,
    enabled: Boolean = true,
) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val shape = RoundedCornerShape(10.dp)

    Row(
        modifier = modifier
            .fillMaxWidth()
            .foxoPressScale(pressed = pressed && enabled)
            .clip(shape)
            .background(if (pressed && enabled) FoxoColors.SurfaceSoft else Color.Transparent)
            .clickable(
                interactionSource = interaction,
                indication = null,
                enabled = enabled,
            ) { onCheckedChange(!checked) }
            .padding(vertical = 6.dp, horizontal = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                color = if (enabled) FoxoColors.TextPrimary else FoxoColors.TextMuted,
                fontSize = 14.sp,
                fontWeight = FontWeight.Bold,
            )
            if (!description.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(2.dp))
                Text(
                    text = description,
                    color = FoxoColors.TextMuted,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Medium,
                    lineHeight = 16.sp,
                )
            }
        }
        Spacer(modifier = Modifier.width(12.dp))
        FoxoToggleSwitch(
            checked = checked,
            onCheckedChange = onCheckedChange,
            enabled = enabled,
        )
    }
}

@Composable
fun FoxoSliderHeader(
    title: String,
    valueText: String,
    modifier: Modifier = Modifier,
    description: String? = null,
) {
    Column(modifier = modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = title,
                color = FoxoColors.TextPrimary,
                fontSize = 14.sp,
                fontWeight = FontWeight.Bold,
                modifier = Modifier.weight(1f),
            )
            FoxoBadgePill(
                text = valueText,
                bgColor = FoxoColors.AccentBg,
                textColor = FoxoColors.AccentDark,
                borderColor = FoxoColors.AccentBadgeBorder,
            )
        }
        if (!description.isNullOrBlank()) {
            Spacer(modifier = Modifier.height(2.dp))
            Text(
                text = description,
                color = FoxoColors.TextMuted,
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
                lineHeight = 16.sp,
            )
        }
    }
}

@Composable
fun FoxoHorizontalDivider(modifier: Modifier = Modifier) {
    Box(
        modifier = modifier
            .fillMaxWidth()
            .height(1.dp)
            .background(FoxoColors.BorderLight),
    )
}
