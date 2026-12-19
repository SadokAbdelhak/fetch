"""TikTok extraction adapter with watermark-free stream prioritization."""

from __future__ import annotations

from typing import Any

from src.core.adapters.base import (
    AnalysisError,
    BasePlatformAdapter,
    extract_thumbnails_from_info,
    extract_yt_dlp_info,
    format_upload_date,
    parse_streams_from_info,
    pick_thumbnail_url,
)
from src.core.models import MediaAnalysis, MediaType, PlatformId
from src.core.platform_detector import ValidatedPlatformUrl


def parse_tiktok_info(info: dict[str, Any], canonical_url: str) -> MediaAnalysis:
    raw_duration = info.get("duration")
    duration = int(raw_duration) if isinstance(raw_duration, (int, float)) and raw_duration >= 0 else None
    parsed = parse_streams_from_info(
        info,
        duration_seconds=duration,
        detect_tiktok_watermark=True,
    )

    video_opts = parsed["video_options"]
    audio_opts = parsed["audio_options"]
    if not video_opts and not audio_opts:
        raise AnalysisError("No downloadable TikTok streams were found for this link.")

    has_clean = any(not v.is_watermarked for v in video_opts)
    creator = str(info.get("creator") or info.get("uploader") or "TikTok Creator")
    handle = info.get("uploader_id") or info.get("uploader")
    handle_str = f"@{str(handle).lstrip('@')}" if handle else None

    extra: dict[str, str] = {}
    if handle_str:
        extra["Creator Handle"] = handle_str
    if info.get("track"):
        track_desc = str(info["track"])
        if info.get("artist"):
            track_desc = f"{track_desc} — {info['artist']}"
        extra["Sound"] = track_desc
    if info.get("view_count"):
        extra["Views"] = f"{int(info['view_count']):,}"
    if video_opts:
        extra["Watermark"] = (
            "Clean (no watermark) source available"
            if has_clean
            else "Only watermarked source available"
        )

    return MediaAnalysis(
        platform=PlatformId.TIKTOK,
        media_id=str(info.get("id") or ""),
        canonical_url=str(info.get("webpage_url") or canonical_url),
        media_type=MediaType.VIDEO,
        title=str(info.get("title") or info.get("description") or "TikTok Video")[:140],
        creator=creator,
        creator_handle=handle_str,
        duration_seconds=duration,
        upload_date_raw=str(info.get("upload_date") or "") or None,
        upload_date_display=format_upload_date(info.get("upload_date"), info.get("timestamp")),
        description=str(info.get("description") or "").strip(),
        thumbnail_url=pick_thumbnail_url(info),
        thumbnails=extract_thumbnails_from_info(info),
        available_resolutions=parsed["available_resolutions"],
        available_containers=parsed["available_containers"],
        available_codecs=parsed["available_codecs"],
        source_audio_streams=parsed["source_audio_streams"],
        video_options=video_opts,
        audio_options=audio_opts,
        extra_metadata=extra,
        has_watermark_free_option=has_clean,
    )


class TikTokAdapter(BasePlatformAdapter):
    platform = PlatformId.TIKTOK

    def analyze(self, validated: ValidatedPlatformUrl) -> MediaAnalysis:
        info = extract_yt_dlp_info(validated.canonical_url, self.platform)
        return parse_tiktok_info(info, validated.canonical_url)
