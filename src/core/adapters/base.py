"""Shared base adapter and yt-dlp format normalization helpers."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

import yt_dlp

from src.config import SOCKET_TIMEOUT_SECONDS
from src.core.models import (
    AudioFormatOption,
    MediaAnalysis,
    PlatformId,
    ThumbnailInfo,
    VideoFormatOption,
)
from src.core.platform_detector import ValidatedPlatformUrl

logger = logging.getLogger(__name__)

IMAGE_EXTS = {"jpg", "jpeg", "png", "webp"}


class AnalysisError(RuntimeError):
    """User-facing error raised when media analysis fails."""


def normalize_video_codec(raw_vcodec: str | None) -> str:
    if not raw_vcodec or raw_vcodec == "none":
        return "Unknown"
    lower = raw_vcodec.lower()
    if lower.startswith("avc1") or "h264" in lower:
        return "H.264"
    if lower.startswith("vp09") or lower.startswith("vp9"):
        return "VP9"
    if lower.startswith("av01") or lower == "av1":
        return "AV1"
    if lower.startswith("hev1") or lower.startswith("hvc1") or "h265" in lower or "hevc" in lower or "bytevc1" in lower:
        return "H.265"
    if lower.startswith("mp4v"):
        return "MPEG-4"
    return raw_vcodec.split(".")[0].upper()


def normalize_audio_codec(raw_acodec: str | None) -> str:
    if not raw_acodec or raw_acodec == "none":
        return "Unknown"
    lower = raw_acodec.lower()
    if lower.startswith("mp4a") or "aac" in lower:
        return "AAC"
    if "opus" in lower:
        return "Opus"
    if "mp3" in lower:
        return "MP3"
    if "vorbis" in lower:
        return "Vorbis"
    if "flac" in lower:
        return "FLAC"
    return raw_acodec.split(".")[0].upper()


def format_resolution_label(height: int) -> str:
    if height >= 4320:
        return "8K (4320p)"
    if height >= 2160:
        return "4K (2160p)"
    if height >= 1440:
        return "1440p"
    return f"{height}p"


def format_upload_date(raw_date: str | None, timestamp: int | float | None = None) -> str:
    if raw_date:
        try:
            return datetime.strptime(raw_date, "%Y%m%d").strftime("%b %d, %Y")
        except ValueError:
            return raw_date
    if isinstance(timestamp, (int, float)) and timestamp > 0:
        try:
            return datetime.fromtimestamp(timestamp).strftime("%b %d, %Y")
        except (OSError, OverflowError, ValueError):
            pass
    return "Unknown date"


def extract_thumbnails_from_info(info: dict[str, Any]) -> list[ThumbnailInfo]:
    """Extract real available thumbnail resolutions without upscaling or inventing sizes."""
    raw = info.get("thumbnails") or []
    seen_urls: set[str] = set()
    items: list[ThumbnailInfo] = []

    for thumb in raw:
        if not isinstance(thumb, dict):
            continue
        url = str(thumb.get("url") or "").strip()
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        w = int(thumb["width"]) if isinstance(thumb.get("width"), (int, float)) and thumb["width"] > 0 else None
        h = int(thumb["height"]) if isinstance(thumb.get("height"), (int, float)) and thumb["height"] > 0 else None
        ext = "webp" if ".webp" in url.lower() else ("png" if ".png" in url.lower() else "jpg")
        label = f"{w}×{h}" if (w and h) else str(thumb.get("id") or ext.upper())
        items.append(ThumbnailInfo(url=url, width=w, height=h, ext=ext, label=label))

    fallback = info.get("thumbnail")
    if fallback and str(fallback) not in seen_urls:
        u = str(fallback)
        ext = "webp" if ".webp" in u.lower() else ("png" if ".png" in u.lower() else "jpg")
        items.append(ThumbnailInfo(url=u, ext=ext, label="Default"))

    items.sort(key=lambda t: ((t.width or 0) * (t.height or 0), 0 if t.ext == "webp" else 1), reverse=True)
    return items


def pick_thumbnail_url(info: dict[str, Any]) -> str | None:
    thumbnails = info.get("thumbnails") or []
    best_url: str | None = None
    best_score = -1
    for thumb in thumbnails:
        if not isinstance(thumb, dict):
            continue
        url = thumb.get("url")
        if not url:
            continue
        width = int(thumb.get("width") or 0)
        height = int(thumb.get("height") or 0)
        pref = int(thumb.get("preference") or 0)
        score = width * height + pref * 1000
        if ".webp" not in url.lower():
            score += 500
        if score > best_score:
            best_score = score
            best_url = url
    return best_url or info.get("thumbnail")


def estimate_stream_bytes(fmt: dict[str, Any], duration_seconds: int | None) -> tuple[int | None, bool]:
    exact = fmt.get("filesize")
    if isinstance(exact, (int, float)) and exact > 0:
        return int(exact), False
    approx = fmt.get("filesize_approx")
    if isinstance(approx, (int, float)) and approx > 0:
        return int(approx), True
    tbr = fmt.get("tbr")
    if isinstance(tbr, (int, float)) and tbr > 0 and duration_seconds and duration_seconds > 0:
        return int((float(tbr) * 1000.0 / 8.0) * duration_seconds), True
    return None, True


def compatibility_rank(container: str, video_codec: str) -> int:
    c = container.lower()
    if c == "mp4":
        return {"H.264": 0, "VP9": 1, "AV1": 2, "H.265": 3}.get(video_codec, 4)
    if c == "webm":
        return {"VP9": 5, "AV1": 6}.get(video_codec, 7)
    return 8


def map_yt_dlp_error(exc: Exception, platform: PlatformId) -> str:
    msg = str(exc).strip()
    lower = msg.lower()
    pname = platform.display_name

    if "private video" in lower or "this video is private" in lower:
        return f"This {pname} post is private and cannot be downloaded."
    if "video unavailable" in lower or "has been removed" in lower or "status not found" in lower:
        return f"This {pname} media is unavailable or has been removed."
    if "login required" in lower or "sign in" in lower or "cookies" in lower or "empty media response" in lower:
        return f"{pname} requires login or blocked anonymous access for this post."
    if "age-restricted" in lower or "confirm your age" in lower:
        return f"This {pname} content is age-restricted."
    if "copyright" in lower or "blocked it" in lower or "not available in your country" in lower:
        return f"This {pname} content is restricted due to copyright or regional availability."
    if "rate-limit" in lower or "429" in lower or "too many requests" in lower:
        return f"{pname} temporarily rate-limited requests. Please try again in a moment."
    if "no video formats found" in lower or "there is no video" in lower:
        return f"No downloadable video stream was found at this {pname} URL."
    if "timed out" in lower or "failed to resolve" in lower or "urlopen error" in lower or "connection" in lower:
        return f"Network error while contacting {pname}. Check your internet connection."
    if "unsupported url" in lower:
        return f"This {pname} URL format is not supported."
    if msg.startswith("ERROR:"):
        msg = msg[len("ERROR:"):].strip()
    return msg or f"Unable to analyze this {pname} URL."


def extract_yt_dlp_info(
    url: str,
    platform: PlatformId,
    *,
    allow_playlist: bool = False,
    extra_opts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run yt-dlp metadata extraction without downloading media."""
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": not allow_playlist,
        "extract_flat": False,
        "socket_timeout": SOCKET_TIMEOUT_SECONDS,
        "ignoreerrors": False,
    }
    if extra_opts:
        opts.update(extra_opts)

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:  # noqa: BLE001
        logger.warning("yt-dlp analysis failed (%s) for %s: %s", platform.value, url, exc)
        raise AnalysisError(map_yt_dlp_error(exc, platform)) from exc

    if not isinstance(info, dict):
        raise AnalysisError(f"No metadata was returned for this {platform.display_name} link.")
    return info


def parse_streams_from_info(
    info: dict[str, Any],
    *,
    duration_seconds: int | None,
    detect_tiktok_watermark: bool = False,
    offer_gif_conversion: bool = False,
) -> dict[str, Any]:
    """Parse raw yt-dlp formats into sorted VideoFormatOption and AudioFormatOption lists."""
    raw_formats: list[dict[str, Any]] = [f for f in (info.get("formats") or []) if isinstance(f, dict)]

    audio_streams: list[dict[str, Any]] = []
    for fmt in raw_formats:
        vcodec = fmt.get("vcodec")
        acodec = fmt.get("acodec")
        protocol = (fmt.get("protocol") or "").lower()
        ext = (fmt.get("ext") or "").lower()
        if ext == "mhtml" or protocol == "mhtml":
            continue
        if (not vcodec or vcodec == "none") and acodec and acodec != "none":
            audio_streams.append(fmt)

    def audio_sort_key(fmt: dict[str, Any]) -> tuple[int, float]:
        abr = float(fmt.get("abr") or fmt.get("tbr") or 0.0)
        return (1 if fmt.get("filesize") else 0, abr)

    m4a_streams = sorted(
        [f for f in audio_streams if (f.get("ext") or "").lower() == "m4a" or "mp4a" in (f.get("acodec") or "").lower()],
        key=audio_sort_key,
        reverse=True,
    )
    webm_streams = sorted(
        [f for f in audio_streams if (f.get("ext") or "").lower() == "webm" or "opus" in (f.get("acodec") or "").lower()],
        key=audio_sort_key,
        reverse=True,
    )
    all_audio_sorted = sorted(audio_streams, key=audio_sort_key, reverse=True)

    best_m4a = m4a_streams[0] if m4a_streams else (all_audio_sorted[0] if all_audio_sorted else None)
    best_webm = webm_streams[0] if webm_streams else (all_audio_sorted[0] if all_audio_sorted else None)
    best_audio = all_audio_sorted[0] if all_audio_sorted else None

    hdr_labels: list[str] = []
    dedup_video: dict[tuple[str, int, int, str, str, bool], VideoFormatOption] = {}

    for fmt in raw_formats:
        vcodec = fmt.get("vcodec")
        acodec = fmt.get("acodec")
        ext = (fmt.get("ext") or "").lower()
        protocol = (fmt.get("protocol") or "").lower()
        format_id = str(fmt.get("format_id") or "")
        height = fmt.get("height")
        width = fmt.get("width")

        if not format_id or ext in ("mhtml", "3gp", "") or protocol == "mhtml":
            continue
        if vcodec in ("none", "images"):
            continue
        # Some platforms omit vcodec on muxed mp4; keep if height exists and not explicitly audio-only
        if not vcodec and (not isinstance(height, (int, float)) or int(height) <= 0):
            continue
        if not isinstance(height, (int, float)) or int(height) <= 0:
            # Fallback if height absent but format has url & video
            continue

        height_int = int(height)
        width_int = int(width) if isinstance(width, (int, float)) else None
        raw_fps = fmt.get("fps")
        fps_int = int(round(float(raw_fps))) if isinstance(raw_fps, (int, float)) and raw_fps > 0 else None

        dyn_raw = fmt.get("dynamic_range")
        dyn_range = str(dyn_raw).strip() if dyn_raw else "SDR"
        is_hdr = dyn_range.upper() not in ("", "SDR", "NONE")
        if is_hdr and dyn_range not in hdr_labels:
            hdr_labels.append(dyn_range)

        norm_vcodec = normalize_video_codec(str(vcodec) if vcodec else "avc1")
        has_muxed = bool(acodec and acodec != "none")
        # For non-YouTube muxed mp4 where acodec wasn't parsed by extractor, treat muxed if no separate audio streams exist
        if not acodec and not audio_streams and ext in ("mp4", "mov", "webm"):
            has_muxed = True

        paired_audio: dict[str, Any] | None = None
        if not has_muxed and audio_streams:
            paired_audio = best_m4a if ext == "mp4" else best_webm

        v_bytes, v_est = estimate_stream_bytes(fmt, duration_seconds)
        if has_muxed or paired_audio is None:
            total_bytes = v_bytes
            total_est = v_est
            audio_format_id = None
            audio_codec_label = normalize_audio_codec(str(acodec)) if (acodec and acodec != "none") else None
        else:
            a_bytes, a_est = estimate_stream_bytes(paired_audio, duration_seconds)
            if v_bytes is not None and a_bytes is not None:
                total_bytes = v_bytes + a_bytes
                total_est = v_est or a_est
            else:
                total_bytes = v_bytes
                total_est = True
            audio_format_id = str(paired_audio.get("format_id") or "")
            audio_codec_label = normalize_audio_codec(str(paired_audio.get("acodec") or ""))

        is_watermarked = False
        variant_note = str(fmt.get("format_note") or "").strip()
        if detect_tiktok_watermark:
            note_lower = variant_note.lower()
            fid_lower = format_id.lower()
            is_watermarked = "watermark" in note_lower and "no watermark" not in note_lower
            if is_watermarked:
                variant_note = "With Watermark"
            elif "direct" in note_lower or fid_lower.startswith("play_addr") or not is_watermarked:
                variant_note = "Watermark-Free"

        fps_bucket = 60 if (fps_int and fps_int >= 48) else 30
        dedup_key = (ext, height_int, fps_bucket, norm_vcodec, dyn_range, is_watermarked)

        option = VideoFormatOption(
            format_id=format_id,
            audio_format_id=audio_format_id,
            container=ext,
            height=height_int,
            width=width_int,
            fps=fps_int,
            resolution_label=format_resolution_label(height_int),
            video_codec=norm_vcodec,
            raw_vcodec=str(vcodec or ""),
            audio_codec=audio_codec_label,
            dynamic_range=dyn_range,
            is_hdr=is_hdr,
            estimated_bytes=total_bytes,
            is_size_estimated=total_est,
            has_muxed_audio=has_muxed,
            needs_ffmpeg_merge=not has_muxed and audio_format_id is not None,
            compatibility_rank=compatibility_rank(ext, norm_vcodec),
            tbr_kbps=float(fmt["tbr"]) if isinstance(fmt.get("tbr"), (int, float)) else None,
            is_watermarked=is_watermarked,
            variant_note=variant_note,
        )

        existing = dedup_video.get(dedup_key)
        if existing is None:
            dedup_video[dedup_key] = option
        else:
            existing_score = (1 if not existing.is_size_estimated else 0, existing.tbr_kbps or 0.0)
            candidate_score = (1 if not option.is_size_estimated else 0, option.tbr_kbps or 0.0)
            if candidate_score > existing_score:
                dedup_video[dedup_key] = option

    video_options = sorted(
        dedup_video.values(),
        key=lambda o: (
            1 if o.is_watermarked else 0,
            0 if o.container == "mp4" else 1,
            -o.height,
            -(o.fps or 0),
            o.compatibility_rank,
        ),
    )

    if offer_gif_conversion and video_options:
        best_src = video_options[0]
        video_options.append(
            VideoFormatOption(
                format_id=best_src.format_id,
                audio_format_id=None,
                container="gif",
                height=best_src.height,
                width=best_src.width,
                fps=min(best_src.fps or 15, 20),
                resolution_label=best_src.resolution_label,
                video_codec="GIF",
                raw_vcodec="gif",
                audio_codec=None,
                dynamic_range="SDR",
                is_hdr=False,
                estimated_bytes=None,
                is_size_estimated=True,
                has_muxed_audio=False,
                needs_ffmpeg_merge=False,
                compatibility_rank=9,
                variant_note="Animated GIF (FFmpeg)",
                convert_to_gif=True,
            )
        )

    seen_res: list[str] = []
    for o in sorted(video_options, key=lambda x: -x.height):
        if o.resolution_label not in seen_res:
            seen_res.append(o.resolution_label)

    seen_containers: list[str] = []
    for o in video_options:
        up = o.container.upper()
        if up not in seen_containers:
            seen_containers.append(up)

    seen_codecs: list[str] = []
    for o in sorted(video_options, key=lambda x: x.compatibility_rank):
        if o.video_codec not in seen_codecs and o.video_codec != "GIF":
            seen_codecs.append(o.video_codec)

    source_audio_summary: list[str] = []
    seen_audio_desc: set[str] = set()
    for af in all_audio_sorted:
        acodec_name = normalize_audio_codec(str(af.get("acodec") or ""))
        abr = int(round(float(af.get("abr") or af.get("tbr") or 0)))
        desc = f"{acodec_name} · {abr} kbps" if abr > 0 else acodec_name
        if desc not in seen_audio_desc:
            seen_audio_desc.add(desc)
            source_audio_summary.append(desc)

    # Audio-only extraction options (from dedicated audio stream, or from best muxed video stream if platform has muxed-only)
    audio_options: list[AudioFormatOption] = []
    seen_m4a_abr: set[int] = set()
    for m4a in m4a_streams:
        abr = int(round(float(m4a.get("abr") or m4a.get("tbr") or 128))) or 128
        if abr in seen_m4a_abr:
            continue
        seen_m4a_abr.add(abr)
        est, is_est = estimate_stream_bytes(m4a, duration_seconds)
        audio_options.append(
            AudioFormatOption(
                target_container="m4a",
                source_format_id=str(m4a["format_id"]),
                source_codec=normalize_audio_codec(str(m4a.get("acodec") or "mp4a")),
                source_ext="m4a",
                bitrate_kbps=abr,
                estimated_bytes=est,
                is_size_estimated=is_est,
                requires_transcode=False,
                display_label=f"{abr} kbps (Native AAC)",
            )
        )

    audio_extract_src = best_audio or (
        {"format_id": video_options[0].format_id, "acodec": video_options[0].audio_codec or "aac", "ext": video_options[0].container, "abr": 128}
        if video_options and video_options[0].has_muxed_audio
        else None
    )

    if audio_extract_src is not None:
        src_id = str(audio_extract_src["format_id"])
        src_codec = normalize_audio_codec(str(audio_extract_src.get("acodec") or ""))
        src_ext = str(audio_extract_src.get("ext") or "mp4")
        if not audio_options:
            est_m4a = int((192 * 1000 / 8) * duration_seconds) if duration_seconds else None
            audio_options.append(
                AudioFormatOption(
                    target_container="m4a",
                    source_format_id=src_id,
                    source_codec=src_codec,
                    source_ext=src_ext,
                    bitrate_kbps=192,
                    estimated_bytes=est_m4a,
                    is_size_estimated=True,
                    requires_transcode=True,
                    display_label="192 kbps (M4A · FFmpeg)",
                )
            )
        for kbps, tier in ((320, "High"), (192, "Standard"), (128, "Compact")):
            est_mp3 = int((kbps * 1000 / 8) * duration_seconds) if duration_seconds else None
            audio_options.append(
                AudioFormatOption(
                    target_container="mp3",
                    source_format_id=src_id,
                    source_codec=src_codec,
                    source_ext=src_ext,
                    bitrate_kbps=kbps,
                    estimated_bytes=est_mp3,
                    is_size_estimated=True,
                    requires_transcode=True,
                    display_label=f"{kbps} kbps ({tier} · FFmpeg)",
                )
            )

    return {
        "video_options": video_options,
        "audio_options": audio_options,
        "hdr_labels": hdr_labels,
        "available_resolutions": seen_res,
        "available_containers": seen_containers,
        "available_codecs": seen_codecs,
        "source_audio_streams": source_audio_summary,
    }


class BasePlatformAdapter(ABC):
    """Contract for each supported platform extraction adapter."""

    platform: PlatformId

    @abstractmethod
    def analyze(self, validated: ValidatedPlatformUrl) -> MediaAnalysis:
        """Fetch and normalize media metadata without downloading media files."""
