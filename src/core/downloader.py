"""yt-dlp + FFmpeg download engine with real-time progress and cancellation."""

from __future__ import annotations

import logging
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

import yt_dlp

from src.config import SOCKET_TIMEOUT_SECONDS
from src.core.dependencies import check_dependencies
from src.core.models import DownloadProgress, DownloadRequest, DownloadResult

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[DownloadProgress], None]


class DownloadCancelledError(Exception):
    """Internal exception raised from yt-dlp hooks to abort an active download."""


class DownloadError(RuntimeError):
    """User-facing download failure."""


def sanitize_filename(name: str, max_len: int = 140) -> str:
    """Make a title safe for Windows, macOS, and Linux file systems."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        cleaned = "youtube_media"
    return cleaned[:max_len].rstrip(" .")


def build_unique_base_path(output_dir: Path, title: str, target_ext: str) -> Path:
    """Return a non-colliding base path (without extension) in output_dir."""
    safe_title = sanitize_filename(title)
    candidate = output_dir / safe_title
    if not candidate.with_suffix(f".{target_ext}").exists():
        return candidate

    index = 1
    while True:
        numbered = output_dir / f"{safe_title} ({index})"
        if not numbered.with_suffix(f".{target_ext}").exists():
            return numbered
        index += 1


def _cleanup_partial_files(output_dir: Path, base_stem: str) -> None:
    """Best-effort cleanup of leftover .part or .ytdl files after cancellation."""
    try:
        for path in output_dir.glob(f"{glob_escape(base_stem)}*"):
            if path.suffix in (".part", ".ytdl") or ".part-" in path.name or path.name.endswith(".temp.mp4") or path.name.endswith(".temp.webm"):
                path.unlink(missing_ok=True)
    except OSError as exc:
        logger.debug("Partial cleanup skipped: %s", exc)


def glob_escape(text: str) -> str:
    return text.replace("[", "[[]").replace("]", "[]]").replace("*", "[*]").replace("?", "[?]")


class VideoDownloader:
    """Executes video and audio downloads using yt-dlp and FFmpeg."""

    def download(
        self,
        request: DownloadRequest,
        on_progress: ProgressCallback,
        cancel_event: threading.Event,
    ) -> DownloadResult:
        output_dir = request.output_dir
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return DownloadResult(
                success=False,
                error_message=f"Cannot access download folder '{output_dir}': {exc}",
            )

        deps = check_dependencies()
        if not deps.yt_dlp_available:
            return DownloadResult(
                success=False,
                error_message="yt-dlp is missing. Please reinstall dependencies.",
            )

        if request.mode == "video":
            if request.video_option is None:
                return DownloadResult(success=False, error_message="Please select a video quality first.")
            target_ext = request.video_option.container
            needs_ffmpeg = request.video_option.needs_ffmpeg_merge
        else:
            if request.audio_option is None:
                return DownloadResult(success=False, error_message="Please select an audio format first.")
            target_ext = request.audio_option.target_container
            needs_ffmpeg = request.audio_option.requires_transcode

        if needs_ffmpeg and not deps.ffmpeg_available:
            return DownloadResult(
                success=False,
                error_message=(
                    "FFmpeg is required for this format/quality (merging HD streams or converting audio). "
                    "Please install FFmpeg and make sure it is on your system PATH."
                ),
            )

        base_path = build_unique_base_path(output_dir, request.metadata.title, target_ext)
        outtmpl = f"{base_path}.%(ext)s"

        final_filepath: Path | None = None
        last_emit_time = 0.0
        stream_index = 0
        has_two_streams = bool(
            request.mode == "video"
            and request.video_option is not None
            and request.video_option.needs_ffmpeg_merge
        )

        on_progress(
            DownloadProgress(
                stage="preparing",
                percent=0.0,
                status_text="Starting download...",
            )
        )

        def progress_hook(d: dict[str, Any]) -> None:
            nonlocal last_emit_time, stream_index, final_filepath
            if cancel_event.is_set():
                raise DownloadCancelledError("Download cancelled by user.")

            status = d.get("status")
            filename = d.get("filename")
            if filename:
                final_filepath = Path(filename)

            if status == "downloading":
                now = time.monotonic()
                downloaded = d.get("downloaded_bytes")
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                speed = d.get("speed")
                eta = d.get("eta")

                # Throttle UI notifications slightly (~12Hz) to stay smooth and lightweight
                if now - last_emit_time < 0.08 and downloaded != total:
                    return
                last_emit_time = now

                raw_pct = 0.0
                if isinstance(downloaded, (int, float)) and isinstance(total, (int, float)) and total > 0:
                    raw_pct = min(100.0, max(0.0, (float(downloaded) / float(total)) * 100.0))

                info_dict = d.get("info_dict") or {}
                vcodec = info_dict.get("vcodec")
                acodec = info_dict.get("acodec")
                if has_two_streams:
                    if vcodec and vcodec != "none" and (not acodec or acodec == "none"):
                        stream_label = "Downloading video stream..."
                        overall_pct = raw_pct * 0.80
                    elif acodec and acodec != "none" and (not vcodec or vcodec == "none"):
                        stream_label = "Downloading audio stream..."
                        overall_pct = 80.0 + raw_pct * 0.15
                    else:
                        stream_label = "Downloading..."
                        overall_pct = raw_pct * 0.95
                else:
                    stream_label = "Downloading audio..." if request.mode == "audio" else "Downloading video..."
                    overall_pct = raw_pct * (0.92 if needs_ffmpeg else 1.0)

                on_progress(
                    DownloadProgress(
                        stage="downloading",
                        percent=overall_pct,
                        downloaded_bytes=int(downloaded) if isinstance(downloaded, (int, float)) else None,
                        total_bytes=int(total) if isinstance(total, (int, float)) else None,
                        speed_bytes_per_sec=float(speed) if isinstance(speed, (int, float)) else None,
                        eta_seconds=int(eta) if isinstance(eta, (int, float)) else None,
                        status_text=stream_label,
                        stream_label=stream_label,
                    )
                )
            elif status == "finished":
                stream_index += 1
                if has_two_streams and stream_index == 1:
                    on_progress(
                        DownloadProgress(
                            stage="downloading",
                            percent=80.0,
                            status_text="Video stream downloaded. Fetching audio...",
                        )
                    )
                elif needs_ffmpeg:
                    stage = "converting" if request.mode == "audio" else "merging"
                    label = "Converting audio with FFmpeg..." if stage == "converting" else "Merging video & audio with FFmpeg..."
                    on_progress(
                        DownloadProgress(
                            stage=stage,
                            percent=95.0,
                            status_text=label,
                        )
                    )

        def postprocessor_hook(d: dict[str, Any]) -> None:
            nonlocal final_filepath
            if cancel_event.is_set():
                raise DownloadCancelledError("Download cancelled by user.")
            status = d.get("status")
            info_dict = d.get("info_dict") or {}
            pp_filepath = info_dict.get("filepath")
            if pp_filepath:
                final_filepath = Path(pp_filepath)
            if status == "started":
                stage = "converting" if request.mode == "audio" else "merging"
                label = "Converting audio with FFmpeg..." if stage == "converting" else "Merging streams with FFmpeg..."
                on_progress(
                    DownloadProgress(
                        stage=stage,
                        percent=96.0,
                        status_text=label,
                    )
                )
            elif status == "finished" and pp_filepath:
                final_filepath = Path(pp_filepath)

        ydl_opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "outtmpl": outtmpl,
            "windowsfilenames": True,
            "overwrites": True,
            "continuedl": False,
            "socket_timeout": SOCKET_TIMEOUT_SECONDS,
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
        }

        if deps.ffmpeg_path:
            ydl_opts["ffmpeg_location"] = str(Path(deps.ffmpeg_path).parent)

        if request.mode == "video":
            opt = request.video_option
            assert opt is not None
            ydl_opts["format"] = opt.selector_string
            if opt.needs_ffmpeg_merge:
                ydl_opts["merge_output_format"] = opt.container
                # If MP4 container receives an Opus audio fallback, tell FFmpeg to transcode audio to AAC cleanly.
                if opt.container == "mp4" and opt.audio_codec and opt.audio_codec != "AAC":
                    ydl_opts["postprocessor_args"] = {
                        "merger": ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]
                    }
        else:
            aopt = request.audio_option
            assert aopt is not None
            ydl_opts["format"] = aopt.source_format_id
            if aopt.requires_transcode:
                ydl_opts["postprocessors"] = [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": aopt.target_container,
                        "preferredquality": str(aopt.bitrate_kbps),
                    }
                ]

        logger.info(
            "Starting download: id=%s mode=%s format=%s out=%s",
            request.metadata.video_id,
            request.mode,
            ydl_opts.get("format"),
            outtmpl,
        )

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(request.metadata.canonical_url, download=True)
                if isinstance(info, dict):
                    requested = info.get("requested_downloads")
                    if isinstance(requested, list) and requested:
                        req_fp = requested[0].get("filepath")
                        if req_fp:
                            final_filepath = Path(req_fp)
                    elif info.get("filepath"):
                        final_filepath = Path(str(info["filepath"]))
        except DownloadCancelledError:
            logger.info("Download cancelled by user for %s", request.metadata.video_id)
            _cleanup_partial_files(output_dir, base_path.name)
            on_progress(
                DownloadProgress(
                    stage="cancelled",
                    percent=0.0,
                    status_text="Download cancelled.",
                )
            )
            return DownloadResult(success=False, cancelled=True, output_dir=output_dir)
        except Exception as exc:  # noqa: BLE001
            if cancel_event.is_set():
                logger.info("Download cancelled during error handling for %s", request.metadata.video_id)
                _cleanup_partial_files(output_dir, base_path.name)
                on_progress(
                    DownloadProgress(
                        stage="cancelled",
                        percent=0.0,
                        status_text="Download cancelled.",
                    )
                )
                return DownloadResult(success=False, cancelled=True, output_dir=output_dir)

            logger.exception("Download failed for %s", request.metadata.video_id)
            error_msg = _friendly_download_error(exc)
            on_progress(
                DownloadProgress(
                    stage="error",
                    percent=0.0,
                    status_text=error_msg,
                )
            )
            return DownloadResult(
                success=False,
                output_dir=output_dir,
                error_message=error_msg,
            )

        expected_final = base_path.with_suffix(f".{target_ext}")
        if expected_final.exists():
            final_filepath = expected_final
        elif final_filepath is None or not final_filepath.exists():
            # Fallback glob check in output_dir for matching stem
            matches = sorted(output_dir.glob(f"{glob_escape(base_path.name)}.*"))
            non_part = [m for m in matches if m.suffix not in (".part", ".ytdl")]
            if non_part:
                final_filepath = non_part[0]

        on_progress(
            DownloadProgress(
                stage="finished",
                percent=100.0,
                status_text="Download complete!",
            )
        )
        logger.info("Download succeeded: %s", final_filepath)
        return DownloadResult(
            success=True,
            output_file=final_filepath,
            output_dir=output_dir,
        )


def _friendly_download_error(exc: Exception) -> str:
    msg = str(exc).strip()
    lower = msg.lower()
    if "ffmpeg" in lower:
        return "FFmpeg encountered an error while processing the media file."
    if "no space left" in lower or "errno 28" in lower:
        return "Not enough disk space in the selected download folder."
    if "permission denied" in lower or "errno 13" in lower:
        return "Permission denied writing to the selected download folder."
    if "requested format is not available" in lower:
        return "The selected format is no longer available. Click Analyze again to refresh formats."
    if "timed out" in lower or "connection" in lower or "urlopen error" in lower:
        return "Network connection interrupted during download. Please try again."
    if msg.startswith("ERROR:"):
        msg = msg[len("ERROR:"):].strip()
    return msg or "Download failed due to an unexpected error."
