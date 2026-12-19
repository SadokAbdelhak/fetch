package com.fetch.downloader.core.queue

import android.content.Context
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.OutOfQuotaPolicy
import androidx.work.WorkManager
import androidx.work.workDataOf
import com.fetch.downloader.core.data.FetchDatabase
import com.fetch.downloader.core.data.HistoryEntity
import com.fetch.downloader.core.data.QueueEntity
import com.fetch.downloader.core.data.SettingsRepository
import com.fetch.downloader.core.model.DownloadOutcome
import com.fetch.downloader.core.model.DownloadProgressUpdate
import com.fetch.downloader.core.model.DownloadSpec
import com.fetch.downloader.core.notifications.NotificationHelper
import com.fetch.downloader.core.sync.FetchSyncManager
import com.yausername.youtubedl_android.YoutubeDL
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.Json
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean

data class ActiveDownloadControl(
    val cancelFlag: AtomicBoolean = AtomicBoolean(false),
    val pauseFlag: AtomicBoolean = AtomicBoolean(false),
)

object DownloadQueueManager {
    private val json = Json { ignoreUnknownKeys = true }
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val dispatchMutex = Mutex()
    private val controls = ConcurrentHashMap<String, ActiveDownloadControl>()
    private val batchTrackers = ConcurrentHashMap<String, MutableSet<String>>()

    @Volatile
    private var appContext: Context? = null

    private val _lastCompletedEvent = MutableStateFlow<Pair<String, DownloadOutcome>?>(null)
    val lastCompletedEvent: StateFlow<Pair<String, DownloadOutcome>?> = _lastCompletedEvent.asStateFlow()

    fun init(context: Context) {
        appContext = context.applicationContext
        scope.launch {
            val db = FetchDatabase.getInstance(context.applicationContext)
            db.queueDao().resetStuckDownloads()
            dispatchQueue()
        }
    }

    private fun requireContext(): Context =
        requireNotNull(appContext) { "DownloadQueueManager.init(context) must be called first." }

    fun observeQueue(context: Context): Flow<List<QueueEntity>> =
        FetchDatabase.getInstance(context).queueDao().observeQueue()

    fun observeAggregateSpeed(context: Context): Flow<Double> =
        observeQueue(context).map { list ->
            list.filter { it.status == "downloading" }
                .sumOf { it.speedBps ?: 0.0 }
        }

    fun getControl(itemId: String): ActiveDownloadControl =
        controls.getOrPut(itemId) { ActiveDownloadControl() }

    fun workDirFor(context: Context, itemId: String): File =
        File(context.filesDir, "queue_work/$itemId").apply { mkdirs() }

    suspend fun enqueue(spec: DownloadSpec, batchId: String? = null): String {
        val ctx = requireContext()
        val dao = FetchDatabase.getInstance(ctx).queueDao()
        val id = UUID.randomUUID().toString().replace("-", "").take(12)
        val nextSort = dao.maxSortOrder() + 1
        val entity = QueueEntity(
            id = id,
            sortOrder = nextSort,
            platform = spec.analysis.platform.id,
            title = spec.analysis.title,
            canonicalUrl = spec.analysis.canonicalUrl,
            thumbnailUrl = spec.analysis.thumbnailUrl,
            specJson = json.encodeToString(spec),
            status = "queued",
            statusText = "Queued",
            batchId = batchId,
        )
        dao.upsert(entity)
        dispatchQueue()
        return id
    }

    suspend fun enqueueBatch(specs: List<DownloadSpec>): Pair<String, List<String>> {
        val ctx = requireContext()
        val dao = FetchDatabase.getInstance(ctx).queueDao()
        val batchId = "batch_${UUID.randomUUID().toString().take(8)}"
        var nextSort = dao.maxSortOrder()
        val entities = mutableListOf<QueueEntity>()
        val ids = mutableListOf<String>()

        for (spec in specs) {
            nextSort += 1
            val id = UUID.randomUUID().toString().replace("-", "").take(12)
            ids.add(id)
            entities.add(
                QueueEntity(
                    id = id,
                    sortOrder = nextSort,
                    platform = spec.analysis.platform.id,
                    title = spec.analysis.title,
                    canonicalUrl = spec.analysis.canonicalUrl,
                    thumbnailUrl = spec.analysis.thumbnailUrl,
                    specJson = json.encodeToString(spec),
                    status = "queued",
                    statusText = "Queued",
                    batchId = batchId,
                )
            )
        }
        batchTrackers[batchId] = ids.toMutableSet()
        dao.upsertAll(entities)
        dispatchQueue()
        return batchId to ids
    }

    fun dispatchQueueAsync() {
        scope.launch { dispatchQueue() }
    }

    suspend fun dispatchQueue() {
        val ctx = appContext ?: return
        dispatchMutex.withLock {
            val db = FetchDatabase.getInstance(ctx)
            val dao = db.queueDao()
            val settings = SettingsRepository(ctx).getSnapshot()
            val maxConcurrent = settings.maxConcurrentDownloads.coerceIn(1, 5)
            val items = dao.getAll()

            val activeCount = items.count { it.status == "downloading" }
            val slotsFree = (maxConcurrent - activeCount).coerceAtLeast(0)
            if (slotsFree == 0) return

            val toStart = items.filter { it.status == "queued" }.take(slotsFree)
            val wm = WorkManager.getInstance(ctx)
            for (item in toStart) {
                controls[item.id] = ActiveDownloadControl()
                dao.updateStatus(item.id, "downloading", "Starting worker...")

                val constraints = Constraints.Builder()
                    .setRequiredNetworkType(NetworkType.CONNECTED)
                    .build()
                val req = OneTimeWorkRequestBuilder<FetchDownloadWorker>()
                    .setInputData(workDataOf(FetchDownloadWorker.KEY_ITEM_ID to item.id))
                    .setConstraints(constraints)
                    .setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)
                    .addTag("fetch_download")
                    .build()
                wm.enqueueUniqueWork(
                    workName(item.id),
                    ExistingWorkPolicy.REPLACE,
                    req,
                )
            }
            FetchSyncManager.updateLocalQueueSnapshot(dao.getAll(), force = true)
        }
    }

    fun pause(itemId: String) {
        val ctx = appContext ?: return
        scope.launch {
            getControl(itemId).pauseFlag.set(true)
            runCatching { YoutubeDL.getInstance().destroyProcessById(itemId) }
            WorkManager.getInstance(ctx).cancelUniqueWork(workName(itemId))
            FetchDatabase.getInstance(ctx).queueDao().updateStatus(itemId, "paused", "Paused")
            dispatchQueue()
        }
    }

    fun resume(itemId: String) {
        val ctx = appContext ?: return
        scope.launch {
            controls[itemId] = ActiveDownloadControl()
            val dao = FetchDatabase.getInstance(ctx).queueDao()
            val current = dao.getById(itemId) ?: return@launch
            dao.upsert(
                current.copy(
                    status = "queued",
                    statusText = "Queued (resumed)",
                    errorMessage = null,
                    speedBps = null,
                )
            )
            dispatchQueue()
        }
    }

    fun cancel(itemId: String) {
        val ctx = appContext ?: return
        scope.launch {
            getControl(itemId).cancelFlag.set(true)
            runCatching { YoutubeDL.getInstance().destroyProcessById(itemId) }
            WorkManager.getInstance(ctx).cancelUniqueWork(workName(itemId))
            FetchDatabase.getInstance(ctx).queueDao().updateStatus(itemId, "cancelled", "Cancelled")
            workDirFor(ctx, itemId).deleteRecursively()
            controls.remove(itemId)
            dispatchQueue()
        }
    }

    fun remove(itemId: String) {
        val ctx = appContext ?: return
        scope.launch {
            getControl(itemId).cancelFlag.set(true)
            runCatching { YoutubeDL.getInstance().destroyProcessById(itemId) }
            WorkManager.getInstance(ctx).cancelUniqueWork(workName(itemId))
            FetchDatabase.getInstance(ctx).queueDao().deleteById(itemId)
            workDirFor(ctx, itemId).deleteRecursively()
            controls.remove(itemId)
            dispatchQueue()
        }
    }

    fun retry(itemId: String, transientDelayMs: Long = 0L) {
        val ctx = appContext ?: return
        scope.launch {
            val dao = FetchDatabase.getInstance(ctx).queueDao()
            val current = dao.getById(itemId) ?: return@launch
            val waitMs = if (transientDelayMs > 0L) transientDelayMs
            else if (current.isTransientError) minOf(8000L, 1500L * (current.retryCount + 1)) else 0L

            if (waitMs > 0L) {
                dao.updateStatus(itemId, "queued", "Retrying in ${waitMs / 1000}s...")
                delay(waitMs)
            }
            val latest = dao.getById(itemId) ?: return@launch
            if (latest.status != "queued" && latest.status != "failed" && latest.status != "cancelled") {
                return@launch
            }
            controls[itemId] = ActiveDownloadControl()
            dao.upsert(
                latest.copy(
                    status = "queued",
                    statusText = "Queued for retry",
                    errorMessage = null,
                    retryCount = latest.retryCount + 1,
                    speedBps = null,
                )
            )
            dispatchQueue()
        }
    }

    fun retryAllFailed() {
        val ctx = appContext ?: return
        scope.launch {
            val failed = FetchDatabase.getInstance(ctx).queueDao().getAll().filter { it.status == "failed" }
            failed.forEachIndexed { idx, item ->
                val delayMs = if (item.isTransientError) idx * 1500L else 0L
                retry(item.id, transientDelayMs = delayMs)
            }
        }
    }

    fun moveUp(itemId: String) {
        reorderRelative(itemId, -1)
    }

    fun moveDown(itemId: String) {
        reorderRelative(itemId, +1)
    }

    private fun reorderRelative(itemId: String, delta: Int) {
        val ctx = appContext ?: return
        scope.launch {
            val dao = FetchDatabase.getInstance(ctx).queueDao()
            val items = dao.getAll()
            val idx = items.indexOfFirst { it.id == itemId }
            if (idx < 0) return@launch
            val targetIdx = idx + delta
            if (targetIdx !in items.indices) return@launch
            val a = items[idx]
            val b = items[targetIdx]
            dao.updateSortOrder(a.id, b.sortOrder)
            dao.updateSortOrder(b.id, a.sortOrder)
        }
    }

    fun clearFinished() {
        val ctx = appContext ?: return
        scope.launch {
            FetchDatabase.getInstance(ctx).queueDao().clearFinished()
        }
    }

    suspend fun recordProgress(itemId: String, update: DownloadProgressUpdate) {
        val ctx = appContext ?: return
        val dao = FetchDatabase.getInstance(ctx).queueDao()
        val current = dao.getById(itemId) ?: return
        if (current.status == "paused" || current.status == "cancelled") return
            FetchDatabase.getInstance(ctx).queueDao().updateProgress(
            id = itemId,
            percent = update.percent.coerceIn(0f, 100f),
            downloadedBytes = update.downloadedBytes,
            totalBytes = update.totalBytes,
            speedBps = update.speedBytesPerSec,
            etaSeconds = update.etaSeconds,
            statusText = update.statusText,
        )
        FetchSyncManager.updateLocalQueueSnapshot(dao.getAll(), force = false)
    }

    suspend fun recordFinished(itemId: String, spec: DownloadSpec, outcome: DownloadOutcome) {
        val ctx = appContext ?: return
        val db = FetchDatabase.getInstance(ctx)
        val dao = db.queueDao()
        val current = dao.getById(itemId) ?: return
        val settings = SettingsRepository(ctx).getSnapshot()
        controls.remove(itemId)

        when {
            outcome.paused || current.status == "paused" -> {
                dao.updateStatus(itemId, "paused", "Paused")
            }
            outcome.cancelled || current.status == "cancelled" -> {
                dao.updateStatus(itemId, "cancelled", "Cancelled")
                workDirFor(ctx, itemId).deleteRecursively()
            }
            outcome.success -> {
                workDirFor(ctx, itemId).deleteRecursively()
                dao.upsert(
                    current.copy(
                        status = "completed",
                        percent = 100f,
                        speedBps = null,
                        etaSeconds = 0,
                        statusText = "Completed",
                        errorMessage = null,
                        outputUri = outcome.savedUri,
                        outputDisplayPath = outcome.savedDisplayPath,
                        formatLabel = outcome.formatLabel,
                        fileSizeBytes = outcome.fileSizeBytes,
                    )
                )
                val nowIso = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.US).format(Date())
                db.historyDao().insert(
                    HistoryEntity(
                        platform = spec.analysis.platform.id,
                        title = spec.analysis.title,
                        fileName = outcome.savedFileName ?: "${spec.analysis.title}.${outcome.formatLabel}",
                        fileUri = outcome.savedUri ?: "",
                        displayPath = outcome.savedDisplayPath ?: "",
                        thumbnailUrl = spec.analysis.thumbnailUrl,
                        fileSizeBytes = outcome.fileSizeBytes,
                        formatLabel = outcome.formatLabel,
                        downloadedAt = nowIso,
                    )
                )
                db.linkHistoryDao().updateDownloadStatus(spec.analysis.canonicalUrl, "downloaded")
                _lastCompletedEvent.value = itemId to outcome

                if (settings.notificationsEnabled) {
                    NotificationHelper.notifyEvent(
                        context = ctx,
                        eventKey = "dl_ok_$itemId",
                        title = "Download finished",
                        message = outcome.savedFileName ?: spec.analysis.title,
                        level = "success",
                        fileUri = outcome.savedUri,
                    )
                }
                FetchSyncManager.broadcastDownloadEvent(
                    title = outcome.savedFileName ?: spec.analysis.title,
                    platform = spec.analysis.platform.id,
                    status = "completed",
                )
                checkBatchCompletion(ctx, current.batchId, settings.notificationsEnabled)
            }
            else -> {
                val msg = outcome.errorMessage ?: "Download failed."
                dao.upsert(
                    current.copy(
                        status = "failed",
                        speedBps = null,
                        etaSeconds = null,
                        statusText = "Failed",
                        errorMessage = msg,
                        isTransientError = outcome.isTransientNetworkError,
                    )
                )
                if (settings.notificationsEnabled) {
                    NotificationHelper.notifyEvent(
                        context = ctx,
                        eventKey = "dl_err_${itemId}_${current.retryCount}",
                        title = "Download failed",
                        message = "${spec.analysis.title}: $msg",
                        level = "error",
                    )
                }
                FetchSyncManager.broadcastDownloadEvent(
                    title = spec.analysis.title,
                    platform = spec.analysis.platform.id,
                    status = "failed",
                    detail = msg,
                )
                checkBatchCompletion(ctx, current.batchId, settings.notificationsEnabled)
            }
        }
        FetchSyncManager.updateLocalQueueSnapshot(dao.getAll(), force = true)
        dispatchQueue()
    }

    private suspend fun checkBatchCompletion(context: Context, batchId: String?, notify: Boolean) {
        if (batchId.isNullOrBlank()) return
        val items = FetchDatabase.getInstance(context).queueDao().getAll().filter { it.batchId == batchId }
        if (items.isEmpty()) return
        if (items.none { it.status == "queued" || it.status == "downloading" || it.status == "paused" }) {
            if (notify) {
                val ok = items.count { it.status == "completed" }
                val fail = items.count { it.status == "failed" }
                NotificationHelper.notifyEvent(
                    context = context,
                    eventKey = "batch_done_$batchId",
                    title = "Batch finished",
                    message = "$ok completed" + if (fail > 0) ", $fail failed" else "",
                    level = if (fail == 0) "success" else "warning",
                )
            }
            batchTrackers.remove(batchId)
        }
    }

    fun decodeSpec(specJson: String): DownloadSpec? =
        runCatching { json.decodeFromString<DownloadSpec>(specJson) }.getOrNull()

    private fun workName(itemId: String): String = "fetch_dl_$itemId"
}
