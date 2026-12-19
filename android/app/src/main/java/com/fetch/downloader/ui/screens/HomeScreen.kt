@file:OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
package com.fetch.downloader.ui.screens

import android.content.ClipDescription
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.draganddrop.dragAndDropTarget
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Clear
import androidx.compose.material.icons.outlined.ContentPaste
import androidx.compose.material.icons.outlined.DownloadForOffline
import androidx.compose.material.icons.outlined.FormatListBulleted
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draganddrop.DragAndDropEvent
import androidx.compose.ui.draganddrop.DragAndDropTarget
import androidx.compose.ui.draganddrop.toAndroidDragEvent
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.fetch.downloader.core.data.QueueEntity
import com.fetch.downloader.core.model.PlatformId
import com.fetch.downloader.core.platform.PlatformDetector
import com.fetch.downloader.ui.components.FetchBadge
import com.fetch.downloader.ui.components.FetchCard
import com.fetch.downloader.ui.components.FetchLogoIcon
import com.fetch.downloader.ui.components.FetchPrimaryButton
import com.fetch.downloader.ui.components.PlatformIcon
import com.fetch.downloader.ui.theme.LocalFetchColors

@Composable
fun HomeScreen(
    queueItems: List<QueueEntity>,
    unreadNotificationCount: Int,
    onSelectPlatform: (PlatformId) -> Unit,
    onOpenBatch: (String?) -> Unit,
    onOpenQueue: () -> Unit,
    onOpenSettings: () -> Unit,
    onOpenNotifications: () -> Unit,
    onDroppedSingleUrl: (PlatformId, String) -> Unit,
) {
    val c = LocalFetchColors.current
    val clipboard = LocalClipboardManager.current
    val screenWidthDp = LocalConfiguration.current.screenWidthDp
    val columns = if (screenWidthDp >= 720) 3 else 2
    var isDragHovering by remember { mutableStateOf(false) }
    var quickUrl by remember { mutableStateOf("") }

    val activeCount = queueItems.count { it.status == "downloading" }
    val queuedCount = queueItems.count { it.status == "queued" }

    val dndTarget = remember {
        object : DragAndDropTarget {
            override fun onEntered(event: DragAndDropEvent) {
                isDragHovering = true
            }

            override fun onExited(event: DragAndDropEvent) {
                isDragHovering = false
            }

            override fun onEnded(event: DragAndDropEvent) {
                isDragHovering = false
            }

            override fun onDrop(event: DragAndDropEvent): Boolean {
                isDragHovering = false
                val clip = event.toAndroidDragEvent().clipData ?: return false
                val sb = StringBuilder()
                for (i in 0 until clip.itemCount) {
                    val t = clip.getItemAt(i).text?.toString()
                    if (!t.isNullOrBlank()) sb.appendLine(t)
                }
                val urls = PlatformDetector.extractUrlsFromText(sb.toString())
                if (urls.isEmpty()) return false
                if (urls.size > 1) {
                    onOpenBatch(urls.joinToString("\n"))
                } else {
                    val first = urls.first()
                    val platform = PlatformDetector.detectPlatformForUrl(first)
                    if (platform != null) {
                        onDroppedSingleUrl(platform, first)
                    } else {
                        onOpenBatch(first)
                    }
                }
                return true
            }
        }
    }

    LazyVerticalGrid(
        columns = GridCells.Fixed(columns),
        modifier = Modifier
            .fillMaxSize()
            .background(c.bgApp)
            .dragAndDropTarget(
                shouldStartDragAndDrop = { ev ->
                    ev.toAndroidDragEvent().clipDescription?.hasMimeType(ClipDescription.MIMETYPE_TEXT_PLAIN) == true ||
                        ev.toAndroidDragEvent().clipDescription?.hasMimeType("text/uri-list") == true
                },
                target = dndTarget,
            )
            .then(
                if (isDragHovering) {
                    Modifier.border(2.dp, c.accent, RoundedCornerShape(12.dp))
                } else Modifier
            ),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item(span = { GridItemSpan(columns) }) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                FetchLogoIcon(size = 30.dp)
                Spacer(Modifier.width(10.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "FETCH",
                        color = c.textPrimary,
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                    )
                    Text(
                        text = "Multi-platform media utility",
                        color = c.textMuted,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                IconButton(onClick = onOpenNotifications) {
                    Box {
                        Icon(
                            imageVector = Icons.Outlined.Notifications,
                            contentDescription = "Notifications",
                            tint = c.textSecondary,
                        )
                        if (unreadNotificationCount > 0) {
                            Box(
                                modifier = Modifier
                                    .align(Alignment.TopEnd)
                                    .size(8.dp)
                                    .clip(RoundedCornerShape(4.dp))
                                    .background(c.accent)
                            )
                        }
                    }
                }
                IconButton(onClick = onOpenSettings) {
                    Icon(
                        imageVector = Icons.Outlined.Settings,
                        contentDescription = "Settings",
                        tint = c.textSecondary,
                    )
                }
            }
        }

        item(span = { GridItemSpan(columns) }) {
            Column(modifier = Modifier.padding(top = 8.dp, bottom = 4.dp)) {
                Text(
                    text = "What would you like to download?",
                    color = c.textPrimary,
                    style = MaterialTheme.typography.headlineSmall,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    text = if (isDragHovering) {
                        "Release URL(s) to analyze automatically"
                    } else {
                        "Choose a platform or drop links here to begin."
                    },
                    color = if (isDragHovering) c.accent else c.textSecondary,
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
        }

        item(span = { GridItemSpan(columns) }) {
            val detectedUrls = remember(quickUrl) { PlatformDetector.extractUrlsFromText(quickUrl) }
            val detectedPlatform = remember(detectedUrls) {
                if (detectedUrls.size == 1) PlatformDetector.detectPlatformForUrl(detectedUrls.first()) else null
            }

            fun launchQuickDetected() {
                if (detectedUrls.isEmpty()) return
                if (detectedUrls.size > 1) {
                    onOpenBatch(detectedUrls.joinToString("\n"))
                } else {
                    val first = detectedUrls.first()
                    val plat = PlatformDetector.detectPlatformForUrl(first)
                    if (plat != null) {
                        onDroppedSingleUrl(plat, first)
                    } else {
                        onOpenBatch(first)
                    }
                }
                quickUrl = ""
            }

            FetchCard(contentPadding = PaddingValues(12.dp)) {
                OutlinedTextField(
                    value = quickUrl,
                    onValueChange = { quickUrl = it },
                    modifier = Modifier.fillMaxWidth(),
                    singleLine = true,
                    placeholder = { Text("Paste any supported URL to auto-detect...", fontSize = 13.sp) },
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Go),
                    keyboardActions = KeyboardActions(onGo = { launchQuickDetected() }),
                    trailingIcon = {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            if (quickUrl.isNotEmpty()) {
                                IconButton(onClick = { quickUrl = "" }) {
                                    Icon(Icons.Outlined.Clear, contentDescription = "Clear", tint = c.textMuted)
                                }
                            }
                            IconButton(
                                onClick = {
                                    val clip = clipboard.getText()?.text?.trim().orEmpty()
                                    if (clip.isNotBlank()) quickUrl = clip
                                }
                            ) {
                                Icon(Icons.Outlined.ContentPaste, contentDescription = "Paste", tint = c.accent)
                            }
                        }
                    },
                )
                if (detectedUrls.isNotEmpty()) {
                    Spacer(Modifier.height(8.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        if (detectedPlatform != null) {
                            PlatformIcon(platform = detectedPlatform, size = 18.dp)
                            FetchBadge(text = "${detectedPlatform.displayName} detected", accent = true)
                        } else if (detectedUrls.size > 1) {
                            FetchBadge(text = "${detectedUrls.size} URLs detected (Batch)", accent = true)
                        } else {
                            FetchBadge(text = "URL detected", accent = false)
                        }
                        Spacer(Modifier.weight(1f))
                        FetchPrimaryButton(
                            text = when {
                                detectedPlatform != null -> "Analyze ${detectedPlatform.displayName}"
                                detectedUrls.size > 1 -> "Analyze ${detectedUrls.size}"
                                else -> "Analyze"
                            },
                            onClick = { launchQuickDetected() },
                        )
                    }
                }
            }
        }

        items(PlatformId.entries) { platform ->
            PlatformGridCard(
                platform = platform,
                onClick = { onSelectPlatform(platform) },
            )
        }

        if (activeCount > 0 || queuedCount > 0) {
            item(span = { GridItemSpan(columns) }) {
                FetchCard(
                    modifier = Modifier
                        .padding(top = 6.dp)
                        .clickable { onOpenQueue() },
                    contentPadding = PaddingValues(12.dp),
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(
                            imageVector = Icons.Outlined.DownloadForOffline,
                            contentDescription = null,
                            tint = c.accent,
                            modifier = Modifier.size(20.dp),
                        )
                        Spacer(Modifier.width(10.dp))
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = "Active Queue",
                                color = c.textPrimary,
                                fontSize = 13.sp,
                                fontWeight = FontWeight.SemiBold,
                            )
                            Text(
                                text = "$activeCount downloading · $queuedCount queued",
                                color = c.textSecondary,
                                fontSize = 12.sp,
                            )
                        }
                        FetchBadge(text = "Open Queue", accent = true)
                    }
                }
            }
        }

        item(span = { GridItemSpan(columns) }) {
            Surface(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(top = 2.dp)
                    .clickable { onOpenBatch(null) },
                shape = RoundedCornerShape(10.dp),
                color = c.bgSurface,
                border = BorderStroke(1.dp, c.border),
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(
                        imageVector = Icons.Outlined.FormatListBulleted,
                        contentDescription = null,
                        tint = c.textSecondary,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(Modifier.width(10.dp))
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = "Batch URL Import",
                            color = c.textPrimary,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Text(
                            text = "Paste multiple links from any supported platform",
                            color = c.textMuted,
                            fontSize = 12.sp,
                        )
                    }
                    FetchBadge(text = "Batch")
                }
            }
        }
    }
}

@Composable
private fun PlatformGridCard(
    platform: PlatformId,
    onClick: () -> Unit,
) {
    val c = LocalFetchColors.current
    Surface(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
        shape = RoundedCornerShape(10.dp),
        color = c.bgCard,
        border = BorderStroke(1.dp, c.border),
        tonalElevation = 0.dp,
        shadowElevation = 0.dp,
    ) {
        Column(modifier = Modifier.padding(14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                PlatformIcon(platform = platform, size = 32.dp)
                Spacer(Modifier.width(10.dp))
                Text(
                    text = platform.displayName,
                    color = c.textPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.height(10.dp))
            Text(
                text = platform.subtitle,
                color = c.textMuted,
                fontSize = 12.sp,
                lineHeight = 16.sp,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}
