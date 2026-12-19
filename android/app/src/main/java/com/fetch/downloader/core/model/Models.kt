package com.fetch.downloader.core.model

import kotlinx.serialization.Serializable
import kotlin.math.roundToInt

enum class PlatformId(
    val id: String,
    val displayName: String,
    val folderName: String,
    val subtitle: String,
) {
    YOUTUBE("youtube", "YouTube", "YouTube", "Videos, Shorts, playlists & HDR"),
    TIKTOK("tiktok", "TikTok", "TikTok", "Clean & original videos, sound"),
    INSTAGRAM("instagram", "Instagram", "Instagram", "Reels, videos, photos & carousels"),
    TWITTER("twitter", "X (Twitter)", "X", "Videos, GIFs & post media"),
    FACEBOOK("facebook", "Facebook", "Facebook", "Public videos & Reels"),
    REDDIT("reddit", "Reddit", "Reddit", "Videos, images, GIFs & galleries");

    companion object {
        fun fromId(raw: String?): PlatformId =
            entries.firstOrNull { it.id == raw } ?: YOUTUBE
    }
}

enum class MediaType(val id: String) {
    VIDEO("video"),
    AUDIO("audio"),
    IMAGE("image"),
    GIF("gif"),
    CAROUSEL("carousel"),
    PLAYLIST("playlist");

    companion object {
        fun fromId(raw: String?): MediaType =
            entries.firstOrNull { it.id == raw } ?: VIDEO
    }
}

enum class QueueStatus(val id: String) {
    QUEUED("queued"),
    DOWNLOADING("downloading"),
    PAUSED("paused"),
    COMPLETED("completed"),
    FAILED("failed"),
    CANCELLED("cancelled");

    companion object {
        fun fromId(raw: String?): QueueStatus =
            entries.firstOrNull { it.id == raw } ?: QUEUED
    }
}

@Serializable
data class VideoFormatOption(
    val formatId: String,
    val audioFormatId: String? = null,
    val container: String,
    val height: Int,
    val width: Int? = null,
    val fps: Int? = null,
    val resolutionLabel: String,
    val videoCodec: String,
    val rawVcodec: String = "",
    val audioCodec: String? = null,
    val dynamicRange: String = "SDR",
    val isHdr: Boolean = false,
    val estimatedBytes: Long? = null,
    val isSizeEstimated: Boolean = true,
    val hasMuxedAudio: Boolean = false,
    val needsFfmpegMerge: Boolean = false,
    val compatibilityRank: Int = 0,
    val tbrKbps: Double? = null,
    val isWatermarked: Boolean = false,
    val variantNote: String = "",
    val convertToGif: Boolean = false,
) {
    val selectorString: String
        get() = if (audioFormatId != null && !hasMuxedAudio && !convertToGif) {
            "$formatId+$audioFormatId"
        } else {
            formatId
        }

    val sizeLabel: String
        get() = formatBytes(estimatedBytes, approximate = isSizeEstimated)
}

@Serializable
data class AudioFormatOption(
    val targetContainer: String, // "m4a" | "mp3"
    val sourceFormatId: String,
    val sourceCodec: String,
    val sourceExt: String,
    val bitrateKbps: Int,
    val estimatedBytes: Long? = null,
    val isSizeEstimated: Boolean = true,
    val requiresTranscode: Boolean = false,
    val displayLabel: String,
) {
    val sizeLabel: String
        get() = formatBytes(estimatedBytes, approximate = isSizeEstimated)
}

@Serializable
data class ImageOption(
    val url: String,
    val ext: String,
    val width: Int? = null,
    val height: Int? = null,
    val estimatedBytes: Long? = null,
    val label: String = "Original Image",
) {
    val resolutionLabel: String
        get() = if (width != null && height != null) "${width}×${height}" else ext.uppercase()

    val sizeLabel: String
        get() = formatBytes(estimatedBytes, approximate = false)
}

@Serializable
data class ThumbnailInfo(
    val url: String,
    val width: Int? = null,
    val height: Int? = null,
    val ext: String = "jpg",
    val label: String = "",
) {
    val dimensionsLabel: String
        get() = if (width != null && height != null) "$width × $height" else "Original size"
}

@Serializable
data class CarouselItem(
    val index: Int,
    val itemId: String,
    val mediaType: MediaType,
    val title: String,
    val sourceUrl: String,
    val thumbnailUrl: String? = null,
    val durationSeconds: Int? = null,
    val videoOptions: List<VideoFormatOption> = emptyList(),
    val imageOptions: List<ImageOption> = emptyList(),
    val selected: Boolean = true,
) {
    val summaryLabel: String
        get() = when (mediaType) {
            MediaType.IMAGE -> {
                val res = imageOptions.firstOrNull()?.resolutionLabel ?: "Image"
                "Item $index · Image ($res)"
            }
            MediaType.GIF -> "Item $index · GIF"
            else -> {
                val dur = durationSeconds?.let { " (${formatDuration(it)})" } ?: ""
                val res = videoOptions.firstOrNull()?.resolutionLabel ?: "Video"
                "Item $index · Video $res$dur"
            }
        }
}

@Serializable
data class PlaylistVideoItem(
    val index: Int,
    val videoId: String,
    val title: String,
    val url: String,
    val creator: String = "",
    val durationSeconds: Int? = null,
    val thumbnailUrl: String? = null,
    val estimatedBytes: Long? = null,
    val selected: Boolean = true,
    val isUnavailable: Boolean = false,
)

@Serializable
data class MediaAnalysis(
    val platform: PlatformId,
    val mediaId: String,
    val canonicalUrl: String,
    val mediaType: MediaType,
    val title: String,
    val creator: String,
    val creatorHandle: String? = null,
    val durationSeconds: Int? = null,
    val uploadDateRaw: String? = null,
    val uploadDateDisplay: String = "Unknown date",
    val description: String = "",
    val thumbnailUrl: String? = null,
    val thumbnails: List<ThumbnailInfo> = emptyList(),
    val hasHdr: Boolean = false,
    val hdrLabels: List<String> = emptyList(),
    val availableResolutions: List<String> = emptyList(),
    val availableContainers: List<String> = emptyList(),
    val availableCodecs: List<String> = emptyList(),
    val sourceAudioStreams: List<String> = emptyList(),
    val videoOptions: List<VideoFormatOption> = emptyList(),
    val audioOptions: List<AudioFormatOption> = emptyList(),
    val imageOptions: List<ImageOption> = emptyList(),
    val carouselItems: List<CarouselItem> = emptyList(),
    val playlistItems: List<PlaylistVideoItem> = emptyList(),
    val extraMetadata: Map<String, String> = emptyMap(),
    val isLive: Boolean = false,
    val hasWatermarkFreeOption: Boolean = false,
) {
    val durationDisplay: String
        get() = when {
            isLive -> "LIVE"
            durationSeconds == null -> "N/A"
            else -> formatDuration(durationSeconds)
        }
}

@Serializable
data class DownloadSpec(
    val analysis: MediaAnalysis,
    val mode: String, // "video" | "audio" | "image" | "carousel"
    val videoOption: VideoFormatOption? = null,
    val audioOption: AudioFormatOption? = null,
    val imageOption: ImageOption? = null,
    val carouselItems: List<CarouselItem> = emptyList(),
    val customFilenameStem: String? = null,
    val customTreeUri: String? = null,
)

data class DownloadProgressUpdate(
    val stage: String, // "preparing" | "downloading" | "merging" | "converting" | "paused" | "finished" | "cancelled" | "error"
    val percent: Float,
    val downloadedBytes: Long? = null,
    val totalBytes: Long? = null,
    val speedBytesPerSec: Double? = null,
    val etaSeconds: Int? = null,
    val statusText: String = "",
)

data class DownloadOutcome(
    val success: Boolean,
    val cancelled: Boolean = false,
    val paused: Boolean = false,
    val savedUri: String? = null,
    val savedDisplayPath: String? = null,
    val savedFileName: String? = null,
    val formatLabel: String = "",
    val fileSizeBytes: Long? = null,
    val errorMessage: String? = null,
    val isTransientNetworkError: Boolean = false,
)

data class AppSettings(
    val themeId: String = "claude",
    val defaultTreeUri: String = "",
    val defaultFolderLabel: String = "Downloads/FETCH",
    val platformTreeUris: Map<String, String> = emptyMap(),
    val platformFolderLabels: Map<String, String> = emptyMap(),
    val defaultVideoQuality: String = "1080p",
    val defaultFileFormat: String = "mp4",
    val autoOpenFolder: Boolean = false,
    val maxConcurrentDownloads: Int = 2,
    val bandwidthLimitEnabled: Boolean = false,
    val bandwidthLimitValue: Double = 5.0,
    val bandwidthLimitUnit: String = "MB/s",
    val smartNamingEnabled: Boolean = false,
    val namingTemplate: String = "{platform}_{creator}_{title}_{resolution}",
    val autoOrganizeEnabled: Boolean = false,
    val organizeMode: String = "platform", // "platform" | "creator" | "media_type" | "download_date" | "custom"
    val organizeCustomRule: String = "{platform}/{creator}",
    val clipboardMonitoringEnabled: Boolean = true,
    val notificationsEnabled: Boolean = true,
) {
    fun bandwidthLimitBps(): Long? {
        if (!bandwidthLimitEnabled || bandwidthLimitValue <= 0.0) return null
        val mult = if (bandwidthLimitUnit == "MB/s") 1024L * 1024L else 1024L
        return maxOf(1024L, (bandwidthLimitValue * mult).toLong())
    }
}

data class NotificationItem(
    val id: String,
    val title: String,
    val message: String,
    val level: String,
    val createdAt: String,
    val fileUri: String? = null,
    val read: Boolean = false,
)

fun formatBytes(numBytes: Long?, approximate: Boolean = false): String {
    if (numBytes == null || numBytes <= 0L) return "Unknown size"
    val prefix = if (approximate) "~" else ""
    var value = numBytes.toDouble()
    val units = arrayOf("B", "KB", "MB", "GB", "TB")
    for (unit in units) {
        if (value < 1024.0 || unit == "TB") {
            return if (unit == "B") {
                "$prefix${value.toInt()} B"
            } else {
                "$prefix${"%.1f".format(value)} $unit"
            }
        }
        value /= 1024.0
    }
    return "$prefix${"%.1f".format(value)} TB"
}

fun formatDuration(seconds: Number?): String {
    if (seconds == null) return "--:--"
    val total = seconds.toDouble().roundToInt()
    if (total < 0) return "--:--"
    val hours = total / 3600
    val rem = total % 3600
    val mins = rem / 60
    val secs = rem % 60
    return if (hours > 0) {
        "%d:%02d:%02d".format(hours, mins, secs)
    } else {
        "%d:%02d".format(mins, secs)
    }
}

fun formatEta(seconds: Int?): String =
    if (seconds == null || seconds < 0) "--:--" else formatDuration(seconds)

fun formatSpeed(bytesPerSec: Double?): String =
    if (bytesPerSec == null || bytesPerSec <= 0.0) "-- MB/s" else "${formatBytes(bytesPerSec.toLong())}/s"
