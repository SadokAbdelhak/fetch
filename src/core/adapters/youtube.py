"""YouTube extraction adapter."""

from __future__ import annotations

from typing import Any

from src.core.adapters.base import (
    AnalysisError,
    BasePlatformAdapter,
    extract_yt_dlp_info,
    format_upload_date,
    parse_streams_from_info,
    pick_thumbnail_url,
)
from src.core.models import MediaAnalysis, MediaType, PlatformId
from src.core.platform_detector import ValidatedPlatformUrl


def parse_youtube_info(info: dict[str, Any], canonical_url: str) -> MediaAnalysis:
    raw_duration = info.get("duration")
    duration = int(raw_duration) if isinstance(raw_duration, (int, float)) and raw_duration >= 0 else None
    parsed = parse_streams_from_info(info, duration_seconds=duration)

    if not parsed["video_options"] and not parsed["audio_options"]:
        raise AnalysisError("No downloadable YouTube video or audio formats were found.")

    hdr_labels = parsed["hdr_labels"]
    extra: dict[str, str] = {}
    if info.get("view_count"):
        extra["Views"] = f"{int(info['view_count']):,}"
    if "/shorts/" in canonical_url:
        extra["Content Type"] = "YouTube Short"

    return MediaAnalysis(
        platform=PlatformId.YOUTUBE,
        media_id=str(info.get("id") or ""),
        canonical_url=canonical_url,
        media_type=MediaType.VIDEO,
        title=str(info.get("title") or "Untitled Video"),
        creator=str(info.get("channel") or info.get("uploader") or "Unknown Channel"),
        creator_handle=str(info.get("uploader_id") or "") or None,
        duration_seconds=duration,
        upload_date_display=format_upload_date(info.get("upload_date"), info.get("timestamp")),
        description=str(info.get("description") or "").strip(),
        thumbnail_url=pick_thumbnail_url(info),
        has_hdr=bool(hdr_labels),
        hdr_labels=hdr_labels,
        available_resolutions=parsed["available_resolutions"],
        available_containers=parsed["available_containers"],
        available_codecs=parsed["available_codecs"],
        source_audio_streams=parsed["source_audio_streams"],
        video_options=parsed["video_options"],
        audio_options=parsed["audio_options"],
        extra_metadata=extra,
        is_live=bool(info.get("is_live")),
    )


class YouTubeAdapter(BasePlatformAdapter):
    platform = PlatformId.YOUTUBE

    def analyze(self, validated: ValidatedPlatformUrl) -> MediaAnalysis:
        info = extract_yt_dlp_info(validated.canonical_url, self.platform)
        return parse_youtube_info(info, validated.canonical_url)
