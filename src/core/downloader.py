"""Unified download engine for video, audio, image, GIF, and carousel media."""

from __future__ import annotations

import logging
import re
import ssl
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

import yt_dlp

from src.config import SOCKET_TIMEOUT_SECONDS
from src.core.dependencies import check_dependencies
from src.core.models import (
    CarouselItem,
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    ImageOption,
    MediaType,
)

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[DownloadProgress], None]
RateLimitProvider = Callable[[], int | None]


class DownloadCancelledError(Exception):
    """Internal exception raised to abort an active download."""


class DownloadPausedError(Exception):
    """Internal exception raised to pause an active download while preserving .part files."""


def sanitize_filename(name: str, max_len: int = 120) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        cleaned = "downloaded_media"
    return cleaned[:max_len].rstrip(" .")


def build_unique_base_path(output_dir: Path, title_or_stem: str, target_ext: str) -> Path:
    safe_title = sanitize_filename(title_or_stem, max_len=140)
    candidate = output_dir / safe_title
    if not candidate.with_suffix(f".{target_ext}").exists():
        return candidate

    idx = 1
    while True:
        numbered = output_dir / f"{safe_title} ({idx})"
        if not numbered.with_suffix(f".{target_ext}").exists():
            return numbered
        idx += 1


def glob_escape(text: str) -> str:
    return text.replace("[", "[[]").replace("]", "[]]").replace("*", "[*]").replace("?", "[?]")


def _cleanup_partial_files(output_dir: Path, base_stem: str) -> None:
    try:
        for path in output_dir.glob(f"{glob_escape(base_stem)}*"):
            if (
                path.suffix in (".part", ".ytdl")
                or ".part-" in path.name
                or path.name.endswith(".temp.mp4")
                or path.name.endswith(".temp.webm")
            ):
                path.unlink(missing_ok=True)
    except OSError as exc:
        logger.debug("Cleanup skipped: %s", exc)


def _is_transient_error(exc: Exception) -> bool:
    lower = str(exc).lower()
    return any(
        k in lower
        for k in (
            "timed out",
            "timeout",
            "connection",
            "reset by peer",
            "temporarily unavailable",
            "429",
            "502",
            "503",
            "504",
            "urlopen error",
            "incomplete read",
        )
    )


def _download_direct_file(
    url: str,
    dest_path: Path,
    on_progress: ProgressCallback,
    cancel_event: threading.Event,
    pause_event: threading.Event | None = None,
    rate_limit_provider: RateLimitProvider | None = None,
    *,
    percent_offset: float = 0.0,
    percent_span: float = 100.0,
    status_prefix: str = "Downloading image...",
) -> None:
    """Stream an image or direct asset via HTTPS with real-time progress, throttling, and cancellation."""
    ctx = ssl.create_default_context()
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
    )
    with urllib.request.urlopen(req, timeout=SOCKET_TIMEOUT_SECONDS, context=ctx) as resp:
        total_header = resp.headers.get("Content-Length")
        total_bytes = int(total_header) if total_header and total_header.isdigit() else None
        downloaded = 0
        start_time = time.monotonic()
        last_emit = 0.0
        window_bytes = 0
        window_start = start_time

        with dest_path.open("wb") as fh:
            while True:
                if cancel_event.is_set():
                    raise DownloadCancelledError("Download cancelled by user.")
                if pause_event is not None and pause_event.is_set():
                    raise DownloadPausedError("Download paused by user.")

                chunk = resp.read(64 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                downloaded += len(chunk)
                window_bytes += len(chunk)

                limit_bps = rate_limit_provider() if rate_limit_provider else None
                if limit_bps and limit_bps > 0:
                    elapsed_w = time.monotonic() - window_start
                    expected_w = window_bytes / float(limit_bps)
                    if expected_w > elapsed_w:
                        time.sleep(min(0.5, expected_w - elapsed_w))
                    if time.monotonic() - window_start >= 1.0:
                        window_bytes = 0
                        window_start = time.monotonic()

                now = time.monotonic()
                if now - last_emit >= 0.06 or (total_bytes and downloaded >= total_bytes):
                    last_emit = now
                    elapsed = max(0.01, now - start_time)
                    speed = downloaded / elapsed
                    pct = (
                        percent_offset + (downloaded / total_bytes) * percent_span
                        if total_bytes and total_bytes > 0
                        else percent_offset + percent_span * 0.5
                    )
                    eta = int((total_bytes - downloaded) / speed) if total_bytes and speed > 0 else None
                    on_progress(
                        DownloadProgress(
                            stage="downloading",
                            percent=min(100.0, pct),
                            downloaded_bytes=downloaded,
                            total_bytes=total_bytes,
                            speed_bytes_per_sec=speed,
                            eta_seconds=eta,
                            status_text=status_prefix,
                        )
                    )


class MediaDownloader:
    """Executes video, audio, image, GIF, and carousel downloads."""

    def download(
        self,
        request: DownloadRequest,
        on_progress: ProgressCallback,
        cancel_event: threading.Event,
        *,
        pause_event: threading.Event | None = None,
        rate_limit_provider: RateLimitProvider | None = None,
        resumable_base_override: Path | None = None,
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
            return DownloadResult(success=False, error_message="yt-dlp is not available.")

        if request.mode == "image":
            return self._download_single_image(
                request,
                on_progress,
                cancel_event,
                pause_event=pause_event,
                rate_limit_provider=rate_limit_provider,
            )

        if request.mode == "carousel":
            return self._download_carousel(
                request,
                deps.ffmpeg_path,
                on_progress,
                cancel_event,
                pause_event=pause_event,
                rate_limit_provider=rate_limit_provider,
            )

        return self._download_yt_dlp_media(
            request,
            deps.ffmpeg_path,
            deps.ffmpeg_available,
            on_progress,
            cancel_event,
            pause_event=pause_event,
            rate_limit_provider=rate_limit_provider,
            resumable_base_override=resumable_base_override,
        )

    def _download_single_image(
        self,
        request: DownloadRequest,
        on_progress: ProgressCallback,
        cancel_event: threading.Event,
        *,
        pause_event: threading.Event | None = None,
        rate_limit_provider: RateLimitProvider | None = None,
    ) -> DownloadResult:
        img_opt: ImageOption | None = request.image_option or (
            request.analysis.image_options[0] if request.analysis.image_options else None
        )
        if img_opt is None:
            return DownloadResult(success=False, error_message="No image option available to download.")

        stem = request.custom_filename_stem or request.analysis.title
        base_path = build_unique_base_path(request.output_dir, stem, img_opt.ext)
        dest_path = base_path.with_suffix(f".{img_opt.ext}")

        on_progress(DownloadProgress(stage="preparing", percent=0.0, status_text="Starting image download..."))
        try:
            _download_direct_file(
                img_opt.url,
                dest_path,
                on_progress,
                cancel_event,
                pause_event=pause_event,
                rate_limit_provider=rate_limit_provider,
            )
        except DownloadPausedError:
            dest_path.unlink(missing_ok=True)
            on_progress(DownloadProgress(stage="paused", percent=0.0, status_text="Paused"))
            return DownloadResult(success=False, paused=True, output_dir=request.output_dir)
        except DownloadCancelledError:
            dest_path.unlink(missing_ok=True)
            on_progress(DownloadProgress(stage="cancelled", percent=0.0, status_text="Download cancelled."))
            return DownloadResult(success=False, cancelled=True, output_dir=request.output_dir)
        except Exception as exc:  # noqa: BLE001
            dest_path.unlink(missing_ok=True)
            msg = f"Failed to download image: {exc}"
            on_progress(DownloadProgress(stage="error", percent=0.0, status_text=msg))
            return DownloadResult(
                success=False,
                output_dir=request.output_dir,
                error_message=msg,
                is_transient_network_error=_is_transient_error(exc),
            )

        size_bytes = dest_path.stat().st_size if dest_path.exists() else None
        on_progress(DownloadProgress(stage="finished", percent=100.0, status_text="Download complete!"))
        return DownloadResult(
            success=True,
            output_file=dest_path,
            output_files=[dest_path],
            output_dir=request.output_dir,
            format_label=img_opt.ext.upper(),
            file_size_bytes=size_bytes,
        )

    def _download_carousel(
        self,
        request: DownloadRequest,
        ffmpeg_path: str | None,
        on_progress: ProgressCallback,
        cancel_event: threading.Event,
        *,
        pause_event: threading.Event | None = None,
        rate_limit_provider: RateLimitProvider | None = None,
    ) -> DownloadResult:
        selected: list[CarouselItem] = [
            it for it in (request.carousel_items or request.analysis.carousel_items) if it.selected
        ]
        if not selected:
            return DownloadResult(success=False, error_message="Select at least one carousel item to download.")

        total_items = len(selected)
        saved_files: list[Path] = []
        base_stem = request.custom_filename_stem or sanitize_filename(request.analysis.title, 80)
        on_progress(DownloadProgress(stage="preparing", percent=0.0, status_text=f"Preparing {total_items} items..."))

        for idx, item in enumerate(selected):
            if cancel_event.is_set():
                on_progress(DownloadProgress(stage="cancelled", percent=0.0, status_text="Download cancelled."))
                return DownloadResult(success=False, cancelled=True, output_dir=request.output_dir)
            if pause_event is not None and pause_event.is_set():
                on_progress(DownloadProgress(stage="paused", percent=(idx / total_items) * 100.0, status_text="Paused"))
                return DownloadResult(success=False, paused=True, output_dir=request.output_dir)

            span = 100.0 / total_items
            offset = idx * span
            item_title = f"{base_stem} - {item.index:02d}"

            try:
                if item.media_type in (MediaType.IMAGE, MediaType.GIF) and item.image_options:
                    img = item.image_options[0]
                    dest = build_unique_base_path(request.output_dir, item_title, img.ext).with_suffix(f".{img.ext}")
                    _download_direct_file(
                        img.url,
                        dest,
                        on_progress,
                        cancel_event,
                        pause_event=pause_event,
                        rate_limit_provider=rate_limit_provider,
                        percent_offset=offset,
                        percent_span=span,
                        status_prefix=f"Downloading item {idx + 1} of {total_items}...",
                    )
                    saved_files.append(dest)
                elif item.video_options:
                    vopt = item.video_options[0]
                    base = build_unique_base_path(request.output_dir, item_title, vopt.container)
                    out_file = self._run_yt_dlp_single(
                        url=item.source_url,
                        outtmpl=f"{base}.%(ext)s",
                        format_selector=vopt.selector_string,
                        merge_container=vopt.container if vopt.needs_ffmpeg_merge else None,
                        ffmpeg_path=ffmpeg_path,
                        on_progress=lambda p, off=offset, sp=span, cur=idx + 1, tot=total_items: on_progress(
                            DownloadProgress(
                                stage=p.stage,
                                percent=min(100.0, off + (p.percent / 100.0) * sp),
                                downloaded_bytes=p.downloaded_bytes,
                                total_bytes=p.total_bytes,
                                speed_bytes_per_sec=p.speed_bytes_per_sec,
                                eta_seconds=p.eta_seconds,
                                status_text=f"Item {cur}/{tot}: {p.status_text}",
                            )
                        ),
                        cancel_event=cancel_event,
                        pause_event=pause_event,
                        rate_limit_provider=rate_limit_provider,
                        continuedl=request.resumable,
                    )
                    if out_file:
                        saved_files.append(out_file)
            except DownloadPausedError:
                on_progress(DownloadProgress(stage="paused", percent=offset, status_text="Paused"))
                return DownloadResult(success=False, paused=True, output_dir=request.output_dir)
            except DownloadCancelledError:
                on_progress(DownloadProgress(stage="cancelled", percent=0.0, status_text="Download cancelled."))
                return DownloadResult(success=False, cancelled=True, output_dir=request.output_dir)
            except Exception as exc:  # noqa: BLE001
                msg = f"Failed downloading item {idx + 1}: {exc}"
                on_progress(DownloadProgress(stage="error", percent=0.0, status_text=msg))
                return DownloadResult(
                    success=False,
                    output_dir=request.output_dir,
                    error_message=msg,
                    is_transient_network_error=_is_transient_error(exc),
                )

        total_size = sum(p.stat().st_size for p in saved_files if p.exists())
        on_progress(DownloadProgress(stage="finished", percent=100.0, status_text=f"Downloaded {len(saved_files)} items!"))
        return DownloadResult(
            success=True,
            output_file=saved_files[0] if saved_files else None,
            output_files=saved_files,
            output_dir=request.output_dir,
            format_label=f"Carousel ({len(saved_files)} files)",
            file_size_bytes=total_size,
        )

    def _run_yt_dlp_single(
        self,
        *,
        url: str,
        outtmpl: str,
        format_selector: str,
        merge_container: str | None,
        ffmpeg_path: str | None,
        on_progress: ProgressCallback,
        cancel_event: threading.Event,
        pause_event: threading.Event | None = None,
        rate_limit_provider: RateLimitProvider | None = None,
        postprocessors: list[dict[str, Any]] | None = None,
        postprocessor_args: dict[str, list[str]] | None = None,
        needs_ffmpeg: bool = False,
        has_two_streams: bool = False,
        mode: str = "video",
        continuedl: bool = True,
    ) -> Path | None:
        final_filepath: Path | None = None
        last_emit_time = 0.0
        stream_index = 0
        last_downloaded = 0
        last_time = time.monotonic()

        def progress_hook(d: dict[str, Any]) -> None:
            nonlocal last_emit_time, stream_index, final_filepath, last_downloaded, last_time
            if cancel_event.is_set():
                raise DownloadCancelledError("Download cancelled by user.")
            if pause_event is not None and pause_event.is_set():
                raise DownloadPausedError("Download paused by user.")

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

                # Dynamic cooperative bandwidth throttling
                if isinstance(downloaded, (int, float)) and rate_limit_provider:
                    limit_bps = rate_limit_provider()
                    if limit_bps and limit_bps > 0:
                        delta_bytes = max(0, int(downloaded) - last_downloaded)
                        delta_t = max(0.001, now - last_time)
                        if delta_bytes > 0 and (delta_bytes / delta_t) > limit_bps:
                            sleep_sec = min(0.6, (delta_bytes / float(limit_bps)) - delta_t)
                            if sleep_sec > 0.005:
                                time.sleep(sleep_sec)
                                now = time.monotonic()
                        last_downloaded = int(downloaded)
                        last_time = now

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
                        label = "Downloading video stream..."
                        overall_pct = raw_pct * 0.80
                    elif acodec and acodec != "none" and (not vcodec or vcodec == "none"):
                        label = "Downloading audio stream..."
                        overall_pct = 80.0 + raw_pct * 0.15
                    else:
                        label = "Downloading..."
                        overall_pct = raw_pct * 0.95
                else:
                    label = "Downloading audio..." if mode == "audio" else "Downloading video..."
                    overall_pct = raw_pct * (0.92 if needs_ffmpeg else 1.0)

                on_progress(
                    DownloadProgress(
                        stage="downloading",
                        percent=overall_pct,
                        downloaded_bytes=int(downloaded) if isinstance(downloaded, (int, float)) else None,
                        total_bytes=int(total) if isinstance(total, (int, float)) else None,
                        speed_bytes_per_sec=float(speed) if isinstance(speed, (int, float)) else None,
                        eta_seconds=int(eta) if isinstance(eta, (int, float)) else None,
                        status_text=label,
                    )
                )
            elif status == "finished":
                stream_index += 1
                last_downloaded = 0
                last_time = time.monotonic()
                if has_two_streams and stream_index == 1:
                    on_progress(
                        DownloadProgress(
                            stage="downloading",
                            percent=80.0,
                            status_text="Video downloaded. Fetching audio...",
                        )
                    )
                elif needs_ffmpeg:
                    stage = "converting" if mode == "audio" else "merging"
                    txt = "Converting audio with FFmpeg..." if stage == "converting" else "Processing with FFmpeg..."
                    on_progress(DownloadProgress(stage=stage, percent=95.0, status_text=txt))

        def postprocessor_hook(d: dict[str, Any]) -> None:
            nonlocal final_filepath
            if cancel_event.is_set():
                raise DownloadCancelledError("Download cancelled by user.")
            if pause_event is not None and pause_event.is_set():
                raise DownloadPausedError("Download paused by user.")
            info_dict = d.get("info_dict") or {}
            pp_fp = info_dict.get("filepath")
            if pp_fp:
                final_filepath = Path(pp_fp)
            if d.get("status") == "started":
                stage = "converting" if mode == "audio" else "merging"
                txt = "Converting audio with FFmpeg..." if stage == "converting" else "Merging streams with FFmpeg..."
                on_progress(DownloadProgress(stage=stage, percent=96.0, status_text=txt))

        ydl_opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "outtmpl": outtmpl,
            "windowsfilenames": True,
            "overwrites": not continuedl,
            "continuedl": continuedl,
            "format": format_selector,
            "socket_timeout": SOCKET_TIMEOUT_SECONDS,
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
        }
        initial_limit = rate_limit_provider() if rate_limit_provider else None
        if initial_limit and initial_limit > 0:
            ydl_opts["ratelimit"] = initial_limit
        if ffmpeg_path:
            ydl_opts["ffmpeg_location"] = str(Path(ffmpeg_path).parent)
        if merge_container:
            ydl_opts["merge_output_format"] = merge_container
        if postprocessors:
            ydl_opts["postprocessors"] = postprocessors
        if postprocessor_args:
            ydl_opts["postprocessor_args"] = postprocessor_args

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if isinstance(info, dict):
                reqs = info.get("requested_downloads")
                if isinstance(reqs, list) and reqs and reqs[0].get("filepath"):
                    final_filepath = Path(reqs[0]["filepath"])
                elif info.get("filepath"):
                    final_filepath = Path(str(info["filepath"]))

        return final_filepath

    def _download_yt_dlp_media(
        self,
        request: DownloadRequest,
        ffmpeg_path: str | None,
        ffmpeg_available: bool,
        on_progress: ProgressCallback,
        cancel_event: threading.Event,
        *,
        pause_event: threading.Event | None = None,
        rate_limit_provider: RateLimitProvider | None = None,
        resumable_base_override: Path | None = None,
    ) -> DownloadResult:
        if request.mode == "video":
            vopt = request.video_option
            if vopt is None:
                return DownloadResult(success=False, error_message="Please select a video quality first.")
            target_ext = "gif" if vopt.convert_to_gif else vopt.container
            needs_ffmpeg = vopt.needs_ffmpeg_merge or vopt.convert_to_gif
            has_two_streams = vopt.needs_ffmpeg_merge
            format_selector = vopt.selector_string
            merge_container = vopt.container if vopt.needs_ffmpeg_merge else None
            postprocessors = None
            postprocessor_args = (
                {"merger": ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]}
                if (vopt.needs_ffmpeg_merge and vopt.container == "mp4" and vopt.audio_codec and vopt.audio_codec != "AAC")
                else None
            )
            format_label = f"{target_ext.upper()} · {vopt.resolution_label}"
        else:
            aopt = request.audio_option
            if aopt is None:
                return DownloadResult(success=False, error_message="Please select an audio format first.")
            target_ext = aopt.target_container
            needs_ffmpeg = aopt.requires_transcode
            has_two_streams = False
            format_selector = aopt.source_format_id
            merge_container = None
            postprocessors = (
                [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": aopt.target_container,
                        "preferredquality": str(aopt.bitrate_kbps),
                    }
                ]
                if aopt.requires_transcode
                else None
            )
            postprocessor_args = None
            format_label = f"{target_ext.upper()} · {aopt.bitrate_kbps} kbps"

        if needs_ffmpeg and not ffmpeg_available:
            return DownloadResult(
                success=False,
                error_message="FFmpeg is required for this format (merging streams or converting audio/GIF).",
            )

        temp_ext = "mp4" if (request.mode == "video" and request.video_option and request.video_option.convert_to_gif) else target_ext
        if resumable_base_override is not None:
            base_path = resumable_base_override
        else:
            stem = request.custom_filename_stem or request.analysis.title
            base_path = build_unique_base_path(request.output_dir, stem, target_ext)
        outtmpl = f"{base_path}.%(ext)s"

        on_progress(DownloadProgress(stage="preparing", percent=0.0, status_text="Starting download..."))

        try:
            final_fp = self._run_yt_dlp_single(
                url=request.analysis.canonical_url,
                outtmpl=outtmpl,
                format_selector=format_selector,
                merge_container=merge_container,
                ffmpeg_path=ffmpeg_path,
                on_progress=on_progress,
                cancel_event=cancel_event,
                pause_event=pause_event,
                rate_limit_provider=rate_limit_provider,
                postprocessors=postprocessors,
                postprocessor_args=postprocessor_args,
                needs_ffmpeg=needs_ffmpeg,
                has_two_streams=has_two_streams,
                mode=request.mode,
                continuedl=request.resumable,
            )

            if request.mode == "video" and request.video_option and request.video_option.convert_to_gif:
                src_mp4 = final_fp if (final_fp and final_fp.exists()) else base_path.with_suffix(f".{temp_ext}")
                gif_dest = base_path.with_suffix(".gif")
                if not ffmpeg_path or not src_mp4.exists():
                    raise RuntimeError("Missing FFmpeg or source video for GIF conversion.")
                on_progress(DownloadProgress(stage="converting", percent=95.0, status_text="Converting to GIF with FFmpeg..."))
                proc = subprocess.run(
                    [
                        ffmpeg_path,
                        "-y",
                        "-i",
                        str(src_mp4),
                        "-vf",
                        "fps=15,scale=iw:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse",
                        str(gif_dest),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                src_mp4.unlink(missing_ok=True)
                if proc.returncode != 0 or not gif_dest.exists():
                    raise RuntimeError(proc.stderr or "FFmpeg GIF conversion failed.")
                final_fp = gif_dest

        except DownloadPausedError:
            on_progress(DownloadProgress(stage="paused", percent=0.0, status_text="Paused"))
            return DownloadResult(success=False, paused=True, output_dir=request.output_dir)
        except DownloadCancelledError:
            _cleanup_partial_files(request.output_dir, base_path.name)
            on_progress(DownloadProgress(stage="cancelled", percent=0.0, status_text="Download cancelled."))
            return DownloadResult(success=False, cancelled=True, output_dir=request.output_dir)
        except Exception as exc:  # noqa: BLE001
            if pause_event is not None and pause_event.is_set():
                on_progress(DownloadProgress(stage="paused", percent=0.0, status_text="Paused"))
                return DownloadResult(success=False, paused=True, output_dir=request.output_dir)
            if cancel_event.is_set():
                _cleanup_partial_files(request.output_dir, base_path.name)
                on_progress(DownloadProgress(stage="cancelled", percent=0.0, status_text="Download cancelled."))
                return DownloadResult(success=False, cancelled=True, output_dir=request.output_dir)
            logger.exception("Download failed")
            err = _friendly_download_error(exc)
            on_progress(DownloadProgress(stage="error", percent=0.0, status_text=err))
            return DownloadResult(
                success=False,
                output_dir=request.output_dir,
                error_message=err,
                is_transient_network_error=_is_transient_error(exc),
            )

        expected = base_path.with_suffix(f".{target_ext}")
        if expected.exists():
            final_fp = expected
        elif final_fp is None or not final_fp.exists():
            matches = [m for m in sorted(request.output_dir.glob(f"{glob_escape(base_path.name)}.*")) if m.suffix not in (".part", ".ytdl")]
            if matches:
                final_fp = matches[0]

        size_bytes = final_fp.stat().st_size if (final_fp and final_fp.exists()) else None
        on_progress(DownloadProgress(stage="finished", percent=100.0, status_text="Download complete!"))
        return DownloadResult(
            success=True,
            output_file=final_fp,
            output_files=[final_fp] if final_fp else [],
            output_dir=request.output_dir,
            format_label=format_label,
            file_size_bytes=size_bytes,
        )


def _friendly_download_error(exc: Exception) -> str:
    msg = str(exc).strip()
    lower = msg.lower()
    if "ffmpeg" in lower:
        return "FFmpeg encountered an error while processing the media."
    if "no space left" in lower or "errno 28" in lower:
        return "Not enough disk space in the selected download folder."
    if "permission denied" in lower or "errno 13" in lower:
        return "Permission denied writing to the selected folder."
    if "requested format is not available" in lower:
        return "That format is no longer available. Click Analyze again to refresh."
    if _is_transient_error(exc):
        return "Network connection interrupted during download. Click Retry to resume."
    if msg.startswith("ERROR:"):
        msg = msg[len("ERROR:"):].strip()
    return msg or "Download failed due to an unexpected error."
