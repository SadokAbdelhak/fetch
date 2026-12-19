"""Reddit extraction adapter supporting Videos (DASH merge), Images, GIFs, and Galleries."""

from __future__ import annotations

import html
import json
import logging
import ssl
import urllib.request
from typing import Any
from urllib.parse import urlparse

from src.config import SOCKET_TIMEOUT_SECONDS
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

logger = logging.getLogger(__name__)


def _ext_from_url(url: str, default: str = "jpg") -> str:
    path = urlparse(url).path.lower()
    for ext in ("gif", "png", "webp", "jpeg", "jpg"):
        if path.endswith(f".{ext}"):
            return "jpg" if ext == "jpeg" else ext
    return default


def _parse_reddit_post_json(canonical_url: str) -> MediaAnalysis | None:
    """Inspect public Reddit post JSON for image/GIF/gallery posts when yt-dlp finds no video."""
    parsed_url = urlparse(canonical_url)
    if "reddit.com" not in (parsed_url.hostname or "").lower() or "/comments/" not in parsed_url.path:
        return None

    json_url = f"https://www.reddit.com{parsed_url.path.rstrip('/')}.json"
    ctx = ssl.create_default_context()
    req = urllib.request.Request(
        json_url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Whisperer/2.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=SOCKET_TIMEOUT_SECONDS, context=ctx) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.debug("Reddit JSON lookup failed for %s: %s", json_url, exc)
        return None

    try:
        post = payload[0]["data"]["children"][0]["data"]
    except (IndexError, KeyError, TypeError):
        return None

    title = html.unescape(str(post.get("title") or "Reddit Post"))
    subreddit = str(post.get("subreddit_name_prefixed") or f"r/{post.get('subreddit', 'reddit')}")
    author = f"u/{post.get('author', 'unknown')}"
    created_utc = post.get("created_utc")
    upload_date = format_upload_date(None, created_utc)
    selftext = html.unescape(str(post.get("selftext") or "")).strip()

    extra: dict[str, str] = {
        "Subreddit": subreddit,
        "Author": author,
    }
    if post.get("score") is not None:
        extra["Score"] = f"{int(post['score']):,}"

    # Gallery post
    if post.get("is_gallery") and isinstance(post.get("media_metadata"), dict):
        media_meta = post["media_metadata"]
        items_order = (post.get("gallery_data") or {}).get("items") or []
        ordered_ids = [it.get("media_id") for it in items_order if it.get("media_id")] or list(media_meta.keys())

        carousel_items: list[CarouselItem] = []
        for idx, mid in enumerate(ordered_ids, start=1):
            meta_obj = media_meta.get(mid) or {}
            src = meta_obj.get("s") or {}
            raw_u = src.get("u") or src.get("gif")
            if not raw_u:
                continue
            clean_u = html.unescape(str(raw_u))
            ext = "gif" if src.get("gif") else _ext_from_url(clean_u, "jpg")
            mtype = MediaType.GIF if ext == "gif" else MediaType.IMAGE
            img_opt = ImageOption(
                url=clean_u,
                ext=ext,
                width=int(src["x"]) if isinstance(src.get("x"), (int, float)) else None,
                height=int(src["y"]) if isinstance(src.get("y"), (int, float)) else None,
                label=f"Gallery {ext.upper()}",
            )
            carousel_items.append(
                CarouselItem(
                    index=idx,
                    item_id=str(mid),
                    media_type=mtype,
                    title=f"{title} ({idx})",
                    source_url=clean_u,
                    thumbnail_url=clean_u,
                    image_options=[img_opt],
                )
            )

        if carousel_items:
            extra["Content Type"] = f"Gallery ({len(carousel_items)} items)"
            return MediaAnalysis(
                platform=PlatformId.REDDIT,
                media_id=str(post.get("id") or ""),
                canonical_url=canonical_url,
                media_type=MediaType.CAROUSEL,
                title=title,
                creator=subreddit,
                creator_handle=author,
                upload_date_display=upload_date,
                description=selftext,
                thumbnail_url=carousel_items[0].thumbnail_url,
                carousel_items=carousel_items,
                extra_metadata=extra,
            )

    # Single Image or GIF post
    dest_url = html.unescape(str(post.get("url_overridden_by_dest") or post.get("url") or ""))
    if dest_url:
        ext = _ext_from_url(dest_url, "")
        if ext in IMAGE_EXTS or ext == "gif":
            is_gif = ext == "gif"
            extra["Content Type"] = "Animated GIF" if is_gif else "Image"
            dims = None
            preview_imgs = (post.get("preview") or {}).get("images") or []
            if preview_imgs and isinstance(preview_imgs[0], dict):
                dims = preview_imgs[0].get("source")
            img_opt = ImageOption(
                url=dest_url,
                ext=ext,
                width=int(dims["width"]) if isinstance(dims, dict) and isinstance(dims.get("width"), int) else None,
                height=int(dims["height"]) if isinstance(dims, dict) and isinstance(dims.get("height"), int) else None,
                label=f"Original {ext.upper()}",
            )
            return MediaAnalysis(
                platform=PlatformId.REDDIT,
                media_id=str(post.get("id") or ""),
                canonical_url=canonical_url,
                media_type=MediaType.GIF if is_gif else MediaType.IMAGE,
                title=title,
                creator=subreddit,
                creator_handle=author,
                upload_date_display=upload_date,
                description=selftext,
                thumbnail_url=dest_url,
                image_options=[img_opt],
                extra_metadata=extra,
            )

    return None


def parse_reddit_info(info: dict[str, Any], canonical_url: str) -> MediaAnalysis:
    raw_duration = info.get("duration")
    duration = int(raw_duration) if isinstance(raw_duration, (int, float)) and raw_duration >= 0 else None

    is_silent_gif = bool(info.get("is_gif")) or (
        not any(
            (f.get("acodec") and f.get("acodec") != "none")
            for f in (info.get("formats") or [])
            if isinstance(f, dict)
        )
        and bool(info.get("formats"))
    )

    parsed = parse_streams_from_info(
        info,
        duration_seconds=duration,
        offer_gif_conversion=is_silent_gif,
    )

    if not parsed["video_options"] and not parsed["audio_options"]:
        raise AnalysisError("No downloadable video streams were found in this Reddit post.")

    subreddit = str(info.get("subreddit") or "").strip()
    subreddit_label = f"r/{subreddit}" if subreddit and not subreddit.startswith("r/") else (subreddit or "Reddit")
    uploader = str(info.get("uploader") or "").strip()
    author_label = f"u/{uploader.removeprefix('u/')}" if uploader else None

    extra: dict[str, str] = {
        "Subreddit": subreddit_label,
        "Content Type": "GIF / Silent Loop" if is_silent_gif else "Reddit Video",
    }
    if author_label:
        extra["Author"] = author_label
    if any(v.needs_ffmpeg_merge for v in parsed["video_options"]):
        extra["Audio Merge"] = "Separate audio + video merged with FFmpeg"

    return MediaAnalysis(
        platform=PlatformId.REDDIT,
        media_id=str(info.get("id") or ""),
        canonical_url=str(info.get("webpage_url") or canonical_url),
        media_type=MediaType.GIF if is_silent_gif else MediaType.VIDEO,
        title=str(info.get("title") or "Reddit Post")[:160],
        creator=subreddit_label,
        creator_handle=author_label,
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


class RedditAdapter(BasePlatformAdapter):
    platform = PlatformId.REDDIT

    def analyze(self, validated: ValidatedPlatformUrl) -> MediaAnalysis:
        parsed_url = urlparse(validated.canonical_url)
        host = (parsed_url.hostname or "").lower()

        # Direct i.redd.it image/GIF URL
        if host == "i.redd.it":
            ext = _ext_from_url(validated.canonical_url, "jpg")
            is_gif = ext == "gif"
            img_opt = ImageOption(
                url=validated.canonical_url,
                ext=ext,
                label=f"Original {ext.upper()}",
            )
            return MediaAnalysis(
                platform=PlatformId.REDDIT,
                media_id=parsed_url.path.strip("/"),
                canonical_url=validated.canonical_url,
                media_type=MediaType.GIF if is_gif else MediaType.IMAGE,
                title=f"Reddit {'GIF' if is_gif else 'Image'} ({parsed_url.path.strip('/')})",
                creator="Reddit",
                thumbnail_url=validated.canonical_url,
                image_options=[img_opt],
                extra_metadata={"Content Type": "Animated GIF" if is_gif else "Image"},
            )

        try:
            info = extract_yt_dlp_info(validated.canonical_url, self.platform, allow_playlist=True)
            # Check if yt-dlp returned a playlist/gallery of entries
            entries = [e for e in (info.get("entries") or []) if isinstance(e, dict)]
            if entries:
                carousel_items: list[CarouselItem] = []
                for idx, entry in enumerate(entries, start=1):
                    p = parse_streams_from_info(entry, duration_seconds=entry.get("duration"))
                    if p["video_options"]:
                        carousel_items.append(
                            CarouselItem(
                                index=idx,
                                item_id=str(entry.get("id") or f"item_{idx}"),
                                media_type=MediaType.VIDEO,
                                title=str(entry.get("title") or f"Reddit Item {idx}"),
                                source_url=str(entry.get("webpage_url") or entry.get("url") or validated.canonical_url),
                                thumbnail_url=pick_thumbnail_url(entry),
                                video_options=p["video_options"],
                            )
                        )
                if carousel_items:
                    return MediaAnalysis(
                        platform=PlatformId.REDDIT,
                        media_id=str(info.get("id") or ""),
                        canonical_url=validated.canonical_url,
                        media_type=MediaType.CAROUSEL,
                        title=str(info.get("title") or "Reddit Gallery"),
                        creator=str(info.get("uploader") or "Reddit"),
                        thumbnail_url=carousel_items[0].thumbnail_url,
                        carousel_items=carousel_items,
                        extra_metadata={"Content Type": f"Gallery ({len(carousel_items)} items)"},
                    )
            return parse_reddit_info(info, validated.canonical_url)
        except AnalysisError:
            # Fallback to public post JSON for image / gallery posts
            json_analysis = _parse_reddit_post_json(validated.canonical_url)
            if json_analysis is not None:
                return json_analysis
            raise
