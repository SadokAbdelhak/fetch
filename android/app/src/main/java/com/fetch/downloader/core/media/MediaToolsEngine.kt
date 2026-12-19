package com.fetch.downloader.core.media

import android.content.Context
import android.graphics.Bitmap
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMetadataRetriever
import android.net.Uri
import androidx.documentfile.provider.DocumentFile
import com.fetch.downloader.core.files.AndroidStorageHelper
import com.fetch.downloader.core.files.SavedMediaResult
import com.fetch.downloader.core.model.formatBytes
import com.fetch.downloader.core.model.formatDuration
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.roundToInt

data class MediaInspection(
    val uriString: String,
    val fileName: String,
    val fileSizeBytes: Long,
    val containerFormat: String,
    val durationSeconds: Double?,
    val bitrateBps: Long?,
    val hasVideo: Boolean,
    val videoCodec: String,
    val width: Int?,
    val height: Int?,
    val fps: Double?,
    val aspectRatio: String,
    val hasAudio: Boolean,
    val audioCodec: String,
    val audioChannels: Int?,
    val audioSampleRate: Int?,
    val metadataTags: Map<String, String>,
    val modifiedAt: String,
) {
    val resolutionDisplay: String
        get() = if (width != null && height != null) "$width × $height" else "N/A"

    val fpsDisplay: String
        get() = if (fps != null && fps > 0) "${"%.2f".format(fps).trimEnd('0').trimEnd('.')} fps" else "N/A"

    val bitrateDisplay: String
        get() = if (bitrateBps != null && bitrateBps > 0) "${(bitrateBps / 1000.0).roundToInt()} kbps" else "N/A"

    val channelsDisplay: String
        get() = when (audioChannels) {
            null -> "N/A"
            1 -> "1 (Mono)"
            2 -> "2 (Stereo)"
            else -> "$audioChannels channels"
        }

    val sampleRateDisplay: String
        get() = if (audioSampleRate != null && audioSampleRate > 0) "%,d Hz".format(audioSampleRate) else "N/A"

    fun toClipboardText(): String = buildString {
        appendLine("File Name: $fileName")
        appendLine("File Size: ${formatBytes(fileSizeBytes)} (%,d bytes)".format(fileSizeBytes))
        appendLine("Format / Container: $containerFormat")
        appendLine("Duration: ${formatDuration(durationSeconds)}")
        appendLine("Overall Bitrate: $bitrateDisplay")
        appendLine("Modified: $modifiedAt")
        appendLine()
        appendLine("[Video]")
        appendLine("Codec: $videoCodec")
        appendLine("Resolution: $resolutionDisplay")
        appendLine("Frame Rate: $fpsDisplay")
        appendLine("Aspect Ratio: $aspectRatio")
        appendLine()
        appendLine("[Audio]")
        appendLine("Codec: $audioCodec")
        appendLine("Channels: $channelsDisplay")
        appendLine("Sample Rate: $sampleRateDisplay")
        if (metadataTags.isNotEmpty()) {
            appendLine()
            appendLine("[Metadata]")
            metadataTags.forEach { (k, v) -> appendLine("$k: $v") }
        }
    }
}

data class CompressionPreset(
    val id: String,
    val label: String,
    val crf: Int,
    val audioKbps: Int,
    val description: String,
)

object MediaToolsEngine {
    val videoOutputFormats = listOf("mp4", "webm", "mkv", "mov", "avi")
    val audioOutputFormats = listOf("mp3", "m4a", "wav", "flac", "aac", "ogg")

    val compressionPresets = listOf(
        CompressionPreset("light", "Light compression", 21, 160, "Near-original quality (CRF 21)"),
        CompressionPreset("balanced", "Balanced", 25, 128, "Good balance of size & clarity (CRF 25)"),
        CompressionPreset("strong", "Strong compression", 30, 96, "Smallest size with noticeable compression (CRF 30)"),
        CompressionPreset("custom", "Custom", 24, 128, "Custom resolution and target video bitrate"),
    )

    fun supportedOutputFormats(insp: MediaInspection): List<String> = buildList {
        if (insp.hasVideo) addAll(videoOutputFormats)
        if (insp.hasAudio || insp.hasVideo) addAll(audioOutputFormats)
    }

    fun inspectUri(context: Context, uri: Uri): MediaInspection {
        val doc = DocumentFile.fromSingleUri(context, uri)
        val fileName = doc?.name ?: uri.lastPathSegment ?: "media_file"
        val sizeBytes = doc?.length()?.takeIf { it > 0 } ?: queryFileSize(context, uri)
        val lastMod = doc?.lastModified()?.takeIf { it > 0 }?.let {
            SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.getDefault()).format(Date(it))
        } ?: "Unknown"

        val retriever = MediaMetadataRetriever()
        val extractor = MediaExtractor()
        var hasVideo = false
        var hasAudio = false
        var vCodec = "None"
        var aCodec = "None"
        var width: Int? = null
        var height: Int? = null
        var fps: Double? = null
        var channels: Int? = null
        var sampleRate: Int? = null
        var durationSec: Double? = null
        var bitrateBps: Long? = null
        val tags = linkedMapOf<String, String>()

        try {
            retriever.setDataSource(context, uri)
            durationSec = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)
                ?.toLongOrNull()?.let { it / 1000.0 }
            bitrateBps = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_BITRATE)?.toLongOrNull()
            width = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)?.toIntOrNull()
            height = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)?.toIntOrNull()
            hasVideo = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_VIDEO) == "yes"
            hasAudio = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO) == "yes"

            val tagKeys = listOf(
                "Title" to MediaMetadataRetriever.METADATA_KEY_TITLE,
                "Artist" to MediaMetadataRetriever.METADATA_KEY_ARTIST,
                "Album" to MediaMetadataRetriever.METADATA_KEY_ALBUM,
                "Author" to MediaMetadataRetriever.METADATA_KEY_AUTHOR,
                "Genre" to MediaMetadataRetriever.METADATA_KEY_GENRE,
                "Date" to MediaMetadataRetriever.METADATA_KEY_DATE,
            )
            for ((name, key) in tagKeys) {
                retriever.extractMetadata(key)?.takeIf { it.isNotBlank() }?.let { tags[name] = it }
            }
        } finally {
            runCatching { retriever.release() }
        }

        try {
            extractor.setDataSource(context, uri, null)
            for (i in 0 until extractor.trackCount) {
                val fmt = extractor.getTrackFormat(i)
                val mime = fmt.getString(MediaFormat.KEY_MIME) ?: continue
                if (mime.startsWith("video/") && !hasVideo || (mime.startsWith("video/") && vCodec == "None")) {
                    hasVideo = true
                    vCodec = prettyMimeCodec(mime)
                    if (width == null && fmt.containsKey(MediaFormat.KEY_WIDTH)) width = fmt.getInteger(MediaFormat.KEY_WIDTH)
                    if (height == null && fmt.containsKey(MediaFormat.KEY_HEIGHT)) height = fmt.getInteger(MediaFormat.KEY_HEIGHT)
                    if (fmt.containsKey(MediaFormat.KEY_FRAME_RATE)) {
                        fps = runCatching { fmt.getInteger(MediaFormat.KEY_FRAME_RATE).toDouble() }.getOrElse {
                            runCatching { fmt.getFloat(MediaFormat.KEY_FRAME_RATE).toDouble() }.getOrNull()
                        }
                    }
                } else if (mime.startsWith("audio/") && aCodec == "None") {
                    hasAudio = true
                    aCodec = prettyMimeCodec(mime)
                    if (fmt.containsKey(MediaFormat.KEY_CHANNEL_COUNT)) channels = fmt.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
                    if (fmt.containsKey(MediaFormat.KEY_SAMPLE_RATE)) sampleRate = fmt.getInteger(MediaFormat.KEY_SAMPLE_RATE)
                }
            }
        } catch (_: Exception) {
            // Fallback to FFprobe via FFmpeg binary if MediaExtractor can't inspect container (e.g. MKV/AVI/FLAC)
        } finally {
            runCatching { extractor.release() }
        }

        // Supplement / fallback with embedded libffprobe.so for MKV/AVI/FLAC/OGG or missing fps/metadata
        if (!hasVideo && !hasAudio || fps == null || durationSec == null || bitrateBps == null) {
            runCatching {
                val probeDir = File(context.cacheDir, "probe_${System.currentTimeMillis()}").apply { mkdirs() }
                try {
                    val tempFile = if (uri.scheme == "file" && uri.path != null) {
                        File(uri.path!!)
                    } else {
                        AndroidStorageHelper.copyUriToTempFile(context, uri, probeDir, "probe")
                    }
                    val probeRes = FFmpegRunner.executeProbe(
                        context,
                        listOf("-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", tempFile.absolutePath),
                    )
                    if (probeRes.exitCode == 0 && probeRes.out.trim().startsWith("{")) {
                        val root = JSONObject(probeRes.out)
                        val fmtObj = root.optJSONObject("format")
                        if (fmtObj != null) {
                            if (durationSec == null) {
                                fmtObj.optString("duration").toDoubleOrNull()?.let { if (it > 0) durationSec = it }
                            }
                            if (bitrateBps == null) {
                                fmtObj.optString("bit_rate").toLongOrNull()?.let { if (it > 0) bitrateBps = it }
                            }
                            fmtObj.optJSONObject("tags")?.let { t ->
                                val keys = t.keys()
                                while (keys.hasNext()) {
                                    val k = keys.next()
                                    val v = t.optString(k)
                                    if (v.isNotBlank()) tags.putIfAbsent(k, v)
                                }
                            }
                        }
                        val streams = root.optJSONArray("streams") ?: JSONArray()
                        for (i in 0 until streams.length()) {
                            val s = streams.optJSONObject(i) ?: continue
                            when (s.optString("codec_type")) {
                                "video" -> {
                                    hasVideo = true
                                    if (vCodec == "None") {
                                        vCodec = s.optString("codec_name").uppercase().ifBlank { "Video" }
                                    }
                                    if (width == null) s.optInt("width", -1).takeIf { it > 0 }?.let { width = it }
                                    if (height == null) s.optInt("height", -1).takeIf { it > 0 }?.let { height = it }
                                    if (fps == null) {
                                        val r = s.optString("avg_frame_rate").ifBlank { s.optString("r_frame_rate") }
                                        val parts = r.split("/")
                                        if (parts.size == 2) {
                                            val num = parts[0].toDoubleOrNull() ?: 0.0
                                            val den = parts[1].toDoubleOrNull() ?: 1.0
                                            if (den > 0.0 && num > 0.0) fps = num / den
                                        }
                                    }
                                }
                                "audio" -> {
                                    hasAudio = true
                                    if (aCodec == "None") {
                                        aCodec = s.optString("codec_name").uppercase().ifBlank { "Audio" }
                                    }
                                    if (channels == null) s.optInt("channels", -1).takeIf { it > 0 }?.let { channels = it }
                                    if (sampleRate == null) s.optString("sample_rate").toIntOrNull()?.let { sampleRate = it }
                                }
                            }
                        }
                    }
                } finally {
                    probeDir.deleteRecursively()
                }
            }
        }

        val ext = fileName.substringAfterLast('.', "").uppercase().ifBlank { "MEDIA" }
        val aspect = computeAspectRatio(width, height)

        return MediaInspection(
            uriString = uri.toString(),
            fileName = fileName,
            fileSizeBytes = sizeBytes,
            containerFormat = ext,
            durationSeconds = durationSec,
            bitrateBps = bitrateBps,
            hasVideo = hasVideo,
            videoCodec = vCodec,
            width = width,
            height = height,
            fps = fps,
            aspectRatio = aspect,
            hasAudio = hasAudio,
            audioCodec = aCodec,
            audioChannels = channels,
            audioSampleRate = sampleRate,
            metadataTags = tags,
            modifiedAt = lastMod,
        )
    }

    fun convertMedia(
        context: Context,
        sourceUri: Uri,
        targetFormat: String,
        preserveQuality: Boolean,
        outputTreeUri: String?,
        onProgress: (Float) -> Unit,
    ): SavedMediaResult {
        val workDir = File(context.cacheDir, "conv_${System.currentTimeMillis()}").apply { mkdirs() }
        try {
            val insp = inspectUri(context, sourceUri)
            val fmt = targetFormat.lowercase().trimStart('.')
            if (fmt !in supportedOutputFormats(insp)) {
                throw IllegalArgumentException("Conversion to .$fmt is not supported for ${insp.fileName}.")
            }

            val inputTemp = AndroidStorageHelper.copyUriToTempFile(context, sourceUri, workDir, "in")
            val outTemp = File(workDir, "converted.$fmt")

            val args = mutableListOf("-y", "-i", inputTemp.absolutePath)
            if (fmt in audioOutputFormats) {
                args.add("-vn")
                when (fmt) {
                    "mp3" -> args.addAll(listOf("-c:a", "libmp3lame", "-q:a", if (preserveQuality) "2" else "4"))
                    "m4a" -> args.addAll(listOf("-c:a", "aac", "-b:a", if (preserveQuality) "256k" else "160k"))
                    "aac" -> args.addAll(listOf("-c:a", "aac", "-b:a", "256k", "-f", "adts"))
                    "wav" -> args.addAll(listOf("-c:a", "pcm_s16le"))
                    "flac" -> args.addAll(listOf("-c:a", "flac"))
                    "ogg" -> args.addAll(listOf("-c:a", "libvorbis", "-q:a", if (preserveQuality) "6" else "4"))
                }
            } else {
                val srcV = insp.videoCodec.lowercase()
                val srcA = insp.audioCodec.lowercase()
                when (fmt) {
                    "mp4" -> {
                        if ("h.264" in srcV || "avc" in srcV) args.addAll(listOf("-c:v", "copy"))
                        else args.addAll(listOf("-c:v", "libx264", "-crf", if (preserveQuality) "18" else "23", "-preset", "veryfast"))
                        if ("aac" in srcA || "mp3" in srcA) args.addAll(listOf("-c:a", "copy"))
                        else args.addAll(listOf("-c:a", "aac", "-b:a", "192k"))
                        args.addAll(listOf("-movflags", "+faststart"))
                    }
                    "mov" -> {
                        if ("h.264" in srcV || "avc" in srcV) args.addAll(listOf("-c:v", "copy"))
                        else args.addAll(listOf("-c:v", "libx264", "-crf", "18", "-preset", "veryfast"))
                        if ("aac" in srcA || "pcm" in srcA) args.addAll(listOf("-c:a", "copy"))
                        else args.addAll(listOf("-c:a", "aac", "-b:a", "192k"))
                    }
                    "mkv" -> args.addAll(listOf("-c", "copy"))
                    "webm" -> {
                        if ("vp9" in srcV || "vp8" in srcV || "av1" in srcV) args.addAll(listOf("-c:v", "copy"))
                        else args.addAll(listOf("-c:v", "libvpx", "-b:v", "1M"))
                        if ("opus" in srcA || "vorbis" in srcA) args.addAll(listOf("-c:a", "copy"))
                        else args.addAll(listOf("-c:a", "libvorbis", "-q:a", "5"))
                    }
                    "avi" -> args.addAll(listOf("-c:v", "mpeg4", "-q:v", "4", "-c:a", "libmp3lame", "-b:a", "192k"))
                }
            }
            args.add(outTemp.absolutePath)

            onProgress(15f)
            val res = FFmpegRunner.execute(
                context = context,
                args = args,
                totalDurationSec = insp.durationSeconds,
                onPercent = onProgress,
            )
            if (res.exitCode != 0 || !outTemp.exists()) {
                throw IllegalStateException("FFmpeg conversion failed: ${res.out.takeLast(200)}")
            }
            onProgress(95f)
            val saved = AndroidStorageHelper.saveToDestination(
                context = context,
                sourceFile = outTemp,
                desiredStem = insp.fileName.substringBeforeLast('.'),
                ext = fmt,
                subfolderSegments = listOf("Converted"),
                treeUriString = outputTreeUri,
            )
            onProgress(100f)
            return saved
        } finally {
            workDir.deleteRecursively()
        }
    }

    fun extractPreviewFrame(context: Context, uri: Uri, timestampSec: Double): ByteArray? {
        val retriever = MediaMetadataRetriever()
        return try {
            retriever.setDataSource(context, uri)
            val bmp = retriever.getFrameAtTime(
                maxOf(0L, (timestampSec * 1_000_000.0).toLong()),
                MediaMetadataRetriever.OPTION_CLOSEST_SYNC,
            ) ?: return null
            val stream = ByteArrayOutputStream()
            bmp.compress(Bitmap.CompressFormat.JPEG, 82, stream)
            bmp.recycle()
            stream.toByteArray()
        } catch (_: Exception) {
            null
        } finally {
            runCatching { retriever.release() }
        }
    }

    fun trimVideo(
        context: Context,
        sourceUri: Uri,
        startSec: Double,
        endSec: Double,
        targetFormat: String, // "same" | "mp4" | "mkv" | "mov"
        qualityMode: String, // "copy" | "high" | "medium"
        outputTreeUri: String?,
        onProgress: (Float) -> Unit,
    ): SavedMediaResult {
        require(endSec > startSec) { "End timestamp must be greater than start timestamp." }
        val workDir = File(context.cacheDir, "trim_${System.currentTimeMillis()}").apply { mkdirs() }
        try {
            val insp = inspectUri(context, sourceUri)
            val srcExt = insp.fileName.substringAfterLast('.', "mp4").lowercase()
            val outExt = if (targetFormat == "same") srcExt else targetFormat.lowercase()
            val inputTemp = AndroidStorageHelper.copyUriToTempFile(context, sourceUri, workDir, "trim_in")
            val outTemp = File(workDir, "trimmed.$outExt")

            val useCopy = qualityMode == "copy" && (outExt == srcExt || outExt == "mkv")
            val args = mutableListOf(
                "-y",
                "-ss", "%.3f".format(Locale.US, startSec),
                "-to", "%.3f".format(Locale.US, endSec),
                "-i", inputTemp.absolutePath,
            )
            if (useCopy) {
                args.addAll(listOf("-c", "copy", "-avoid_negative_ts", "make_zero"))
            } else {
                val crf = if (qualityMode == "high") "18" else "23"
                args.addAll(listOf("-c:v", "libx264", "-crf", crf, "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k"))
            }
            args.add(outTemp.absolutePath)

            onProgress(20f)
            val res = FFmpegRunner.execute(
                context = context,
                args = args,
                totalDurationSec = (endSec - startSec).coerceAtLeast(0.5),
                onPercent = onProgress,
            )
            if (res.exitCode != 0 || !outTemp.exists()) {
                throw IllegalStateException("FFmpeg trimming failed: ${res.out.takeLast(200)}")
            }
            onProgress(95f)
            val saved = AndroidStorageHelper.saveToDestination(
                context = context,
                sourceFile = outTemp,
                desiredStem = "${insp.fileName.substringBeforeLast('.')}_trimmed",
                ext = outExt,
                subfolderSegments = listOf("Trimmed"),
                treeUriString = outputTreeUri,
            )
            onProgress(100f)
            return saved
        } finally {
            workDir.deleteRecursively()
        }
    }

    fun compressVideo(
        context: Context,
        sourceUri: Uri,
        presetId: String,
        maxHeight: Int?,
        customVideoKbps: Int?,
        outputTreeUri: String?,
        onProgress: (Float) -> Unit,
    ): Triple<SavedMediaResult, MediaInspection, MediaInspection> {
        val workDir = File(context.cacheDir, "comp_${System.currentTimeMillis()}").apply { mkdirs() }
        try {
            val before = inspectUri(context, sourceUri)
            val preset = compressionPresets.firstOrNull { it.id == presetId } ?: compressionPresets[1]
            val inputTemp = AndroidStorageHelper.copyUriToTempFile(context, sourceUri, workDir, "comp_in")
            val outTemp = File(workDir, "compressed.mp4")

            val args = mutableListOf("-y", "-i", inputTemp.absolutePath)
            if (maxHeight != null && before.height != null && before.height > maxHeight) {
                args.addAll(listOf("-vf", "scale=-2:$maxHeight"))
            }
            if (presetId == "custom" && customVideoKbps != null && customVideoKbps > 0) {
                args.addAll(
                    listOf(
                        "-c:v", "libx264",
                        "-b:v", "${customVideoKbps}k",
                        "-maxrate", "${(customVideoKbps * 1.4).toInt()}k",
                        "-bufsize", "${customVideoKbps * 2}k",
                        "-preset", "veryfast",
                    )
                )
            } else {
                args.addAll(listOf("-c:v", "libx264", "-crf", preset.crf.toString(), "-preset", "veryfast"))
            }
            args.addAll(listOf("-c:a", "aac", "-b:a", "${preset.audioKbps}k", "-movflags", "+faststart", outTemp.absolutePath))

            onProgress(20f)
            val res = FFmpegRunner.execute(
                context = context,
                args = args,
                totalDurationSec = before.durationSeconds,
                onPercent = onProgress,
            )
            if (res.exitCode != 0 || !outTemp.exists()) {
                throw IllegalStateException("FFmpeg compression failed: ${res.out.takeLast(200)}")
            }
            onProgress(95f)
            val after = inspectUri(context, Uri.fromFile(outTemp))
            val saved = AndroidStorageHelper.saveToDestination(
                context = context,
                sourceFile = outTemp,
                desiredStem = "${before.fileName.substringBeforeLast('.')}_compressed",
                ext = "mp4",
                subfolderSegments = listOf("Compressed"),
                treeUriString = outputTreeUri,
            )
            onProgress(100f)
            return Triple(saved, before, after)
        } finally {
            workDir.deleteRecursively()
        }
    }

    fun estimateCompressedBytes(durationSeconds: Double?, targetVideoKbps: Int?, audioKbps: Int = 128): Long? {
        if (durationSeconds == null || durationSeconds <= 0 || targetVideoKbps == null || targetVideoKbps <= 0) return null
        return (((targetVideoKbps + audioKbps) * 1000.0 / 8.0) * durationSeconds).toLong()
    }

    private fun queryFileSize(context: Context, uri: Uri): Long {
        if (uri.scheme == "file") return File(uri.path ?: return 0L).length()
        return runCatching {
            context.contentResolver.openAssetFileDescriptor(uri, "r")?.use { it.length } ?: 0L
        }.getOrDefault(0L)
    }

    private fun prettyMimeCodec(mime: String): String = when (mime.lowercase()) {
        "video/avc" -> "H.264 (AVC)"
        "video/hevc" -> "H.265 (HEVC)"
        "video/x-vnd.on2.vp9" -> "VP9"
        "video/x-vnd.on2.vp8" -> "VP8"
        "video/av01" -> "AV1"
        "audio/mp4a-latm" -> "AAC"
        "audio/mpeg" -> "MP3"
        "audio/opus" -> "Opus"
        "audio/vorbis" -> "Vorbis"
        "audio/flac" -> "FLAC"
        "audio/raw" -> "PCM"
        else -> mime.substringAfter('/').uppercase()
    }

    private fun computeAspectRatio(w: Int?, h: Int?): String {
        if (w == null || h == null || w <= 0 || h <= 0) return "N/A"
        fun gcd(a: Int, b: Int): Int = if (b == 0) a else gcd(b, a % b)
        val g = gcd(w, h)
        return "${w / g}:${h / g}"
    }
}
