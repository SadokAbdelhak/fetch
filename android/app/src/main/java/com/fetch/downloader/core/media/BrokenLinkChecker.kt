package com.fetch.downloader.core.media

import com.fetch.downloader.core.model.PlatformId
import com.fetch.downloader.core.platform.PlatformDetector
import com.fetch.downloader.core.platform.UrlValidationException
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import org.json.JSONObject

data class LinkCheckResult(
    val url: String,
    val platform: PlatformId?,
    val status: String, // "available" | "unavailable" | "invalid" | "network_error"
    val title: String,
    val detail: String,
)

class BrokenLinkChecker {
    fun checkOne(rawUrl: String): LinkCheckResult {
        val validated = try {
            PlatformDetector.validateAnySupportedUrl(rawUrl)
        } catch (e: UrlValidationException) {
            return LinkCheckResult(rawUrl, null, "invalid", "", e.message ?: "Invalid URL")
        }

        val req = YoutubeDLRequest(validated.canonicalUrl).apply {
            addOption("--dump-single-json")
            addOption("--skip-download")
            addOption("--no-warnings")
            addOption("--socket-timeout", "12")
            if (validated.isPlaylist) {
                addOption("--yes-playlist")
                addOption("--flat-playlist")
            } else {
                addOption("--no-playlist")
            }
        }

        return try {
            val res = YoutubeDL.getInstance().execute(req)
            val json = JSONObject(res.out.trim())
            val title = json.optString("title", "Accessible Media")
            LinkCheckResult(validated.canonicalUrl, validated.platform, "available", title, "Accessible")
        } catch (e: Exception) {
            val msg = (e.message ?: "").trim()
            val l = msg.lowercase()
            val isTemp = listOf(
                "timed out", "timeout", "failed to resolve", "connection",
                "urlopen", "429", "too many requests", "rate-limit", "502", "503",
            ).any { it in l }
            if (isTemp) {
                LinkCheckResult(
                    validated.canonicalUrl,
                    validated.platform,
                    "network_error",
                    "",
                    "Temporary network or rate-limit error (not necessarily deleted).",
                )
            } else {
                LinkCheckResult(
                    validated.canonicalUrl,
                    validated.platform,
                    "unavailable",
                    "",
                    msg.removePrefix("ERROR:").trim().ifBlank { "Unavailable or restricted" },
                )
            }
        }
    }
}
