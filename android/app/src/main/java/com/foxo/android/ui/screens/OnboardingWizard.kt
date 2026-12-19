package com.foxo.android.ui.screens

import androidx.compose.animation.core.animateFloatAsState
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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.PerformanceTier
import com.foxo.android.config.TranslationMode
import com.foxo.android.ui.FoxoStrings
import com.foxo.android.ui.design.FoxoBadgePill
import com.foxo.android.ui.design.FoxoCard
import com.foxo.android.ui.design.FoxoCascadeItem
import com.foxo.android.ui.design.FoxoColors
import com.foxo.android.ui.design.FoxoHorizontalDivider
import com.foxo.android.ui.design.FoxoLogoVector
import com.foxo.android.ui.design.FoxoPageTransition
import com.foxo.android.ui.design.FoxoPrimaryButton
import com.foxo.android.ui.design.FoxoSecondaryButton
import com.foxo.android.ui.design.FoxoSectionDivider
import com.foxo.android.ui.design.FoxoSegmentedControl
import com.foxo.android.ui.design.LocalFoxoMotionLevel
import com.foxo.android.ui.design.LocalFoxoMotionProfile
import com.foxo.android.ui.design.foxoEaseOutSpec
import java.util.Locale

@Composable
fun OnboardingWizard(
    settings: FoxoSettings,
    permissions: PermissionSnapshot,
    strings: FoxoStrings,
    onRequestOverlayPermission: () -> Unit,
    onRequestNotificationPermission: () -> Unit,
    onRequestBatteryOptimization: () -> Unit,
    onUpdateSettings: (FoxoSettings) -> Unit,
    onFinish: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    var step by remember { mutableIntStateOf(0) }

    val progress by animateFloatAsState(
        targetValue = (step + 1) / 3f,
        animationSpec = foxoEaseOutSpec(profile.selectionMs, level),
        label = "onboardingProgress",
    )

    Column(
        modifier = modifier
            .fillMaxSize()
            .background(FoxoColors.BgWindow)
            .padding(horizontal = 18.dp, vertical = 14.dp),
    ) {
        // Top step header + Skip
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                FoxoLogoVector(modifier = Modifier.size(26.dp))
                Text(
                    text = String.format(Locale.US, strings.onboardingStepFmt, step + 1),
                    color = FoxoColors.TextSecondary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
            FoxoSecondaryButton(
                text = strings.onboardingSkip,
                onClick = onFinish,
                minHeight = 32.dp,
            )
        }

        Spacer(modifier = Modifier.height(10.dp))

        // Animated flat progress capsule
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(4.dp)
                .clip(RoundedCornerShape(999.dp))
                .background(FoxoColors.SurfaceMuted),
        ) {
            Box(
                modifier = Modifier
                    .fillMaxWidth(progress.coerceIn(0.05f, 1f))
                    .fillMaxHeight()
                    .clip(RoundedCornerShape(999.dp))
                    .background(FoxoColors.Accent),
            )
        }

        Spacer(modifier = Modifier.height(16.dp))

        // Step content with direction-aware FoxoPageTransition
        FoxoPageTransition(
            targetState = step,
            directionOf = { initial, target -> target - initial },
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f),
        ) { currentStep ->
            when (currentStep) {
                0 -> OnboardingStepWelcome(settings = settings, strings = strings)
                1 -> OnboardingStepPermissions(
                    permissions = permissions,
                    strings = strings,
                    onRequestOverlayPermission = onRequestOverlayPermission,
                    onRequestNotificationPermission = onRequestNotificationPermission,
                    onRequestBatteryOptimization = onRequestBatteryOptimization,
                )
                else -> OnboardingStepModeAndTier(
                    settings = settings,
                    strings = strings,
                    onUpdateSettings = onUpdateSettings,
                )
            }
        }

        Spacer(modifier = Modifier.height(14.dp))

        // Footer navigation bar
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (step > 0) {
                FoxoSecondaryButton(
                    text = strings.onboardingBack,
                    onClick = { step = (step - 1).coerceAtLeast(0) },
                    minHeight = 46.dp,
                    modifier = Modifier.weight(0.42f),
                )
            }
            FoxoPrimaryButton(
                text = if (step < 2) strings.onboardingNext else strings.onboardingFinish,
                onClick = {
                    if (step < 2) {
                        step++
                    } else {
                        onFinish()
                    }
                },
                minHeight = 46.dp,
                modifier = Modifier.weight(1f),
            )
        }
    }
}

@Composable
private fun OnboardingStepWelcome(
    settings: FoxoSettings,
    strings: FoxoStrings,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        FoxoCascadeItem(index = 0, triggerKey = "ob_0", onlyOnce = true) {
            FoxoCard(elevated = true) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    FoxoLogoVector(modifier = Modifier.size(54.dp))
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = strings.onboardingWelcomeTitle,
                            color = FoxoColors.TextPrimary,
                            fontSize = 18.sp,
                            fontWeight = FontWeight.Bold,
                        )
                        Spacer(modifier = Modifier.height(4.dp))
                        Text(
                            text = strings.onboardingWelcomeDesc,
                            color = FoxoColors.TextSecondary,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Medium,
                            lineHeight = 18.sp,
                        )
                    }
                }
            }
        }

        FoxoCascadeItem(index = 1, triggerKey = "ob_0", onlyOnce = true) {
            GestureSummaryCard(
                badge = "1",
                title = strings.gestureSingleTapTitle,
                description = strings.gestureSingleTapDesc,
            )
        }

        FoxoCascadeItem(index = 2, triggerKey = "ob_0", onlyOnce = true) {
            GestureSummaryCard(
                badge = "2",
                title = String.format(Locale.US, strings.gestureHoldTitleFmt, settings.longPressMs / 1000.0),
                description = strings.gestureHoldDesc,
            )
        }

        FoxoCascadeItem(index = 3, triggerKey = "ob_0", onlyOnce = true) {
            GestureSummaryCard(
                badge = "3",
                title = strings.gestureDoubleTapTitle,
                description = strings.gestureDoubleTapDesc,
            )
        }
    }
}

@Composable
private fun GestureSummaryCard(
    badge: String,
    title: String,
    description: String,
) {
    FoxoCard {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.Top,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            FoxoBadgePill(text = badge)
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = title,
                    color = FoxoColors.TextPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.Bold,
                )
                Spacer(modifier = Modifier.height(3.dp))
                Text(
                    text = description,
                    color = FoxoColors.TextSecondary,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Medium,
                    lineHeight = 17.sp,
                )
            }
        }
    }
}

@Composable
private fun OnboardingStepPermissions(
    permissions: PermissionSnapshot,
    strings: FoxoStrings,
    onRequestOverlayPermission: () -> Unit,
    onRequestNotificationPermission: () -> Unit,
    onRequestBatteryOptimization: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        FoxoCascadeItem(index = 0, triggerKey = "ob_1", onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(
                    text = strings.onboardingPermTitle,
                    color = FoxoColors.TextPrimary,
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold,
                )
                Text(
                    text = strings.onboardingPermDesc,
                    color = FoxoColors.TextSecondary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                    lineHeight = 18.sp,
                )
            }
        }

        FoxoCascadeItem(index = 1, triggerKey = "ob_1", onlyOnce = true) {
            PermissionRowCard(
                title = strings.permOverlay,
                description = strings.permOverlayDesc,
                granted = permissions.overlayGranted,
                tagText = if (permissions.overlayGranted) strings.btnGranted else strings.missing,
                actionText = if (permissions.overlayGranted) strings.btnGranted else strings.btnGrant,
                onAction = onRequestOverlayPermission,
            )
        }

        FoxoCascadeItem(index = 2, triggerKey = "ob_1", onlyOnce = true) {
            PermissionRowCard(
                title = strings.permNotification,
                description = strings.permNotifDesc,
                granted = permissions.notificationGranted,
                tagText = if (permissions.notificationGranted) strings.btnGranted else strings.recommended,
                actionText = if (permissions.notificationGranted) strings.btnGranted else strings.btnGrant,
                onAction = onRequestNotificationPermission,
            )
        }

        FoxoCascadeItem(index = 3, triggerKey = "ob_1", onlyOnce = true) {
            PermissionRowCard(
                title = strings.permBattery,
                description = strings.permBatteryDesc,
                granted = permissions.batteryOptimizationIgnored,
                tagText = if (permissions.batteryOptimizationIgnored) strings.btnGranted else strings.optional,
                actionText = if (permissions.batteryOptimizationIgnored) strings.btnGranted else strings.btnGrant,
                onAction = onRequestBatteryOptimization,
            )
        }
    }
}

@Composable
private fun PermissionRowCard(
    title: String,
    description: String,
    granted: Boolean,
    tagText: String,
    actionText: String,
    onAction: () -> Unit,
) {
    FoxoCard(elevated = granted) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Text(
                        text = title,
                        color = FoxoColors.TextPrimary,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Bold,
                    )
                    FoxoBadgePill(
                        text = tagText,
                        bgColor = if (granted) FoxoColors.SuccessBg else FoxoColors.AccentBg,
                        textColor = if (granted) FoxoColors.Success else FoxoColors.AccentDark,
                        borderColor = if (granted) FoxoColors.SuccessBorder else FoxoColors.AccentBadgeBorder,
                    )
                }
                Spacer(modifier = Modifier.height(4.dp))
                Text(
                    text = description,
                    color = FoxoColors.TextSecondary,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Medium,
                    lineHeight = 16.sp,
                )
            }
            FoxoSecondaryButton(
                text = actionText,
                onClick = onAction,
                enabled = !granted,
                accentSoft = !granted,
                minHeight = 36.dp,
            )
        }
    }
}

@Composable
private fun OnboardingStepModeAndTier(
    settings: FoxoSettings,
    strings: FoxoStrings,
    onUpdateSettings: (FoxoSettings) -> Unit,
) {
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
            .verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        FoxoCascadeItem(index = 0, triggerKey = "ob_2", onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(
                    text = strings.onboardingModeTitle,
                    color = FoxoColors.TextPrimary,
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold,
                )
                Text(
                    text = strings.onboardingModeDesc,
                    color = FoxoColors.TextSecondary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                    lineHeight = 18.sp,
                )
            }
        }

        FoxoCascadeItem(index = 1, triggerKey = "ob_2", onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.labelTranslationMode)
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
                    Spacer(modifier = Modifier.height(10.dp))
                    FoxoHorizontalDivider()
                    Spacer(modifier = Modifier.height(8.dp))
                    Text(
                        text = if (settings.translationMode == TranslationMode.ONLINE) {
                            strings.onboardingOnlineCardDesc
                        } else {
                            strings.onboardingLocalCardDesc
                        },
                        color = FoxoColors.TextSecondary,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                        lineHeight = 17.sp,
                    )
                }
            }
        }

        FoxoCascadeItem(index = 2, triggerKey = "ob_2", onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.labelAutoPerfTier)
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
    }
}
