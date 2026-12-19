package com.fetch.downloader.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.ArrowDownward
import androidx.compose.material.icons.outlined.ArrowUpward
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import com.fetch.downloader.core.data.QueueEntity
import com.fetch.downloader.core.data.SettingsRepository
import com.fetch.downloader.core.model.AppSettings
import com.fetch.downloader.core.model.PlatformId
import com.fetch.downloader.core.model.formatBytes
import com.fetch.downloader.core.model.formatEta
import com.fetch.downloader.core.model.formatSpeed
import com.fetch.downloader.core.queue.DownloadQueueManager
import com.fetch.downloader.ui.components.AndroidFileOpener
import com.fetch.downloader.ui.components.FetchBadge
import com.fetch.downloader.ui.components.FetchCard
import com.fetch.downloader.ui.components.FetchPrimaryButton
import com.fetch.downloader.ui.components.FetchSecondaryButton
import com.fetch.downloader.ui.components.PlatformIcon
import com.fetch.downloader.ui.components.SegmentedToggle
import com.fetch.downloader.ui.theme.LocalFetchColors
import kotlinx.coroutines.launch

@Composable
fun QueueScreen(
    items: List<QueueEntity>,
    aggregateSpeedBps: Double,
    settings: AppSettings,
    onOpenBatch: () -> Unit,
) {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val settingsRepo = remember(context) { SettingsRepository(context) }

    var limitText by remember(settings.bandwidthLimitValue) {
        mutableStateOf(settings.bandwidthLimitValue.toString())
    }
    val hasFailed = items.any { it.status == "failed" }
    val hasFinished = items.any { it.status in setOf("completed", "failed", "cancelled") }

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
                    text = "Download Queue",
                    color = c.textPrimary,
                    style = MaterialTheme.typography.titleLarge,
                    fontWeight = FontWeight.SemiBold,
                )
                Text(
                    text = "Live speed: ${formatSpeed(aggregateSpeedBps)} · Max ${settings.maxConcurrentDownloads} parallel",
                    color = c.textMuted,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            FetchSecondaryButton(text = "Batch", onClick = onOpenBatch)
        }

        Spacer(Modifier.height(10.dp))

        // Compact Network Limit & Concurrency Card
        FetchCard(contentPadding = PaddingValues(12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "Bandwidth Limit",
                        color = c.textPrimary,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        text = "Applies evenly across concurrent downloads",
                        color = c.textMuted,
                        fontSize = 11.sp,
                    )
                }
                Switch(
                    checked = settings.bandwidthLimitEnabled,
                    onCheckedChange = { enabled ->
                        scope.launch {
                            settingsRepo.update { it.copy(bandwidthLimitEnabled = enabled) }
                        }
                    },
                )
            }

            if (settings.bandwidthLimitEnabled) {
                Spacer(Modifier.height(8.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    OutlinedTextField(
                        value = limitText,
                        onValueChange = { raw ->
                            limitText = raw
                            raw.toDoubleOrNull()?.let { v ->
                                if (v > 0) {
                                    scope.launch {
                                        settingsRepo.update { it.copy(bandwidthLimitValue = v) }
                                    }
                                }
                            }
                        },
                        singleLine = true,
                        modifier = Modifier.weight(1f),
                        label = { Text("Speed") },
                    )
                    val units = listOf("KB/s", "MB/s")
                    SegmentedToggle(
                        options = units,
                        selectedIndex = if (settings.bandwidthLimitUnit == "KB/s") 0 else 1,
                        onSelect = { idx ->
                            scope.launch {
                                settingsRepo.update { it.copy(bandwidthLimitUnit = units[idx]) }
                            }
                        },
                    )
                }
            }

            Spacer(Modifier.height(8.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text("Simultaneous downloads", color = c.textSecondary, fontSize = 12.sp)
                SegmentedToggle(
                    options = listOf("1", "2", "3", "4"),
                    selectedIndex = (settings.maxConcurrentDownloads - 1).coerceIn(0, 3),
                    onSelect = { idx ->
                        scope.launch {
                            settingsRepo.update { it.copy(maxConcurrentDownloads = idx + 1) }
                            DownloadQueueManager.dispatchQueue()
                        }
                    },
                )
            }
        }

        if (hasFailed || hasFinished) {
            Spacer(Modifier.height(8.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                if (hasFailed) {
                    FetchPrimaryButton(
                        text = "Retry Failed",
                        onClick = { DownloadQueueManager.retryAllFailed() },
                        modifier = Modifier.weight(1f),
                    )
                }
                if (hasFinished) {
                    FetchSecondaryButton(
                        text = "Clear Finished",
                        onClick = { DownloadQueueManager.clearFinished() },
                        modifier = Modifier.weight(1f),
                    )
                }
            }
        }

        Spacer(Modifier.height(10.dp))

        if (items.isEmpty()) {
            FetchCard {
                Text(
                    text = "Queue is empty",
                    color = c.textPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    text = "Add single videos, carousels, playlist items, or batch URLs to download in the background.",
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
                items(items, key = { it.id }) { item ->
                    QueueItemCard(item = item)
                }
            }
        }
    }
}

@Composable
private fun QueueItemCard(item: QueueEntity) {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val platform = PlatformId.fromId(item.platform) ?: PlatformId.YOUTUBE

    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(10.dp),
        color = c.bgCard,
        border = BorderStroke(1.dp, c.border),
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (!item.thumbnailUrl.isNullOrBlank()) {
                    AsyncImage(
                        model = item.thumbnailUrl,
                        contentDescription = null,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier
                            .size(width = 68.dp, height = 46.dp)
                            .clip(RoundedCornerShape(6.dp))
                            .background(c.bgSurface),
                    )
                    Spacer(Modifier.width(10.dp))
                }
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = item.title,
                        color = c.textPrimary,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Spacer(Modifier.height(4.dp))
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        PlatformIcon(platform = platform, size = 15.dp)
                        FetchBadge(
                            text = item.status.replaceFirstChar { it.uppercase() },
                            accent = item.status == "downloading" || item.status == "completed",
                        )
                        if (item.formatLabel.isNotBlank()) {
                            FetchBadge(text = item.formatLabel)
                        }
                    }
                }
            }

            if (item.status == "downloading" || item.status == "paused") {
                Spacer(Modifier.height(8.dp))
                LinearProgressIndicator(
                    progress = { (item.percent / 100f).coerceIn(0f, 1f) },
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(6.dp)
                        .clip(RoundedCornerShape(3.dp)),
                    color = if (item.status == "paused") c.warning else c.accent,
                    trackColor = c.bgElevated,
                )
                Spacer(Modifier.height(4.dp))
                val metrics = buildString {
                    append("${item.percent.toInt()}%")
                    if (item.downloadedBytes != null && item.totalBytes != null) {
                        append(" · ${formatBytes(item.downloadedBytes)} / ${formatBytes(item.totalBytes)}")
                    }
                    if (item.status == "downloading") {
                        item.speedBps?.let { append(" · ${formatSpeed(it)}") }
                        item.etaSeconds?.let { append(" · ETA ${formatEta(it)}") }
                    }
                }
                Text(metrics, color = c.textSecondary, fontSize = 11.sp)
            } else {
                Spacer(Modifier.height(4.dp))
                Text(
                    text = item.errorMessage?.takeIf { item.status == "failed" } ?: item.statusText,
                    color = if (item.status == "failed") c.error else c.textMuted,
                    fontSize = 11.sp,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }

            Spacer(Modifier.height(8.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                when (item.status) {
                    "downloading" -> {
                        FetchSecondaryButton(
                            text = "Pause",
                            onClick = { DownloadQueueManager.pause(item.id) },
                            modifier = Modifier.weight(1f),
                        )
                        FetchSecondaryButton(
                            text = "Cancel",
                            isDanger = true,
                            onClick = { DownloadQueueManager.cancel(item.id) },
                            modifier = Modifier.weight(1f),
                        )
                    }
                    "paused" -> {
                        FetchPrimaryButton(
                            text = "Resume",
                            onClick = { DownloadQueueManager.resume(item.id) },
                            modifier = Modifier.weight(1f),
                        )
                        FetchSecondaryButton(
                            text = "Cancel",
                            isDanger = true,
                            onClick = { DownloadQueueManager.cancel(item.id) },
                            modifier = Modifier.weight(1f),
                        )
                    }
                    "queued" -> {
                        IconButton(onClick = { DownloadQueueManager.moveUp(item.id) }, modifier = Modifier.size(34.dp)) {
                            Icon(Icons.Outlined.ArrowUpward, contentDescription = "Move up", tint = c.textSecondary)
                        }
                        IconButton(onClick = { DownloadQueueManager.moveDown(item.id) }, modifier = Modifier.size(34.dp)) {
                            Icon(Icons.Outlined.ArrowDownward, contentDescription = "Move down", tint = c.textSecondary)
                        }
                        Spacer(Modifier.weight(1f))
                        FetchSecondaryButton(
                            text = "Cancel",
                            isDanger = true,
                            onClick = { DownloadQueueManager.cancel(item.id) },
                        )
                    }
                    "failed", "cancelled" -> {
                        FetchPrimaryButton(
                            text = "Retry",
                            onClick = { DownloadQueueManager.retry(item.id) },
                            modifier = Modifier.weight(1f),
                        )
                    }
                    "completed" -> {
                        FetchSecondaryButton(
                            text = "Open File",
                            onClick = {
                                item.outputUri?.let { AndroidFileOpener.openMediaUri(context, it, item.title) }
                            },
                            modifier = Modifier.weight(1f),
                        )
                        FetchSecondaryButton(
                            text = "Folder",
                            onClick = { AndroidFileOpener.openDownloadsApp(context) },
                            modifier = Modifier.weight(1f),
                        )
                    }
                }
                IconButton(onClick = { DownloadQueueManager.remove(item.id) }, modifier = Modifier.size(34.dp)) {
                    Icon(
                        imageVector = Icons.Outlined.DeleteOutline,
                        contentDescription = "Remove",
                        tint = c.error,
                        modifier = Modifier.size(18.dp),
                    )
                }
            }
        }
    }
}
