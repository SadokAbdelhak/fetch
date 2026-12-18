"""Fast YouTube metadata and format analyzer backed by yt-dlp."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import yt_dlp

from src.config import SOCKET_TIMEOUT_SECONDS
from src.core.cache import MetadataCache
from src.core.models import AudioFormatOption, VideoFormatOption, VideoMetadata
from src.core.url_validator import UrlValidationError, validate_youtube_url

logger = logging.getLogger(__name__)


class AnalysisError(RuntimeError):
    """User-facing error raised when video analysis fails."""


def _normalize_video_codec(raw_vcodec: str | None) -> str:
    if not raw_vcodec or raw_vcodec == "none":
        return "Unknown"
    lower = raw_vcodec.lower()
    if lower.startswith("avc1") or "h264" in lower:
        return "H.264"
    if lower.startswith("vp09") or lower.startswith("vp9"):
        return "VP9"
    if lower.startswith("av01") or lower == "av1":
        return "AV1"
    if lower.startswith("hev1") or lower.startswith("hvc1") or "h265" in lower or "hevc" in lower:
        return "H.265"
    if lower.startswith("mp4v"):
        return "MPEG-4"
    return raw_vcodec.split(".")[0].upper()


def _normalize_audio_codec(raw_acodec: str | None) -> str:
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


def _format_resolution_label(height: int) -> str:
    if height >= 4320:
        return "8K (4320p)"
    if height >= 2160:
        return "4K (2160p)"
    if height >= 1440:
        return "1440p"
    return f"{height}p"


def _format_upload_date(raw_date: str | None) -> str:
    if not raw_date:
        return "Unknown date"
    try:
        parsed = datetime.strptime(raw_date, "%Y%m%d")
        return parsed.strftime("%b %d, %Y")
    except ValueError:
        return raw_date


def _pick_thumbnail_url(info: dict[str, Any]) -> str | None:
    thumbnails = info.get("thumbnails") or []
    best_url: str | None = None
    best_score = -1
    for thumb in thumbnails:
        url = thumb.get("url")
        if not url:
            continue
        width = int(thumb.get("width") or 0)
        height = int(thumb.get("height") or 0)
        pref = int(thumb.get("preference") or 0)
        score = width * height + pref * 1000
        if ".webp" not in url.lower():
            # Slight preference for JPEG/PNG for broad compatibility, though Pillow handles WebP too.
            score += 500
        if score > best_score:
            best_score = score
            best_url = url
    return best_url or info.get("thumbnail")


def _estimate_stream_bytes(fmt: dict[str, Any], duration_seconds: int | None) -> tuple[int | None, bool]:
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


def _compatibility_rank(container: str, video_codec: str) -> int:
    c = container.lower()
    if c == "mp4":
        if video_codec == "H.264":
            return 0
        if video_codec == "VP9":
            return 1
        if video_codec == "AV1":
            return 2
        if video_codec == "H.265":
            return 3
        return 4
    if c == "webm":
        if video_codec == "VP9":
            return 5
        if video_codec == "AV1":
            return 6
        return 7
    return 8


def _map_yt_dlp_error(exc: Exception) -> str:
    msg = str(exc).strip()
    lower = msg.lower()
    if "private video" in lower:
        return "This video is private and cannot be accessed."
    if "video unavailable" in lower or "this video has been removed" in lower:
        return "This video is unavailable or has been removed."
    if "sign in to confirm your age" in lower or "age-restricted" in lower:
        return "This video is age-restricted and requires YouTube authentication."
    if "sign in to confirm you're not a bot" in lower:
        return "YouTube requested bot verification for this request. Try again later."
    if "copyright" in lower or "blocked it" in lower:
        return "This video is restricted due to copyright or regional availability."
    if "members-only" in lower or "join this channel" in lower:
        return "This video is restricted to channel members."
    if "timed out" in lower or "failed to resolve" in lower or "urlopen error" in lower or "connection" in lower:
        return "Network error while contacting YouTube. Please check your internet connection."
    if "unsupported url" in lower:
        return "This URL is not supported."
    if msg.startswith("ERROR:"):
        msg = msg[len("ERROR:"):].strip()
    return msg or "Unable to analyze this video."


def parse_info_dict(info: dict[str, Any], canonical_url: str) -> VideoMetadata:
    """Convert raw yt-dlp info dictionary into structured VideoMetadata."""
    video_id = str(info.get("id") or "")
    title = str(info.get("title") or "Untitled Video")
    channel = str(info.get("channel") or info.get("uploader") or "Unknown Channel")
    raw_duration = info.get("duration")
    duration_seconds = int(raw_duration) if isinstance(raw_duration, (int, float)) and raw_duration >= 0 else None
    upload_date_display = _format_upload_date(info.get("upload_date"))
    description = str(info.get("description") or "").strip()
    thumbnail_url = _pick_thumbnail_url(info)
    is_live = bool(info.get("is_live"))

    raw_formats: list[dict[str, Any]] = [
        f for f in (info.get("formats") or []) if isinstance(f, dict)
    ]

    # Collect valid audio-only streams first so we can pair them with adaptive video streams.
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
        has_exact = 1 if fmt.get("filesize") else 0
        return (has_exact, abr)

    m4a_audio_streams = sorted(
        [f for f in audio_streams if (f.get("ext") or "").lower() == "m4a" or "mp4a" in (f.get("acodec") or "").lower()],
        key=audio_sort_key,
        reverse=True,
    )
    webm_audio_streams = sorted(
        [f for f in audio_streams if (f.get("ext") or "").lower() == "webm" or "opus" in (f.get("acodec") or "").lower()],
        key=audio_sort_key,
        reverse=True,
    )
    all_audio_sorted = sorted(audio_streams, key=audio_sort_key, reverse=True)

    best_m4a_audio = m4a_audio_streams[0] if m4a_audio_streams else (all_audio_sorted[0] if all_audio_sorted else None)
    best_webm_audio = webm_audio_streams[0] if webm_audio_streams else (all_audio_sorted[0] if all_audio_sorted else None)
    best_overall_audio = all_audio_sorted[0] if all_audio_sorted else None

    hdr_labels_seen: list[str] = []
    dedup_video: dict[tuple[str, int, int, str, str], VideoFormatOption] = {}

    for fmt in raw_formats:
        vcodec = fmt.get("vcodec")
        acodec = fmt.get("acodec")
        ext = (fmt.get("ext") or "").lower()
        protocol = (fmt.get("protocol") or "").lower()
        height = fmt.get("height")
        format_id = str(fmt.get("format_id") or "")

        if not format_id or not vcodec or vcodec in ("none", "images"):
            continue
        if ext in ("mhtml", "3gp", "") or protocol == "mhtml":
            continue
        if not isinstance(height, (int, float)) or int(height) <= 0:
            continue

        height_int = int(height)
        width_val = int(fmt["width"]) if isinstance(fmt.get("width"), (int, float)) else None
        raw_fps = fmt.get("fps")
        fps_int = int(round(float(raw_fps))) if isinstance(raw_fps, (int, float)) and raw_fps > 0 else None

        dyn_range_raw = fmt.get("dynamic_range")
        dyn_range = str(dyn_range_raw).strip() if dyn_range_raw else "SDR"
        is_hdr = dyn_range.upper() not in ("", "SDR", "NONE")
        if is_hdr and dyn_range not in hdr_labels_seen:
            hdr_labels_seen.append(dyn_range)

        norm_vcodec = _normalize_video_codec(str(vcodec))
        has_muxed = bool(acodec and acodec != "none")
        paired_audio: dict[str, Any] | None = None
        if not has_muxed:
            paired_audio = best_m4a_audio if ext == "mp4" else best_webm_audio

        video_bytes, video_est = _estimate_stream_bytes(fmt, duration_seconds)
        if has_muxed:
            total_bytes = video_bytes
            total_est = video_est
            audio_format_id = None
            audio_codec_label = _normalize_audio_codec(str(acodec))
        elif paired_audio is not None:
            audio_bytes, audio_est = _estimate_stream_bytes(paired_audio, duration_seconds)
            if video_bytes is not None and audio_bytes is not None:
                total_bytes = video_bytes + audio_bytes
                total_est = video_est or audio_est
            elif video_bytes is not None:
                total_bytes = video_bytes
                total_est = True
            else:
                total_bytes = None
                total_est = True
            audio_format_id = str(paired_audio.get("format_id") or "")
            audio_codec_label = _normalize_audio_codec(str(paired_audio.get("acodec") or ""))
        else:
            total_bytes = video_bytes
            total_est = video_est
            audio_format_id = None
            audio_codec_label = None

        fps_bucket = 60 if (fps_int and fps_int >= 48) else 30
        dedup_key = (ext, height_int, fps_bucket, norm_vcodec, dyn_range)

        option = VideoFormatOption(
            format_id=format_id,
            audio_format_id=audio_format_id,
            container=ext,
            height=height_int,
            width=width_val,
            fps=fps_int,
            resolution_label=_format_resolution_label(height_int),
            video_codec=norm_vcodec,
            raw_vcodec=str(vcodec),
            audio_codec=audio_codec_label,
            dynamic_range=dyn_range,
            is_hdr=is_hdr,
            estimated_bytes=total_bytes,
            is_size_estimated=total_est,
            has_muxed_audio=has_muxed,
            needs_ffmpeg_merge=not has_muxed and audio_format_id is not None,
            compatibility_rank=_compatibility_rank(ext, norm_vcodec),
            tbr_kbps=float(fmt["tbr"]) if isinstance(fmt.get("tbr"), (int, float)) else None,
        )

        existing = dedup_video.get(dedup_key)
        if existing is None:
            dedup_video[dedup_key] = option
        else:
            # Prefer muxed over non-muxed only at same resolution? No, adaptive DASH at >=720p is higher quality,
            # so prefer exact size or higher bitrate.
            existing_score = (1 if not existing.is_size_estimated else 0, existing.tbr_kbps or 0.0)
            candidate_score = (1 if not option.is_size_estimated else 0, option.tbr_kbps or 0.0)
            if candidate_score > existing_score:
                dedup_video[dedup_key] = option

    video_options = sorted(
        dedup_video.values(),
        key=lambda opt: (
            0 if opt.container == "mp4" else 1,
            -opt.height,
            -(opt.fps or 0),
            opt.compatibility_rank,
        ),
    )

    # Distinct summary lists for metadata display
    seen_res: list[str] = []
    for opt in sorted(video_options, key=lambda o: -o.height):
        if opt.resolution_label not in seen_res:
            seen_res.append(opt.resolution_label)

    seen_containers: list[str] = []
    for opt in sorted(video_options, key=lambda o: (0 if o.container == "mp4" else 1, o.container)):
        upper = opt.container.upper()
        if upper not in seen_containers:
            seen_containers.append(upper)

    seen_codecs: list[str] = []
    for opt in sorted(video_options, key=lambda o: o.compatibility_rank):
        if opt.video_codec not in seen_codecs:
            seen_codecs.append(opt.video_codec)

    source_audio_summary: list[str] = []
    seen_audio_desc: set[str] = set()
    for af in all_audio_sorted:
        acodec_name = _normalize_audio_codec(str(af.get("acodec") or ""))
        abr = int(round(float(af.get("abr") or af.get("tbr") or 0)))
        desc = f"{acodec_name} · {abr} kbps" if abr > 0 else acodec_name
        if desc not in seen_audio_desc:
            seen_audio_desc.add(desc)
            source_audio_summary.append(desc)

    # Build audio-only download options (M4A and MP3)
    audio_options: list[AudioFormatOption] = []
    seen_m4a_bitrates: set[int] = set()
    for m4a_fmt in m4a_audio_streams:
        abr = int(round(float(m4a_fmt.get("abr") or m4a_fmt.get("tbr") or 128)))
        if abr <= 0:
            abr = 128
        if abr in seen_m4a_bitrates:
            continue
        seen_m4a_bitrates.add(abr)
        est_bytes, is_est = _estimate_stream_bytes(m4a_fmt, duration_seconds)
        audio_options.append(
            AudioFormatOption(
                target_container="m4a",
                source_format_id=str(m4a_fmt["format_id"]),
                source_codec=_normalize_audio_codec(str(m4a_fmt.get("acodec") or "mp4a")),
                source_ext="m4a",
                bitrate_kbps=abr,
                estimated_bytes=est_bytes,
                is_size_estimated=is_est,
                requires_transcode=False,
                display_label=f"{abr} kbps (Native AAC)",
            )
        )

    if not audio_options and best_overall_audio is not None:
        abr = int(round(float(best_overall_audio.get("abr") or best_overall_audio.get("tbr") or 160)))
        est_bytes = int((192 * 1000 / 8) * duration_seconds) if duration_seconds else None
        audio_options.append(
            AudioFormatOption(
                target_container="m4a",
                source_format_id=str(best_overall_audio["format_id"]),
                source_codec=_normalize_audio_codec(str(best_overall_audio.get("acodec") or "")),
                source_ext=str(best_overall_audio.get("ext") or "webm"),
                bitrate_kbps=192,
                estimated_bytes=est_bytes,
                is_size_estimated=True,
                requires_transcode=True,
                display_label=f"192 kbps (Converted from {_normalize_audio_codec(str(best_overall_audio.get('acodec')))}, ~{abr}k src)",
            )
        )

    if best_overall_audio is not None:
        src_id = str(best_overall_audio["format_id"])
        src_codec = _normalize_audio_codec(str(best_overall_audio.get("acodec") or ""))
        src_ext = str(best_overall_audio.get("ext") or "webm")
        for target_kbps, tier_label in ((320, "High"), (192, "Standard"), (128, "Compact")):
            est_bytes = int((target_kbps * 1000 / 8) * duration_seconds) if duration_seconds else None
            audio_options.append(
                AudioFormatOption(
                    target_container="mp3",
                    source_format_id=src_id,
                    source_codec=src_codec,
                    source_ext=src_ext,
                    bitrate_kbps=target_kbps,
                    estimated_bytes=est_bytes,
                    is_size_estimated=True,
                    requires_transcode=True,
                    display_label=f"{target_kbps} kbps ({tier_label} · FFmpeg)",
                )
            )

    return VideoMetadata(
        video_id=video_id,
        canonical_url=canonical_url,
        title=title,
        channel=channel,
        duration_seconds=duration_seconds,
        upload_date_display=upload_date_display,
        description=description,
        thumbnail_url=thumbnail_url,
        has_hdr=bool(hdr_labels_seen),
        hdr_labels=hdr_labels_seen,
        available_resolutions=seen_res,
        available_containers=seen_containers,
        available_codecs=seen_codecs,
        source_audio_streams=source_audio_summary,
        video_options=video_options,
        audio_options=audio_options,
        is_live=is_live,
    )


class VideoAnalyzer:
    """Extracts and caches YouTube video metadata without downloading media."""

    def __init__(self, cache: MetadataCache | None = None) -> None:
        self._cache = cache or MetadataCache()

    def analyze(self, raw_url: str, *, force_refresh: bool = False) -> VideoMetadata:
        validated = validate_youtube_url(raw_url)

        if not force_refresh:
            cached = self._cache.get(validated.video_id)
            if cached is not None:
                logger.info("Metadata cache hit for %s", validated.video_id)
                return cached

        logger.info("Analyzing video %s (%s)", validated.video_id, validated.canonical_url)
        ydl_opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": True,
            "extract_flat": False,
            "socket_timeout": SOCKET_TIMEOUT_SECONDS,
            "ignoreerrors": False,
        }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(validated.canonical_url, download=False)
        except UrlValidationError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("Analysis failed for %s", validated.canonical_url)
            raise AnalysisError(_map_yt_dlp_error(exc)) from exc

        if not isinstance(info, dict):
            raise AnalysisError("No metadata was returned for this video.")

        metadata = parse_info_dict(info, validated.canonical_url)
        if not metadata.video_options and not metadata.audio_options:
            raise AnalysisError("No downloadable video or audio formats were found for this URL.")

        self._cache.set(validated.video_id, metadata)
        logger.info(
            "Analysis complete for %s: %d video options, %d audio options, HDR=%s",
            metadata.video_id,
            len(metadata.video_options),
            len(metadata.audio_options),
            metadata.has_hdr,
        )
        return metadata
