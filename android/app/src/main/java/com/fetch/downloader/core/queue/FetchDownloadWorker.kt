package com.fetch.downloader.core.queue

import android.content.Context
import android.content.pm.ServiceInfo
import android.os.Build
import androidx.work.CoroutineWorker
import androidx.work.ForegroundInfo
import androidx.work.WorkerParameters
import com.fetch.downloader.core.data.FetchDatabase
import com.fetch.downloader.core.data.SettingsRepository
import com.fetch.downloader.core.media.MediaEngine
import com.fetch.downloader.core.model.DownloadOutcome
import com.fetch.downloader.core.model.formatEta
import com.fetch.downloader.core.model.formatSpeed
import com.fetch.downloader.core.notifications.NotificationHelper
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlin.math.abs

class FetchDownloadWorker(
    appContext: Context,
    workerParams: WorkerParameters,
) : CoroutineWorker(appContext, workerParams) {

    companion object {
        const val KEY_ITEM_ID = "queue_item_id"
    }

    private val workerScope = CoroutineScope(Dispatchers.IO)

    override suspend fun getForegroundInfo(): ForegroundInfo {
        val itemId = inputData.getString(KEY_ITEM_ID) ?: "fetch"
        val notifId = 4100 + (abs(itemId.hashCode()) % 900)
        val notification = NotificationHelper.buildOngoingNotification(
            context = applicationContext,
            title = "FETCH Downloading",
            subtitle = "Preparing download...",
            percent = 0,
            indeterminate = true,
        )
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            ForegroundInfo(notifId, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            ForegroundInfo(notifId, notification)
        }
    }

    override suspend fun doWork(): Result {
        val itemId = inputData.getString(KEY_ITEM_ID) ?: return Result.failure()
        val db = FetchDatabase.getInstance(applicationContext)
        val entity = db.queueDao().getById(itemId) ?: return Result.failure()
        val spec = DownloadQueueManager.decodeSpec(entity.specJson)
            ?: return Result.failure()

        runCatching { setForeground(getForegroundInfo()) }

        val rawSettings = SettingsRepository(applicationContext).getSnapshot()
        val activeCount = db.queueDao().getAll().count { it.status == "downloading" }.coerceAtLeast(1)
        val effectiveSettings = if (rawSettings.bandwidthLimitEnabled && activeCount > 1) {
            rawSettings.copy(bandwidthLimitValue = rawSettings.bandwidthLimitValue / activeCount)
        } else {
            rawSettings
        }

        val control = DownloadQueueManager.getControl(itemId)
        val workDir = DownloadQueueManager.workDirFor(applicationContext, itemId)
        val engine = MediaEngine(applicationContext)
        val notifId = 4100 + (abs(itemId.hashCode()) % 900)
        var lastUiUpdateMs = 0L

        val outcome: DownloadOutcome = try {
            engine.download(
                spec = spec,
                settings = effectiveSettings,
                workDir = workDir,
                processId = itemId,
                cancelFlag = control.cancelFlag,
                pauseFlag = control.pauseFlag,
                onProgress = { progress ->
                    val now = System.currentTimeMillis()
                    if (now - lastUiUpdateMs >= 350L || progress.percent >= 99.5f || progress.stage == "merging") {
                        lastUiUpdateMs = now
                        workerScope.launch {
                            DownloadQueueManager.recordProgress(itemId, progress)
                        }
                        val sub = buildString {
                            append("${progress.percent.toInt()}%")
                            progress.speedBytesPerSec?.let { append(" · ${formatSpeed(it)}") }
                            progress.etaSeconds?.let { append(" · ETA ${formatEta(it)}") }
                        }
                        val notif = NotificationHelper.buildOngoingNotification(
                            context = applicationContext,
                            title = entity.title.take(48),
                            subtitle = sub.ifBlank { progress.statusText },
                            percent = progress.percent.toInt(),
                            indeterminate = progress.percent <= 0f,
                        )
                        runCatching {
                            val fg = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                                ForegroundInfo(notifId, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
                            } else {
                                ForegroundInfo(notifId, notif)
                            }
                            setForegroundAsync(fg)
                        }
                    }
                },
            )
        } catch (e: Exception) {
            DownloadOutcome(
                success = false,
                errorMessage = e.message ?: "Unexpected worker failure.",
                isTransientNetworkError = true,
            )
        }

        DownloadQueueManager.recordFinished(itemId, spec, outcome)
        return if (outcome.success || outcome.paused || outcome.cancelled) {
            Result.success()
        } else {
            Result.failure()
        }
    }
}
