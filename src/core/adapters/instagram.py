"""Instagram extraction adapter supporting Reels, Videos, Images, and Carousels."""

from __future__ import annotations

from typing import Any

from src.core.adapters.base import (
    IMAGE_EXTS,
    AnalysisError,
    BasePlatformAdapter,
    extract_thumbnails_from_info,
    extract_yt_dlp_info,
    format_upload_date,
    parse_streams_from_info,
    pick_thumbnail_url,
)
from src.core.models import (
    CarouselItem,
    ImageOption,
    MediaAnalysis,
    MediaType,
    PlatformId,
)
from src.core.platform_detector import ValidatedPlatformUrl


def _build_image_option(entry: dict[str, Any]) -> ImageOption | None:
    url = entry.get("url")
    ext = (entry.get("ext") or "").lower()
    if url and ext in IMAGE_EXTS:
        return ImageOption(
            url=str(url),
            ext=ext,
            width=int(entry["width"]) if isinstance(entry.get("width"), (int, float)) else None,
            height=int(entry["height"]) if isinstance(entry.get("height"), (int, float)) else None,
            estimated_bytes=int(entry["filesize"]) if isinstance(entry.get("filesize"), (int, float)) else None,
            label=f"Original {ext.upper()}",
        )

    for fmt in entry.get("formats") or []:
        if not isinstance(fmt, dict):
            continue
        f_ext = (fmt.get("ext") or "").lower()
        f_url = fmt.get("url")
        if f_url and (f_ext in IMAGE_EXTS or fmt.get("vcodec") == "images"):
            return ImageOption(
                url=str(f_url),
                ext=f_ext if f_ext in IMAGE_EXTS else "jpg",
                width=int(fmt["width"]) if isinstance(fmt.get("width"), (int, float)) else None,
                height=int(fmt["height"]) if isinstance(fmt.get("height"), (int, float)) else None,
                estimated_bytes=int(fmt["filesize"]) if isinstance(fmt.get("filesize"), (int, float)) else None,
                label=f"Original {(f_ext or 'jpg').upper()}",
            )

    thumb = pick_thumbnail_url(entry)
    if thumb and not (entry.get("formats")):
        return ImageOption(url=thumb, ext="jpg", label="Image Preview")
    return None


def parse_instagram_info(info: dict[str, Any], canonical_url: str) -> MediaAnalysis:
    entries = [e for e in (info.get("entries") or []) if isinstance(e, dict)]
    creator = str(info.get("uploader") or info.get("channel") or "Instagram Creator")
    handle = info.get("uploader_id")
    handle_str = f"@{str(handle).lstrip('@')}" if handle else None
    upload_date = format_upload_date(info.get("upload_date"), info.get("timestamp"))
    description = str(info.get("description") or "").strip()
    title = str(info.get("title") or description or "Instagram Post")[:140]

    # Multi-item Carousel
    if entries:
        carousel_items: list[CarouselItem] = []
        for idx, entry in enumerate(entries, start=1):
            raw_dur = entry.get("duration")
            dur = int(raw_dur) if isinstance(raw_dur, (int, float)) and raw_dur > 0 else None
            parsed = parse_streams_from_info(entry, duration_seconds=dur)
            if parsed["video_options"]:
                carousel_items.append(
                    CarouselItem(
                        index=idx,
                        item_id=str(entry.get("id") or f"item_{idx}"),
                        media_type=MediaType.VIDEO,
                        title=str(entry.get("title") or f"{title} ({idx})"),
                        source_url=str(entry.get("webpage_url") or entry.get("url") or canonical_url),
                        thumbnail_url=pick_thumbnail_url(entry),
                        duration_seconds=dur,
                        video_options=parsed["video_options"],
                    )
                )
            else:
                img_opt = _build_image_option(entry)
                if img_opt:
                    carousel_items.append(
                        CarouselItem(
                            index=idx,
                            item_id=str(entry.get("id") or f"item_{idx}"),
                            media_type=MediaType.IMAGE,
                            title=str(entry.get("title") or f"{title} ({idx})"),
                            source_url=img_opt.url,
                            thumbnail_url=img_opt.url,
                            image_options=[img_opt],
                        )
                    )

        if not carousel_items:
            raise AnalysisError("No downloadable items were found in this Instagram carousel.")

        return MediaAnalysis(
            platform=PlatformId.INSTAGRAM,
            media_id=str(info.get("id") or ""),
            canonical_url=canonical_url,
            media_type=MediaType.CAROUSEL,
            title=title,
            creator=creator,
            creator_handle=handle_str,
            duration_seconds=None,
            upload_date_display=upload_date,
            description=description,
            thumbnail_url=carousel_items[0].thumbnail_url or pick_thumbnail_url(info),
            carousel_items=carousel_items,
            extra_metadata={
                "Content Type": f"Carousel ({len(carousel_items)} items)",
                **({"Account": handle_str} if handle_str else {}),
            },
        )

    # Single Video / Reel or Single Image
    raw_duration = info.get("duration")
    duration = int(raw_duration) if isinstance(raw_duration, (int, float)) and raw_duration >= 0 else None
    parsed = parse_streams_from_info(info, duration_seconds=duration)
    if parsed["video_options"]:
        content_kind = "Reel" if "/reel" in canonical_url.lower() else "Video"
        extra = {"Content Type": content_kind}
        if handle_str:
            extra["Account"] = handle_str
        return MediaAnalysis(
            platform=PlatformId.INSTAGRAM,
            media_id=str(info.get("id") or ""),
            canonical_url=canonical_url,
            media_type=MediaType.VIDEO,
            title=title,
            creator=creator,
            creator_handle=handle_str,
            duration_seconds=duration,
            upload_date_display=upload_date,
            description=description,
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

    img_opt = _build_image_option(info)
    if img_opt:
        extra = {"Content Type": "Image"}
        if handle_str:
            extra["Account"] = handle_str
        return MediaAnalysis(
            platform=PlatformId.INSTAGRAM,
            media_id=str(info.get("id") or ""),
            canonical_url=canonical_url,
            media_type=MediaType.IMAGE,
            title=title,
            creator=creator,
            creator_handle=handle_str,
            upload_date_display=upload_date,
            description=description,
            thumbnail_url=img_opt.url,
            image_options=[img_opt],
            extra_metadata=extra,
        )

    raise AnalysisError("No downloadable Instagram media formats were found.")


class InstagramAdapter(BasePlatformAdapter):
    platform = PlatformId.INSTAGRAM

    def analyze(self, validated: ValidatedPlatformUrl) -> MediaAnalysis:
        info = extract_yt_dlp_info(validated.canonical_url, self.platform, allow_playlist=True)
        return parse_instagram_info(info, validated.canonical_url)
