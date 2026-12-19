package com.fetch.downloader.core.media

import android.content.Context
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import java.io.File

data class FFmpegResult(
    val exitCode: Int,
    val out: String,
)

object FFmpegRunner {
    private val timeRegex = Regex("""time=(\d+):(\d+):(\d+(?:\.\d+)?)""")

    private fun ensureRuntime(context: Context): Pair<String, File> {
        runCatching { YoutubeDL.getInstance().init(context.applicationContext) }
        runCatching { FFmpeg.getInstance().init(context.applicationContext) }
        val nativeDir = File(context.applicationInfo.nativeLibraryDir)
        val pkgRoot = File(context.noBackupFilesDir, "youtubedl-android/packages")
        val ffmpegLib = File(pkgRoot, "ffmpeg/usr/lib").absolutePath
        val pythonLib = File(pkgRoot, "python/usr/lib").absolutePath
        val ldPath = "$ffmpegLib:$pythonLib:${nativeDir.absolutePath}"
        return ldPath to nativeDir
    }

    fun execute(
        context: Context,
        args: List<String>,
        totalDurationSec: Double? = null,
        onPercent: ((Float) -> Unit)? = null,
    ): FFmpegResult {
        val (ldPath, nativeDir) = ensureRuntime(context)
        val bin = File(nativeDir, "libffmpeg.so")
        val cmd = listOf(bin.absolutePath) + args
        val pb = ProcessBuilder(cmd).redirectErrorStream(true)
        pb.environment()["LD_LIBRARY_PATH"] = ldPath
        pb.environment()["TMPDIR"] = context.cacheDir.absolutePath

        val proc = pb.start()
        val output = StringBuilder()
        proc.inputStream.bufferedReader().useLines { lines ->
            for (line in lines) {
                output.appendLine(line)
                if (onPercent != null && totalDurationSec != null && totalDurationSec > 0.0) {
                    timeRegex.find(line)?.let { m ->
                        val h = m.groupValues[1].toDoubleOrNull() ?: 0.0
                        val min = m.groupValues[2].toDoubleOrNull() ?: 0.0
                        val sec = m.groupValues[3].toDoubleOrNull() ?: 0.0
                        val elapsed = h * 3600.0 + min * 60.0 + sec
                        val pct = ((elapsed / totalDurationSec) * 100.0).toFloat().coerceIn(5f, 96f)
                        onPercent(pct)
                    }
                }
            }
        }
        val code = proc.waitFor()
        return FFmpegResult(code, output.toString())
    }

    fun executeProbe(context: Context, args: List<String>): FFmpegResult {
        val (ldPath, nativeDir) = ensureRuntime(context)
        val bin = File(nativeDir, "libffprobe.so")
        val cmd = listOf(bin.absolutePath) + args
        val pb = ProcessBuilder(cmd).redirectErrorStream(false)
        pb.environment()["LD_LIBRARY_PATH"] = ldPath
        pb.environment()["TMPDIR"] = context.cacheDir.absolutePath
        val proc = pb.start()
        val stdout = proc.inputStream.bufferedReader().readText()
        val stderr = proc.errorStream.bufferedReader().readText()
        val code = proc.waitFor()
        return FFmpegResult(code, if (stdout.isNotBlank()) stdout else stderr)
    }
}
