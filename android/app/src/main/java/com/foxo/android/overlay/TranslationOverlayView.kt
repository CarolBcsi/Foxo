package com.foxo.android.overlay

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.hardware.input.InputManager
import android.os.Build
import android.text.Layout
import android.text.StaticLayout
import android.text.TextPaint
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.MotionLevel
import com.foxo.android.ocr.TextAlign
import com.foxo.android.pipeline.OverlayRenderItem
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Pure-Kotlin helper enforcing Android 12+ (API 31+) touch pass-through opacity limits.
 */
object OverlayTouchPolicy {
    const val DEFAULT_MAX_OBSCURING_OPACITY: Float = 0.80f
    const val SAFETY_MARGIN: Float = 0.01f
    const val MIN_WINDOW_ALPHA: Float = 0.10f

    fun computeSafeWindowAlpha(
        opacityPercent: Int,
        maxObscuringOpacity: Float = DEFAULT_MAX_OBSCURING_OPACITY,
    ): Float {
        val requested = opacityPercent.coerceIn(30, 100) / 100f
        val safeCap = (maxObscuringOpacity.coerceIn(MIN_WINDOW_ALPHA, 1.0f) - SAFETY_MARGIN)
            .coerceAtLeast(MIN_WINDOW_ALPHA)
        return minOf(requested, safeCap)
    }

    fun resolveMaxObscuringOpacity(context: Context): Float {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            val inputManager = context.getSystemService(InputManager::class.java)
            if (inputManager != null) {
                return inputManager.maximumObscuringOpacityForTouch
            }
        }
        return DEFAULT_MAX_OBSCURING_OPACITY
    }

    fun fadeDurationMs(motionLevel: MotionLevel): Long = when (motionLevel) {
        MotionLevel.PERFORMANCE -> 0L
        MotionLevel.BALANCED -> 90L
        MotionLevel.COMFORT -> 130L
    }
}

/**
 * Fullscreen click-through canvas overlay rendering translated blocks in place.
 * Matches PC Foxo adaptive background sampling, binary-search font fitting,
 * alignment anchoring, and in-place reuse to eliminate flicker.
 */
class TranslationOverlayView(context: Context) : View(context) {

    private data class RenderedBox(
        val sourceX1: Float,
        val sourceY1: Float,
        val sourceX2: Float,
        val sourceY2: Float,
        val text: String,
        val drawRect: RectF,
        val textOffsetX: Float,
        val textOffsetY: Float,
        val layout: StaticLayout,
        val bgColor: Int,
        val fgColor: Int,
        val borderColor: Int,
        val isDarkBg: Boolean,
        val showBorder: Boolean,
        val radiusPx: Float,
        val fadeStartMs: Long,
        val fadeDurationMs: Long,
        var currentAlpha: Float,
    )

    private val density: Float = resources.displayMetrics.density

    private val bgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.FILL
    }
    private val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeWidth = max(1f, density)
    }

    private var renderedBoxes: List<RenderedBox> = emptyList()
    private var lastItems: List<OverlayRenderItem> = emptyList()
    private var currentSettings: FoxoSettings = FoxoSettings()

    init {
        setWillNotDraw(false)
        importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
    }

    fun createWindowLayoutParams(settings: FoxoSettings): WindowManager.LayoutParams {
        val maxTouchAlpha = OverlayTouchPolicy.resolveMaxObscuringOpacity(context)
        val safeAlpha = OverlayTouchPolicy.computeSafeWindowAlpha(
            opacityPercent = settings.opacityPercent,
            maxObscuringOpacity = maxTouchAlpha,
        )
        return WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            android.graphics.PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            alpha = safeAlpha
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                layoutInDisplayCutoutMode =
                    WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
            }
        }
    }

    fun applyAlphaToLayoutParams(
        params: WindowManager.LayoutParams,
        settings: FoxoSettings,
    ): Boolean {
        val maxTouchAlpha = OverlayTouchPolicy.resolveMaxObscuringOpacity(context)
        val safeAlpha = OverlayTouchPolicy.computeSafeWindowAlpha(
            opacityPercent = settings.opacityPercent,
            maxObscuringOpacity = maxTouchAlpha,
        )
        if (abs(params.alpha - safeAlpha) > 0.001f) {
            params.alpha = safeAlpha
            return true
        }
        return false
    }

    fun updateSettings(settings: FoxoSettings) {
        currentSettings = settings.clamped()
        if (lastItems.isNotEmpty()) {
            setItems(lastItems, currentSettings)
        }
    }

    fun setItems(items: List<OverlayRenderItem>, settings: FoxoSettings) {
        currentSettings = settings.clamped()
        lastItems = items
        if (items.isEmpty()) {
            renderedBoxes = emptyList()
            invalidate()
            return
        }

        val nowMs = android.os.SystemClock.uptimeMillis()
        val fadeDuration = OverlayTouchPolicy.fadeDurationMs(currentSettings.motionLevel)
        val previousPool = renderedBoxes.toMutableList()
        val nextBoxes = ArrayList<RenderedBox>(items.size)
        val placedRects = ArrayList<RectF>(items.size)

        val canvasW = if (width > 0) width.toFloat() else resources.displayMetrics.widthPixels.toFloat()
        val canvasH = if (height > 0) height.toFloat() else resources.displayMetrics.heightPixels.toFloat()

        for (item in items) {
            val text = item.translatedText.trim()
            if (text.isEmpty()) continue

            val reused = takeMatchingPrevious(previousPool, item, text)
            val built = buildRenderedBox(
                item = item,
                text = text,
                settings = currentSettings,
                canvasW = canvasW,
                canvasH = canvasH,
                placedRects = placedRects,
                reusedAlpha = reused?.currentAlpha,
                nowMs = nowMs,
                fadeDurationMs = fadeDuration,
            )
            placedRects.add(built.drawRect)
            nextBoxes.add(built)
        }

        renderedBoxes = nextBoxes
        invalidate()
    }

    fun clearItems() {
        lastItems = emptyList()
        renderedBoxes = emptyList()
        invalidate()
    }

    fun hasItems(): Boolean = renderedBoxes.isNotEmpty()

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        super.onSizeChanged(w, h, oldw, oldh)
        if (w > 0 && h > 0 && (w != oldw || h != oldh) && lastItems.isNotEmpty()) {
            setItems(lastItems, currentSettings)
        }
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        if (renderedBoxes.isEmpty()) return

        val nowMs = android.os.SystemClock.uptimeMillis()
        var needsMoreFrames = false

        for (box in renderedBoxes) {
            val alphaFraction = if (box.currentAlpha >= 0.999f || box.fadeDurationMs <= 0L) {
                box.currentAlpha = 1f
                1f
            } else {
                val elapsed = (nowMs - box.fadeStartMs).coerceAtLeast(0L)
                val t = (elapsed.toFloat() / box.fadeDurationMs.toFloat()).coerceIn(0f, 1f)
                val eased = easeOutCubic(t)
                box.currentAlpha = eased
                if (t < 1f) {
                    needsMoreFrames = true
                }
                eased
            }

            if (alphaFraction <= 0.005f) continue

            val bgAlpha = (255f * alphaFraction).roundToInt().coerceIn(0, 255)
            bgPaint.color = withAlpha(box.bgColor, bgAlpha)
            val r = min(box.radiusPx, min(box.drawRect.width(), box.drawRect.height()) / 2f)
            canvas.drawRoundRect(box.drawRect, r, r, bgPaint)

            if (box.showBorder) {
                val baseBorderAlpha = Color.alpha(box.borderColor)
                borderPaint.color = withAlpha(
                    box.borderColor,
                    (baseBorderAlpha * alphaFraction).roundToInt().coerceIn(0, 255),
                )
                val inset = borderPaint.strokeWidth * 0.5f
                canvas.drawRoundRect(
                    box.drawRect.left + inset,
                    box.drawRect.top + inset,
                    box.drawRect.right - inset,
                    box.drawRect.bottom - inset,
                    max(0f, r - inset),
                    max(0f, r - inset),
                    borderPaint,
                )
            }

            canvas.save()
            canvas.clipRect(box.drawRect)
            canvas.translate(box.textOffsetX, box.textOffsetY)

            if (box.isDarkBg) {
                val shadowAlpha = (70f * alphaFraction).roundToInt().coerceIn(0, 255)
                box.layout.paint.color = Color.argb(shadowAlpha, 0, 0, 0)
                canvas.save()
                canvas.translate(0f, max(1f, density * 0.75f))
                box.layout.draw(canvas)
                canvas.restore()
            }
            box.layout.paint.color = withAlpha(box.fgColor, bgAlpha)
            box.layout.draw(canvas)
            canvas.restore()
        }

        if (needsMoreFrames) {
            postInvalidateOnAnimation()
        }
    }

    private fun takeMatchingPrevious(
        pool: MutableList<RenderedBox>,
        item: OverlayRenderItem,
        text: String,
    ): RenderedBox? {
        val tolerancePx = IN_PLACE_TOLERANCE_PX
        var bestIdx = -1
        var bestScore = Float.MAX_VALUE

        for (i in pool.indices) {
            val prev = pool[i]
            val dx = abs(prev.sourceX1 - item.x1)
            val dy = abs(prev.sourceY1 - item.y1)
            val sameText = prev.text == text
            if (sameText && dx <= tolerancePx * 2.5f && dy <= tolerancePx * 2.5f) {
                val score = dx + dy
                if (score < bestScore) {
                    bestScore = score
                    bestIdx = i
                }
            } else if (dx <= tolerancePx && dy <= tolerancePx) {
                val prevH = (prev.sourceY2 - prev.sourceY1).coerceAtLeast(1f)
                val nextH = (item.y2 - item.y1).coerceAtLeast(1f)
                if (abs(prevH - nextH) <= tolerancePx) {
                    val score = dx + dy + 24f
                    if (score < bestScore) {
                        bestScore = score
                        bestIdx = i
                    }
                }
            }
        }
        return if (bestIdx >= 0) pool.removeAt(bestIdx) else null
    }

    private fun buildRenderedBox(
        item: OverlayRenderItem,
        text: String,
        settings: FoxoSettings,
        canvasW: Float,
        canvasH: Float,
        placedRects: List<RectF>,
        reusedAlpha: Float?,
        nowMs: Long,
        fadeDurationMs: Long,
    ): RenderedBox {
        val x1 = item.x1
        val y1 = item.y1
        val bboxW = (item.x2 - item.x1).coerceAtLeast(1f)
        val bboxH = (item.y2 - item.y1).coerceAtLeast(1f)

        val minFontPx = spToPx(MIN_FONT_SP)
        val maxFontPx = spToPx(MAX_FONT_SP)

        var isMultiline = item.lineCount >= 2 ||
            text.contains('\n') ||
            (bboxH > 44f * density && text.length > 14)

        val origLineH = when {
            item.lineHeight > 0f -> item.lineHeight.coerceAtLeast(minFontPx)
            isMultiline -> {
                val estLines = max(2, if (item.lineCount >= 2) item.lineCount else (bboxH / (20f * density)).roundToInt())
                (bboxH / estLines.toFloat()).coerceIn(minFontPx, maxFontPx)
            }
            else -> bboxH.coerceIn(minFontPx, maxFontPx)
        }

        val baseFontPx = (origLineH * 0.80f).coerceIn(minFontPx, maxFontPx)
        val effPadX = min(8f * density, max(2f * density, origLineH * 0.14f))
        val effPadY = min(4f * density, max(1f * density, origLineH * 0.06f))
        val hOverhead = effPadX * 2f
        val vOverhead = effPadY * 2f

        val layoutAlign = when (item.align) {
            TextAlign.CENTER -> Layout.Alignment.ALIGN_CENTER
            TextAlign.RIGHT -> Layout.Alignment.ALIGN_OPPOSITE
            TextAlign.LEFT -> Layout.Alignment.ALIGN_NORMAL
        }

        val maxBoxW = min(canvasW - 8f * density, 1600f * density).coerceAtLeast(48f * density)
        val minBoxW = 24f * density

        var fittedFontPx = baseFontPx
        var finalW: Float
        var finalH: Float
        var finalLayout: StaticLayout

        val measurePaint = TextPaint(Paint.ANTI_ALIAS_FLAG or Paint.SUBPIXEL_TEXT_FLAG).apply {
            typeface = Typeface.DEFAULT_BOLD
            textSize = fittedFontPx
        }

        if (!isMultiline) {
            val coverW = bboxW + hOverhead
            val minSinglePx = max(minFontPx, baseFontPx * 0.58f)
            var singleTextW = measurePaint.measureText(text)
            if (singleTextW + hOverhead > coverW && fittedFontPx > minSinglePx) {
                var lo = minSinglePx
                var hi = fittedFontPx
                var bestPx = minSinglePx
                repeat(10) {
                    val mid = (lo + hi) * 0.5f
                    measurePaint.textSize = mid
                    val wMid = measurePaint.measureText(text)
                    if (wMid + hOverhead <= coverW) {
                        bestPx = mid
                        lo = mid
                    } else {
                        hi = mid
                    }
                }
                fittedFontPx = bestPx
                measurePaint.textSize = fittedFontPx
                singleTextW = measurePaint.measureText(text)
            }

            if (singleTextW + hOverhead > coverW * 1.28f && text.length > 8 && bboxW >= 44f * density) {
                isMultiline = true
            }
        }

        if (!isMultiline) {
            measurePaint.textSize = fittedFontPx
            val singleTextW = measurePaint.measureText(text)
            val coverW = bboxW + hOverhead
            finalW = min(maxBoxW, max(minBoxW, max(coverW, singleTextW + hOverhead + 2f * density)))
            val availW = max(1, (finalW - hOverhead).roundToInt())
            finalLayout = buildStaticLayout(text, measurePaint, availW, layoutAlign)
            finalH = max(bboxH + vOverhead, finalLayout.height + vOverhead)
        } else {
            val coverW = bboxW + hOverhead
            val coverH = bboxH + vOverhead
            val minWrapW = max(minBoxW, baseFontPx * 2.4f + hOverhead)
            var targetW = min(maxBoxW, max(coverW, minWrapW))

            fun measureHeight(px: Float, boxW: Float): Int {
                measurePaint.textSize = px
                val avail = max(16, (boxW - hOverhead).roundToInt())
                return buildStaticLayout(text, measurePaint, avail, layoutAlign).height
            }

            var reqH = measureHeight(fittedFontPx, targetW) + vOverhead
            if (reqH > coverH + 4f * density && fittedFontPx > minFontPx) {
                var lo = minFontPx
                var hi = fittedFontPx
                var bestPx = minFontPx
                repeat(10) {
                    val mid = (lo + hi) * 0.5f
                    val hMid = measureHeight(mid, targetW) + vOverhead
                    if (hMid <= coverH + 4f * density) {
                        bestPx = mid
                        lo = mid
                    } else {
                        hi = mid
                    }
                }
                fittedFontPx = bestPx
                reqH = measureHeight(fittedFontPx, targetW) + vOverhead
            }

            if (reqH > coverH + 4f * density) {
                val maxExtra = min(48f * density, max(12f * density, bboxW * 0.25f))
                val expandedW = min(maxBoxW, targetW + maxExtra)
                if (expandedW > targetW) {
                    val expH = measureHeight(fittedFontPx, expandedW) + vOverhead
                    if (expH < reqH) {
                        targetW = expandedW
                        reqH = expH
                    }
                }
            }

            measurePaint.textSize = fittedFontPx
            val availW = max(1, (targetW - hOverhead).roundToInt())
            finalLayout = buildStaticLayout(text, measurePaint, availW, layoutAlign)
            finalW = min(maxBoxW, targetW)
            finalH = max(coverH, finalLayout.height + vOverhead)
        }

        var drawX = when (item.align) {
            TextAlign.CENTER -> {
                val cx = if (item.anchorCx > 0f) item.anchorCx else (item.x1 + item.x2) * 0.5f
                cx - finalW * 0.5f
            }
            TextAlign.RIGHT -> item.x2 + effPadX * 0.5f - finalW
            TextAlign.LEFT -> x1 - effPadX * 0.5f
        }

        var drawY = if (isMultiline && finalH > bboxH + 8f * density) {
            y1 - effPadY * 0.5f
        } else {
            y1 + (bboxH - finalH) * 0.5f
        }

        val margin = 4f * density
        if (canvasW > 0f) {
            if (drawX + finalW > canvasW - margin) {
                drawX = max(margin, canvasW - finalW - margin)
            }
            drawX = max(margin, drawX)
        }
        if (canvasH > 0f) {
            if (drawY + finalH > canvasH - margin) {
                drawY = max(margin, canvasH - finalH - margin)
            }
            drawY = max(margin, drawY)
        }

        val candidate = RectF(drawX, drawY, drawX + finalW, drawY + finalH)
        if (overlapsAny(candidate, placedRects)) {
            val shifted = findNonOverlappingPos(candidate, placedRects, canvasW, canvasH, margin)
            drawX = shifted.left
            drawY = shifted.top
        }

        val drawRect = RectF(drawX, drawY, drawX + finalW, drawY + finalH)
        val textOffsetX = drawRect.left + effPadX
        val textOffsetY = drawRect.top + ((drawRect.height() - finalLayout.height) * 0.5f).coerceAtLeast(effPadY * 0.5f)

        val bgColor: Int
        val fgColor: Int
        val borderColor: Int
        val isDarkBg: Boolean
        if (settings.adaptiveOverlayColor) {
            val bgRgb = item.style.bgRgb
            bgColor = Color.rgb(Color.red(bgRgb), Color.green(bgRgb), Color.blue(bgRgb))
            fgColor = parseColorSafe(item.style.fgHex, Color.parseColor("#F8FAFC"))
            val bRgb = item.style.borderRgb
            borderColor = Color.argb(120, Color.red(bRgb), Color.green(bRgb), Color.blue(bRgb))
            val lum = 0.299 * Color.red(bgRgb) + 0.587 * Color.green(bgRgb) + 0.114 * Color.blue(bgRgb)
            isDarkBg = lum < 145.0
        } else {
            bgColor = Color.rgb(26, 34, 52)
            fgColor = Color.WHITE
            borderColor = Color.argb(90, 255, 255, 255)
            isDarkBg = true
        }
        measurePaint.color = fgColor

        val initialAlpha = when {
            reusedAlpha != null -> reusedAlpha.coerceIn(0f, 1f)
            fadeDurationMs <= 0L -> 1f
            else -> 0f
        }
        val effectiveFadeStart = if (reusedAlpha != null && reusedAlpha < 1f && fadeDurationMs > 0L) {
            nowMs - (reusedAlpha * fadeDurationMs).toLong()
        } else {
            nowMs
        }

        return RenderedBox(
            sourceX1 = item.x1,
            sourceY1 = item.y1,
            sourceX2 = item.x2,
            sourceY2 = item.y2,
            text = text,
            drawRect = drawRect,
            textOffsetX = textOffsetX,
            textOffsetY = textOffsetY,
            layout = finalLayout,
            bgColor = bgColor,
            fgColor = fgColor,
            borderColor = borderColor,
            isDarkBg = isDarkBg,
            showBorder = settings.showBorder,
            radiusPx = settings.borderRadiusDp * density,
            fadeStartMs = effectiveFadeStart,
            fadeDurationMs = fadeDurationMs,
            currentAlpha = initialAlpha,
        )
    }

    private fun buildStaticLayout(
        text: String,
        paint: TextPaint,
        widthPx: Int,
        alignment: Layout.Alignment,
    ): StaticLayout {
        return StaticLayout.Builder.obtain(text, 0, text.length, paint, widthPx)
            .setAlignment(alignment)
            .setIncludePad(false)
            .setLineSpacing(0f, 1.08f)
            .build()
    }

    private fun overlapsAny(rect: RectF, existing: List<RectF>): Boolean {
        val gap = 2f * density
        for (other in existing) {
            val ix = min(rect.right, other.right + gap) - max(rect.left, other.left - gap)
            val iy = min(rect.bottom, other.bottom + gap) - max(rect.top, other.top - gap)
            if (ix > 4f * density && iy > 3f * density) {
                return true
            }
        }
        return false
    }

    private fun findNonOverlappingPos(
        rect: RectF,
        existing: List<RectF>,
        canvasW: Float,
        canvasH: Float,
        margin: Float,
    ): RectF {
        val w = rect.width()
        val h = rect.height()
        val step = max(2f, 2f * density)
        val maxDy = min(24f * density, max(8f * density, h))
        val limitY = if (canvasH <= 0f) maxDy else min(maxDy, max(0f, canvasH - margin - rect.bottom))

        var offset = step
        while (offset <= limitY) {
            val test = RectF(rect.left, rect.top + offset, rect.left + w, rect.top + offset + h)
            if (!overlapsAny(test, existing)) return test
            offset += step
        }

        val maxDx = min(24f * density, max(8f * density, w / 3f))
        offset = step
        while (offset <= maxDx) {
            if (canvasW <= 0f || rect.right + offset <= canvasW - margin) {
                val test = RectF(rect.left + offset, rect.top, rect.right + offset, rect.bottom)
                if (!overlapsAny(test, existing)) return test
            }
            if (rect.left - offset >= margin) {
                val test = RectF(rect.left - offset, rect.top, rect.right - offset, rect.bottom)
                if (!overlapsAny(test, existing)) return test
            }
            offset += step
        }
        return rect
    }

    private fun spToPx(sp: Float): Float =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, sp, resources.displayMetrics)

    private fun parseColorSafe(hex: String, fallback: Int): Int {
        return try {
            Color.parseColor(hex)
        } catch (_: Exception) {
            fallback
        }
    }

    private fun withAlpha(color: Int, alpha: Int): Int {
        return (alpha.coerceIn(0, 255) shl 24) or (color and 0x00FFFFFF)
    }

    private fun easeOutCubic(t: Float): Float {
        val inv = 1f - t.coerceIn(0f, 1f)
        return 1f - inv * inv * inv
    }

    companion object {
        private const val MIN_FONT_SP = 9f
        private const val MAX_FONT_SP = 28f
        private const val IN_PLACE_TOLERANCE_PX = 12f
    }
}
