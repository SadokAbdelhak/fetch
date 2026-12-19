package com.fetch.downloader.ui.screens

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.NotificationsActive
import androidx.compose.material.icons.outlined.NotificationsNone
import androidx.compose.material.icons.outlined.QrCodeScanner
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.Sync
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.fetch.downloader.core.data.SyncPeerEntity
import com.fetch.downloader.core.model.PlatformId
import com.fetch.downloader.core.platform.PlatformDetector
import com.fetch.downloader.core.sync.FetchSyncManager
import com.fetch.downloader.ui.components.FetchBadge
import com.fetch.downloader.ui.components.FetchCard
import com.fetch.downloader.ui.components.FetchPrimaryButton
import com.fetch.downloader.ui.components.FetchSecondaryButton
import com.fetch.downloader.ui.components.FetchSurface
import com.fetch.downloader.ui.components.NotificationBanner
import com.fetch.downloader.ui.components.PlatformIcon
import com.fetch.downloader.ui.theme.LocalFetchColors
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import org.json.JSONArray

@Composable
fun SyncScreen(
    initialSendUrl: String? = null,
    onAnalyzeUrl: (PlatformId?, String) -> Unit,
) {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val clipboard = LocalClipboardManager.current

    val identity by FetchSyncManager.identityState.collectAsState()
    val connectionStatus by FetchSyncManager.connectionStatus.collectAsState()
    val pairingSession by FetchSyncManager.pairingSession.collectAsState()
    val pendingAuth by FetchSyncManager.pendingAuthRequest.collectAsState()
    val banner by FetchSyncManager.statusBanner.collectAsState()
    val peerTelemetry by FetchSyncManager.peerTelemetry.collectAsState()
    val remoteClipboard by FetchSyncManager.remoteClipboard.collectAsState()

    val peers by FetchSyncManager.observePeers(context).collectAsState(initial = emptyList())
    val inbox by FetchSyncManager.observeInbox(context).collectAsState(initial = emptyList())
    val history by FetchSyncManager.observeHistory(context).collectAsState(initial = emptyList())

    var joinInput by remember { mutableStateOf("") }
    var sendUrlsText by remember(initialSendUrl) { mutableStateOf(initialSendUrl.orEmpty()) }
    var selectedPeerId by remember(peers) { mutableStateOf(peers.firstOrNull()?.deviceId) }
    var peerDropdownExpanded by remember { mutableStateOf(false) }

    var renameSelfDialog by remember { mutableStateOf(false) }
    var renameSelfDraft by remember { mutableStateOf("") }
    var renamePeerTarget by remember { mutableStateOf<SyncPeerEntity?>(null) }
    var renamePeerDraft by remember { mutableStateOf("") }
    var showRelayConfig by remember { mutableStateOf(false) }
    var relayDraft by remember(identity?.relayUrl) { mutableStateOf(identity?.relayUrl.orEmpty()) }

    val qrScannerLauncher = rememberLauncherForActivityResult(ScanContract()) { result ->
        val contents = result.contents?.trim()
        if (!contents.isNullOrBlank()) {
            FetchSyncManager.joinPairing(contents)
        }
    }

    if (renameSelfDialog) {
        AlertDialog(
            onDismissRequest = { renameSelfDialog = false },
            title = { Text("Rename This Device") },
            text = {
                OutlinedTextField(
                    value = renameSelfDraft,
                    onValueChange = { renameSelfDraft = it },
                    singleLine = true,
                    label = { Text("Device Name") },
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        renameSelfDialog = false
                        FetchSyncManager.renameSelf(renameSelfDraft)
                    }
                ) { Text("Save") }
            },
            dismissButton = { TextButton(onClick = { renameSelfDialog = false }) { Text("Cancel") } },
        )
    }

    renamePeerTarget?.let { target ->
        AlertDialog(
            onDismissRequest = { renamePeerTarget = null },
            title = { Text("Rename Connected Device") },
            text = {
                OutlinedTextField(
                    value = renamePeerDraft,
                    onValueChange = { renamePeerDraft = it },
                    singleLine = true,
                    label = { Text("Display Name") },
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        renamePeerTarget = null
                        FetchSyncManager.renamePeer(target.deviceId, renamePeerDraft)
                    }
                ) { Text("Save") }
            },
            dismissButton = { TextButton(onClick = { renamePeerTarget = null }) { Text("Cancel") } },
        )
    }

    val activePeer = peers.firstOrNull { it.deviceId == selectedPeerId } ?: peers.firstOrNull()

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(c.bgApp),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        // Header & Connection Status
        item {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(Icons.Outlined.Sync, contentDescription = null, tint = c.accent, modifier = Modifier.size(22.dp))
                Spacer(Modifier.width(8.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "FETCH Sync",
                        color = c.textPrimary,
                        style = MaterialTheme.typography.titleLarge,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        text = connectionStatus,
                        color = c.textMuted,
                        fontSize = 11.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                IconButton(onClick = { FetchSyncManager.syncNowAsync() }) {
                    Icon(Icons.Outlined.Refresh, contentDescription = "Sync now", tint = c.textSecondary)
                }
            }

            Spacer(Modifier.height(6.dp))
            FetchSurface(contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = identity?.deviceName ?: "Android Device",
                            color = c.textPrimary,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Text(
                            text = "E2EE P-256 + AES-GCM",
                            color = c.textMuted,
                            fontSize = 11.sp,
                        )
                    }
                    FetchSecondaryButton(
                        text = "Rename",
                        onClick = {
                            renameSelfDraft = identity?.deviceName.orEmpty()
                            renameSelfDialog = true
                        },
                    )
                }
            }
        }

        banner?.let { (msg, level) ->
            item {
                NotificationBanner(
                    message = msg,
                    level = level,
                    onDismiss = { FetchSyncManager.dismissStatusBanner() },
                )
            }
        }

        // Explicit Authorization Prompt Card
        pendingAuth?.let { auth ->
            item {
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(10.dp),
                    color = c.accentSoft,
                    border = BorderStroke(1.dp, c.accent),
                ) {
                    Column(modifier = Modifier.padding(14.dp)) {
                        Text(
                            text = "Authorize Device Pairing",
                            color = c.textPrimary,
                            fontSize = 14.sp,
                            fontWeight = FontWeight.Bold,
                        )
                        Spacer(Modifier.height(4.dp))
                        Text(
                            text = "'${auth.joinerName}' (${auth.joinerPlatform.replaceFirstChar { it.uppercase() }}) wants to pair using code ${auth.pairCode}.",
                            color = c.textSecondary,
                            fontSize = 12.sp,
                        )
                        Spacer(Modifier.height(10.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            FetchPrimaryButton(
                                text = "Approve",
                                onClick = { FetchSyncManager.respondToAuth(auth, true) },
                                modifier = Modifier.weight(1f),
                            )
                            FetchSecondaryButton(
                                text = "Decline",
                                isDanger = true,
                                onClick = { FetchSyncManager.respondToAuth(auth, false) },
                                modifier = Modifier.weight(1f),
                            )
                        }
                    }
                }
            }
        }

        // Pair New Device
        item {
            FetchCard {
                Text("Pair New Device", color = c.textPrimary, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                Text(
                    text = "Scan the QR code on your PC or pair using a 6-character code",
                    color = c.textMuted,
                    fontSize = 12.sp,
                )
                Spacer(Modifier.height(10.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    FetchPrimaryButton(
                        text = "Scan QR Code",
                        onClick = {
                            val opts = ScanOptions().apply {
                                setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                                setPrompt("Scan FETCH Sync QR code from your PC")
                                setBeepEnabled(false)
                                setOrientationLocked(false)
                            }
                            qrScannerLauncher.launch(opts)
                        },
                        modifier = Modifier.weight(1.1f),
                    )
                    FetchSecondaryButton(
                        text = "Generate Code",
                        onClick = { FetchSyncManager.createPairingSession() },
                        modifier = Modifier.weight(1f),
                    )
                }

                pairingSession?.let { sess ->
                    Spacer(Modifier.height(10.dp))
                    FetchSurface {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            sess.qrBitmap?.let { bmp ->
                                Box(
                                    modifier = Modifier
                                        .size(116.dp)
                                        .background(Color.White, RoundedCornerShape(8.dp))
                                        .padding(6.dp),
                                ) {
                                    Image(
                                        bitmap = bmp.asImageBitmap(),
                                        contentDescription = "Pairing QR",
                                        modifier = Modifier.fillMaxSize(),
                                    )
                                }
                                Spacer(Modifier.width(12.dp))
                            }
                            Column(modifier = Modifier.weight(1f)) {
                                Text("Pairing Code", color = c.textMuted, fontSize = 11.sp)
                                Text(
                                    text = sess.pairCode,
                                    color = c.textPrimary,
                                    fontSize = 22.sp,
                                    fontWeight = FontWeight.Bold,
                                    letterSpacing = 3.sp,
                                )
                                Spacer(Modifier.height(6.dp))
                                FetchSecondaryButton(
                                    text = "Copy Code",
                                    onClick = { clipboard.setText(AnnotatedString(sess.pairCode)) },
                                )
                            }
                        }
                    }
                }

                Spacer(Modifier.height(10.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    OutlinedTextField(
                        value = joinInput,
                        onValueChange = { joinInput = it },
                        modifier = Modifier.weight(1f),
                        singleLine = true,
                        label = { Text("Enter PC pairing code") },
                        placeholder = { Text("e.g. K7M9P2") },
                    )
                    FetchPrimaryButton(
                        text = "Connect",
                        onClick = { FetchSyncManager.joinPairing(joinInput) },
                    )
                }
            }
        }

        // Send Links Card
        item {
            FetchCard {
                Text("Send Links", color = c.textPrimary, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(8.dp))

                if (peers.isEmpty()) {
                    Text(
                        text = "Pair a PC first to send supported links directly or via Cloud Relay.",
                        color = c.textMuted,
                        fontSize = 12.sp,
                    )
                } else {
                    Box {
                        Surface(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { peerDropdownExpanded = true },
                            shape = RoundedCornerShape(8.dp),
                            color = c.bgSurface,
                            border = BorderStroke(1.dp, c.border),
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    text = "To: ${activePeer?.displayName ?: "Select device"}",
                                    color = c.textPrimary,
                                    fontSize = 13.sp,
                                    fontWeight = FontWeight.Medium,
                                    modifier = Modifier.weight(1f),
                                )
                                FetchBadge(
                                    text = if (activePeer?.online == true) "Online" else "Offline (Queue)",
                                    accent = activePeer?.online == true,
                                )
                            }
                        }
                        DropdownMenu(
                            expanded = peerDropdownExpanded,
                            onDismissRequest = { peerDropdownExpanded = false },
                        ) {
                            peers.forEach { p ->
                                DropdownMenuItem(
                                    text = { Text("${p.displayName} (${if (p.online) "Online" else "Offline"})") },
                                    onClick = {
                                        selectedPeerId = p.deviceId
                                        peerDropdownExpanded = false
                                    },
                                )
                            }
                        }
                    }

                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = sendUrlsText,
                        onValueChange = { sendUrlsText = it },
                        modifier = Modifier.fillMaxWidth().height(96.dp),
                        label = { Text("URL(s) to send (one per line)") },
                        placeholder = { Text("https://www.youtube.com/watch?v=...") },
                    )
                    Spacer(Modifier.height(8.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        FetchSecondaryButton(
                            text = "Paste",
                            onClick = {
                                val clip = clipboard.getText()?.text?.trim().orEmpty()
                                if (clip.isNotBlank()) {
                                    sendUrlsText = if (sendUrlsText.isBlank()) clip else "$sendUrlsText\n$clip"
                                }
                            },
                            modifier = Modifier.weight(0.8f),
                        )
                        FetchPrimaryButton(
                            text = "Send Links",
                            enabled = activePeer != null && sendUrlsText.isNotBlank(),
                            onClick = {
                                val pid = activePeer?.deviceId ?: return@FetchPrimaryButton
                                FetchSyncManager.sendLinks(pid, sendUrlsText)
                                sendUrlsText = ""
                            },
                            modifier = Modifier.weight(1.3f),
                        )
                    }
                }
            }
        }

        // Connected Devices Dashboard + Active Downloads + Wake-Up Reminder
        item {
            Text(
                text = "Device Dashboard (${peers.size})",
                color = c.textPrimary,
                fontSize = 14.sp,
                fontWeight = FontWeight.SemiBold,
            )
        }
        if (peers.isEmpty()) {
            item {
                FetchCard {
                    Text("No paired devices yet.", color = c.textMuted, fontSize = 12.sp)
                }
            }
        } else {
            items(peers, key = { it.deviceId }) { peer ->
                val telem = peerTelemetry[peer.deviceId]
                FetchCard(contentPadding = PaddingValues(12.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(peer.displayName, color = c.textPrimary, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                            Text(
                                text = buildString {
                                    append(peer.platform.replaceFirstChar { it.uppercase() })
                                    append(" · ")
                                    append(if (peer.online) "Online" else "Offline")
                                    if (peer.lanHost.isNotBlank() && peer.lanPort > 0) {
                                        append(" · LAN ${peer.lanHost}:${peer.lanPort}")
                                    }
                                    if (peer.notifyOnOnline) {
                                        append(" · Wake-up Alert ON")
                                    }
                                },
                                color = c.textMuted,
                                fontSize = 11.sp,
                            )
                        }
                        IconButton(
                            onClick = { FetchSyncManager.setNotifyOnOnline(peer.deviceId, !peer.notifyOnOnline) },
                            modifier = Modifier.size(34.dp),
                        ) {
                            Icon(
                                imageVector = if (peer.notifyOnOnline) {
                                    Icons.Outlined.NotificationsActive
                                } else {
                                    Icons.Outlined.NotificationsNone
                                },
                                contentDescription = "Notify when online",
                                tint = if (peer.notifyOnOnline) c.accent else c.textMuted,
                                modifier = Modifier.size(18.dp),
                            )
                        }
                        IconButton(
                            onClick = {
                                renamePeerTarget = peer
                                renamePeerDraft = peer.displayName
                            },
                            modifier = Modifier.size(34.dp),
                        ) {
                            Icon(Icons.Outlined.Edit, contentDescription = "Rename", tint = c.textSecondary, modifier = Modifier.size(18.dp))
                        }
                        IconButton(
                            onClick = { FetchSyncManager.removePeer(peer.deviceId) },
                            modifier = Modifier.size(34.dp),
                        ) {
                            Icon(Icons.Outlined.DeleteOutline, contentDescription = "Remove", tint = c.error, modifier = Modifier.size(18.dp))
                        }
                    }

                    Spacer(Modifier.height(8.dp))
                    if (telem != null && (telem.downloads.isNotEmpty() || telem.activeCount > 0 || telem.queuedCount > 0)) {
                        Text(
                            text = "Active downloads: ${telem.activeCount} running · ${telem.queuedCount} queued",
                            color = c.textSecondary,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Medium,
                        )
                        Spacer(Modifier.height(4.dp))
                        telem.downloads.take(4).forEach { dl ->
                            val dlPlat = PlatformId.entries.firstOrNull { it.id == dl.platform }
                            Spacer(Modifier.height(4.dp))
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                dlPlat?.let {
                                    PlatformIcon(platform = it, size = 14.dp)
                                    Spacer(Modifier.width(6.dp))
                                }
                                Text(
                                    text = dl.title,
                                    color = c.textPrimary,
                                    fontSize = 11.sp,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.weight(1f),
                                )
                                Spacer(Modifier.width(6.dp))
                                Text(
                                    text = buildString {
                                        append("${dl.percent.toInt()}%")
                                        if (dl.speedText.isNotBlank()) append(" · ${dl.speedText}")
                                        if (dl.etaText.isNotBlank()) append(" · ${dl.etaText}")
                                    },
                                    color = c.textMuted,
                                    fontSize = 10.sp,
                                )
                            }
                            Spacer(Modifier.height(2.dp))
                            LinearProgressIndicator(
                                progress = { (dl.percent / 100f).coerceIn(0f, 1f) },
                                modifier = Modifier.fillMaxWidth().height(4.dp),
                                color = c.accent,
                                trackColor = c.border,
                            )
                        }
                    } else {
                        Text(
                            text = if (peer.online) {
                                "Idle — no active downloads on this device"
                            } else {
                                "Offline — wake-up reminder & offline queue ready"
                            },
                            color = c.textMuted,
                            fontSize = 11.sp,
                        )
                    }
                }
            }
        }

        // Remote Clipboard & Sync Alerts
        item {
            FetchCard {
                Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        text = "Remote Clipboard & Alerts",
                        color = c.textPrimary,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.SemiBold,
                        modifier = Modifier.weight(1f),
                    )
                    FetchSecondaryButton(
                        text = "Push Clipboard",
                        onClick = {
                            val clip = clipboard.getText()?.text?.trim().orEmpty()
                            if (clip.isBlank()) return@FetchSecondaryButton
                            val first = PlatformDetector.extractUrlsFromText(clip).firstOrNull() ?: clip
                            FetchSyncManager.sendClipboardUrl(first, manual = true)
                        },
                    )
                }

                Spacer(Modifier.height(8.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Remote Clipboard", color = c.textPrimary, fontSize = 12.sp, fontWeight = FontWeight.Medium)
                        Text("Sync copied media URLs with online devices", color = c.textMuted, fontSize = 11.sp)
                    }
                    Switch(
                        checked = identity?.remoteClipboardEnabled ?: true,
                        onCheckedChange = { FetchSyncManager.setRemoteClipboardEnabled(it) },
                        colors = SwitchDefaults.colors(checkedTrackColor = c.accent),
                    )
                }

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Remote Download Alerts", color = c.textPrimary, fontSize = 12.sp, fontWeight = FontWeight.Medium)
                        Text("Notify paired devices when downloads finish", color = c.textMuted, fontSize = 11.sp)
                    }
                    Switch(
                        checked = identity?.remoteNotificationsEnabled ?: true,
                        onCheckedChange = { FetchSyncManager.setRemoteNotificationsEnabled(it) },
                        colors = SwitchDefaults.colors(checkedTrackColor = c.accent),
                    )
                }

                remoteClipboard?.let { rc ->
                    Spacer(Modifier.height(8.dp))
                    val plat = PlatformDetector.detectPlatformForUrl(rc.url)
                    FetchSurface {
                        Text(
                            text = "Clipboard from ${rc.fromDeviceName} · ${plat?.displayName ?: "Link"}",
                            color = c.textMuted,
                            fontSize = 11.sp,
                        )
                        Spacer(Modifier.height(2.dp))
                        Text(
                            text = rc.url,
                            color = c.textPrimary,
                            fontSize = 12.sp,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Spacer(Modifier.height(6.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            FetchPrimaryButton(
                                text = "Analyze",
                                onClick = { onAnalyzeUrl(plat, rc.url) },
                                modifier = Modifier.weight(1f),
                            )
                            FetchSecondaryButton(
                                text = "Copy",
                                onClick = { clipboard.setText(AnnotatedString(rc.url)) },
                                modifier = Modifier.weight(1f),
                            )
                        }
                    }
                }
            }
        }

        // Incoming Links
        item {
            Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = "Incoming Links (${inbox.size})",
                    color = c.textPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.weight(1f),
                )
                if (inbox.isNotEmpty()) {
                    FetchSecondaryButton(text = "Dismiss All", onClick = { FetchSyncManager.clearInbox() })
                }
            }
        }
        if (inbox.isEmpty()) {
            item {
                FetchCard {
                    Text(
                        text = "Received links appear here for review — FETCH never auto-downloads them.",
                        color = c.textMuted,
                        fontSize = 12.sp,
                    )
                }
            }
        } else {
            items(inbox, key = { it.id }) { item ->
                val plat = PlatformDetector.detectPlatformForUrl(item.url)
                FetchCard(contentPadding = PaddingValues(12.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        plat?.let {
                            PlatformIcon(platform = it, size = 22.dp)
                            Spacer(Modifier.width(8.dp))
                        }
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = item.url,
                                color = c.textPrimary,
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Medium,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Text(
                                text = "From ${item.fromDeviceName} · ${plat?.displayName ?: "Link"} · ${item.receivedAt}",
                                color = c.textMuted,
                                fontSize = 11.sp,
                            )
                        }
                    }
                    Spacer(Modifier.height(8.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        FetchPrimaryButton(
                            text = "Analyze",
                            onClick = { onAnalyzeUrl(plat, item.url) },
                            modifier = Modifier.weight(1.1f),
                        )
                        FetchSecondaryButton(
                            text = "Copy",
                            onClick = { clipboard.setText(AnnotatedString(item.url)) },
                            modifier = Modifier.weight(0.9f),
                        )
                        FetchSecondaryButton(
                            text = "Dismiss",
                            onClick = { FetchSyncManager.dismissInboxItem(item.id) },
                            modifier = Modifier.weight(0.9f),
                        )
                    }
                }
            }
        }

        // Sync History
        item {
            Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = "Sync History (${history.size})",
                    color = c.textPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.weight(1f),
                )
                if (history.isNotEmpty()) {
                    FetchSecondaryButton(text = "Clear", isDanger = true, onClick = { FetchSyncManager.clearHistory() })
                }
            }
        }
        if (history.isEmpty()) {
            item {
                FetchCard {
                    Text("No sync transfers recorded yet.", color = c.textMuted, fontSize = 12.sp)
                }
            }
        } else {
            items(history, key = { it.transferId }) { entry ->
                val urls = runCatching {
                    val arr = JSONArray(entry.urlsJson)
                    (0 until arr.length()).mapNotNull { i -> arr.optString(i) }
                }.getOrDefault(emptyList())
                val firstUrl = urls.firstOrNull().orEmpty()
                val preview = if (urls.size > 1) "$firstUrl (+${urls.size - 1} more)" else firstUrl

                FetchCard(contentPadding = PaddingValues(12.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = preview,
                                color = c.textPrimary,
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Medium,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Text(
                                text = "${entry.fromDeviceName} -> ${entry.toDeviceName} · ${entry.timestamp} · ${entry.transport.uppercase()}",
                                color = c.textMuted,
                                fontSize = 11.sp,
                            )
                        }
                        Spacer(Modifier.width(6.dp))
                        FetchBadge(
                            text = entry.status.replaceFirstChar { it.uppercase() },
                            accent = entry.status == "delivered",
                        )
                    }
                    Spacer(Modifier.height(6.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        if (entry.direction == "outgoing" && entry.status == "pending") {
                            FetchSecondaryButton(
                                text = "Cancel",
                                isDanger = true,
                                onClick = { FetchSyncManager.cancelTransfer(entry.transferId) },
                            )
                        }
                        FetchSecondaryButton(
                            text = "Remove",
                            onClick = { FetchSyncManager.removeHistoryEntry(entry.transferId) },
                        )
                    }
                }
            }
        }

        // Optional Advanced Relay Configuration (for self-hosting / local testing)
        item {
            FetchCard {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { showRelayConfig = !showRelayConfig },
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = if (showRelayConfig) "Hide Cloud Relay Settings" else "Advanced: Cloud Relay Server",
                        color = c.textSecondary,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                        modifier = Modifier.weight(1f),
                    )
                    FetchBadge(text = if (showRelayConfig) "Open" else "Default")
                }
                if (showRelayConfig) {
                    Spacer(Modifier.height(8.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        OutlinedTextField(
                            value = relayDraft,
                            onValueChange = { relayDraft = it },
                            modifier = Modifier.weight(1f),
                            singleLine = true,
                            label = { Text("Relay URL") },
                        )
                        FetchPrimaryButton(
                            text = "Apply",
                            onClick = { FetchSyncManager.setRelayUrl(relayDraft) },
                        )
                    }
                }
            }
        }
    }
}
