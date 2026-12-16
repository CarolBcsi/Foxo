package com.foxo.android

import android.Manifest
import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.OpenableColumns
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.ActivityResultLauncher
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import com.foxo.android.cache.SqliteTranslateCacheBackend
import com.foxo.android.cache.TranslateCacheStore
import com.foxo.android.capture.ScreenCaptureService
import com.foxo.android.config.CaptureMode
import com.foxo.android.config.FoxoConfigStore
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.TranslationMode
import com.foxo.android.pack.GamePack
import com.foxo.android.pack.GamePackManager
import com.foxo.android.pack.GamePackSummary
import com.foxo.android.pack.PackBuildStage
import com.foxo.android.pack.PackBuildUsage
import com.foxo.android.pack.PackBuilder
import com.foxo.android.pipeline.FoxoServiceBridge
import com.foxo.android.translation.AiTranslator
import com.foxo.android.translation.CancelToken
import com.foxo.android.ui.FoxoStrings
import com.foxo.android.ui.design.FoxoColors
import com.foxo.android.ui.design.FoxoDialog
import com.foxo.android.ui.design.FoxoHorizontalDivider
import com.foxo.android.ui.design.FoxoPageTransition
import com.foxo.android.ui.design.FoxoPulseStatusDot
import com.foxo.android.ui.design.FoxoTheme
import com.foxo.android.ui.design.FoxoToast
import com.foxo.android.ui.design.FoxoToastMessage
import com.foxo.android.ui.design.FoxoToastTone
import com.foxo.android.ui.design.FoxoTopTabBar
import com.foxo.android.ui.foxoStrings
import com.foxo.android.ui.screens.HomeScreen
import com.foxo.android.ui.screens.OnboardingWizard
import com.foxo.android.ui.screens.PackBuildStatusTone
import com.foxo.android.ui.screens.PackBuilderDialogState
import com.foxo.android.ui.screens.PackBuilderUiState
import com.foxo.android.ui.screens.PacksScreen
import com.foxo.android.ui.screens.PermissionSnapshot
import com.foxo.android.ui.screens.SettingsScreen
import com.foxo.android.updater.FoxoUpdater
import com.foxo.android.updater.UpdateStatus
import com.foxo.android.updater.UpdateUiState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.Locale
import java.util.concurrent.atomic.AtomicBoolean

private enum class MainTab(val key: String) {
    HOME("home"),
    SETTINGS("settings"),
    PACKS("packs"),
}

class MainActivity : ComponentActivity() {

    private lateinit var configStore: FoxoConfigStore
    @Volatile
    private var gamePackManager: GamePackManager? = null
    private lateinit var cacheStore: TranslateCacheStore
    private lateinit var aiTranslator: AiTranslator
    private val updater = FoxoUpdater()
    private val packBuilder = PackBuilder()
    private val updateCancelFlag = AtomicBoolean(false)
    private var updateJob: Job? = null
    private var packBuildJob: Job? = null
    private var packBuildCancelToken: CancelToken? = null
    private var pendingInstallApk: File? = null

    private var settingsState by mutableStateOf(FoxoSettings())
    private var packsState by mutableStateOf<List<GamePackSummary>>(emptyList())
    private var permissionsState by mutableStateOf(
        PermissionSnapshot(
            overlayGranted = false,
            notificationGranted = true,
            batteryOptimizationIgnored = false,
        )
    )
    private var activeTab by mutableStateOf(MainTab.HOME)
    private var settingsSubTabRequest by mutableStateOf<Pair<String, Long>?>(null)
    private var showOnboarding by mutableStateOf(false)
    private var toastMessage by mutableStateOf<FoxoToastMessage?>(null)
    private var lastCrashLog by mutableStateOf<String?>(null)
    private var updateUiState by mutableStateOf(UpdateUiState())
    private var packBuilderUiState by mutableStateOf(PackBuilderUiState())
    private var packDialogState by mutableStateOf<PackBuilderDialogState?>(null)

    private lateinit var projectionLauncher: ActivityResultLauncher<Intent>
    private lateinit var notificationPermissionLauncher: ActivityResultLauncher<String>
    private lateinit var importJsonLauncher: ActivityResultLauncher<Array<String>>
    private lateinit var importCsvTsvLauncher: ActivityResultLauncher<Array<String>>

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        FoxoCrashHandler.install(this)
        runCatching { enableEdgeToEdge() }

        configStore = FoxoConfigStore(this)
        cacheStore = TranslateCacheStore(SqliteTranslateCacheBackend(this))
        aiTranslator = AiTranslator()

        settingsState = configStore.load()
        permissionsState = readPermissionSnapshot()
        showOnboarding = !settingsState.onboardingCompleted
        lastCrashLog = FoxoCrashHandler.readLastCrash(this)

        registerActivityLaunchers()
        refreshGamePacksAsync()
        if (settingsState.autoCheckUpdate && lastCrashLog == null) {
            lifecycleScope.launch {
                delay(1500L)
                if (updateUiState.status == UpdateStatus.IDLE) {
                    triggerCheckUpdates(silent = true)
                }
            }
        }

        setContent {
            val runtime by FoxoServiceBridge.stateFlow.collectAsState()
            val settings = settingsState
            val strings = foxoStrings(settings.language)

            LaunchedEffect(runtime.activeMode, runtime.serviceRunning) {
                val persisted = configStore.load()
                if (persisted.captureMode != settingsState.captureMode ||
                    persisted.regionRect != settingsState.regionRect
                ) {
                    settingsState = persisted
                }
            }

            FoxoTheme(motionLevel = settings.motionLevel) {
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .safeDrawingPadding(),
                ) {
                    if (showOnboarding) {
                        OnboardingWizard(
                            settings = settings,
                            permissions = permissionsState,
                            strings = strings,
                            onRequestOverlayPermission = { openOverlayPermissionSettings() },
                            onRequestNotificationPermission = { requestNotificationPermission() },
                            onRequestBatteryOptimization = { openBatteryOptimizationSettings() },
                            onUpdateSettings = { updated -> persistAndSyncSettings(updated) },
                            onFinish = {
                                persistAndSyncSettings(settingsState.copy(onboardingCompleted = true))
                                showOnboarding = false
                            },
                            modifier = Modifier.fillMaxSize(),
                        )
                    } else {
                        Column(modifier = Modifier.fillMaxSize()) {
                            FoxoTopTabBar(
                                tabs = listOf(
                                    MainTab.HOME.key to strings.tabHome,
                                    MainTab.SETTINGS.key to strings.tabSettings,
                                    MainTab.PACKS.key to strings.tabPacks,
                                ),
                                selectedKey = activeTab.key,
                                onSelect = { key ->
                                    MainTab.entries.firstOrNull { it.key == key }?.let { activeTab = it }
                                },
                                trailingContent = {
                                    FoxoPulseStatusDot(active = runtime.serviceRunning)
                                },
                            )
                            FoxoHorizontalDivider()

                            FoxoPageTransition(
                                targetState = activeTab,
                                directionOf = { initial, target -> target.ordinal - initial.ordinal },
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .weight(1f),
                            ) { tab ->
                                when (tab) {
                                    MainTab.HOME -> HomeScreen(
                                        settings = settings,
                                        runtime = runtime,
                                        permissions = permissionsState,
                                        packs = packsState,
                                        strings = strings,
                                        onSelectCaptureMode = { mode ->
                                            val updated = settings.copy(captureMode = mode)
                                            persistAndSyncSettings(updated)
                                            if (runtime.serviceRunning) {
                                                FoxoServiceBridge.requestSwitchCaptureMode(mode)
                                            }
                                        },
                                        onOpenRegionSelector = {
                                            if (runtime.serviceRunning) {
                                                FoxoServiceBridge.requestOpenRegionSelector()
                                            } else {
                                                showToast(strings.regionSelectorNeedService, FoxoToastTone.INFO)
                                            }
                                        },
                                        onStartService = { handleStartFloatingService() },
                                        onStopService = {
                                            FoxoServiceBridge.requestStopService(this@MainActivity)
                                            showToast(strings.toastServiceStopped, FoxoToastTone.INFO)
                                        },
                                        onSinglePageNow = {
                                            FoxoServiceBridge.requestSinglePageTranslate()
                                            showToast(strings.toastSinglePageTriggered, FoxoToastTone.INFO)
                                        },
                                        onOpenPermissions = { showOnboarding = true },
                                        onUpdateSettings = { updated -> persistAndSyncSettings(updated) },
                                    )
                                    MainTab.SETTINGS -> SettingsScreen(
                                        settings = settings,
                                        cacheStore = cacheStore,
                                        aiTranslator = aiTranslator,
                                        updateState = updateUiState,
                                        strings = strings,
                                        onUpdateSettings = { updated -> persistAndSyncSettings(updated) },
                                        onReopenOnboarding = { showOnboarding = true },
                                        onCheckUpdate = { triggerCheckUpdates(silent = false) },
                                        onDownloadOrInstallUpdate = { triggerDownloadOrInstallUpdate() },
                                        onCancelUpdateDownload = { cancelUpdateDownload() },
                                        onOpenReleasePage = { url -> openExternalUrl(url) },
                                        onShowToast = { msg, tone -> showToast(msg, tone) },
                                        targetSubTabRequest = settingsSubTabRequest,
                                    )
                                    MainTab.PACKS -> PacksScreen(
                                        packs = packsState,
                                        activePackId = settings.activeGamePack,
                                        settings = settings,
                                        buildState = packBuilderUiState,
                                        dialogState = packDialogState,
                                        strings = strings,
                                        onSelectPack = { packId ->
                                            packDialogState = null
                                            persistAndSyncSettings(settings.copy(activeGamePack = packId))
                                            if (packId == "none") {
                                                showToast(strings.packDisabledToast, FoxoToastTone.INFO)
                                            } else {
                                                val name = packsState.firstOrNull { it.id == packId }?.name ?: packId
                                                showToast("${strings.packActivatedToast}: $name", FoxoToastTone.SUCCESS)
                                            }
                                        },
                                        onImportJson = {
                                            importJsonLauncher.launch(arrayOf("application/json", "text/plain", "*/*"))
                                        },
                                        onImportCsvTsv = {
                                            if (settings.activeGamePack.isBlank() || settings.activeGamePack == "none") {
                                                showToast(strings.packCsvNoTargetToast, FoxoToastTone.ERROR)
                                            } else {
                                                importCsvTsvLauncher.launch(
                                                    arrayOf("text/csv", "text/tab-separated-values", "text/plain", "*/*")
                                                )
                                            }
                                        },
                                        onGameNameChange = { v ->
                                            packBuilderUiState = packBuilderUiState.copy(gameName = v)
                                        },
                                        onReferenceTextChange = { v ->
                                            packBuilderUiState = packBuilderUiState.copy(referenceText = v)
                                        },
                                        onEnableSearchChange = { v ->
                                            packBuilderUiState = packBuilderUiState.copy(enableSearch = v)
                                        },
                                        onGoConfigureProvider = {
                                            settingsSubTabRequest = "translation" to System.nanoTime()
                                            activeTab = MainTab.SETTINGS
                                        },
                                        onRequestStartBuild = { requestStartPackBuild() },
                                        onConfirmStartBuild = { gameName, enableSearch ->
                                            packDialogState = null
                                            startPackBuild(gameName, enableSearch)
                                        },
                                        onCancelBuild = { cancelPackBuild() },
                                        onRequestUpdatePack = { pack -> requestUpdatePack(pack) },
                                        onConfirmStartUpdate = { packId, packName, enableSearch ->
                                            packDialogState = null
                                            startPackUpdate(packId, packName, enableSearch)
                                        },
                                        onRequestDeletePack = { pack ->
                                            packDialogState = PackBuilderDialogState.ConfirmDelete(pack.id, pack.name)
                                        },
                                        onConfirmDeletePack = { packId ->
                                            packDialogState = null
                                            deleteCustomPack(packId)
                                        },
                                        onConfirmSavePartial = { partial ->
                                            packDialogState = null
                                            savePartialPack(partial)
                                        },
                                        onDismissDialog = { packDialogState = null },
                                    )
                                }
                            }
                        }
                    }

                    FoxoToast(
                        message = toastMessage,
                        onDismiss = { toastMessage = null },
                        modifier = Modifier.align(Alignment.BottomCenter),
                    )

                    val activeCrashLog = lastCrashLog
                    if (activeCrashLog != null) {
                        FoxoDialog(
                            visible = true,
                            title = strings.crashDialogTitle,
                            message = strings.crashDialogHint,
                            confirmText = strings.btnCopyCrashLog,
                            cancelText = strings.close,
                            onConfirm = {
                                val cm = getSystemService(ClipboardManager::class.java)
                                cm?.setPrimaryClip(ClipData.newPlainText("FoxoCrashLog", activeCrashLog))
                                FoxoCrashHandler.clearLastCrash(this@MainActivity)
                                lastCrashLog = null
                                showToast(strings.toastCrashLogCopied, FoxoToastTone.SUCCESS)
                            },
                            onDismiss = {
                                FoxoCrashHandler.clearLastCrash(this@MainActivity)
                                lastCrashLog = null
                            },
                        ) {
                            val crashBoxShape = RoundedCornerShape(10.dp)
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .heightIn(max = 200.dp)
                                    .clip(crashBoxShape)
                                    .background(FoxoColors.CardBg)
                                    .border(1.dp, FoxoColors.BorderLight, crashBoxShape)
                                    .verticalScroll(rememberScrollState())
                                    .padding(10.dp),
                            ) {
                                Text(
                                    text = activeCrashLog,
                                    color = FoxoColors.TextSecondary,
                                    fontFamily = FontFamily.Monospace,
                                    fontSize = 11.sp,
                                    lineHeight = 15.sp,
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        permissionsState = readPermissionSnapshot()
        settingsState = configStore.load()
        refreshGamePacksAsync()
        val deferredApk = pendingInstallApk
        if (deferredApk != null && deferredApk.isFile) {
            val canInstall = Build.VERSION.SDK_INT < Build.VERSION_CODES.O ||
                runCatching { packageManager.canRequestPackageInstalls() }.getOrDefault(false)
            if (canInstall) {
                pendingInstallApk = null
                launchApkInstaller(deferredApk)
            }
        }
    }

    override fun onDestroy() {
        packBuildCancelToken?.cancel()
        packBuildJob?.cancel()
        super.onDestroy()
    }

    private fun requestStartPackBuild() {
        val pb = foxoStrings(settingsState.language).packBuilder
        if (packBuilderUiState.isRunning) {
            showToast(pb.packTaskBusyToast, FoxoToastTone.INFO)
            return
        }
        val gname = packBuilderUiState.gameName.trim()
        if (gname.isEmpty()) {
            showToast(pb.packNeedGameNameToast, FoxoToastTone.ERROR)
            return
        }
        val prov = PackBuilder.resolveProvider(settingsState)
        if (!prov.supported) {
            packDialogState = PackBuilderDialogState.ProviderUnsupported(prov.reason)
            return
        }
        packDialogState = PackBuilderDialogState.ConfirmBuild(
            gameName = gname,
            provider = prov,
            enableSearch = packBuilderUiState.enableSearch,
        )
    }

    private fun requestUpdatePack(pack: GamePackSummary) {
        val pb = foxoStrings(settingsState.language).packBuilder
        if (packBuilderUiState.isRunning) {
            showToast(pb.packTaskBusyToast, FoxoToastTone.INFO)
            return
        }
        packBuilderUiState = packBuilderUiState.copy(gameName = pack.name)
        val prov = PackBuilder.resolveProvider(settingsState)
        if (!prov.supported) {
            packDialogState = PackBuilderDialogState.ProviderUnsupported(prov.reason)
            return
        }
        packDialogState = PackBuilderDialogState.ConfirmUpdate(
            packId = pack.id,
            packName = pack.name,
            updatedAt = pack.updatedAt,
            provider = prov,
            enableSearch = packBuilderUiState.enableSearch,
        )
    }

    private fun startPackBuild(gameName: String, enableSearch: Boolean) {
        if (packBuilderUiState.isRunning) return
        val snapshotSettings = settingsState
        val strings = foxoStrings(snapshotSettings.language)
        val pb = strings.packBuilder
        val refText = packBuilderUiState.referenceText
        val token = CancelToken()
        packBuildCancelToken = token
        packBuildJob?.cancel()
        packBuilderUiState = packBuilderUiState.copy(
            isRunning = true,
            isUpdate = false,
            progressPercent = 8,
            statusText = String.format(Locale.US, pb.packPreparingBuildFmt, gameName),
            statusTone = PackBuildStatusTone.NEUTRAL,
            usage = PackBuildUsage(),
        )
        packBuildJob = lifecycleScope.launch {
            try {
                val res = withContext(Dispatchers.IO) {
                    val mgr = gamePackManager ?: GamePackManager.fromContext(applicationContext).also {
                        gamePackManager = it
                    }
                    packBuilder.buildGamePackWithAi(
                        gameName = gameName,
                        settings = snapshotSettings,
                        gamePackManager = mgr,
                        tier = "standard",
                        enableSearch = enableSearch,
                        referenceText = refText,
                        mergeExisting = true,
                        cancelToken = token,
                        onProgress = { step, total, stage, stageGame, usage ->
                            val stageText = formatStageText(strings, stage, stageGame)
                            val pct = (((step - 0.35f) / total.coerceAtLeast(1)) * 100f)
                                .toInt()
                                .coerceIn(10, 95)
                            runOnUiThread {
                                if (packBuildCancelToken === token) {
                                    packBuilderUiState = packBuilderUiState.copy(
                                        progressPercent = pct,
                                        statusText = "[$step/$total] $stageText",
                                        statusTone = PackBuildStatusTone.NEUTRAL,
                                        usage = usage,
                                    )
                                }
                            }
                        },
                    )
                }
                handlePackBuildFinished(res, strings)
            } catch (e: Exception) {
                val msg = e.message?.trim().orEmpty().ifBlank { e.javaClass.simpleName }
                handlePackBuildFailed(msg, strings)
            }
        }
    }

    private fun startPackUpdate(packId: String, packName: String, enableSearch: Boolean) {
        if (packBuilderUiState.isRunning) return
        val snapshotSettings = settingsState
        val strings = foxoStrings(snapshotSettings.language)
        val pb = strings.packBuilder
        val refText = packBuilderUiState.referenceText
        val token = CancelToken()
        packBuildCancelToken = token
        packBuildJob?.cancel()
        packBuilderUiState = packBuilderUiState.copy(
            isRunning = true,
            isUpdate = true,
            progressPercent = 8,
            statusText = String.format(Locale.US, pb.packPreparingUpdateFmt, packName),
            statusTone = PackBuildStatusTone.NEUTRAL,
            usage = PackBuildUsage(),
        )
        packBuildJob = lifecycleScope.launch {
            try {
                val res = withContext(Dispatchers.IO) {
                    val mgr = gamePackManager ?: GamePackManager.fromContext(applicationContext).also {
                        gamePackManager = it
                    }
                    packBuilder.updateGamePackWithAi(
                        packId = packId,
                        settings = snapshotSettings,
                        gamePackManager = mgr,
                        enableSearch = enableSearch,
                        referenceText = refText,
                        cancelToken = token,
                        onProgress = { step, total, stage, stageGame, usage ->
                            val stageText = formatStageText(strings, stage, stageGame)
                            val pct = (((step - 0.35f) / total.coerceAtLeast(1)) * 100f)
                                .toInt()
                                .coerceIn(10, 95)
                            runOnUiThread {
                                if (packBuildCancelToken === token) {
                                    packBuilderUiState = packBuilderUiState.copy(
                                        progressPercent = pct,
                                        statusText = "[$step/$total] $stageText",
                                        statusTone = PackBuildStatusTone.NEUTRAL,
                                        usage = usage,
                                    )
                                }
                            }
                        },
                    )
                }
                handlePackBuildFinished(res, strings)
            } catch (e: Exception) {
                val msg = e.message?.trim().orEmpty().ifBlank { e.javaClass.simpleName }
                handlePackBuildFailed(msg, strings)
            }
        }
    }

    private fun cancelPackBuild() {
        val pb = foxoStrings(settingsState.language).packBuilder
        packBuildCancelToken?.cancel()
        packBuilderUiState = packBuilderUiState.copy(statusText = pb.packStoppingStatus)
    }

    private suspend fun handlePackBuildFinished(res: com.foxo.android.pack.PackBuildResult, strings: FoxoStrings) {
        val pb = strings.packBuilder
        packBuildCancelToken = null
        packBuildJob = null
        if (res.cancelled) {
            packBuilderUiState = packBuilderUiState.copy(
                isRunning = false,
                progressPercent = 0,
                statusText = pb.packBuildStoppedStatus,
                statusTone = PackBuildStatusTone.NEUTRAL,
                usage = res.usage,
            )
            val partial = res.partialPack
            if (partial != null) {
                packDialogState = PackBuilderDialogState.SavePartial(partial, res.usage.totalTokens)
            }
            return
        }

        val summaries = withContext(Dispatchers.IO) {
            val mgr = gamePackManager ?: GamePackManager.fromContext(applicationContext).also {
                gamePackManager = it
            }
            mgr.listPackSummaries()
        }
        packsState = summaries
        FoxoServiceBridge.requestReloadGamePacks()

        when {
            res.isUpdate && res.upToDate -> {
                packBuilderUiState = packBuilderUiState.copy(
                    isRunning = false,
                    progressPercent = 100,
                    statusText = String.format(Locale.US, pb.packUpdateUpToDateStatusFmt, res.name),
                    statusTone = PackBuildStatusTone.SUCCESS,
                    usage = res.usage,
                )
                packDialogState = PackBuilderDialogState.UpdateUpToDate(res)
            }
            res.isUpdate -> {
                packBuilderUiState = packBuilderUiState.copy(
                    isRunning = false,
                    progressPercent = 100,
                    statusText = String.format(
                        Locale.US,
                        pb.packUpdateDoneStatusFmt,
                        res.name,
                        res.addedTerms,
                        res.addedEntries,
                    ),
                    statusTone = PackBuildStatusTone.SUCCESS,
                    usage = res.usage,
                )
                packDialogState = PackBuilderDialogState.UpdateCompleted(res)
            }
            else -> {
                packBuilderUiState = packBuilderUiState.copy(
                    isRunning = false,
                    progressPercent = 100,
                    statusText = String.format(
                        Locale.US,
                        pb.packBuildDoneStatusFmt,
                        res.name,
                        res.termsCount,
                        res.entriesCount,
                    ),
                    statusTone = PackBuildStatusTone.SUCCESS,
                    usage = res.usage,
                )
                packDialogState = PackBuilderDialogState.BuildCompleted(res)
            }
        }
    }

    private fun handlePackBuildFailed(errMsg: String, strings: FoxoStrings) {
        val pb = strings.packBuilder
        packBuildCancelToken = null
        packBuildJob = null
        packBuilderUiState = packBuilderUiState.copy(
            isRunning = false,
            progressPercent = 0,
            statusText = String.format(Locale.US, pb.packBuildFailedStatusFmt, errMsg),
            statusTone = PackBuildStatusTone.ERROR,
        )
        packDialogState = PackBuilderDialogState.BuildFailed(errMsg)
    }

    private fun savePartialPack(partial: GamePack) {
        val pb = foxoStrings(settingsState.language).packBuilder
        lifecycleScope.launch {
            val summaries = withContext(Dispatchers.IO) {
                val mgr = gamePackManager ?: GamePackManager.fromContext(applicationContext).also {
                    gamePackManager = it
                }
                mgr.savePackData(partial, mergeExisting = true)
                mgr.listPackSummaries()
            }
            packsState = summaries
            FoxoServiceBridge.requestReloadGamePacks()
            showToast(pb.packPartialSavedToast, FoxoToastTone.SUCCESS)
        }
    }

    private fun deleteCustomPack(packId: String) {
        val pb = foxoStrings(settingsState.language).packBuilder
        lifecycleScope.launch {
            val (deleted, summaries) = withContext(Dispatchers.IO) {
                val mgr = gamePackManager ?: GamePackManager.fromContext(applicationContext).also {
                    gamePackManager = it
                }
                val ok = mgr.deleteCustomPack(packId)
                if (ok) {
                    runCatching { cacheStore.clear(gamePack = packId) }
                }
                ok to mgr.listPackSummaries()
            }
            if (deleted) {
                packsState = summaries
                if (settingsState.activeGamePack == packId) {
                    val fallback = if (summaries.any { it.id == "azur_promilia" }) "azur_promilia" else "none"
                    persistAndSyncSettings(settingsState.copy(activeGamePack = fallback))
                }
                FoxoServiceBridge.requestReloadGamePacks()
                showToast(pb.packDeletedToast, FoxoToastTone.INFO)
            }
        }
    }

    private fun formatStageText(strings: FoxoStrings, stage: PackBuildStage, gameName: String): String {
        val pb = strings.packBuilder
        return when (stage) {
            PackBuildStage.S1_IDENTIFY -> pb.packStageIdentify
            PackBuildStage.S2_TERMS -> pb.packStageTerms
            PackBuildStage.S3_UI_ENTRIES -> pb.packStageUiEntries
            PackBuildStage.S4_VN_ENTRIES -> pb.packStageVnEntries
            PackBuildStage.S4_SLG_ENTRIES -> pb.packStageSlgEntries
            PackBuildStage.S4_OTHER_ENTRIES -> pb.packStageOtherEntries
            PackBuildStage.S4_RPG_ENTRIES -> pb.packStageRpgEntries
            PackBuildStage.UPD_S1_SEARCH -> String.format(Locale.US, pb.packStageUpdSearchFmt, gameName)
            PackBuildStage.UPD_S2_TERMS -> pb.packStageUpdTerms
            PackBuildStage.UPD_S3_ENTRIES -> pb.packStageUpdEntries
        }
    }

    private fun triggerCheckUpdates(silent: Boolean) {
        if (updateUiState.status == UpdateStatus.CHECKING || updateUiState.status == UpdateStatus.DOWNLOADING) {
            return
        }
        val strings = foxoStrings(settingsState.language)
        val isZh = !settingsState.language.lowercase().startsWith("en")
        val fallbackNotes = FoxoUpdater.defaultLocalReleaseNotes(zh = isZh)
        updateUiState = updateUiState.copy(
            status = UpdateStatus.CHECKING,
            errorMessage = "",
        )
        lifecycleScope.launch {
            val info = withContext(Dispatchers.IO) {
                updater.checkForUpdates(
                    currentVersion = BuildConfig.VERSION_NAME,
                    fallbackNotes = fallbackNotes,
                )
            }
            updateUiState = updateUiState.copy(
                status = info.status,
                info = info,
                downloadedBytes = 0L,
                totalBytes = 0L,
                downloadedApkPath = null,
                errorMessage = info.error,
            )
            when (info.status) {
                UpdateStatus.UPDATE_AVAILABLE -> {
                    showToast(
                        String.format(Locale.US, strings.toastUpdateAvailableFmt, info.latestVersion),
                        FoxoToastTone.INFO,
                    )
                }
                UpdateStatus.UP_TO_DATE -> if (!silent) {
                    showToast(strings.toastUpdateUpToDate, FoxoToastTone.SUCCESS)
                }
                UpdateStatus.ERROR -> if (!silent) {
                    showToast(
                        String.format(Locale.US, strings.updateStatusErrorFmt, info.error),
                        FoxoToastTone.ERROR,
                    )
                }
                else -> {}
            }
        }
    }

    private fun triggerDownloadOrInstallUpdate() {
        val state = updateUiState
        if (state.status == UpdateStatus.READY_TO_INSTALL && !state.downloadedApkPath.isNullOrBlank()) {
            val existing = File(state.downloadedApkPath)
            if (existing.isFile) {
                launchApkInstaller(existing)
                return
            }
        }
        val info = state.info ?: return
        if (info.assetUrl.isBlank() || state.status == UpdateStatus.DOWNLOADING) return

        val strings = foxoStrings(settingsState.language)
        updateCancelFlag.set(false)
        updateJob?.cancel()
        updateUiState = state.copy(
            status = UpdateStatus.DOWNLOADING,
            downloadedBytes = 0L,
            totalBytes = info.assetSize,
            downloadedApkPath = null,
            errorMessage = "",
        )
        updateJob = lifecycleScope.launch {
            val updateDir = File(cacheDir, "updates")
            val result = withContext(Dispatchers.IO) {
                updater.downloadApk(
                    info = info,
                    targetDir = updateDir,
                    cancelFlag = updateCancelFlag,
                    onProgress = { dl, total ->
                        runOnUiThread {
                            if (updateUiState.status == UpdateStatus.DOWNLOADING) {
                                updateUiState = updateUiState.copy(
                                    downloadedBytes = dl,
                                    totalBytes = total,
                                )
                            }
                        }
                    },
                )
            }
            result.onSuccess { apkFile ->
                updateUiState = updateUiState.copy(
                    status = UpdateStatus.READY_TO_INSTALL,
                    downloadedApkPath = apkFile.absolutePath,
                )
                launchApkInstaller(apkFile)
            }.onFailure { err ->
                if (err is FoxoUpdater.CancelledException || updateCancelFlag.get()) {
                    updateUiState = updateUiState.copy(
                        status = UpdateStatus.UPDATE_AVAILABLE,
                        downloadedBytes = 0L,
                        downloadedApkPath = null,
                    )
                    showToast(strings.toastUpdateDownloadCancelled, FoxoToastTone.INFO)
                } else {
                    val msg = err.message?.trim().orEmpty().ifBlank { err.javaClass.simpleName }
                    updateUiState = updateUiState.copy(
                        status = UpdateStatus.ERROR,
                        errorMessage = msg,
                    )
                    showToast(String.format(Locale.US, strings.updateStatusErrorFmt, msg), FoxoToastTone.ERROR)
                }
            }
        }
    }

    private fun cancelUpdateDownload() {
        updateCancelFlag.set(true)
    }

    private fun launchApkInstaller(apkFile: File) {
        val strings = foxoStrings(settingsState.language)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val canInstall = runCatching { packageManager.canRequestPackageInstalls() }.getOrDefault(false)
            if (!canInstall) {
                pendingInstallApk = apkFile
                showToast(strings.toastNeedInstallPerm, FoxoToastTone.INFO)
                val permIntent = Intent(
                    Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:$packageName"),
                )
                runCatching { startActivity(permIntent) }
                return
            }
        }
        val started = runCatching {
            startActivity(updater.buildInstallIntent(this, apkFile))
            true
        }.getOrDefault(false)
        if (!started) {
            showToast(strings.toastUpdateInstallFailed, FoxoToastTone.ERROR)
        }
    }

    private fun openExternalUrl(url: String) {
        if (url.isBlank()) return
        runCatching {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        }
    }

    private fun refreshGamePacksAsync() {
        lifecycleScope.launch {
            val summaries = withContext(Dispatchers.IO) {
                runCatching {
                    val existing = gamePackManager
                    val mgr = if (existing == null) {
                        GamePackManager.fromContext(applicationContext).also { gamePackManager = it }
                    } else {
                        existing.also { it.reload() }
                    }
                    mgr.listPackSummaries()
                }.getOrDefault(emptyList())
            }
            packsState = summaries
        }
    }

    private fun registerActivityLaunchers() {
        projectionLauncher = registerForActivityResult(
            ActivityResultContracts.StartActivityForResult()
        ) { result ->
            val strings = foxoStrings(settingsState.language)
            val data = result.data
            if (result.resultCode == Activity.RESULT_OK && data != null) {
                ScreenCaptureService.startWithProjection(this, result.resultCode, data)
                showToast(strings.toastServiceStarted, FoxoToastTone.SUCCESS)
            } else {
                showToast(strings.toastProjectionDenied, FoxoToastTone.INFO)
            }
        }

        notificationPermissionLauncher = registerForActivityResult(
            ActivityResultContracts.RequestPermission()
        ) {
            permissionsState = readPermissionSnapshot()
        }

        importJsonLauncher = registerForActivityResult(
            ActivityResultContracts.OpenDocument()
        ) { uri ->
            if (uri != null) {
                importPackJsonFromUri(uri)
            }
        }

        importCsvTsvLauncher = registerForActivityResult(
            ActivityResultContracts.OpenDocument()
        ) { uri ->
            if (uri != null) {
                importEntriesFromUri(uri)
            }
        }
    }

    private fun handleStartFloatingService() {
        val strings = foxoStrings(settingsState.language)
        permissionsState = readPermissionSnapshot()
        if (!permissionsState.overlayGranted) {
            showToast(strings.toastNeedOverlayPerm, FoxoToastTone.ERROR)
            openOverlayPermissionSettings()
            return
        }

        if (settingsState.captureMode == CaptureMode.SINGLE_APP &&
            Build.VERSION.SDK_INT < Build.VERSION_CODES.UPSIDE_DOWN_CAKE
        ) {
            showToast(strings.toastAndroid14Fallback, FoxoToastTone.INFO)
        }

        val isLocalEndpoint = "localhost" in settingsState.ai.baseUrl.lowercase() ||
            "127.0.0.1" in settingsState.ai.baseUrl.lowercase()
        if (settingsState.translationMode == TranslationMode.ONLINE &&
            settingsState.ai.apiKey.isBlank() &&
            !isLocalEndpoint
        ) {
            showToast(strings.toastNeedApiKey, FoxoToastTone.INFO)
        }

        persistAndSyncSettings(settingsState)
        val intent = ScreenCaptureService.createProjectionIntent(this, settingsState.captureMode)
        projectionLauncher.launch(intent)
    }

    private fun persistAndSyncSettings(updated: FoxoSettings) {
        val saved = configStore.save(updated)
        settingsState = saved
        FoxoServiceBridge.updateSettings(saved)
    }

    private fun showToast(text: String, tone: FoxoToastTone = FoxoToastTone.INFO) {
        toastMessage = FoxoToastMessage(text = text, tone = tone)
    }

    private fun readPermissionSnapshot(): PermissionSnapshot {
        val overlay = runCatching { Settings.canDrawOverlays(this) }.getOrDefault(false)
        val notif = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            runCatching {
                ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) ==
                    PackageManager.PERMISSION_GRANTED
            }.getOrDefault(false)
        } else {
            true
        }
        val battery = runCatching {
            val pm = getSystemService(PowerManager::class.java)
            pm?.isIgnoringBatteryOptimizations(packageName) ?: false
        }.getOrDefault(false)
        return PermissionSnapshot(
            overlayGranted = overlay,
            notificationGranted = notif,
            batteryOptimizationIgnored = battery,
        )
    }

    private fun openOverlayPermissionSettings() {
        val intent = Intent(
            Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
            Uri.parse("package:$packageName"),
        )
        try {
            startActivity(intent)
        } catch (_: Exception) {
            startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName")))
        }
    }

    private fun requestNotificationPermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        } else {
            val intent = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).apply {
                putExtra(Settings.EXTRA_APP_PACKAGE, packageName)
            }
            try {
                startActivity(intent)
            } catch (_: Exception) {
            }
        }
    }

    private fun openBatteryOptimizationSettings() {
        val hasDirectPerm = ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
        ) == PackageManager.PERMISSION_GRANTED
        val primary = if (hasDirectPerm) {
            Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName"))
        } else {
            Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
        }
        try {
            startActivity(primary)
        } catch (_: Exception) {
            try {
                startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
            } catch (_: Exception) {
                startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName")))
            }
        }
    }

    private fun importPackJsonFromUri(uri: Uri) {
        val strings = foxoStrings(settingsState.language)
        lifecycleScope.launch {
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    val raw = contentResolver.openInputStream(uri)?.bufferedReader(Charsets.UTF_8)?.use {
                        it.readText()
                    } ?: error("Empty file")
                    val fallbackId = extractBaseName(uri)
                        .replace(Regex("""[^a-zA-Z0-9_-]"""), "_")
                        .ifBlank { "custom_pack" }
                    val mgr = gamePackManager ?: GamePackManager.fromContext(applicationContext).also {
                        gamePackManager = it
                    }
                    val imported = mgr.importPackFromJson(raw, fallbackId)
                    imported to mgr.listPackSummaries()
                }
            }
            result.onSuccess { (imported, summaries) ->
                val (pack, count) = imported
                packsState = summaries
                persistAndSyncSettings(settingsState.copy(activeGamePack = pack.packId))
                FoxoServiceBridge.requestReloadGamePacks()
                showToast("${strings.packImportedToast}: ${pack.name} ($count)", FoxoToastTone.SUCCESS)
            }.onFailure {
                showToast(strings.packImportFailedToast, FoxoToastTone.ERROR)
            }
        }
    }

    private fun importEntriesFromUri(uri: Uri) {
        val strings = foxoStrings(settingsState.language)
        val targetPackId = settingsState.activeGamePack
        lifecycleScope.launch {
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    val raw = contentResolver.openInputStream(uri)?.bufferedReader(Charsets.UTF_8)?.use {
                        it.readText()
                    } ?: error("Empty file")
                    val fileName = queryDisplayName(uri).lowercase()
                    val firstLine = raw.lineSequence().firstOrNull { it.isNotBlank() }.orEmpty()
                    val isTsv = fileName.endsWith(".tsv") || firstLine.count { it == '\t' } > firstLine.count { it == ',' }
                    val mgr = gamePackManager ?: GamePackManager.fromContext(applicationContext).also {
                        gamePackManager = it
                    }
                    val added = mgr.importEntriesFromCsvOrTsv(targetPackId, raw, isTsv)
                    added to mgr.listPackSummaries()
                }
            }
            result.onSuccess { (added, summaries) ->
                if (added > 0) {
                    packsState = summaries
                    FoxoServiceBridge.requestReloadGamePacks()
                    FoxoServiceBridge.updateSettings(settingsState)
                    showToast("${strings.packCsvImportedToast}: $added", FoxoToastTone.SUCCESS)
                } else {
                    showToast(strings.packImportFailedToast, FoxoToastTone.ERROR)
                }
            }.onFailure {
                showToast(strings.packImportFailedToast, FoxoToastTone.ERROR)
            }
        }
    }

    private fun queryDisplayName(uri: Uri): String {
        return try {
            contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cur ->
                if (cur.moveToFirst()) cur.getString(0).orEmpty() else ""
            }.orEmpty()
        } catch (_: Exception) {
            ""
        }
    }

    private fun extractBaseName(uri: Uri): String {
        val name = queryDisplayName(uri).ifBlank { uri.lastPathSegment.orEmpty() }
        return name.substringAfterLast('/').substringBeforeLast('.')
    }
}
