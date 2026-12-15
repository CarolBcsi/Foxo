package com.foxo.android.ui.screens

import android.os.Build
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.foxo.android.config.CaptureMode
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.PerformanceTier
import com.foxo.android.config.TranslationMode
import com.foxo.android.pack.GamePackSummary
import com.foxo.android.pipeline.FloatingState
import com.foxo.android.pipeline.RuntimeSnapshot
import com.foxo.android.ui.FoxoStrings
import com.foxo.android.ui.design.FoxoBadgePill
import com.foxo.android.ui.design.FoxoCard
import com.foxo.android.ui.design.FoxoCascadeItem
import com.foxo.android.ui.design.FoxoColors
import com.foxo.android.ui.design.FoxoDropdown
import com.foxo.android.ui.design.FoxoHorizontalDivider
import com.foxo.android.ui.design.FoxoModeCard
import com.foxo.android.ui.design.FoxoPrimaryButton
import com.foxo.android.ui.design.FoxoPulseStatusDot
import com.foxo.android.ui.design.FoxoSecondaryButton
import com.foxo.android.ui.design.FoxoSectionDivider
import com.foxo.android.ui.design.FoxoSegmentedControl
import com.foxo.android.ui.design.LocalFoxoMotionLevel
import com.foxo.android.ui.design.LocalFoxoMotionProfile
import com.foxo.android.ui.design.foxoCloseSpec
import com.foxo.android.ui.design.foxoEaseOutSpec
import kotlin.math.roundToInt

data class PermissionSnapshot(
    val overlayGranted: Boolean,
    val notificationGranted: Boolean,
    val batteryOptimizationIgnored: Boolean,
) {
    val allRequiredReady: Boolean get() = overlayGranted && notificationGranted
}

@Composable
fun HomeScreen(
    settings: FoxoSettings,
    runtime: RuntimeSnapshot,
    permissions: PermissionSnapshot,
    packs: List<GamePackSummary>,
    strings: FoxoStrings,
    onSelectCaptureMode: (CaptureMode) -> Unit,
    onOpenRegionSelector: () -> Unit,
    onStartService: () -> Unit,
    onStopService: () -> Unit,
    onSinglePageNow: () -> Unit,
    onOpenPermissions: () -> Unit,
    onUpdateSettings: (FoxoSettings) -> Unit,
    modifier: Modifier = Modifier,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val isAndroid14Plus = Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE

    val modeLabel = when (settings.captureMode) {
        CaptureMode.FULLSCREEN -> strings.modeFullscreen
        CaptureMode.REGION -> strings.modeRegion
        CaptureMode.SINGLE_APP -> strings.modeSingleApp
    }
    val tierLabel = when (settings.performanceTier) {
        PerformanceTier.LOW -> strings.perfLow
        PerformanceTier.STANDARD -> strings.perfStandard
        PerformanceTier.HIGH -> strings.perfHigh
    }
    val floatingBadgeText = when (runtime.floatingState) {
        FloatingState.IDLE -> strings.floatingIdle
        FloatingState.TRANSLATING -> strings.floatingTranslating
        FloatingState.SINGLE_PAGE_SHOWN -> strings.floatingSinglePage
        FloatingState.AUTO_RUNNING -> strings.floatingAuto
    }

    val latencyText = if (runtime.lastTotalMs != null) {
        val parts = ArrayList<String>(3)
        if (runtime.lastTtftMs != null) {
            parts.add("${strings.ttftLabel} ${runtime.lastTtftMs}ms")
        }
        parts.add("${strings.totalLabel} ${runtime.lastTotalMs}ms")
        if (runtime.lastItemCount > 0) {
            parts.add("${runtime.lastItemCount} ${strings.itemsUnit}")
        }
        parts.joinToString(" / ")
    } else {
        strings.latencyEmpty
    }

    val packOptions = buildList {
        add("none" to strings.packNone)
        packs.forEach { p ->
            add(p.id to "${p.name} (v${p.version})")
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        // 1. Runtime Status Card
        FoxoCascadeItem(index = 0, triggerKey = "home", onlyOnce = true) {
            FoxoCard(elevated = runtime.serviceRunning) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    FoxoPulseStatusDot(
                        active = runtime.serviceRunning,
                        activeColor = when (runtime.floatingState) {
                            FloatingState.AUTO_RUNNING -> FoxoColors.Success
                            FloatingState.TRANSLATING -> FoxoColors.Accent
                            else -> FoxoColors.Success
                        },
                    )
                    Text(
                        text = if (runtime.serviceRunning) strings.statusRunning else strings.statusIdle,
                        color = FoxoColors.TextPrimary,
                        fontSize = 15.sp,
                        fontWeight = FontWeight.Bold,
                        modifier = Modifier.weight(1f),
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    FoxoBadgePill(
                        text = floatingBadgeText,
                        bgColor = if (runtime.serviceRunning) FoxoColors.SuccessBg else FoxoColors.SurfaceMuted,
                        textColor = if (runtime.serviceRunning) FoxoColors.Success else FoxoColors.TextSecondary,
                        borderColor = if (runtime.serviceRunning) FoxoColors.SuccessBorder else FoxoColors.BorderCtrl,
                    )
                    if (runtime.overlayHidden && runtime.serviceRunning) {
                        FoxoBadgePill(
                            text = strings.overlayHiddenBadge,
                            bgColor = FoxoColors.AccentBg,
                            textColor = FoxoColors.AccentDark,
                            borderColor = FoxoColors.AccentBadgeBorder,
                        )
                    }
                }

                Spacer(modifier = Modifier.height(10.dp))
                FoxoHorizontalDivider()
                Spacer(modifier = Modifier.height(10.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    StatusMetricCell(
                        label = strings.labelActiveMode,
                        value = modeLabel,
                        modifier = Modifier.weight(1f),
                    )
                    StatusMetricCell(
                        label = strings.labelPerfTier,
                        value = tierLabel,
                        modifier = Modifier.weight(1f),
                    )
                }

                Spacer(modifier = Modifier.height(8.dp))
                StatusMetricCell(
                    label = strings.labelLatency,
                    value = latencyText,
                    modifier = Modifier.fillMaxWidth(),
                )

                Spacer(modifier = Modifier.height(10.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    PermissionPill(
                        label = strings.permOverlay,
                        granted = permissions.overlayGranted,
                        readyText = strings.ready,
                        missingText = strings.missing,
                    )
                    PermissionPill(
                        label = strings.permNotification,
                        granted = permissions.notificationGranted,
                        readyText = strings.ready,
                        missingText = strings.missing,
                    )
                    PermissionPill(
                        label = strings.permBattery,
                        granted = permissions.batteryOptimizationIgnored,
                        readyText = strings.ready,
                        missingText = strings.optional,
                    )
                }

                if (runtime.lastError.isNotBlank()) {
                    Spacer(modifier = Modifier.height(10.dp))
                    val errShape = RoundedCornerShape(10.dp)
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(errShape)
                            .background(FoxoColors.DangerBg)
                            .border(1.dp, FoxoColors.DangerBorder, errShape)
                            .padding(horizontal = 10.dp, vertical = 8.dp),
                    ) {
                        Text(
                            text = runtime.lastError,
                            color = FoxoColors.Danger,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Bold,
                            lineHeight = 16.sp,
                        )
                    }
                }
            }
        }

        // 2. Capture Mode Section
        FoxoCascadeItem(index = 1, triggerKey = "home", onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionCaptureMode)

                FoxoModeCard(
                    mode = CaptureMode.FULLSCREEN,
                    title = strings.modeFullscreen,
                    description = strings.modeFullscreenDesc,
                    selected = settings.captureMode == CaptureMode.FULLSCREEN,
                    onClick = { onSelectCaptureMode(CaptureMode.FULLSCREEN) },
                )

                FoxoModeCard(
                    mode = CaptureMode.REGION,
                    title = strings.modeRegion,
                    description = strings.modeRegionDesc,
                    selected = settings.captureMode == CaptureMode.REGION,
                    onClick = { onSelectCaptureMode(CaptureMode.REGION) },
                )

                FoxoModeCard(
                    mode = CaptureMode.SINGLE_APP,
                    title = strings.modeSingleApp,
                    description = strings.modeSingleAppDesc,
                    selected = settings.captureMode == CaptureMode.SINGLE_APP,
                    badgeText = strings.android14Badge,
                    onClick = { onSelectCaptureMode(CaptureMode.SINGLE_APP) },
                )

                // Contextual action bar for Region or Single App
                AnimatedVisibility(
                    visible = settings.captureMode == CaptureMode.REGION || settings.captureMode == CaptureMode.SINGLE_APP,
                    enter = expandVertically(foxoEaseOutSpec(profile.selectionMs, level)) +
                        fadeIn(foxoEaseOutSpec(profile.selectionMs, level)),
                    exit = shrinkVertically(foxoCloseSpec(150)) + fadeOut(foxoCloseSpec(140)),
                ) {
                    if (settings.captureMode == CaptureMode.REGION) {
                        val r = settings.regionRect.normalized()
                        val coordText = "${(r.left * 100).roundToInt()}%, ${(r.top * 100).roundToInt()}% - " +
                            "${(r.right * 100).roundToInt()}%, ${(r.bottom * 100).roundToInt()}%"
                        FoxoCard(elevated = true) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(
                                        text = strings.regionPreviewLabel,
                                        color = FoxoColors.TextMuted,
                                        fontSize = 11.sp,
                                        fontWeight = FontWeight.Bold,
                                    )
                                    Spacer(modifier = Modifier.height(2.dp))
                                    Text(
                                        text = coordText,
                                        color = FoxoColors.TextPrimary,
                                        fontSize = 13.sp,
                                        fontWeight = FontWeight.Bold,
                                    )
                                }
                                FoxoSecondaryButton(
                                    text = strings.btnSelectRegion,
                                    onClick = onOpenRegionSelector,
                                    accentSoft = true,
                                    minHeight = 36.dp,
                                )
                            }
                        }
                    } else if (settings.captureMode == CaptureMode.SINGLE_APP) {
                        FoxoCard(elevated = true) {
                            Text(
                                text = if (isAndroid14Plus) strings.singleAppActiveHint else strings.android14RequiredHint,
                                color = if (isAndroid14Plus) FoxoColors.TextSecondary else FoxoColors.AccentDark,
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Medium,
                                lineHeight = 17.sp,
                            )
                        }
                    }
                }
            }
        }

        // 3. Main CTA Row
        FoxoCascadeItem(index = 2, triggerKey = "home", onlyOnce = true) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                FoxoPrimaryButton(
                    text = if (runtime.serviceRunning) strings.btnStopFloating else strings.btnStartFloating,
                    onClick = {
                        if (runtime.serviceRunning) onStopService() else onStartService()
                    },
                    isDanger = runtime.serviceRunning,
                    minHeight = 46.dp,
                    modifier = Modifier.weight(1f),
                )

                if (runtime.serviceRunning) {
                    FoxoSecondaryButton(
                        text = strings.btnSinglePageNow,
                        onClick = onSinglePageNow,
                        accentSoft = true,
                        minHeight = 46.dp,
                    )
                } else if (!permissions.allRequiredReady) {
                    FoxoSecondaryButton(
                        text = strings.btnPermissions,
                        onClick = onOpenPermissions,
                        accentSoft = true,
                        minHeight = 46.dp,
                    )
                }
            }
        }

        // 4. Quick Controls Card
        FoxoCascadeItem(index = 3, triggerKey = "home", onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.sectionQuickControls)
                FoxoCard {
                    Text(
                        text = strings.labelTranslationMode,
                        color = FoxoColors.TextSecondary,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Bold,
                    )
                    Spacer(modifier = Modifier.height(6.dp))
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

                    Spacer(modifier = Modifier.height(12.dp))
                    Text(
                        text = strings.labelAutoPerfTier,
                        color = FoxoColors.TextSecondary,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Bold,
                    )
                    Spacer(modifier = Modifier.height(6.dp))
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

                    Spacer(modifier = Modifier.height(12.dp))
                    FoxoDropdown(
                        label = strings.labelActiveGamePack,
                        options = packOptions,
                        selectedKey = settings.activeGamePack.ifBlank { "none" },
                        onSelect = { packId ->
                            onUpdateSettings(settings.copy(activeGamePack = packId))
                        },
                    )
                }
            }
        }

        Spacer(modifier = Modifier.height(16.dp))
    }
}

@Composable
private fun StatusMetricCell(
    label: String,
    value: String,
    modifier: Modifier = Modifier,
) {
    Column(modifier = modifier) {
        Text(
            text = label,
            color = FoxoColors.TextMuted,
            fontSize = 11.sp,
            fontWeight = FontWeight.Bold,
        )
        Spacer(modifier = Modifier.height(2.dp))
        Text(
            text = value,
            color = FoxoColors.TextPrimary,
            fontSize = 13.sp,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
private fun PermissionPill(
    label: String,
    granted: Boolean,
    readyText: String,
    missingText: String,
) {
    FoxoBadgePill(
        text = "$label: ${if (granted) readyText else missingText}",
        bgColor = if (granted) FoxoColors.SuccessBg else FoxoColors.AccentBg,
        textColor = if (granted) FoxoColors.Success else FoxoColors.AccentDark,
        borderColor = if (granted) FoxoColors.SuccessBorder else FoxoColors.AccentBadgeBorder,
    )
}
