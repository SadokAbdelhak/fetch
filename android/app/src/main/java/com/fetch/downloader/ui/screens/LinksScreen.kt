package com.fetch.downloader.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.fetch.downloader.core.data.FetchDatabase
import com.fetch.downloader.core.data.LinkHistoryEntity
import com.fetch.downloader.core.media.BrokenLinkChecker
import com.fetch.downloader.core.model.PlatformId
import com.fetch.downloader.ui.components.FetchBadge
import com.fetch.downloader.ui.components.FetchCard
import com.fetch.downloader.ui.components.FetchPrimaryButton
import com.fetch.downloader.ui.components.FetchSecondaryButton
import com.fetch.downloader.ui.components.NotificationBanner
import com.fetch.downloader.ui.components.PlatformIcon
import com.fetch.downloader.ui.theme.LocalFetchColors
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
fun LinksScreen(
    onReanalyzeLink: (PlatformId, String) -> Unit,
) {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val dao = remember(context) { FetchDatabase.getInstance(context).linkHistoryDao() }
    val checker = remember { BrokenLinkChecker() }

    var search by remember { mutableStateOf("") }
    var selectedPlatform by remember { mutableStateOf<String?>(null) }
    var checkingAll by remember { mutableStateOf(false) }
    var checkingId by remember { mutableStateOf<Long?>(null) }
    var banner by remember { mutableStateOf<Pair<String, String>?>(null) }

    val links by dao.observeFiltered(search.trim(), selectedPlatform).collectAsState(initial = emptyList())

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(c.bgApp)
            .padding(horizontal = 16.dp, vertical = 14.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = "Link History & Checker",
                    color = c.textPrimary,
                    style = MaterialTheme.typography.titleLarge,
                    fontWeight = FontWeight.SemiBold,
                )
                Text(
                    text = "Previously analyzed URLs · Separate from completed files",
                    color = c.textMuted,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            if (links.isNotEmpty()) {
                FetchSecondaryButton(
                    text = "Clear",
                    isDanger = true,
                    onClick = { scope.launch(Dispatchers.IO) { dao.clearAll() } },
                )
            }
        }

        Spacer(Modifier.height(10.dp))

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            OutlinedTextField(
                value = search,
                onValueChange = { search = it },
                modifier = Modifier.weight(1f),
                singleLine = true,
                placeholder = { Text("Search URL, title, creator...") },
                leadingIcon = { Icon(Icons.Outlined.Search, contentDescription = null) },
            )
            FetchPrimaryButton(
                text = if (checkingAll) "Checking..." else "Check All",
                enabled = !checkingAll && links.isNotEmpty(),
                onClick = {
                    checkingAll = true
                    scope.launch {
                        var available = 0
                        var unavailable = 0
                        var transient = 0
                        val snapshot = links.take(25)
                        for (item in snapshot) {
                            checkingId = item.id
                            val res = withContext(Dispatchers.IO) {
                                checker.checkOne(item.url)
                            }
                            val statusLabel = when (res.status) {
                                "available" -> "Available"
                                "unavailable" -> "Unavailable"
                                "invalid" -> "Invalid URL"
                                else -> "Temp Error"
                            }
                            withContext(Dispatchers.IO) {
                                dao.updateAvailability(item.id, statusLabel)
                            }
                            when (res.status) {
                                "available" -> available++
                                "unavailable", "invalid" -> unavailable++
                                "network_error" -> transient++
                            }
                            delay(450L)
                        }
                        checkingId = null
                        checkingAll = false
                        banner = "Checked ${snapshot.size} links: $available OK, $unavailable unavailable, $transient temp error." to "info"
                    }
                },
            )
        }

        Spacer(Modifier.height(8.dp))

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            FilterChip(
                selected = selectedPlatform == null,
                onClick = { selectedPlatform = null },
                label = { Text("All", fontSize = 12.sp) },
                colors = FilterChipDefaults.filterChipColors(
                    selectedContainerColor = c.accentSoft,
                    selectedLabelColor = c.accent,
                ),
            )
            PlatformId.entries.forEach { p ->
                FilterChip(
                    selected = selectedPlatform == p.id,
                    onClick = { selectedPlatform = if (selectedPlatform == p.id) null else p.id },
                    label = { Text(p.displayName, fontSize = 12.sp) },
                    colors = FilterChipDefaults.filterChipColors(
                        selectedContainerColor = c.accentSoft,
                        selectedLabelColor = c.accent,
                    ),
                )
            }
        }

        banner?.let { (msg, level) ->
            Spacer(Modifier.height(6.dp))
            NotificationBanner(message = msg, level = level, onDismiss = { banner = null })
        }

        Spacer(Modifier.height(8.dp))

        if (links.isEmpty()) {
            FetchCard {
                Text(
                    text = "No analyzed links yet",
                    color = c.textPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    text = "Every URL you analyze or check appears here for quick re-analysis or availability verification.",
                    color = c.textSecondary,
                    fontSize = 12.sp,
                )
            }
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                verticalArrangement = Arrangement.spacedBy(8.dp),
                contentPadding = PaddingValues(bottom = 24.dp),
            ) {
                items(links, key = { it.id }) { item ->
                    LinkRowCard(
                        item = item,
                        isChecking = checkingId == item.id,
                        onReanalyze = {
                            val pid = PlatformId.fromId(item.platform) ?: PlatformId.YOUTUBE
                            onReanalyzeLink(pid, item.url)
                        },
                        onCheck = {
                            checkingId = item.id
                            scope.launch {
                                val res = withContext(Dispatchers.IO) { checker.checkOne(item.url) }
                                val statusLabel = when (res.status) {
                                    "available" -> "Available"
                                    "unavailable" -> "Unavailable"
                                    "invalid" -> "Invalid URL"
                                    else -> "Temp Error"
                                }
                                withContext(Dispatchers.IO) { dao.updateAvailability(item.id, statusLabel) }
                                checkingId = null
                                banner = "$statusLabel: ${res.detail}" to when (res.status) {
                                    "available" -> "success"
                                    "network_error" -> "warning"
                                    else -> "error"
                                }
                            }
                        },
                        onDelete = {
                            scope.launch(Dispatchers.IO) { dao.deleteById(item.id) }
                        },
                    )
                }
            }
        }
    }
}

@Composable
private fun LinkRowCard(
    item: LinkHistoryEntity,
    isChecking: Boolean,
    onReanalyze: () -> Unit,
    onCheck: () -> Unit,
    onDelete: () -> Unit,
) {
    val c = LocalFetchColors.current
    val platform = PlatformId.fromId(item.platform) ?: PlatformId.YOUTUBE

    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(10.dp),
        color = c.bgCard,
        border = BorderStroke(1.dp, c.border),
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                PlatformIcon(platform = platform, size = 24.dp)
                Spacer(Modifier.width(8.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = item.title.ifBlank { item.url },
                        color = c.textPrimary,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Text(
                        text = item.url,
                        color = c.textMuted,
                        fontSize = 11.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                FetchBadge(
                    text = if (isChecking) "Checking..." else item.availabilityStatus,
                    accent = item.availabilityStatus == "Available",
                )
            }

            Spacer(Modifier.height(6.dp))
            Text(
                text = "${item.creator.ifBlank { platform.displayName }} · ${item.analyzedAt} · Status: ${item.downloadStatus}",
                color = c.textSecondary,
                fontSize = 11.sp,
            )

            Spacer(Modifier.height(8.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                FetchSecondaryButton(
                    text = "Re-analyze",
                    onClick = onReanalyze,
                    modifier = Modifier.weight(1f),
                )
                FetchSecondaryButton(
                    text = if (isChecking) "..." else "Check Link",
                    enabled = !isChecking,
                    onClick = onCheck,
                    modifier = Modifier.weight(1f),
                )
                IconButton(onClick = onDelete, modifier = Modifier.size(36.dp)) {
                    Icon(
                        imageVector = Icons.Outlined.DeleteOutline,
                        contentDescription = "Remove link",
                        tint = c.error,
                        modifier = Modifier.size(18.dp),
                    )
                }
            }
        }
    }
}
