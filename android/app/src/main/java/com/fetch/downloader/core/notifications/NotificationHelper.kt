package com.fetch.downloader.core.notifications

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.fetch.downloader.MainActivity
import com.fetch.downloader.core.model.NotificationItem
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID

object NotificationHelper {
    const val CHANNEL_DOWNLOADS_ID = "fetch_downloads_progress"
    const val CHANNEL_ALERTS_ID = "fetch_alerts"

    private val seenEventKeys = mutableSetOf<String>()
    private val _items = MutableStateFlow<List<NotificationItem>>(emptyList())
    val items: StateFlow<List<NotificationItem>> = _items.asStateFlow()

    fun ensureChannels(context: Context) {
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val progressCh = NotificationChannel(
            CHANNEL_DOWNLOADS_ID,
            "Active Downloads",
            NotificationManager.IMPORTANCE_LOW,
        ).apply {
            description = "Ongoing background download and media processing progress"
        }
        val alertsCh = NotificationChannel(
            CHANNEL_ALERTS_ID,
            "FETCH Alerts",
            NotificationManager.IMPORTANCE_DEFAULT,
        ).apply {
            description = "Notifications when downloads, batches, or media tools finish"
        }
        nm.createNotificationChannel(progressCh)
        nm.createNotificationChannel(alertsCh)
    }

    fun buildOngoingNotification(
        context: Context,
        title: String,
        subtitle: String,
        percent: Int,
        indeterminate: Boolean = false,
    ): android.app.Notification {
        ensureChannels(context)
        val openIntent = PendingIntent.getActivity(
            context,
            0,
            Intent(context, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        return NotificationCompat.Builder(context, CHANNEL_DOWNLOADS_ID)
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentTitle(title)
            .setContentText(subtitle)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setProgress(100, percent.coerceIn(0, 100), indeterminate)
            .setContentIntent(openIntent)
            .build()
    }

    fun notifyEvent(
        context: Context,
        eventKey: String,
        title: String,
        message: String,
        level: String = "info",
        fileUri: String? = null,
        showSystemNotification: Boolean = true,
    ) {
        synchronized(seenEventKeys) {
            if (!seenEventKeys.add(eventKey)) return
            if (seenEventKeys.size > 500) seenEventKeys.clear()
        }

        val entry = NotificationItem(
            id = UUID.randomUUID().toString().take(10),
            title = title,
            message = message,
            level = level,
            createdAt = SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date()),
            fileUri = fileUri,
            read = false,
        )
        _items.value = (listOf(entry) + _items.value).take(100)

        if (!showSystemNotification) return
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val granted = ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS,
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) return
        }

        ensureChannels(context)
        val openIntent = PendingIntent.getActivity(
            context,
            entry.id.hashCode(),
            Intent(context, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val smallIcon = if (level == "error") {
            android.R.drawable.stat_notify_error
        } else {
            android.R.drawable.stat_sys_download_done
        }
        val notif = NotificationCompat.Builder(context, CHANNEL_ALERTS_ID)
            .setSmallIcon(smallIcon)
            .setContentTitle("FETCH · $title")
            .setContentText(message)
            .setStyle(NotificationCompat.BigTextStyle().bigText(message))
            .setAutoCancel(true)
            .setContentIntent(openIntent)
            .build()

        runCatching {
            NotificationManagerCompat.from(context).notify(eventKey.hashCode(), notif)
        }
    }

    fun markAllRead() {
        _items.value = _items.value.map { it.copy(read = true) }
    }

    fun clearAll() {
        _items.value = emptyList()
    }
}
