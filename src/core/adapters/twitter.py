"""X (Twitter) extraction adapter supporting Videos and GIFs."""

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


def _looks_like_twitter_gif(info: dict[str, Any]) -> bool:
    for fmt in info.get("formats") or []:
        if not isinstance(fmt, dict):
            continue
        url = str(fmt.get("url") or "").lower()
        if "tweet_video" in url:
            return True
    return False


def parse_twitter_info(info: dict[str, Any], canonical_url: str) -> MediaAnalysis:
    raw_duration = info.get("duration")
    duration = int(raw_duration) if isinstance(raw_duration, (int, float)) and raw_duration >= 0 else None
    is_gif = _looks_like_twitter_gif(info)
    parsed = parse_streams_from_info(
        info,
        duration_seconds=duration,
        offer_gif_conversion=is_gif,
    )

    if not parsed["video_options"] and not parsed["audio_options"]:
        raise AnalysisError("No downloadable video or GIF streams were found in this X post.")

    creator = str(info.get("uploader") or info.get("channel") or "X User")
    handle = info.get("uploader_id")
    handle_str = f"@{str(handle).lstrip('@')}" if handle else None

    extra: dict[str, str] = {"Content Type": "Animated GIF" if is_gif else "Video"}
    if handle_str:
        extra["Author Handle"] = handle_str
    if info.get("like_count"):
        extra["Likes"] = f"{int(info['like_count']):,}"

    return MediaAnalysis(
        platform=PlatformId.TWITTER,
        media_id=str(info.get("id") or ""),
        canonical_url=str(info.get("webpage_url") or canonical_url),
        media_type=MediaType.GIF if is_gif else MediaType.VIDEO,
        title=str(info.get("title") or info.get("description") or "X Post")[:140],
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
        source_audio_streams=[] if is_gif else parsed["source_audio_streams"],
        video_options=parsed["video_options"],
        audio_options=[] if is_gif else parsed["audio_options"],
        extra_metadata=extra,
    )


class TwitterAdapter(BasePlatformAdapter):
    platform = PlatformId.TWITTER

    def analyze(self, validated: ValidatedPlatformUrl) -> MediaAnalysis:
        info = extract_yt_dlp_info(validated.canonical_url, self.platform)
        return parse_twitter_info(info, validated.canonical_url)
