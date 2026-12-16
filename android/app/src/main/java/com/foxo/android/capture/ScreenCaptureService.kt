package com.foxo.android.capture

import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.content.res.Configuration
import android.media.projection.MediaProjectionConfig
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import com.foxo.android.MainActivity
import com.foxo.android.R
import com.foxo.android.cache.SqliteTranslateCacheBackend
import com.foxo.android.cache.TranslateCacheStore
import com.foxo.android.config.CaptureMode
import com.foxo.android.config.FoxoConfigStore
import com.foxo.android.config.FoxoSettings
import com.foxo.android.overlay.OverlayManager
import com.foxo.android.pack.GamePackManager
import com.foxo.android.pipeline.FloatingState
import com.foxo.android.pipeline.FoxoServiceBridge
import com.foxo.android.pipeline.OverlayActions
import com.foxo.android.pipeline.OverlayRenderItem
import com.foxo.android.pipeline.PipelineCallbacks
import com.foxo.android.pipeline.TranslationPipeline
import com.foxo.android.translation.AiTranslator

class ScreenCaptureService : Service() {

    private val mainHandler = Handler(Looper.getMainLooper())

    private lateinit var configStore: FoxoConfigStore
    private lateinit var gamePackManager: GamePackManager
    private lateinit var cacheStore: TranslateCacheStore
    private lateinit var aiTranslator: AiTranslator

    private var currentSettings: FoxoSettings = FoxoSettings()
    private var overlayHidden: Boolean = false
    private var capturer: MediaProjectionCapturer? = null
    private var pipeline: TranslationPipeline? = null
    private var overlayManager: OverlayManager? = null
    private var foregroundStarted: Boolean = false
    private var lastConfigOrientation: Int = Configuration.ORIENTATION_UNDEFINED

    private val overlayActions = object : OverlayActions {
        override fun onSingleTap() {
            val state = pipeline?.getFloatingState() ?: FloatingState.IDLE
            if (state == FloatingState.IDLE) {
                triggerSinglePageTranslate()
            } else {
                stopOrClearTranslation()
            }
        }

        override fun onLongPressAuto() {
            val state = pipeline?.getFloatingState() ?: FloatingState.IDLE
            if (state == FloatingState.AUTO_RUNNING) {
                stopOrClearTranslation()
            } else {
                startAutoTranslate()
            }
        }

        override fun onSwitchMode(mode: CaptureMode) {
            switchCaptureMode(mode)
        }

        override fun onSelectRegion() {
            openRegionSelector()
        }

        override fun onToggleOverlayHidden() {
            toggleOverlayVisibility()
        }

        override fun onOpenSettings() {
            val launchIntent = Intent(this@ScreenCaptureService, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or
                    Intent.FLAG_ACTIVITY_SINGLE_TOP or
                    Intent.FLAG_ACTIVITY_CLEAR_TOP
            }
            startActivity(launchIntent)
        }

        override fun onStopService() {
            stopServiceCleanly()
        }
    }

    private val pipelineCallbacks = object : PipelineCallbacks {
        override fun onFloatingStateChanged(state: FloatingState) {
            overlayManager?.setFloatingState(state)
            FoxoServiceBridge.updateSnapshot {
                it.copy(
                    floatingState = state,
                    lastError = if (state == FloatingState.TRANSLATING || state == FloatingState.AUTO_RUNNING) {
                        ""
                    } else {
                        it.lastError
                    },
                )
            }
        }

        override fun onOverlayItemsReady(items: List<OverlayRenderItem>, settings: FoxoSettings) {
            overlayManager?.showOverlayItems(items, settings)
            if (overlayHidden) {
                overlayManager?.setOverlayVisible(false)
            }
        }

        override fun onClearOverlay() {
            overlayManager?.clearOverlay()
        }

        override fun onSetOverlayVisible(visible: Boolean) {
            if (!overlayHidden || !visible) {
                overlayManager?.setOverlayVisible(visible)
            }
        }

        override fun onMetricsUpdated(ttftMs: Int?, totalMs: Int?, itemCount: Int) {
            FoxoServiceBridge.updateSnapshot {
                it.copy(
                    lastTtftMs = ttftMs ?: it.lastTtftMs,
                    lastTotalMs = totalMs ?: it.lastTotalMs,
                    lastItemCount = itemCount,
                )
            }
        }

        override fun onError(message: String) {
            FoxoServiceBridge.updateSnapshot { it.copy(lastError = message) }
            overlayManager?.showStatusToast(message, isError = true)
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        ensureNotificationChannel(this)
        configStore = FoxoConfigStore(this)
        currentSettings = configStore.load()
        gamePackManager = GamePackManager.fromContext(this)
        cacheStore = TranslateCacheStore(SqliteTranslateCacheBackend(this))
        aiTranslator = AiTranslator()
        lastConfigOrientation = resources.configuration.orientation
        FoxoServiceBridge.bindService(this)
        FoxoServiceBridge.updateSnapshot {
            it.copy(
                activeMode = currentSettings.captureMode,
                activeTier = currentSettings.performanceTier,
            )
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopServiceCleanly()
                return START_NOT_STICKY
            }
            ACTION_START -> {
                val resultCode = intent.getIntExtra(EXTRA_RESULT_CODE, Activity.RESULT_CANCELED)
                val resultData: Intent? = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                    intent.getParcelableExtra(EXTRA_RESULT_DATA, Intent::class.java)
                } else {
                    @Suppress("DEPRECATION")
                    intent.getParcelableExtra(EXTRA_RESULT_DATA)
                }

                // Android 14+ requires valid MediaProjection consent before entering mediaProjection FGS type.
                if (resultCode != Activity.RESULT_OK || resultData == null) {
                    FoxoServiceBridge.updateSnapshot {
                        it.copy(
                            serviceRunning = false,
                            floatingState = FloatingState.IDLE,
                            lastError = localizedText(
                                zh = "未获得录屏授权，无法启动翻译服务",
                                en = "Screen capture permission is required to start Foxo",
                            ),
                        )
                    }
                    stopSelf()
                    return START_NOT_STICKY
                }

                startProjectionSession(resultCode, resultData)
                return START_STICKY
            }
            else -> {
                // Do not enter FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION without user consent.
                if (!foregroundStarted) {
                    stopSelf()
                }
                return START_NOT_STICKY
            }
        }
    }

    private fun startProjectionSession(resultCode: Int, resultData: Intent) {
        currentSettings = configStore.load()

        // Enter FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION immediately before getMediaProjection().
        val notification = buildNotification()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION,
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
        foregroundStarted = true

        teardownSessionComponents()

        val projectionMgr = getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        val projection = try {
            projectionMgr.getMediaProjection(resultCode, resultData)
        } catch (e: Exception) {
            FoxoServiceBridge.updateSnapshot {
                it.copy(
                    serviceRunning = false,
                    floatingState = FloatingState.IDLE,
                    lastError = e.message?.take(120).orEmpty().ifBlank { "MediaProjection start failed" },
                )
            }
            stopServiceCleanly()
            return
        }

        if (projection == null) {
            FoxoServiceBridge.updateSnapshot {
                it.copy(
                    serviceRunning = false,
                    floatingState = FloatingState.IDLE,
                    lastError = localizedText(
                        zh = "无法创建屏幕捕获会话",
                        en = "Failed to initialize MediaProjection session",
                    ),
                )
            }
            stopServiceCleanly()
            return
        }

        val newCapturer = try {
            MediaProjectionCapturer(
                context = this,
                mediaProjection = projection,
                onProjectionStopped = {
                    runOnMain {
                        stopServiceCleanly()
                    }
                },
            )
        } catch (e: Exception) {
            try {
                projection.stop()
            } catch (_: Exception) {
            }
            FoxoServiceBridge.updateSnapshot {
                it.copy(
                    serviceRunning = false,
                    floatingState = FloatingState.IDLE,
                    lastError = e.message?.take(120).orEmpty().ifBlank { "VirtualDisplay init failed" },
                )
            }
            stopServiceCleanly()
            return
        }
        capturer = newCapturer

        val newOverlay = OverlayManager(this, overlayActions).apply {
            attachFloatingLogo(currentSettings)
            setFloatingState(FloatingState.IDLE)
            setOverlayVisible(!overlayHidden)
        }
        overlayManager = newOverlay

        val newPipeline = TranslationPipeline(
            context = this,
            capturer = newCapturer,
            gamePackManager = gamePackManager,
            cacheStore = cacheStore,
            aiTranslator = aiTranslator,
            callbacks = pipelineCallbacks,
            initialSettings = currentSettings,
        )
        newPipeline.setUserOverlayHidden(overlayHidden)
        pipeline = newPipeline

        FoxoServiceBridge.updateSnapshot {
            it.copy(
                serviceRunning = true,
                floatingState = FloatingState.IDLE,
                overlayHidden = overlayHidden,
                activeMode = currentSettings.captureMode,
                activeTier = currentSettings.performanceTier,
                lastError = "",
            )
        }
    }

    internal fun applySettings(settings: FoxoSettings) {
        val safe = settings.clamped()
        runOnMain {
            val packChanged = safe.activeGamePack != currentSettings.activeGamePack
            currentSettings = safe
            if (packChanged) {
                pipeline?.reloadGamePacksAsync()
            }
            pipeline?.updateSettings(safe)
            overlayManager?.updateSettings(safe)
            FoxoServiceBridge.updateSnapshot {
                it.copy(
                    activeMode = safe.captureMode,
                    activeTier = safe.performanceTier,
                )
            }
        }
    }

    internal fun reloadGamePacks() {
        runOnMain {
            val p = pipeline
            if (p != null) {
                p.reloadGamePacksAsync()
            } else {
                Thread {
                    try {
                        gamePackManager.reload()
                    } catch (_: Exception) {
                    }
                }.apply {
                    isDaemon = true
                    name = "foxo-pack-reload"
                    start()
                }
            }
        }
    }

    internal fun triggerSinglePageTranslate() {
        runOnMain {
            if (overlayHidden) {
                overlayHidden = false
                pipeline?.setUserOverlayHidden(false)
                overlayManager?.setOverlayVisible(true)
                FoxoServiceBridge.updateSnapshot { it.copy(overlayHidden = false) }
            }
            pipeline?.triggerSinglePage()
        }
    }

    internal fun stopOrClearTranslation() {
        runOnMain {
            pipeline?.stopAndClear()
            FoxoServiceBridge.updateSnapshot {
                it.copy(floatingState = FloatingState.IDLE)
            }
        }
    }

    internal fun startAutoTranslate() {
        runOnMain {
            if (overlayHidden) {
                overlayHidden = false
                pipeline?.setUserOverlayHidden(false)
                overlayManager?.setOverlayVisible(true)
                FoxoServiceBridge.updateSnapshot { it.copy(overlayHidden = false) }
            }
            pipeline?.startAutoTranslate()
            overlayManager?.showStatusToast(
                localizedText(
                    zh = "已开启自动翻译",
                    en = "Auto translation started",
                )
            )
        }
    }

    internal fun toggleOverlayVisibility() {
        runOnMain {
            overlayHidden = !overlayHidden
            pipeline?.setUserOverlayHidden(overlayHidden)
            overlayManager?.setOverlayVisible(!overlayHidden)
            FoxoServiceBridge.updateSnapshot {
                it.copy(overlayHidden = overlayHidden)
            }
            overlayManager?.showStatusToast(
                if (overlayHidden) {
                    localizedText(zh = "已隐藏译文覆盖层", en = "Overlay hidden")
                } else {
                    localizedText(zh = "已显示译文覆盖层", en = "Overlay visible")
                }
            )
        }
    }

    internal fun switchCaptureMode(mode: CaptureMode) {
        runOnMain {
            val effectiveMode = if (mode == CaptureMode.SINGLE_APP &&
                Build.VERSION.SDK_INT < Build.VERSION_CODES.UPSIDE_DOWN_CAKE
            ) {
                overlayManager?.showStatusToast(
                    localizedText(
                        zh = "单应用模式需要 Android 14 及以上系统",
                        en = "Single-app capture requires Android 14+",
                    ),
                    isError = true,
                )
                return@runOnMain
            } else {
                mode
            }

            val updated = configStore.save(currentSettings.copy(captureMode = effectiveMode))
            currentSettings = updated
            pipeline?.updateSettings(updated)
            overlayManager?.updateSettings(updated)
            FoxoServiceBridge.updateSnapshot {
                it.copy(activeMode = effectiveMode)
            }
            val label = when (effectiveMode) {
                CaptureMode.FULLSCREEN -> localizedText(zh = "已切换为全屏模式", en = "Switched to Fullscreen mode")
                CaptureMode.REGION -> localizedText(zh = "已切换为选区模式", en = "Switched to Region mode")
                CaptureMode.SINGLE_APP -> localizedText(zh = "已切换为单应用模式", en = "Switched to Single App mode")
            }
            overlayManager?.showStatusToast(label)
        }
    }

    internal fun openRegionSelector() {
        runOnMain {
            val mgr = overlayManager ?: return@runOnMain
            pipeline?.stopAndClear()
            mgr.showRegionSelector(
                initial = currentSettings.regionRect,
                onConfirm = { rect ->
                    val updated = configStore.save(
                        currentSettings.copy(
                            captureMode = CaptureMode.REGION,
                            regionRect = rect.normalized(),
                        )
                    )
                    currentSettings = updated
                    pipeline?.updateSettings(updated)
                    overlayManager?.updateSettings(updated)
                    FoxoServiceBridge.updateSnapshot {
                        it.copy(activeMode = CaptureMode.REGION)
                    }
                    overlayManager?.showStatusToast(
                        localizedText(zh = "已更新翻译选区", en = "Translation region updated")
                    )
                },
                onCancel = {},
            )
        }
    }

    internal fun stopServiceCleanly() {
        runOnMain {
            teardownSessionComponents()
            FoxoServiceBridge.updateSnapshot {
                it.copy(
                    serviceRunning = false,
                    floatingState = FloatingState.IDLE,
                    overlayHidden = false,
                )
            }
            if (foregroundStarted) {
                foregroundStarted = false
                try {
                    stopForeground(STOP_FOREGROUND_REMOVE)
                } catch (_: Exception) {
                }
            }
            stopSelf()
        }
    }

    private fun runOnMain(block: () -> Unit) {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            block()
        } else {
            mainHandler.post(block)
        }
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        val newOrientation = newConfig.orientation
        if (newOrientation != lastConfigOrientation) {
            lastConfigOrientation = newOrientation
        }
        capturer?.refreshDisplayMetrics()
        pipeline?.onDisplayConfigChanged()
        overlayManager?.updateSettings(currentSettings)
    }

    override fun onDestroy() {
        teardownSessionComponents()
        FoxoServiceBridge.bindService(null)
        FoxoServiceBridge.updateSnapshot {
            it.copy(
                serviceRunning = false,
                floatingState = FloatingState.IDLE,
                overlayHidden = false,
            )
        }
        super.onDestroy()
    }

    private fun teardownSessionComponents() {
        try {
            pipeline?.close()
        } catch (_: Exception) {
        }
        pipeline = null

        try {
            capturer?.release()
        } catch (_: Exception) {
        }
        capturer = null

        try {
            overlayManager?.detachAll()
        } catch (_: Exception) {
        }
        overlayManager = null
    }

    private fun localizedText(zh: String, en: String): String {
        return if (currentSettings.language == "en") en else zh
    }

    private fun buildNotification(): Notification {
        val launchIntent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pendingIntent = PendingIntent.getActivity(
            this,
            0,
            launchIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        return Notification.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_foxo)
            .setContentTitle(getString(R.string.service_notif_title))
            .setContentText(getString(R.string.service_notif_body))
            .setContentIntent(pendingIntent)
            .setOngoing(true)
            .build()
    }

    companion object {
        const val CHANNEL_ID = "foxo_screen_capture"
        const val NOTIFICATION_ID = 1001
        const val ACTION_START = "com.foxo.android.action.START_CAPTURE"
        const val ACTION_STOP = "com.foxo.android.action.STOP_CAPTURE"
        const val EXTRA_RESULT_CODE = "com.foxo.android.extra.RESULT_CODE"
        const val EXTRA_RESULT_DATA = "com.foxo.android.extra.RESULT_DATA"

        fun createProjectionIntent(context: Context, mode: CaptureMode): Intent {
            val mgr = context.getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
            return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                val config = when (mode) {
                    CaptureMode.SINGLE_APP -> MediaProjectionConfig.createConfigForUserChoice()
                    CaptureMode.FULLSCREEN, CaptureMode.REGION -> MediaProjectionConfig.createConfigForDefaultDisplay()
                }
                mgr.createScreenCaptureIntent(config)
            } else {
                mgr.createScreenCaptureIntent()
            }
        }

        fun startWithProjection(context: Context, resultCode: Int, data: Intent) {
            val intent = Intent(context, ScreenCaptureService::class.java).apply {
                action = ACTION_START
                putExtra(EXTRA_RESULT_CODE, resultCode)
                putExtra(EXTRA_RESULT_DATA, data)
            }
            context.startForegroundService(intent)
        }

        fun stop(context: Context) {
            val intent = Intent(context, ScreenCaptureService::class.java).apply {
                action = ACTION_STOP
            }
            try {
                context.startService(intent)
            } catch (_: Exception) {
                context.stopService(Intent(context, ScreenCaptureService::class.java))
            }
        }

        fun ensureNotificationChannel(context: Context) {
            val mgr = context.getSystemService(NotificationManager::class.java) ?: return
            if (mgr.getNotificationChannel(CHANNEL_ID) == null) {
                val channel = NotificationChannel(
                    CHANNEL_ID,
                    context.getString(R.string.service_channel_name),
                    NotificationManager.IMPORTANCE_LOW,
                ).apply {
                    setShowBadge(false)
                }
                mgr.createNotificationChannel(channel)
            }
        }
    }
}
