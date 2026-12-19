@file:OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
package com.fetch.downloader.ui.screens

import android.content.ClipDescription
import android.content.Intent
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.draganddrop.dragAndDropTarget
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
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
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.ContentPaste
import androidx.compose.material.icons.outlined.FolderOpen
import androidx.compose.material.icons.outlined.HdrOn
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draganddrop.DragAndDropEvent
import androidx.compose.ui.draganddrop.DragAndDropTarget
import androidx.compose.ui.draganddrop.toAndroidDragEvent
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.documentfile.provider.DocumentFile
import coil.compose.AsyncImage
import com.fetch.downloader.FetchApplication
import com.fetch.downloader.core.data.FetchDatabase
import com.fetch.downloader.core.data.LinkHistoryEntity
import com.fetch.downloader.core.data.QueueEntity
import com.fetch.downloader.core.files.SmartNamer
import com.fetch.downloader.core.media.MediaAnalysisException
import com.fetch.downloader.core.media.MediaEngine
import com.fetch.downloader.core.model.AppSettings
import com.fetch.downloader.core.model.AudioFormatOption
import com.fetch.downloader.core.model.CarouselItem
import com.fetch.downloader.core.model.DownloadSpec
import com.fetch.downloader.core.model.ImageOption
import com.fetch.downloader.core.model.MediaAnalysis
import com.fetch.downloader.core.model.MediaType
import com.fetch.downloader.core.model.PlatformId
import com.fetch.downloader.core.model.PlaylistVideoItem
import com.fetch.downloader.core.model.VideoFormatOption
import com.fetch.downloader.core.model.formatBytes
import com.fetch.downloader.core.model.formatDuration
import com.fetch.downloader.core.model.formatEta
import com.fetch.downloader.core.model.formatSpeed
import com.fetch.downloader.core.platform.PlatformDetector
import com.fetch.downloader.core.queue.DownloadQueueManager
import com.fetch.downloader.ui.components.AndroidFileOpener
import com.fetch.downloader.ui.components.ExpandableDescription
import com.fetch.downloader.ui.components.FetchBadge
import com.fetch.downloader.ui.components.FetchCard
import com.fetch.downloader.ui.components.FetchPrimaryButton
import com.fetch.downloader.ui.components.FetchSecondaryButton
import com.fetch.downloader.ui.components.FetchSurface
import com.fetch.downloader.ui.components.NotificationBanner
import com.fetch.downloader.ui.components.PlatformIcon
import com.fetch.downloader.ui.components.SegmentedToggle
import com.fetch.downloader.ui.theme.LocalFetchColors
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PlatformScreen(
    platform: PlatformId,
    initialUrl: String?,
    settings: AppSettings,
    queueItems: List<QueueEntity>,
    onBack: () -> Unit,
    onOpenQueue: () -> Unit,
    onSendToSync: (String) -> Unit = {},
) {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val clipboard = LocalClipboardManager.current
    val scope = rememberCoroutineScope()
    val engine = remember(context) { MediaEngine(context) }
    val linkDao = remember(context) { FetchDatabase.getInstance(context).linkHistoryDao() }

    var urlText by remember(platform, initialUrl) { mutableStateOf(initialUrl.orEmpty()) }
    var isAnalyzing by remember { mutableStateOf(false) }
    var analysis by remember(platform) { mutableStateOf<MediaAnalysis?>(null) }
    var banner by remember { mutableStateOf<Pair<String, String>?>(null) }

    // Selection states
    var selectedVideoIdx by remember(analysis) { mutableIntStateOf(0) }
    var selectedAudioIdx by remember(analysis) { mutableIntStateOf(0) }
    var selectedImageIdx by remember(analysis) { mutableIntStateOf(0) }
    var selectedModeIndex by remember(analysis) { mutableIntStateOf(0) }

    // Carousel & Playlist selections
    var carouselSelections by remember(analysis) {
        mutableStateOf(analysis?.carouselItems ?: emptyList())
    }
    var playlistSelections by remember(analysis) {
        mutableStateOf(analysis?.playlistItems ?: emptyList())
    }
    var playlistPresetIdx by remember { mutableIntStateOf(0) }

    // Per-download overrides
    var customStem by remember(analysis) { mutableStateOf("") }
    var overrideTreeUri by remember { mutableStateOf<String?>(null) }
    var overrideFolderLabel by remember { mutableStateOf<String?>(null) }

    // Inline active download tracking
    var trackedQueueId by remember { mutableStateOf<String?>(null) }
    val trackedItem = queueItems.firstOrNull { it.id == trackedQueueId }

    val folderPicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocumentTree()
    ) { uri: Uri? ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION,
                )
            }
            val label = DocumentFile.fromTreeUri(context, uri)?.name ?: "Custom Folder"
            overrideTreeUri = uri.toString()
            overrideFolderLabel = label
        }
    }

    fun runAnalysis(targetUrl: String) {
        val clean = targetUrl.trim()
        if (clean.isEmpty()) {
            banner = "Paste a ${platform.displayName} link first." to "warning"
            return
        }
        isAnalyzing = true
        banner = null
        scope.launch {
            try {
                FetchApplication.awaitEngineReady()
                val res = withContext(Dispatchers.IO) {
                    engine.analyze(clean, platform, forceRefresh = false)
                }
                analysis = res
                trackedQueueId = null

                // Apply default format & quality preferences
                val prefVideoIdx = res.videoOptions.indexOfFirst { v ->
                    settings.defaultVideoQuality.lowercase() in v.resolutionLabel.lowercase() &&
                        v.container.equals(settings.defaultFileFormat, ignoreCase = true)
                }.takeIf { it >= 0 }
                    ?: res.videoOptions.indexOfFirst { v ->
                        settings.defaultVideoQuality.lowercase() in v.resolutionLabel.lowercase()
                    }.takeIf { it >= 0 }
                    ?: 0
                selectedVideoIdx = prefVideoIdx

                val prefAudioIdx = res.audioOptions.indexOfFirst {
                    it.targetContainer.equals(settings.defaultFileFormat, ignoreCase = true)
                }.takeIf { it >= 0 } ?: 0
                selectedAudioIdx = prefAudioIdx
                selectedImageIdx = 0

                val nowIso = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.US).format(Date())
                withContext(Dispatchers.IO) {
                    val existing = linkDao.findByUrl(res.canonicalUrl)
                    if (existing == null) {
                        linkDao.insertIgnore(
                            LinkHistoryEntity(
                                url = res.canonicalUrl,
                                platform = res.platform.id,
                                title = res.title,
                                creator = res.creator,
                                analyzedAt = nowIso,
                                availabilityStatus = "Available",
                            )
                        )
                    } else {
                        linkDao.updateAnalysisMetadata(
                            url = res.canonicalUrl,
                            platform = res.platform.id,
                            title = res.title,
                            creator = res.creator,
                            analyzedAt = nowIso,
                            availabilityStatus = "Available",
                        )
                    }
                }
            } catch (e: MediaAnalysisException) {
                banner = (e.message ?: "Unable to analyze this URL.") to "error"
            } catch (e: Exception) {
                banner = (e.message ?: "Analysis failed.") to "error"
            } finally {
                isAnalyzing = false
            }
        }
    }

    LaunchedEffect(platform, initialUrl) {
        if (!initialUrl.isNullOrBlank()) {
            urlText = initialUrl
            runAnalysis(initialUrl)
        }
    }

    // Respect autoOpenFolder when inline tracked download finishes
    LaunchedEffect(trackedItem?.status) {
        if (trackedItem?.status == "completed" && settings.autoOpenFolder) {
            AndroidFileOpener.openDownloadsApp(context)
        }
    }

    val dndTarget = remember {
        object : DragAndDropTarget {
            override fun onDrop(event: DragAndDropEvent): Boolean {
                val clip = event.toAndroidDragEvent().clipData ?: return false
                val text = (0 until clip.itemCount).mapNotNull { clip.getItemAt(it).text?.toString() }.joinToString(" ")
                val extracted = PlatformDetector.extractUrlsFromText(text).firstOrNull() ?: return false
                urlText = extracted
                runAnalysis(extracted)
                return true
            }
        }
    }

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(c.bgApp)
            .dragAndDropTarget(
                shouldStartDragAndDrop = { ev ->
                    ev.toAndroidDragEvent().clipDescription?.hasMimeType(ClipDescription.MIMETYPE_TEXT_PLAIN) == true
                },
                target = dndTarget,
            ),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        // Header bar
        item {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconButton(onClick = onBack, modifier = Modifier.size(38.dp)) {
                    Icon(
                        imageVector = Icons.AutoMirrored.Outlined.ArrowBack,
                        contentDescription = "Back",
                        tint = c.textPrimary,
                    )
                }
                Spacer(Modifier.width(6.dp))
                PlatformIcon(platform = platform, size = 28.dp)
                Spacer(Modifier.width(10.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = platform.displayName,
                        color = c.textPrimary,
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                    )
                    Text(
                        text = platform.subtitle,
                        color = c.textMuted,
                        fontSize = 11.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
        }

        // URL Input Card
        item {
            FetchCard(contentPadding = PaddingValues(12.dp)) {
                OutlinedTextField(
                    value = urlText,
                    onValueChange = { urlText = it },
                    modifier = Modifier.fillMaxWidth(),
                    singleLine = true,
                    label = { Text("Paste ${platform.displayName} URL") },
                    placeholder = { Text("https://...") },
                )
                Spacer(Modifier.height(10.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    FetchSecondaryButton(
                        text = "Paste",
                        onClick = {
                            val clip = clipboard.getText()?.text?.trim()
                            if (!clip.isNullOrBlank()) {
                                urlText = clip
                            } else {
                                banner = "Clipboard does not contain text." to "info"
                            }
                        },
                        modifier = Modifier.weight(0.9f),
                    )
                    FetchPrimaryButton(
                        text = if (isAnalyzing) "Analyzing..." else "Analyze",
                        enabled = !isAnalyzing,
                        onClick = { runAnalysis(urlText) },
                        modifier = Modifier.weight(1.3f),
                    )
                    if (urlText.isNotBlank()) {
                        FetchSecondaryButton(
                            text = "Send",
                            onClick = { onSendToSync(urlText.trim()) },
                        )
                    }
                }
                if (isAnalyzing) {
                    Spacer(Modifier.height(10.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        CircularProgressIndicator(
                            modifier = Modifier.size(16.dp),
                            strokeWidth = 2.dp,
                            color = c.accent,
                        )
                        Spacer(Modifier.width(8.dp))
                        Text(
                            text = "Fetching metadata without downloading media...",
                            color = c.textSecondary,
                            fontSize = 12.sp,
                        )
                    }
                }
            }
        }

        // Banner
        banner?.let { (msg, lvl) ->
            item {
                NotificationBanner(message = msg, level = lvl, onDismiss = { banner = null })
            }
        }

        // Adaptive Analysis & Download Section
        analysis?.let { media ->
            // Media Header Info Card
            item {
                FetchCard {
                    Row(verticalAlignment = Alignment.Top) {
                        if (!media.thumbnailUrl.isNullOrBlank()) {
                            AsyncImage(
                                model = media.thumbnailUrl,
                                contentDescription = media.title,
                                contentScale = ContentScale.Crop,
                                modifier = Modifier
                                    .size(width = 112.dp, height = 74.dp)
                                    .clip(RoundedCornerShape(8.dp))
                                    .background(c.bgSurface),
                            )
                            Spacer(Modifier.width(12.dp))
                        }
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = media.title,
                                color = c.textPrimary,
                                fontSize = 14.sp,
                                fontWeight = FontWeight.SemiBold,
                                maxLines = 3,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Spacer(Modifier.height(4.dp))
                            Text(
                                text = buildString {
                                    append(media.creator)
                                    media.creatorHandle?.takeIf { it.isNotBlank() && it != media.creator }?.let {
                                        append(" ($it)")
                                    }
                                },
                                color = c.textSecondary,
                                fontSize = 12.sp,
                            )
                            Spacer(Modifier.height(4.dp))
                            Text(
                                text = "${media.durationDisplay} · ${media.uploadDateDisplay}",
                                color = c.textMuted,
                                fontSize = 11.sp,
                            )
                        }
                    }

                    Spacer(Modifier.height(10.dp))
                    FlowRow(
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        FetchBadge(text = media.mediaType.name)
                        if (media.hasHdr) {
                            FetchBadge(
                                text = media.hdrLabels.firstOrNull() ?: "HDR",
                                accent = true,
                            )
                        }
                        if (media.hasWatermarkFreeOption) {
                            FetchBadge(text = "Watermark-free available", accent = true)
                        }
                        media.extraMetadata.entries.take(4).forEach { (k, v) ->
                            FetchBadge(text = "$k: $v")
                        }
                    }

                    if (media.availableResolutions.isNotEmpty() || media.availableCodecs.isNotEmpty()) {
                        Spacer(Modifier.height(8.dp))
                        Text(
                            text = buildString {
                                if (media.availableResolutions.isNotEmpty()) {
                                    append("Qualities: ${media.availableResolutions.joinToString(", ")}")
                                }
                                if (media.availableCodecs.isNotEmpty()) {
                                    if (isNotEmpty()) append(" · ")
                                    append("Codecs: ${media.availableCodecs.joinToString(", ")}")
                                }
                            },
                            color = c.textMuted,
                            fontSize = 11.sp,
                        )
                    }

                    if (media.description.isNotBlank()) {
                        Spacer(Modifier.height(6.dp))
                        ExpandableDescription(description = media.description)
                    }
                }
            }

            // Branch 1: YouTube Playlist
            if (media.mediaType == MediaType.PLAYLIST) {
                item {
                    PlaylistDownloadCard(
                        media = media,
                        items = playlistSelections,
                        presetIdx = playlistPresetIdx,
                        onPresetChange = { playlistPresetIdx = it },
                        onToggleAll = { selectAll ->
                            playlistSelections = playlistSelections.map {
                                if (it.isUnavailable) it else it.copy(selected = selectAll)
                            }
                        },
                        onToggleOne = { idx, checked ->
                            playlistSelections = playlistSelections.mapIndexed { i, item ->
                                if (i == idx && !item.isUnavailable) item.copy(selected = checked) else item
                            }
                        },
                        onQueueSelected = {
                            val chosen = playlistSelections.filter { it.selected && !it.isUnavailable }
                            if (chosen.isEmpty()) {
                                banner = "Select at least one playlist video." to "warning"
                                return@PlaylistDownloadCard
                            }
                            scope.launch {
                                val presets = listOf(1080 to "mp4", 720 to "mp4", 2160 to "mp4", 0 to "m4a", 0 to "mp3")
                                val (height, ext) = presets[playlistPresetIdx]
                                val specs = chosen.map { pv ->
                                    val entryAnalysis = MediaAnalysis(
                                        platform = PlatformId.YOUTUBE,
                                        mediaId = pv.videoId,
                                        canonicalUrl = pv.url,
                                        mediaType = MediaType.VIDEO,
                                        title = pv.title,
                                        creator = pv.creator.ifBlank { media.creator },
                                        durationSeconds = pv.durationSeconds,
                                        thumbnailUrl = pv.thumbnailUrl ?: media.thumbnailUrl,
                                        videoOptions = if (height > 0) {
                                            listOf(
                                                VideoFormatOption(
                                                    formatId = "bestvideo[height<=$height]+bestaudio/best[height<=$height]",
                                                    container = ext,
                                                    height = height,
                                                    width = null,
                                                    fps = null,
                                                    resolutionLabel = "${height}p",
                                                    videoCodec = "Auto",
                                                    rawVcodec = "auto",
                                                    needsFfmpegMerge = true,
                                                    estimatedBytes = pv.estimatedBytes,
                                                    isSizeEstimated = true,
                                                )
                                            )
                                        } else emptyList(),
                                        audioOptions = if (height == 0) {
                                            listOf(
                                                AudioFormatOption(
                                                    targetContainer = ext,
                                                    sourceFormatId = "bestaudio/best",
                                                    sourceCodec = ext.uppercase(),
                                                    sourceExt = "webm",
                                                    bitrateKbps = 192,
                                                    requiresTranscode = true,
                                                    displayLabel = "192 kbps (${ext.uppercase()})",
                                                )
                                            )
                                        } else emptyList(),
                                    )
                                    DownloadSpec(
                                        analysis = entryAnalysis,
                                        mode = if (height == 0) "audio" else "video",
                                        videoOption = entryAnalysis.videoOptions.firstOrNull(),
                                        audioOption = entryAnalysis.audioOptions.firstOrNull(),
                                        customTreeUri = overrideTreeUri,
                                    )
                                }
                                DownloadQueueManager.enqueueBatch(specs)
                                banner = "Added ${specs.size} playlist items to Download Queue." to "success"
                            }
                        },
                        onOpenQueue = onOpenQueue,
                    )
                }
            }
            // Branch 2: Carousel (Instagram / Reddit Gallery)
            else if (media.mediaType == MediaType.CAROUSEL) {
                item {
                    CarouselDownloadCard(
                        items = carouselSelections,
                        onToggleAll = { checked ->
                            carouselSelections = carouselSelections.map { it.copy(selected = checked) }
                        },
                        onToggleOne = { idx, checked ->
                            carouselSelections = carouselSelections.mapIndexed { i, it ->
                                if (i == idx) it.copy(selected = checked) else it
                            }
                        },
                        onDownloadNow = {
                            val selected = carouselSelections.filter { it.selected }
                            if (selected.isEmpty()) {
                                banner = "Select at least one carousel item." to "warning"
                                return@CarouselDownloadCard
                            }
                            scope.launch {
                                val id = DownloadQueueManager.enqueue(
                                    DownloadSpec(
                                        analysis = media,
                                        mode = "carousel",
                                        carouselItems = selected,
                                        customFilenameStem = customStem.ifBlank { null },
                                        customTreeUri = overrideTreeUri,
                                    )
                                )
                                trackedQueueId = id
                            }
                        },
                        onAddToQueue = {
                            val selected = carouselSelections.filter { it.selected }
                            if (selected.isEmpty()) {
                                banner = "Select at least one carousel item." to "warning"
                                return@CarouselDownloadCard
                            }
                            scope.launch {
                                DownloadQueueManager.enqueue(
                                    DownloadSpec(
                                        analysis = media,
                                        mode = "carousel",
                                        carouselItems = selected,
                                        customFilenameStem = customStem.ifBlank { null },
                                        customTreeUri = overrideTreeUri,
                                    )
                                )
                                banner = "Added carousel (${selected.size} items) to Download Queue." to "success"
                            }
                        },
                    )
                }
            }
            // Branch 3: Single Video / GIF / Audio / Image
            else {
                item {
                    val availableModes = buildList {
                        if (media.videoOptions.isNotEmpty()) add("Video" to "video")
                        if (media.audioOptions.isNotEmpty()) add("Audio" to "audio")
                        if (media.imageOptions.isNotEmpty()) add("Image" to "image")
                    }
                    val safeModeIdx = selectedModeIndex.coerceIn(0, maxOf(0, availableModes.lastIndex))
                    val activeModeKey = availableModes.getOrNull(safeModeIdx)?.second ?: "video"

                    val selectedVideo = media.videoOptions.getOrNull(selectedVideoIdx)
                    val selectedAudio = media.audioOptions.getOrNull(selectedAudioIdx)
                    val selectedImage = media.imageOptions.getOrNull(selectedImageIdx)

                    val activeRes = when (activeModeKey) {
                        "video" -> selectedVideo?.resolutionLabel ?: ""
                        "audio" -> selectedAudio?.let { "${it.bitrateKbps}kbps" } ?: ""
                        else -> selectedImage?.resolutionLabel ?: ""
                    }
                    val activeExt = when (activeModeKey) {
                        "video" -> selectedVideo?.container ?: "mp4"
                        "audio" -> selectedAudio?.targetContainer ?: "m4a"
                        else -> selectedImage?.ext ?: "jpg"
                    }

                    FetchCard {
                        if (availableModes.size > 1) {
                            Text(
                                text = "Download Mode",
                                color = c.textPrimary,
                                fontSize = 13.sp,
                                fontWeight = FontWeight.SemiBold,
                            )
                            Spacer(Modifier.height(6.dp))
                            SegmentedToggle(
                                options = availableModes.map { it.first },
                                selectedIndex = safeModeIdx,
                                onSelect = { selectedModeIndex = it },
                            )
                            Spacer(Modifier.height(12.dp))
                        }

                        Text(
                            text = when (activeModeKey) {
                                "audio" -> "Available Audio Formats"
                                "image" -> "Available Image Quality"
                                else -> "Available Video Qualities & Formats"
                            },
                            color = c.textPrimary,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Spacer(Modifier.height(8.dp))

                        when (activeModeKey) {
                            "video" -> {
                                media.videoOptions.forEachIndexed { idx, opt ->
                                    VideoOptionRow(
                                        option = opt,
                                        selected = idx == selectedVideoIdx,
                                        onClick = { selectedVideoIdx = idx },
                                    )
                                    if (idx != media.videoOptions.lastIndex) Spacer(Modifier.height(6.dp))
                                }
                            }
                            "audio" -> {
                                media.audioOptions.forEachIndexed { idx, opt ->
                                    AudioOptionRow(
                                        option = opt,
                                        selected = idx == selectedAudioIdx,
                                        onClick = { selectedAudioIdx = idx },
                                    )
                                    if (idx != media.audioOptions.lastIndex) Spacer(Modifier.height(6.dp))
                                }
                            }
                            "image" -> {
                                media.imageOptions.forEachIndexed { idx, opt ->
                                    ImageOptionRow(
                                        option = opt,
                                        selected = idx == selectedImageIdx,
                                        onClick = { selectedImageIdx = idx },
                                    )
                                    if (idx != media.imageOptions.lastIndex) Spacer(Modifier.height(6.dp))
                                }
                            }
                        }

                        Spacer(Modifier.height(12.dp))

                        // File Naming & Folder Override
                        FetchSurface {
                            val autoStem = SmartNamer.buildStem(
                                template = settings.namingTemplate,
                                analysis = media,
                                resolution = activeRes,
                                fileFormat = activeExt,
                                useSmartNaming = settings.smartNamingEnabled,
                            )
                            Text(
                                text = "Output filename preview: ${customStem.ifBlank { autoStem }}.$activeExt",
                                color = c.textSecondary,
                                fontSize = 11.sp,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Spacer(Modifier.height(6.dp))
                            OutlinedTextField(
                                value = customStem,
                                onValueChange = { customStem = it },
                                singleLine = true,
                                modifier = Modifier.fillMaxWidth(),
                                label = { Text("Custom filename (optional)") },
                                placeholder = { Text(autoStem) },
                            )
                            Spacer(Modifier.height(8.dp))
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Icon(
                                    imageVector = Icons.Outlined.FolderOpen,
                                    contentDescription = null,
                                    tint = c.textSecondary,
                                    modifier = Modifier.size(16.dp),
                                )
                                Spacer(Modifier.width(6.dp))
                                val targetLabel = overrideFolderLabel
                                    ?: settings.platformFolderLabels[platform.id]
                                    ?: settings.defaultFolderLabel
                                Text(
                                    text = "Save to: $targetLabel",
                                    color = c.textSecondary,
                                    fontSize = 11.sp,
                                    modifier = Modifier.weight(1f),
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                FetchSecondaryButton(
                                    text = "Choose",
                                    onClick = { folderPicker.launch(null) },
                                )
                            }
                        }

                        Spacer(Modifier.height(12.dp))

                        fun buildSpec(): DownloadSpec = DownloadSpec(
                            analysis = media,
                            mode = activeModeKey,
                            videoOption = if (activeModeKey == "video") selectedVideo else null,
                            audioOption = if (activeModeKey == "audio") selectedAudio else null,
                            imageOption = if (activeModeKey == "image") selectedImage else null,
                            customFilenameStem = customStem.ifBlank { null },
                            customTreeUri = overrideTreeUri,
                        )

                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            FetchPrimaryButton(
                                text = "Download Now",
                                onClick = {
                                    scope.launch {
                                        val id = DownloadQueueManager.enqueue(buildSpec())
                                        trackedQueueId = id
                                    }
                                },
                                modifier = Modifier.weight(1.2f),
                            )
                            FetchSecondaryButton(
                                text = "Add to Queue",
                                onClick = {
                                    scope.launch {
                                        DownloadQueueManager.enqueue(buildSpec())
                                        banner = "Added \"${media.title}\" to Download Queue." to "success"
                                    }
                                },
                                modifier = Modifier.weight(1f),
                            )
                        }
                    }
                }
            }
        }

        // Inline Live Progress Card for "Download Now"
        trackedItem?.let { item ->
            item {
                FetchCard {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            text = when (item.status) {
                                "completed" -> "Download Complete"
                                "failed" -> "Download Failed"
                                "paused" -> "Download Paused"
                                "cancelled" -> "Download Cancelled"
                                else -> "Downloading..."
                            },
                            color = c.textPrimary,
                            fontSize = 14.sp,
                            fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.weight(1f),
                        )
                        FetchBadge(
                            text = "${item.percent.toInt()}%",
                            accent = item.status == "completed" || item.status == "downloading",
                        )
                    }
                    Spacer(Modifier.height(8.dp))
                    LinearProgressIndicator(
                        progress = { (item.percent / 100f).coerceIn(0f, 1f) },
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(7.dp)
                            .clip(RoundedCornerShape(4.dp)),
                        color = if (item.status == "completed") c.success else c.accent,
                        trackColor = c.bgElevated,
                    )
                    Spacer(Modifier.height(6.dp))
                    val detail = buildString {
                        append(item.statusText)
                        if (item.downloadedBytes != null && item.totalBytes != null) {
                            append(" · ${formatBytes(item.downloadedBytes)} / ${formatBytes(item.totalBytes)}")
                        }
                        if (item.status == "downloading") {
                            item.speedBps?.let { append(" · ${formatSpeed(it)}") }
                            item.etaSeconds?.let { append(" · ETA ${formatEta(it)}") }
                        }
                    }
                    Text(
                        text = item.errorMessage?.takeIf { item.status == "failed" } ?: detail,
                        color = if (item.status == "failed") c.error else c.textSecondary,
                        fontSize = 12.sp,
                    )

                    Spacer(Modifier.height(10.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        when (item.status) {
                            "downloading", "queued" -> {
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
                            "completed" -> {
                                FetchPrimaryButton(
                                    text = "Open File",
                                    onClick = {
                                        item.outputUri?.let { AndroidFileOpener.openMediaUri(context, it, item.title) }
                                    },
                                    modifier = Modifier.weight(1f),
                                )
                                FetchSecondaryButton(
                                    text = "Open Folder",
                                    onClick = { AndroidFileOpener.openDownloadsApp(context) },
                                    modifier = Modifier.weight(1f),
                                )
                            }
                            "failed" -> {
                                FetchPrimaryButton(
                                    text = "Retry",
                                    onClick = { DownloadQueueManager.retry(item.id) },
                                    modifier = Modifier.weight(1f),
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun VideoOptionRow(
    option: VideoFormatOption,
    selected: Boolean,
    onClick: () -> Unit,
) {
    val c = LocalFetchColors.current
    Surface(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
        shape = RoundedCornerShape(8.dp),
        color = if (selected) c.accentSoft else c.bgSurface,
        border = BorderStroke(1.dp, if (selected) c.accent else c.border),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            RadioButton(selected = selected, onClick = onClick)
            Spacer(Modifier.width(4.dp))
            Column(modifier = Modifier.weight(1f)) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Text(
                        text = "${option.resolutionLabel} · ${option.container.uppercase()}",
                        color = c.textPrimary,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    if (option.isHdr) {
                        FetchBadge(text = option.dynamicRange, accent = true)
                    }
                    if (!option.isWatermarked && "Watermark-Free" in option.variantNote) {
                        FetchBadge(text = "No Watermark", accent = true)
                    }
                }
                Text(
                    text = buildString {
                        append(option.videoCodec)
                        option.fps?.takeIf { it > 0 }?.let { append(" · ${it}fps") }
                        if (option.needsFfmpegMerge) append(" · Audio+Video Merge")
                        if (option.variantNote.isNotBlank()) append(" · ${option.variantNote}")
                    },
                    color = c.textSecondary,
                    fontSize = 11.sp,
                )
            }
            Text(
                text = formatBytes(option.estimatedBytes, option.isSizeEstimated),
                color = c.textSecondary,
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
            )
        }
    }
}

@Composable
private fun AudioOptionRow(
    option: AudioFormatOption,
    selected: Boolean,
    onClick: () -> Unit,
) {
    val c = LocalFetchColors.current
    Surface(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
        shape = RoundedCornerShape(8.dp),
        color = if (selected) c.accentSoft else c.bgSurface,
        border = BorderStroke(1.dp, if (selected) c.accent else c.border),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            RadioButton(selected = selected, onClick = onClick)
            Spacer(Modifier.width(4.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = "${option.targetContainer.uppercase()} · ${option.displayLabel}",
                    color = c.textPrimary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                Text(
                    text = if (option.requiresTranscode) "Converted via FFmpeg (${option.sourceCodec} source)" else "Direct native audio stream",
                    color = c.textSecondary,
                    fontSize = 11.sp,
                )
            }
            Text(
                text = formatBytes(option.estimatedBytes, option.isSizeEstimated),
                color = c.textSecondary,
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
            )
        }
    }
}

@Composable
private fun ImageOptionRow(
    option: ImageOption,
    selected: Boolean,
    onClick: () -> Unit,
) {
    val c = LocalFetchColors.current
    Surface(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
        shape = RoundedCornerShape(8.dp),
        color = if (selected) c.accentSoft else c.bgSurface,
        border = BorderStroke(1.dp, if (selected) c.accent else c.border),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            RadioButton(selected = selected, onClick = onClick)
            Spacer(Modifier.width(4.dp))
            Text(
                text = "${option.label} (${option.resolutionLabel})",
                color = c.textPrimary,
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.weight(1f),
            )
            Text(
                text = formatBytes(option.estimatedBytes, approximate = false),
                color = c.textSecondary,
                fontSize = 12.sp,
            )
        }
    }
}

@Composable
private fun CarouselDownloadCard(
    items: List<CarouselItem>,
    onToggleAll: (Boolean) -> Unit,
    onToggleOne: (Int, Boolean) -> Unit,
    onDownloadNow: () -> Unit,
    onAddToQueue: () -> Unit,
) {
    val c = LocalFetchColors.current
    val selectedCount = items.count { it.selected }
    val allSelected = selectedCount == items.size && items.isNotEmpty()

    FetchCard {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = "Carousel Items ($selectedCount/${items.size})",
                color = c.textPrimary,
                fontSize = 14.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.weight(1f),
            )
            FetchSecondaryButton(
                text = if (allSelected) "Deselect All" else "Select All",
                onClick = { onToggleAll(!allSelected) },
            )
        }
        Spacer(Modifier.height(8.dp))

        items.forEachIndexed { idx, item ->
            Surface(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 3.dp)
                    .clickable { onToggleOne(idx, !item.selected) },
                shape = RoundedCornerShape(8.dp),
                color = c.bgSurface,
                border = BorderStroke(1.dp, c.border),
            ) {
                Row(
                    modifier = Modifier.padding(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Checkbox(checked = item.selected, onCheckedChange = { onToggleOne(idx, it) })
                    if (!item.thumbnailUrl.isNullOrBlank()) {
                        AsyncImage(
                            model = item.thumbnailUrl,
                            contentDescription = null,
                            contentScale = ContentScale.Crop,
                            modifier = Modifier
                                .size(48.dp)
                                .clip(RoundedCornerShape(6.dp)),
                        )
                        Spacer(Modifier.width(8.dp))
                    }
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = item.summaryLabel,
                            color = c.textPrimary,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Medium,
                        )
                        Text(
                            text = item.mediaType.name,
                            color = c.textMuted,
                            fontSize = 11.sp,
                        )
                    }
                }
            }
        }

        Spacer(Modifier.height(10.dp))
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            FetchPrimaryButton(
                text = "Download ($selectedCount)",
                onClick = onDownloadNow,
                modifier = Modifier.weight(1.2f),
            )
            FetchSecondaryButton(
                text = "Queue ($selectedCount)",
                onClick = onAddToQueue,
                modifier = Modifier.weight(1f),
            )
        }
    }
}

@Composable
private fun PlaylistDownloadCard(
    media: MediaAnalysis,
    items: List<PlaylistVideoItem>,
    presetIdx: Int,
    onPresetChange: (Int) -> Unit,
    onToggleAll: (Boolean) -> Unit,
    onToggleOne: (Int, Boolean) -> Unit,
    onQueueSelected: () -> Unit,
    onOpenQueue: () -> Unit,
) {
    val c = LocalFetchColors.current
    val selectable = items.filter { !it.isUnavailable }
    val selected = selectable.filter { it.selected }
    val allSelected = selected.size == selectable.size && selectable.isNotEmpty()
    val estTotal = selected.mapNotNull { it.estimatedBytes }.takeIf { it.isNotEmpty() }?.sum()

    FetchCard {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = "Playlist Videos (${selected.size}/${items.size})",
                    color = c.textPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                estTotal?.let {
                    Text(
                        text = "Est. total: ${formatBytes(it, approximate = true)}",
                        color = c.textMuted,
                        fontSize = 11.sp,
                    )
                }
            }
            FetchSecondaryButton(
                text = if (allSelected) "Deselect All" else "Select All",
                onClick = { onToggleAll(!allSelected) },
            )
        }

        Spacer(Modifier.height(8.dp))
        Text("Batch Preset", color = c.textSecondary, fontSize = 12.sp)
        Spacer(Modifier.height(4.dp))
        SegmentedToggle(
            options = listOf("1080p", "720p", "Best", "M4A", "MP3"),
            selectedIndex = presetIdx,
            onSelect = onPresetChange,
        )

        Spacer(Modifier.height(10.dp))
        items.forEachIndexed { idx, item ->
            Surface(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 3.dp)
                    .clickable(enabled = !item.isUnavailable) { onToggleOne(idx, !item.selected) },
                shape = RoundedCornerShape(8.dp),
                color = c.bgSurface,
                border = BorderStroke(1.dp, c.border),
            ) {
                Row(
                    modifier = Modifier.padding(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Checkbox(
                        checked = item.selected && !item.isUnavailable,
                        enabled = !item.isUnavailable,
                        onCheckedChange = { onToggleOne(idx, it) },
                    )
                    if (!item.thumbnailUrl.isNullOrBlank()) {
                        AsyncImage(
                            model = item.thumbnailUrl,
                            contentDescription = null,
                            contentScale = ContentScale.Crop,
                            modifier = Modifier
                                .size(width = 60.dp, height = 40.dp)
                                .clip(RoundedCornerShape(5.dp)),
                        )
                        Spacer(Modifier.width(8.dp))
                    }
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = "${item.index}. ${item.title}",
                            color = if (item.isUnavailable) c.textMuted else c.textPrimary,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Medium,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Text(
                            text = if (item.isUnavailable) "Unavailable" else "${item.creator.ifBlank { media.creator }} · ${formatDuration(item.durationSeconds)}",
                            color = c.textMuted,
                            fontSize = 11.sp,
                        )
                    }
                }
            }
        }

        Spacer(Modifier.height(10.dp))
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            FetchPrimaryButton(
                text = "Add ${selected.size} to Queue",
                enabled = selected.isNotEmpty(),
                onClick = onQueueSelected,
                modifier = Modifier.weight(1.3f),
            )
            FetchSecondaryButton(
                text = "View Queue",
                onClick = onOpenQueue,
                modifier = Modifier.weight(1f),
            )
        }
    }
}
