package com.foxo.android.ui.screens

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.foxo.android.config.FoxoSettings
import com.foxo.android.pack.GamePack
import com.foxo.android.pack.GamePackSummary
import com.foxo.android.pack.PackBuildResult
import com.foxo.android.pack.PackBuildUsage
import com.foxo.android.pack.PackBuilder
import com.foxo.android.pack.PackBuilderProviderInfo
import com.foxo.android.ui.FoxoStrings
import com.foxo.android.ui.design.FoxoBadgePill
import com.foxo.android.ui.design.FoxoCard
import com.foxo.android.ui.design.FoxoCascadeItem
import com.foxo.android.ui.design.FoxoColors
import com.foxo.android.ui.design.FoxoDangerButton
import com.foxo.android.ui.design.FoxoDialog
import com.foxo.android.ui.design.FoxoPrimaryButton
import com.foxo.android.ui.design.FoxoSearchBar
import com.foxo.android.ui.design.FoxoSecondaryButton
import com.foxo.android.ui.design.FoxoSectionDivider
import com.foxo.android.ui.design.FoxoSettingToggleRow
import com.foxo.android.ui.design.FoxoTextField
import com.foxo.android.ui.design.LocalFoxoMotionLevel
import com.foxo.android.ui.design.LocalFoxoMotionProfile
import com.foxo.android.ui.design.drawAnimatedCheckmark
import com.foxo.android.ui.design.foxoEaseOutSpec
import com.foxo.android.ui.design.foxoPressScale
import java.util.Locale

enum class PackBuildStatusTone {
    NEUTRAL,
    SUCCESS,
    ERROR,
}

data class PackBuilderUiState(
    val gameName: String = "",
    val referenceText: String = "",
    val enableSearch: Boolean = true,
    val isRunning: Boolean = false,
    val isUpdate: Boolean = false,
    val progressPercent: Int = 0,
    val statusText: String = "",
    val statusTone: PackBuildStatusTone = PackBuildStatusTone.NEUTRAL,
    val usage: PackBuildUsage = PackBuildUsage(),
)

sealed interface PackBuilderDialogState {
    data class ConfirmBuild(
        val gameName: String,
        val provider: PackBuilderProviderInfo,
        val enableSearch: Boolean,
    ) : PackBuilderDialogState

    data class ConfirmUpdate(
        val packId: String,
        val packName: String,
        val updatedAt: String,
        val provider: PackBuilderProviderInfo,
        val enableSearch: Boolean,
    ) : PackBuilderDialogState

    data class SavePartial(
        val partialPack: GamePack,
        val totalTokens: Int,
    ) : PackBuilderDialogState

    data class BuildCompleted(
        val result: PackBuildResult,
    ) : PackBuilderDialogState

    data class UpdateUpToDate(
        val result: PackBuildResult,
    ) : PackBuilderDialogState

    data class UpdateCompleted(
        val result: PackBuildResult,
    ) : PackBuilderDialogState

    data class BuildFailed(
        val errorMessage: String,
    ) : PackBuilderDialogState

    data class ProviderUnsupported(
        val reason: String,
    ) : PackBuilderDialogState

    data class ConfirmDelete(
        val packId: String,
        val packName: String,
    ) : PackBuilderDialogState
}

@Composable
fun PacksScreen(
    packs: List<GamePackSummary>,
    activePackId: String,
    settings: FoxoSettings,
    buildState: PackBuilderUiState,
    dialogState: PackBuilderDialogState?,
    strings: FoxoStrings,
    onSelectPack: (String) -> Unit,
    onImportJson: () -> Unit,
    onImportCsvTsv: () -> Unit,
    onGameNameChange: (String) -> Unit,
    onReferenceTextChange: (String) -> Unit,
    onEnableSearchChange: (Boolean) -> Unit,
    onGoConfigureProvider: () -> Unit,
    onRequestStartBuild: () -> Unit,
    onConfirmStartBuild: (gameName: String, enableSearch: Boolean) -> Unit,
    onCancelBuild: () -> Unit,
    onRequestUpdatePack: (GamePackSummary) -> Unit,
    onConfirmStartUpdate: (packId: String, packName: String, enableSearch: Boolean) -> Unit,
    onRequestDeletePack: (GamePackSummary) -> Unit,
    onConfirmDeletePack: (String) -> Unit,
    onConfirmSavePartial: (GamePack) -> Unit,
    onDismissDialog: () -> Unit,
    modifier: Modifier = Modifier,
) {
    var query by remember { mutableStateOf("") }
    val provider = remember(settings.ai, settings.translationMode, settings.language) {
        PackBuilder.resolveProvider(settings)
    }
    val filtered = remember(packs, query) {
        val q = query.trim().lowercase()
        if (q.isEmpty()) {
            packs
        } else {
            packs.filter { p ->
                p.name.lowercase().contains(q) || p.id.lowercase().contains(q)
            }
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        // 1. In-App AI Pack Builder Section
        FoxoCascadeItem(index = 0, triggerKey = "packs", onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FoxoSectionDivider(title = strings.packBuilder.sectionAiPackBuilder)
                FoxoCard {
                    ProviderStatusBanner(
                        provider = provider,
                        strings = strings,
                        onGoConfigureProvider = onGoConfigureProvider,
                    )

                    Spacer(modifier = Modifier.height(10.dp))
                    FoxoTextField(
                        value = buildState.gameName,
                        onValueChange = onGameNameChange,
                        label = strings.packBuilder.labelPackGameName,
                        placeholder = strings.packBuilder.placeholderPackGameName,
                        enabled = !buildState.isRunning,
                    )

                    Spacer(modifier = Modifier.height(10.dp))
                    FoxoTextField(
                        value = buildState.referenceText,
                        onValueChange = onReferenceTextChange,
                        label = strings.packBuilder.labelPackReference,
                        placeholder = strings.packBuilder.placeholderPackReference,
                        enabled = !buildState.isRunning,
                        singleLine = false,
                        minHeight = 76.dp,
                        maxLines = 4,
                    )

                    Spacer(modifier = Modifier.height(8.dp))
                    FoxoSettingToggleRow(
                        title = strings.packBuilder.labelPackEnableSearch,
                        description = strings.packBuilder.descPackEnableSearch,
                        checked = buildState.enableSearch,
                        onCheckedChange = onEnableSearchChange,
                        enabled = !buildState.isRunning,
                    )

                    Spacer(modifier = Modifier.height(10.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        FoxoPrimaryButton(
                            text = strings.packBuilder.btnStartPackBuild,
                            onClick = onRequestStartBuild,
                            enabled = provider.supported && !buildState.isRunning,
                            minHeight = 42.dp,
                            modifier = Modifier.weight(1f),
                        )
                        if (buildState.isRunning) {
                            FoxoDangerButton(
                                text = strings.packBuilder.btnCancelPackBuild,
                                onClick = onCancelBuild,
                                minHeight = 42.dp,
                            )
                        }
                    }

                    if (buildState.isRunning || buildState.statusText.isNotBlank()) {
                        Spacer(modifier = Modifier.height(10.dp))
                        PackBuildProgressPanel(
                            state = buildState,
                            strings = strings,
                        )
                    }
                }
            }
        }

        // 2. Search & Import Bar
        FoxoCascadeItem(index = 1, triggerKey = "packs", onlyOnce = true) {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                FoxoSearchBar(
                    query = query,
                    onQueryChange = { query = it },
                    placeholder = strings.searchPacksPlaceholder,
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    FoxoPrimaryButton(
                        text = strings.btnImportJson,
                        onClick = onImportJson,
                        minHeight = 40.dp,
                        modifier = Modifier.weight(1f),
                    )
                    FoxoSecondaryButton(
                        text = strings.btnImportCsvTsv,
                        onClick = onImportCsvTsv,
                        accentSoft = true,
                        minHeight = 40.dp,
                        modifier = Modifier.weight(1f),
                    )
                }
            }
        }

        // 3. Loaded Packs Section
        FoxoCascadeItem(index = 2, triggerKey = "packs", onlyOnce = true) {
            FoxoSectionDivider(
                title = strings.sectionLoadedPacks,
                trailing = {
                    if (activePackId.isNotBlank() && activePackId != "none") {
                        FoxoSecondaryButton(
                            text = strings.btnDisablePack,
                            onClick = { onSelectPack("none") },
                            minHeight = 30.dp,
                        )
                    }
                },
            )
        }

        if (filtered.isEmpty()) {
            FoxoCascadeItem(index = 3, triggerKey = "packs", onlyOnce = true) {
                FoxoCard {
                    Text(
                        text = strings.packsEmptySearch,
                        color = FoxoColors.TextMuted,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                    )
                }
            }
        } else {
            filtered.forEachIndexed { idx, pack ->
                val isActive = pack.id == activePackId
                FoxoCascadeItem(index = (idx + 3).coerceAtMost(10), triggerKey = "packs", onlyOnce = true) {
                    PackRowCard(
                        pack = pack,
                        isActive = isActive,
                        isBusy = buildState.isRunning,
                        strings = strings,
                        onActivate = { onSelectPack(pack.id) },
                        onUpdate = { onRequestUpdatePack(pack) },
                        onDelete = { onRequestDeletePack(pack) },
                    )
                }
            }
        }

        Spacer(modifier = Modifier.height(16.dp))
    }

    PackBuilderDialogs(
        dialogState = dialogState,
        strings = strings,
        onConfirmStartBuild = onConfirmStartBuild,
        onConfirmStartUpdate = onConfirmStartUpdate,
        onConfirmSavePartial = onConfirmSavePartial,
        onSwitchActivePack = onSelectPack,
        onConfirmDeletePack = onConfirmDeletePack,
        onGoConfigureProvider = onGoConfigureProvider,
        onDismiss = onDismissDialog,
    )
}

@Composable
private fun ProviderStatusBanner(
    provider: PackBuilderProviderInfo,
    strings: FoxoStrings,
    onGoConfigureProvider: () -> Unit,
) {
    val shape = RoundedCornerShape(10.dp)
    val bg = if (provider.supported) FoxoColors.AccentBg else FoxoColors.BgWindow
    val border = if (provider.supported) FoxoColors.AccentBadgeBorder else FoxoColors.BorderCtrl

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(shape)
            .background(bg)
            .border(1.dp, border, shape)
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        if (provider.supported) {
            Text(
                text = String.format(
                    Locale.US,
                    strings.packBuilder.packProviderReadyFmt,
                    provider.providerLabel,
                    provider.model,
                ),
                color = FoxoColors.AccentDark,
                fontSize = 12.sp,
                fontWeight = FontWeight.Bold,
                lineHeight = 17.sp,
            )
            if (provider.borrowedModel && provider.reason.isNotBlank()) {
                Text(
                    text = provider.reason,
                    color = FoxoColors.TextSecondary,
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Medium,
                    lineHeight = 16.sp,
                )
            }
        } else {
            Text(
                text = provider.reason,
                color = FoxoColors.TextSecondary,
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
                lineHeight = 17.sp,
            )
            FoxoSecondaryButton(
                text = strings.packBuilder.btnGoConfigureProvider,
                onClick = onGoConfigureProvider,
                accentSoft = true,
                minHeight = 32.dp,
            )
        }
    }
}

@Composable
private fun PackBuildProgressPanel(
    state: PackBuilderUiState,
    strings: FoxoStrings,
) {
    val level = LocalFoxoMotionLevel.current
    val profile = LocalFoxoMotionProfile.current
    val shape = RoundedCornerShape(10.dp)
    val statusColor = when (state.statusTone) {
        PackBuildStatusTone.SUCCESS -> FoxoColors.Success
        PackBuildStatusTone.ERROR -> FoxoColors.Danger
        PackBuildStatusTone.NEUTRAL -> FoxoColors.TextPrimary
    }
    val targetFraction = (state.progressPercent.coerceIn(0, 100) / 100f)
    val animatedFraction by animateFloatAsState(
        targetValue = targetFraction,
        animationSpec = foxoEaseOutSpec(profile.selectionMs, level),
        label = "packBuildProgress",
    )

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(shape)
            .background(FoxoColors.BgWindow)
            .border(1.dp, FoxoColors.BorderLight, shape)
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text(
                text = state.statusText,
                color = statusColor,
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
                lineHeight = 17.sp,
                modifier = Modifier.weight(1f),
            )
            if (state.usage.totalTokens > 0) {
                Text(
                    text = String.format(
                        Locale.US,
                        strings.packBuilder.packTokenUsageFmt,
                        state.usage.totalTokens,
                        state.usage.requests,
                    ),
                    color = FoxoColors.AccentDark,
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
        }

        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(6.dp)
                .clip(RoundedCornerShape(999.dp))
                .background(FoxoColors.SurfaceMuted),
        ) {
            if (animatedFraction > 0.005f) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth(animatedFraction.coerceIn(0.02f, 1f))
                        .fillMaxHeight()
                        .clip(RoundedCornerShape(999.dp))
                        .background(FoxoColors.Accent),
                )
            }
        }
    }
}

@Composable
private fun PackRowCard(
    pack: GamePackSummary,
    isActive: Boolean,
    isBusy: Boolean,
    strings: FoxoStrings,
    onActivate: () -> Unit,
    onUpdate: () -> Unit,
    onDelete: () -> Unit,
) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val shape = RoundedCornerShape(14.dp)
    val bg = when {
        isActive -> FoxoColors.SurfaceElevated
        pressed -> FoxoColors.SurfaceSoft
        else -> FoxoColors.CardBg
    }
    val borderCol = if (isActive) FoxoColors.Accent else FoxoColors.BorderLight

    Row(
        modifier = Modifier
            .fillMaxWidth()
            .foxoPressScale(pressed = pressed)
            .clip(shape)
            .background(bg)
            .border(if (isActive) 1.25.dp else 1.dp, borderCol, shape)
            .clickable(interactionSource = interaction, indication = null) { onActivate() }
            .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (isActive) {
            Box(
                modifier = Modifier
                    .width(3.dp)
                    .height(40.dp)
                    .clip(RoundedCornerShape(999.dp))
                    .background(FoxoColors.Accent),
            )
            Spacer(modifier = Modifier.width(10.dp))
        }

        Column(modifier = Modifier.weight(1f)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text(
                    text = pack.name,
                    color = FoxoColors.TextPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.Bold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f, fill = false),
                )
                FoxoBadgePill(
                    text = "v${pack.version}",
                    bgColor = FoxoColors.SurfaceMuted,
                    textColor = FoxoColors.TextSecondary,
                    borderColor = FoxoColors.BorderCtrl,
                )
                if (isActive) {
                    FoxoBadgePill(
                        text = strings.packActiveBadge,
                        bgColor = FoxoColors.AccentBg,
                        textColor = FoxoColors.AccentDark,
                        borderColor = FoxoColors.AccentBadgeBorder,
                    )
                    Canvas(modifier = Modifier.size(16.dp)) {
                        drawAnimatedCheckmark(
                            center = Offset(size.width / 2f, size.height / 2f),
                            scale = 1.0f,
                            progress = 1f,
                            color = FoxoColors.Accent,
                            strokeWidth = 2.dp.toPx(),
                        )
                    }
                }
            }
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = "${pack.id} | ${pack.termsCount} ${strings.packTermsUnit} / ${pack.entriesCount} ${strings.packEntriesUnit}",
                color = FoxoColors.TextMuted,
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Spacer(modifier = Modifier.height(8.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (!isActive) {
                    FoxoSecondaryButton(
                        text = strings.btnActivatePack,
                        onClick = onActivate,
                        accentSoft = true,
                        minHeight = 32.dp,
                    )
                }
                FoxoSecondaryButton(
                    text = strings.packBuilder.btnUpdatePack,
                    onClick = onUpdate,
                    enabled = !isBusy,
                    minHeight = 32.dp,
                )
                if (pack.canDelete) {
                    FoxoDangerButton(
                        text = strings.packBuilder.btnDeletePack,
                        onClick = onDelete,
                        enabled = !isBusy,
                        minHeight = 32.dp,
                    )
                }
            }
        }
    }
}

@Composable
private fun PackBuilderDialogs(
    dialogState: PackBuilderDialogState?,
    strings: FoxoStrings,
    onConfirmStartBuild: (gameName: String, enableSearch: Boolean) -> Unit,
    onConfirmStartUpdate: (packId: String, packName: String, enableSearch: Boolean) -> Unit,
    onConfirmSavePartial: (GamePack) -> Unit,
    onSwitchActivePack: (String) -> Unit,
    onConfirmDeletePack: (String) -> Unit,
    onGoConfigureProvider: () -> Unit,
    onDismiss: () -> Unit,
) {
    val pb = strings.packBuilder
    when (dialogState) {
        null -> {}
        is PackBuilderDialogState.ConfirmBuild -> {
            val searchDesc = if (dialogState.enableSearch) pb.packSearchOnDesc else pb.packSearchOffDesc
            val msg = String.format(
                Locale.US,
                pb.packConfirmBuildMsgFmt,
                dialogState.gameName,
                dialogState.provider.providerLabel,
                dialogState.provider.model,
                pb.packTierStandardDesc,
                searchDesc,
            )
            FoxoDialog(
                visible = true,
                title = pb.packConfirmBuildTitle,
                message = msg,
                confirmText = strings.confirm,
                cancelText = strings.cancel,
                onConfirm = { onConfirmStartBuild(dialogState.gameName, dialogState.enableSearch) },
                onDismiss = onDismiss,
            )
        }
        is PackBuilderDialogState.ConfirmUpdate -> {
            val searchDesc = if (dialogState.enableSearch) pb.packSearchOnDesc else pb.packSearchOffDesc
            val msg = String.format(
                Locale.US,
                pb.packConfirmUpdateMsgFmt,
                dialogState.packName,
                dialogState.updatedAt.ifBlank { "--" },
                dialogState.provider.providerLabel,
                dialogState.provider.model,
                searchDesc,
            )
            FoxoDialog(
                visible = true,
                title = pb.packConfirmUpdateTitle,
                message = msg,
                confirmText = strings.confirm,
                cancelText = strings.cancel,
                onConfirm = {
                    onConfirmStartUpdate(dialogState.packId, dialogState.packName, dialogState.enableSearch)
                },
                onDismiss = onDismiss,
            )
        }
        is PackBuilderDialogState.SavePartial -> {
            val msg = String.format(
                Locale.US,
                pb.packPartialSaveMsgFmt,
                dialogState.partialPack.terms.size,
                dialogState.partialPack.entries.size,
                dialogState.totalTokens,
            )
            FoxoDialog(
                visible = true,
                title = pb.packPartialSaveTitle,
                message = msg,
                confirmText = pb.btnSavePartial,
                cancelText = strings.cancel,
                onConfirm = { onConfirmSavePartial(dialogState.partialPack) },
                onDismiss = onDismiss,
            )
        }
        is PackBuilderDialogState.BuildCompleted -> {
            val r = dialogState.result
            val famNote = if (r.familiarity == "low") pb.packLowFamiliarityNote else ""
            val msg = String.format(
                Locale.US,
                pb.packBuildDoneMsgFmt,
                r.name,
                r.termsCount,
                r.entriesCount,
                r.usage.totalTokens,
                r.usage.requests,
                famNote,
            )
            FoxoDialog(
                visible = true,
                title = pb.packBuildDoneTitle,
                message = msg,
                confirmText = pb.btnSwitchNow,
                cancelText = strings.close,
                onConfirm = {
                    if (r.packId.isNotBlank()) {
                        onSwitchActivePack(r.packId)
                    } else {
                        onDismiss()
                    }
                },
                onDismiss = onDismiss,
            )
        }
        is PackBuilderDialogState.UpdateUpToDate -> {
            val r = dialogState.result
            val msg = String.format(
                Locale.US,
                pb.packUpdateUpToDateMsgFmt,
                r.name,
                r.termsCount,
                r.entriesCount,
                r.usage.totalTokens,
                r.usage.requests,
            )
            FoxoDialog(
                visible = true,
                title = pb.packUpdateUpToDateTitle,
                message = msg,
                confirmText = strings.ok,
                onConfirm = onDismiss,
                onDismiss = onDismiss,
            )
        }
        is PackBuilderDialogState.UpdateCompleted -> {
            val r = dialogState.result
            val msg = String.format(
                Locale.US,
                pb.packUpdateDoneMsgFmt,
                r.name,
                r.version,
                r.addedTerms,
                r.addedEntries,
                r.termsCount,
                r.entriesCount,
                r.usage.totalTokens,
                r.usage.requests,
            )
            FoxoDialog(
                visible = true,
                title = pb.packUpdateDoneTitle,
                message = msg,
                confirmText = strings.ok,
                onConfirm = onDismiss,
                onDismiss = onDismiss,
            )
        }
        is PackBuilderDialogState.BuildFailed -> {
            FoxoDialog(
                visible = true,
                title = pb.packBuildFailedTitle,
                message = dialogState.errorMessage,
                confirmText = strings.ok,
                isDanger = true,
                onConfirm = onDismiss,
                onDismiss = onDismiss,
            )
        }
        is PackBuilderDialogState.ProviderUnsupported -> {
            FoxoDialog(
                visible = true,
                title = pb.packProviderUnsupportedTitle,
                message = dialogState.reason,
                confirmText = pb.btnGoConfigureProvider,
                cancelText = strings.close,
                onConfirm = {
                    onDismiss()
                    onGoConfigureProvider()
                },
                onDismiss = onDismiss,
            )
        }
        is PackBuilderDialogState.ConfirmDelete -> {
            val msg = String.format(Locale.US, pb.packDeleteMsgFmt, dialogState.packName)
            FoxoDialog(
                visible = true,
                title = pb.packDeleteTitle,
                message = msg,
                confirmText = pb.btnDeletePack,
                cancelText = strings.cancel,
                isDanger = true,
                onConfirm = { onConfirmDeletePack(dialogState.packId) },
                onDismiss = onDismiss,
            )
        }
    }
}
