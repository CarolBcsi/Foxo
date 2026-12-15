package com.foxo.android.ui.screens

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
import com.foxo.android.pack.GamePackSummary
import com.foxo.android.ui.FoxoStrings
import com.foxo.android.ui.design.FoxoBadgePill
import com.foxo.android.ui.design.FoxoCard
import com.foxo.android.ui.design.FoxoCascadeItem
import com.foxo.android.ui.design.FoxoColors
import com.foxo.android.ui.design.FoxoPrimaryButton
import com.foxo.android.ui.design.FoxoSearchBar
import com.foxo.android.ui.design.FoxoSecondaryButton
import com.foxo.android.ui.design.FoxoSectionDivider
import com.foxo.android.ui.design.drawAnimatedCheckmark
import com.foxo.android.ui.design.foxoPressScale

@Composable
fun PacksScreen(
    packs: List<GamePackSummary>,
    activePackId: String,
    strings: FoxoStrings,
    onSelectPack: (String) -> Unit,
    onImportJson: () -> Unit,
    onImportCsvTsv: () -> Unit,
    modifier: Modifier = Modifier,
) {
    var query by remember { mutableStateOf("") }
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
        // Search & Import Bar
        FoxoCascadeItem(index = 0, triggerKey = "packs", onlyOnce = true) {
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

        // Loaded Packs Section
        FoxoCascadeItem(index = 1, triggerKey = "packs", onlyOnce = true) {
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
            FoxoCascadeItem(index = 2, triggerKey = "packs", onlyOnce = true) {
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
                FoxoCascadeItem(index = (idx + 2).coerceAtMost(10), triggerKey = "packs", onlyOnce = true) {
                    PackRowCard(
                        pack = pack,
                        isActive = isActive,
                        strings = strings,
                        onActivate = { onSelectPack(pack.id) },
                    )
                }
            }
        }

        Spacer(modifier = Modifier.height(16.dp))
    }
}

@Composable
private fun PackRowCard(
    pack: GamePackSummary,
    isActive: Boolean,
    strings: FoxoStrings,
    onActivate: () -> Unit,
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
                    .height(34.dp)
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
        }

        Spacer(modifier = Modifier.width(10.dp))

        if (isActive) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                FoxoBadgePill(
                    text = strings.packActiveBadge,
                    bgColor = FoxoColors.AccentBg,
                    textColor = FoxoColors.AccentDark,
                    borderColor = FoxoColors.AccentBadgeBorder,
                )
                Canvas(modifier = Modifier.size(18.dp)) {
                    drawAnimatedCheckmark(
                        center = Offset(size.width / 2f, size.height / 2f),
                        scale = 1.0f,
                        progress = 1f,
                        color = FoxoColors.Accent,
                        strokeWidth = 2.dp.toPx(),
                    )
                }
            }
        } else {
            FoxoSecondaryButton(
                text = strings.btnActivatePack,
                onClick = onActivate,
                minHeight = 34.dp,
            )
        }
    }
}
