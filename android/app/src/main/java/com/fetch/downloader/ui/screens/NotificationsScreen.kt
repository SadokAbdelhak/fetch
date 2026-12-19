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
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.fetch.downloader.core.model.NotificationItem
import com.fetch.downloader.core.notifications.NotificationHelper
import com.fetch.downloader.ui.components.AndroidFileOpener
import com.fetch.downloader.ui.components.FetchBadge
import com.fetch.downloader.ui.components.FetchCard
import com.fetch.downloader.ui.components.FetchSecondaryButton
import com.fetch.downloader.ui.theme.LocalFetchColors

@Composable
fun NotificationsScreen(items: List<NotificationItem>) {
    val c = LocalFetchColors.current
    val context = LocalContext.current

    LaunchedEffect(Unit) {
        NotificationHelper.markAllRead()
    }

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
                    text = "Notifications",
                    color = c.textPrimary,
                    style = MaterialTheme.typography.titleLarge,
                    fontWeight = FontWeight.SemiBold,
                )
                Text(
                    text = "Recent download, batch, and media tool alerts",
                    color = c.textMuted,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            if (items.isNotEmpty()) {
                FetchSecondaryButton(
                    text = "Clear",
                    onClick = { NotificationHelper.clearAll() },
                )
            }
        }

        Spacer(Modifier.height(12.dp))

        if (items.isEmpty()) {
            FetchCard {
                Text(
                    text = "No notifications yet",
                    color = c.textPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    text = "Completed downloads, failures, conversions, and compression results appear here.",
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
                items(items, key = { it.id }) { n ->
                    Surface(
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(10.dp),
                        color = c.bgCard,
                        border = BorderStroke(1.dp, c.border),
                    ) {
                        Column(modifier = Modifier.padding(12.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(
                                    text = n.title,
                                    color = c.textPrimary,
                                    fontSize = 13.sp,
                                    fontWeight = FontWeight.SemiBold,
                                    modifier = Modifier.weight(1f),
                                )
                                FetchBadge(
                                    text = n.createdAt,
                                    accent = n.level == "success",
                                )
                            }
                            Spacer(Modifier.height(4.dp))
                            Text(
                                text = n.message,
                                color = if (n.level == "error") c.error else c.textSecondary,
                                fontSize = 12.sp,
                            )
                            n.fileUri?.let { uri ->
                                Spacer(Modifier.height(8.dp))
                                FetchSecondaryButton(
                                    text = "Open File",
                                    onClick = { AndroidFileOpener.openMediaUri(context, uri) },
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}
