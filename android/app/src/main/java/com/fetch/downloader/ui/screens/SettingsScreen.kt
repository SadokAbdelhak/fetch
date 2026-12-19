package com.fetch.downloader.ui.screens

import android.content.Intent
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.documentfile.provider.DocumentFile
import com.fetch.downloader.BuildConfig
import com.fetch.downloader.core.data.SettingsRepository
import com.fetch.downloader.core.model.AppSettings
import com.fetch.downloader.core.model.PlatformId
import com.fetch.downloader.core.files.SmartNamer
import com.fetch.downloader.core.media.MediaEngine
import com.fetch.downloader.ui.components.FetchBadge
import com.fetch.downloader.ui.components.FetchCard
import com.fetch.downloader.ui.components.FetchPrimaryButton
import com.fetch.downloader.ui.components.FetchSecondaryButton
import com.fetch.downloader.ui.components.FetchSurface
import com.fetch.downloader.ui.components.NotificationBanner
import com.fetch.downloader.ui.components.PlatformIcon
import com.fetch.downloader.ui.components.SegmentedToggle
import com.fetch.downloader.ui.theme.FetchThemes
import com.fetch.downloader.ui.theme.LocalFetchColors
import com.yausername.youtubedl_android.YoutubeDL
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SettingsScreen(
    settings: AppSettings,
) {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val repo = remember(context) { SettingsRepository(context) }
    val engine = remember(context) { MediaEngine(context) }

    var pendingPlatformPicker by remember { mutableStateOf<PlatformId?>(null) }
    var templateDraft by remember(settings.namingTemplate) { mutableStateOf(settings.namingTemplate) }
    var customOrgDraft by remember(settings.organizeCustomRule) { mutableStateOf(settings.organizeCustomRule) }
    var updatingYtDlp by remember { mutableStateOf(false) }
    var banner by remember { mutableStateOf<Pair<String, String>?>(null) }

    val ytdlpVersion = remember {
        runCatching { YoutubeDL.getInstance().version(context) }.getOrNull() ?: "Embedded"
    }

    val folderPicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocumentTree()
    ) { uri: Uri? ->
        val targetPlatform = pendingPlatformPicker
        pendingPlatformPicker = null
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION,
                )
            }
            val label = DocumentFile.fromTreeUri(context, uri)?.name ?: "Custom Folder"
            scope.launch {
                if (targetPlatform == null) {
                    repo.update { it.copy(defaultTreeUri = uri.toString(), defaultFolderLabel = label) }
                } else {
                    repo.setPlatformFolder(targetPlatform, uri.toString(), label)
                }
            }
        }
    }

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(c.bgApp),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Text(
                text = "Settings",
                color = c.textPrimary,
                style = MaterialTheme.typography.titleLarge,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                text = "Themes, storage folders, naming rules, and engine updates",
                color = c.textMuted,
                style = MaterialTheme.typography.bodySmall,
            )
        }

        banner?.let { (msg, lvl) ->
            item { NotificationBanner(message = msg, level = lvl, onDismiss = { banner = null }) }
        }

        // 1. Themes
        item {
            FetchCard {
                Text("Themes", color = c.textPrimary, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                Text("Changes apply instantly across every screen", color = c.textMuted, fontSize = 12.sp)
                Spacer(Modifier.height(10.dp))

                FetchThemes.all.forEach { palette ->
                    val selected = settings.themeId == palette.id
                    Surface(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 3.dp)
                            .clickable {
                                scope.launch { repo.update { it.copy(themeId = palette.id) } }
                            },
                        shape = RoundedCornerShape(8.dp),
                        color = if (selected) c.accentSoft else c.bgSurface,
                        border = BorderStroke(1.dp, if (selected) c.accent else c.border),
                    ) {
                        Row(
                            modifier = Modifier.padding(10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                Box(
                                    modifier = Modifier
                                        .size(18.dp)
                                        .clip(CircleShape)
                                        .background(palette.bgApp)
                                        .border(1.dp, palette.borderStrong, CircleShape)
                                )
                                Box(
                                    modifier = Modifier
                                        .size(18.dp)
                                        .clip(CircleShape)
                                        .background(palette.bgCard)
                                        .border(1.dp, palette.borderStrong, CircleShape)
                                )
                                Box(
                                    modifier = Modifier
                                        .size(18.dp)
                                        .clip(CircleShape)
                                        .background(palette.accent)
                                )
                            }
                            Spacer(Modifier.width(10.dp))
                            Column(modifier = Modifier.weight(1f)) {
                                Text(palette.name, color = c.textPrimary, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                                Text(palette.subtitle, color = c.textMuted, fontSize = 11.sp)
                            }
                            if (selected) FetchBadge(text = "Active", accent = true)
                        }
                    }
                }
            }
        }

        // 2. Preferences
        item {
            FetchCard {
                Text("Download Preferences", color = c.textPrimary, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(10.dp))

                Text("Default Video Quality", color = c.textSecondary, fontSize = 12.sp)
                Spacer(Modifier.height(4.dp))
                val qualities = listOf("2160p", "1440p", "1080p", "720p", "480p")
                SegmentedToggle(
                    options = listOf("4K", "1440p", "1080p", "720p", "480p"),
                    selectedIndex = qualities.indexOf(settings.defaultVideoQuality).coerceAtLeast(2),
                    onSelect = { idx ->
                        scope.launch { repo.update { it.copy(defaultVideoQuality = qualities[idx]) } }
                    },
                )

                Spacer(Modifier.height(10.dp))
                Text("Default File Format", color = c.textSecondary, fontSize = 12.sp)
                Spacer(Modifier.height(4.dp))
                val formats = listOf("mp4", "webm", "m4a", "mp3")
                SegmentedToggle(
                    options = listOf("MP4", "WebM", "M4A", "MP3"),
                    selectedIndex = formats.indexOf(settings.defaultFileFormat).coerceAtLeast(0),
                    onSelect = { idx ->
                        scope.launch { repo.update { it.copy(defaultFileFormat = formats[idx]) } }
                    },
                )

                Spacer(Modifier.height(10.dp))
                SettingToggleRow(
                    title = "Open downloads folder after completion",
                    subtitle = "Automatically launch Android Downloads viewer after finishing",
                    checked = settings.autoOpenFolder,
                    onCheckedChange = { v -> scope.launch { repo.update { it.copy(autoOpenFolder = v) } } },
                )
                SettingToggleRow(
                    title = "Clipboard URL detection",
                    subtitle = "Suggest analyzing supported URLs copied to clipboard",
                    checked = settings.clipboardMonitoringEnabled,
                    onCheckedChange = { v -> scope.launch { repo.update { it.copy(clipboardMonitoringEnabled = v) } } },
                )
                SettingToggleRow(
                    title = "Download & tool notifications",
                    subtitle = "Show status notifications when tasks complete or fail",
                    checked = settings.notificationsEnabled,
                    onCheckedChange = { v -> scope.launch { repo.update { it.copy(notificationsEnabled = v) } } },
                )
            }
        }

        // 3. Storage, Custom Folders & Smart Organization
        item {
            FetchCard {
                Text("Storage & Organization", color = c.textPrimary, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(8.dp))

                FetchSurface {
                    Text("Default Download Location", color = c.textPrimary, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                    Text(
                        text = settings.defaultFolderLabel.ifBlank { "Downloads/FETCH" },
                        color = c.textSecondary,
                        fontSize = 12.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Spacer(Modifier.height(6.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        FetchSecondaryButton(
                            text = "Choose Folder",
                            onClick = {
                                pendingPlatformPicker = null
                                folderPicker.launch(null)
                            },
                            modifier = Modifier.weight(1f),
                        )
                        FetchSecondaryButton(
                            text = "Restore Default",
                            onClick = {
                                scope.launch {
                                    repo.update { it.copy(defaultTreeUri = "", defaultFolderLabel = "Downloads/FETCH") }
                                }
                            },
                            modifier = Modifier.weight(1f),
                        )
                    }
                }

                Spacer(Modifier.height(10.dp))
                Text("Per-Platform Folder Overrides", color = c.textSecondary, fontSize = 12.sp, fontWeight = FontWeight.Medium)
                Spacer(Modifier.height(6.dp))

                PlatformId.entries.forEach { p ->
                    val label = settings.platformFolderLabels[p.id] ?: "Default"
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        PlatformIcon(platform = p, size = 20.dp)
                        Spacer(Modifier.width(8.dp))
                        Column(modifier = Modifier.weight(1f)) {
                            Text(p.displayName, color = c.textPrimary, fontSize = 12.sp, fontWeight = FontWeight.Medium)
                            Text(label, color = c.textMuted, fontSize = 11.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                        FetchSecondaryButton(
                            text = "Set",
                            onClick = {
                                pendingPlatformPicker = p
                                folderPicker.launch(null)
                            },
                        )
                        if (settings.platformTreeUris.containsKey(p.id)) {
                            Spacer(Modifier.width(4.dp))
                            FetchSecondaryButton(
                                text = "Reset",
                                onClick = {
                                    scope.launch { repo.setPlatformFolder(p, "", "") }
                                },
                            )
                        }
                    }
                }

                Spacer(Modifier.height(10.dp))
                SettingToggleRow(
                    title = "Smart file naming templates",
                    subtitle = "Automatically format saved filenames using metadata tokens",
                    checked = settings.smartNamingEnabled,
                    onCheckedChange = { v -> scope.launch { repo.update { it.copy(smartNamingEnabled = v) } } },
                )

                if (settings.smartNamingEnabled) {
                    OutlinedTextField(
                        value = templateDraft,
                        onValueChange = {
                            templateDraft = it
                            scope.launch { repo.update { s -> s.copy(namingTemplate = it) } }
                        },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                        label = { Text("Naming template") },
                    )
                    Spacer(Modifier.height(6.dp))
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        SmartNamer.tokens.forEach { tok ->
                            Surface(
                                modifier = Modifier.clickable {
                                    val next = if (templateDraft.isBlank()) tok else "${templateDraft}_$tok"
                                    templateDraft = next
                                    scope.launch { repo.update { s -> s.copy(namingTemplate = next) } }
                                },
                                shape = RoundedCornerShape(6.dp),
                                color = c.bgElevated,
                                border = BorderStroke(1.dp, c.border),
                            ) {
                                Text(tok, color = c.textSecondary, fontSize = 11.sp, modifier = Modifier.padding(horizontal = 7.dp, vertical = 4.dp))
                            }
                        }
                    }
                    Spacer(Modifier.height(6.dp))
                    Text(
                        text = "Preview: ${SmartNamer.previewFilename(template = templateDraft, title = "Demo Video", creator = "ChannelName", platform = "YouTube", uploadDate = "2026-04-01", resolution = "1080p", fileFormat = "mp4")}",
                        color = c.textMuted,
                        fontSize = 11.sp,
                    )
                }

                Spacer(Modifier.height(8.dp))
                SettingToggleRow(
                    title = "Auto-organize into subfolders",
                    subtitle = "Group downloads by platform, creator, media type, date, or custom path",
                    checked = settings.autoOrganizeEnabled,
                    onCheckedChange = { v -> scope.launch { repo.update { it.copy(autoOrganizeEnabled = v) } } },
                )

                if (settings.autoOrganizeEnabled) {
                    val modes = listOf("platform", "creator", "media_type", "download_date", "custom")
                    SegmentedToggle(
                        options = listOf("Platform", "Creator", "Type", "Date", "Custom"),
                        selectedIndex = modes.indexOf(settings.organizeMode).coerceAtLeast(0),
                        onSelect = { idx ->
                            scope.launch { repo.update { it.copy(organizeMode = modes[idx]) } }
                        },
                    )
                    if (settings.organizeMode == "custom") {
                        Spacer(Modifier.height(6.dp))
                        OutlinedTextField(
                            value = customOrgDraft,
                            onValueChange = {
                                customOrgDraft = it
                                scope.launch { repo.update { s -> s.copy(organizeCustomRule = it) } }
                            },
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = true,
                            label = { Text("Custom subfolder rule") },
                            placeholder = { Text("{platform}/{creator}") },
                        )
                    }
                }
            }
        }

        // 4. Engine Updates & About
        item {
            FetchCard {
                Text("Updates & About", color = c.textPrimary, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(8.dp))
                Text("FETCH Mobile · v${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})", color = c.textSecondary, fontSize = 13.sp)
                Text("Extraction backend: yt-dlp ($ytdlpVersion) + embedded FFmpeg/FFprobe", color = c.textMuted, fontSize = 12.sp)
                Spacer(Modifier.height(10.dp))
                FetchPrimaryButton(
                    text = if (updatingYtDlp) "Checking for yt-dlp update..." else "Check & Update yt-dlp",
                    enabled = !updatingYtDlp,
                    onClick = {
                        updatingYtDlp = true
                        scope.launch {
                            val result = withContext(Dispatchers.IO) {
                                runCatching { engine.updateYtDlp() }
                            }
                            updatingYtDlp = false
                            banner = result.fold(
                                onSuccess = { st ->
                                    when (st) {
                                        YoutubeDL.UpdateStatus.DONE -> "yt-dlp updated to latest stable release!" to "success"
                                        YoutubeDL.UpdateStatus.ALREADY_UP_TO_DATE -> "yt-dlp is already up to date." to "info"
                                        null -> "Update check finished." to "info"
                                    }
                                },
                                onFailure = { err -> (err.message ?: "yt-dlp update check failed.") to "error" },
                            )
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }
}

@Composable
private fun SettingToggleRow(
    title: String,
    subtitle: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
) {
    val c = LocalFetchColors.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(title, color = c.textPrimary, fontSize = 13.sp, fontWeight = FontWeight.Medium)
            Text(subtitle, color = c.textMuted, fontSize = 11.sp)
        }
        Spacer(Modifier.width(8.dp))
        Switch(checked = checked, onCheckedChange = onCheckedChange)
    }
}
