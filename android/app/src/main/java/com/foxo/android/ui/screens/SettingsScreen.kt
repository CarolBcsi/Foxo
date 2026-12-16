package com.foxo.android.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.foxo.android.BuildConfig
import com.foxo.android.cache.CacheStats
import com.foxo.android.cache.TranslateCacheStore
import com.foxo.android.cache.formatSizeBytes
import com.foxo.android.config.FOXO_AI_PRESETS
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.MotionLevel
import com.foxo.android.config.PerformanceTier
import com.foxo.android.config.TranslationMode
import com.foxo.android.translation.AiTranslator
import com.foxo.android.ui.FoxoStrings
import com.foxo.android.ui.design.FoxoBadgePill
import com.foxo.android.ui.design.FoxoCard
import com.foxo.android.ui.design.FoxoCascadeItem
import com.foxo.android.ui.design.FoxoCategoryPillBar
import com.foxo.android.ui.design.FoxoCollapsibleBar
import com.foxo.android.ui.design.FoxoColors
import com.foxo.android.ui.design.FoxoDangerButton
import com.foxo.android.ui.design.FoxoDialog
import com.foxo.android.ui.design.FoxoDropdownModal
import com.foxo.android.ui.design.FoxoHorizontalDivider
import com.foxo.android.ui.design.FoxoPageTransition
import com.foxo.android.ui.design.FoxoPresetList
import com.foxo.android.ui.design.FoxoPrimaryButton
import com.foxo.android.ui.design.FoxoSecondaryButton
import com.foxo.android.ui.design.FoxoSectionDivider
import com.foxo.android.ui.design.FoxoSegmentedControl
import com.foxo.android.ui.design.FoxoSettingToggleRow
import com.foxo.android.ui.design.FoxoSlider
import com.foxo.android.ui.design.FoxoSliderHeader
import com.foxo.android.ui.design.FoxoTextField
import com.foxo.android.ui.design.FoxoToastTone
import com.foxo.android.updater.FoxoUpdater
import com.foxo.android.updater.UpdateStatus
import com.foxo.android.updater.UpdateUiState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.Locale
import kotlin.math.roundToInt

private enum class SettingsSubTab(val key: String) {
    TRANSLATION("translation"),
    PERFORMANCE("performance"),
    APPEARANCE("appearance"),
    FLOATING("floating"),
}

@Composable
fun SettingsScreen(
    settings: FoxoSettings,
    cacheStore: TranslateCacheStore,
    aiTranslator: AiTranslator,
    updateState: UpdateUiState,
    strings: FoxoStrings,
    onUpdateSettings: (FoxoSettings) -> Unit,
    onReopenOnboarding: () -> Unit,
    onCheckUpdate: () -> Unit,
    onDownloadOrInstallUpdate: () -> Unit,
    onCancelUpdateDownload: () -> Unit,
    onOpenReleasePage: (String) -> Unit,
    onShowToast: (String, FoxoToastTone) -> Unit,
    modifier: Modifier = Modifier,
    targetSubTabRequest: Pair<String, Long>? = null,
) {
    var activeSubTab by remember { mutableStateOf(SettingsSubTab.TRANSLATION) }

    LaunchedEffect(targetSubTabRequest?.second) {
        val key = targetSubTabRequest?.first ?: return@LaunchedEffect
        SettingsSubTab.entries.firstOrNull { it.key == key }?.let { activeSubTab = it }
    }

    val subTabs = listOf(
        SettingsSubTab.TRANSLATION.key to strings.settingsTabTranslation,
        SettingsSubTab.PERFORMANCE.key to strings.settingsTabPerformance,
        SettingsSubTab.APPEARANCE.key to strings.settingsTabAppearance,
        SettingsSubTab.FLOATING.key to strings.settingsTabFloating,
    )

    Column(
        modifier = modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp),
    ) {
        Spacer(modifier = Modifier.height(6.dp))
        FoxoCategoryPillBar(
            tabs = subTabs,
            selectedKey = activeSubTab.key,
            onSelect = { key ->
                SettingsSubTab.entries.firstOrNull { it.key == key }?.let { activeSubTab = it }
            },
        )
        Spacer(modifier = Modifier.height(10.dp))

        FoxoPageTransition(
            targetState = activeSubTab,
            directionOf = { initial, target -> target.ordinal - initial.ordinal },
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f),
        ) { tab ->
            when (tab) {
                SettingsSubTab.TRANSLATION -> TranslationSettingsTab(
                    settings = settings,
                    aiTranslator = aiTranslator,
                    strings = strings,
                    onUpdateSettings = onUpdateSettings,
                    onShowToast = onShowToast,
                )
                SettingsSubTab.PERFORMANCE -> PerformanceSettingsTab(
                    settings = settings,
                    cacheStore = cacheStore,
                    strings = strings,
                    onUpdateSettings = onUpdateSettings,
                    onShowToast = onShowToast,
                )
                SettingsSubTab.APPEARANCE -> AppearanceSettingsTab(
                    settings = settings,
                    strings = strings,
                    onUpdateSettings = onUpdateSettings,
                )
                SettingsSubTab.FLOATING -> FloatingGeneralSettingsTab(
                    settings = settings,
                    updateState = updateState,
                    strings = strings,
                    onUpdateSettings = onUpdateSettings,
                    onReopenOnboarding = onReopenOnboarding,
                    onCheckUpdate = onCheckUpdate,
                    onDownloadOrInstallUpdate = onDownloadOrInstallUpdate,
                    onCancelUpdateDownload = onCancelUpdateDownload,
                    onOpenReleasePage = onOpenReleasePage,
                )
            }
        }
    }
}

@Composable
private fun TranslationSettingsTab(
    settings: FoxoSettings,
    aiTranslator: AiTranslator,
    strings: FoxoStrings,
    onUpdateSettings: (FoxoSettings) -> Unit,
    onShowToast: (String, FoxoToastTone) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var presetsExpanded by remember { mutableStateOf(false) }
    var fetchingModels by remember { mutableStateOf(false) }
    var fetchedModels by remember { mutableStateOf<List<String>>(emptyList()) }
    var showModelsModal by remember { mutableStateOf(false) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        // Mode card
        FoxoCascadeItem(index = 0, triggerKey = SettingsSubTab.TRANSLATION, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionTransMode)
                FoxoCard {
                    FoxoSegmentedControl(
                        options = listOf(
                            TranslationMode.ONLINE.wireKey to strings.transModeOnline,
                            TranslationMode.LOCAL.wireKey to strings.transModeLocal,
                        ),
                        selectedKey = settings.translationMode.wireKey,
                        onSelect = { key ->
                            onUpdateSettings(settings.copy(translationMode = TranslationMode.fromWireKey(key)))
                        },
                    )
                    if (settings.translationMode == TranslationMode.LOCAL) {
                        Spacer(modifier = Modifier.height(10.dp))
                        Text(
                            text = strings.localModeHint,
                            color = FoxoColors.AccentDark,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Medium,
                            lineHeight = 17.sp,
                        )
                    }
                }
            }
        }

        // AI Quick Presets collapsible bar
        FoxoCascadeItem(index = 1, triggerKey = SettingsSubTab.TRANSLATION, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionAiPresets)
                FoxoCollapsibleBar(
                    title = strings.sectionAiPresets,
                    subtitle = strings.presetsSubtitle,
                    badge = if (presetsExpanded) strings.presetsCollapseHint else strings.presetsExpandHint,
                    expanded = presetsExpanded,
                    onToggle = { presetsExpanded = !presetsExpanded },
                ) {
                    FoxoPresetList(
                        presets = FOXO_AI_PRESETS,
                        activeBaseUrl = settings.ai.baseUrl,
                        activeModel = settings.ai.model,
                        onSelect = { preset ->
                            onUpdateSettings(
                                settings.copy(
                                    ai = settings.ai.copy(
                                        baseUrl = preset.baseUrl,
                                        model = preset.model,
                                    )
                                )
                            )
                            presetsExpanded = false
                            onShowToast("${strings.presetAppliedToast}: ${preset.name}", FoxoToastTone.SUCCESS)
                        },
                    )
                }
            }
        }

        // API Endpoint, Key, Model + Fetch Models
        FoxoCascadeItem(index = 2, triggerKey = SettingsSubTab.TRANSLATION, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionApiConfig)
                FoxoCard {
                    FoxoTextField(
                        value = settings.ai.baseUrl,
                        onValueChange = { url ->
                            onUpdateSettings(settings.copy(ai = settings.ai.copy(baseUrl = url)))
                        },
                        label = strings.labelBaseUrl,
                        placeholder = strings.placeholderBaseUrl,
                    )
                    Spacer(modifier = Modifier.height(12.dp))
                    FoxoTextField(
                        value = settings.ai.apiKey,
                        onValueChange = { key ->
                            onUpdateSettings(settings.copy(ai = settings.ai.copy(apiKey = key)))
                        },
                        label = strings.labelApiKey,
                        placeholder = strings.placeholderApiKey,
                        isPassword = true,
                    )
                    Spacer(modifier = Modifier.height(12.dp))
                    FoxoTextField(
                        value = settings.ai.model,
                        onValueChange = { model ->
                            onUpdateSettings(settings.copy(ai = settings.ai.copy(model = model)))
                        },
                        label = strings.labelModel,
                        placeholder = strings.placeholderModel,
                    )
                    Spacer(modifier = Modifier.height(10.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.End,
                    ) {
                        FoxoSecondaryButton(
                            text = if (fetchingModels) strings.fetchingModels else strings.btnFetchModels,
                            enabled = !fetchingModels,
                            accentSoft = true,
                            onClick = {
                                fetchingModels = true
                                scope.launch {
                                    val (models, error) = withContext(Dispatchers.IO) {
                                        aiTranslator.fetchModels(settings.ai.baseUrl, settings.ai.apiKey)
                                    }
                                    fetchingModels = false
                                    if (models.isNotEmpty()) {
                                        fetchedModels = models
                                        showModelsModal = true
                                        onShowToast("${strings.fetchedModelsToast} (${models.size})", FoxoToastTone.SUCCESS)
                                    } else {
                                        val msg = if (error.isNotBlank()) error else strings.fetchModelsFailedToast
                                        onShowToast(msg, FoxoToastTone.ERROR)
                                    }
                                }
                            },
                        )
                    }
                }
            }
        }

        // Speed & Glossary options + Sliders
        FoxoCascadeItem(index = 3, triggerKey = SettingsSubTab.TRANSLATION, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionAiSpeed)
                FoxoCard {
                    FoxoSettingToggleRow(
                        title = strings.labelDisableThinking,
                        description = strings.descDisableThinking,
                        checked = settings.ai.disableThinking,
                        onCheckedChange = { v ->
                            onUpdateSettings(settings.copy(ai = settings.ai.copy(disableThinking = v)))
                        },
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoHorizontalDivider()
                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoSettingToggleRow(
                        title = strings.labelUseGlossary,
                        description = strings.descUseGlossary,
                        checked = settings.ai.useGlossary,
                        onCheckedChange = { v ->
                            onUpdateSettings(settings.copy(ai = settings.ai.copy(useGlossary = v)))
                        },
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoHorizontalDivider()
                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoSettingToggleRow(
                        title = strings.labelTurboConcurrency,
                        description = strings.descTurboConcurrency,
                        checked = settings.ai.turboConcurrency,
                        onCheckedChange = { v ->
                            onUpdateSettings(settings.copy(ai = settings.ai.copy(turboConcurrency = v)))
                        },
                    )
                    Spacer(modifier = Modifier.height(12.dp))
                    FoxoSliderHeader(
                        title = strings.labelMaxConcurrency,
                        valueText = "${settings.ai.maxConcurrency}",
                    )
                    FoxoSlider(
                        value = settings.ai.maxConcurrency.toFloat(),
                        valueRange = 2f..32f,
                        stepSize = 1f,
                        enabled = settings.ai.turboConcurrency,
                        onValueChange = { v ->
                            onUpdateSettings(settings.copy(ai = settings.ai.copy(maxConcurrency = v.roundToInt())))
                        },
                    )
                    Spacer(modifier = Modifier.height(10.dp))
                    FoxoSliderHeader(
                        title = strings.labelChunkSize,
                        valueText = "${settings.ai.turboChunkSize}",
                    )
                    FoxoSlider(
                        value = settings.ai.turboChunkSize.toFloat(),
                        valueRange = 1f..12f,
                        stepSize = 1f,
                        enabled = settings.ai.turboConcurrency,
                        onValueChange = { v ->
                            onUpdateSettings(settings.copy(ai = settings.ai.copy(turboChunkSize = v.roundToInt())))
                        },
                    )
                }
            }
        }
    }

    FoxoDropdownModal(
        visible = showModelsModal,
        title = strings.selectModelTitle,
        options = fetchedModels.map { it to it },
        selectedKey = settings.ai.model,
        onSelect = { modelId ->
            showModelsModal = false
            onUpdateSettings(settings.copy(ai = settings.ai.copy(model = modelId)))
        },
        onDismiss = { showModelsModal = false },
    )
}

@Composable
private fun PerformanceSettingsTab(
    settings: FoxoSettings,
    cacheStore: TranslateCacheStore,
    strings: FoxoStrings,
    onUpdateSettings: (FoxoSettings) -> Unit,
    onShowToast: (String, FoxoToastTone) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var refreshTick by remember { mutableIntStateOf(0) }
    var currentPackStats by remember { mutableStateOf(CacheStats(0, 0L, "0 B")) }
    var totalStats by remember { mutableStateOf(CacheStats(0, 0L, "0 B")) }
    var confirmClearPack by remember { mutableStateOf(false) }
    var confirmClearAll by remember { mutableStateOf(false) }

    LaunchedEffect(settings.activeGamePack, refreshTick) {
        val (packSt, allSt) = withContext(Dispatchers.IO) {
            cacheStore.stats(settings.activeGamePack) to cacheStore.stats(null)
        }
        currentPackStats = packSt
        totalStats = allSt
    }

    val tier = settings.performanceTier
    val readout = String.format(
        Locale.US,
        strings.perfReadoutTemplate,
        tier.fullscreenIntervalMs,
        tier.regionIntervalMs,
        tier.stableIntervalMs,
        tier.ocrMaxWidthFull,
        tier.ocrMaxWidthRegion,
    )

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        // Performance tier
        FoxoCascadeItem(index = 0, triggerKey = SettingsSubTab.PERFORMANCE, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionPerfTier)
                FoxoCard {
                    FoxoSegmentedControl(
                        options = listOf(
                            PerformanceTier.LOW.wireKey to strings.perfLow,
                            PerformanceTier.STANDARD.wireKey to strings.perfStandard,
                            PerformanceTier.HIGH.wireKey to strings.perfHigh,
                        ),
                        selectedKey = settings.performanceTier.wireKey,
                        onSelect = { key ->
                            onUpdateSettings(settings.copy(performanceTier = PerformanceTier.fromWireKey(key)))
                        },
                    )
                    Spacer(modifier = Modifier.height(10.dp))
                    Text(
                        text = readout,
                        color = FoxoColors.TextSecondary,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Bold,
                        lineHeight = 17.sp,
                    )
                }
            }
        }

        // Pack fuzzy threshold
        FoxoCascadeItem(index = 1, triggerKey = SettingsSubTab.PERFORMANCE, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionPackMatch)
                FoxoCard {
                    FoxoSliderHeader(
                        title = strings.labelFuzzyThreshold,
                        description = strings.descFuzzyThreshold,
                        valueText = "${settings.packFuzzyThreshold}%",
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    FoxoSlider(
                        value = settings.packFuzzyThreshold.toFloat(),
                        valueRange = 50f..100f,
                        stepSize = 1f,
                        onValueChange = { v ->
                            onUpdateSettings(settings.copy(packFuzzyThreshold = v.roundToInt()))
                        },
                    )
                }
            }
        }

        // SQLite cache
        FoxoCascadeItem(index = 2, triggerKey = SettingsSubTab.PERFORMANCE, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionCache)
                FoxoCard {
                    FoxoSettingToggleRow(
                        title = strings.labelEnableCache,
                        description = strings.descEnableCache,
                        checked = settings.enableCache,
                        onCheckedChange = { v ->
                            onUpdateSettings(settings.copy(enableCache = v))
                        },
                    )
                    Spacer(modifier = Modifier.height(10.dp))
                    FoxoHorizontalDivider()
                    Spacer(modifier = Modifier.height(10.dp))

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = strings.cacheCurrentPackLabel,
                            color = FoxoColors.TextSecondary,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Medium,
                        )
                        Text(
                            text = "${currentPackStats.entries} ${strings.cacheEntriesUnit}",
                            color = FoxoColors.TextPrimary,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Bold,
                        )
                    }
                    Spacer(modifier = Modifier.height(6.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = strings.cacheTotalLabel,
                            color = FoxoColors.TextSecondary,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Medium,
                        )
                        Text(
                            text = "${totalStats.entries} ${strings.cacheEntriesUnit} / ${totalStats.sizeText}",
                            color = FoxoColors.TextPrimary,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Bold,
                        )
                    }

                    Spacer(modifier = Modifier.height(12.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        FoxoSecondaryButton(
                            text = strings.btnClearCurrentPackCache,
                            onClick = { confirmClearPack = true },
                            modifier = Modifier.weight(1f),
                        )
                        FoxoDangerButton(
                            text = strings.btnClearAllCache,
                            onClick = { confirmClearAll = true },
                            modifier = Modifier.weight(1f),
                        )
                    }
                }
            }
        }
    }

    FoxoDialog(
        visible = confirmClearPack,
        title = strings.dialogClearPackTitle,
        message = strings.dialogClearPackMsg,
        confirmText = strings.confirm,
        cancelText = strings.cancel,
        isDanger = true,
        onConfirm = {
            confirmClearPack = false
            scope.launch {
                withContext(Dispatchers.IO) { cacheStore.clear(settings.activeGamePack) }
                refreshTick++
                onShowToast(strings.cacheClearedToast, FoxoToastTone.SUCCESS)
            }
        },
        onDismiss = { confirmClearPack = false },
    )

    FoxoDialog(
        visible = confirmClearAll,
        title = strings.dialogClearAllTitle,
        message = strings.dialogClearAllMsg,
        confirmText = strings.confirm,
        cancelText = strings.cancel,
        isDanger = true,
        onConfirm = {
            confirmClearAll = false
            scope.launch {
                withContext(Dispatchers.IO) { cacheStore.clear(null) }
                refreshTick++
                onShowToast(strings.cacheClearedToast, FoxoToastTone.SUCCESS)
            }
        },
        onDismiss = { confirmClearAll = false },
    )
}

@Composable
private fun AppearanceSettingsTab(
    settings: FoxoSettings,
    strings: FoxoStrings,
    onUpdateSettings: (FoxoSettings) -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        // Overlay style
        FoxoCascadeItem(index = 0, triggerKey = SettingsSubTab.APPEARANCE, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionOverlayStyle)
                FoxoCard {
                    FoxoSettingToggleRow(
                        title = strings.labelAdaptiveColor,
                        description = strings.descAdaptiveColor,
                        checked = settings.adaptiveOverlayColor,
                        onCheckedChange = { v ->
                            onUpdateSettings(settings.copy(adaptiveOverlayColor = v))
                        },
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoHorizontalDivider()
                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoSettingToggleRow(
                        title = strings.labelShowBorder,
                        description = strings.descShowBorder,
                        checked = settings.showBorder,
                        onCheckedChange = { v ->
                            onUpdateSettings(settings.copy(showBorder = v))
                        },
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoHorizontalDivider()
                    Spacer(modifier = Modifier.height(10.dp))

                    FoxoSliderHeader(
                        title = strings.labelOpacity,
                        description = strings.descOpacityCap,
                        valueText = "${settings.opacityPercent}%",
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    FoxoSlider(
                        value = settings.opacityPercent.toFloat(),
                        valueRange = 30f..80f,
                        stepSize = 1f,
                        onValueChange = { v ->
                            onUpdateSettings(settings.copy(opacityPercent = v.roundToInt()))
                        },
                    )

                    Spacer(modifier = Modifier.height(10.dp))
                    FoxoSliderHeader(
                        title = strings.labelCornerRadius,
                        valueText = "${settings.borderRadiusDp} dp",
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    FoxoSlider(
                        value = settings.borderRadiusDp.toFloat(),
                        valueRange = 0f..16f,
                        stepSize = 1f,
                        onValueChange = { v ->
                            onUpdateSettings(settings.copy(borderRadiusDp = v.roundToInt()))
                        },
                    )

                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoHorizontalDivider()
                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoSettingToggleRow(
                        title = strings.labelRegionOverlayAbove,
                        description = strings.descRegionOverlayAbove,
                        checked = settings.regionOverlayAbove,
                        onCheckedChange = { v ->
                            onUpdateSettings(settings.copy(regionOverlayAbove = v))
                        },
                    )
                }
            }
        }

        // UI Motion Level
        FoxoCascadeItem(index = 1, triggerKey = SettingsSubTab.APPEARANCE, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionMotion)
                FoxoCard {
                    Text(
                        text = strings.labelMotionLevel,
                        color = FoxoColors.TextPrimary,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Bold,
                    )
                    Spacer(modifier = Modifier.height(2.dp))
                    Text(
                        text = strings.descMotionLevel,
                        color = FoxoColors.TextMuted,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                        lineHeight = 16.sp,
                    )
                    Spacer(modifier = Modifier.height(10.dp))
                    FoxoSegmentedControl(
                        options = listOf(
                            MotionLevel.PERFORMANCE.wireKey to strings.motionPerformance,
                            MotionLevel.BALANCED.wireKey to strings.motionBalanced,
                            MotionLevel.COMFORT.wireKey to strings.motionComfort,
                        ),
                        selectedKey = settings.motionLevel.wireKey,
                        onSelect = { key ->
                            onUpdateSettings(settings.copy(motionLevel = MotionLevel.fromWireKey(key)))
                        },
                    )
                }
            }
        }
    }
}

@Composable
private fun FloatingGeneralSettingsTab(
    settings: FoxoSettings,
    updateState: UpdateUiState,
    strings: FoxoStrings,
    onUpdateSettings: (FoxoSettings) -> Unit,
    onReopenOnboarding: () -> Unit,
    onCheckUpdate: () -> Unit,
    onDownloadOrInstallUpdate: () -> Unit,
    onCancelUpdateDownload: () -> Unit,
    onOpenReleasePage: (String) -> Unit,
) {
    val holdSecText = String.format(Locale.US, "%.1fs", settings.longPressMs / 1000.0)
    val info = updateState.info
    val isZh = !settings.language.lowercase().startsWith("en")
    val badgeText = when (updateState.status) {
        UpdateStatus.IDLE -> strings.updateBadgeIdle
        UpdateStatus.CHECKING -> strings.updateBadgeChecking
        UpdateStatus.UP_TO_DATE -> strings.updateBadgeUpToDate
        UpdateStatus.UPDATE_AVAILABLE -> strings.updateBadgeAvailable
        UpdateStatus.DOWNLOADING -> strings.updateBadgeDownloading
        UpdateStatus.READY_TO_INSTALL -> strings.updateBadgeReady
        UpdateStatus.ERROR -> strings.updateBadgeError
    }
    val badgeBg = when (updateState.status) {
        UpdateStatus.UP_TO_DATE, UpdateStatus.READY_TO_INSTALL -> FoxoColors.SuccessBg
        UpdateStatus.ERROR -> FoxoColors.DangerBg
        else -> FoxoColors.AccentBg
    }
    val badgeFg = when (updateState.status) {
        UpdateStatus.UP_TO_DATE, UpdateStatus.READY_TO_INSTALL -> FoxoColors.Success
        UpdateStatus.ERROR -> FoxoColors.Danger
        else -> FoxoColors.AccentDark
    }
    val badgeBorder = when (updateState.status) {
        UpdateStatus.UP_TO_DATE, UpdateStatus.READY_TO_INSTALL -> FoxoColors.SuccessBorder
        UpdateStatus.ERROR -> FoxoColors.DangerBorder
        else -> FoxoColors.AccentBadgeBorder
    }

    val statusText = when (updateState.status) {
        UpdateStatus.IDLE -> strings.updateStatusIdle
        UpdateStatus.CHECKING -> strings.updateStatusChecking
        UpdateStatus.UP_TO_DATE -> String.format(
            Locale.US,
            strings.updateStatusUpToDateFmt,
            info?.latestVersion?.ifBlank { BuildConfig.VERSION_NAME } ?: BuildConfig.VERSION_NAME,
            info?.sourceLabel?.ifBlank { "GitHub" } ?: "GitHub",
        )
        UpdateStatus.UPDATE_AVAILABLE -> {
            if (info != null && info.assetUrl.isBlank()) {
                strings.updateStatusNoApk
            } else {
                String.format(
                    Locale.US,
                    strings.updateStatusAvailableFmt,
                    info?.latestVersion.orEmpty(),
                    BuildConfig.VERSION_NAME,
                    info?.sourceLabel?.ifBlank { "GitHub" } ?: "GitHub",
                )
            }
        }
        UpdateStatus.DOWNLOADING -> {
            val pctText = if (updateState.totalBytes > 0L) {
                val pct = ((updateState.downloadedBytes * 100L) / updateState.totalBytes).coerceIn(0L, 100L)
                "${formatSizeBytes(updateState.downloadedBytes)} / ${formatSizeBytes(updateState.totalBytes)} ($pct%)"
            } else {
                formatSizeBytes(updateState.downloadedBytes)
            }
            String.format(
                Locale.US,
                strings.updateStatusDownloadingFmt,
                info?.assetName?.ifBlank { FoxoUpdater.DEFAULT_ANDROID_ASSET_NAME }
                    ?: FoxoUpdater.DEFAULT_ANDROID_ASSET_NAME,
                pctText,
            )
        }
        UpdateStatus.READY_TO_INSTALL -> String.format(
            Locale.US,
            strings.updateStatusReadyFmt,
            info?.assetName?.ifBlank { FoxoUpdater.DEFAULT_ANDROID_ASSET_NAME }
                ?: FoxoUpdater.DEFAULT_ANDROID_ASSET_NAME,
        )
        UpdateStatus.ERROR -> String.format(
            Locale.US,
            strings.updateStatusErrorFmt,
            updateState.errorMessage.ifBlank { info?.error.orEmpty() },
        )
    }

    val notesVersion = info?.latestVersion?.takeIf { it.isNotBlank() } ?: BuildConfig.VERSION_NAME
    val notesText = info?.releaseNotes?.takeIf { it.isNotBlank() }
        ?: FoxoUpdater.defaultLocalReleaseNotes(zh = isZh)
    val canDownloadOrInstall = when (updateState.status) {
        UpdateStatus.UPDATE_AVAILABLE -> info?.assetUrl?.isNotBlank() == true
        UpdateStatus.READY_TO_INSTALL -> !updateState.downloadedApkPath.isNullOrBlank()
        UpdateStatus.DOWNLOADING -> true
        else -> false
    }
    val actionLabel = when (updateState.status) {
        UpdateStatus.DOWNLOADING -> strings.btnCancelDownload
        UpdateStatus.READY_TO_INSTALL -> strings.btnInstallDownloaded
        else -> strings.btnDownloadUpdate
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        // Floating icon behavior
        FoxoCascadeItem(index = 0, triggerKey = SettingsSubTab.FLOATING, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionFloatingIcon)
                FoxoCard {
                    FoxoSliderHeader(
                        title = strings.labelLongPressMs,
                        description = strings.descLongPressMs,
                        valueText = "$holdSecText (${settings.longPressMs}ms)",
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    FoxoSlider(
                        value = settings.longPressMs.toFloat(),
                        valueRange = 600f..3500f,
                        stepSize = 100f,
                        onValueChange = { v ->
                            onUpdateSettings(settings.copy(longPressMs = v.roundToInt().toLong()))
                        },
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoHorizontalDivider()
                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoSettingToggleRow(
                        title = strings.labelAutoDockDim,
                        description = strings.descAutoDockDim,
                        checked = settings.autoDockDim,
                        onCheckedChange = { v ->
                            onUpdateSettings(settings.copy(autoDockDim = v))
                        },
                    )
                }
            }
        }

        // General & Language & Guide
        FoxoCascadeItem(index = 1, triggerKey = SettingsSubTab.FLOATING, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionGeneral)
                FoxoCard {
                    Text(
                        text = strings.labelLanguage,
                        color = FoxoColors.TextPrimary,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Bold,
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoSegmentedControl(
                        options = listOf(
                            "zh" to strings.langZh,
                            "en" to strings.langEn,
                        ),
                        selectedKey = if (settings.language.lowercase().startsWith("en")) "en" else "zh",
                        onSelect = { lang ->
                            onUpdateSettings(settings.copy(language = lang))
                        },
                    )
                    Spacer(modifier = Modifier.height(12.dp))
                    FoxoSecondaryButton(
                        text = strings.btnReopenGuide,
                        onClick = onReopenOnboarding,
                        accentSoft = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        }

        // Updates & Release Notes & About
        FoxoCascadeItem(index = 2, triggerKey = SettingsSubTab.FLOATING, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(
                    title = strings.sectionUpdate,
                    trailing = {
                        FoxoBadgePill(
                            text = badgeText,
                            bgColor = badgeBg,
                            textColor = badgeFg,
                            borderColor = badgeBorder,
                        )
                    },
                )
                FoxoCard {
                    FoxoSettingToggleRow(
                        title = strings.labelAutoCheckUpdate,
                        description = strings.descAutoCheckUpdate,
                        checked = settings.autoCheckUpdate,
                        onCheckedChange = { v ->
                            onUpdateSettings(settings.copy(autoCheckUpdate = v))
                        },
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoHorizontalDivider()
                    Spacer(modifier = Modifier.height(10.dp))
                    Text(
                        text = statusText,
                        color = if (updateState.status == UpdateStatus.ERROR) FoxoColors.Danger else FoxoColors.TextSecondary,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                        lineHeight = 17.sp,
                    )
                    if (updateState.status == UpdateStatus.DOWNLOADING) {
                        Spacer(modifier = Modifier.height(8.dp))
                        val progressFraction = if (updateState.totalBytes > 0L) {
                            (updateState.downloadedBytes.toFloat() / updateState.totalBytes.toFloat()).coerceIn(0.04f, 1f)
                        } else {
                            0.25f
                        }
                        Box(
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(4.dp)
                                .clip(RoundedCornerShape(999.dp))
                                .background(FoxoColors.SurfaceMuted),
                        ) {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth(progressFraction)
                                    .fillMaxHeight()
                                    .clip(RoundedCornerShape(999.dp))
                                    .background(FoxoColors.Accent),
                            )
                        }
                    }
                    Spacer(modifier = Modifier.height(12.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        FoxoPrimaryButton(
                            text = if (updateState.status == UpdateStatus.CHECKING) {
                                strings.btnCheckingUpdate
                            } else {
                                strings.btnCheckUpdate
                            },
                            onClick = onCheckUpdate,
                            enabled = updateState.status != UpdateStatus.CHECKING &&
                                updateState.status != UpdateStatus.DOWNLOADING,
                            minHeight = 40.dp,
                            modifier = Modifier.weight(1f),
                        )
                        FoxoSecondaryButton(
                            text = actionLabel,
                            onClick = {
                                if (updateState.status == UpdateStatus.DOWNLOADING) {
                                    onCancelUpdateDownload()
                                } else {
                                    onDownloadOrInstallUpdate()
                                }
                            },
                            enabled = canDownloadOrInstall,
                            accentSoft = true,
                            minHeight = 40.dp,
                            modifier = Modifier.weight(1f),
                        )
                    }
                    val relUrl = info?.releaseUrl.orEmpty()
                    if (relUrl.isNotBlank()) {
                        Spacer(modifier = Modifier.height(8.dp))
                        FoxoSecondaryButton(
                            text = strings.btnOpenReleasePage,
                            onClick = { onOpenReleasePage(relUrl) },
                            minHeight = 36.dp,
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
            }
        }

        FoxoCascadeItem(index = 3, triggerKey = SettingsSubTab.FLOATING, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(
                    title = strings.sectionReleaseNotes,
                    trailing = { FoxoBadgePill(text = "v$notesVersion") },
                )
                FoxoCard {
                    Text(
                        text = notesText,
                        color = FoxoColors.TextSecondary,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                        lineHeight = 18.sp,
                    )
                }
            }
        }

        FoxoCascadeItem(index = 4, triggerKey = SettingsSubTab.FLOATING, onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionAbout)
                FoxoCard {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(
                            text = strings.aboutVersionLabel,
                            color = FoxoColors.TextSecondary,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Bold,
                        )
                        FoxoBadgePill(text = "Foxo v${BuildConfig.VERSION_NAME}")
                    }
                    Spacer(modifier = Modifier.height(10.dp))
                    FoxoHorizontalDivider()
                    Spacer(modifier = Modifier.height(10.dp))
                    Text(
                        text = strings.aboutLicenseTitle,
                        color = FoxoColors.TextPrimary,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Bold,
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    Text(
                        text = strings.aboutLicenseDesc,
                        color = FoxoColors.TextSecondary,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                        lineHeight = 17.sp,
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = strings.aboutNoticeDesc,
                        color = FoxoColors.TextMuted,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                        lineHeight = 17.sp,
                    )
                }
            }
        }
    }
}
