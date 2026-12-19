package com.fetch.downloader.ui.screens

import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.provider.DocumentsContract
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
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
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AudioFile
import androidx.compose.material.icons.outlined.Compress
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.ContentCut
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.FileCopy
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.SwapHoriz
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RangeSlider
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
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
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.documentfile.provider.DocumentFile
import coil.compose.AsyncImage
import com.fetch.downloader.FetchApplication
import com.fetch.downloader.core.files.DuplicateDetector
import com.fetch.downloader.core.files.DuplicateGroup
import com.fetch.downloader.core.files.SavedMediaResult
import com.fetch.downloader.core.files.ScannedMediaItem
import com.fetch.downloader.core.media.MediaEngine
import com.fetch.downloader.core.media.MediaInspection
import com.fetch.downloader.core.media.MediaToolsEngine
import com.fetch.downloader.core.model.AppSettings
import com.fetch.downloader.core.model.MediaAnalysis
import com.fetch.downloader.core.model.ThumbnailInfo
import com.fetch.downloader.core.model.formatBytes
import com.fetch.downloader.core.model.formatDuration
import com.fetch.downloader.core.notifications.NotificationHelper
import com.fetch.downloader.ui.components.AndroidFileOpener
import com.fetch.downloader.ui.components.FetchBadge
import com.fetch.downloader.ui.components.FetchCard
import com.fetch.downloader.ui.components.FetchPrimaryButton
import com.fetch.downloader.ui.components.FetchSecondaryButton
import com.fetch.downloader.ui.components.FetchSurface
import com.fetch.downloader.ui.components.NotificationBanner
import com.fetch.downloader.ui.components.SegmentedToggle
import com.fetch.downloader.ui.theme.LocalFetchColors
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

enum class MediaToolId(val title: String, val subtitle: String, val icon: ImageVector) {
    CONVERTER("Format Converter", "Convert audio & video via FFmpeg", Icons.Outlined.SwapHoriz),
    INSPECTOR("Media Inspector", "Full codec, bitrate & metadata inspector", Icons.Outlined.Info),
    THUMBNAILS("Thumbnail Downloader", "Extract real platform thumbnails", Icons.Outlined.Image),
    TRIMMER("Video Trimmer", "Timeline frame preview & FFmpeg trim", Icons.Outlined.ContentCut),
    COMPRESSOR("Video Compressor", "Light, Balanced, Strong & Custom presets", Icons.Outlined.Compress),
    DUPLICATES("Duplicate Detector", "Exact SHA-256 & FFmpeg media scan", Icons.Outlined.FileCopy),
}

@Composable
fun ToolsWorkspaceScreen(
    activeTool: MediaToolId?,
    settings: AppSettings,
    onSelectTool: (MediaToolId?) -> Unit,
) {
    val c = LocalFetchColors.current

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(c.bgApp),
    ) {
        if (activeTool == null) {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                item {
                    Text(
                        text = "Media Tools",
                        color = c.textPrimary,
                        style = MaterialTheme.typography.titleLarge,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        text = "Local FFmpeg, FFprobe & smart file utilities",
                        color = c.textMuted,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                items(MediaToolId.entries) { tool ->
                    Surface(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { onSelectTool(tool) },
                        shape = RoundedCornerShape(10.dp),
                        color = c.bgCard,
                        border = BorderStroke(1.dp, c.border),
                    ) {
                        Row(
                            modifier = Modifier.padding(14.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Icon(
                                imageVector = tool.icon,
                                contentDescription = null,
                                tint = c.accent,
                                modifier = Modifier.size(24.dp),
                            )
                            Spacer(Modifier.width(12.dp))
                            Column(modifier = Modifier.weight(1f)) {
                                Text(tool.title, color = c.textPrimary, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                                Text(tool.subtitle, color = c.textMuted, fontSize = 12.sp)
                            }
                            FetchBadge(text = "Open")
                        }
                    }
                }
            }
        } else {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(c.bgSurface)
                    .padding(horizontal = 14.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                FetchSecondaryButton(text = "All Tools", onClick = { onSelectTool(null) })
                Spacer(Modifier.width(10.dp))
                Text(
                    text = activeTool.title,
                    color = c.textPrimary,
                    fontSize = 15.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }
            when (activeTool) {
                MediaToolId.CONVERTER -> ConverterTool(settings)
                MediaToolId.INSPECTOR -> InspectorTool()
                MediaToolId.THUMBNAILS -> ThumbnailTool(settings)
                MediaToolId.TRIMMER -> TrimmerTool(settings)
                MediaToolId.COMPRESSOR -> CompressorTool(settings)
                MediaToolId.DUPLICATES -> DuplicatesTool()
            }
        }
    }
}

// ------------------------------------------------------------------
// 1. Format Converter
// ------------------------------------------------------------------
@Composable
private fun ConverterTool(settings: AppSettings) {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    val pickedUris = remember { mutableStateListOf<Uri>() }
    val inspections = remember { mutableStateListOf<MediaInspection>() }
    var targetFormat by remember { mutableStateOf("mp4") }
    var preserveQuality by remember { mutableStateOf(true) }
    var outTreeUri by remember { mutableStateOf(settings.defaultTreeUri.takeIf { it.isNotBlank() }) }
    var outFolderLabel by remember { mutableStateOf(settings.defaultFolderLabel) }
    var isRunning by remember { mutableStateOf(false) }
    var progress by remember { mutableStateOf(0f) }
    var lastSaved by remember { mutableStateOf<SavedMediaResult?>(null) }
    var banner by remember { mutableStateOf<Pair<String, String>?>(null) }

    val filePicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenMultipleDocuments()
    ) { uris ->
        if (uris.isNotEmpty()) {
            pickedUris.clear()
            pickedUris.addAll(uris)
            scope.launch {
                val insps = withContext(Dispatchers.IO) {
                    uris.map { MediaToolsEngine.inspectUri(context, it) }
                }
                inspections.clear()
                inspections.addAll(insps)
                val supported = insps.firstOrNull()?.let { MediaToolsEngine.supportedOutputFormats(it) }.orEmpty()
                if (supported.isNotEmpty() && targetFormat !in supported) {
                    targetFormat = supported.first()
                }
            }
        }
    }

    val folderPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION,
                )
            }
            outTreeUri = uri.toString()
            outFolderLabel = DocumentFile.fromTreeUri(context, uri)?.name ?: "Custom Folder"
        }
    }

    val supportedFormats = remember(inspections.toList()) {
        val first = inspections.firstOrNull()
        if (first != null) MediaToolsEngine.supportedOutputFormats(first)
        else MediaToolsEngine.videoOutputFormats + MediaToolsEngine.audioOutputFormats
    }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            FetchCard {
                Text("Select Media File(s)", color = c.textPrimary, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(6.dp))
                FetchSecondaryButton(
                    text = if (pickedUris.isEmpty()) "Choose Files..." else "${pickedUris.size} file(s) selected (Change)",
                    onClick = { filePicker.launch(arrayOf("video/*", "audio/*")) },
                    modifier = Modifier.fillMaxWidth(),
                )
                inspections.firstOrNull()?.let { first ->
                    Spacer(Modifier.height(8.dp))
                    Text(
                        text = "${first.fileName} (${formatBytes(first.fileSizeBytes)} · ${first.containerFormat})" +
                            if (inspections.size > 1) " + ${inspections.size - 1} more" else "",
                        color = c.textSecondary,
                        fontSize = 12.sp,
                    )
                }
            }
        }

        item {
            FetchCard {
                Text("Output Format", color = c.textPrimary, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(6.dp))
                val vidOpts = supportedFormats.filter { it in MediaToolsEngine.videoOutputFormats }
                val audOpts = supportedFormats.filter { it in MediaToolsEngine.audioOutputFormats }
                if (vidOpts.isNotEmpty()) {
                    Text("Video", color = c.textMuted, fontSize = 11.sp)
                    Spacer(Modifier.height(4.dp))
                    SegmentedToggle(
                        options = vidOpts.map { it.uppercase() },
                        selectedIndex = vidOpts.indexOf(targetFormat),
                        onSelect = { idx -> targetFormat = vidOpts[idx] },
                    )
                    Spacer(Modifier.height(8.dp))
                }
                if (audOpts.isNotEmpty()) {
                    Text("Audio", color = c.textMuted, fontSize = 11.sp)
                    Spacer(Modifier.height(4.dp))
                    SegmentedToggle(
                        options = audOpts.map { it.uppercase() },
                        selectedIndex = audOpts.indexOf(targetFormat),
                        onSelect = { idx -> targetFormat = audOpts[idx] },
                    )
                }

                Spacer(Modifier.height(10.dp))
                Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text("Preserve quality (stream copy where compatible)", color = c.textSecondary, fontSize = 12.sp, modifier = Modifier.weight(1f))
                    Switch(checked = preserveQuality, onCheckedChange = { preserveQuality = it })
                }

                Spacer(Modifier.height(6.dp))
                Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text("Save to: $outFolderLabel", color = c.textMuted, fontSize = 11.sp, modifier = Modifier.weight(1f))
                    FetchSecondaryButton(text = "Folder", onClick = { folderPicker.launch(null) })
                }

                Spacer(Modifier.height(10.dp))
                FetchPrimaryButton(
                    text = if (isRunning) "Converting..." else "Convert ${pickedUris.size.coerceAtLeast(1)} File(s)",
                    enabled = !isRunning && pickedUris.isNotEmpty(),
                    onClick = {
                        isRunning = true
                        progress = 0f
                        banner = null
                        scope.launch {
                            try {
                                FetchApplication.awaitEngineReady()
                                var saved: SavedMediaResult? = null
                                val total = pickedUris.size
                                for ((idx, uri) in pickedUris.withIndex()) {
                                    saved = withContext(Dispatchers.IO) {
                                        MediaToolsEngine.convertMedia(
                                            context = context,
                                            sourceUri = uri,
                                            targetFormat = targetFormat,
                                            preserveQuality = preserveQuality,
                                            outputTreeUri = outTreeUri,
                                            onProgress = { pct ->
                                                progress = ((idx + (pct / 100f)) / total.toFloat())
                                            },
                                        )
                                    }
                                }
                                lastSaved = saved
                                banner = "Converted $total file(s) to ${targetFormat.uppercase()}." to "success"
                                if (settings.notificationsEnabled && saved != null) {
                                    NotificationHelper.notifyEvent(
                                        context,
                                        "conv_${System.currentTimeMillis()}",
                                        "Conversion finished",
                                        saved.fileName,
                                        "success",
                                        saved.uri,
                                    )
                                }
                            } catch (e: Exception) {
                                banner = (e.message ?: "Conversion failed.") to "error"
                            } finally {
                                isRunning = false
                            }
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                )

                if (isRunning) {
                    Spacer(Modifier.height(8.dp))
                    LinearProgressIndicator(progress = { progress }, modifier = Modifier.fillMaxWidth(), color = c.accent)
                }

                lastSaved?.let { saved ->
                    Spacer(Modifier.height(8.dp))
                    FetchSecondaryButton(
                        text = "Open ${saved.fileName}",
                        onClick = { AndroidFileOpener.openMediaUri(context, saved.uri, saved.fileName) },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        }

        banner?.let { (m, l) -> item { NotificationBanner(m, l, onDismiss = { banner = null }) } }
    }
}

// ------------------------------------------------------------------
// 2. Media Inspector
// ------------------------------------------------------------------
@Composable
private fun InspectorTool() {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val clipboard = LocalClipboardManager.current
    val scope = rememberCoroutineScope()

    var inspection by remember { mutableStateOf<MediaInspection?>(null) }
    var isLoading by remember { mutableStateOf(false) }
    var banner by remember { mutableStateOf<Pair<String, String>?>(null) }

    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            isLoading = true
            scope.launch {
                try {
                    FetchApplication.awaitEngineReady()
                    inspection = withContext(Dispatchers.IO) { MediaToolsEngine.inspectUri(context, uri) }
                } catch (e: Exception) {
                    banner = (e.message ?: "Failed to inspect file.") to "error"
                } finally {
                    isLoading = false
                }
            }
        }
    }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            FetchCard {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FetchPrimaryButton(
                        text = if (isLoading) "Inspecting..." else "Select Media File",
                        enabled = !isLoading,
                        onClick = { picker.launch(arrayOf("*/*")) },
                        modifier = Modifier.weight(1f),
                    )
                    if (inspection != null) {
                        FetchSecondaryButton(
                            text = "Copy All",
                            onClick = {
                                clipboard.setText(AnnotatedString(inspection!!.toClipboardText()))
                                banner = "Copied full media report to clipboard." to "success"
                            },
                        )
                    }
                }
            }
        }

        banner?.let { (m, l) -> item { NotificationBanner(m, l, onDismiss = { banner = null }) } }

        inspection?.let { insp ->
            item {
                FetchCard {
                    Text("File Overview", color = c.accent, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                    Spacer(Modifier.height(6.dp))
                    InfoPairRow("File Name", insp.fileName)
                    InfoPairRow("Size", formatBytes(insp.fileSizeBytes))
                    InfoPairRow("Container", insp.containerFormat)
                    InfoPairRow("Duration", formatDuration(insp.durationSeconds))
                    InfoPairRow("Overall Bitrate", insp.bitrateDisplay)
                    InfoPairRow("Modified", insp.modifiedAt)
                }
            }
            if (insp.hasVideo) {
                item {
                    FetchCard {
                        Text("Video Track", color = c.accent, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                        Spacer(Modifier.height(6.dp))
                        InfoPairRow("Codec", insp.videoCodec)
                        InfoPairRow("Resolution", insp.resolutionDisplay)
                        InfoPairRow("Frame Rate", insp.fpsDisplay)
                        InfoPairRow("Aspect Ratio", insp.aspectRatio)
                    }
                }
            }
            if (insp.hasAudio) {
                item {
                    FetchCard {
                        Text("Audio Track", color = c.accent, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                        Spacer(Modifier.height(6.dp))
                        InfoPairRow("Codec", insp.audioCodec)
                        InfoPairRow("Channels", insp.channelsDisplay)
                        InfoPairRow("Sample Rate", insp.sampleRateDisplay)
                    }
                }
            }
            if (insp.metadataTags.isNotEmpty()) {
                item {
                    FetchCard {
                        Text("Embedded Metadata", color = c.accent, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                        Spacer(Modifier.height(6.dp))
                        insp.metadataTags.forEach { (k, v) -> InfoPairRow(k, v) }
                    }
                }
            }
        }
    }
}

@Composable
private fun InfoPairRow(label: String, value: String) {
    val c = LocalFetchColors.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 3.dp),
    ) {
        Text(label, color = c.textMuted, fontSize = 12.sp, modifier = Modifier.width(116.dp))
        Text(value, color = c.textPrimary, fontSize = 12.sp, fontWeight = FontWeight.Medium)
    }
}

// ------------------------------------------------------------------
// 3. Thumbnail Downloader
// ------------------------------------------------------------------
private data class ResolvedThumbAsset(
    val sourceTitle: String,
    val info: ThumbnailInfo,
    val selected: Boolean = true,
)

@Composable
private fun ThumbnailTool(settings: AppSettings) {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val clipboard = LocalClipboardManager.current
    val scope = rememberCoroutineScope()
    val engine = remember(context) { MediaEngine(context) }

    var urlsText by remember { mutableStateOf("") }
    var targetFormatIdx by remember { mutableIntStateOf(0) } // Original, JPG, PNG
    var isFetching by remember { mutableStateOf(false) }
    val thumbs = remember { mutableStateListOf<ResolvedThumbAsset>() }
    var banner by remember { mutableStateOf<Pair<String, String>?>(null) }

    val formats = listOf("original", "jpg", "png")

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            FetchCard {
                OutlinedTextField(
                    value = urlsText,
                    onValueChange = { urlsText = it },
                    modifier = Modifier.fillMaxWidth().height(96.dp),
                    label = { Text("Paste URL(s), one per line") },
                )
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FetchSecondaryButton(
                        text = "Paste",
                        onClick = { clipboard.getText()?.text?.let { urlsText = it } },
                        modifier = Modifier.weight(0.8f),
                    )
                    FetchPrimaryButton(
                        text = if (isFetching) "Fetching..." else "Fetch Thumbnails",
                        enabled = !isFetching && urlsText.isNotBlank(),
                        onClick = {
                            isFetching = true
                            thumbs.clear()
                            banner = null
                            scope.launch {
                                FetchApplication.awaitEngineReady()
                                val lines = urlsText.lineSequence().map { it.trim() }.filter { it.isNotBlank() }.toList()
                                var errors = 0
                                for (u in lines) {
                                    withContext(Dispatchers.IO) {
                                        runCatching { engine.analyzeAuto(u) }.onSuccess { m ->
                                            m.thumbnails.forEachIndexed { i, t ->
                                                thumbs.add(ResolvedThumbAsset(m.title, t, selected = i == 0))
                                            }
                                        }.onFailure { errors++ }
                                    }
                                }
                                isFetching = false
                                banner = "Found ${thumbs.size} real thumbnail variants" +
                                    (if (errors > 0) " ($errors URL failed)" else "") to "info"
                            }
                        },
                        modifier = Modifier.weight(1.4f),
                    )
                }
                Spacer(Modifier.height(8.dp))
                Text("Save Format (No fake upscaling)", color = c.textMuted, fontSize = 11.sp)
                Spacer(Modifier.height(4.dp))
                SegmentedToggle(
                    options = listOf("Original", "JPG", "PNG"),
                    selectedIndex = targetFormatIdx,
                    onSelect = { targetFormatIdx = it },
                )
            }
        }

        banner?.let { (m, l) -> item { NotificationBanner(m, l, onDismiss = { banner = null }) } }

        if (thumbs.isNotEmpty()) {
            item {
                val chosen = thumbs.filter { it.selected }
                FetchPrimaryButton(
                    text = "Save ${chosen.size} Selected Thumbnail(s)",
                    enabled = chosen.isNotEmpty(),
                    onClick = {
                        scope.launch {
                            var count = 0
                            var lastUri: SavedMediaResult? = null
                            for ((i, item) in chosen.withIndex()) {
                                lastUri = withContext(Dispatchers.IO) {
                                    engine.saveThumbnailAsset(
                                        title = "${item.sourceTitle}_${i + 1}",
                                        thumb = item.info,
                                        targetFormat = formats[targetFormatIdx],
                                        settings = settings,
                                    )
                                }
                                count++
                            }
                            banner = "Saved $count thumbnail(s) to ${lastUri?.displayPath ?: "Downloads/FETCH"}." to "success"
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            items(thumbs.indices.toList()) { idx ->
                val item = thumbs[idx]
                Surface(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { thumbs[idx] = item.copy(selected = !item.selected) },
                    shape = RoundedCornerShape(10.dp),
                    color = c.bgCard,
                    border = BorderStroke(1.dp, c.border),
                ) {
                    Row(modifier = Modifier.padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(
                            checked = item.selected,
                            onCheckedChange = { thumbs[idx] = item.copy(selected = it) },
                        )
                        AsyncImage(
                            model = item.info.url,
                            contentDescription = null,
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.size(width = 88.dp, height = 56.dp).clip(RoundedCornerShape(6.dp)),
                        )
                        Spacer(Modifier.width(10.dp))
                        Column(modifier = Modifier.weight(1f)) {
                            Text(item.sourceTitle, color = c.textPrimary, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text("${item.info.label} · ${item.info.ext.uppercase()}", color = c.textSecondary, fontSize = 11.sp)
                        }
                    }
                }
            }
        }
    }
}

// ------------------------------------------------------------------
// 4. Video Trimmer
// ------------------------------------------------------------------
@Composable
private fun TrimmerTool(settings: AppSettings) {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    var sourceUri by remember { mutableStateOf<Uri?>(null) }
    var insp by remember { mutableStateOf<MediaInspection?>(null) }
    var startSec by remember { mutableStateOf(0f) }
    var endSec by remember { mutableStateOf(10f) }
    var previewBytes by remember { mutableStateOf<ByteArray?>(null) }
    var formatIdx by remember { mutableIntStateOf(0) } // same, mp4, mkv, mov
    var qualityIdx by remember { mutableIntStateOf(0) } // copy, high, medium
    var isRunning by remember { mutableStateOf(false) }
    var progress by remember { mutableStateOf(0f) }
    var saved by remember { mutableStateOf<SavedMediaResult?>(null) }
    var banner by remember { mutableStateOf<Pair<String, String>?>(null) }

    fun loadFrame(uri: Uri, sec: Double) {
        scope.launch {
            previewBytes = withContext(Dispatchers.IO) {
                MediaToolsEngine.extractPreviewFrame(context, uri, sec)
            }
        }
    }

    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            sourceUri = uri
            scope.launch {
                val info = withContext(Dispatchers.IO) { MediaToolsEngine.inspectUri(context, uri) }
                insp = info
                val dur = (info.durationSeconds ?: 10.0).toFloat().coerceAtLeast(1f)
                startSec = 0f
                endSec = dur
                loadFrame(uri, 0.0)
            }
        }
    }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            FetchCard {
                FetchPrimaryButton(
                    text = if (insp == null) "Select Video File" else "Change Video (${insp!!.fileName})",
                    onClick = { picker.launch(arrayOf("video/*")) },
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }

        banner?.let { (m, l) -> item { NotificationBanner(m, l, onDismiss = { banner = null }) } }

        insp?.let { info ->
            val maxDur = (info.durationSeconds ?: 10.0).toFloat().coerceAtLeast(1f)
            item {
                FetchCard {
                    previewBytes?.let { bytes ->
                        val bmp = remember(bytes) { BitmapFactory.decodeByteArray(bytes, 0, bytes.size) }
                        if (bmp != null) {
                            Image(
                                bitmap = bmp.asImageBitmap(),
                                contentDescription = "Frame preview",
                                contentScale = ContentScale.Crop,
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(175.dp)
                                    .clip(RoundedCornerShape(8.dp)),
                            )
                            Spacer(Modifier.height(10.dp))
                        }
                    }

                    Text(
                        text = "Range: ${formatDuration(startSec)} → ${formatDuration(endSec)} (Clip: ${formatDuration(endSec - startSec)})",
                        color = c.textPrimary,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    RangeSlider(
                        value = startSec..endSec,
                        onValueChange = { range ->
                            startSec = range.start
                            endSec = maxOf(range.start + 0.5f, range.endInclusive).coerceAtMost(maxDur)
                        },
                        onValueChangeFinished = {
                            sourceUri?.let { loadFrame(it, startSec.toDouble()) }
                        },
                        valueRange = 0f..maxDur,
                    )

                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        FetchSecondaryButton(
                            text = "Preview Start",
                            onClick = { sourceUri?.let { loadFrame(it, startSec.toDouble()) } },
                            modifier = Modifier.weight(1f),
                        )
                        FetchSecondaryButton(
                            text = "Preview End",
                            onClick = { sourceUri?.let { loadFrame(it, endSec.toDouble()) } },
                            modifier = Modifier.weight(1f),
                        )
                    }

                    Spacer(Modifier.height(10.dp))
                    Text("Output Format", color = c.textSecondary, fontSize = 12.sp)
                    Spacer(Modifier.height(4.dp))
                    val fmts = listOf("same", "mp4", "mkv", "mov")
                    SegmentedToggle(listOf("Same", "MP4", "MKV", "MOV"), formatIdx, onSelect = { formatIdx = it })

                    Spacer(Modifier.height(8.dp))
                    Text("Quality", color = c.textSecondary, fontSize = 12.sp)
                    Spacer(Modifier.height(4.dp))
                    val quals = listOf("copy", "high", "medium")
                    SegmentedToggle(listOf("Stream Copy", "High", "Balanced"), qualityIdx, onSelect = { qualityIdx = it })

                    Spacer(Modifier.height(12.dp))
                    FetchPrimaryButton(
                        text = if (isRunning) "Trimming..." else "Export Trimmed Clip",
                        enabled = !isRunning && sourceUri != null,
                        onClick = {
                            isRunning = true
                            progress = 0f
                            banner = null
                            scope.launch {
                                try {
                                    FetchApplication.awaitEngineReady()
                                    val res = withContext(Dispatchers.IO) {
                                        MediaToolsEngine.trimVideo(
                                            context = context,
                                            sourceUri = sourceUri!!,
                                            startSec = startSec.toDouble(),
                                            endSec = endSec.toDouble(),
                                            targetFormat = fmts[formatIdx],
                                            qualityMode = quals[qualityIdx],
                                            outputTreeUri = settings.defaultTreeUri.takeIf { it.isNotBlank() },
                                            onProgress = { progress = it / 100f },
                                        )
                                    }
                                    saved = res
                                    banner = "Saved trimmed clip: ${res.fileName}" to "success"
                                } catch (e: Exception) {
                                    banner = (e.message ?: "Trimming failed.") to "error"
                                } finally {
                                    isRunning = false
                                }
                            }
                        },
                        modifier = Modifier.fillMaxWidth(),
                    )
                    if (isRunning) {
                        Spacer(Modifier.height(8.dp))
                        LinearProgressIndicator(progress = { progress }, modifier = Modifier.fillMaxWidth(), color = c.accent)
                    }
                    saved?.let { s ->
                        Spacer(Modifier.height(8.dp))
                        FetchSecondaryButton(
                            text = "Open Trimmed Video",
                            onClick = { AndroidFileOpener.openMediaUri(context, s.uri, s.fileName) },
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
            }
        }
    }
}

// ------------------------------------------------------------------
// 5. Video Compressor
// ------------------------------------------------------------------
@Composable
private fun CompressorTool(settings: AppSettings) {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    val uris = remember { mutableStateListOf<Uri>() }
    val inspections = remember { mutableStateListOf<MediaInspection>() }
    var presetIdx by remember { mutableIntStateOf(1) } // Balanced default
    var maxResIdx by remember { mutableIntStateOf(0) } // Original, 1080p, 720p, 480p
    var customKbpsText by remember { mutableStateOf("2000") }
    var isRunning by remember { mutableStateOf(false) }
    var progress by remember { mutableStateOf(0f) }
    var comparison by remember { mutableStateOf<Triple<SavedMediaResult, MediaInspection, MediaInspection>?>(null) }
    var banner by remember { mutableStateOf<Pair<String, String>?>(null) }

    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { chosen ->
        if (chosen.isNotEmpty()) {
            uris.clear()
            uris.addAll(chosen)
            scope.launch {
                val list = withContext(Dispatchers.IO) { chosen.map { MediaToolsEngine.inspectUri(context, it) } }
                inspections.clear()
                inspections.addAll(list)
                comparison = null
            }
        }
    }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            FetchCard {
                FetchPrimaryButton(
                    text = if (uris.isEmpty()) "Select Video(s) to Compress" else "${uris.size} video(s) selected (Change)",
                    onClick = { picker.launch(arrayOf("video/*")) },
                    modifier = Modifier.fillMaxWidth(),
                )
                inspections.firstOrNull()?.let { b ->
                    Spacer(Modifier.height(8.dp))
                    Text(
                        text = "${b.fileName} · Original: ${formatBytes(b.fileSizeBytes)} · ${b.resolutionDisplay} · ${b.bitrateDisplay}",
                        color = c.textSecondary,
                        fontSize = 12.sp,
                    )
                }
            }
        }

        item {
            FetchCard {
                Text("Compression Preset", color = c.textPrimary, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(6.dp))
                val presets = MediaToolsEngine.compressionPresets
                SegmentedToggle(
                    options = presets.map { it.label },
                    selectedIndex = presetIdx,
                    onSelect = { presetIdx = it },
                )
                Spacer(Modifier.height(4.dp))
                Text(presets[presetIdx].description, color = c.textMuted, fontSize = 11.sp)

                Spacer(Modifier.height(10.dp))
                Text("Maximum Output Resolution", color = c.textSecondary, fontSize = 12.sp)
                Spacer(Modifier.height(4.dp))
                val maxHeights = listOf(null, 1080, 720, 480)
                SegmentedToggle(listOf("Original", "1080p", "720p", "480p"), maxResIdx, onSelect = { maxResIdx = it })

                if (presets[presetIdx].id == "custom") {
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = customKbpsText,
                        onValueChange = { customKbpsText = it },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                        label = { Text("Target video bitrate (kbps)") },
                    )
                    inspections.firstOrNull()?.let { first ->
                        val est = MediaToolsEngine.estimateCompressedBytes(
                            first.durationSeconds,
                            customKbpsText.toIntOrNull(),
                            128,
                        )
                        if (est != null) {
                            Spacer(Modifier.height(4.dp))
                            Text(
                                text = "Approximate bitrate-based estimate: ${formatBytes(est, approximate = true)} (actual size depends on motion & complexity)",
                                color = c.textMuted,
                                fontSize = 11.sp,
                            )
                        }
                    }
                }

                Spacer(Modifier.height(12.dp))
                FetchPrimaryButton(
                    text = if (isRunning) "Compressing..." else "Compress Video(s)",
                    enabled = !isRunning && uris.isNotEmpty(),
                    onClick = {
                        isRunning = true
                        progress = 0f
                        banner = null
                        scope.launch {
                            try {
                                FetchApplication.awaitEngineReady()
                                var lastTriple: Triple<SavedMediaResult, MediaInspection, MediaInspection>? = null
                                val total = uris.size
                                for ((idx, u) in uris.withIndex()) {
                                    lastTriple = withContext(Dispatchers.IO) {
                                        MediaToolsEngine.compressVideo(
                                            context = context,
                                            sourceUri = u,
                                            presetId = presets[presetIdx].id,
                                            maxHeight = maxHeights[maxResIdx],
                                            customVideoKbps = customKbpsText.toIntOrNull(),
                                            outputTreeUri = settings.defaultTreeUri.takeIf { it.isNotBlank() },
                                            onProgress = { pct -> progress = (idx + pct / 100f) / total.toFloat() },
                                        )
                                    }
                                }
                                comparison = lastTriple
                                banner = "Compression finished for $total video(s)." to "success"
                                if (settings.notificationsEnabled && lastTriple != null) {
                                    NotificationHelper.notifyEvent(
                                        context,
                                        "comp_${System.currentTimeMillis()}",
                                        "Compression finished",
                                        lastTriple.first.fileName,
                                        "success",
                                        lastTriple.first.uri,
                                    )
                                }
                            } catch (e: Exception) {
                                banner = (e.message ?: "Compression failed.") to "error"
                            } finally {
                                isRunning = false
                            }
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                )
                if (isRunning) {
                    Spacer(Modifier.height(8.dp))
                    LinearProgressIndicator(progress = { progress }, modifier = Modifier.fillMaxWidth(), color = c.accent)
                }
            }
        }

        banner?.let { (m, l) -> item { NotificationBanner(m, l, onDismiss = { banner = null }) } }

        comparison?.let { (savedRes, before, after) ->
            item {
                FetchCard {
                    Text("Before vs After Comparison", color = c.textPrimary, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                    Spacer(Modifier.height(6.dp))
                    InfoPairRow("Original Size", formatBytes(before.fileSizeBytes))
                    InfoPairRow("Compressed Size", formatBytes(savedRes.sizeBytes))
                    if (before.fileSizeBytes > 0) {
                        val deltaPct = ((before.fileSizeBytes - savedRes.sizeBytes) * 100.0 / before.fileSizeBytes)
                        InfoPairRow("Size Change", "${"%.1f".format(deltaPct)}% smaller")
                    }
                    InfoPairRow("Resolution", "${before.resolutionDisplay} → ${after.resolutionDisplay}")
                    InfoPairRow("Bitrate", "${before.bitrateDisplay} → ${after.bitrateDisplay}")
                    Spacer(Modifier.height(8.dp))
                    FetchSecondaryButton(
                        text = "Preview Output",
                        onClick = { AndroidFileOpener.openMediaUri(context, savedRes.uri, savedRes.fileName) },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        }
    }
}

// ------------------------------------------------------------------
// 6. Duplicate Detector
// ------------------------------------------------------------------
@Composable
private fun DuplicatesTool() {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    var scanTreeUri by remember { mutableStateOf<Uri?>(null) }
    var folderLabel by remember { mutableStateOf("Downloads (MediaStore)") }
    var includeMediaContent by remember { mutableStateOf(false) }
    var isScanning by remember { mutableStateOf(false) }
    var statusText by remember { mutableStateOf("") }
    val groups = remember { mutableStateListOf<DuplicateGroup>() }
    var pendingDelete by remember { mutableStateOf<ScannedMediaItem?>(null) }
    var banner by remember { mutableStateOf<Pair<String, String>?>(null) }

    val folderPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION,
                )
            }
            scanTreeUri = uri
            folderLabel = DocumentFile.fromTreeUri(context, uri)?.name ?: "Selected Folder"
        }
    }

    pendingDelete?.let { item ->
        AlertDialog(
            onDismissRequest = { pendingDelete = null },
            title = { Text("Delete Duplicate File?") },
            text = { Text("Permanently delete \"${item.name}\" (${formatBytes(item.sizeBytes)}) from ${item.displayLocation}?") },
            confirmButton = {
                TextButton(
                    onClick = {
                        pendingDelete = null
                        scope.launch(Dispatchers.IO) {
                            val uri = Uri.parse(item.uri)
                            val deleted = runCatching {
                                DocumentFile.fromSingleUri(context, uri)?.delete() == true ||
                                    DocumentsContract.deleteDocument(context.contentResolver, uri) ||
                                    context.contentResolver.delete(uri, null, null) > 0
                            }.getOrDefault(false)
                            withContext(Dispatchers.Main) {
                                if (deleted) {
                                    for (i in groups.indices.reversed()) {
                                        val remaining = groups[i].items.filter { it.uri != item.uri }
                                        if (remaining.size < 2) groups.removeAt(i)
                                        else groups[i] = groups[i].copy(items = remaining)
                                    }
                                    banner = "Deleted ${item.name}." to "success"
                                } else {
                                    banner = "Could not delete ${item.name} (permission or read-only provider)." to "error"
                                }
                            }
                        }
                    }
                ) { Text("Delete", color = c.error) }
            },
            dismissButton = {
                TextButton(onClick = { pendingDelete = null }) { Text("Cancel") }
            },
        )
    }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            FetchCard {
                Text("Scan Scope: $folderLabel", color = c.textPrimary, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(6.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FetchSecondaryButton(
                        text = "Pick Folder",
                        onClick = { folderPicker.launch(null) },
                        modifier = Modifier.weight(1f),
                    )
                    FetchSecondaryButton(
                        text = "Use Downloads",
                        onClick = {
                            scanTreeUri = null
                            folderLabel = "Downloads (MediaStore)"
                        },
                        modifier = Modifier.weight(1f),
                    )
                }
                Spacer(Modifier.height(8.dp))
                Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text("Also compare decoded media stream hash (FFmpeg)", color = c.textSecondary, fontSize = 12.sp, modifier = Modifier.weight(1f))
                    Switch(checked = includeMediaContent, onCheckedChange = { includeMediaContent = it })
                }
                Spacer(Modifier.height(8.dp))
                FetchPrimaryButton(
                    text = if (isScanning) "Scanning..." else "Scan for Duplicates",
                    enabled = !isScanning,
                    onClick = {
                        isScanning = true
                        groups.clear()
                        banner = null
                        scope.launch {
                            FetchApplication.awaitEngineReady()
                            val found = withContext(Dispatchers.IO) {
                                DuplicateDetector.scanTreeUri(context, scanTreeUri, includeMediaContent) { st ->
                                    statusText = st
                                }
                            }
                            groups.addAll(found)
                            isScanning = false
                            banner = if (found.isEmpty()) "No duplicate media files found." to "success"
                            else "Found ${found.size} duplicate group(s)." to "info"
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                )
                if (isScanning && statusText.isNotBlank()) {
                    Spacer(Modifier.height(6.dp))
                    Text(statusText, color = c.textMuted, fontSize = 11.sp)
                }
            }
        }

        banner?.let { (m, l) -> item { NotificationBanner(m, l, onDismiss = { banner = null }) } }

        items(groups) { grp ->
            FetchCard {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        text = if (grp.matchKind == "exact") "Exact File Match" else "Identical Media Stream",
                        color = c.textPrimary,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.SemiBold,
                        modifier = Modifier.weight(1f),
                    )
                    FetchBadge(text = formatBytes(grp.fileSizeBytes), accent = true)
                }
                Spacer(Modifier.height(8.dp))
                grp.items.forEach { fileItem ->
                    FetchSurface(modifier = Modifier.padding(vertical = 3.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(fileItem.name, color = c.textPrimary, fontSize = 12.sp, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text(fileItem.displayLocation, color = c.textMuted, fontSize = 11.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            }
                            FetchSecondaryButton(
                                text = "Open",
                                onClick = { AndroidFileOpener.openMediaUri(context, fileItem.uri, fileItem.name) },
                            )
                            Spacer(Modifier.width(6.dp))
                            FetchSecondaryButton(
                                text = "Delete",
                                isDanger = true,
                                onClick = { pendingDelete = fileItem },
                            )
                        }
                    }
                }
            }
        }
    }
}
