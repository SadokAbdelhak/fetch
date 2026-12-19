package com.fetch.downloader

import android.Manifest
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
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
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Build
import androidx.compose.material.icons.outlined.DownloadForOffline
import androidx.compose.material.icons.outlined.FormatListBulleted
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.outlined.Home
import androidx.compose.material.icons.outlined.Link
import androidx.compose.material.icons.outlined.Menu
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.Sync
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.NavigationDrawerItem
import androidx.compose.material3.NavigationDrawerItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import com.fetch.downloader.core.data.FetchDatabase
import com.fetch.downloader.core.data.SettingsRepository
import com.fetch.downloader.core.model.PlatformId
import com.fetch.downloader.core.notifications.NotificationHelper
import com.fetch.downloader.core.platform.PlatformDetector
import com.fetch.downloader.core.queue.DownloadQueueManager
import com.fetch.downloader.core.sync.FetchSyncManager
import com.fetch.downloader.ui.components.FetchLogoIcon
import com.fetch.downloader.ui.components.FetchPrimaryButton
import com.fetch.downloader.ui.components.FetchSecondaryButton
import com.fetch.downloader.ui.screens.BatchScreen
import com.fetch.downloader.ui.screens.HistoryScreen
import com.fetch.downloader.ui.screens.HomeScreen
import com.fetch.downloader.ui.screens.LinksScreen
import com.fetch.downloader.ui.screens.MediaToolId
import com.fetch.downloader.ui.screens.NotificationsScreen
import com.fetch.downloader.ui.screens.PlatformScreen
import com.fetch.downloader.ui.screens.QueueScreen
import com.fetch.downloader.ui.screens.SettingsScreen
import com.fetch.downloader.ui.screens.SyncScreen
import com.fetch.downloader.ui.screens.ToolsWorkspaceScreen
import com.fetch.downloader.ui.theme.FetchTheme
import com.fetch.downloader.ui.theme.LocalFetchColors
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

sealed class FetchRoute {
    data object Home : FetchRoute()
    data class Platform(val platform: PlatformId, val initialUrl: String? = null) : FetchRoute()
    data object Queue : FetchRoute()
    data class Batch(val initialUrls: String? = null) : FetchRoute()
    data object History : FetchRoute()
    data object Links : FetchRoute()
    data class Sync(val initialSendUrl: String? = null) : FetchRoute()
    data class Tools(val tool: MediaToolId? = null) : FetchRoute()
    data object Settings : FetchRoute()
    data object Notifications : FetchRoute()
}

class MainActivity : ComponentActivity() {
    private val sharedTextState = MutableStateFlow<String?>(null)
    private val clipboardPromptState = MutableStateFlow<Pair<PlatformId, String>?>(null)
    private var lastPromptedClipboardUrl: String? = null

    private val notifPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { /* optional user choice */ }

    override fun onCreate(savedInstanceState: Bundle?) {
        installSplashScreen()
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        handleShareIntent(intent)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED
            ) {
                notifPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }

        setContent {
            val context = LocalContext.current
            val settingsRepo = remember { SettingsRepository(context) }
            val settings by settingsRepo.settingsFlow.collectAsState(
                initial = com.fetch.downloader.core.model.AppSettings()
            )
            val sharedText by sharedTextState.collectAsState()
            val clipboardPrompt by clipboardPromptState.collectAsState()
            val pendingRemoteClip by FetchSyncManager.pendingClipboardWrite.collectAsState()

            androidx.compose.runtime.LaunchedEffect(pendingRemoteClip) {
                val remoteUrl = pendingRemoteClip ?: return@LaunchedEffect
                lastPromptedClipboardUrl = remoteUrl
                runCatching {
                    val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                    cm.setPrimaryClip(android.content.ClipData.newPlainText("FETCH Sync", remoteUrl))
                }
                FetchSyncManager.consumePendingClipboardWrite()
            }

            FetchTheme(themeId = settings.themeId) {
                FetchAppShell(
                    settings = settings,
                    sharedText = sharedText,
                    onConsumeSharedText = { sharedTextState.value = null },
                    clipboardPrompt = if (settings.clipboardMonitoringEnabled) clipboardPrompt else null,
                    onDismissClipboardPrompt = { clipboardPromptState.value = null },
                )
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleShareIntent(intent)
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) {
            checkClipboardForUrl()
        }
    }

    private fun handleShareIntent(intent: Intent?) {
        if (intent?.action == Intent.ACTION_SEND && intent.type == "text/plain") {
            val text = intent.getStringExtra(Intent.EXTRA_TEXT)?.trim()
            if (!text.isNullOrBlank()) {
                sharedTextState.value = text
            }
        }
    }

    private fun checkClipboardForUrl() {
        runCatching {
            val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            val clip = cm.primaryClip ?: return
            if (clip.itemCount == 0) return
            val text = clip.getItemAt(0).coerceToText(this)?.toString()?.trim().orEmpty()
            val firstUrl = PlatformDetector.extractUrlsFromText(text).firstOrNull() ?: return
            val platform = PlatformDetector.detectPlatformForUrl(firstUrl) ?: return
            if (firstUrl != lastPromptedClipboardUrl) {
                lastPromptedClipboardUrl = firstUrl
                clipboardPromptState.value = platform to firstUrl
                FetchSyncManager.sendClipboardUrl(firstUrl, platform.id)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun FetchAppShell(
    settings: com.fetch.downloader.core.model.AppSettings,
    sharedText: String?,
    onConsumeSharedText: () -> Unit,
    clipboardPrompt: Pair<PlatformId, String>?,
    onDismissClipboardPrompt: () -> Unit,
) {
    val c = LocalFetchColors.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val drawerState = rememberDrawerState(initialValue = DrawerValue.Closed)

    val db = remember(context) { FetchDatabase.getInstance(context) }
    val queueItems by DownloadQueueManager.observeQueue(context).collectAsState(initial = emptyList())
    val aggSpeed by DownloadQueueManager.observeAggregateSpeed(context).collectAsState(initial = 0.0)
    val historyItems by db.historyDao().observeAll().collectAsState(initial = emptyList())
    val notifications by NotificationHelper.items.collectAsState()
    val initError by FetchApplication.initError.collectAsState()
    val syncIncoming by FetchSyncManager.incomingBannerItem.collectAsState()
    val syncPendingAuth by FetchSyncManager.pendingAuthRequest.collectAsState()
    val clipboardManager = LocalClipboardManager.current

    var route by remember { mutableStateOf<FetchRoute>(FetchRoute.Home) }

    // Route incoming Share Intent text automatically
    androidx.compose.runtime.LaunchedEffect(sharedText) {
        val raw = sharedText ?: return@LaunchedEffect
        val urls = PlatformDetector.extractUrlsFromText(raw)
        if (urls.size > 1) {
            route = FetchRoute.Batch(urls.joinToString("\n"))
        } else if (urls.size == 1) {
            val u = urls.first()
            val p = PlatformDetector.detectPlatformForUrl(u)
            route = if (p != null) FetchRoute.Platform(p, u) else FetchRoute.Batch(u)
        }
        onConsumeSharedText()
    }

    val unreadCount = notifications.count { !it.read }
    val activeQueueCount = queueItems.count { it.status == "downloading" || it.status == "queued" }

    ModalNavigationDrawer(
        drawerState = drawerState,
        drawerContent = {
            ModalDrawerSheet(
                drawerContainerColor = c.bgSurface,
                drawerContentColor = c.textPrimary,
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .verticalScroll(rememberScrollState())
                        .padding(12.dp),
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        FetchLogoIcon(size = 26.dp)
                        Spacer(Modifier.width(10.dp))
                        Text("FETCH", fontSize = 16.sp, fontWeight = FontWeight.Bold, color = c.textPrimary)
                    }

                    DrawerSectionLabel("HOME")
                    DrawerItem("Home", Icons.Outlined.Home, route is FetchRoute.Home) {
                        route = FetchRoute.Home
                        scope.launch { drawerState.close() }
                    }

                    Spacer(Modifier.height(6.dp))
                    DrawerSectionLabel("DOWNLOADS")
                    DrawerItem(
                        label = if (activeQueueCount > 0) "Download Queue ($activeQueueCount)" else "Download Queue",
                        icon = Icons.Outlined.DownloadForOffline,
                        selected = route is FetchRoute.Queue,
                    ) {
                        route = FetchRoute.Queue
                        scope.launch { drawerState.close() }
                    }
                    DrawerItem("Batch URLs", Icons.Outlined.FormatListBulleted, route is FetchRoute.Batch) {
                        route = FetchRoute.Batch(null)
                        scope.launch { drawerState.close() }
                    }
                    DrawerItem("Download History", Icons.Outlined.History, route is FetchRoute.History) {
                        route = FetchRoute.History
                        scope.launch { drawerState.close() }
                    }
                    DrawerItem("Link History & Checker", Icons.Outlined.Link, route is FetchRoute.Links) {
                        route = FetchRoute.Links
                        scope.launch { drawerState.close() }
                    }
                    DrawerItem("FETCH Sync", Icons.Outlined.Sync, route is FetchRoute.Sync) {
                        route = FetchRoute.Sync(null)
                        scope.launch { drawerState.close() }
                    }

                    Spacer(Modifier.height(6.dp))
                    DrawerSectionLabel("MEDIA TOOLS")
                    MediaToolId.entries.forEach { tool ->
                        DrawerItem(
                            label = tool.title,
                            icon = tool.icon,
                            selected = (route as? FetchRoute.Tools)?.tool == tool,
                        ) {
                            route = FetchRoute.Tools(tool)
                            scope.launch { drawerState.close() }
                        }
                    }

                    Spacer(Modifier.height(6.dp))
                    HorizontalDivider(color = c.border)
                    Spacer(Modifier.height(6.dp))
                    DrawerItem(
                        label = if (unreadCount > 0) "Notifications ($unreadCount)" else "Notifications",
                        icon = Icons.Outlined.Notifications,
                        selected = route is FetchRoute.Notifications,
                    ) {
                        route = FetchRoute.Notifications
                        scope.launch { drawerState.close() }
                    }
                    DrawerItem("Settings & Themes", Icons.Outlined.Settings, route is FetchRoute.Settings) {
                        route = FetchRoute.Settings
                        scope.launch { drawerState.close() }
                    }
                }
            }
        },
    ) {
        Scaffold(
            containerColor = c.bgApp,
            topBar = {
                TopAppBar(
                    colors = TopAppBarDefaults.topAppBarColors(
                        containerColor = c.bgSurface,
                        titleContentColor = c.textPrimary,
                    ),
                    navigationIcon = {
                        IconButton(onClick = { scope.launch { drawerState.open() } }) {
                            Icon(Icons.Outlined.Menu, contentDescription = "Menu", tint = c.textPrimary)
                        }
                    },
                    title = {
                        Text(
                            text = when (val r = route) {
                                is FetchRoute.Home -> "FETCH"
                                is FetchRoute.Platform -> r.platform.displayName
                                is FetchRoute.Queue -> "Queue"
                                is FetchRoute.Batch -> "Batch URLs"
                                is FetchRoute.History -> "History"
                                is FetchRoute.Links -> "Link History"
                                is FetchRoute.Sync -> "FETCH Sync"
                                is FetchRoute.Tools -> r.tool?.title ?: "Media Tools"
                                is FetchRoute.Settings -> "Settings"
                                is FetchRoute.Notifications -> "Notifications"
                            },
                            fontSize = 16.sp,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    },
                    actions = {
                        IconButton(onClick = { route = FetchRoute.Sync(null) }) {
                            Icon(Icons.Outlined.Sync, contentDescription = "FETCH Sync", tint = c.textSecondary)
                        }
                        IconButton(onClick = { route = FetchRoute.Links }) {
                            Icon(Icons.Outlined.Link, contentDescription = "Links", tint = c.textSecondary)
                        }
                        IconButton(onClick = { route = FetchRoute.Batch(null) }) {
                            Icon(Icons.Outlined.FormatListBulleted, contentDescription = "Batch", tint = c.textSecondary)
                        }
                    },
                )
            },
            bottomBar = {
                NavigationBar(
                    containerColor = c.bgSurface,
                    tonalElevation = 0.dp,
                ) {
                    val navColors = NavigationBarItemDefaults.colors(
                        selectedIconColor = c.accent,
                        selectedTextColor = c.accent,
                        indicatorColor = c.accentSoft,
                        unselectedIconColor = c.textMuted,
                        unselectedTextColor = c.textMuted,
                    )
                    NavigationBarItem(
                        selected = route is FetchRoute.Home || route is FetchRoute.Platform,
                        onClick = { route = FetchRoute.Home },
                        icon = { Icon(Icons.Outlined.Home, contentDescription = "Home") },
                        label = { Text("Home", fontSize = 11.sp) },
                        colors = navColors,
                    )
                    NavigationBarItem(
                        selected = route is FetchRoute.Queue || route is FetchRoute.Batch,
                        onClick = { route = FetchRoute.Queue },
                        icon = { Icon(Icons.Outlined.DownloadForOffline, contentDescription = "Queue") },
                        label = {
                            Text(
                                if (activeQueueCount > 0) "Queue ($activeQueueCount)" else "Queue",
                                fontSize = 11.sp,
                            )
                        },
                        colors = navColors,
                    )
                    NavigationBarItem(
                        selected = route is FetchRoute.History,
                        onClick = { route = FetchRoute.History },
                        icon = { Icon(Icons.Outlined.History, contentDescription = "History") },
                        label = { Text("History", fontSize = 11.sp) },
                        colors = navColors,
                    )
                    NavigationBarItem(
                        selected = route is FetchRoute.Tools,
                        onClick = { route = FetchRoute.Tools(null) },
                        icon = { Icon(Icons.Outlined.Build, contentDescription = "Tools") },
                        label = { Text("Tools", fontSize = 11.sp) },
                        colors = navColors,
                    )
                    NavigationBarItem(
                        selected = route is FetchRoute.Settings,
                        onClick = { route = FetchRoute.Settings },
                        icon = { Icon(Icons.Outlined.Settings, contentDescription = "Settings") },
                        label = { Text("Settings", fontSize = 11.sp) },
                        colors = navColors,
                    )
                }
            },
        ) { innerPadding ->
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding),
            ) {
                initError?.let { err ->
                    Surface(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 16.dp, vertical = 6.dp),
                        shape = RoundedCornerShape(8.dp),
                        color = c.errorBg,
                        border = BorderStroke(1.dp, c.error),
                    ) {
                        Text(
                            text = "Engine init error: $err",
                            color = c.error,
                            fontSize = 12.sp,
                            modifier = Modifier.padding(10.dp),
                        )
                    }
                }

                // Subtle Pairing Authorization Prompt
                AnimatedVisibility(visible = syncPendingAuth != null) {
                    syncPendingAuth?.let { auth ->
                        Surface(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 16.dp, vertical = 6.dp),
                            shape = RoundedCornerShape(10.dp),
                            color = c.accentSoft,
                            border = BorderStroke(1.dp, c.accent),
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(
                                        text = "Pair with ${auth.joinerName}?",
                                        color = c.textPrimary,
                                        fontSize = 12.sp,
                                        fontWeight = FontWeight.Bold,
                                    )
                                    Text(
                                        text = "Code ${auth.pairCode} · ${auth.joinerPlatform}",
                                        color = c.textSecondary,
                                        fontSize = 11.sp,
                                    )
                                }
                                FetchPrimaryButton(
                                    text = "Approve",
                                    onClick = { FetchSyncManager.respondToAuth(auth, true) },
                                )
                                Spacer(Modifier.width(4.dp))
                                FetchSecondaryButton(
                                    text = "Decline",
                                    isDanger = true,
                                    onClick = { FetchSyncManager.respondToAuth(auth, false) },
                                )
                            }
                        }
                    }
                }

                // Subtle Incoming FETCH Sync Notification Banner (never auto-downloads!)
                AnimatedVisibility(visible = syncIncoming != null) {
                    syncIncoming?.let { incoming ->
                        val plat = PlatformDetector.detectPlatformForUrl(incoming.url)
                        Surface(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 16.dp, vertical = 6.dp),
                            shape = RoundedCornerShape(10.dp),
                            color = c.bgCard,
                            border = BorderStroke(1.dp, c.accent),
                        ) {
                            Column(modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) {
                                Text(
                                    text = "Received from ${incoming.fromDeviceName} · ${plat?.displayName ?: "Link"}",
                                    color = c.textPrimary,
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.SemiBold,
                                )
                                Text(
                                    text = incoming.url,
                                    color = c.textSecondary,
                                    fontSize = 11.sp,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                Spacer(Modifier.height(6.dp))
                                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    FetchPrimaryButton(
                                        text = "Analyze",
                                        onClick = {
                                            val u = incoming.url
                                            FetchSyncManager.clearIncomingBannerOnly()
                                            route = if (plat != null) {
                                                FetchRoute.Platform(plat, u)
                                            } else {
                                                FetchRoute.Batch(u)
                                            }
                                        },
                                    )
                                    FetchSecondaryButton(
                                        text = "Copy",
                                        onClick = { clipboardManager.setText(AnnotatedString(incoming.url)) },
                                    )
                                    FetchSecondaryButton(
                                        text = "Dismiss",
                                        onClick = { FetchSyncManager.dismissIncomingBanner() },
                                    )
                                }
                            }
                        }
                    }
                }

                // Subtle Clipboard Detection Prompt (never auto-downloads!)
                AnimatedVisibility(visible = clipboardPrompt != null) {
                    clipboardPrompt?.let { (plat, url) ->
                        Surface(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 16.dp, vertical = 6.dp),
                            shape = RoundedCornerShape(10.dp),
                            color = c.accentSoft,
                            border = BorderStroke(1.dp, c.accent.copy(alpha = 0.4f)),
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(
                                        text = "${plat.displayName} link detected in clipboard",
                                        color = c.textPrimary,
                                        fontSize = 12.sp,
                                        fontWeight = FontWeight.SemiBold,
                                    )
                                    Text(
                                        text = url,
                                        color = c.textSecondary,
                                        fontSize = 11.sp,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                                Spacer(Modifier.width(8.dp))
                                FetchPrimaryButton(
                                    text = "Analyze",
                                    onClick = {
                                        onDismissClipboardPrompt()
                                        route = FetchRoute.Platform(plat, url)
                                    },
                                )
                                Spacer(Modifier.width(4.dp))
                                FetchSecondaryButton(
                                    text = "Hide",
                                    onClick = onDismissClipboardPrompt,
                                )
                            }
                        }
                    }
                }

                Box(modifier = Modifier.weight(1f)) {
                    when (val r = route) {
                        is FetchRoute.Home -> HomeScreen(
                            queueItems = queueItems,
                            unreadNotificationCount = unreadCount,
                            onSelectPlatform = { p -> route = FetchRoute.Platform(p, null) },
                            onOpenBatch = { txt -> route = FetchRoute.Batch(txt) },
                            onOpenQueue = { route = FetchRoute.Queue },
                            onOpenSettings = { route = FetchRoute.Settings },
                            onOpenNotifications = { route = FetchRoute.Notifications },
                            onDroppedSingleUrl = { p, u -> route = FetchRoute.Platform(p, u) },
                        )
                        is FetchRoute.Platform -> PlatformScreen(
                            platform = r.platform,
                            initialUrl = r.initialUrl,
                            settings = settings,
                            queueItems = queueItems,
                            onBack = { route = FetchRoute.Home },
                            onOpenQueue = { route = FetchRoute.Queue },
                            onSendToSync = { u -> route = FetchRoute.Sync(u) },
                        )
                        is FetchRoute.Queue -> QueueScreen(
                            items = queueItems,
                            aggregateSpeedBps = aggSpeed,
                            settings = settings,
                            onOpenBatch = { route = FetchRoute.Batch(null) },
                        )
                        is FetchRoute.Batch -> BatchScreen(
                            initialUrlsText = r.initialUrls,
                            onOpenQueue = { route = FetchRoute.Queue },
                        )
                        is FetchRoute.History -> HistoryScreen(items = historyItems)
                        is FetchRoute.Links -> LinksScreen(
                            onReanalyzeLink = { p, u -> route = FetchRoute.Platform(p, u) },
                        )
                        is FetchRoute.Sync -> SyncScreen(
                            initialSendUrl = r.initialSendUrl,
                            onAnalyzeUrl = { p, u ->
                                route = if (p != null) FetchRoute.Platform(p, u) else FetchRoute.Batch(u)
                            },
                        )
                        is FetchRoute.Tools -> ToolsWorkspaceScreen(
                            activeTool = r.tool,
                            settings = settings,
                            onSelectTool = { t -> route = FetchRoute.Tools(t) },
                        )
                        is FetchRoute.Settings -> SettingsScreen(settings = settings)
                        is FetchRoute.Notifications -> NotificationsScreen(items = notifications)
                    }
                }
            }
        }
    }
}

@Composable
private fun DrawerSectionLabel(text: String) {
    val c = LocalFetchColors.current
    Text(
        text = text,
        color = c.textMuted,
        fontSize = 11.sp,
        fontWeight = FontWeight.Bold,
        modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp),
    )
}

@Composable
private fun DrawerItem(
    label: String,
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    selected: Boolean,
    onClick: () -> Unit,
) {
    val c = LocalFetchColors.current
    NavigationDrawerItem(
        label = { Text(label, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis) },
        selected = selected,
        onClick = onClick,
        icon = { Icon(icon, contentDescription = null, modifier = Modifier.size(18.dp)) },
        colors = NavigationDrawerItemDefaults.colors(
            selectedContainerColor = c.accentSoft,
            selectedTextColor = c.accent,
            selectedIconColor = c.accent,
            unselectedTextColor = c.textPrimary,
            unselectedIconColor = c.textSecondary,
        ),
        modifier = Modifier.height(44.dp),
    )
}
