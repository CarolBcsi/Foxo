package com.foxo.android.overlay

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.PixelFormat
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.view.animation.DecelerateInterpolator
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import com.foxo.android.config.MotionLevel
import com.foxo.android.config.RegionRect
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Fullscreen warm-scrim overlay allowing the user to draw or resize a normalized [RegionRect].
 */
class RegionSelectorOverlay(
    private val context: Context,
    private val windowManager: WindowManager,
) {
    private val density: Float = context.resources.displayMetrics.density
    private var rootView: View? = null

    fun show(
        initial: RegionRect,
        language: String,
        motionLevel: MotionLevel,
        onConfirm: (RegionRect) -> Unit,
        onCancel: () -> Unit,
    ) {
        dismiss()

        val isEn = language.startsWith("en", ignoreCase = true)
        val container = FrameLayout(context)
        val canvasView = RegionDrawCanvasView(context, initial.normalized())
        container.addView(
            canvasView,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT,
            ),
        )

        // Top hint pill
        val hintPill = TextView(context).apply {
            text = if (isEn) "Drag to select translation region" else "拖动框选或调整翻译区域"
            setTextColor(COLOR_TEXT_PRIMARY)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
            typeface = Typeface.DEFAULT_BOLD
            val hPad = (16f * density).roundToInt()
            val vPad = (8f * density).roundToInt()
            setPadding(hPad, vPad, hPad, vPad)
            background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 20f * density
                setColor(COLOR_BG_WINDOW)
                setStroke((1f * density).roundToInt().coerceAtLeast(1), COLOR_BORDER_LIGHT)
            }
            elevation = 6f * density
        }
        container.addView(
            hintPill,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT,
                FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.TOP or Gravity.CENTER_HORIZONTAL,
            ).apply {
                topMargin = (44f * density).roundToInt()
            },
        )

        // Bottom warm-porcelain floating action bar
        val actionBar = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            val padH = (10f * density).roundToInt()
            val padV = (8f * density).roundToInt()
            setPadding(padH, padV, padH, padV)
            background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 18f * density
                setColor(COLOR_BG_WINDOW)
                setStroke((1f * density).roundToInt().coerceAtLeast(1), COLOR_BORDER_LIGHT)
            }
            elevation = 8f * density
        }

        val cancelBtn = TextView(context).apply {
            text = if (isEn) "Cancel" else "取消"
            gravity = Gravity.CENTER
            setTextColor(COLOR_TEXT_PRIMARY)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 14f)
            typeface = Typeface.DEFAULT_BOLD
            val hPad = (20f * density).roundToInt()
            val vPad = (10f * density).roundToInt()
            setPadding(hPad, vPad, hPad, vPad)
            background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 12f * density
                setColor(COLOR_CARD_BG)
                setStroke((1f * density).roundToInt().coerceAtLeast(1), COLOR_BORDER_CTRL)
            }
            setOnClickListener {
                dismiss()
                onCancel()
            }
        }
        actionBar.addView(
            cancelBtn,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT,
            ).apply {
                marginEnd = (10f * density).roundToInt()
            },
        )

        val confirmBtn = TextView(context).apply {
            text = if (isEn) "Confirm Region" else "确认选区"
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 14f)
            typeface = Typeface.DEFAULT_BOLD
            val hPad = (22f * density).roundToInt()
            val vPad = (10f * density).roundToInt()
            setPadding(hPad, vPad, hPad, vPad)
            background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 12f * density
                setColor(COLOR_ACCENT)
            }
            setOnClickListener {
                val result = canvasView.toNormalizedRegionRect()
                dismiss()
                onConfirm(result)
            }
        }
        actionBar.addView(confirmBtn)

        container.addView(
            actionBar,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT,
                FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL,
            ).apply {
                bottomMargin = (36f * density).roundToInt()
            },
        )

        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                layoutInDisplayCutoutMode =
                    WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
            }
        }

        try {
            if (motionLevel != MotionLevel.PERFORMANCE) {
                container.alpha = 0f
            }
            windowManager.addView(container, params)
            rootView = container
            if (motionLevel != MotionLevel.PERFORMANCE) {
                val dur = if (motionLevel == MotionLevel.COMFORT) 160L else 110L
                container.animate()
                    .alpha(1f)
                    .setDuration(dur)
                    .setInterpolator(DecelerateInterpolator())
                    .start()
            }
        } catch (_: Exception) {
            rootView = null
        }
    }

    fun dismiss() {
        val view = rootView ?: return
        rootView = null
        try {
            windowManager.removeViewImmediate(view)
        } catch (_: Exception) {
            try {
                windowManager.removeView(view)
            } catch (_: Exception) {
            }
        }
    }

    fun isShowing(): Boolean = rootView != null

    private enum class DragMode {
        NONE,
        CREATE,
        MOVE,
        RESIZE_TL,
        RESIZE_TR,
        RESIZE_BL,
        RESIZE_BR,
    }

    private inner class RegionDrawCanvasView(
        context: Context,
        private val initialNormalized: RegionRect,
    ) : View(context) {

        private val scrimPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
            color = Color.argb(126, 29, 23, 20)
        }
        private val glowPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            color = Color.argb(64, 255, 149, 0)
            strokeWidth = 6f * density
        }
        private val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            color = COLOR_ACCENT
            strokeWidth = 2f * density
        }
        private val cornerBracketPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            color = COLOR_ACCENT_LIGHT
            strokeWidth = 3f * density
            strokeCap = Paint.Cap.SQUARE
        }
        private val handleFillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
            color = COLOR_BG_WINDOW
        }
        private val handleStrokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            color = COLOR_ACCENT
            strokeWidth = 2f * density
        }
        private val pillBgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
            color = COLOR_BG_WINDOW
        }
        private val pillBorderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            color = COLOR_ACCENT
            strokeWidth = max(1f, 1.2f * density)
        }
        private val pillTextPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = COLOR_TEXT_PRIMARY
            textSize = 11.5f * resources.displayMetrics.scaledDensity
            typeface = Typeface.DEFAULT_BOLD
            textAlign = Paint.Align.CENTER
        }

        private val selectionRect = RectF()
        private val minBoxW = 48f * density
        private val minBoxH = 36f * density
        private val handleHitRadius = 26f * density
        private val handleDrawRadius = 6f * density

        private var initialized = false
        private var dragMode = DragMode.NONE
        private var anchorX = 0f
        private var anchorY = 0f
        private var lastTouchX = 0f
        private var lastTouchY = 0f

        override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
            super.onSizeChanged(w, h, oldw, oldh)
            if (w > 0 && h > 0 && !initialized) {
                selectionRect.set(
                    initialNormalized.left * w,
                    initialNormalized.top * h,
                    initialNormalized.right * w,
                    initialNormalized.bottom * h,
                )
                ensureMinimumSize(w.toFloat(), h.toFloat())
                initialized = true
                invalidate()
            }
        }

        fun toNormalizedRegionRect(): RegionRect {
            val w = width.toFloat().coerceAtLeast(1f)
            val h = height.toFloat().coerceAtLeast(1f)
            return RegionRect(
                left = (selectionRect.left / w).coerceIn(0f, 1f),
                top = (selectionRect.top / h).coerceIn(0f, 1f),
                right = (selectionRect.right / w).coerceIn(0f, 1f),
                bottom = (selectionRect.bottom / h).coerceIn(0f, 1f),
            ).normalized()
        }

        override fun onTouchEvent(event: MotionEvent): Boolean {
            val w = width.toFloat().coerceAtLeast(1f)
            val h = height.toFloat().coerceAtLeast(1f)
            val x = event.x.coerceIn(0f, w)
            val y = event.y.coerceIn(0f, h)

            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    dragMode = hitTest(x, y)
                    anchorX = x
                    anchorY = y
                    lastTouchX = x
                    lastTouchY = y
                    if (dragMode == DragMode.CREATE) {
                        selectionRect.set(x, y, x, y)
                    }
                    invalidate()
                    return true
                }
                MotionEvent.ACTION_MOVE -> {
                    when (dragMode) {
                        DragMode.CREATE -> {
                            selectionRect.set(
                                min(anchorX, x),
                                min(anchorY, y),
                                max(anchorX, x),
                                max(anchorY, y),
                            )
                        }
                        DragMode.MOVE -> {
                            val dx = x - lastTouchX
                            val dy = y - lastTouchY
                            val boxW = selectionRect.width()
                            val boxH = selectionRect.height()
                            val nextLeft = (selectionRect.left + dx).coerceIn(0f, max(0f, w - boxW))
                            val nextTop = (selectionRect.top + dy).coerceIn(0f, max(0f, h - boxH))
                            selectionRect.set(nextLeft, nextTop, nextLeft + boxW, nextTop + boxH)
                        }
                        DragMode.RESIZE_TL -> {
                            selectionRect.left = x.coerceIn(0f, selectionRect.right - minBoxW)
                            selectionRect.top = y.coerceIn(0f, selectionRect.bottom - minBoxH)
                        }
                        DragMode.RESIZE_TR -> {
                            selectionRect.right = x.coerceIn(selectionRect.left + minBoxW, w)
                            selectionRect.top = y.coerceIn(0f, selectionRect.bottom - minBoxH)
                        }
                        DragMode.RESIZE_BL -> {
                            selectionRect.left = x.coerceIn(0f, selectionRect.right - minBoxW)
                            selectionRect.bottom = y.coerceIn(selectionRect.top + minBoxH, h)
                        }
                        DragMode.RESIZE_BR -> {
                            selectionRect.right = x.coerceIn(selectionRect.left + minBoxW, w)
                            selectionRect.bottom = y.coerceIn(selectionRect.top + minBoxH, h)
                        }
                        DragMode.NONE -> Unit
                    }
                    lastTouchX = x
                    lastTouchY = y
                    invalidate()
                    return true
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    ensureMinimumSize(w, h)
                    dragMode = DragMode.NONE
                    invalidate()
                    return true
                }
            }
            return super.onTouchEvent(event)
        }

        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            val w = width.toFloat()
            val h = height.toFloat()
            if (w <= 0f || h <= 0f) return

            val l = selectionRect.left.coerceIn(0f, w)
            val t = selectionRect.top.coerceIn(0f, h)
            val r = selectionRect.right.coerceIn(l, w)
            val b = selectionRect.bottom.coerceIn(t, h)

            // Draw translucent warm scrim around the cutout without allocating offscreen layers
            canvas.drawRect(0f, 0f, w, t, scrimPaint)
            canvas.drawRect(0f, b, w, h, scrimPaint)
            canvas.drawRect(0f, t, l, b, scrimPaint)
            canvas.drawRect(r, t, w, b, scrimPaint)

            val boxW = r - l
            val boxH = b - t
            if (boxW < 2f || boxH < 2f) return

            // Soft outer orange glow + crisp 2dp border
            canvas.drawRect(l - 1f, t - 1f, r + 1f, b + 1f, glowPaint)
            canvas.drawRect(l, t, r, b, borderPaint)

            // Corner accent brackets matching PC RegionSelector
            val cornerLen = min(14f * density, max(6f * density, min(boxW, boxH) / 3f))
            canvas.drawLine(l, t, l + cornerLen, t, cornerBracketPaint)
            canvas.drawLine(l, t, l, t + cornerLen, cornerBracketPaint)
            canvas.drawLine(r, t, r - cornerLen, t, cornerBracketPaint)
            canvas.drawLine(r, t, r, t + cornerLen, cornerBracketPaint)
            canvas.drawLine(l, b, l + cornerLen, b, cornerBracketPaint)
            canvas.drawLine(l, b, l, b - cornerLen, cornerBracketPaint)
            canvas.drawLine(r, b, r - cornerLen, b, cornerBracketPaint)
            canvas.drawLine(r, b, r, b - cornerLen, cornerBracketPaint)

            // Touch-friendly corner handles
            drawCornerHandle(canvas, l, t)
            drawCornerHandle(canvas, r, t)
            drawCornerHandle(canvas, l, b)
            drawCornerHandle(canvas, r, b)

            // Live dimension badge pill
            if (boxW > 36f * density && boxH > 20f * density) {
                val label = "${boxW.roundToInt()} x ${boxH.roundToInt()}"
                val textW = pillTextPaint.measureText(label)
                val pillW = textW + 18f * density
                val pillH = 24f * density
                val pillX = l.coerceIn(8f * density, max(8f * density, w - pillW - 8f * density))
                val pillY = if (t >= pillH + 10f * density) t - pillH - 8f * density else t + 8f * density
                val pillRect = RectF(pillX, pillY, pillX + pillW, pillY + pillH)
                val pillR = 8f * density
                canvas.drawRoundRect(pillRect, pillR, pillR, pillBgPaint)
                canvas.drawRoundRect(pillRect, pillR, pillR, pillBorderPaint)
                val fm = pillTextPaint.fontMetrics
                val textY = pillRect.centerY() - (fm.ascent + fm.descent) * 0.5f
                canvas.drawText(label, pillRect.centerX(), textY, pillTextPaint)
            }
        }

        private fun drawCornerHandle(canvas: Canvas, cx: Float, cy: Float) {
            canvas.drawCircle(cx, cy, handleDrawRadius, handleFillPaint)
            canvas.drawCircle(cx, cy, handleDrawRadius, handleStrokePaint)
        }

        private fun hitTest(x: Float, y: Float): DragMode {
            if (near(x, y, selectionRect.left, selectionRect.top)) return DragMode.RESIZE_TL
            if (near(x, y, selectionRect.right, selectionRect.top)) return DragMode.RESIZE_TR
            if (near(x, y, selectionRect.left, selectionRect.bottom)) return DragMode.RESIZE_BL
            if (near(x, y, selectionRect.right, selectionRect.bottom)) return DragMode.RESIZE_BR
            if (selectionRect.contains(x, y)) return DragMode.MOVE
            return DragMode.CREATE
        }

        private fun near(x: Float, y: Float, tx: Float, ty: Float): Boolean {
            return hypot((x - tx).toDouble(), (y - ty).toDouble()) <= handleHitRadius
        }

        private fun ensureMinimumSize(w: Float, h: Float) {
            if (selectionRect.width() < minBoxW) {
                val cx = selectionRect.centerX().coerceIn(minBoxW * 0.5f, max(minBoxW * 0.5f, w - minBoxW * 0.5f))
                selectionRect.left = (cx - minBoxW * 0.5f).coerceAtLeast(0f)
                selectionRect.right = (selectionRect.left + minBoxW).coerceAtMost(w)
            }
            if (selectionRect.height() < minBoxH) {
                val cy = selectionRect.centerY().coerceIn(minBoxH * 0.5f, max(minBoxH * 0.5f, h - minBoxH * 0.5f))
                selectionRect.top = (cy - minBoxH * 0.5f).coerceAtLeast(0f)
                selectionRect.bottom = (selectionRect.top + minBoxH).coerceAtMost(h)
            }
        }
    }

    companion object {
        private const val COLOR_BG_WINDOW = 0xFFFFF8F2.toInt()
        private const val COLOR_CARD_BG = 0xFFFFF0E2.toInt()
        private const val COLOR_BORDER_LIGHT = 0xFFF7DEC8.toInt()
        private const val COLOR_BORDER_CTRL = 0xFFF0CFAF.toInt()
        private const val COLOR_ACCENT = 0xFFFF9500.toInt()
        private const val COLOR_ACCENT_LIGHT = 0xFFFFA933.toInt()
        private const val COLOR_TEXT_PRIMARY = 0xFF1D1D1F.toInt()
    }
}
