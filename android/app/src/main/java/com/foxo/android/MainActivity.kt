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
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.lifecycleScope
import com.foxo.android.capture.ScreenCaptureService
import com.foxo.android.config.CaptureMode
import com.foxo.android.config.TranslationMode
import com.foxo.android.pack.PackSyncMode
import com.foxo.android.pack.slugifyPackId
import com.foxo.android.pipeline.FoxoServiceBridge
import com.foxo.android.ui.design.FoxoBadgePill
import com.foxo.android.ui.design.FoxoColors
import com.foxo.android.ui.design.FoxoDialog
import com.foxo.android.ui.design.FoxoHorizontalDivider
import com.foxo.android.ui.design.FoxoPageTransition
import com.foxo.android.ui.design.FoxoPulseStatusDot
import com.foxo.android.ui.design.FoxoTheme
import com.foxo.android.ui.design.FoxoToast
import com.foxo.android.ui.design.FoxoToastTone
import com.foxo.android.ui.design.FoxoTopTabBar
import com.foxo.android.ui.foxoStrings
import com.foxo.android.ui.screens.HomeScreen
import com.foxo.android.ui.screens.OnboardingWizard
import com.foxo.android.ui.screens.PacksScreen
import com.foxo.android.ui.screens.PermissionSnapshot
import com.foxo.android.ui.screens.SettingsScreen
import com.foxo.android.updater.FoxoUpdater
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

class MainActivity : ComponentActivity() {

    private val viewModel: FoxoViewModel by lazy {
        ViewModelProvider(this, FoxoViewModel.factory(this))[FoxoViewModel::class.java]
    }
    private var pendingProjectionSingleApp: Boolean = false

    private var permissionsState by mutableStateOf(
        PermissionSnapshot(
            overlayGranted = false,
            notificationGranted = true,
            batteryOptimizationIgnored = false,
        )
    )

    private lateinit var projectionLauncher: ActivityResultLauncher<Intent>
    private lateinit var notificationPermissionLauncher: ActivityResultLauncher<String>
    private lateinit var importJsonLauncher: ActivityResultLauncher<Array<String>>
    private lateinit var importCsvTsvLauncher: ActivityResultLauncher<Array<String>>

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        FoxoCrashHandler.install(this)
        runCatching { enableEdgeToEdge() }

        val vm = viewModel
        permissionsState = readPermissionSnapshot()
        registerActivityLaunchers()

        setContent {
            val settings = vm.settingsState
            val strings = foxoStrings(settings.language)
            val serviceSyncFlow = remember {
                FoxoServiceBridge.stateFlow
                    .map { Triple(it.activeMode, it.serviceRunning, it.configRevision) }
                    .distinctUntilChanged()
            }
            val serviceSyncKey by serviceSyncFlow.collectAsState(
                initial = Triple(settings.captureMode, false, 0L),
            )
            val serviceRunning = serviceSyncKey.second

            LaunchedEffect(serviceSyncKey) {
                vm.syncServicePersistedSettings()
            }

            LaunchedEffect(vm.pendingInstallApkEvent) {
                val apkFile = vm.pendingInstallApkEvent
                if (apkFile != null && lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) {
                    vm.consumePendingInstallApk()
                    launchApkInstaller(apkFile)
                }
            }

            FoxoTheme(motionLevel = settings.motionLevel) {
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .safeDrawingPadding(),
                ) {
                    if (vm.showOnboarding) {
                        OnboardingWizard(
                            settings = settings,
                            permissions = permissionsState,
                            strings = strings,
                            onRequestOverlayPermission = { openOverlayPermissionSettings() },
                            onRequestNotificationPermission = { requestNotificationPermission() },
                            onRequestBatteryOptimization = { openBatteryOptimizationSettings() },
                            onUpdateSettings = { updated -> vm.persistAndSyncSettings(updated) },
                            onFinish = { vm.completeOnboarding() },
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
                                selectedKey = vm.activeTab.key,
                                onSelect = { key ->
                                    MainTab.entries.firstOrNull { it.key == key }?.let { vm.selectTab(it) }
                                },
                                trailingContent = {
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                                    ) {
                                        if (vm.onlinePacksUiState.updates.isNotEmpty()) {
                                            FoxoBadgePill(
                                                text = "${vm.onlinePacksUiState.updates.size}",
                                                bgColor = FoxoColors.AccentBg,
                                                textColor = FoxoColors.AccentDark,
                                                borderColor = FoxoColors.AccentBadgeBorder,
                                            )
                                        }
                                        FoxoPulseStatusDot(active = serviceRunning)
                                    }
                                },
                            )
                            FoxoHorizontalDivider()

                            FoxoPageTransition(
                                targetState = vm.activeTab,
                                directionOf = { initial, target -> target.ordinal - initial.ordinal },
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .weight(1f),
                            ) { tab ->
                                when (tab) {
                                    MainTab.HOME -> {
                                        val homeRuntime by FoxoServiceBridge.stateFlow.collectAsState()
                                        HomeScreen(
                                            settings = settings,
                                            runtime = homeRuntime,
                                            permissions = permissionsState,
                                            packs = vm.packsState,
                                            strings = strings,
                                            onSelectCaptureMode = { mode ->
                                                if (mode == CaptureMode.SINGLE_APP &&
                                                    Build.VERSION.SDK_INT < Build.VERSION_CODES.UPSIDE_DOWN_CAKE &&
                                                    FoxoServiceBridge.stateFlow.value.serviceRunning
                                                ) {
                                                    vm.showToast(strings.toastAndroid14Fallback, FoxoToastTone.INFO)
                                                } else {
                                                    val updated = settings.copy(captureMode = mode)
                                                    vm.persistAndSyncSettings(updated)
                                                    if (FoxoServiceBridge.stateFlow.value.serviceRunning) {
                                                        FoxoServiceBridge.requestSwitchCaptureMode(mode)
                                                    }
                                                }
                                            },
                                            onOpenRegionSelector = {
                                                if (FoxoServiceBridge.stateFlow.value.serviceRunning) {
                                                    FoxoServiceBridge.requestOpenRegionSelector()
                                                } else {
                                                    vm.showToast(strings.regionSelectorNeedService, FoxoToastTone.INFO)
                                                }
                                            },
                                            onStartService = { handleStartFloatingService() },
                                            onStopService = {
                                                FoxoServiceBridge.requestStopService(this@MainActivity)
                                                vm.showToast(strings.toastServiceStopped, FoxoToastTone.INFO)
                                            },
                                            onSinglePageNow = {
                                                FoxoServiceBridge.requestSinglePageTranslate()
                                                vm.showToast(strings.toastSinglePageTriggered, FoxoToastTone.INFO)
                                            },
                                            onOpenPermissions = { vm.updateShowOnboarding(true) },
                                            onUpdateSettings = { updated -> vm.persistAndSyncSettings(updated) },
                                        )
                                    }
                                    MainTab.SETTINGS -> SettingsScreen(
                                        settings = settings,
                                        cacheStore = vm.cacheStore,
                                        aiTranslator = vm.aiTranslator,
                                        updateState = vm.updateUiState,
                                        strings = strings,
                                        onUpdateSettings = { updated -> vm.persistAndSyncSettings(updated) },
                                        onReopenOnboarding = { vm.updateShowOnboarding(true) },
                                        onCheckUpdate = { vm.triggerCheckUpdates(silent = false) },
                                        onDownloadOrInstallUpdate = { vm.triggerDownloadOrInstallUpdate() },
                                        onCancelUpdateDownload = { vm.cancelUpdateDownload() },
                                        onOpenReleasePage = { url -> openExternalUrl(url) },
                                        onShowToast = { msg, tone -> vm.showToast(msg, tone) },
                                        targetSubTabRequest = vm.settingsSubTabRequest,
                                    )
                                    MainTab.PACKS -> PacksScreen(
                                        packs = vm.packsState,
                                        activePackId = settings.activeGamePack,
                                        settings = settings,
                                        buildState = vm.packBuilderUiState,
                                        onlineState = vm.onlinePacksUiState,
                                        dialogState = vm.packDialogState,
                                        strings = strings,
                                        onSelectPack = { packId -> vm.selectPack(packId) },
                                        onImportJson = {
                                            importJsonLauncher.launch(arrayOf("application/json", "text/plain", "*/*"))
                                        },
                                        onImportCsvTsv = {
                                            if (settings.activeGamePack.isBlank() || settings.activeGamePack == "none") {
                                                vm.showToast(strings.packCsvNoTargetToast, FoxoToastTone.ERROR)
                                            } else {
                                                importCsvTsvLauncher.launch(
                                                    arrayOf("text/csv", "text/tab-separated-values", "text/plain", "*/*")
                                                )
                                            }
                                        },
                                        onGameNameChange = { v -> vm.updatePackBuilderGameName(v) },
                                        onReferenceTextChange = { v -> vm.updatePackBuilderReferenceText(v) },
                                        onEnableSearchChange = { v -> vm.updatePackBuilderEnableSearch(v) },
                                        onGoConfigureProvider = { vm.openSettingsTranslationTab() },
                                        onRequestStartBuild = { vm.requestStartPackBuild() },
                                        onConfirmStartBuild = { gameName, enableSearch ->
                                            vm.startPackBuild(gameName, enableSearch)
                                        },
                                        onCancelBuild = { vm.cancelPackBuild() },
                                        onRequestUpdatePack = { pack -> vm.requestUpdatePack(pack) },
                                        onConfirmStartUpdate = { packId, packName, enableSearch ->
                                            vm.startPackUpdate(packId, packName, enableSearch)
                                        },
                                        onRequestDeletePack = { pack -> vm.requestDeletePack(pack) },
                                        onConfirmDeletePack = { packId -> vm.deleteCustomPack(packId) },
                                        onConfirmSavePartial = { partial -> vm.savePartialPack(partial) },
                                        onCheckOnlineCatalog = { vm.triggerCheckPackCatalog(silent = false) },
                                        onSyncOnlinePack = { item, mode ->
                                            vm.startOnlinePackSync(listOf(item to mode))
                                        },
                                        onUpdateAllOnlinePacks = {
                                            val list = vm.onlinePacksUiState.updates.values
                                                .map { it to PackSyncMode.SMART_MERGE }
                                            if (list.isNotEmpty()) vm.startOnlinePackSync(list)
                                        },
                                        onRequestResetOfficial = { item -> vm.requestResetOfficial(item) },
                                        onConfirmResetOfficial = { item ->
                                            vm.startOnlinePackSync(listOf(item to PackSyncMode.RESET_OFFICIAL))
                                        },
                                        onSavePackRepoSource = { raw -> vm.saveCustomPackRepoSource(raw) },
                                        onResetPackRepoSource = { vm.resetCustomPackRepoSource() },
                                        onDismissDialog = { vm.dismissPackDialog() },
                                    )
                                }
                            }
                        }
                    }

                    FoxoToast(
                        message = vm.toastMessage,
                        onDismiss = { vm.dismissToast() },
                        modifier = Modifier.align(Alignment.BottomCenter),
                    )

                    val activeCrashLog = vm.lastCrashLog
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
                                vm.clearCrashLog()
                                vm.showToast(strings.toastCrashLogCopied, FoxoToastTone.SUCCESS)
                            },
                            onDismiss = { vm.clearCrashLog() },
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
        viewModel.reloadSettingsFromDisk()
        viewModel.refreshGamePacksAsync()
        val pendingEvent = viewModel.pendingInstallApkEvent
        if (pendingEvent != null && pendingEvent.isFile) {
            viewModel.consumePendingInstallApk()
            launchApkInstaller(pendingEvent)
            return
        }
        val deferredApk = viewModel.deferredPermissionApk
        if (deferredApk != null && deferredApk.isFile) {
            val canInstall = runCatching { packageManager.canRequestPackageInstalls() }.getOrDefault(false)
            if (canInstall) {
                viewModel.deferredPermissionApk = null
                launchApkInstaller(deferredApk)
            }
        }
    }

    private fun launchApkInstaller(apkFile: File) {
        val strings = foxoStrings(viewModel.settingsState.language)
        val canInstall = runCatching { packageManager.canRequestPackageInstalls() }.getOrDefault(false)
        if (!canInstall) {
            viewModel.deferredPermissionApk = apkFile
            viewModel.showToast(strings.toastNeedInstallPerm, FoxoToastTone.INFO)
            val permIntent = Intent(
                Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:$packageName"),
            )
            runCatching { startActivity(permIntent) }
            return
        }
        val appCtx = applicationContext
        lifecycleScope.launch {
            val verified = withContext(Dispatchers.IO) {
                FoxoUpdater.verifyApkPackageAndSignature(appCtx, apkFile)
            }
            if (!verified) {
                withContext(Dispatchers.IO) { runCatching { apkFile.delete() } }
                viewModel.markApkVerificationFailed()
                viewModel.showToast(strings.toastUpdateInstallFailed, FoxoToastTone.ERROR)
                return@launch
            }
            if (!lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) {
                viewModel.deferredPermissionApk = apkFile
                return@launch
            }
            val started = runCatching {
                startActivity(viewModel.updater.buildInstallIntent(this@MainActivity, apkFile))
                true
            }.getOrDefault(false)
            if (!started) {
                viewModel.showToast(strings.toastUpdateInstallFailed, FoxoToastTone.ERROR)
            }
        }
    }

    private fun openExternalUrl(url: String) {
        val safeUrl = FoxoUpdater.sanitizeHttpUrl(url)
        if (safeUrl.isEmpty()) return
        runCatching {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(safeUrl)))
        }
    }

    private fun registerActivityLaunchers() {
        projectionLauncher = registerForActivityResult(
            ActivityResultContracts.StartActivityForResult()
        ) { result ->
            val strings = foxoStrings(viewModel.settingsState.language)
            val data = result.data
            if (result.resultCode == Activity.RESULT_OK && data != null) {
                ScreenCaptureService.startWithProjection(
                    context = this,
                    resultCode = result.resultCode,
                    data = data,
                    isSingleApp = pendingProjectionSingleApp,
                )
                viewModel.showToast(strings.toastServiceStarted, FoxoToastTone.SUCCESS)
            } else {
                viewModel.showToast(strings.toastProjectionDenied, FoxoToastTone.INFO)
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
        val settings = viewModel.settingsState
        val strings = foxoStrings(settings.language)
        permissionsState = readPermissionSnapshot()
        if (!permissionsState.overlayGranted) {
            viewModel.showToast(strings.toastNeedOverlayPerm, FoxoToastTone.ERROR)
            openOverlayPermissionSettings()
            return
        }

        if (settings.captureMode == CaptureMode.SINGLE_APP &&
            Build.VERSION.SDK_INT < Build.VERSION_CODES.UPSIDE_DOWN_CAKE
        ) {
            viewModel.showToast(strings.toastAndroid14Fallback, FoxoToastTone.INFO)
        }

        val isLocalEndpoint = "localhost" in settings.ai.baseUrl.lowercase() ||
            "127.0.0.1" in settings.ai.baseUrl.lowercase()
        if (settings.translationMode == TranslationMode.ONLINE &&
            settings.ai.apiKey.isBlank() &&
            !isLocalEndpoint
        ) {
            viewModel.showToast(strings.toastNeedApiKey, FoxoToastTone.INFO)
        }

        viewModel.persistAndSyncSettings(settings)
        pendingProjectionSingleApp = (
            settings.captureMode == CaptureMode.SINGLE_APP &&
                Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE
            )
        val intent = ScreenCaptureService.createProjectionIntent(this, settings.captureMode)
        projectionLauncher.launch(intent)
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
        val resolver = applicationContext.contentResolver
        val fallbackId = slugifyPackId(extractBaseName(uri).ifBlank { "custom_pack" })
        viewModel.importPackJson {
            val raw = resolver.openInputStream(uri)?.bufferedReader(Charsets.UTF_8)?.use {
                it.readText()
            } ?: error("Empty file")
            raw to fallbackId
        }
    }

    private fun importEntriesFromUri(uri: Uri) {
        val resolver = applicationContext.contentResolver
        val fileName = queryDisplayName(uri)
        viewModel.importEntries {
            val raw = resolver.openInputStream(uri)?.bufferedReader(Charsets.UTF_8)?.use {
                it.readText()
            } ?: error("Empty file")
            raw to fileName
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
