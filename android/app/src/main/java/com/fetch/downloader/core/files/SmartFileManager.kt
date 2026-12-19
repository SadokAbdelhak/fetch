package com.fetch.downloader.core.files

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.webkit.MimeTypeMap
import androidx.documentfile.provider.DocumentFile
import com.fetch.downloader.core.model.AppSettings
import com.fetch.downloader.core.model.MediaAnalysis
import com.fetch.downloader.core.model.MediaType
import com.fetch.downloader.core.media.FFmpegRunner
import com.fetch.downloader.core.model.PlatformId
import java.io.File
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

object SmartNamer {
    private val invalidCharsRegex = Regex("""[<>:"/\\|?*\x00-\x1f]""")
    private val multiSpaceRegex = Regex("""\s+""")
    private val multiUnderscoreRegex = Regex("""_{2,}""")

    val tokens = listOf(
        "{title}", "{creator}", "{platform}",
        "{upload_date}", "{download_date}", "{resolution}", "{format}",
    )

    fun sanitizeComponent(value: String?, maxLen: Int = 80, fallback: String = "Media"): String {
        val cleaned = (value ?: "")
            .replace(invalidCharsRegex, "_")
            .replace(multiSpaceRegex, " ")
            .trim(' ', '.', '_')
        if (cleaned.isEmpty()) return fallback
        return cleaned.take(maxLen).trimEnd(' ', '.', '_')
    }

    fun buildStem(
        template: String,
        analysis: MediaAnalysis,
        resolution: String = "",
        fileFormat: String = "mp4",
        useSmartNaming: Boolean = true,
    ): String {
        if (!useSmartNaming || template.isBlank()) {
            return sanitizeComponent(analysis.title, maxLen = 120, fallback = "downloaded_media")
        }

        val dlDate = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())
        var upDate = analysis.uploadDateRaw ?: analysis.uploadDateDisplay
        if (upDate.length == 8 && upDate.all { it.isDigit() }) {
            upDate = "${upDate.substring(0, 4)}-${upDate.substring(4, 6)}-${upDate.substring(6, 8)}"
        }

        val resClean = (resolution.ifBlank { analysis.mediaType.id }).replace(" ", "")
        val map = mapOf(
            "{title}" to sanitizeComponent(analysis.title, 80, "Media"),
            "{creator}" to sanitizeComponent(analysis.creator, 40, "Creator"),
            "{platform}" to sanitizeComponent(analysis.platform.folderName, 24, "Media"),
            "{upload_date}" to sanitizeComponent(upDate, 20, "UnknownDate"),
            "{download_date}" to sanitizeComponent(dlDate, 20, dlDate),
            "{resolution}" to sanitizeComponent(resClean, 24, "Best"),
            "{format}" to sanitizeComponent(fileFormat.lowercase(), 12, "mp4"),
        )

        var rendered = template
        for ((token, replacement) in map) {
            rendered = rendered.replace(token, replacement)
        }
        rendered = rendered
            .replace(multiUnderscoreRegex, "_")
            .replace(multiSpaceRegex, " ")
            .trim(' ', '_', '.', '-')
        return sanitizeComponent(rendered, 140, sanitizeComponent(analysis.title, 120, "media"))
    }

    fun previewFilename(
        template: String,
        title: String = "Sample Video Title",
        creator: String = "Creator",
        platform: String = "YouTube",
        uploadDate: String = "2026-12-01",
        resolution: String = "1080p",
        fileFormat: String = "mp4",
    ): String {
        val sample = MediaAnalysis(
            platform = PlatformId.YOUTUBE,
            mediaId = "sample",
            canonicalUrl = "https://www.youtube.com/watch?v=sample12345",
            mediaType = MediaType.VIDEO,
            title = title,
            creator = creator,
            uploadDateRaw = uploadDate.replace("-", ""),
            uploadDateDisplay = uploadDate,
        )
        var stem = buildStem(template, sample, resolution, fileFormat, useSmartNaming = true)
        if (platform != "YouTube" && "{platform}" in template) {
            stem = stem.replace("YouTube", sanitizeComponent(platform, 24))
        }
        return "$stem.${fileFormat.lowercase()}"
    }
}

object AutoOrganizer {
    fun resolveSubfolderSegments(
        settings: AppSettings,
        analysis: MediaAnalysis,
        modeOverride: String? = null,
    ): List<String> {
        if (!settings.autoOrganizeEnabled) return emptyList()
        val effectiveMode = modeOverride ?: analysis.mediaType.id
        val today = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())

        return when (settings.organizeMode) {
            "platform" -> listOf(analysis.platform.folderName)
            "creator" -> listOf(SmartNamer.sanitizeComponent(analysis.creator, 48, "Unknown Creator"))
            "media_type" -> {
                val folder = when (effectiveMode) {
                    "video" -> "Videos"
                    "audio" -> "Audio"
                    "image" -> "Images"
                    "gif" -> "GIFs"
                    "carousel" -> "Carousels"
                    "playlist" -> "Playlists"
                    else -> "Media"
                }
                listOf(folder)
            }
            "download_date" -> listOf(today)
            "custom" -> {
                val rule = settings.organizeCustomRule.ifBlank { "{platform}" }
                rule.split('/', '\\')
                    .filter { it.isNotBlank() }
                    .map { seg ->
                        val replaced = seg
                            .replace("{platform}", analysis.platform.folderName)
                            .replace("{creator}", SmartNamer.sanitizeComponent(analysis.creator, 40, "Creator"))
                            .replace("{media_type}", effectiveMode.replaceFirstChar { it.uppercase() })
                            .replace("{date}", today)
                        SmartNamer.sanitizeComponent(replaced, 48, "Folder")
                    }
            }
            else -> emptyList()
        }
    }
}

data class SavedMediaResult(
    val uri: String,
    val fileName: String,
    val displayPath: String,
    val sizeBytes: Long,
)

object AndroidStorageHelper {
    fun mimeTypeForExtension(ext: String): String {
        val clean = ext.lowercase().trimStart('.')
        return MimeTypeMap.getSingleton().getMimeTypeFromExtension(clean)
            ?: when (clean) {
                "mp4", "m4v" -> "video/mp4"
                "webm" -> "video/webm"
                "mkv" -> "video/x-matroska"
                "mov" -> "video/quicktime"
                "avi" -> "video/x-msvideo"
                "mp3" -> "audio/mpeg"
                "m4a", "aac" -> "audio/mp4"
                "wav" -> "audio/wav"
                "flac" -> "audio/flac"
                "ogg" -> "audio/ogg"
                "gif" -> "image/gif"
                "png" -> "image/png"
                "webp" -> "image/webp"
                else -> "image/jpeg"
            }
    }

    fun uniqueFileInDir(dir: File, stem: String, ext: String): File {
        dir.mkdirs()
        val safeStem = SmartNamer.sanitizeComponent(stem, 120, "media")
        val cleanExt = ext.lowercase().trimStart('.')
        var candidate = File(dir, "$safeStem.$cleanExt")
        var idx = 1
        while (candidate.exists()) {
            candidate = File(dir, "$safeStem ($idx).$cleanExt")
            idx++
        }
        return candidate
    }

    /**
     * Save a completed temp file into the user's chosen SAF folder or public Downloads/FETCH
     * without ever silently overwriting existing files.
     */
    fun saveToDestination(
        context: Context,
        sourceFile: File,
        desiredStem: String,
        ext: String,
        subfolderSegments: List<String>,
        treeUriString: String?,
    ): SavedMediaResult {
        val cleanExt = ext.lowercase().trimStart('.')
        val safeStem = SmartNamer.sanitizeComponent(desiredStem, 120, "media")
        val mime = mimeTypeForExtension(cleanExt)
        val sizeBytes = sourceFile.length()

        // 1. Try custom SAF directory if configured & accessible
        if (!treeUriString.isNullOrBlank()) {
            val treeUri = runCatching { Uri.parse(treeUriString) }.getOrNull()
            if (treeUri != null) {
                val rootDoc = runCatching { DocumentFile.fromTreeUri(context, treeUri) }.getOrNull()
                if (rootDoc != null && rootDoc.exists() && rootDoc.canWrite()) {
                    var targetDir: DocumentFile = rootDoc
                    for (seg in subfolderSegments) {
                        val existingSub = targetDir.findFile(seg)
                        targetDir = if (existingSub != null && existingSub.isDirectory) {
                            existingSub
                        } else {
                            targetDir.createDirectory(seg) ?: targetDir
                        }
                    }

                    var candidateName = "$safeStem.$cleanExt"
                    var idx = 1
                    while (targetDir.findFile(candidateName) != null) {
                        candidateName = "$safeStem ($idx).$cleanExt"
                        idx++
                    }

                    val created = targetDir.createFile(mime, candidateName)
                    if (created != null) {
                        context.contentResolver.openOutputStream(created.uri)?.use { out ->
                            sourceFile.inputStream().use { inp -> inp.copyTo(out) }
                        }
                        val subStr = if (subfolderSegments.isEmpty()) "" else "/${subfolderSegments.joinToString("/")}"
                        return SavedMediaResult(
                            uri = created.uri.toString(),
                            fileName = candidateName,
                            displayPath = "${rootDoc.name ?: "Custom Folder"}$subStr/$candidateName",
                            sizeBytes = sizeBytes,
                        )
                    }
                }
            }
        }

        // 2. Default: Public Downloads/FETCH via MediaStore (API 29+) or external Downloads (API 26-28)
        val subRel = (listOf("FETCH") + subfolderSegments).joinToString("/")
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val relPath = "${Environment.DIRECTORY_DOWNLOADS}/$subRel/"
            val uniqueName = resolveUniqueMediaStoreName(context, relPath, safeStem, cleanExt)
            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, uniqueName)
                put(MediaStore.Downloads.MIME_TYPE, mime)
                put(MediaStore.Downloads.RELATIVE_PATH, relPath)
                put(MediaStore.Downloads.IS_PENDING, 1)
            }
            val resolver = context.contentResolver
            val itemUri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: throw IllegalStateException("Could not create MediaStore destination in $relPath")

            try {
                resolver.openOutputStream(itemUri)?.use { out ->
                    sourceFile.inputStream().use { inp -> inp.copyTo(out) }
                } ?: throw IllegalStateException("Could not open output stream for $uniqueName")

                values.clear()
                values.put(MediaStore.Downloads.IS_PENDING, 0)
                resolver.update(itemUri, values, null, null)
                return SavedMediaResult(
                    uri = itemUri.toString(),
                    fileName = uniqueName,
                    displayPath = "Downloads/$subRel/$uniqueName",
                    sizeBytes = sizeBytes,
                )
            } catch (t: Throwable) {
                runCatching { resolver.delete(itemUri, null, null) }
                throw t
            }
        } else {
            @Suppress("DEPRECATION")
            val baseDownloads = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
            val targetDir = File(baseDownloads, subRel)
            val dest = uniqueFileInDir(targetDir, safeStem, cleanExt)
            sourceFile.copyTo(dest, overwrite = false)
            return SavedMediaResult(
                uri = Uri.fromFile(dest).toString(),
                fileName = dest.name,
                displayPath = dest.absolutePath,
                sizeBytes = sizeBytes,
            )
        }
    }

    private fun resolveUniqueMediaStoreName(
        context: Context,
        relPath: String,
        stem: String,
        ext: String,
    ): String {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return "$stem.$ext"
        val existingNames = mutableSetOf<String>()
        val projection = arrayOf(MediaStore.Downloads.DISPLAY_NAME)
        val selection = "${MediaStore.Downloads.RELATIVE_PATH} = ?"
        context.contentResolver.query(
            MediaStore.Downloads.EXTERNAL_CONTENT_URI,
            projection,
            selection,
            arrayOf(relPath),
            null,
        )?.use { cursor ->
            val col = cursor.getColumnIndex(MediaStore.Downloads.DISPLAY_NAME)
            while (col >= 0 && cursor.moveToNext()) {
                cursor.getString(col)?.let { existingNames.add(it.lowercase()) }
            }
        }
        var candidate = "$stem.$ext"
        var idx = 1
        while (candidate.lowercase() in existingNames) {
            candidate = "$stem ($idx).$ext"
            idx++
        }
        return candidate
    }

    fun copyUriToTempFile(context: Context, uri: Uri, workDir: File, prefix: String = "input"): File {
        workDir.mkdirs()
        val doc = DocumentFile.fromSingleUri(context, uri)
        val rawName = doc?.name ?: "${prefix}_${System.currentTimeMillis()}"
        val safeName = SmartNamer.sanitizeComponent(rawName.substringBeforeLast('.'), 60, prefix)
        val ext = rawName.substringAfterLast('.', "").takeIf { it.length in 1..6 } ?: "tmp"
        val temp = uniqueFileInDir(workDir, safeName, ext)
        context.contentResolver.openInputStream(uri)?.use { inp ->
            temp.outputStream().use { out -> inp.copyTo(out) }
        } ?: throw IllegalStateException("Cannot read selected file.")
        return temp
    }
}

data class ScannedMediaItem(
    val uri: String,
    val name: String,
    val sizeBytes: Long,
    val displayLocation: String,
)

data class DuplicateGroup(
    val matchKind: String, // "exact" | "media_content"
    val signature: String,
    val fileSizeBytes: Long,
    val items: List<ScannedMediaItem>,
)

object DuplicateDetector {
    private val mediaExts = setOf(
        "mp4", "webm", "mkv", "mov", "avi", "m4v",
        "mp3", "m4a", "wav", "flac", "aac", "ogg", "opus",
        "jpg", "jpeg", "png", "webp", "gif",
    )

    fun scanTreeUri(
        context: Context,
        treeUri: Uri?,
        includeMediaContent: Boolean,
        onProgress: (String) -> Unit,
    ): List<DuplicateGroup> {
        val scanned = mutableListOf<ScannedMediaItem>()
        if (treeUri != null) {
            val root = DocumentFile.fromTreeUri(context, treeUri)
            if (root != null && root.exists()) {
                collectDocumentFiles(root, root.name ?: "Folder", scanned)
            }
        } else {
            // Scan MediaStore Downloads/FETCH + public MediaStore entries if no custom folder selected
            collectMediaStoreDownloads(context, scanned)
        }

        onProgress("Indexed ${scanned.size} media files. Grouping by size...")
        val bySize = scanned.filter { it.sizeBytes > 0 }.groupBy { it.sizeBytes }
        val groups = mutableListOf<DuplicateGroup>()
        val exactUris = mutableSetOf<String>()

        for ((size, candidates) in bySize) {
            if (candidates.size < 2) continue
            val byHead = candidates.groupBy { sha256Uri(context, Uri.parse(it.uri), maxBytes = 64 * 1024) }
            for ((_, headGroup) in byHead) {
                if (headGroup.size < 2) continue
                val byFull = headGroup.groupBy { sha256Uri(context, Uri.parse(it.uri), maxBytes = null) }
                for ((hash, matches) in byFull) {
                    if (hash.isNotEmpty() && matches.size >= 2) {
                        val sorted = matches.sortedBy { it.name.lowercase() }
                        groups.add(
                            DuplicateGroup(
                                matchKind = "exact",
                                signature = hash.take(16),
                                fileSizeBytes = size,
                                items = sorted,
                            )
                        )
                        sorted.forEach { exactUris.add(it.uri) }
                    }
                }
            }
        }

        if (includeMediaContent) {
            onProgress("Checking decoded media fingerprints via FFmpeg...")
            val skipRedundant = groups.flatMap { it.items.drop(1) }.map { it.uri }.toSet()
            val workDir = File(context.cacheDir, "dup_scan").apply { mkdirs() }
            val byFp = mutableMapOf<String, MutableList<ScannedMediaItem>>()
            try {
                for (item in scanned) {
                    if (item.uri in skipRedundant) continue
                    val fp = mediaContentFingerprint(context, item, workDir) ?: continue
                    byFp.getOrPut(fp) { mutableListOf() }.add(item)
                }
            } finally {
                workDir.deleteRecursively()
            }
            for ((fp, matches) in byFp) {
                if (matches.size >= 2) {
                    val sorted = matches.sortedBy { it.name.lowercase() }
                    groups.add(
                        DuplicateGroup(
                            matchKind = "media_content",
                            signature = fp.take(16),
                            fileSizeBytes = sorted.first().sizeBytes,
                            items = sorted,
                        )
                    )
                }
            }
        }
        return groups
    }

    private fun collectDocumentFiles(
        dir: DocumentFile,
        pathPrefix: String,
        out: MutableList<ScannedMediaItem>,
    ) {
        for (child in dir.listFiles()) {
            val name = child.name ?: continue
            if (child.isDirectory) {
                collectDocumentFiles(child, "$pathPrefix/$name", out)
            } else if (child.isFile) {
                val ext = name.substringAfterLast('.', "").lowercase()
                if (ext in mediaExts) {
                    out.add(
                        ScannedMediaItem(
                            uri = child.uri.toString(),
                            name = name,
                            sizeBytes = child.length(),
                            displayLocation = pathPrefix,
                        )
                    )
                }
            }
        }
    }

    private fun collectMediaStoreDownloads(context: Context, out: MutableList<ScannedMediaItem>) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
            @Suppress("DEPRECATION")
            val dir = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), "FETCH")
            if (dir.exists()) {
                dir.walkTopDown().filter { it.isFile && it.extension.lowercase() in mediaExts }.forEach { f ->
                    out.add(
                        ScannedMediaItem(
                            uri = Uri.fromFile(f).toString(),
                            name = f.name,
                            sizeBytes = f.length(),
                            displayLocation = f.parent ?: "Downloads/FETCH",
                        )
                    )
                }
            }
            return
        }
        val projection = arrayOf(
            MediaStore.Downloads._ID,
            MediaStore.Downloads.DISPLAY_NAME,
            MediaStore.Downloads.SIZE,
            MediaStore.Downloads.RELATIVE_PATH,
        )
        context.contentResolver.query(
            MediaStore.Downloads.EXTERNAL_CONTENT_URI,
            projection,
            null,
            null,
            null,
        )?.use { c ->
            val idCol = c.getColumnIndexOrThrow(MediaStore.Downloads._ID)
            val nameCol = c.getColumnIndexOrThrow(MediaStore.Downloads.DISPLAY_NAME)
            val sizeCol = c.getColumnIndexOrThrow(MediaStore.Downloads.SIZE)
            val pathCol = c.getColumnIndexOrThrow(MediaStore.Downloads.RELATIVE_PATH)
            while (c.moveToNext()) {
                val name = c.getString(nameCol) ?: continue
                val ext = name.substringAfterLast('.', "").lowercase()
                if (ext !in mediaExts) continue
                val id = c.getLong(idCol)
                val uri = Uri.withAppendedPath(MediaStore.Downloads.EXTERNAL_CONTENT_URI, id.toString())
                out.add(
                    ScannedMediaItem(
                        uri = uri.toString(),
                        name = name,
                        sizeBytes = c.getLong(sizeCol),
                        displayLocation = (c.getString(pathCol) ?: "Downloads").trimEnd('/'),
                    )
                )
            }
        }
    }

    private fun sha256Uri(context: Context, uri: Uri, maxBytes: Int?): String {
        return runCatching {
            val md = MessageDigest.getInstance("SHA-256")
            val stream = if (uri.scheme == "file") {
                File(uri.path!!).inputStream()
            } else {
                context.contentResolver.openInputStream(uri)
            } ?: return ""

            stream.use { inp ->
                val buf = ByteArray(128 * 1024)
                var remaining = maxBytes
                while (true) {
                    val toRead = if (remaining == null) buf.size else minOf(buf.size, remaining)
                    if (toRead <= 0) break
                    val read = inp.read(buf, 0, toRead)
                    if (read <= 0) break
                    md.update(buf, 0, read)
                    if (remaining != null) remaining -= read
                }
            }
            md.digest().joinToString("") { "%02x".format(it) }
        }.getOrDefault("")
    }

    private fun mediaContentFingerprint(context: Context, item: ScannedMediaItem, workDir: File): String? {
        return runCatching {
            val uri = Uri.parse(item.uri)
            val tempIn = if (uri.scheme == "file") {
                File(uri.path!!)
            } else {
                AndroidStorageHelper.copyUriToTempFile(context, uri, workDir, "fp")
            }
            val res = FFmpegRunner.execute(
                context = context,
                args = listOf("-v", "error", "-i", tempIn.absolutePath, "-map", "0:v?", "-map", "0:a?", "-f", "md5", "-"),
            )
            if (uri.scheme != "file") tempIn.delete()
            val out = res.out.trim()
            if (res.exitCode == 0 && out.contains("MD5=")) {
                out.substringAfter("MD5=").lineSequence().firstOrNull()?.trim()
            } else {
                null
            }
        }.getOrNull()
    }
}
