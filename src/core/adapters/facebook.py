"""Facebook extraction adapter supporting Videos and Reels."""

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


def parse_facebook_info(info: dict[str, Any], canonical_url: str) -> MediaAnalysis:
    raw_duration = info.get("duration")
    duration = int(raw_duration) if isinstance(raw_duration, (int, float)) and raw_duration >= 0 else None
    parsed = parse_streams_from_info(info, duration_seconds=duration)

    if not parsed["video_options"] and not parsed["audio_options"]:
        raise AnalysisError("No downloadable Facebook video streams were found.")

    is_reel = "/reel" in canonical_url.lower() or "/share/r/" in canonical_url.lower()
    extra: dict[str, str] = {"Content Type": "Facebook Reel" if is_reel else "Facebook Video"}
    if info.get("view_count"):
        extra["Views"] = f"{int(info['view_count']):,}"

    return MediaAnalysis(
        platform=PlatformId.FACEBOOK,
        media_id=str(info.get("id") or ""),
        canonical_url=str(info.get("webpage_url") or canonical_url),
        media_type=MediaType.VIDEO,
        title=str(info.get("title") or info.get("description") or "Facebook Video")[:140],
        creator=str(info.get("uploader") or info.get("channel") or "Facebook Page"),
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
        video_options=parsed["video_options"],
        audio_options=parsed["audio_options"],
        extra_metadata=extra,
    )


class FacebookAdapter(BasePlatformAdapter):
    platform = PlatformId.FACEBOOK

    def analyze(self, validated: ValidatedPlatformUrl) -> MediaAnalysis:
        info = extract_yt_dlp_info(validated.canonical_url, self.platform)
        return parse_facebook_info(info, validated.canonical_url)
