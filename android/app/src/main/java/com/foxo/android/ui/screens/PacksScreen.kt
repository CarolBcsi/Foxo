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
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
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
import com.foxo.android.pack.BUILTIN_PROTECTED_PACK_IDS
import com.foxo.android.pack.GamePack
import com.foxo.android.pack.GamePackSummary
import com.foxo.android.pack.OnlinePacksUiState
import com.foxo.android.pack.PACK_ORIGIN_PERSONAL
import com.foxo.android.pack.PackBuildResult
import com.foxo.android.pack.PackBuildUsage
import com.foxo.android.pack.PackBuilder
import com.foxo.android.pack.PackBuilderProviderInfo
import com.foxo.android.pack.PackSyncMode
import com.foxo.android.pack.RemotePackItem
import com.foxo.android.ui.FoxoStrings
import com.foxo.android.ui.design.FoxoBadgePill
import com.foxo.android.ui.design.FoxoCard
import com.foxo.android.ui.design.FoxoCascadeItem
import com.foxo.android.ui.design.FoxoCollapsibleBar
import com.foxo.android.ui.design.FoxoColors
import com.foxo.android.ui.design.FoxoDangerButton
import com.foxo.android.ui.design.FoxoDialog
import com.foxo.android.ui.design.FoxoPrimaryButton
import com.foxo.android.ui.design.FoxoSearchBar
import com.foxo.android.ui.design.FoxoSecondaryButton
import com.foxo.android.ui.design.FoxoSectionDivider
import com.foxo.android.ui.design.FoxoSegmentedControl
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
        val isFork: Boolean = false,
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

    data class ConfirmResetOfficial(
        val remoteItem: RemotePackItem,
    ) : PackBuilderDialogState

    data class OnlineSyncDone(
        val title: String,
        val message: String,
        val installedPackId: String? = null,
    ) : PackBuilderDialogState
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PacksScreen(
    packs: List<GamePackSummary>,
    activePackId: String,
    settings: FoxoSettings,
    buildState: PackBuilderUiState,
    onlineState: OnlinePacksUiState,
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
    onCheckOnlineCatalog: () -> Unit,
    onSyncOnlinePack: (RemotePackItem, PackSyncMode) -> Unit,
    onUpdateAllOnlinePacks: () -> Unit,
    onRequestResetOfficial: (RemotePackItem) -> Unit,
    onConfirmResetOfficial: (RemotePackItem) -> Unit,
    onSavePackRepoSource: (String) -> Unit,
    onResetPackRepoSource: () -> Unit,
    onDismissDialog: () -> Unit,
    modifier: Modifier = Modifier,
) {
    var subTab by remember { mutableStateOf("installed") }
    var query by remember { mutableStateOf("") }
    var onlineQuery by remember { mutableStateOf("") }
    var customSourceExpanded by remember { mutableStateOf(false) }
    var customSourceDraft by remember(settings.packRepoSource) { mutableStateOf(settings.packRepoSource) }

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
    val remoteById = remember(onlineState.catalog) {
        onlineState.catalog?.packs?.associateBy { it.id }.orEmpty()
    }
    val installedIds = remember(packs) { packs.map { it.id }.toSet() }
    val filteredOnline = remember(onlineState.catalog, onlineQuery) {
        val all = onlineState.catalog?.packs.orEmpty()
        val q = onlineQuery.trim().lowercase()
        if (q.isEmpty()) {
            all
        } else {
            all.filter { p ->
                p.name.lowercase().contains(q) ||
                    p.id.lowercase().contains(q) ||
                    p.srcLang.lowercase().contains(q) ||
                    p.destLang.lowercase().contains(q) ||
                    p.description.lowercase().contains(q)
            }
        }
    }

    var autoFetchedOnline by rememberSaveable { mutableStateOf(false) }

    LaunchedEffect(subTab) {
        val cat = onlineState.catalog
        if (subTab == "online" && !autoFetchedOnline && (cat == null || cat.fromCache) && !onlineState.checking) {
            autoFetchedOnline = true
            onCheckOnlineCatalog()
        }
    }

    LazyColumn(
        modifier = modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item(key = "packs_tab_switcher") {
            FoxoSegmentedControl(
                options = listOf(
                    "installed" to strings.onlinePacks.tabInstalled,
                    "online" to strings.onlinePacks.tabOnline,
                    "create" to strings.onlinePacks.tabCreate,
                ),
                selectedKey = subTab,
                onSelect = { subTab = it },
            )
        }

        if (onlineState.syncing) {
            item(key = "packs_sync_banner") {
                val syncShape = RoundedCornerShape(10.dp)
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(syncShape)
                        .background(FoxoColors.AccentBg)
                        .border(1.dp, FoxoColors.AccentBadgeBorder, syncShape)
                        .padding(horizontal = 12.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = onlineState.syncingProgressText.ifBlank {
                            String.format(Locale.US, strings.onlinePacks.syncingPackFmt, onlineState.syncingPackName)
                        },
                        color = FoxoColors.AccentDark,
                        fontSize = 12.5.sp,
                        fontWeight = FontWeight.Bold,
                    )
                }
            }
        }

        when (subTab) {
            "installed" -> {
                if (onlineState.updates.isNotEmpty()) {
                    item(key = "installed_updates_banner") {
                        val bannerShape = RoundedCornerShape(12.dp)
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clip(bannerShape)
                                .background(FoxoColors.AccentBg)
                                .border(1.dp, FoxoColors.AccentBadgeBorder, bannerShape)
                                .padding(horizontal = 12.dp, vertical = 10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            Text(
                                text = String.format(
                                    Locale.US,
                                    strings.onlinePacks.updatesBannerFmt,
                                    onlineState.updates.size,
                                ),
                                color = FoxoColors.AccentDark,
                                fontSize = 13.sp,
                                fontWeight = FontWeight.Bold,
                                modifier = Modifier.weight(1f),
                            )
                            FoxoPrimaryButton(
                                text = strings.onlinePacks.btnUpdateAll,
                                onClick = onUpdateAllOnlinePacks,
                                enabled = !onlineState.syncing && !buildState.isRunning,
                                minHeight = 32.dp,
                            )
                        }
                    }
                }

                item(key = "installed_controls") {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        FoxoSearchBar(
                            query = query,
                            onQueryChange = { query = it },
                            placeholder = strings.searchPacksPlaceholder,
                        )
                        FlowRow(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            FoxoPrimaryButton(
                                text = strings.btnImportJson,
                                onClick = onImportJson,
                                minHeight = 38.dp,
                            )
                            FoxoSecondaryButton(
                                text = strings.btnImportCsvTsv,
                                onClick = onImportCsvTsv,
                                accentSoft = true,
                                minHeight = 38.dp,
                            )
                            FoxoSecondaryButton(
                                text = if (onlineState.checking) strings.onlinePacks.checkingCatalog else strings.onlinePacks.btnCheckUpdates,
                                onClick = onCheckOnlineCatalog,
                                enabled = !onlineState.checking && !onlineState.syncing,
                                minHeight = 38.dp,
                            )
                        }
                    }
                }

                item(key = "installed_section_header") {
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
                    item(key = "installed_empty") {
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
                    items(
                        items = filtered,
                        key = { "installed_${it.id}" },
                    ) { pack ->
                        val isActive = pack.id == activePackId
                        val remoteUpdate = onlineState.updates[pack.id]
                        val remoteItem = remoteById[pack.id]
                        PackRowCard(
                            pack = pack,
                            isActive = isActive,
                            isBusy = buildState.isRunning || onlineState.syncing,
                            remoteUpdate = remoteUpdate,
                            remoteItem = remoteItem,
                            strings = strings,
                            onActivate = { onSelectPack(pack.id) },
                            onOnlineUpdate = {
                                if (remoteUpdate != null) {
                                    onSyncOnlinePack(remoteUpdate, PackSyncMode.SMART_MERGE)
                                }
                            },
                            onResetOfficial = {
                                if (remoteItem != null) {
                                    onRequestResetOfficial(remoteItem)
                                }
                            },
                            onUpdate = { onRequestUpdatePack(pack) },
                            onDelete = { onRequestDeletePack(pack) },
                        )
                    }
                }
            }

            "online" -> {
                item(key = "online_controls") {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        FoxoSearchBar(
                            query = onlineQuery,
                            onQueryChange = { onlineQuery = it },
                            placeholder = strings.onlinePacks.searchOnlinePlaceholder,
                        )
                        FlowRow(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            FoxoSecondaryButton(
                                text = if (onlineState.checking) strings.onlinePacks.checkingCatalog else strings.onlinePacks.btnCheckUpdates,
                                onClick = onCheckOnlineCatalog,
                                enabled = !onlineState.checking && !onlineState.syncing,
                                accentSoft = true,
                                minHeight = 36.dp,
                            )
                            if (onlineState.updates.isNotEmpty()) {
                                FoxoPrimaryButton(
                                    text = String.format(
                                        Locale.US,
                                        strings.onlinePacks.btnUpdateAllFmt,
                                        onlineState.updates.size,
                                    ),
                                    onClick = onUpdateAllOnlinePacks,
                                    enabled = !onlineState.syncing && !buildState.isRunning,
                                    minHeight = 36.dp,
                                )
                            }
                        }

                        val cat = onlineState.catalog
                        val statusLine = when {
                            onlineState.checking -> strings.onlinePacks.checkingCatalog
                            onlineState.errorMessage.isNotBlank() -> onlineState.errorMessage
                            cat != null && cat.success -> String.format(
                                Locale.US,
                                strings.onlinePacks.catalogSourceFmt,
                                cat.sourceLabel.ifBlank { cat.repoSource },
                                cat.packs.size,
                            )
                            else -> strings.onlinePacks.catalogNotLoaded
                        }
                        Text(
                            text = statusLine,
                            color = if (onlineState.errorMessage.isNotBlank()) FoxoColors.Danger else FoxoColors.TextMuted,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Medium,
                        )

                        FoxoCollapsibleBar(
                            title = strings.onlinePacks.customSourceTitle,
                            subtitle = settings.packRepoSource.ifBlank { "miaoyu2233/Foxo-Packs" },
                            badge = if (settings.packRepoSource.isBlank()) strings.onlinePacks.badgeBuiltinOfficial else "",
                            expanded = customSourceExpanded,
                            onToggle = { customSourceExpanded = !customSourceExpanded },
                        ) {
                            Spacer(modifier = Modifier.height(6.dp))
                            FoxoTextField(
                                value = customSourceDraft,
                                onValueChange = { customSourceDraft = it },
                                label = strings.onlinePacks.customSourceTitle,
                                placeholder = strings.onlinePacks.customSourcePlaceholder,
                                enabled = !onlineState.checking && !onlineState.syncing,
                            )
                            Spacer(modifier = Modifier.height(8.dp))
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                FoxoPrimaryButton(
                                    text = strings.onlinePacks.btnSaveAndRefresh,
                                    onClick = { onSavePackRepoSource(customSourceDraft) },
                                    enabled = !onlineState.checking && !onlineState.syncing,
                                    minHeight = 34.dp,
                                    modifier = Modifier.weight(1f),
                                )
                                FoxoSecondaryButton(
                                    text = strings.onlinePacks.btnResetSource,
                                    onClick = {
                                        customSourceDraft = ""
                                        onResetPackRepoSource()
                                    },
                                    enabled = !onlineState.checking && !onlineState.syncing,
                                    minHeight = 34.dp,
                                    modifier = Modifier.weight(1f),
                                )
                            }
                        }
                    }
                }

                if (filteredOnline.isEmpty()) {
                    item(key = "online_empty") {
                        FoxoCard {
                            Text(
                                text = if (onlineState.catalog == null) {
                                    strings.onlinePacks.catalogNotLoaded
                                } else {
                                    strings.onlinePacks.onlineEmptySearch
                                },
                                color = FoxoColors.TextMuted,
                                fontSize = 13.sp,
                                fontWeight = FontWeight.Medium,
                            )
                        }
                    }
                } else {
                    items(
                        items = filteredOnline,
                        key = { "online_${it.id}" },
                    ) { remote ->
                        val isInstalled = remote.id in installedIds
                        val hasUpdate = remote.id in onlineState.updates
                        OnlinePackRowCard(
                            remote = remote,
                            isInstalled = isInstalled,
                            hasUpdate = hasUpdate,
                            isBusy = onlineState.syncing || buildState.isRunning,
                            strings = strings,
                            onDownloadOrUpdate = { onSyncOnlinePack(remote, PackSyncMode.SMART_MERGE) },
                            onResetOfficial = { onRequestResetOfficial(remote) },
                        )
                    }
                }
            }

            else -> {
                item(key = "create_pack_form") {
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
            }
        }

        item(key = "packs_bottom_spacer") {
            Spacer(modifier = Modifier.height(16.dp))
        }
    }

    PackBuilderDialogs(
        dialogState = dialogState,
        strings = strings,
        onConfirmStartBuild = onConfirmStartBuild,
        onConfirmStartUpdate = onConfirmStartUpdate,
        onConfirmSavePartial = onConfirmSavePartial,
        onSwitchActivePack = onSelectPack,
        onConfirmDeletePack = onConfirmDeletePack,
        onConfirmResetOfficial = onConfirmResetOfficial,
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

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PackRowCard(
    pack: GamePackSummary,
    isActive: Boolean,
    isBusy: Boolean,
    remoteUpdate: RemotePackItem?,
    remoteItem: RemotePackItem?,
    strings: FoxoStrings,
    onActivate: () -> Unit,
    onOnlineUpdate: () -> Unit,
    onResetOfficial: () -> Unit,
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
            FlowRow(
                verticalArrangement = Arrangement.spacedBy(4.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text(
                    text = pack.name,
                    color = FoxoColors.TextPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.Bold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                FoxoBadgePill(
                    text = "v${pack.version}",
                    bgColor = FoxoColors.SurfaceMuted,
                    textColor = FoxoColors.TextSecondary,
                    borderColor = FoxoColors.BorderCtrl,
                )
                if (pack.id in BUILTIN_PROTECTED_PACK_IDS) {
                    FoxoBadgePill(
                        text = strings.onlinePacks.badgeBuiltinOfficial,
                        bgColor = FoxoColors.SurfaceElevated,
                        textColor = FoxoColors.TextSecondary,
                        borderColor = FoxoColors.BorderLight,
                    )
                } else if (pack.isOfficial) {
                    FoxoBadgePill(
                        text = strings.onlinePacks.badgeOfficial,
                        bgColor = FoxoColors.SurfaceElevated,
                        textColor = FoxoColors.TextSecondary,
                        borderColor = FoxoColors.BorderLight,
                    )
                }
                if (pack.origin.equals(PACK_ORIGIN_PERSONAL, ignoreCase = true)) {
                    FoxoBadgePill(
                        text = strings.onlinePacks.badgePersonal,
                        bgColor = FoxoColors.AccentBg,
                        textColor = FoxoColors.AccentDark,
                        borderColor = FoxoColors.AccentBadgeBorder,
                    )
                }
                if (remoteUpdate != null) {
                    FoxoBadgePill(
                        text = String.format(Locale.US, strings.onlinePacks.badgeUpdateAvailFmt, remoteUpdate.version),
                        bgColor = FoxoColors.AccentBg,
                        textColor = FoxoColors.AccentDark,
                        borderColor = FoxoColors.Accent,
                    )
                }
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
            FlowRow(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                if (!isActive) {
                    FoxoSecondaryButton(
                        text = strings.btnActivatePack,
                        onClick = onActivate,
                        accentSoft = true,
                        minHeight = 32.dp,
                    )
                }
                if (remoteUpdate != null) {
                    FoxoPrimaryButton(
                        text = strings.onlinePacks.btnOnlineUpdate,
                        onClick = onOnlineUpdate,
                        enabled = !isBusy,
                        minHeight = 32.dp,
                    )
                }
                if (remoteItem != null) {
                    FoxoSecondaryButton(
                        text = strings.onlinePacks.btnResetOfficial,
                        onClick = onResetOfficial,
                        enabled = !isBusy,
                        minHeight = 32.dp,
                    )
                }
                if (pack.canAiUpdate) {
                    FoxoSecondaryButton(
                        text = strings.packBuilder.btnUpdatePack,
                        onClick = onUpdate,
                        enabled = !isBusy,
                        minHeight = 32.dp,
                    )
                }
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

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun OnlinePackRowCard(
    remote: RemotePackItem,
    isInstalled: Boolean,
    hasUpdate: Boolean,
    isBusy: Boolean,
    strings: FoxoStrings,
    onDownloadOrUpdate: () -> Unit,
    onResetOfficial: () -> Unit,
) {
    val shape = RoundedCornerShape(14.dp)
    val bg = if (hasUpdate) FoxoColors.SurfaceElevated else FoxoColors.CardBg
    val borderCol = if (hasUpdate) FoxoColors.Accent else FoxoColors.BorderLight
    val sizeKb = if (remote.sizeBytes > 0L) ((remote.sizeBytes + 512L) / 1024L).coerceAtLeast(1L) else 0L

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(shape)
            .background(bg)
            .border(if (hasUpdate) 1.25.dp else 1.dp, borderCol, shape)
            .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        FlowRow(
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            Text(
                text = remote.name,
                color = FoxoColors.TextPrimary,
                fontSize = 14.sp,
                fontWeight = FontWeight.Bold,
            )
            FoxoBadgePill(
                text = "v${remote.version}",
                bgColor = FoxoColors.SurfaceMuted,
                textColor = FoxoColors.TextSecondary,
                borderColor = FoxoColors.BorderCtrl,
            )
            FoxoBadgePill(
                text = "${remote.srcLang} -> ${remote.destLang}",
                bgColor = FoxoColors.SurfaceElevated,
                textColor = FoxoColors.TextSecondary,
                borderColor = FoxoColors.BorderLight,
            )
            if (remote.reference != null) {
                FoxoBadgePill(
                    text = strings.onlinePacks.badgeIncludesRef,
                    bgColor = FoxoColors.AccentBg,
                    textColor = FoxoColors.AccentDark,
                    borderColor = FoxoColors.AccentBadgeBorder,
                )
            }
        }

        val metaParts = buildList {
            add(remote.id)
            add("${remote.termsCount} ${strings.packTermsUnit} / ${remote.entriesCount} ${strings.packEntriesUnit}")
            if (remote.updatedAt.isNotBlank()) add(remote.updatedAt)
            if (sizeKb > 0L) add("${sizeKb} KB")
        }.joinToString(" | ")
        Text(
            text = metaParts,
            color = FoxoColors.TextMuted,
            fontSize = 12.sp,
            fontWeight = FontWeight.Medium,
        )

        val descText = remote.changelog.ifBlank { remote.description }
        if (descText.isNotBlank()) {
            Text(
                text = descText,
                color = FoxoColors.TextSecondary,
                fontSize = 12.5.sp,
                lineHeight = 17.sp,
            )
        }

        FlowRow(
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            when {
                !isInstalled -> {
                    FoxoPrimaryButton(
                        text = strings.onlinePacks.btnDownloadInstall,
                        onClick = onDownloadOrUpdate,
                        enabled = !isBusy,
                        minHeight = 32.dp,
                    )
                }
                hasUpdate -> {
                    FoxoPrimaryButton(
                        text = String.format(Locale.US, strings.onlinePacks.btnUpdateToFmt, remote.version),
                        onClick = onDownloadOrUpdate,
                        enabled = !isBusy,
                        minHeight = 32.dp,
                    )
                }
                else -> {
                    FoxoBadgePill(
                        text = strings.onlinePacks.badgeUpToDate,
                        bgColor = FoxoColors.SuccessBg,
                        textColor = FoxoColors.Success,
                        borderColor = FoxoColors.SuccessBorder,
                    )
                }
            }
            if (isInstalled) {
                FoxoSecondaryButton(
                    text = strings.onlinePacks.btnResetOfficial,
                    onClick = onResetOfficial,
                    enabled = !isBusy,
                    minHeight = 32.dp,
                )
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
    onConfirmResetOfficial: (RemotePackItem) -> Unit,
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
            val msgFmt = if (dialogState.isFork) pb.packConfirmForkUpdateMsgFmt else pb.packConfirmUpdateMsgFmt
            val msg = String.format(
                Locale.US,
                msgFmt,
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
            val msgFmt = if (r.forked) pb.packForkUpdateDoneMsgFmt else pb.packUpdateDoneMsgFmt
            val msg = String.format(
                Locale.US,
                msgFmt,
                r.name,
                r.version,
                r.addedTerms,
                r.addedEntries,
                r.termsCount,
                r.entriesCount,
                r.usage.totalTokens,
                r.usage.requests,
            )
            if (r.forked) {
                FoxoDialog(
                    visible = true,
                    title = pb.packForkUpdateDoneTitle,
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
            } else {
                FoxoDialog(
                    visible = true,
                    title = pb.packUpdateDoneTitle,
                    message = msg,
                    confirmText = strings.ok,
                    onConfirm = onDismiss,
                    onDismiss = onDismiss,
                )
            }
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
        is PackBuilderDialogState.ConfirmResetOfficial -> {
            val r = dialogState.remoteItem
            val msg = String.format(Locale.US, strings.onlinePacks.resetConfirmMsgFmt, r.name, r.version)
            FoxoDialog(
                visible = true,
                title = strings.onlinePacks.resetConfirmTitle,
                message = msg,
                confirmText = strings.onlinePacks.btnResetOfficial,
                cancelText = strings.cancel,
                isDanger = true,
                onConfirm = { onConfirmResetOfficial(r) },
                onDismiss = onDismiss,
            )
        }
        is PackBuilderDialogState.OnlineSyncDone -> {
            val installPid = dialogState.installedPackId
            if (installPid != null) {
                FoxoDialog(
                    visible = true,
                    title = dialogState.title,
                    message = dialogState.message,
                    confirmText = pb.btnSwitchNow,
                    cancelText = strings.close,
                    onConfirm = {
                        onDismiss()
                        onSwitchActivePack(installPid)
                    },
                    onDismiss = onDismiss,
                )
            } else {
                FoxoDialog(
                    visible = true,
                    title = dialogState.title,
                    message = dialogState.message,
                    confirmText = strings.ok,
                    onConfirm = onDismiss,
                    onDismiss = onDismiss,
                )
            }
        }
    }
}
