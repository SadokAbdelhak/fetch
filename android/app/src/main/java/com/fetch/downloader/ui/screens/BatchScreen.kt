package com.fetch.downloader.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Checkbox
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import com.fetch.downloader.FetchApplication
import com.fetch.downloader.core.media.MediaEngine
import com.fetch.downloader.core.model.DownloadSpec
import com.fetch.downloader.core.model.MediaAnalysis
import com.fetch.downloader.core.model.MediaType
import com.fetch.downloader.core.model.PlatformId
import com.fetch.downloader.core.platform.PlatformDetector
import com.fetch.downloader.core.queue.DownloadQueueManager
import com.fetch.downloader.ui.components.FetchBadge
import com.fetch.downloader.ui.components.FetchCard
import com.fetch.downloader.ui.components.FetchPrimaryButton
import com.fetch.downloader.ui.components.FetchSecondaryButton
import com.fetch.downloader.ui.components.NotificationBanner
import com.fetch.downloader.ui.components.PlatformIcon
import com.fetch.downloader.ui.components.SegmentedToggle
import com.fetch.downloader.ui.theme.LocalFetchColors
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private data class BatchEntryState(
    val rawUrl: String,
    val platform: PlatformId?,
    val status: String, // "ready", "duplicate", "invalid", "error"
    val error: String? = null,
    val analysis: MediaAnalysis? = null,
    val selected: Boolean = true,
)

@Composable
fun BatchScreen(
    initialUrlsText: String?,
    onOpenQueue: () -> Unit,
) {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val clipboard = LocalClipboardManager.current
    val scope = rememberCoroutineScope()
    val engine = remember(context) { MediaEngine(context) }

    var urlsText by remember(initialUrlsText) { mutableStateOf(initialUrlsText.orEmpty()) }
    var isAnalyzing by remember { mutableStateOf(false) }
    var analyzeProgress by remember { mutableStateOf(0f) }
    val results = remember { mutableStateListOf<BatchEntryState>() }
    var presetIdx by remember { mutableIntStateOf(0) } // 0: Best MP4, 1: 1080p MP4, 2: 720p MP4, 3: M4A, 4: MP3
    var banner by remember { mutableStateOf<Pair<String, String>?>(null) }

    fun analyzeBatch() {
        val lines = urlsText.lineSequence()
            .map { it.trim() }
            .filter { it.isNotBlank() }
            .toList()
        if (lines.isEmpty()) {
            banner = "Paste one or more URLs separated by new lines." to "warning"
            return
        }

        isAnalyzing = true
        analyzeProgress = 0f
        results.clear()
        banner = null

        scope.launch {
            FetchApplication.awaitEngineReady()
            val seen = mutableSetOf<String>()
            lines.forEachIndexed { idx, line ->
                val detected = PlatformDetector.detectPlatformForUrl(line)
                if (!seen.add(line)) {
                    results.add(
                        BatchEntryState(
                            rawUrl = line,
                            platform = detected,
                            status = "duplicate",
                            error = "Duplicate URL",
                            selected = false,
                        )
                    )
                } else {
                    val item = withContext(Dispatchers.IO) {
                        try {
                            val res = engine.analyzeAuto(line, forceRefresh = false)
                            BatchEntryState(
                                rawUrl = line,
                                platform = res.platform,
                                status = "ready",
                                analysis = res,
                                selected = true,
                            )
                        } catch (e: Exception) {
                            BatchEntryState(
                                rawUrl = line,
                                platform = detected,
                                status = if (detected == null) "invalid" else "error",
                                error = e.message ?: "Failed to analyze URL",
                                selected = false,
                            )
                        }
                    }
                    results.add(item)
                }
                analyzeProgress = (idx + 1).toFloat() / lines.size.toFloat()
            }
            isAnalyzing = false
            val ready = results.count { it.status == "ready" }
            val invalid = results.count { it.status == "invalid" || it.status == "error" }
            val dupes = results.count { it.status == "duplicate" }
            banner = "Analyzed ${lines.size} URLs: $ready ready, $invalid failed/invalid, $dupes duplicates." to "info"
        }
    }

    LaunchedEffect(initialUrlsText) {
        if (!initialUrlsText.isNullOrBlank()) {
            urlsText = initialUrlsText
            analyzeBatch()
        }
    }

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(c.bgApp),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            Text(
                text = "Batch Downloads",
                color = c.textPrimary,
                style = MaterialTheme.typography.titleLarge,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                text = "Paste multiple links from YouTube, TikTok, Instagram, X, Facebook, or Reddit",
                color = c.textMuted,
                style = MaterialTheme.typography.bodySmall,
            )
        }

        item {
            FetchCard {
                OutlinedTextField(
                    value = urlsText,
                    onValueChange = { urlsText = it },
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(130.dp),
                    label = { Text("URLs (one per line)") },
                    placeholder = { Text("https://youtube.com/...\nhttps://tiktok.com/...") },
                )
                Spacer(Modifier.height(10.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    FetchSecondaryButton(
                        text = "Paste",
                        onClick = {
                            val clip = clipboard.getText()?.text
                            if (!clip.isNullOrBlank()) {
                                urlsText = if (urlsText.isBlank()) clip else "$urlsText\n$clip"
                            }
                        },
                        modifier = Modifier.weight(0.9f),
                    )
                    FetchPrimaryButton(
                        text = if (isAnalyzing) "Analyzing..." else "Analyze All",
                        enabled = !isAnalyzing,
                        onClick = { analyzeBatch() },
                        modifier = Modifier.weight(1.3f),
                    )
                }
                if (isAnalyzing) {
                    Spacer(Modifier.height(10.dp))
                    LinearProgressIndicator(
                        progress = { analyzeProgress },
                        modifier = Modifier.fillMaxWidth().height(5.dp).clip(RoundedCornerShape(3.dp)),
                        color = c.accent,
                        trackColor = c.bgElevated,
                    )
                }
            }
        }

        banner?.let { (msg, lvl) ->
            item {
                NotificationBanner(message = msg, level = lvl, onDismiss = { banner = null })
            }
        }

        if (results.isNotEmpty()) {
            val selectedReady = results.filter { it.selected && it.analysis != null }

            item {
                FetchCard {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "Selected (${selectedReady.size}/${results.size})",
                            color = c.textPrimary,
                            fontSize = 14.sp,
                            fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.weight(1f),
                        )
                        val allReadySelected = results.filter { it.analysis != null }.all { it.selected }
                        FetchSecondaryButton(
                            text = if (allReadySelected) "Deselect All" else "Select All",
                            onClick = {
                                val target = !allReadySelected
                                for (i in results.indices) {
                                    if (results[i].analysis != null) {
                                        results[i] = results[i].copy(selected = target)
                                    }
                                }
                            },
                        )
                    }
                    Spacer(Modifier.height(8.dp))
                    Text("Apply Bulk Format", color = c.textSecondary, fontSize = 12.sp)
                    Spacer(Modifier.height(4.dp))
                    SegmentedToggle(
                        options = listOf("Best MP4", "1080p", "720p", "M4A", "MP3"),
                        selectedIndex = presetIdx,
                        onSelect = { presetIdx = it },
                    )
                    Spacer(Modifier.height(10.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        FetchPrimaryButton(
                            text = "Add ${selectedReady.size} to Queue",
                            enabled = selectedReady.isNotEmpty(),
                            onClick = {
                                val specs = selectedReady.mapNotNull { entry ->
                                    val m = entry.analysis ?: return@mapNotNull null
                                    buildBatchSpec(m, presetIdx)
                                }
                                scope.launch {
                                    DownloadQueueManager.enqueueBatch(specs)
                                    banner = "Queued ${specs.size} batch downloads." to "success"
                                }
                            },
                            modifier = Modifier.weight(1.3f),
                        )
                        FetchSecondaryButton(
                            text = "Open Queue",
                            onClick = onOpenQueue,
                            modifier = Modifier.weight(1f),
                        )
                    }
                }
            }

            itemsIndexed(results) { idx, item ->
                Surface(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable(enabled = item.analysis != null) {
                            results[idx] = item.copy(selected = !item.selected)
                        },
                    shape = RoundedCornerShape(10.dp),
                    color = c.bgCard,
                    border = BorderStroke(1.dp, c.border),
                ) {
                    Row(
                        modifier = Modifier.padding(10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Checkbox(
                            checked = item.selected && item.analysis != null,
                            enabled = item.analysis != null,
                            onCheckedChange = { checked ->
                                results[idx] = item.copy(selected = checked)
                            },
                        )
                        item.analysis?.thumbnailUrl?.let { thumb ->
                            AsyncImage(
                                model = thumb,
                                contentDescription = null,
                                contentScale = ContentScale.Crop,
                                modifier = Modifier
                                    .size(width = 58.dp, height = 40.dp)
                                    .clip(RoundedCornerShape(6.dp)),
                            )
                            Spacer(Modifier.width(8.dp))
                        }
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = item.analysis?.title ?: item.rawUrl,
                                color = c.textPrimary,
                                fontSize = 12.sp,
                                fontWeight = FontWeight.SemiBold,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                            ) {
                                item.platform?.let { p ->
                                    PlatformIcon(platform = p, size = 14.dp)
                                    Text(p.displayName, color = c.textSecondary, fontSize = 11.sp)
                                }
                                if (item.error != null) {
                                    Text(
                                        text = item.error,
                                        color = if (item.status == "duplicate") c.warning else c.error,
                                        fontSize = 11.sp,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                } else {
                                    item.analysis?.let { m ->
                                        FetchBadge(text = m.mediaType.name)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

private fun buildBatchSpec(analysis: MediaAnalysis, presetIdx: Int): DownloadSpec {
    if (analysis.mediaType == MediaType.IMAGE && analysis.imageOptions.isNotEmpty()) {
        return DownloadSpec(analysis = analysis, mode = "image", imageOption = analysis.imageOptions.first())
    }
    if (analysis.mediaType == MediaType.CAROUSEL && analysis.carouselItems.isNotEmpty()) {
        return DownloadSpec(analysis = analysis, mode = "carousel", carouselItems = analysis.carouselItems)
    }
    return when (presetIdx) {
        3, 4 -> {
            val targetExt = if (presetIdx == 4) "mp3" else "m4a"
            val audio = analysis.audioOptions.firstOrNull { it.targetContainer == targetExt }
                ?: analysis.audioOptions.firstOrNull()
            if (audio != null) {
                DownloadSpec(analysis = analysis, mode = "audio", audioOption = audio)
            } else {
                DownloadSpec(analysis = analysis, mode = "video", videoOption = analysis.videoOptions.firstOrNull())
            }
        }
        1 -> {
            val v = analysis.videoOptions.firstOrNull { it.height <= 1080 && it.container == "mp4" }
                ?: analysis.videoOptions.firstOrNull { it.height <= 1080 }
                ?: analysis.videoOptions.firstOrNull()
            DownloadSpec(analysis = analysis, mode = "video", videoOption = v)
        }
        2 -> {
            val v = analysis.videoOptions.firstOrNull { it.height <= 720 && it.container == "mp4" }
                ?: analysis.videoOptions.firstOrNull { it.height <= 720 }
                ?: analysis.videoOptions.firstOrNull()
            DownloadSpec(analysis = analysis, mode = "video", videoOption = v)
        }
        else -> {
            val v = analysis.videoOptions.firstOrNull { it.container == "mp4" }
                ?: analysis.videoOptions.firstOrNull()
            DownloadSpec(analysis = analysis, mode = "video", videoOption = v)
        }
    }
}
