"""YouTube extraction adapter supporting single videos, Shorts, HDR, and playlists."""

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
from src.core.models import (
    MediaAnalysis,
    MediaType,
    PlatformId,
    PlaylistVideoItem,
)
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

    raw_date = str(info.get("upload_date") or "") or None
    return MediaAnalysis(
        platform=PlatformId.YOUTUBE,
        media_id=str(info.get("id") or ""),
        canonical_url=canonical_url,
        media_type=MediaType.VIDEO,
        title=str(info.get("title") or "Untitled Video"),
        creator=str(info.get("channel") or info.get("uploader") or "Unknown Channel"),
        creator_handle=str(info.get("uploader_id") or "") or None,
        duration_seconds=duration,
        upload_date_raw=raw_date,
        upload_date_display=format_upload_date(raw_date, info.get("timestamp")),
        description=str(info.get("description") or "").strip(),
        thumbnail_url=pick_thumbnail_url(info),
        thumbnails=extract_thumbnails_from_info(info),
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


def parse_youtube_playlist(info: dict[str, Any], canonical_url: str) -> MediaAnalysis:
    """Parse flat YouTube playlist metadata into selectable PlaylistVideoItem entries."""
    raw_entries = [e for e in (info.get("entries") or []) if isinstance(e, dict)]
    if not raw_entries:
        raise AnalysisError("This YouTube playlist has no accessible videos (it may be empty or private).")

    items: list[PlaylistVideoItem] = []
    for idx, entry in enumerate(raw_entries, start=1):
        vid = str(entry.get("id") or "")
        title = str(entry.get("title") or f"Video {idx}")
        url = str(entry.get("webpage_url") or entry.get("url") or "")
        if vid and not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={vid}"
        raw_dur = entry.get("duration")
        dur = int(raw_dur) if isinstance(raw_dur, (int, float)) and raw_dur >= 0 else None
        thumb = pick_thumbnail_url(entry)
        if not thumb and vid:
            thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"

        is_unavail = title in ("[Private video]", "[Deleted video]") or not url
        est = None
        if isinstance(entry.get("filesize_approx"), (int, float)) and entry["filesize_approx"] > 0:
            est = int(entry["filesize_approx"])

        items.append(
            PlaylistVideoItem(
                index=idx,
                video_id=vid or f"item_{idx}",
                title=title,
                url=url,
                creator=str(entry.get("channel") or entry.get("uploader") or ""),
                duration_seconds=dur,
                thumbnail_url=thumb,
                estimated_bytes=est,
                selected=not is_unavail,
                is_unavailable=is_unavail,
            )
        )

    creator = str(info.get("channel") or info.get("uploader") or "YouTube Creator")
    thumb_url = pick_thumbnail_url(info) or (items[0].thumbnail_url if items else None)

    return MediaAnalysis(
        platform=PlatformId.YOUTUBE,
        media_id=str(info.get("id") or ""),
        canonical_url=canonical_url,
        media_type=MediaType.PLAYLIST,
        title=str(info.get("title") or "YouTube Playlist"),
        creator=creator,
        description=str(info.get("description") or "").strip(),
        thumbnail_url=thumb_url,
        thumbnails=extract_thumbnails_from_info(info),
        playlist_items=items,
        extra_metadata={
            "Content Type": f"Playlist ({len(items)} videos)",
            "Creator": creator,
        },
    )


class YouTubeAdapter(BasePlatformAdapter):
    platform = PlatformId.YOUTUBE

    def analyze(self, validated: ValidatedPlatformUrl) -> MediaAnalysis:
        if validated.is_playlist:
            info = extract_yt_dlp_info(
                validated.canonical_url,
                self.platform,
                allow_playlist=True,
                extra_opts={"extract_flat": "in_playlist", "ignoreerrors": True},
            )
            return parse_youtube_playlist(info, validated.canonical_url)

        info = extract_yt_dlp_info(validated.canonical_url, self.platform)
        return parse_youtube_info(info, validated.canonical_url)
