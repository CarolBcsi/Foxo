package com.foxo.android.overlay

import android.animation.ValueAnimator
import android.content.Context
import android.content.res.Configuration
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PathMeasure
import android.graphics.PixelFormat
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.WindowManager
import android.view.animation.DecelerateInterpolator
import android.view.animation.OvershootInterpolator
import android.widget.LinearLayout
import android.widget.TextView
import com.foxo.android.config.CaptureMode
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.MotionLevel
import com.foxo.android.pipeline.FloatingState
import com.foxo.android.pipeline.OverlayActions
import com.foxo.android.ui.design.drawFoxoLogoOnAndroidCanvas
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sin

sealed interface FloatingGestureEvent {
    data object SingleTap : FloatingGestureEvent
    data object DoubleTap : FloatingGestureEvent
    data object LongPressTriggered : FloatingGestureEvent
    data class DragStarted(val dx: Float, val dy: Float) : FloatingGestureEvent
    data class DragMoved(val dx: Float, val dy: Float) : FloatingGestureEvent
    data object DragEnded : FloatingGestureEvent
    data class LongPressProgress(val progress: Float) : FloatingGestureEvent
}

/**
 * Pure-JVM gesture state machine for the floating Foxo logo:
 * - Drag (> touchSlop): cancels long-press immediately and tracks free movement.
 * - Single tap: fires after the double-tap window expires without a second tap.
 * - Double tap: fires immediately on second quick tap within [doubleTapWindowMs].
 * - Stationary hold for [longPressMs]: emits 0..1 progress ticks and fires [FloatingGestureEvent.LongPressTriggered].
 */
class FloatingGestureMachine(
    private val touchSlopPx: Float = 24f,
    private val doubleTapWindowMs: Long = DEFAULT_DOUBLE_TAP_WINDOW_MS,
    longPressMs: Long = DEFAULT_LONG_PRESS_MS,
) {
    private var holdDurationMs: Long = longPressMs.coerceIn(600L, 3500L)

    var isPressed: Boolean = false
        private set
    var isDragging: Boolean = false
        private set
    var longPressProgress: Float = 0f
        private set
    var longPressFired: Boolean = false
        private set

    private var downX: Float = 0f
    private var downY: Float = 0f
    private var lastX: Float = 0f
    private var lastY: Float = 0f
    private var downTimeMs: Long = 0L
    private var pendingSingleTapDeadlineMs: Long = 0L
    private var potentialDoubleTap: Boolean = false

    val hasPendingSingleTap: Boolean
        get() = pendingSingleTapDeadlineMs > 0L

    fun updateLongPressMs(longPressMs: Long) {
        holdDurationMs = longPressMs.coerceIn(600L, 3500L)
    }

    fun onDown(x: Float, y: Float, nowMs: Long): List<FloatingGestureEvent> {
        val events = mutableListOf<FloatingGestureEvent>()
        if (pendingSingleTapDeadlineMs > 0L && nowMs <= pendingSingleTapDeadlineMs) {
            potentialDoubleTap = true
            pendingSingleTapDeadlineMs = 0L
        } else {
            if (pendingSingleTapDeadlineMs > 0L && nowMs > pendingSingleTapDeadlineMs) {
                pendingSingleTapDeadlineMs = 0L
                events.add(FloatingGestureEvent.SingleTap)
            }
            potentialDoubleTap = false
        }

        isPressed = true
        isDragging = false
        longPressFired = false
        longPressProgress = 0f
        downX = x
        downY = y
        lastX = x
        lastY = y
        downTimeMs = nowMs
        return events
    }

    fun onMove(x: Float, y: Float, nowMs: Long): List<FloatingGestureEvent> {
        if (!isPressed) return emptyList()
        val events = mutableListOf<FloatingGestureEvent>()
        if (!isDragging) {
            val dist = hypot((x - downX).toDouble(), (y - downY).toDouble()).toFloat()
            if (dist > touchSlopPx) {
                isDragging = true
                potentialDoubleTap = false
                if (longPressProgress > 0f) {
                    longPressProgress = 0f
                    events.add(FloatingGestureEvent.LongPressProgress(0f))
                }
                val dx = x - downX
                val dy = y - downY
                lastX = x
                lastY = y
                events.add(FloatingGestureEvent.DragStarted(dx, dy))
            }
        } else {
            val dx = x - lastX
            val dy = y - lastY
            lastX = x
            lastY = y
            if (dx != 0f || dy != 0f) {
                events.add(FloatingGestureEvent.DragMoved(dx, dy))
            }
        }
        return events
    }

    fun onTick(nowMs: Long): List<FloatingGestureEvent> {
        val events = mutableListOf<FloatingGestureEvent>()

        if (!isPressed && pendingSingleTapDeadlineMs > 0L && nowMs >= pendingSingleTapDeadlineMs) {
            pendingSingleTapDeadlineMs = 0L
            events.add(FloatingGestureEvent.SingleTap)
        }

        if (isPressed && !isDragging && !longPressFired) {
            val elapsed = (nowMs - downTimeMs).coerceAtLeast(0L)
            val nextProgress = (elapsed.toFloat() / holdDurationMs.toFloat()).coerceIn(0f, 1f)
            if (elapsed >= holdDurationMs) {
                longPressProgress = 1f
                longPressFired = true
                potentialDoubleTap = false
                events.add(FloatingGestureEvent.LongPressProgress(1f))
                events.add(FloatingGestureEvent.LongPressTriggered)
            } else if (nextProgress != longPressProgress) {
                longPressProgress = nextProgress
                events.add(FloatingGestureEvent.LongPressProgress(nextProgress))
            }
        }

        return events
    }

    fun onUp(x: Float, y: Float, nowMs: Long): List<FloatingGestureEvent> {
        if (!isPressed) return emptyList()
        val events = mutableListOf<FloatingGestureEvent>()

        if (!isDragging && !longPressFired && (nowMs - downTimeMs) >= holdDurationMs) {
            longPressProgress = 1f
            longPressFired = true
            potentialDoubleTap = false
            events.add(FloatingGestureEvent.LongPressProgress(1f))
            events.add(FloatingGestureEvent.LongPressTriggered)
        }

        val wasDragging = isDragging
        val wasLongPressFired = longPressFired
        val wasDoubleTap = potentialDoubleTap

        isPressed = false
        isDragging = false
        longPressFired = false
        potentialDoubleTap = false

        if (longPressProgress > 0f) {
            longPressProgress = 0f
            events.add(FloatingGestureEvent.LongPressProgress(0f))
        }

        when {
            wasDragging -> events.add(FloatingGestureEvent.DragEnded)
            wasLongPressFired -> Unit
            wasDoubleTap -> {
                pendingSingleTapDeadlineMs = 0L
                events.add(FloatingGestureEvent.DoubleTap)
            }
            else -> {
                pendingSingleTapDeadlineMs = nowMs + doubleTapWindowMs
            }
        }

        return events
    }

    fun onCancel(): List<FloatingGestureEvent> {
        if (!isPressed) return emptyList()
        val events = mutableListOf<FloatingGestureEvent>()
        val wasDragging = isDragging
        isPressed = false
        isDragging = false
        longPressFired = false
        potentialDoubleTap = false
        if (longPressProgress > 0f) {
            longPressProgress = 0f
            events.add(FloatingGestureEvent.LongPressProgress(0f))
        }
        if (wasDragging) {
            events.add(FloatingGestureEvent.DragEnded)
        }
        return events
    }

    companion object {
        const val DEFAULT_DOUBLE_TAP_WINDOW_MS: Long = 240L
        const val DEFAULT_LONG_PRESS_MS: Long = 1500L

        fun computeSnapTargetX(
            currentX: Int,
            viewWidth: Int,
            screenWidth: Int,
            edgeMarginPx: Int,
        ): Int {
            val center = currentX + viewWidth / 2
            return if (center < screenWidth / 2) {
                edgeMarginPx
            } else {
                (screenWidth - viewWidth - edgeMarginPx).coerceAtLeast(edgeMarginPx)
            }
        }
    }
}

/**
 * Controls the floating square-rounded Foxo logo window and its double-tap warm-porcelain capsule menu.
 */
class FloatingLogoController(
    private val context: Context,
    private val windowManager: WindowManager,
    private val actions: OverlayActions,
) {
    private val mainHandler = Handler(Looper.getMainLooper())
    private val density: Float = context.resources.displayMetrics.density
    private val touchSlop: Float = ViewConfiguration.get(context).scaledTouchSlop.toFloat().coerceAtLeast(18f * density / 3f)

    private val logoBoxSizePx: Int = (48f * density).roundToInt()
    private val outerPadPx: Int = (6f * density).roundToInt()
    private val windowSizePx: Int = logoBoxSizePx + outerPadPx * 2
    private val edgeMarginPx: Int = (8f * density).roundToInt()

    private val gestureMachine = FloatingGestureMachine(
        touchSlopPx = touchSlop,
        doubleTapWindowMs = FloatingGestureMachine.DEFAULT_DOUBLE_TAP_WINDOW_MS,
        longPressMs = FloatingGestureMachine.DEFAULT_LONG_PRESS_MS,
    )

    private var settings: FoxoSettings = FoxoSettings()
    private var floatingState: FloatingState = FloatingState.IDLE
    private var overlayHidden: Boolean = false

    private var logoView: FloatingLogoView? = null
    private var logoParams: WindowManager.LayoutParams? = null
    private var menuView: View? = null
    private var menuParams: WindowManager.LayoutParams? = null

    private var snapAnimator: ValueAnimator? = null
    private var dimAnimator: ValueAnimator? = null
    private var dragStartWinX: Int = 0
    private var dragStartWinY: Int = 0
    private var dragAccumX: Float = 0f
    private var dragAccumY: Float = 0f

    private val tickRunnable = object : Runnable {
        override fun run() {
            val now = SystemClock.uptimeMillis()
            val events = gestureMachine.onTick(now)
            handleGestureEvents(events)
            if (gestureMachine.isPressed || gestureMachine.hasPendingSingleTap) {
                mainHandler.postDelayed(this, FRAME_TICK_MS)
            }
        }
    }

    private val idleDimRunnable = Runnable {
        if (settings.autoDockDim && menuView == null && !gestureMachine.isPressed && floatingState != FloatingState.TRANSLATING) {
            animateLogoAlpha(DOCK_DIM_ALPHA, 240L)
        }
    }

    fun attach(initialSettings: FoxoSettings) {
        settings = initialSettings.clamped()
        gestureMachine.updateLongPressMs(settings.longPressMs)
        if (logoView != null) {
            updateSettings(settings)
            return
        }

        val (screenW, screenH) = getScreenSize()
        val startX = screenW - windowSizePx - edgeMarginPx
        val startY = ((screenH - windowSizePx) * 0.36f).roundToInt().coerceIn(edgeMarginPx, max(edgeMarginPx, screenH - windowSizePx - edgeMarginPx))

        val params = WindowManager.LayoutParams(
            windowSizePx,
            windowSizePx,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = startX
            y = startY
            alpha = 1.0f
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                layoutInDisplayCutoutMode =
                    WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
            }
        }

        val view = FloatingLogoView(context).apply {
            state = floatingState
            setOnTouchListener { _, event -> onLogoTouch(event) }
        }

        try {
            windowManager.addView(view, params)
            logoView = view
            logoParams = params
            scheduleIdleDim()
        } catch (_: Exception) {
            logoView = null
            logoParams = null
        }
    }

    fun detach() {
        mainHandler.removeCallbacks(tickRunnable)
        mainHandler.removeCallbacks(idleDimRunnable)
        snapAnimator?.cancel()
        snapAnimator = null
        dimAnimator?.cancel()
        dimAnimator = null
        dismissMenu()

        logoView?.let { view ->
            try {
                windowManager.removeViewImmediate(view)
            } catch (_: Exception) {
                try {
                    windowManager.removeView(view)
                } catch (_: Exception) {
                }
            }
        }
        logoView = null
        logoParams = null
    }

    fun updateSettings(newSettings: FoxoSettings) {
        settings = newSettings.clamped()
        gestureMachine.updateLongPressMs(settings.longPressMs)
        if (!settings.autoDockDim) {
            mainHandler.removeCallbacks(idleDimRunnable)
            animateLogoAlpha(1.0f, 120L)
        } else {
            scheduleIdleDim()
        }
        if (menuView != null) {
            dismissMenu()
            showMenu()
        }
    }

    fun setFloatingState(state: FloatingState) {
        floatingState = state
        logoView?.let { view ->
            view.state = state
            view.invalidate()
        }
        if (state == FloatingState.TRANSLATING) {
            wakeUpLogo()
        } else {
            scheduleIdleDim()
        }
    }

    fun setOverlayHidden(hidden: Boolean) {
        overlayHidden = hidden
        if (menuView != null) {
            dismissMenu()
            showMenu()
        }
    }

    fun setVisible(visible: Boolean) {
        if (!visible) {
            dismissMenu()
        }
        logoView?.visibility = if (visible) View.VISIBLE else View.GONE
    }

    fun clampToScreenBounds() {
        val view = logoView ?: return
        val params = logoParams ?: return
        val (screenW, screenH) = getScreenSize()
        params.x = FloatingGestureMachine.computeSnapTargetX(params.x, windowSizePx, screenW, edgeMarginPx)
        params.y = params.y.coerceIn(edgeMarginPx, max(edgeMarginPx, screenH - windowSizePx - edgeMarginPx))
        safeUpdateLayout(view, params)
    }

    fun dismissMenu() {
        val current = menuView ?: return
        menuView = null
        menuParams = null
        try {
            windowManager.removeViewImmediate(current)
        } catch (_: Exception) {
            try {
                windowManager.removeView(current)
            } catch (_: Exception) {
            }
        }
        scheduleIdleDim()
    }

    private fun onLogoTouch(event: MotionEvent): Boolean {
        val now = SystemClock.uptimeMillis()
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                wakeUpLogo()
                snapAnimator?.cancel()
                dragStartWinX = logoParams?.x ?: 0
                dragStartWinY = logoParams?.y ?: 0
                val events = gestureMachine.onDown(event.rawX, event.rawY, now)
                handleGestureEvents(events)
                mainHandler.removeCallbacks(tickRunnable)
                mainHandler.postDelayed(tickRunnable, FRAME_TICK_MS)
                logoView?.setPressedVisual(true)
                return true
            }
            MotionEvent.ACTION_MOVE -> {
                val events = gestureMachine.onMove(event.rawX, event.rawY, now)
                handleGestureEvents(events)
                return true
            }
            MotionEvent.ACTION_UP -> {
                logoView?.setPressedVisual(false)
                val events = gestureMachine.onUp(event.rawX, event.rawY, now)
                handleGestureEvents(events)
                if (gestureMachine.hasPendingSingleTap) {
                    mainHandler.removeCallbacks(tickRunnable)
                    mainHandler.postDelayed(tickRunnable, FRAME_TICK_MS)
                } else {
                    mainHandler.removeCallbacks(tickRunnable)
                }
                scheduleIdleDim()
                return true
            }
            MotionEvent.ACTION_CANCEL -> {
                logoView?.setPressedVisual(false)
                val events = gestureMachine.onCancel()
                handleGestureEvents(events)
                mainHandler.removeCallbacks(tickRunnable)
                scheduleIdleDim()
                return true
            }
        }
        return false
    }

    private fun handleGestureEvents(events: List<FloatingGestureEvent>) {
        for (ev in events) {
            when (ev) {
                is FloatingGestureEvent.SingleTap -> {
                    if (menuView != null) {
                        dismissMenu()
                    } else {
                        actions.onSingleTap()
                    }
                }
                is FloatingGestureEvent.DoubleTap -> {
                    toggleMenu()
                }
                is FloatingGestureEvent.LongPressProgress -> {
                    logoView?.setHoldProgress(ev.progress)
                }
                is FloatingGestureEvent.LongPressTriggered -> {
                    dismissMenu()
                    triggerHapticFeedback()
                    actions.onLongPressAuto()
                }
                is FloatingGestureEvent.DragStarted -> {
                    dismissMenu()
                    dragAccumX = ev.dx
                    dragAccumY = ev.dy
                    applyDragOffset()
                }
                is FloatingGestureEvent.DragMoved -> {
                    dragAccumX += ev.dx
                    dragAccumY += ev.dy
                    applyDragOffset()
                }
                is FloatingGestureEvent.DragEnded -> {
                    snapToNearestEdge()
                }
            }
        }
    }

    private fun applyDragOffset() {
        val view = logoView ?: return
        val params = logoParams ?: return
        val (screenW, screenH) = getScreenSize()
        params.x = (dragStartWinX + dragAccumX).roundToInt().coerceIn(0, max(0, screenW - windowSizePx))
        params.y = (dragStartWinY + dragAccumY).roundToInt().coerceIn(0, max(0, screenH - windowSizePx))
        safeUpdateLayout(view, params)
    }

    private fun snapToNearestEdge() {
        val view = logoView ?: return
        val params = logoParams ?: return
        val (screenW, screenH) = getScreenSize()
        val targetX = FloatingGestureMachine.computeSnapTargetX(params.x, windowSizePx, screenW, edgeMarginPx)
        val clampedY = params.y.coerceIn(edgeMarginPx, max(edgeMarginPx, screenH - windowSizePx - edgeMarginPx))
        params.y = clampedY

        if (settings.motionLevel == MotionLevel.PERFORMANCE) {
            params.x = targetX
            safeUpdateLayout(view, params)
            return
        }

        val startX = params.x
        snapAnimator?.cancel()
        snapAnimator = ValueAnimator.ofInt(startX, targetX).apply {
            duration = if (settings.motionLevel == MotionLevel.COMFORT) 240L else 180L
            interpolator = if (settings.motionLevel == MotionLevel.COMFORT) {
                OvershootInterpolator(0.55f)
            } else {
                DecelerateInterpolator()
            }
            addUpdateListener { anim ->
                val v = logoView ?: return@addUpdateListener
                val p = logoParams ?: return@addUpdateListener
                p.x = (anim.animatedValue as Int).coerceIn(0, max(0, screenW - windowSizePx))
                safeUpdateLayout(v, p)
            }
            start()
        }
    }

    private fun toggleMenu() {
        if (menuView != null) {
            dismissMenu()
        } else {
            showMenu()
        }
    }

    private fun showMenu() {
        val anchorParams = logoParams ?: return
        val isEn = settings.language.startsWith("en", ignoreCase = true)
        val (screenW, screenH) = getScreenSize()
        val menuWidthPx = (210f * density).roundToInt()

        val root = object : LinearLayout(context) {
            override fun onTouchEvent(event: MotionEvent): Boolean {
                if (event.action == MotionEvent.ACTION_OUTSIDE) {
                    dismissMenu()
                    return true
                }
                return super.onTouchEvent(event)
            }
        }.apply {
            orientation = LinearLayout.VERTICAL
            val padH = (10f * density).roundToInt()
            val padV = (10f * density).roundToInt()
            setPadding(padH, padV, padH, padV)
            background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 16f * density
                setColor(COLOR_BG_WINDOW)
                setStroke((1f * density).roundToInt().coerceAtLeast(1), COLOR_BORDER_LIGHT)
            }
            elevation = 8f * density
        }

        // Mode switcher segment bar
        val modeHeader = TextView(context).apply {
            text = if (isEn) "Capture Mode" else "捕获模式"
            setTextColor(COLOR_TEXT_MUTED)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f)
            typeface = Typeface.DEFAULT_BOLD
            setPadding((4f * density).roundToInt(), 0, 0, (6f * density).roundToInt())
        }
        root.addView(modeHeader)

        val modeRow = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            val rowPad = (3f * density).roundToInt()
            setPadding(rowPad, rowPad, rowPad, rowPad)
            background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 11f * density
                setColor(COLOR_CARD_BG)
            }
        }
        val modeItems = listOf(
            CaptureMode.FULLSCREEN to (if (isEn) "Full" else "全屏"),
            CaptureMode.REGION to (if (isEn) "Region" else "选区"),
            CaptureMode.SINGLE_APP to (if (isEn) "App" else "单应用"),
        )
        for ((mode, label) in modeItems) {
            val active = settings.captureMode == mode
            val chip = TextView(context).apply {
                text = label
                gravity = Gravity.CENTER
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
                typeface = if (active) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
                setTextColor(if (active) COLOR_ACCENT_DARK else COLOR_TEXT_SECONDARY)
                val vPad = (7f * density).roundToInt()
                setPadding((4f * density).roundToInt(), vPad, (4f * density).roundToInt(), vPad)
                background = GradientDrawable().apply {
                    shape = GradientDrawable.RECTANGLE
                    cornerRadius = 9f * density
                    setColor(if (active) COLOR_SURFACE_ELEVATED else Color.TRANSPARENT)
                    if (active) {
                        setStroke((1.2f * density).roundToInt().coerceAtLeast(1), COLOR_ACCENT)
                    }
                }
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                setOnClickListener {
                    dismissMenu()
                    actions.onSwitchMode(mode)
                }
            }
            modeRow.addView(chip)
        }
        root.addView(
            modeRow,
            LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = (8f * density).roundToInt()
            },
        )

        fun addMenuAction(
            label: String,
            isActive: Boolean = false,
            isDanger: Boolean = false,
            onClick: () -> Unit,
        ) {
            val row = LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                val hPad = (10f * density).roundToInt()
                val vPad = (9f * density).roundToInt()
                setPadding(hPad, vPad, hPad, vPad)
                background = GradientDrawable().apply {
                    shape = GradientDrawable.RECTANGLE
                    cornerRadius = 10f * density
                    setColor(
                        when {
                            isDanger -> COLOR_DANGER_BG
                            isActive -> COLOR_ACCENT_BG
                            else -> COLOR_CARD_BG
                        },
                    )
                }
                setOnClickListener {
                    dismissMenu()
                    onClick()
                }
            }

            val indicator = View(context).apply {
                background = GradientDrawable().apply {
                    shape = GradientDrawable.RECTANGLE
                    cornerRadius = 2f * density
                    setColor(
                        when {
                            isDanger -> COLOR_DANGER
                            isActive -> COLOR_ACCENT
                            else -> COLOR_BORDER_CTRL
                        },
                    )
                }
            }
            row.addView(
                indicator,
                LinearLayout.LayoutParams((3f * density).roundToInt(), (14f * density).roundToInt()).apply {
                    marginEnd = (8f * density).roundToInt()
                },
            )

            val title = TextView(context).apply {
                text = label
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
                typeface = Typeface.DEFAULT_BOLD
                setTextColor(
                    when {
                        isDanger -> COLOR_DANGER
                        isActive -> COLOR_ACCENT_DARK
                        else -> COLOR_TEXT_PRIMARY
                    },
                )
            }
            row.addView(title)

            root.addView(
                row,
                LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                    bottomMargin = (6f * density).roundToInt()
                },
            )
        }

        addMenuAction(
            label = if (isEn) "Select Region" else "框选区域",
            isActive = settings.captureMode == CaptureMode.REGION,
            onClick = { actions.onSelectRegion() },
        )
        addMenuAction(
            label = if (overlayHidden) {
                if (isEn) "Show Overlay" else "显示译文层"
            } else {
                if (isEn) "Hide Overlay" else "隐藏译文层"
            },
            isActive = overlayHidden,
            onClick = { actions.onToggleOverlayHidden() },
        )
        addMenuAction(
            label = if (isEn) "Open Settings" else "打开设置",
            onClick = { actions.onOpenSettings() },
        )
        addMenuAction(
            label = if (isEn) "Stop Service" else "停止服务",
            isDanger = true,
            onClick = { actions.onStopService() },
        )

        root.measure(
            View.MeasureSpec.makeMeasureSpec(menuWidthPx, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED),
        )
        val measuredH = root.measuredHeight

        val anchorCenterX = anchorParams.x + windowSizePx / 2
        val gap = (8f * density).roundToInt()
        val menuX = if (anchorCenterX < screenW / 2) {
            (anchorParams.x + windowSizePx + gap).coerceAtMost(max(edgeMarginPx, screenW - menuWidthPx - edgeMarginPx))
        } else {
            (anchorParams.x - menuWidthPx - gap).coerceAtLeast(edgeMarginPx)
        }
        val menuY = anchorParams.y.coerceIn(
            edgeMarginPx,
            max(edgeMarginPx, screenH - measuredH - edgeMarginPx),
        )

        val params = WindowManager.LayoutParams(
            menuWidthPx,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or
                WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = menuX
            y = menuY
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                layoutInDisplayCutoutMode =
                    WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
            }
        }

        try {
            wakeUpLogo()
            if (settings.motionLevel != MotionLevel.PERFORMANCE) {
                root.alpha = 0f
                root.translationY = 8f * density
            }
            windowManager.addView(root, params)
            menuView = root
            menuParams = params
            if (settings.motionLevel != MotionLevel.PERFORMANCE) {
                val dur = if (settings.motionLevel == MotionLevel.COMFORT) 180L else 120L
                root.animate()
                    .alpha(1f)
                    .translationY(0f)
                    .setDuration(dur)
                    .setInterpolator(DecelerateInterpolator())
                    .start()
            }
        } catch (_: Exception) {
            menuView = null
            menuParams = null
        }
    }

    private fun wakeUpLogo() {
        mainHandler.removeCallbacks(idleDimRunnable)
        animateLogoAlpha(1.0f, 110L)
    }

    private fun scheduleIdleDim() {
        mainHandler.removeCallbacks(idleDimRunnable)
        if (!settings.autoDockDim) return
        mainHandler.postDelayed(idleDimRunnable, IDLE_DIM_DELAY_MS)
    }

    private fun animateLogoAlpha(targetAlpha: Float, durationMs: Long) {
        val view = logoView ?: return
        val params = logoParams ?: return
        val current = params.alpha
        if (kotlin.math.abs(current - targetAlpha) < 0.01f) return
        dimAnimator?.cancel()
        if (settings.motionLevel == MotionLevel.PERFORMANCE) {
            params.alpha = targetAlpha
            safeUpdateLayout(view, params)
            return
        }
        dimAnimator = ValueAnimator.ofFloat(current, targetAlpha).apply {
            duration = durationMs
            interpolator = DecelerateInterpolator()
            addUpdateListener { anim ->
                val v = logoView ?: return@addUpdateListener
                val p = logoParams ?: return@addUpdateListener
                p.alpha = anim.animatedValue as Float
                safeUpdateLayout(v, p)
            }
            start()
        }
    }

    private fun triggerHapticFeedback() {
        try {
            val effect = VibrationEffect.createOneShot(25L, VibrationEffect.DEFAULT_AMPLITUDE)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                val vm = context.getSystemService(VibratorManager::class.java)
                vm?.defaultVibrator?.vibrate(effect)
            } else {
                @Suppress("DEPRECATION")
                val vibrator = context.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
                vibrator?.vibrate(effect)
            }
        } catch (_: Exception) {
        }
    }

    private fun safeUpdateLayout(view: View, params: WindowManager.LayoutParams) {
        try {
            if (view.isAttachedToWindow) {
                windowManager.updateViewLayout(view, params)
            }
        } catch (_: Exception) {
        }
    }

    private fun getScreenSize(): Pair<Int, Int> {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val bounds = windowManager.currentWindowMetrics.bounds
            bounds.width().coerceAtLeast(1) to bounds.height().coerceAtLeast(1)
        } else {
            val dm = context.resources.displayMetrics
            dm.widthPixels.coerceAtLeast(1) to dm.heightPixels.coerceAtLeast(1)
        }
    }

    /**
     * Custom Canvas View rendering the 48dp square-rounded Foxo Logo + outer ring pad,
     * 60fps hold progress ring, translating arc, and auto-mode breathing pulse + green dot.
     */
    private inner class FloatingLogoView(context: Context) : View(context) {
        var state: FloatingState = FloatingState.IDLE
        private var holdProgress: Float = 0f
        private var pressedVisual: Boolean = false

        private val surfacePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
            color = COLOR_BG_WINDOW
        }
        private val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            color = COLOR_BORDER_LIGHT
            strokeWidth = max(1f, 1.2f * density)
        }
        private val shadowPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
            color = Color.argb(28, 29, 29, 31)
        }
        private val ringTrackPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            color = Color.argb(60, 255, 149, 0)
            strokeWidth = 2.6f * density
            strokeCap = Paint.Cap.ROUND
        }
        private val ringProgressPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            color = COLOR_ACCENT
            strokeWidth = 2.8f * density
            strokeCap = Paint.Cap.ROUND
        }
        private val pulsePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            color = COLOR_ACCENT
            strokeWidth = 2f * density
        }
        private val statusDotFillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
            color = COLOR_SUCCESS
        }
        private val statusDotRingPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            color = COLOR_BG_WINDOW
            strokeWidth = 1.6f * density
        }

        private val boxRect = RectF()
        private val ringRect = RectF()
        private val ringPath = Path()
        private val partialPath = Path()
        private val pathMeasure = PathMeasure()

        fun setHoldProgress(progress: Float) {
            val clamped = progress.coerceIn(0f, 1f)
            if (clamped != holdProgress) {
                holdProgress = clamped
                invalidate()
            }
        }

        fun setPressedVisual(pressed: Boolean) {
            if (pressedVisual != pressed) {
                pressedVisual = pressed
                invalidate()
            }
        }

        override fun onConfigurationChanged(newConfig: Configuration) {
            super.onConfigurationChanged(newConfig)
            mainHandler.post { clampToScreenBounds() }
        }

        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            val w = width.toFloat()
            val h = height.toFloat()
            if (w <= 0f || h <= 0f) return

            val pad = outerPadPx.toFloat()
            val boxLeft = pad
            val boxTop = pad
            val boxRight = w - pad
            val boxBottom = h - pad
            val boxSize = min(boxRight - boxLeft, boxBottom - boxTop)
            val cornerR = boxSize * 0.24f

            boxRect.set(boxLeft, boxTop, boxLeft + boxSize, boxTop + boxSize)

            val now = SystemClock.uptimeMillis()
            var needsContinuousAnim = false

            canvas.save()
            if (pressedVisual) {
                canvas.scale(0.95f, 0.95f, w * 0.5f, h * 0.5f)
            }

            // Auto-running smooth breathing outer halo
            if (state == FloatingState.AUTO_RUNNING && holdProgress <= 0.08f) {
                needsContinuousAnim = true
                val phase = ((now % 1800L).toFloat() / 1800f)
                val breath = (0.5f + 0.5f * sin(phase * Math.PI * 2.0)).toFloat()
                val expand = (1.5f + breath * 3.0f) * density
                pulsePaint.alpha = (115f - breath * 75f).roundToInt().coerceIn(20, 140)
                val pr = cornerR + expand * 0.6f
                canvas.drawRoundRect(
                    boxRect.left - expand,
                    boxRect.top - expand,
                    boxRect.right + expand,
                    boxRect.bottom + expand,
                    pr,
                    pr,
                    pulsePaint,
                )
            }

            // Soft drop shadow
            canvas.drawRoundRect(
                boxRect.left,
                boxRect.top + 1.5f * density,
                boxRect.right,
                boxRect.bottom + 1.5f * density,
                cornerR,
                cornerR,
                shadowPaint,
            )

            // Warm porcelain square-rounded surface
            surfacePaint.color = if (state == FloatingState.SINGLE_PAGE_SHOWN) COLOR_SURFACE_ELEVATED else COLOR_BG_WINDOW
            canvas.drawRoundRect(boxRect, cornerR, cornerR, surfacePaint)

            // Border per state
            when (state) {
                FloatingState.SINGLE_PAGE_SHOWN, FloatingState.AUTO_RUNNING -> {
                    borderPaint.color = COLOR_ACCENT
                    borderPaint.strokeWidth = 1.8f * density
                }
                FloatingState.TRANSLATING -> {
                    borderPaint.color = COLOR_ACCENT_SOFT
                    borderPaint.strokeWidth = 1.4f * density
                }
                FloatingState.IDLE -> {
                    borderPaint.color = COLOR_BORDER_LIGHT
                    borderPaint.strokeWidth = 1.2f * density
                }
            }
            canvas.drawRoundRect(boxRect, cornerR, cornerR, borderPaint)

            // Draw PC-identical Foxo FO/XO vector logo inside the porcelain surface
            val logoInset = boxSize * 0.14f
            val innerSize = boxSize - logoInset * 2f
            drawFoxoLogoOnAndroidCanvas(
                canvas = canvas,
                sizePx = innerSize,
                offsetX = boxRect.left + logoInset,
                offsetY = boxRect.top + logoInset,
                strokeColorArgb = COLOR_ACCENT,
                bgColorArgb = null,
            )

            // Translating rotating amber indicator arc
            if (state == FloatingState.TRANSLATING && holdProgress <= 0.08f) {
                needsContinuousAnim = true
                val sweepFrac = 0.28f
                val startFrac = ((now % 1100L).toFloat() / 1100f)
                drawRoundedRingSegment(canvas, boxRect, cornerR, startFrac, sweepFrac)
            }

            // Hold long-press 60fps progress ring
            if (holdProgress > 0.08f) {
                val mapped = ((holdProgress - 0.08f) / 0.92f).coerceIn(0f, 1f)
                val ringOutset = 2.6f * density
                ringRect.set(
                    boxRect.left - ringOutset,
                    boxRect.top - ringOutset,
                    boxRect.right + ringOutset,
                    boxRect.bottom + ringOutset,
                )
                val ringRadius = cornerR + ringOutset * 0.65f
                canvas.drawRoundRect(ringRect, ringRadius, ringRadius, ringTrackPaint)
                drawRoundedRingSegment(canvas, boxRect, cornerR, 0f, mapped)
            }

            // Auto-running green status dot at top-right corner
            if (state == FloatingState.AUTO_RUNNING) {
                val dotR = 4.2f * density
                val dotCx = boxRect.right - 2f * density
                val dotCy = boxRect.top + 2f * density
                canvas.drawCircle(dotCx, dotCy, dotR, statusDotFillPaint)
                canvas.drawCircle(dotCx, dotCy, dotR, statusDotRingPaint)
            }

            canvas.restore()

            if (needsContinuousAnim) {
                postInvalidateOnAnimation()
            }
        }

        private fun drawRoundedRingSegment(
            canvas: Canvas,
            baseRect: RectF,
            baseCornerR: Float,
            startFraction: Float,
            sweepFraction: Float,
        ) {
            val outset = 2.6f * density
            ringRect.set(
                baseRect.left - outset,
                baseRect.top - outset,
                baseRect.right + outset,
                baseRect.bottom + outset,
            )
            val r = baseCornerR + outset * 0.65f
            ringPath.reset()
            // Build rounded-rect path starting at top-center clockwise
            val cx = ringRect.centerX()
            ringPath.moveTo(cx, ringRect.top)
            ringPath.lineTo(ringRect.right - r, ringRect.top)
            ringPath.quadTo(ringRect.right, ringRect.top, ringRect.right, ringRect.top + r)
            ringPath.lineTo(ringRect.right, ringRect.bottom - r)
            ringPath.quadTo(ringRect.right, ringRect.bottom, ringRect.right - r, ringRect.bottom)
            ringPath.lineTo(ringRect.left + r, ringRect.bottom)
            ringPath.quadTo(ringRect.left, ringRect.bottom, ringRect.left, ringRect.bottom - r)
            ringPath.lineTo(ringRect.left, ringRect.top + r)
            ringPath.quadTo(ringRect.left, ringRect.top, ringRect.left + r, ringRect.top)
            ringPath.close()

            pathMeasure.setPath(ringPath, true)
            val totalLen = pathMeasure.length
            if (totalLen <= 0f) return

            val startD = (startFraction % 1f) * totalLen
            val sweepD = sweepFraction.coerceIn(0f, 1f) * totalLen
            val endD = startD + sweepD

            partialPath.reset()
            if (endD <= totalLen) {
                pathMeasure.getSegment(startD, endD, partialPath, true)
                canvas.drawPath(partialPath, ringProgressPaint)
            } else {
                pathMeasure.getSegment(startD, totalLen, partialPath, true)
                canvas.drawPath(partialPath, ringProgressPaint)
                partialPath.reset()
                pathMeasure.getSegment(0f, endD - totalLen, partialPath, true)
                canvas.drawPath(partialPath, ringProgressPaint)
            }
        }
    }

    companion object {
        private const val FRAME_TICK_MS = 16L
        private const val IDLE_DIM_DELAY_MS = 3000L
        private const val DOCK_DIM_ALPHA = 0.55f

        private const val COLOR_BG_WINDOW = 0xFFFFF8F2.toInt()
        private const val COLOR_CARD_BG = 0xFFFFF0E2.toInt()
        private const val COLOR_SURFACE_ELEVATED = 0xFFFFFDF9.toInt()
        private const val COLOR_BORDER_LIGHT = 0xFFF7DEC8.toInt()
        private const val COLOR_BORDER_CTRL = 0xFFF0CFAF.toInt()
        private const val COLOR_ACCENT = 0xFFFF9500.toInt()
        private const val COLOR_ACCENT_DARK = 0xFFC46A00.toInt()
        private const val COLOR_ACCENT_SOFT = 0xFFFFC980.toInt()
        private const val COLOR_ACCENT_BG = 0xFFFFEAD4.toInt()
        private const val COLOR_TEXT_PRIMARY = 0xFF1D1D1F.toInt()
        private const val COLOR_TEXT_SECONDARY = 0xFF57534E.toInt()
        private const val COLOR_TEXT_MUTED = 0xFF857467.toInt()
        private const val COLOR_SUCCESS = 0xFF34C759.toInt()
        private const val COLOR_DANGER = 0xFFFF3B30.toInt()
        private const val COLOR_DANGER_BG = 0xFFFDECEB.toInt()
    }
}
