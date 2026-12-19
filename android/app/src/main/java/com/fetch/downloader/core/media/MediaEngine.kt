package com.fetch.downloader.core.media

import android.content.Context
import android.graphics.BitmapFactory
import com.fetch.downloader.core.files.AndroidStorageHelper
import com.fetch.downloader.core.files.AutoOrganizer
import com.fetch.downloader.core.files.SmartNamer
import com.fetch.downloader.core.model.AppSettings
import com.fetch.downloader.core.model.AudioFormatOption
import com.fetch.downloader.core.model.CarouselItem
import com.fetch.downloader.core.model.DownloadOutcome
import com.fetch.downloader.core.model.DownloadProgressUpdate
import com.fetch.downloader.core.model.DownloadSpec
import com.fetch.downloader.core.model.ImageOption
import com.fetch.downloader.core.model.MediaAnalysis
import com.fetch.downloader.core.model.MediaType
import com.fetch.downloader.core.model.PlatformId
import com.fetch.downloader.core.model.PlaylistVideoItem
import com.fetch.downloader.core.model.ThumbnailInfo
import com.fetch.downloader.core.model.VideoFormatOption
import com.fetch.downloader.core.platform.PlatformDetector
import com.fetch.downloader.core.platform.ValidatedPlatformUrl
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import kotlinx.serialization.json.Json
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.atomic.AtomicBoolean

class MediaAnalysisException(message: String) : RuntimeException(message)

class MediaCache(private val cacheDir: File, private val ttlMillis: Long = 900_000L) {
    private val json = Json { ignoreUnknownKeys = true }
    private val memory = object : LinkedHashMap<String, Pair<Long, MediaAnalysis>>(48, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Pair<Long, MediaAnalysis>>?): Boolean =
            size > 48
    }

    init {
        cacheDir.mkdirs()
    }

    private fun diskFile(key: String): File {
        val digest = MessageDigest.getInstance("SHA-256").digest(key.toByteArray())
            .joinToString("") { "%02x".format(it) }.take(24)
        return File(cacheDir, "meta_$digest.json")
    }

    @Synchronized
    fun get(key: String): MediaAnalysis? {
        val now = System.currentTimeMillis()
        memory[key]?.let { (ts, analysis) ->
            if (now - ts < ttlMillis) return analysis
            memory.remove(key)
        }
        val f = diskFile(key)
        if (f.exists()) {
            val age = now - f.lastModified()
            if (age < ttlMillis) {
                val parsed = runCatching { json.decodeFromString<MediaAnalysis>(f.readText()) }.getOrNull()
                if (parsed != null) {
                    memory[key] = f.lastModified() to parsed
                    return parsed
                }
            }
            f.delete()
        }
        return null
    }

    @Synchronized
    fun put(key: String, analysis: MediaAnalysis) {
        val now = System.currentTimeMillis()
        memory[key] = now to analysis
        runCatching {
            diskFile(key).writeText(json.encodeToString(analysis))
        }
    }

    @Synchronized
    fun clear() {
        memory.clear()
        cacheDir.listFiles()?.forEach { if (it.name.startsWith("meta_")) it.delete() }
    }
}

class MediaEngine(private val context: Context) {
    private val cache = MediaCache(File(context.cacheDir, "meta_cache"))
    private val imageExts = setOf("jpg", "jpeg", "png", "webp")

    fun analyze(
        rawUrl: String,
        platform: PlatformId,
        forceRefresh: Boolean = false,
        allowYouTubePlaylist: Boolean = true,
    ): MediaAnalysis {
        val validated = PlatformDetector.validatePlatformUrl(
            rawUrl = rawUrl,
            expectedPlatform = platform,
            allowYouTubePlaylist = allowYouTubePlaylist,
        )
        if (!forceRefresh) {
            cache.get(validated.cacheKey)?.let { return it }
        }
        val analysis = when (platform) {
            PlatformId.YOUTUBE -> analyzeYouTube(validated)
            PlatformId.TIKTOK -> analyzeTikTok(validated)
            PlatformId.INSTAGRAM -> analyzeInstagram(validated)
            PlatformId.TWITTER -> analyzeTwitter(validated)
            PlatformId.FACEBOOK -> analyzeFacebook(validated)
            PlatformId.REDDIT -> analyzeReddit(validated)
        }
        cache.put(validated.cacheKey, analysis)
        return analysis
    }

    fun analyzeAuto(rawUrl: String, forceRefresh: Boolean = false): MediaAnalysis {
        val validated = PlatformDetector.validateAnySupportedUrl(rawUrl)
        return analyze(validated.canonicalUrl, validated.platform, forceRefresh)
    }

    private fun fetchDumpJson(
        url: String,
        platform: PlatformId,
        allowPlaylist: Boolean = false,
        flatPlaylist: Boolean = false,
    ): JSONObject {
        val req = YoutubeDLRequest(url).apply {
            addOption("--dump-single-json")
            addOption("--no-warnings")
            addOption("--skip-download")
            addOption("--socket-timeout", "20")
            if (allowPlaylist) {
                addOption("--yes-playlist")
                if (flatPlaylist) {
                    addOption("--flat-playlist")
                    addOption("--ignore-errors")
                }
            } else {
                addOption("--no-playlist")
            }
        }
        val response = try {
            YoutubeDL.getInstance().execute(req)
        } catch (e: Exception) {
            throw MediaAnalysisException(mapFriendlyError(e.message, platform))
        }
        val raw = response.out.trim()
        if (raw.isEmpty()) {
            throw MediaAnalysisException("No metadata was returned for this ${platform.displayName} link.")
        }
        return runCatching { JSONObject(raw) }.getOrElse {
            throw MediaAnalysisException("Could not parse ${platform.displayName} metadata response.")
        }
    }

    private fun analyzeYouTube(v: ValidatedPlatformUrl): MediaAnalysis {
        if (v.isPlaylist) {
            val info = fetchDumpJson(v.canonicalUrl, PlatformId.YOUTUBE, allowPlaylist = true, flatPlaylist = true)
            val entries = info.optJSONArray("entries") ?: JSONArray()
            if (entries.length() == 0) {
                throw MediaAnalysisException("This YouTube playlist has no accessible videos (it may be empty or private).")
            }
            val items = mutableListOf<PlaylistVideoItem>()
            for (i in 0 until entries.length()) {
                val e = entries.optJSONObject(i) ?: continue
                val vid = e.optString("id", "")
                val title = e.optString("title", "Video ${i + 1}")
                var url = e.optString("webpage_url").ifBlank { e.optString("url") }
                if (vid.isNotBlank() && !url.startsWith("http")) {
                    url = "https://www.youtube.com/watch?v=$vid"
                }
                val dur = e.optDouble("duration", -1.0).let { if (it >= 0) it.toInt() else null }
                val thumb = pickBestThumbUrl(e) ?: vid.takeIf { it.isNotBlank() }?.let { "https://i.ytimg.com/vi/$it/hqdefault.jpg" }
                val unavail = title == "[Private video]" || title == "[Deleted video]" || url.isBlank()
                val est = e.optLong("filesize_approx", -1L).takeIf { it > 0L }
                items.add(
                    PlaylistVideoItem(
                        index = i + 1,
                        videoId = vid.ifBlank { "item_${i + 1}" },
                        title = title,
                        url = url,
                        creator = e.optString("channel").ifBlank { e.optString("uploader") },
                        durationSeconds = dur,
                        thumbnailUrl = thumb,
                        estimatedBytes = est,
                        selected = !unavail,
                        isUnavailable = unavail,
                    )
                )
            }
            val creator = info.optString("channel").ifBlank { info.optString("uploader", "YouTube Creator") }
            return MediaAnalysis(
                platform = PlatformId.YOUTUBE,
                mediaId = info.optString("id"),
                canonicalUrl = v.canonicalUrl,
                mediaType = MediaType.PLAYLIST,
                title = info.optString("title", "YouTube Playlist"),
                creator = creator,
                description = info.optString("description").trim(),
                thumbnailUrl = pickBestThumbUrl(info) ?: items.firstOrNull()?.thumbnailUrl,
                thumbnails = extractThumbnails(info),
                playlistItems = items,
                extraMetadata = mapOf("Content Type" to "Playlist (${items.size} videos)", "Creator" to creator),
            )
        }

        val info = fetchDumpJson(v.canonicalUrl, PlatformId.YOUTUBE)
        val duration = info.optDouble("duration", -1.0).let { if (it >= 0) it.toInt() else null }
        val parsed = parseStreams(info, duration)
        if (parsed.videoOptions.isEmpty() && parsed.audioOptions.isEmpty()) {
            throw MediaAnalysisException("No downloadable YouTube video or audio formats were found.")
        }
        val extra = linkedMapOf<String, String>()
        val views = info.optLong("view_count", -1L)
        if (views > 0) extra["Views"] = "%,d".format(views)
        if ("/shorts/" in v.canonicalUrl) extra["Content Type"] = "YouTube Short"
        val rawDate = info.optString("upload_date").takeIf { it.isNotBlank() }

        return MediaAnalysis(
            platform = PlatformId.YOUTUBE,
            mediaId = info.optString("id"),
            canonicalUrl = v.canonicalUrl,
            mediaType = MediaType.VIDEO,
            title = info.optString("title", "Untitled Video"),
            creator = info.optString("channel").ifBlank { info.optString("uploader", "Unknown Channel") },
            creatorHandle = info.optString("uploader_id").takeIf { it.isNotBlank() },
            durationSeconds = duration,
            uploadDateRaw = rawDate,
            uploadDateDisplay = formatUploadDate(rawDate, info.optLong("timestamp", -1L)),
            description = info.optString("description").trim(),
            thumbnailUrl = pickBestThumbUrl(info),
            thumbnails = extractThumbnails(info),
            hasHdr = parsed.hdrLabels.isNotEmpty(),
            hdrLabels = parsed.hdrLabels,
            availableResolutions = parsed.resolutions,
            availableContainers = parsed.containers,
            availableCodecs = parsed.codecs,
            sourceAudioStreams = parsed.audioStreamLabels,
            videoOptions = parsed.videoOptions,
            audioOptions = parsed.audioOptions,
            extraMetadata = extra,
            isLive = info.optBoolean("is_live", false),
        )
    }

    private fun analyzeTikTok(v: ValidatedPlatformUrl): MediaAnalysis {
        val info = fetchDumpJson(v.canonicalUrl, PlatformId.TIKTOK)
        val duration = info.optDouble("duration", -1.0).let { if (it >= 0) it.toInt() else null }
        val parsed = parseStreams(info, duration, detectTikTokWatermark = true)
        if (parsed.videoOptions.isEmpty() && parsed.audioOptions.isEmpty()) {
            throw MediaAnalysisException("No downloadable TikTok streams were found for this link.")
        }
        val hasClean = parsed.videoOptions.any { !it.isWatermarked }
        val creator = info.optString("creator").ifBlank { info.optString("uploader", "TikTok Creator") }
        val rawHandle = info.optString("uploader_id").ifBlank { info.optString("uploader") }
        val handle = rawHandle.takeIf { it.isNotBlank() }?.let { "@${it.trimStart('@')}" }

        val extra = linkedMapOf<String, String>()
        if (handle != null) extra["Creator Handle"] = handle
        val track = info.optString("track")
        if (track.isNotBlank()) {
            val artist = info.optString("artist")
            extra["Sound"] = if (artist.isNotBlank()) "$track — $artist" else track
        }
        val views = info.optLong("view_count", -1L)
        if (views > 0) extra["Views"] = "%,d".format(views)
        if (parsed.videoOptions.isNotEmpty()) {
            extra["Watermark"] = if (hasClean) "Clean (no watermark) source available" else "Only watermarked source available"
        }

        val rawDate = info.optString("upload_date").takeIf { it.isNotBlank() }
        return MediaAnalysis(
            platform = PlatformId.TIKTOK,
            mediaId = info.optString("id"),
            canonicalUrl = info.optString("webpage_url").ifBlank { v.canonicalUrl },
            mediaType = MediaType.VIDEO,
            title = info.optString("title").ifBlank { info.optString("description", "TikTok Video") }.take(140),
            creator = creator,
            creatorHandle = handle,
            durationSeconds = duration,
            uploadDateRaw = rawDate,
            uploadDateDisplay = formatUploadDate(rawDate, info.optLong("timestamp", -1L)),
            description = info.optString("description").trim(),
            thumbnailUrl = pickBestThumbUrl(info),
            thumbnails = extractThumbnails(info),
            availableResolutions = parsed.resolutions,
            availableContainers = parsed.containers,
            availableCodecs = parsed.codecs,
            sourceAudioStreams = parsed.audioStreamLabels,
            videoOptions = parsed.videoOptions,
            audioOptions = parsed.audioOptions,
            extraMetadata = extra,
            hasWatermarkFreeOption = hasClean,
        )
    }

    private fun analyzeInstagram(v: ValidatedPlatformUrl): MediaAnalysis {
        val info = fetchDumpJson(v.canonicalUrl, PlatformId.INSTAGRAM, allowPlaylist = true)
        val creator = info.optString("uploader").ifBlank { info.optString("channel", "Instagram Creator") }
        val handle = info.optString("uploader_id").takeIf { it.isNotBlank() }?.let { "@${it.trimStart('@')}" }
        val rawDate = info.optString("upload_date").takeIf { it.isNotBlank() }
        val uploadDate = formatUploadDate(rawDate, info.optLong("timestamp", -1L))
        val description = info.optString("description").trim()
        val title = info.optString("title").ifBlank { description.ifBlank { "Instagram Post" } }.take(140)

        val entries = info.optJSONArray("entries")
        if (entries != null && entries.length() > 0) {
            val carousel = mutableListOf<CarouselItem>()
            for (i in 0 until entries.length()) {
                val e = entries.optJSONObject(i) ?: continue
                val dur = e.optDouble("duration", -1.0).let { if (it > 0) it.toInt() else null }
                val parsed = parseStreams(e, dur)
                if (parsed.videoOptions.isNotEmpty()) {
                    carousel.add(
                        CarouselItem(
                            index = i + 1,
                            itemId = e.optString("id", "item_${i + 1}"),
                            mediaType = MediaType.VIDEO,
                            title = e.optString("title", "$title (${i + 1})"),
                            sourceUrl = e.optString("webpage_url").ifBlank { e.optString("url").ifBlank { v.canonicalUrl } },
                            thumbnailUrl = pickBestThumbUrl(e),
                            durationSeconds = dur,
                            videoOptions = parsed.videoOptions,
                        )
                    )
                } else {
                    val imgOpt = buildImageOption(e)
                    if (imgOpt != null) {
                        carousel.add(
                            CarouselItem(
                                index = i + 1,
                                itemId = e.optString("id", "item_${i + 1}"),
                                mediaType = MediaType.IMAGE,
                                title = e.optString("title", "$title (${i + 1})"),
                                sourceUrl = imgOpt.url,
                                thumbnailUrl = imgOpt.url,
                                imageOptions = listOf(imgOpt),
                            )
                        )
                    }
                }
            }
            if (carousel.isEmpty()) throw MediaAnalysisException("No downloadable items were found in this Instagram carousel.")
            return MediaAnalysis(
                platform = PlatformId.INSTAGRAM,
                mediaId = info.optString("id"),
                canonicalUrl = v.canonicalUrl,
                mediaType = MediaType.CAROUSEL,
                title = title,
                creator = creator,
                creatorHandle = handle,
                uploadDateRaw = rawDate,
                uploadDateDisplay = uploadDate,
                description = description,
                thumbnailUrl = carousel.firstOrNull()?.thumbnailUrl ?: pickBestThumbUrl(info),
                thumbnails = extractThumbnails(info),
                carouselItems = carousel,
                extraMetadata = buildMap {
                    put("Content Type", "Carousel (${carousel.size} items)")
                    if (handle != null) put("Account", handle)
                },
            )
        }

        val duration = info.optDouble("duration", -1.0).let { if (it >= 0) it.toInt() else null }
        val parsed = parseStreams(info, duration)
        if (parsed.videoOptions.isNotEmpty()) {
            val kind = if ("/reel" in v.canonicalUrl.lowercase()) "Reel" else "Video"
            return MediaAnalysis(
                platform = PlatformId.INSTAGRAM,
                mediaId = info.optString("id"),
                canonicalUrl = v.canonicalUrl,
                mediaType = MediaType.VIDEO,
                title = title,
                creator = creator,
                creatorHandle = handle,
                durationSeconds = duration,
                uploadDateRaw = rawDate,
                uploadDateDisplay = uploadDate,
                description = description,
                thumbnailUrl = pickBestThumbUrl(info),
                thumbnails = extractThumbnails(info),
                availableResolutions = parsed.resolutions,
                availableContainers = parsed.containers,
                availableCodecs = parsed.codecs,
                sourceAudioStreams = parsed.audioStreamLabels,
                videoOptions = parsed.videoOptions,
                audioOptions = parsed.audioOptions,
                extraMetadata = buildMap {
                    put("Content Type", kind)
                    if (handle != null) put("Account", handle)
                },
            )
        }

        val imgOpt = buildImageOption(info)
            ?: throw MediaAnalysisException("No downloadable Instagram media formats were found.")
        return MediaAnalysis(
            platform = PlatformId.INSTAGRAM,
            mediaId = info.optString("id"),
            canonicalUrl = v.canonicalUrl,
            mediaType = MediaType.IMAGE,
            title = title,
            creator = creator,
            creatorHandle = handle,
            uploadDateRaw = rawDate,
            uploadDateDisplay = uploadDate,
            description = description,
            thumbnailUrl = imgOpt.url,
            thumbnails = extractThumbnails(info),
            imageOptions = listOf(imgOpt),
            extraMetadata = buildMap {
                put("Content Type", "Image")
                if (handle != null) put("Account", handle)
            },
        )
    }

    private fun analyzeTwitter(v: ValidatedPlatformUrl): MediaAnalysis {
        val info = fetchDumpJson(v.canonicalUrl, PlatformId.TWITTER)
        val duration = info.optDouble("duration", -1.0).let { if (it >= 0) it.toInt() else null }
        val fmts = info.optJSONArray("formats") ?: JSONArray()
        var isGif = false
        for (i in 0 until fmts.length()) {
            val f = fmts.optJSONObject(i) ?: continue
            if ("tweet_video" in f.optString("url").lowercase()) {
                isGif = true
                break
            }
        }
        val parsed = parseStreams(info, duration, offerGifConversion = isGif)
        if (parsed.videoOptions.isEmpty() && parsed.audioOptions.isEmpty()) {
            throw MediaAnalysisException("No downloadable video or GIF streams were found in this X post.")
        }
        val handle = info.optString("uploader_id").takeIf { it.isNotBlank() }?.let { "@${it.trimStart('@')}" }
        val extra = linkedMapOf("Content Type" to if (isGif) "Animated GIF" else "Video")
        if (handle != null) extra["Author Handle"] = handle
        val likes = info.optLong("like_count", -1L)
        if (likes > 0) extra["Likes"] = "%,d".format(likes)
        val rawDate = info.optString("upload_date").takeIf { it.isNotBlank() }

        return MediaAnalysis(
            platform = PlatformId.TWITTER,
            mediaId = info.optString("id"),
            canonicalUrl = info.optString("webpage_url").ifBlank { v.canonicalUrl },
            mediaType = if (isGif) MediaType.GIF else MediaType.VIDEO,
            title = info.optString("title").ifBlank { info.optString("description", "X Post") }.take(140),
            creator = info.optString("uploader").ifBlank { info.optString("channel", "X User") },
            creatorHandle = handle,
            durationSeconds = duration,
            uploadDateRaw = rawDate,
            uploadDateDisplay = formatUploadDate(rawDate, info.optLong("timestamp", -1L)),
            description = info.optString("description").trim(),
            thumbnailUrl = pickBestThumbUrl(info),
            thumbnails = extractThumbnails(info),
            availableResolutions = parsed.resolutions,
            availableContainers = parsed.containers,
            availableCodecs = parsed.codecs,
            sourceAudioStreams = if (isGif) emptyList() else parsed.audioStreamLabels,
            videoOptions = parsed.videoOptions,
            audioOptions = if (isGif) emptyList() else parsed.audioOptions,
            extraMetadata = extra,
        )
    }

    private fun analyzeFacebook(v: ValidatedPlatformUrl): MediaAnalysis {
        val info = fetchDumpJson(v.canonicalUrl, PlatformId.FACEBOOK)
        val duration = info.optDouble("duration", -1.0).let { if (it >= 0) it.toInt() else null }
        val parsed = parseStreams(info, duration)
        if (parsed.videoOptions.isEmpty() && parsed.audioOptions.isEmpty()) {
            throw MediaAnalysisException("No downloadable Facebook video streams were found.")
        }
        val isReel = "/reel" in v.canonicalUrl.lowercase() || "/share/r/" in v.canonicalUrl.lowercase()
        val extra = linkedMapOf("Content Type" to if (isReel) "Facebook Reel" else "Facebook Video")
        val views = info.optLong("view_count", -1L)
        if (views > 0) extra["Views"] = "%,d".format(views)
        val rawDate = info.optString("upload_date").takeIf { it.isNotBlank() }

        return MediaAnalysis(
            platform = PlatformId.FACEBOOK,
            mediaId = info.optString("id"),
            canonicalUrl = info.optString("webpage_url").ifBlank { v.canonicalUrl },
            mediaType = MediaType.VIDEO,
            title = info.optString("title").ifBlank { info.optString("description", "Facebook Video") }.take(140),
            creator = info.optString("uploader").ifBlank { info.optString("channel", "Facebook Page") },
            durationSeconds = duration,
            uploadDateRaw = rawDate,
            uploadDateDisplay = formatUploadDate(rawDate, info.optLong("timestamp", -1L)),
            description = info.optString("description").trim(),
            thumbnailUrl = pickBestThumbUrl(info),
            thumbnails = extractThumbnails(info),
            availableResolutions = parsed.resolutions,
            availableContainers = parsed.containers,
            availableCodecs = parsed.codecs,
            sourceAudioStreams = parsed.audioStreamLabels,
            videoOptions = parsed.videoOptions,
            audioOptions = parsed.audioOptions,
            extraMetadata = extra,
        )
    }

    private fun analyzeReddit(v: ValidatedPlatformUrl): MediaAnalysis {
        val uri = java.net.URI(v.canonicalUrl)
        val host = (uri.host ?: "").lowercase()
        if (host == "i.redd.it") {
            val ext = extFromUrl(v.canonicalUrl, "jpg")
            val isGif = ext == "gif"
            val imgOpt = ImageOption(url = v.canonicalUrl, ext = ext, label = "Original ${ext.uppercase()}")
            return MediaAnalysis(
                platform = PlatformId.REDDIT,
                mediaId = uri.path.trim('/'),
                canonicalUrl = v.canonicalUrl,
                mediaType = if (isGif) MediaType.GIF else MediaType.IMAGE,
                title = "Reddit ${if (isGif) "GIF" else "Image"} (${uri.path.trim('/')})",
                creator = "Reddit",
                thumbnailUrl = v.canonicalUrl,
                thumbnails = listOf(ThumbnailInfo(url = v.canonicalUrl, ext = ext, label = "Original")),
                imageOptions = listOf(imgOpt),
                extraMetadata = mapOf("Content Type" to if (isGif) "Animated GIF" else "Image"),
            )
        }

        return try {
            val info = fetchDumpJson(v.canonicalUrl, PlatformId.REDDIT, allowPlaylist = true)
            val entries = info.optJSONArray("entries")
            if (entries != null && entries.length() > 0) {
                val items = mutableListOf<CarouselItem>()
                for (i in 0 until entries.length()) {
                    val e = entries.optJSONObject(i) ?: continue
                    val dur = e.optDouble("duration", -1.0).let { if (it > 0) it.toInt() else null }
                    val parsed = parseStreams(e, dur)
                    if (parsed.videoOptions.isNotEmpty()) {
                        items.add(
                            CarouselItem(
                                index = i + 1,
                                itemId = e.optString("id", "item_${i + 1}"),
                                mediaType = MediaType.VIDEO,
                                title = e.optString("title", "Reddit Item ${i + 1}"),
                                sourceUrl = e.optString("webpage_url").ifBlank { e.optString("url").ifBlank { v.canonicalUrl } },
                                thumbnailUrl = pickBestThumbUrl(e),
                                durationSeconds = dur,
                                videoOptions = parsed.videoOptions,
                            )
                        )
                    }
                }
                if (items.isNotEmpty()) {
                    return MediaAnalysis(
                        platform = PlatformId.REDDIT,
                        mediaId = info.optString("id"),
                        canonicalUrl = v.canonicalUrl,
                        mediaType = MediaType.CAROUSEL,
                        title = info.optString("title", "Reddit Gallery"),
                        creator = info.optString("uploader", "Reddit"),
                        thumbnailUrl = items.firstOrNull()?.thumbnailUrl,
                        carouselItems = items,
                        extraMetadata = mapOf("Content Type" to "Gallery (${items.size} items)"),
                    )
                }
            }

            val duration = info.optDouble("duration", -1.0).let { if (it >= 0) it.toInt() else null }
            val fmts = info.optJSONArray("formats") ?: JSONArray()
            var hasAudioInFormats = false
            for (i in 0 until fmts.length()) {
                val ac = fmts.optJSONObject(i)?.optString("acodec")
                if (!ac.isNullOrBlank() && ac != "none") {
                    hasAudioInFormats = true
                    break
                }
            }
            val isSilentGif = info.optBoolean("is_gif", false) || (!hasAudioInFormats && fmts.length() > 0)
            val parsed = parseStreams(info, duration, offerGifConversion = isSilentGif)
            if (parsed.videoOptions.isEmpty() && parsed.audioOptions.isEmpty()) {
                throw MediaAnalysisException("No downloadable video streams were found in this Reddit post.")
            }
            val subRaw = info.optString("subreddit").trim()
            val subreddit = if (subRaw.isNotEmpty() && !subRaw.startsWith("r/")) "r/$subRaw" else subRaw.ifEmpty { "Reddit" }
            val upRaw = info.optString("uploader").trim()
            val author = upRaw.takeIf { it.isNotEmpty() }?.let { "u/${it.removePrefix("u/")}" }
            val extra = linkedMapOf(
                "Subreddit" to subreddit,
                "Content Type" to if (isSilentGif) "GIF / Silent Loop" else "Reddit Video",
            )
            if (author != null) extra["Author"] = author
            if (parsed.videoOptions.any { it.needsFfmpegMerge }) {
                extra["Audio Merge"] = "Separate audio + video merged with FFmpeg"
            }
            val rawDate = info.optString("upload_date").takeIf { it.isNotBlank() }

            MediaAnalysis(
                platform = PlatformId.REDDIT,
                mediaId = info.optString("id"),
                canonicalUrl = info.optString("webpage_url").ifBlank { v.canonicalUrl },
                mediaType = if (isSilentGif) MediaType.GIF else MediaType.VIDEO,
                title = info.optString("title", "Reddit Post").take(160),
                creator = subreddit,
                creatorHandle = author,
                durationSeconds = duration,
                uploadDateRaw = rawDate,
                uploadDateDisplay = formatUploadDate(rawDate, info.optLong("timestamp", -1L)),
                description = info.optString("description").trim(),
                thumbnailUrl = pickBestThumbUrl(info),
                thumbnails = extractThumbnails(info),
                availableResolutions = parsed.resolutions,
                availableContainers = parsed.containers,
                availableCodecs = parsed.codecs,
                sourceAudioStreams = parsed.audioStreamLabels,
                videoOptions = parsed.videoOptions,
                audioOptions = parsed.audioOptions,
                extraMetadata = extra,
            )
        } catch (err: MediaAnalysisException) {
            fetchRedditPostJsonFallback(v.canonicalUrl) ?: throw err
        }
    }

    private fun fetchRedditPostJsonFallback(canonicalUrl: String): MediaAnalysis? {
        return runCatching {
            val uri = java.net.URI(canonicalUrl)
            if ("reddit.com" !in (uri.host ?: "").lowercase() || "/comments/" !in (uri.path ?: "")) return null
            val jsonUrl = "https://www.reddit.com${uri.path.trimEnd('/')}.json"
            val conn = (URL(jsonUrl).openConnection() as HttpURLConnection).apply {
                setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 14) FETCH/3.0")
                connectTimeout = 12_000
                readTimeout = 12_000
            }
            if (conn.responseCode != 200) return null
            val text = conn.inputStream.bufferedReader().use { it.readText() }
            val post = JSONArray(text).getJSONObject(0)
                .getJSONObject("data").getJSONArray("children")
                .getJSONObject(0).getJSONObject("data")

            val title = post.optString("title", "Reddit Post")
            val subreddit = post.optString("subreddit_name_prefixed").ifBlank { "r/${post.optString("subreddit", "reddit")}" }
            val author = "u/${post.optString("author", "unknown")}"
            val uploadDate = formatUploadDate(null, post.optLong("created_utc", -1L))
            val selftext = post.optString("selftext").trim()
            val extra = linkedMapOf("Subreddit" to subreddit, "Author" to author)
            val score = post.optInt("score", -1)
            if (score >= 0) extra["Score"] = "%,d".format(score)

            if (post.optBoolean("is_gallery", false)) {
                val mediaMeta = post.optJSONObject("media_metadata") ?: return null
                val galleryItems = post.optJSONObject("gallery_data")?.optJSONArray("items")
                val ids = mutableListOf<String>()
                if (galleryItems != null) {
                    for (i in 0 until galleryItems.length()) {
                        galleryItems.optJSONObject(i)?.optString("media_id")?.takeIf { it.isNotBlank() }?.let { ids.add(it) }
                    }
                } else {
                    mediaMeta.keys().forEach { ids.add(it) }
                }

                val carousel = mutableListOf<CarouselItem>()
                ids.forEachIndexed { idx, mid ->
                    val src = mediaMeta.optJSONObject(mid)?.optJSONObject("s") ?: return@forEachIndexed
                    val rawU = src.optString("u").ifBlank { src.optString("gif") }.replace("&amp;", "&")
                    if (rawU.isBlank()) return@forEachIndexed
                    val ext = if (src.optString("gif").isNotBlank()) "gif" else extFromUrl(rawU, "jpg")
                    val mtype = if (ext == "gif") MediaType.GIF else MediaType.IMAGE
                    val opt = ImageOption(
                        url = rawU,
                        ext = ext,
                        width = src.optInt("x", -1).takeIf { it > 0 },
                        height = src.optInt("y", -1).takeIf { it > 0 },
                        label = "Gallery ${ext.uppercase()}",
                    )
                    carousel.add(
                        CarouselItem(
                            index = idx + 1,
                            itemId = mid,
                            mediaType = mtype,
                            title = "$title (${idx + 1})",
                            sourceUrl = rawU,
                            thumbnailUrl = rawU,
                            imageOptions = listOf(opt),
                        )
                    )
                }
                if (carousel.isNotEmpty()) {
                    extra["Content Type"] = "Gallery (${carousel.size} items)"
                    return MediaAnalysis(
                        platform = PlatformId.REDDIT,
                        mediaId = post.optString("id"),
                        canonicalUrl = canonicalUrl,
                        mediaType = MediaType.CAROUSEL,
                        title = title,
                        creator = subreddit,
                        creatorHandle = author,
                        uploadDateDisplay = uploadDate,
                        description = selftext,
                        thumbnailUrl = carousel.first().thumbnailUrl,
                        carouselItems = carousel,
                        extraMetadata = extra,
                    )
                }
            }

            val destUrl = post.optString("url_overridden_by_dest").ifBlank { post.optString("url") }.replace("&amp;", "&")
            val ext = extFromUrl(destUrl, "")
            if (ext in imageExts || ext == "gif") {
                val isGif = ext == "gif"
                extra["Content Type"] = if (isGif) "Animated GIF" else "Image"
                val imgOpt = ImageOption(url = destUrl, ext = ext, label = "Original ${ext.uppercase()}")
                return MediaAnalysis(
                    platform = PlatformId.REDDIT,
                    mediaId = post.optString("id"),
                    canonicalUrl = canonicalUrl,
                    mediaType = if (isGif) MediaType.GIF else MediaType.IMAGE,
                    title = title,
                    creator = subreddit,
                    creatorHandle = author,
                    uploadDateDisplay = uploadDate,
                    description = selftext,
                    thumbnailUrl = destUrl,
                    thumbnails = listOf(ThumbnailInfo(url = destUrl, ext = ext, label = "Original")),
                    imageOptions = listOf(imgOpt),
                    extraMetadata = extra,
                )
            }
            null
        }.getOrNull()
    }

    // ------------------------------------------------------------------
    // Download Execution
    // ------------------------------------------------------------------
    fun download(
        spec: DownloadSpec,
        settings: AppSettings,
        workDir: File,
        processId: String,
        cancelFlag: AtomicBoolean,
        pauseFlag: AtomicBoolean,
        onProgress: (DownloadProgressUpdate) -> Unit,
    ): DownloadOutcome {
        workDir.mkdirs()
        val analysis = spec.analysis
        val treeUri = spec.customTreeUri?.takeIf { it.isNotBlank() }
            ?: settings.platformTreeUris[analysis.platform.id]?.takeIf { it.isNotBlank() }
            ?: settings.defaultTreeUri.takeIf { it.isNotBlank() }

        val subfolders = AutoOrganizer.resolveSubfolderSegments(settings, analysis, spec.mode)

        return when (spec.mode) {
            "image" -> downloadImage(spec, settings, workDir, subfolders, treeUri, cancelFlag, pauseFlag, onProgress)
            "carousel" -> downloadCarousel(spec, settings, workDir, subfolders, treeUri, processId, cancelFlag, pauseFlag, onProgress)
            else -> downloadYtDlpMedia(spec, settings, workDir, subfolders, treeUri, processId, cancelFlag, pauseFlag, onProgress)
        }
    }

    private fun downloadImage(
        spec: DownloadSpec,
        settings: AppSettings,
        workDir: File,
        subfolders: List<String>,
        treeUri: String?,
        cancelFlag: AtomicBoolean,
        pauseFlag: AtomicBoolean,
        onProgress: (DownloadProgressUpdate) -> Unit,
    ): DownloadOutcome {
        val imgOpt = spec.imageOption ?: spec.analysis.imageOptions.firstOrNull()
            ?: return DownloadOutcome(success = false, errorMessage = "No image option available.")
        val stem = spec.customFilenameStem?.takeIf { it.isNotBlank() }
            ?: SmartNamer.buildStem(
                settings.namingTemplate,
                spec.analysis,
                imgOpt.resolutionLabel,
                imgOpt.ext,
                settings.smartNamingEnabled,
            )

        val tempFile = File(workDir, "image_${System.currentTimeMillis()}.${imgOpt.ext}")
        onProgress(DownloadProgressUpdate("preparing", 0f, statusText = "Starting image download..."))
        try {
            streamUrlToFile(
                url = imgOpt.url,
                destFile = tempFile,
                rateLimitBps = settings.bandwidthLimitBps(),
                cancelFlag = cancelFlag,
                pauseFlag = pauseFlag,
                onProgress = onProgress,
            )
            val saved = AndroidStorageHelper.saveToDestination(
                context, tempFile, stem, imgOpt.ext, subfolders, treeUri
            )
            tempFile.delete()
            onProgress(DownloadProgressUpdate("finished", 100f, statusText = "Download complete!"))
            return DownloadOutcome(
                success = true,
                savedUri = saved.uri,
                savedDisplayPath = saved.displayPath,
                savedFileName = saved.fileName,
                formatLabel = imgOpt.ext.uppercase(),
                fileSizeBytes = saved.sizeBytes,
            )
        } catch (_: PausedMarker) {
            tempFile.delete()
            return DownloadOutcome(success = false, paused = true)
        } catch (_: CancelledMarker) {
            tempFile.delete()
            return DownloadOutcome(success = false, cancelled = true)
        } catch (e: Exception) {
            tempFile.delete()
            return DownloadOutcome(
                success = false,
                errorMessage = "Image download failed: ${e.message}",
                isTransientNetworkError = isTransientError(e.message),
            )
        }
    }

    private fun downloadCarousel(
        spec: DownloadSpec,
        settings: AppSettings,
        workDir: File,
        subfolders: List<String>,
        treeUri: String?,
        processId: String,
        cancelFlag: AtomicBoolean,
        pauseFlag: AtomicBoolean,
        onProgress: (DownloadProgressUpdate) -> Unit,
    ): DownloadOutcome {
        val selected = (spec.carouselItems.ifEmpty { spec.analysis.carouselItems }).filter { it.selected }
        if (selected.isEmpty()) {
            return DownloadOutcome(success = false, errorMessage = "Select at least one carousel item.")
        }

        val baseStem = spec.customFilenameStem?.takeIf { it.isNotBlank() }
            ?: SmartNamer.sanitizeComponent(spec.analysis.title, 80, "carousel")

        val savedResults = mutableListOf<com.fetch.downloader.core.files.SavedMediaResult>()
        val total = selected.size

        for ((idx, item) in selected.withIndex()) {
            if (cancelFlag.get()) return DownloadOutcome(success = false, cancelled = true)
            if (pauseFlag.get()) return DownloadOutcome(success = false, paused = true)

            val span = 100f / total
            val offset = idx * span
            val itemStem = "$baseStem - %02d".format(item.index)

            try {
                if ((item.mediaType == MediaType.IMAGE || item.mediaType == MediaType.GIF) && item.imageOptions.isNotEmpty()) {
                    val img = item.imageOptions.first()
                    val tempFile = File(workDir, "car_${item.index}.${img.ext}")
                    streamUrlToFile(
                        url = img.url,
                        destFile = tempFile,
                        rateLimitBps = settings.bandwidthLimitBps(),
                        cancelFlag = cancelFlag,
                        pauseFlag = pauseFlag,
                        onProgress = { p ->
                            onProgress(
                                p.copy(
                                    percent = minOf(100f, offset + (p.percent / 100f) * span),
                                    statusText = "Item ${idx + 1}/$total: ${p.statusText}",
                                )
                            )
                        },
                    )
                    savedResults.add(AndroidStorageHelper.saveToDestination(context, tempFile, itemStem, img.ext, subfolders, treeUri))
                    tempFile.delete()
                } else if (item.videoOptions.isNotEmpty()) {
                    val vopt = item.videoOptions.first()
                    val itemWork = File(workDir, "item_${item.index}").apply { mkdirs() }
                    val outFile = runYtDlpFile(
                        url = item.sourceUrl,
                        workDir = itemWork,
                        formatSelector = vopt.selectorString,
                        mergeContainer = if (vopt.needsFfmpegMerge) vopt.container else null,
                        targetExt = vopt.container,
                        rateLimitBps = settings.bandwidthLimitBps(),
                        processId = "${processId}_${item.index}",
                        onProgress = { p ->
                            onProgress(
                                p.copy(
                                    percent = minOf(100f, offset + (p.percent / 100f) * span),
                                    statusText = "Item ${idx + 1}/$total: ${p.statusText}",
                                )
                            )
                        },
                    )
                    savedResults.add(AndroidStorageHelper.saveToDestination(context, outFile, itemStem, vopt.container, subfolders, treeUri))
                    itemWork.deleteRecursively()
                }
            } catch (_: PausedMarker) {
                return DownloadOutcome(success = false, paused = true)
            } catch (_: CancelledMarker) {
                return DownloadOutcome(success = false, cancelled = true)
            } catch (e: Exception) {
                if (pauseFlag.get()) return DownloadOutcome(success = false, paused = true)
                if (cancelFlag.get()) return DownloadOutcome(success = false, cancelled = true)
                return DownloadOutcome(
                    success = false,
                    errorMessage = "Carousel item ${idx + 1} failed: ${e.message}",
                    isTransientNetworkError = isTransientError(e.message),
                )
            }
        }

        val totalSize = savedResults.sumOf { it.sizeBytes }
        val first = savedResults.firstOrNull()
        onProgress(DownloadProgressUpdate("finished", 100f, statusText = "Downloaded ${savedResults.size} items"))
        return DownloadOutcome(
            success = true,
            savedUri = first?.uri,
            savedDisplayPath = first?.displayPath,
            savedFileName = first?.fileName,
            formatLabel = "Carousel (${savedResults.size} files)",
            fileSizeBytes = totalSize,
        )
    }

    private fun downloadYtDlpMedia(
        spec: DownloadSpec,
        settings: AppSettings,
        workDir: File,
        subfolders: List<String>,
        treeUri: String?,
        processId: String,
        cancelFlag: AtomicBoolean,
        pauseFlag: AtomicBoolean,
        onProgress: (DownloadProgressUpdate) -> Unit,
    ): DownloadOutcome {
        val targetExt: String
        val formatSelector: String
        val mergeContainer: String?
        val audioExtractCodec: String?
        val audioQuality: String?
        val formatLabel: String
        val resolutionForName: String
        val convertToGif: Boolean

        if (spec.mode == "video") {
            val vopt = spec.videoOption
                ?: return DownloadOutcome(success = false, errorMessage = "Select a video quality first.")
            convertToGif = vopt.convertToGif
            targetExt = if (convertToGif) "gif" else vopt.container
            formatSelector = vopt.selectorString
            mergeContainer = if (vopt.needsFfmpegMerge) vopt.container else null
            audioExtractCodec = null
            audioQuality = null
            formatLabel = "${targetExt.uppercase()} · ${vopt.resolutionLabel}"
            resolutionForName = vopt.resolutionLabel
        } else {
            val aopt = spec.audioOption
                ?: return DownloadOutcome(success = false, errorMessage = "Select an audio format first.")
            convertToGif = false
            targetExt = aopt.targetContainer
            formatSelector = aopt.sourceFormatId
            mergeContainer = null
            audioExtractCodec = if (aopt.requiresTranscode) aopt.targetContainer else null
            audioQuality = if (aopt.requiresTranscode) aopt.bitrateKbps.toString() else null
            formatLabel = "${targetExt.uppercase()} · ${aopt.bitrateKbps} kbps"
            resolutionForName = "${aopt.bitrateKbps}kbps"
        }

        val stem = spec.customFilenameStem?.takeIf { it.isNotBlank() }
            ?: SmartNamer.buildStem(
                settings.namingTemplate,
                spec.analysis,
                resolutionForName,
                targetExt,
                settings.smartNamingEnabled,
            )

        onProgress(DownloadProgressUpdate("preparing", 0f, statusText = "Starting download..."))

        return try {
            val rawExt = if (convertToGif) "mp4" else targetExt
            var downloadedTemp = runYtDlpFile(
                url = spec.analysis.canonicalUrl,
                workDir = workDir,
                formatSelector = formatSelector,
                mergeContainer = mergeContainer,
                targetExt = rawExt,
                rateLimitBps = settings.bandwidthLimitBps(),
                processId = processId,
                audioExtractCodec = audioExtractCodec,
                audioQuality = audioQuality,
                onProgress = onProgress,
            )

            if (convertToGif) {
                onProgress(DownloadProgressUpdate("converting", 94f, statusText = "Converting to GIF with FFmpeg..."))
                val gifTemp = File(workDir, "output.gif")
                val res = FFmpegRunner.execute(
                    context = context,
                    args = listOf(
                        "-y", "-i", downloadedTemp.absolutePath,
                        "-vf", "fps=15,scale=iw:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse",
                        gifTemp.absolutePath,
                    ),
                )
                downloadedTemp.delete()
                if (res.exitCode != 0 || !gifTemp.exists()) {
                    throw IllegalStateException("FFmpeg GIF conversion failed.")
                }
                downloadedTemp = gifTemp
            }

            val saved = AndroidStorageHelper.saveToDestination(
                context, downloadedTemp, stem, targetExt, subfolders, treeUri
            )
            workDir.deleteRecursively()
            onProgress(DownloadProgressUpdate("finished", 100f, statusText = "Download complete!"))
            DownloadOutcome(
                success = true,
                savedUri = saved.uri,
                savedDisplayPath = saved.displayPath,
                savedFileName = saved.fileName,
                formatLabel = formatLabel,
                fileSizeBytes = saved.sizeBytes,
            )
        } catch (e: Exception) {
            if (pauseFlag.get()) {
                onProgress(DownloadProgressUpdate("paused", 0f, statusText = "Paused"))
                return DownloadOutcome(success = false, paused = true)
            }
            if (cancelFlag.get()) {
                workDir.deleteRecursively()
                onProgress(DownloadProgressUpdate("cancelled", 0f, statusText = "Cancelled"))
                return DownloadOutcome(success = false, cancelled = true)
            }
            val friendly = mapFriendlyError(e.message, spec.analysis.platform)
            onProgress(DownloadProgressUpdate("error", 0f, statusText = friendly))
            DownloadOutcome(
                success = false,
                errorMessage = friendly,
                isTransientNetworkError = isTransientError(e.message),
            )
        }
    }

    private fun runYtDlpFile(
        url: String,
        workDir: File,
        formatSelector: String,
        mergeContainer: String?,
        targetExt: String,
        rateLimitBps: Long?,
        processId: String,
        audioExtractCodec: String? = null,
        audioQuality: String? = null,
        onProgress: (DownloadProgressUpdate) -> Unit,
    ): File {
        val outTemplate = File(workDir, "media.%(ext)s").absolutePath
        val req = YoutubeDLRequest(url).apply {
            addOption("--no-playlist")
            addOption("--no-warnings")
            addOption("--continue")
            addOption("--newline")
            addOption("--socket-timeout", "20")
            addOption("-f", formatSelector)
            addOption("-o", outTemplate)
            if (rateLimitBps != null && rateLimitBps > 0) {
                addOption("--limit-rate", rateLimitBps.toString())
            }
            if (!mergeContainer.isNullOrBlank()) {
                addOption("--merge-output-format", mergeContainer)
            }
            if (!audioExtractCodec.isNullOrBlank()) {
                addOption("-x")
                addOption("--audio-format", audioExtractCodec)
                if (!audioQuality.isNullOrBlank()) {
                    addOption("--audio-quality", "${audioQuality}K")
                }
            }
        }

        YoutubeDL.getInstance().execute(req, processId) { progress, etaInSeconds, line ->
            val pct = if (progress >= 0f) progress.coerceIn(0f, 100f) else 0f
            val stage = when {
                "Merger" in line || "ffmpeg" in line.lowercase() -> "merging"
                "ExtractAudio" in line -> "converting"
                else -> "downloading"
            }
            val speedBps = parseSpeedFromLine(line)
            val statusTxt = when (stage) {
                "merging" -> "Merging streams with FFmpeg..."
                "converting" -> "Converting audio..."
                else -> "Downloading..."
            }
            onProgress(
                DownloadProgressUpdate(
                    stage = stage,
                    percent = pct,
                    speedBytesPerSec = speedBps,
                    etaSeconds = etaInSeconds.toInt().takeIf { it >= 0 },
                    statusText = statusTxt,
                )
            )
        }

        val expected = File(workDir, "media.$targetExt")
        if (expected.exists()) return expected
        val fallback = workDir.listFiles()?.firstOrNull {
            it.isFile && !it.name.endsWith(".part") && !it.name.endsWith(".ytdl")
        }
        return fallback ?: throw IllegalStateException("Downloaded output file was not created.")
    }

    private fun parseSpeedFromLine(line: String): Double? {
        val m = Regex("""at\s+([0-9.]+)\s*(KiB|MiB|GiB|KB|MB|GB|B)/s""", RegexOption.IGNORE_CASE).find(line)
            ?: return null
        val value = m.groupValues[1].toDoubleOrNull() ?: return null
        return when (m.groupValues[2].lowercase()) {
            "kib", "kb" -> value * 1024.0
            "mib", "mb" -> value * 1024.0 * 1024.0
            "gib", "gb" -> value * 1024.0 * 1024.0 * 1024.0
            else -> value
        }
    }

    private fun streamUrlToFile(
        url: String,
        destFile: File,
        rateLimitBps: Long?,
        cancelFlag: AtomicBoolean,
        pauseFlag: AtomicBoolean,
        onProgress: (DownloadProgressUpdate) -> Unit,
    ) {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 14) FETCH/3.0")
            connectTimeout = 20_000
            readTimeout = 20_000
        }
        val total = conn.contentLengthLong.takeIf { it > 0L }
        var downloaded = 0L
        val startMs = System.currentTimeMillis()
        var lastEmit = 0L
        var windowBytes = 0L
        var windowStart = startMs

        conn.inputStream.use { inp ->
            destFile.outputStream().use { out ->
                val buf = ByteArray(64 * 1024)
                while (true) {
                    if (cancelFlag.get()) throw CancelledMarker()
                    if (pauseFlag.get()) throw PausedMarker()
                    val read = inp.read(buf)
                    if (read <= 0) break
                    out.write(buf, 0, read)
                    downloaded += read
                    windowBytes += read

                    if (rateLimitBps != null && rateLimitBps > 0) {
                        val elapsedMs = System.currentTimeMillis() - windowStart
                        val expectedMs = (windowBytes * 1000.0 / rateLimitBps).toLong()
                        if (expectedMs > elapsedMs) {
                            Thread.sleep(minOf(400L, expectedMs - elapsedMs))
                        }
                        if (System.currentTimeMillis() - windowStart >= 1000L) {
                            windowBytes = 0L
                            windowStart = System.currentTimeMillis()
                        }
                    }

                    val now = System.currentTimeMillis()
                    if (now - lastEmit >= 70L || (total != null && downloaded >= total)) {
                        lastEmit = now
                        val elapsedSec = maxOf(0.01, (now - startMs) / 1000.0)
                        val speed = downloaded / elapsedSec
                        val pct = if (total != null && total > 0) {
                            (downloaded.toFloat() / total.toFloat()) * 100f
                        } else 50f
                        val eta = if (total != null && speed > 0) ((total - downloaded) / speed).toInt() else null
                        onProgress(
                            DownloadProgressUpdate(
                                stage = "downloading",
                                percent = pct.coerceIn(0f, 100f),
                                downloadedBytes = downloaded,
                                totalBytes = total,
                                speedBytesPerSec = speed,
                                etaSeconds = eta,
                                statusText = "Downloading...",
                            )
                        )
                    }
                }
            }
        }
    }

    fun fetchThumbnailBytes(url: String): ByteArray? = runCatching {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            setRequestProperty("User-Agent", "Mozilla/5.0")
            connectTimeout = 12_000
            readTimeout = 12_000
        }
        conn.inputStream.use { it.readBytes() }
    }.getOrNull()

    fun saveThumbnailAsset(
        title: String,
        thumb: ThumbnailInfo,
        targetFormat: String, // "original" | "jpg" | "png" | "webp"
        settings: AppSettings,
    ): com.fetch.downloader.core.files.SavedMediaResult {
        val raw = fetchThumbnailBytes(thumb.url)
            ?: throw IllegalStateException("Could not download thumbnail from ${thumb.url}")
        val ext = if (targetFormat == "original") thumb.ext else targetFormat.lowercase()
        val workDir = File(context.cacheDir, "thumb_dl").apply { mkdirs() }
        val tempFile = File(workDir, "thumb_${System.currentTimeMillis()}.$ext")
        try {
            if (targetFormat == "original" || ext == thumb.ext) {
                tempFile.writeBytes(raw)
            } else {
                val bmp = BitmapFactory.decodeByteArray(raw, 0, raw.size)
                    ?: throw IllegalStateException("Could not decode thumbnail image.")
                val compressFmt = when (ext) {
                    "png" -> android.graphics.Bitmap.CompressFormat.PNG
                    "webp" -> @Suppress("DEPRECATION") android.graphics.Bitmap.CompressFormat.WEBP
                    else -> android.graphics.Bitmap.CompressFormat.JPEG
                }
                tempFile.outputStream().use { bmp.compress(compressFmt, 95, it) }
                bmp.recycle()
            }
            val treeUri = settings.defaultTreeUri.takeIf { it.isNotBlank() }
            return AndroidStorageHelper.saveToDestination(
                context = context,
                sourceFile = tempFile,
                desiredStem = "${SmartNamer.sanitizeComponent(title, 80, "thumbnail")}_thumb",
                ext = ext,
                subfolderSegments = if (settings.autoOrganizeEnabled) listOf("Thumbnails") else emptyList(),
                treeUriString = treeUri,
            )
        } finally {
            tempFile.delete()
        }
    }

    fun updateYtDlp(): YoutubeDL.UpdateStatus? =
        YoutubeDL.getInstance().updateYoutubeDL(context, YoutubeDL.UpdateChannel.STABLE)

    // ------------------------------------------------------------------
    // Format Normalization & Parsing
    // ------------------------------------------------------------------
    private data class ParsedStreams(
        val videoOptions: List<VideoFormatOption>,
        val audioOptions: List<AudioFormatOption>,
        val hdrLabels: List<String>,
        val resolutions: List<String>,
        val containers: List<String>,
        val codecs: List<String>,
        val audioStreamLabels: List<String>,
    )

    private fun parseStreams(
        info: JSONObject,
        durationSeconds: Int?,
        detectTikTokWatermark: Boolean = false,
        offerGifConversion: Boolean = false,
    ): ParsedStreams {
        val rawFormats = info.optJSONArray("formats") ?: JSONArray()
        val formatsList = (0 until rawFormats.length()).mapNotNull { rawFormats.optJSONObject(it) }

        val audioStreams = formatsList.filter { f ->
            val vc = f.optString("vcodec")
            val ac = f.optString("acodec")
            val proto = f.optString("protocol").lowercase()
            val ext = f.optString("ext").lowercase()
            ext != "mhtml" && proto != "mhtml" && (vc.isBlank() || vc == "none") && ac.isNotBlank() && ac != "none"
        }

        val audioComparator = compareByDescending<JSONObject> { if (it.optLong("filesize", -1L) > 0) 1 else 0 }
            .thenByDescending { it.optDouble("abr", it.optDouble("tbr", 0.0)) }

        val m4aStreams = audioStreams.filter {
            it.optString("ext").lowercase() == "m4a" || "mp4a" in it.optString("acodec").lowercase()
        }.sortedWith(audioComparator)

        val webmStreams = audioStreams.filter {
            it.optString("ext").lowercase() == "webm" || "opus" in it.optString("acodec").lowercase()
        }.sortedWith(audioComparator)

        val allAudioSorted = audioStreams.sortedWith(audioComparator)
        val bestM4a = m4aStreams.firstOrNull() ?: allAudioSorted.firstOrNull()
        val bestWebm = webmStreams.firstOrNull() ?: allAudioSorted.firstOrNull()
        val bestAudio = allAudioSorted.firstOrNull()

        val hdrLabels = mutableListOf<String>()
        data class DedupKey(val ext: String, val h: Int, val fpsBucket: Int, val vcodec: String, val dyn: String, val wm: Boolean)
        val dedup = linkedMapOf<DedupKey, VideoFormatOption>()

        for (fmt in formatsList) {
            val vc = fmt.optString("vcodec")
            val ac = fmt.optString("acodec")
            val ext = fmt.optString("ext").lowercase()
            val proto = fmt.optString("protocol").lowercase()
            val fid = fmt.optString("format_id")
            val height = fmt.optInt("height", -1)
            val width = fmt.optInt("width", -1).takeIf { it > 0 }

            if (fid.isBlank() || ext in setOf("mhtml", "3gp", "") || proto == "mhtml") continue
            if (vc == "none" || vc == "images") continue
            if (height <= 0) continue

            val rawFps = fmt.optDouble("fps", -1.0)
            val fps = if (rawFps > 0) kotlin.math.round(rawFps).toInt() else null

            val dynRaw = fmt.optString("dynamic_range").ifBlank { "SDR" }.trim()
            val isHdr = dynRaw.uppercase() !in setOf("", "SDR", "NONE")
            if (isHdr && dynRaw !in hdrLabels) hdrLabels.add(dynRaw)

            val normVcodec = normalizeVideoCodec(vc.ifBlank { "avc1" })
            var hasMuxed = ac.isNotBlank() && ac != "none"
            if (ac.isBlank() && audioStreams.isEmpty() && ext in setOf("mp4", "mov", "webm")) {
                hasMuxed = true
            }
            val pairedAudio = if (!hasMuxed && audioStreams.isNotEmpty()) {
                if (ext == "mp4") bestM4a else bestWebm
            } else null

            val (vBytes, vEst) = estimateStreamBytes(fmt, durationSeconds)
            val totalBytes: Long?
            val totalEst: Boolean
            val audioFid: String?
            val audioCodecLbl: String?
            if (hasMuxed || pairedAudio == null) {
                totalBytes = vBytes
                totalEst = vEst
                audioFid = null
                audioCodecLbl = if (ac.isNotBlank() && ac != "none") normalizeAudioCodec(ac) else null
            } else {
                val (aBytes, aEst) = estimateStreamBytes(pairedAudio, durationSeconds)
                totalBytes = if (vBytes != null && aBytes != null) vBytes + aBytes else vBytes
                totalEst = if (vBytes != null && aBytes != null) (vEst || aEst) else true
                audioFid = pairedAudio.optString("format_id").takeIf { it.isNotBlank() }
                audioCodecLbl = normalizeAudioCodec(pairedAudio.optString("acodec"))
            }

            var isWatermarked = false
            var variantNote = fmt.optString("format_note").trim()
            if (detectTikTokWatermark) {
                val noteLower = variantNote.lowercase()
                isWatermarked = "watermark" in noteLower && "no watermark" !in noteLower
                variantNote = if (isWatermarked) "With Watermark" else "Watermark-Free"
            }

            val fpsBucket = if (fps != null && fps >= 48) 60 else 30
            val key = DedupKey(ext, height, fpsBucket, normVcodec, dynRaw, isWatermarked)
            val tbr = fmt.optDouble("tbr", -1.0).takeIf { it > 0 }
            val option = VideoFormatOption(
                formatId = fid,
                audioFormatId = audioFid,
                container = ext,
                height = height,
                width = width,
                fps = fps,
                resolutionLabel = formatResolutionLabel(height),
                videoCodec = normVcodec,
                rawVcodec = vc,
                audioCodec = audioCodecLbl,
                dynamicRange = dynRaw,
                isHdr = isHdr,
                estimatedBytes = totalBytes,
                isSizeEstimated = totalEst,
                hasMuxedAudio = hasMuxed,
                needsFfmpegMerge = !hasMuxed && audioFid != null,
                compatibilityRank = compatibilityRank(ext, normVcodec),
                tbrKbps = tbr,
                isWatermarked = isWatermarked,
                variantNote = variantNote,
            )

            val existing = dedup[key]
            if (existing == null) {
                dedup[key] = option
            } else {
                val existingScore = (if (!existing.isSizeEstimated) 1 else 0) to (existing.tbrKbps ?: 0.0)
                val candScore = (if (!option.isSizeEstimated) 1 else 0) to (option.tbrKbps ?: 0.0)
                if (candScore.first > existingScore.first || (candScore.first == existingScore.first && candScore.second > existingScore.second)) {
                    dedup[key] = option
                }
            }
        }

        val videoOptions = dedup.values.sortedWith(
            compareBy<VideoFormatOption> { if (it.isWatermarked) 1 else 0 }
                .thenBy { if (it.container == "mp4") 0 else 1 }
                .thenByDescending { it.height }
                .thenByDescending { it.fps ?: 0 }
                .thenBy { it.compatibilityRank }
        ).toMutableList()

        if (offerGifConversion && videoOptions.isNotEmpty()) {
            val src = videoOptions.first()
            videoOptions.add(
                VideoFormatOption(
                    formatId = src.formatId,
                    container = "gif",
                    height = src.height,
                    width = src.width,
                    fps = minOf(src.fps ?: 15, 20),
                    resolutionLabel = src.resolutionLabel,
                    videoCodec = "GIF",
                    rawVcodec = "gif",
                    variantNote = "Animated GIF (FFmpeg)",
                    convertToGif = true,
                    compatibilityRank = 9,
                )
            )
        }

        val resolutions = videoOptions.sortedByDescending { it.height }.map { it.resolutionLabel }.distinct()
        val containers = videoOptions.map { it.container.uppercase() }.distinct()
        val codecs = videoOptions.sortedBy { it.compatibilityRank }.map { it.videoCodec }.filter { it != "GIF" }.distinct()

        val audioLabels = allAudioSorted.mapNotNull { af ->
            val name = normalizeAudioCodec(af.optString("acodec"))
            val abr = kotlin.math.round(af.optDouble("abr", af.optDouble("tbr", 0.0))).toInt()
            if (abr > 0) "$name · $abr kbps" else name
        }.distinct()

        val audioOptions = mutableListOf<AudioFormatOption>()
        val seenM4a = mutableSetOf<Int>()
        for (m4a in m4aStreams) {
            val abr = kotlin.math.round(m4a.optDouble("abr", m4a.optDouble("tbr", 128.0))).toInt().let { if (it <= 0) 128 else it }
            if (!seenM4a.add(abr)) continue
            val (est, isEst) = estimateStreamBytes(m4a, durationSeconds)
            audioOptions.add(
                AudioFormatOption(
                    targetContainer = "m4a",
                    sourceFormatId = m4a.optString("format_id"),
                    sourceCodec = normalizeAudioCodec(m4a.optString("acodec")),
                    sourceExt = "m4a",
                    bitrateKbps = abr,
                    estimatedBytes = est,
                    isSizeEstimated = isEst,
                    requiresTranscode = false,
                    displayLabel = "$abr kbps (Native AAC)",
                )
            )
        }

        val extractSrcId = bestAudio?.optString("format_id")
            ?: videoOptions.firstOrNull { it.hasMuxedAudio }?.formatId
        val extractSrcCodec = bestAudio?.optString("acodec")?.let { normalizeAudioCodec(it) }
            ?: videoOptions.firstOrNull { it.hasMuxedAudio }?.audioCodec ?: "AAC"
        val extractSrcExt = bestAudio?.optString("ext")?.ifBlank { "mp4" }
            ?: videoOptions.firstOrNull { it.hasMuxedAudio }?.container ?: "mp4"

        if (extractSrcId != null) {
            if (audioOptions.isEmpty()) {
                val estM4a = durationSeconds?.let { ((192 * 1000.0 / 8.0) * it).toLong() }
                audioOptions.add(
                    AudioFormatOption(
                        targetContainer = "m4a",
                        sourceFormatId = extractSrcId,
                        sourceCodec = extractSrcCodec,
                        sourceExt = extractSrcExt,
                        bitrateKbps = 192,
                        estimatedBytes = estM4a,
                        isSizeEstimated = true,
                        requiresTranscode = true,
                        displayLabel = "192 kbps (M4A · FFmpeg)",
                    )
                )
            }
            for ((kbps, tier) in listOf(320 to "High", 192 to "Standard", 128 to "Compact")) {
                val estMp3 = durationSeconds?.let { ((kbps * 1000.0 / 8.0) * it).toLong() }
                audioOptions.add(
                    AudioFormatOption(
                        targetContainer = "mp3",
                        sourceFormatId = extractSrcId,
                        sourceCodec = extractSrcCodec,
                        sourceExt = extractSrcExt,
                        bitrateKbps = kbps,
                        estimatedBytes = estMp3,
                        isSizeEstimated = true,
                        requiresTranscode = true,
                        displayLabel = "$kbps kbps ($tier · FFmpeg)",
                    )
                )
            }
        }

        return ParsedStreams(videoOptions, audioOptions, hdrLabels, resolutions, containers, codecs, audioLabels)
    }

    private fun buildImageOption(entry: JSONObject): ImageOption? {
        val url = entry.optString("url")
        val ext = entry.optString("ext").lowercase()
        if (url.isNotBlank() && ext in imageExts) {
            return ImageOption(
                url = url,
                ext = ext,
                width = entry.optInt("width", -1).takeIf { it > 0 },
                height = entry.optInt("height", -1).takeIf { it > 0 },
                estimatedBytes = entry.optLong("filesize", -1L).takeIf { it > 0 },
                label = "Original ${ext.uppercase()}",
            )
        }
        val fmts = entry.optJSONArray("formats") ?: JSONArray()
        for (i in 0 until fmts.length()) {
            val f = fmts.optJSONObject(i) ?: continue
            val fExt = f.optString("ext").lowercase()
            val fUrl = f.optString("url")
            if (fUrl.isNotBlank() && (fExt in imageExts || f.optString("vcodec") == "images")) {
                val cleanExt = if (fExt in imageExts) fExt else "jpg"
                return ImageOption(
                    url = fUrl,
                    ext = cleanExt,
                    width = f.optInt("width", -1).takeIf { it > 0 },
                    height = f.optInt("height", -1).takeIf { it > 0 },
                    estimatedBytes = f.optLong("filesize", -1L).takeIf { it > 0 },
                    label = "Original ${cleanExt.uppercase()}",
                )
            }
        }
        val thumb = pickBestThumbUrl(entry)
        return if (thumb != null && fmts.length() == 0) {
            ImageOption(url = thumb, ext = "jpg", label = "Image Preview")
        } else null
    }

    private fun extractThumbnails(info: JSONObject): List<ThumbnailInfo> {
        val arr = info.optJSONArray("thumbnails") ?: JSONArray()
        val seen = mutableSetOf<String>()
        val list = mutableListOf<ThumbnailInfo>()
        for (i in 0 until arr.length()) {
            val t = arr.optJSONObject(i) ?: continue
            val url = t.optString("url").trim()
            if (url.isBlank() || !seen.add(url)) continue
            val w = t.optInt("width", -1).takeIf { it > 0 }
            val h = t.optInt("height", -1).takeIf { it > 0 }
            val ext = when {
                ".webp" in url.lowercase() -> "webp"
                ".png" in url.lowercase() -> "png"
                else -> "jpg"
            }
            val label = if (w != null && h != null) "${w}×$h" else t.optString("id").ifBlank { ext.uppercase() }
            list.add(ThumbnailInfo(url = url, width = w, height = h, ext = ext, label = label))
        }
        val fallback = info.optString("thumbnail").trim()
        if (fallback.isNotBlank() && seen.add(fallback)) {
            val ext = if (".webp" in fallback.lowercase()) "webp" else if (".png" in fallback.lowercase()) "png" else "jpg"
            list.add(ThumbnailInfo(url = fallback, ext = ext, label = "Default"))
        }
        return list.sortedWith(
            compareByDescending<ThumbnailInfo> { (it.width ?: 0) * (it.height ?: 0) }
                .thenByDescending { if (it.ext == "webp") 0 else 1 }
        )
    }

    private fun pickBestThumbUrl(info: JSONObject): String? {
        val arr = info.optJSONArray("thumbnails")
        var bestUrl: String? = null
        var bestScore = -1L
        if (arr != null) {
            for (i in 0 until arr.length()) {
                val t = arr.optJSONObject(i) ?: continue
                val url = t.optString("url")
                if (url.isBlank()) continue
                val w = t.optLong("width", 0L)
                val h = t.optLong("height", 0L)
                val pref = t.optLong("preference", 0L)
                var score = w * h + pref * 1000L
                if (".webp" !in url.lowercase()) score += 500L
                if (score > bestScore) {
                    bestScore = score
                    bestUrl = url
                }
            }
        }
        return bestUrl ?: info.optString("thumbnail").takeIf { it.isNotBlank() }
    }

    private fun estimateStreamBytes(fmt: JSONObject, durationSeconds: Int?): Pair<Long?, Boolean> {
        val exact = fmt.optLong("filesize", -1L)
        if (exact > 0) return exact to false
        val approx = fmt.optLong("filesize_approx", -1L)
        if (approx > 0) return approx to true
        val tbr = fmt.optDouble("tbr", -1.0)
        if (tbr > 0 && durationSeconds != null && durationSeconds > 0) {
            return ((tbr * 1000.0 / 8.0) * durationSeconds).toLong() to true
        }
        return null to true
    }

    private fun normalizeVideoCodec(raw: String): String {
        val l = raw.lowercase()
        return when {
            l.startsWith("avc1") || "h264" in l -> "H.264"
            l.startsWith("vp09") || l.startsWith("vp9") -> "VP9"
            l.startsWith("av01") || l == "av1" -> "AV1"
            l.startsWith("hev1") || l.startsWith("hvc1") || "h265" in l || "hevc" in l || "bytevc1" in l -> "H.265"
            l.startsWith("mp4v") -> "MPEG-4"
            else -> raw.substringBefore('.').uppercase()
        }
    }

    private fun normalizeAudioCodec(raw: String): String {
        val l = raw.lowercase()
        return when {
            l.startsWith("mp4a") || "aac" in l -> "AAC"
            "opus" in l -> "Opus"
            "mp3" in l -> "MP3"
            "vorbis" in l -> "Vorbis"
            "flac" in l -> "FLAC"
            l.isBlank() || l == "none" -> "Unknown"
            else -> raw.substringBefore('.').uppercase()
        }
    }

    private fun formatResolutionLabel(height: Int): String = when {
        height >= 4320 -> "8K (4320p)"
        height >= 2160 -> "4K (2160p)"
        height >= 1440 -> "1440p"
        else -> "${height}p"
    }

    private fun compatibilityRank(container: String, codec: String): Int = when (container.lowercase()) {
        "mp4" -> mapOf("H.264" to 0, "VP9" to 1, "AV1" to 2, "H.265" to 3)[codec] ?: 4
        "webm" -> mapOf("VP9" to 5, "AV1" to 6)[codec] ?: 7
        else -> 8
    }

    private fun formatUploadDate(rawDate: String?, timestampSec: Long): String {
        if (!rawDate.isNullOrBlank()) {
            runCatching {
                val parsed = SimpleDateFormat("yyyyMMdd", Locale.US).parse(rawDate)
                if (parsed != null) return SimpleDateFormat("MMM dd, yyyy", Locale.US).format(parsed)
            }
            return rawDate
        }
        if (timestampSec > 0) {
            return SimpleDateFormat("MMM dd, yyyy", Locale.US).format(Date(timestampSec * 1000L))
        }
        return "Unknown date"
    }

    private fun extFromUrl(url: String, defaultExt: String): String {
        val path = runCatching { java.net.URI(url).path.lowercase() }.getOrDefault("")
        for (ext in listOf("gif", "png", "webp", "jpeg", "jpg")) {
            if (path.endsWith(".$ext")) return if (ext == "jpeg") "jpg" else ext
        }
        return defaultExt
    }

    private fun isTransientError(msg: String?): Boolean {
        val l = (msg ?: "").lowercase()
        return listOf("timed out", "timeout", "connection", "reset", "429", "502", "503", "504", "urlopen", "network").any { it in l }
    }

    private fun mapFriendlyError(raw: String?, platform: PlatformId): String {
        val msg = (raw ?: "").trim()
        val l = msg.lowercase()
        val pname = platform.displayName
        return when {
            "private video" in l || "this video is private" in l -> "This $pname post is private and cannot be downloaded."
            "video unavailable" in l || "has been removed" in l || "status not found" in l -> "This $pname media is unavailable or has been removed."
            "login required" in l || "sign in" in l || "cookies" in l || "empty media response" in l -> "$pname requires login or blocked anonymous access for this post."
            "age-restricted" in l || "confirm your age" in l -> "This $pname content is age-restricted."
            "copyright" in l || "blocked it" in l -> "This $pname content is restricted due to copyright or regional availability."
            "429" in l || "rate-limit" in l || "too many requests" in l -> "$pname temporarily rate-limited requests. Try again shortly."
            isTransientError(msg) -> "Network error while contacting $pname. Check your connection."
            "unsupported url" in l -> "This $pname URL format is not supported."
            else -> msg.removePrefix("ERROR:").trim().ifBlank { "Unable to process this $pname URL." }
        }
    }

    private class CancelledMarker : RuntimeException()
    private class PausedMarker : RuntimeException()
}
