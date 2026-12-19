package com.foxo.android.pipeline

import android.content.Context
import androidx.compose.runtime.Immutable
import com.foxo.android.capture.ScreenCaptureService
import com.foxo.android.config.CaptureMode
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.PerformanceTier
import com.foxo.android.ocr.BoxColorStyle
import com.foxo.android.ocr.TextAlign
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import java.util.concurrent.atomic.AtomicReference

enum class FloatingState {
    IDLE,
    TRANSLATING,
    SINGLE_PAGE_SHOWN,
    AUTO_RUNNING,
}

@Immutable
data class OverlayRenderItem(
    val x1: Float,
    val y1: Float,
    val x2: Float,
    val y2: Float,
    val translatedText: String,
    val lineHeight: Float,
    val lineCount: Int,
    val align: TextAlign,
    val anchorCx: Float,
    val style: BoxColorStyle,
)

@Immutable
data class RuntimeSnapshot(
    val serviceRunning: Boolean = false,
    val floatingState: FloatingState = FloatingState.IDLE,
    val overlayHidden: Boolean = false,
    val activeMode: CaptureMode = CaptureMode.FULLSCREEN,
    val activeTier: PerformanceTier = PerformanceTier.HIGH,
    val lastTtftMs: Int? = null,
    val lastTotalMs: Int? = null,
    val lastItemCount: Int = 0,
    val lastError: String = "",
    val configRevision: Long = 0L,
)

interface OverlayActions {
    fun onSingleTap()
    fun onLongPressAuto()
    fun onSwitchMode(mode: CaptureMode)
    fun onSelectRegion()
    fun onToggleOverlayHidden()
    fun onOpenSettings()
    fun onStopService()
}

object FoxoServiceBridge {
    private val _stateFlow = MutableStateFlow(RuntimeSnapshot())
    val stateFlow: StateFlow<RuntimeSnapshot> = _stateFlow.asStateFlow()

    private val serviceRef = AtomicReference<ScreenCaptureService?>(null)

    internal fun bindService(service: ScreenCaptureService?) {
        serviceRef.set(service)
    }

    internal fun unbindService(service: ScreenCaptureService) {
        serviceRef.compareAndSet(service, null)
    }

    internal fun updateSnapshot(transform: (RuntimeSnapshot) -> RuntimeSnapshot) {
        _stateFlow.update(transform)
    }

    fun updateSettings(settings: FoxoSettings) {
        val safe = settings.clamped()
        _stateFlow.update {
            it.copy(
                activeMode = safe.captureMode,
                activeTier = safe.performanceTier,
            )
        }
        serviceRef.get()?.applySettings(safe)
    }

    fun requestSinglePageTranslate() {
        serviceRef.get()?.triggerSinglePageTranslate()
    }

    fun requestStopOrClear() {
        serviceRef.get()?.stopOrClearTranslation()
    }

    fun requestStartAutoTranslate() {
        serviceRef.get()?.startAutoTranslate()
    }

    fun requestToggleOverlayVisibility() {
        serviceRef.get()?.toggleOverlayVisibility()
    }

    fun requestSwitchCaptureMode(mode: CaptureMode) {
        val service = serviceRef.get()
        if (service != null) {
            service.switchCaptureMode(mode)
        } else {
            _stateFlow.update { it.copy(activeMode = mode) }
        }
    }

    fun requestOpenRegionSelector() {
        serviceRef.get()?.openRegionSelector()
    }

    fun requestReloadGamePacks() {
        serviceRef.get()?.reloadGamePacks()
    }

    fun requestStopService(context: Context) {
        val service = serviceRef.get()
        if (service != null) {
            service.stopServiceCleanly()
        } else {
            ScreenCaptureService.stop(context)
        }
    }
}
