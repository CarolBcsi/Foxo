package com.foxo.android.overlay

import android.content.Context
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.view.animation.DecelerateInterpolator
import android.widget.LinearLayout
import android.widget.TextView
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.MotionLevel
import com.foxo.android.config.RegionRect
import com.foxo.android.pipeline.FloatingState
import com.foxo.android.pipeline.OverlayActions
import com.foxo.android.pipeline.OverlayRenderItem
import kotlin.math.roundToInt

/**
 * Coordinates all Android overlay windows:
 * - Click-through [TranslationOverlayView] (Android 12+ opacity-capped)
 * - Draggable [FloatingLogoController] + double-tap warm-porcelain capsule menu
 * - Interactive [RegionSelectorOverlay]
 * - Custom warm-porcelain floating status toast (zero native Android Toast)
 */
class OverlayManager(
    private val context: Context,
    private val actions: OverlayActions,
) {
    private val appContext: Context = context.applicationContext
    private val windowManager: WindowManager =
        appContext.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private val mainHandler = Handler(Looper.getMainLooper())
    private val density: Float = appContext.resources.displayMetrics.density

    private val floatingLogoController = FloatingLogoController(appContext, windowManager, actions)
    private val regionSelectorOverlay = RegionSelectorOverlay(appContext, windowManager)

    private var currentSettings: FoxoSettings = FoxoSettings()
    private var overlayVisible: Boolean = true

    @Volatile
    private var captureSuppressed: Boolean = false

    private var translationView: TranslationOverlayView? = null
    private var translationParams: WindowManager.LayoutParams? = null

    private var toastView: View? = null
    private val dismissToastRunnable = Runnable { removeToastImmediate() }

    fun attachFloatingLogo(settings: FoxoSettings) {
        runOnMain {
            currentSettings = settings.clamped()
            if (!canDrawOverlays()) return@runOnMain
            ensureTranslationViewAttached()
            floatingLogoController.attach(currentSettings)
        }
    }

    fun detachAll() {
        runOnMain {
            mainHandler.removeCallbacks(dismissToastRunnable)
            removeToastImmediate()
            regionSelectorOverlay.dismiss()
            floatingLogoController.detach()
            removeTranslationView()
        }
    }

    fun updateSettings(settings: FoxoSettings) {
        runOnMain {
            currentSettings = settings.clamped()
            floatingLogoController.updateSettings(currentSettings)
            floatingLogoController.clampToScreenBounds()
            val view = translationView
            val params = translationParams
            if (view != null && params != null) {
                if (view.applyAlphaToLayoutParams(params, currentSettings)) {
                    safeUpdateLayout(view, params)
                }
                view.updateSettings(currentSettings)
            }
        }
    }

    fun showOverlayItems(items: List<OverlayRenderItem>, settings: FoxoSettings) {
        runOnMain {
            currentSettings = settings.clamped()
            if (!canDrawOverlays()) return@runOnMain
            ensureTranslationViewAttached()
            val view = translationView ?: return@runOnMain
            val params = translationParams ?: return@runOnMain
            if (view.applyAlphaToLayoutParams(params, currentSettings)) {
                safeUpdateLayout(view, params)
            }
            view.setItems(items, currentSettings)
            view.visibility = if (!captureSuppressed && overlayVisible && items.isNotEmpty()) View.VISIBLE else View.GONE
        }
    }

    fun clearOverlay() {
        runOnMain {
            translationView?.let { view ->
                view.clearItems()
                view.visibility = View.GONE
            }
        }
    }

    fun setOverlayVisible(visible: Boolean) {
        runOnMain {
            overlayVisible = visible
            floatingLogoController.setOverlayHidden(!visible)
            val view = translationView ?: return@runOnMain
            view.visibility = if (!captureSuppressed && visible && view.hasItems()) View.VISIBLE else View.GONE
        }
    }

    fun setTemporarilySuppressedForCapture(suppressed: Boolean) {
        runOnMain {
            captureSuppressed = suppressed
            val view = translationView ?: return@runOnMain
            view.visibility = if (!suppressed && overlayVisible && view.hasItems()) View.VISIBLE else View.GONE
        }
    }

    fun setFloatingState(state: FloatingState) {
        runOnMain {
            floatingLogoController.setFloatingState(state)
        }
    }

    fun showRegionSelector(
        initial: RegionRect,
        onConfirm: (RegionRect) -> Unit,
        onCancel: () -> Unit,
    ) {
        runOnMain {
            if (!canDrawOverlays()) {
                onCancel()
                return@runOnMain
            }
            floatingLogoController.setVisible(false)
            regionSelectorOverlay.show(
                initial = initial,
                language = currentSettings.language,
                motionLevel = currentSettings.motionLevel,
                onConfirm = { rect ->
                    floatingLogoController.setVisible(true)
                    onConfirm(rect)
                },
                onCancel = {
                    floatingLogoController.setVisible(true)
                    onCancel()
                },
            )
        }
    }

    fun showStatusToast(message: String, isError: Boolean = false) {
        val text = message.trim()
        if (text.isEmpty()) return
        runOnMain {
            if (!canDrawOverlays()) return@runOnMain
            mainHandler.removeCallbacks(dismissToastRunnable)
            removeToastImmediate()

            val container = LinearLayout(appContext).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                val hPad = (14f * density).roundToInt()
                val vPad = (10f * density).roundToInt()
                setPadding(hPad, vPad, hPad, vPad)
                background = GradientDrawable().apply {
                    shape = GradientDrawable.RECTANGLE
                    cornerRadius = 14f * density
                    setColor(if (isError) COLOR_DANGER_BG else COLOR_BG_WINDOW)
                    setStroke(
                        (1f * density).roundToInt().coerceAtLeast(1),
                        if (isError) COLOR_DANGER_BORDER else COLOR_BORDER_LIGHT,
                    )
                }
                elevation = 6f * density
            }

            val bar = View(appContext).apply {
                background = GradientDrawable().apply {
                    shape = GradientDrawable.RECTANGLE
                    cornerRadius = 2f * density
                    setColor(if (isError) COLOR_DANGER else COLOR_ACCENT)
                }
            }
            container.addView(
                bar,
                LinearLayout.LayoutParams(
                    (3.5f * density).roundToInt().coerceAtLeast(3),
                    (16f * density).roundToInt(),
                ).apply {
                    marginEnd = (10f * density).roundToInt()
                },
            )

            val label = TextView(appContext).apply {
                this.text = text
                setTextColor(if (isError) COLOR_DANGER else COLOR_TEXT_PRIMARY)
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
                typeface = Typeface.DEFAULT_BOLD
                maxLines = 2
            }
            container.addView(label)

            val params = WindowManager.LayoutParams(
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                    WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                    WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT,
            ).apply {
                gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL
                y = (52f * density).roundToInt()
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                    layoutInDisplayCutoutMode =
                        WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
                }
            }

            try {
                if (currentSettings.motionLevel != MotionLevel.PERFORMANCE) {
                    container.alpha = 0f
                    container.translationY = -8f * density
                }
                windowManager.addView(container, params)
                toastView = container
                if (currentSettings.motionLevel != MotionLevel.PERFORMANCE) {
                    val dur = if (currentSettings.motionLevel == MotionLevel.COMFORT) 180L else 120L
                    container.animate()
                        .alpha(1f)
                        .translationY(0f)
                        .setDuration(dur)
                        .setInterpolator(DecelerateInterpolator())
                        .start()
                }
                val timeoutMs = if (isError) TOAST_ERROR_DURATION_MS else TOAST_INFO_DURATION_MS
                mainHandler.postDelayed(dismissToastRunnable, timeoutMs)
            } catch (_: Exception) {
                toastView = null
            }
        }
    }

    private fun ensureTranslationViewAttached() {
        if (translationView != null) return
        val view = TranslationOverlayView(appContext).apply {
            visibility = View.GONE
        }
        val params = view.createWindowLayoutParams(currentSettings)
        try {
            windowManager.addView(view, params)
            translationView = view
            translationParams = params
        } catch (_: Exception) {
            translationView = null
            translationParams = null
        }
    }

    private fun removeTranslationView() {
        val view = translationView ?: return
        translationView = null
        translationParams = null
        try {
            windowManager.removeViewImmediate(view)
        } catch (_: Exception) {
            try {
                windowManager.removeView(view)
            } catch (_: Exception) {
            }
        }
    }

    private fun removeToastImmediate() {
        val view = toastView ?: return
        toastView = null
        try {
            windowManager.removeViewImmediate(view)
        } catch (_: Exception) {
            try {
                windowManager.removeView(view)
            } catch (_: Exception) {
            }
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

    private fun canDrawOverlays(): Boolean {
        return try {
            Settings.canDrawOverlays(appContext)
        } catch (_: Exception) {
            false
        }
    }

    private fun runOnMain(block: () -> Unit) {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            block()
        } else {
            mainHandler.post(block)
        }
    }

    companion object {
        private const val TOAST_INFO_DURATION_MS = 2400L
        private const val TOAST_ERROR_DURATION_MS = 3200L

        private const val COLOR_BG_WINDOW = 0xFFFFF8F2.toInt()
        private const val COLOR_BORDER_LIGHT = 0xFFF7DEC8.toInt()
        private const val COLOR_ACCENT = 0xFFFF9500.toInt()
        private const val COLOR_TEXT_PRIMARY = 0xFF1D1D1F.toInt()
        private const val COLOR_DANGER = 0xFFFF3B30.toInt()
        private const val COLOR_DANGER_BG = 0xFFFDECEB.toInt()
        private const val COLOR_DANGER_BORDER = 0xFFF5B8B4.toInt()
    }
}
