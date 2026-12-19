package com.fetch.downloader

import android.app.Application
import com.fetch.downloader.core.notifications.NotificationHelper
import com.fetch.downloader.core.queue.DownloadQueueManager
import com.fetch.downloader.core.sync.FetchSyncManager
import com.yausername.aria2c.Aria2c
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

class FetchApplication : Application() {

    private val appScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    override fun onCreate() {
        super.onCreate()
        NotificationHelper.ensureChannels(this)
        DownloadQueueManager.init(this)
        FetchSyncManager.init(this)

        appScope.launch {
            try {
                YoutubeDL.getInstance().init(this@FetchApplication)
                FFmpeg.getInstance().init(this@FetchApplication)
                Aria2c.getInstance().init(this@FetchApplication)
                _initError.value = null
                _isEngineReady.value = true
                initDeferred.complete(Unit)
            } catch (e: Exception) {
                _initError.value = e.message ?: "Failed to initialize embedded yt-dlp / FFmpeg runtime."
                initDeferred.complete(Unit)
            }
        }
    }

    companion object {
        private val initDeferred = CompletableDeferred<Unit>()
        private val _isEngineReady = MutableStateFlow(false)
        val isEngineReady: StateFlow<Boolean> = _isEngineReady.asStateFlow()

        private val _initError = MutableStateFlow<String?>(null)
        val initError: StateFlow<String?> = _initError.asStateFlow()

        suspend fun awaitEngineReady() {
            initDeferred.await()
        }
    }
}
