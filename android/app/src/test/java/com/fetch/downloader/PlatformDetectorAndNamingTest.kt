package com.fetch.downloader

import com.fetch.downloader.core.files.AutoOrganizer
import com.fetch.downloader.core.files.SmartNamer
import com.fetch.downloader.core.model.AppSettings
import com.fetch.downloader.core.model.MediaAnalysis
import com.fetch.downloader.core.model.MediaType
import com.fetch.downloader.core.model.PlatformId
import com.fetch.downloader.core.platform.PlatformDetector
import com.fetch.downloader.core.platform.UrlValidationException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class PlatformDetectorAndNamingTest {
    @Test
    fun detectsAllSixPlatformsAccurately() {
        assertEquals(PlatformId.YOUTUBE, PlatformDetector.detectPlatformForUrl("https://www.youtube.com/watch?v=dQw4w9WgXcQ"))
        assertEquals(PlatformId.YOUTUBE, PlatformDetector.detectPlatformForUrl("https://youtu.be/dQw4w9WgXcQ"))
        assertEquals(PlatformId.TIKTOK, PlatformDetector.detectPlatformForUrl("https://www.tiktok.com/@scout/video/7000000"))
        assertEquals(PlatformId.TIKTOK, PlatformDetector.detectPlatformForUrl("https://vm.tiktok.com/ZM8xyz/"))
        assertEquals(PlatformId.INSTAGRAM, PlatformDetector.detectPlatformForUrl("https://www.instagram.com/reel/Cxyz123/"))
        assertEquals(PlatformId.TWITTER, PlatformDetector.detectPlatformForUrl("https://x.com/user/status/123456789"))
        assertEquals(PlatformId.TWITTER, PlatformDetector.detectPlatformForUrl("https://twitter.com/user/status/123456789"))
        assertEquals(PlatformId.FACEBOOK, PlatformDetector.detectPlatformForUrl("https://www.facebook.com/reel/987654321"))
        assertEquals(PlatformId.REDDIT, PlatformDetector.detectPlatformForUrl("https://www.reddit.com/r/kotlin/comments/abc123/demo/"))
        assertNull(PlatformDetector.detectPlatformForUrl("https://example.com/not-supported"))
    }

    @Test
    fun validatesYouTubePlaylistAndCrossPlatformMismatch() {
        val playlist = PlatformDetector.validatePlatformUrl(
            "https://www.youtube.com/playlist?list=PL123456789",
            PlatformId.YOUTUBE,
            allowYouTubePlaylist = true,
        )
        assertTrue(playlist.isPlaylist)

        val single = PlatformDetector.validatePlatformUrl(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            PlatformId.YOUTUBE,
        )
        assertFalse(single.isPlaylist)

        assertThrows(UrlValidationException::class.java) {
            PlatformDetector.validatePlatformUrl(
                "https://www.tiktok.com/@a/video/1",
                PlatformId.YOUTUBE,
            )
        }
    }

    @Test
    fun smartNamerSanitizesAndFormatsTokens() {
        val analysis = MediaAnalysis(
            platform = PlatformId.YOUTUBE,
            mediaId = "vid1",
            canonicalUrl = "https://youtube.com/watch?v=vid1",
            mediaType = MediaType.VIDEO,
            title = "Bad/Chars:Test*?Title",
            creator = "Creator <Name>",
            uploadDateRaw = "20260401",
        )
        val stem = SmartNamer.buildStem(
            template = "{platform}_{creator}_{title}_{resolution}",
            analysis = analysis,
            resolution = "1080p",
            fileFormat = "mp4",
            useSmartNaming = true,
        )
        assertFalse(stem.contains("/"))
        assertFalse(stem.contains(":"))
        assertFalse(stem.contains("?"))
        assertTrue(stem.startsWith("YouTube_"))
        assertTrue(stem.endsWith("_1080p"))
    }

    @Test
    fun autoOrganizerResolvesSubfoldersCleanly() {
        val analysis = MediaAnalysis(
            platform = PlatformId.REDDIT,
            mediaId = "r1",
            canonicalUrl = "https://reddit.com/r/pics/comments/r1/test",
            mediaType = MediaType.IMAGE,
            title = "Sunset",
            creator = "u/photographer",
        )
        val sPlatform = AppSettings(autoOrganizeEnabled = true, organizeMode = "platform")
        assertEquals(listOf("Reddit"), AutoOrganizer.resolveSubfolderSegments(sPlatform, analysis, "image"))

        val sType = AppSettings(autoOrganizeEnabled = true, organizeMode = "media_type")
        assertEquals(listOf("Images"), AutoOrganizer.resolveSubfolderSegments(sType, analysis, "image"))

        val sDisabled = AppSettings(autoOrganizeEnabled = false)
        assertEquals(emptyList<String>(), AutoOrganizer.resolveSubfolderSegments(sDisabled, analysis, "image"))
    }

    @Test
    fun extractsMultipleUrlsFromDroppedOrSharedText() {
        val urls = PlatformDetector.extractUrlsFromText(
            "Check this out https://youtu.be/abc123 and https://x.com/foo/status/42!"
        )
        assertEquals(listOf("https://youtu.be/abc123", "https://x.com/foo/status/42!"), urls)
    }
}
