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
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.FolderOpen
import androidx.compose.material.icons.outlined.OpenInNew
import androidx.compose.material.icons.outlined.Share
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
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
import com.fetch.downloader.core.data.FetchDatabase
import com.fetch.downloader.core.data.HistoryEntity
import com.fetch.downloader.core.model.PlatformId
import com.fetch.downloader.core.model.formatBytes
import com.fetch.downloader.ui.components.AndroidFileOpener
import com.fetch.downloader.ui.components.FetchBadge
import com.fetch.downloader.ui.components.FetchCard
import com.fetch.downloader.ui.components.FetchSecondaryButton
import com.fetch.downloader.ui.components.NotificationBanner
import com.fetch.downloader.ui.components.PlatformIcon
import com.fetch.downloader.ui.theme.LocalFetchColors
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

@Composable
fun HistoryScreen(
    items: List<HistoryEntity>,
) {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val dao = remember(context) { FetchDatabase.getInstance(context).historyDao() }
    var banner by remember { mutableStateOf<Pair<String, String>?>(null) }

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
                    text = "Download History",
                    color = c.textPrimary,
                    style = MaterialTheme.typography.titleLarge,
                    fontWeight = FontWeight.SemiBold,
                )
                Text(
                    text = "${items.size} recorded downloads · Removing entries keeps files intact",
                    color = c.textMuted,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            if (items.isNotEmpty()) {
                FetchSecondaryButton(
                    text = "Clear",
                    isDanger = true,
                    onClick = {
                        scope.launch(Dispatchers.IO) { dao.clearAll() }
                    },
                )
            }
        }

        banner?.let { (msg, level) ->
            Spacer(Modifier.height(8.dp))
            NotificationBanner(message = msg, level = level, onDismiss = { banner = null })
        }

        Spacer(Modifier.height(10.dp))

        if (items.isEmpty()) {
            FetchCard {
                Text(
                    text = "No completed downloads yet",
                    color = c.textPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    text = "Completed videos, audio tracks, and images will appear here.",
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
                items(items, key = { it.id }) { entry ->
                    HistoryRowCard(
                        entry = entry,
                        onOpenFile = {
                            val ok = AndroidFileOpener.openMediaUri(context, entry.fileUri, entry.fileName)
                            if (!ok) {
                                banner = "Could not open file directly (it may have been moved)." to "warning"
                            }
                        },
                        onOpenFolder = {
                            AndroidFileOpener.openDownloadsApp(context)
                        },
                        onShare = {
                            AndroidFileOpener.shareMediaUri(context, entry.fileUri, entry.title)
                        },
                        onRemove = {
                            scope.launch(Dispatchers.IO) { dao.deleteById(entry.id) }
                        },
                    )
                }
            }
        }
    }
}

@Composable
private fun HistoryRowCard(
    entry: HistoryEntity,
    onOpenFile: () -> Unit,
    onOpenFolder: () -> Unit,
    onShare: () -> Unit,
    onRemove: () -> Unit,
) {
    val c = LocalFetchColors.current
    val platform = PlatformId.fromId(entry.platform) ?: PlatformId.YOUTUBE

    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(10.dp),
        color = c.bgCard,
        border = BorderStroke(1.dp, c.border),
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (!entry.thumbnailUrl.isNullOrBlank()) {
                    AsyncImage(
                        model = entry.thumbnailUrl,
                        contentDescription = null,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier
                            .size(width = 76.dp, height = 52.dp)
                            .clip(RoundedCornerShape(6.dp))
                            .background(c.bgSurface),
                    )
                    Spacer(Modifier.width(10.dp))
                }
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = entry.fileName.ifBlank { entry.title },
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
                        PlatformIcon(platform = platform, size = 16.dp)
                        FetchBadge(text = platform.displayName)
                        if (entry.formatLabel.isNotBlank()) {
                            FetchBadge(text = entry.formatLabel, accent = true)
                        }
                    }
                }
            }

            Spacer(Modifier.height(6.dp))
            Text(
                text = "${entry.downloadedAt} · ${formatBytes(entry.fileSizeBytes)} · ${entry.displayPath.ifBlank { "Downloads/FETCH" }}",
                color = c.textMuted,
                fontSize = 11.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )

            Spacer(Modifier.height(6.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                FetchSecondaryButton(
                    text = "Open File",
                    onClick = onOpenFile,
                    modifier = Modifier.weight(1f),
                )
                FetchSecondaryButton(
                    text = "Folder",
                    onClick = onOpenFolder,
                    modifier = Modifier.weight(1f),
                )
                IconButton(onClick = onShare, modifier = Modifier.size(36.dp)) {
                    Icon(
                        imageVector = Icons.Outlined.Share,
                        contentDescription = "Share",
                        tint = c.textSecondary,
                        modifier = Modifier.size(18.dp),
                    )
                }
                IconButton(onClick = onRemove, modifier = Modifier.size(36.dp)) {
                    Icon(
                        imageVector = Icons.Outlined.DeleteOutline,
                        contentDescription = "Remove entry",
                        tint = c.error,
                        modifier = Modifier.size(18.dp),
                    )
                }
            }
        }
    }
}
