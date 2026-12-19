package com.fetch.downloader.core.platform

import com.fetch.downloader.core.model.PlatformId
import java.net.URI

data class ValidatedPlatformUrl(
    val platform: PlatformId,
    val originalUrl: String,
    val canonicalUrl: String,
    val cacheKey: String,
    val isPlaylist: Boolean = false,
)

class UrlValidationException(message: String) : IllegalArgumentException(message)

object PlatformDetector {
    private val ytIdRegex = Regex("^[A-Za-z0-9_-]{11}$")
    private val ytPlaylistRegex = Regex("^[A-Za-z0-9_-]{10,}$")
    private val urlExtractRegex = Regex("""https?://[^\s<>'"`]+""", RegexOption.IGNORE_CASE)

    private val platformHosts: Map<PlatformId, Set<String>> = mapOf(
        PlatformId.YOUTUBE to setOf(
            "youtube.com", "www.youtube.com", "m.youtube.com",
            "music.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com",
            "youtu.be", "www.youtu.be",
        ),
        PlatformId.TIKTOK to setOf(
            "tiktok.com", "www.tiktok.com", "m.tiktok.com",
            "vm.tiktok.com", "vt.tiktok.com",
        ),
        PlatformId.INSTAGRAM to setOf(
            "instagram.com", "www.instagram.com", "m.instagram.com", "instagr.am",
        ),
        PlatformId.TWITTER to setOf(
            "twitter.com", "www.twitter.com", "mobile.twitter.com",
            "x.com", "www.x.com", "mobile.x.com",
            "fxtwitter.com", "vxtwitter.com",
        ),
        PlatformId.FACEBOOK to setOf(
            "facebook.com", "www.facebook.com", "m.facebook.com",
            "web.facebook.com", "fb.watch", "www.fb.watch",
        ),
        PlatformId.REDDIT to setOf(
            "reddit.com", "www.reddit.com", "old.reddit.com",
            "new.reddit.com", "m.reddit.com", "redd.it", "v.redd.it", "i.redd.it",
        ),
    )

    fun detectPlatformFromHost(host: String?): PlatformId? {
        val norm = (host ?: "").lowercase().trim('.')
        return platformHosts.entries.firstOrNull { norm in it.value }?.key
    }

    fun detectPlatformForUrl(rawUrl: String): PlatformId? {
        val cleaned = ensureSchemeOrNull(rawUrl) ?: return null
        val uri = runCatching { URI(cleaned) }.getOrNull() ?: return null
        val scheme = uri.scheme?.lowercase()
        if (scheme != "http" && scheme != "https") return null
        return detectPlatformFromHost(uri.host)
    }

    fun extractUrlsFromText(text: String?): List<String> {
        if (text.isNullOrBlank()) return emptyList()
        val found = mutableListOf<String>()
        for (line in text.lines()) {
            val trimmed = line.trim()
            if (trimmed.isEmpty()) continue
            val matches = urlExtractRegex.findAll(trimmed).map {
                it.value.trimEnd('.', ',', ';', ')')
            }.toList()
            if (matches.isNotEmpty()) {
                found.addAll(matches)
            } else if ('.' in trimmed && ' ' !in trimmed) {
                found.add(trimmed)
            }
        }
        return found.distinct()
    }

    fun validateAnySupportedUrl(rawUrl: String): ValidatedPlatformUrl {
        val detected = detectPlatformForUrl(rawUrl)
            ?: throw UrlValidationException("Unsupported or invalid media URL.")
        return validatePlatformUrl(rawUrl, detected)
    }

    fun validatePlatformUrl(
        rawUrl: String,
        expectedPlatform: PlatformId,
        allowYouTubePlaylist: Boolean = true,
    ): ValidatedPlatformUrl {
        val cleaned = ensureScheme(rawUrl)
        val uri = try {
            URI(cleaned)
        } catch (_: Exception) {
            throw UrlValidationException("That doesn't look like a valid URL.")
        }

        val scheme = uri.scheme?.lowercase() ?: ""
        if (scheme != "http" && scheme != "https") {
            throw UrlValidationException("URL must start with http:// or https://.")
        }

        val host = (uri.host ?: "").lowercase()
        val detected = detectPlatformFromHost(host)
            ?: throw UrlValidationException("Please enter a valid ${expectedPlatform.displayName} URL.")

        if (detected != expectedPlatform) {
            throw UrlValidationException(
                "That looks like a ${detected.displayName} link. Switch to ${detected.displayName} to analyze it."
            )
        }

        val path = uri.path ?: ""
        val pathParts = path.split('/').filter { it.isNotEmpty() }
        val query = parseQuery(uri.rawQuery)

        return when (expectedPlatform) {
            PlatformId.YOUTUBE -> validateYouTube(rawUrl.trim(), host, path, pathParts, query, allowYouTubePlaylist)
            PlatformId.TIKTOK -> validateTikTok(rawUrl.trim(), scheme, host, path, pathParts)
            PlatformId.INSTAGRAM -> validateInstagram(rawUrl.trim(), pathParts)
            PlatformId.TWITTER -> validateTwitter(rawUrl.trim(), pathParts)
            PlatformId.FACEBOOK -> validateFacebook(rawUrl.trim(), cleaned, host, pathParts, query)
            PlatformId.REDDIT -> validateReddit(rawUrl.trim(), cleaned, scheme, host, path, pathParts, uri.rawQuery)
        }
    }

    private fun validateYouTube(
        original: String,
        host: String,
        path: String,
        pathParts: List<String>,
        query: Map<String, List<String>>,
        allowPlaylist: Boolean,
    ): ValidatedPlatformUrl {
        val listId = query["list"]?.firstOrNull()
        if (pathParts.firstOrNull() == "playlist") {
            if (!allowPlaylist) {
                throw UrlValidationException("Playlist URLs are not allowed in single-video mode.")
            }
            if (listId == null || !ytPlaylistRegex.matches(listId)) {
                throw UrlValidationException("Could not find a valid YouTube playlist ID in that URL.")
            }
            return ValidatedPlatformUrl(
                platform = PlatformId.YOUTUBE,
                originalUrl = original,
                canonicalUrl = "https://www.youtube.com/playlist?list=$listId",
                cacheKey = "youtube_playlist:$listId",
                isPlaylist = true,
            )
        }

        var videoId: String? = null
        if (host == "youtu.be" || host == "www.youtu.be") {
            videoId = pathParts.firstOrNull()
        } else if (path == "/watch" || pathParts.firstOrNull() == "watch") {
            videoId = query["v"]?.firstOrNull()
        } else if (pathParts.size >= 2 && pathParts[0] in setOf("shorts", "live", "embed", "v")) {
            videoId = pathParts[1]
        }

        if (videoId == null || !ytIdRegex.matches(videoId)) {
            throw UrlValidationException("Could not find a valid 11-character YouTube video ID in that URL.")
        }

        return ValidatedPlatformUrl(
            platform = PlatformId.YOUTUBE,
            originalUrl = original,
            canonicalUrl = "https://www.youtube.com/watch?v=$videoId",
            cacheKey = "youtube:$videoId",
            isPlaylist = false,
        )
    }

    private fun validateTikTok(
        original: String,
        scheme: String,
        host: String,
        path: String,
        pathParts: List<String>,
    ): ValidatedPlatformUrl {
        val isShort = host == "vm.tiktok.com" || host == "vt.tiktok.com"
        val validFull = (pathParts.size >= 3 && pathParts[1] in setOf("video", "photo")) ||
            (pathParts.size >= 2 && pathParts[0] == "t") ||
            (pathParts.size >= 3 && pathParts[0].startsWith("@"))
        if (!((isShort && pathParts.isNotEmpty()) || validFull)) {
            throw UrlValidationException(
                "Please enter a valid TikTok video URL (e.g. tiktok.com/@user/video/... or vm.tiktok.com/...)."
            )
        }
        val canonical = "$scheme://$host$path"
        return ValidatedPlatformUrl(
            platform = PlatformId.TIKTOK,
            originalUrl = original,
            canonicalUrl = canonical,
            cacheKey = "tiktok:$canonical",
        )
    }

    private fun validateInstagram(original: String, pathParts: List<String>): ValidatedPlatformUrl {
        if (pathParts.isEmpty() || pathParts[0] !in setOf("p", "reel", "reels", "tv", "stories") || pathParts.size < 2) {
            throw UrlValidationException(
                "Please enter a valid Instagram post, Reel, or story URL (e.g. instagram.com/reel/... or /p/...)."
            )
        }
        val canonical = "https://www.instagram.com/${pathParts.take(3).joinToString("/")}/"
        return ValidatedPlatformUrl(
            platform = PlatformId.INSTAGRAM,
            originalUrl = original,
            canonicalUrl = canonical,
            cacheKey = "instagram:$canonical",
        )
    }

    private fun validateTwitter(original: String, pathParts: List<String>): ValidatedPlatformUrl {
        val hasStatus = "status" in pathParts || (pathParts.size >= 2 && pathParts[0] == "i" && pathParts[1] == "status")
        if (!hasStatus) {
            throw UrlValidationException(
                "Please enter a valid X (Twitter) post URL (e.g. x.com/user/status/123456...)."
            )
        }
        val canonical = "https://x.com/${pathParts.joinToString("/")}"
        return ValidatedPlatformUrl(
            platform = PlatformId.TWITTER,
            originalUrl = original,
            canonicalUrl = canonical,
            cacheKey = "twitter:$canonical",
        )
    }

    private fun validateFacebook(
        original: String,
        cleaned: String,
        host: String,
        pathParts: List<String>,
        query: Map<String, List<String>>,
    ): ValidatedPlatformUrl {
        val valid = (host in setOf("fb.watch", "www.fb.watch") && pathParts.isNotEmpty()) ||
            query.containsKey("v") ||
            pathParts.any { it in setOf("videos", "reel", "reels", "share", "watch") }
        if (!valid) {
            throw UrlValidationException(
                "Please enter a valid Facebook video or Reel URL (e.g. facebook.com/reel/... or fb.watch/...)."
            )
        }
        return ValidatedPlatformUrl(
            platform = PlatformId.FACEBOOK,
            originalUrl = original,
            canonicalUrl = cleaned,
            cacheKey = "facebook:$cleaned",
        )
    }

    private fun validateReddit(
        original: String,
        cleaned: String,
        scheme: String,
        host: String,
        path: String,
        pathParts: List<String>,
        rawQuery: String?,
    ): ValidatedPlatformUrl {
        if (host in setOf("redd.it", "v.redd.it", "i.redd.it")) {
            if (pathParts.isEmpty()) throw UrlValidationException("Reddit media URL appears incomplete.")
        } else if (pathParts.isEmpty() || !pathParts.any { it in setOf("comments", "s", "gallery") }) {
            throw UrlValidationException(
                "Please enter a valid Reddit post URL (e.g. reddit.com/r/.../comments/... or v.redd.it/...)."
            )
        }
        val canonical = if (rawQuery != null && "url=" in rawQuery) cleaned else "$scheme://$host$path"
        return ValidatedPlatformUrl(
            platform = PlatformId.REDDIT,
            originalUrl = original,
            canonicalUrl = canonical,
            cacheKey = "reddit:$canonical",
        )
    }

    private fun ensureScheme(raw: String): String {
        val cleaned = raw.trim()
        if (cleaned.isEmpty()) throw UrlValidationException("Please paste a URL first.")
        return if ("://" !in cleaned && '.' in cleaned.substringBefore('/')) {
            "https://$cleaned"
        } else {
            cleaned
        }
    }

    private fun ensureSchemeOrNull(raw: String): String? {
        val cleaned = raw.trim()
        if (cleaned.isEmpty()) return null
        return if ("://" !in cleaned && '.' in cleaned.substringBefore('/')) {
            "https://$cleaned"
        } else {
            cleaned
        }
    }

    private fun parseQuery(rawQuery: String?): Map<String, List<String>> {
        if (rawQuery.isNullOrBlank()) return emptyMap()
        val result = mutableMapOf<String, MutableList<String>>()
        for (pair in rawQuery.split('&')) {
            val idx = pair.indexOf('=')
            val key = if (idx >= 0) pair.substring(0, idx) else pair
            val valStr = if (idx >= 0) pair.substring(idx + 1) else ""
            if (key.isNotEmpty()) {
                result.getOrPut(key) { mutableListOf() }.add(valStr)
            }
        }
        return result
    }
}
