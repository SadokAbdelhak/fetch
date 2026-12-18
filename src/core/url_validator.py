"""YouTube URL validation and canonicalization."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
    "youtu.be",
    "www.youtu.be",
}


@dataclass(frozen=True)
class ValidatedUrl:
    """Normalized YouTube video reference."""

    original_url: str
    canonical_url: str
    video_id: str


class UrlValidationError(ValueError):
    """Raised when the user provides an empty, malformed, or unsupported URL."""


def validate_youtube_url(raw_url: str) -> ValidatedUrl:
    """Validate and normalize a single YouTube video URL.

    Supports standard watch URLs, youtu.be short links, Shorts, Live, and Embed links.
    Raises UrlValidationError with a clear user-facing explanation if invalid.
    """
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise UrlValidationError("Please paste a YouTube video URL first.")

    if "://" not in cleaned and (
        cleaned.startswith("youtube.com")
        or cleaned.startswith("www.youtube.com")
        or cleaned.startswith("m.youtube.com")
        or cleaned.startswith("music.youtube.com")
        or cleaned.startswith("youtu.be")
    ):
        cleaned = f"https://{cleaned}"

    try:
        parsed = urlparse(cleaned)
    except ValueError as exc:
        raise UrlValidationError("That doesn't look like a valid URL.") from exc

    if parsed.scheme not in ("http", "https"):
        raise UrlValidationError("URL must start with http:// or https://.")

    host = (parsed.hostname or "").lower()
    if host not in _YOUTUBE_HOSTS:
        raise UrlValidationError("Please enter a valid YouTube URL (youtube.com or youtu.be).")

    path_parts = [part for part in parsed.path.split("/") if part]
    query = parse_qs(parsed.query)
    video_id: str | None = None

    if host in ("youtu.be", "www.youtu.be"):
        if path_parts:
            video_id = path_parts[0]
    else:
        if parsed.path == "/watch" or (path_parts and path_parts[0] == "watch"):
            v_values = query.get("v")
            if v_values:
                video_id = v_values[0]
        elif len(path_parts) >= 2 and path_parts[0] in ("shorts", "live", "embed", "v"):
            video_id = path_parts[1]
        elif path_parts and path_parts[0] == "playlist":
            raise UrlValidationError(
                "Playlist-only URLs are not supported. Please paste a single YouTube video URL."
            )

    if not video_id or not _VIDEO_ID_RE.match(video_id):
        raise UrlValidationError(
            "Could not find a valid 11-character YouTube video ID in that URL."
        )

    canonical_url = f"https://www.youtube.com/watch?v={video_id}"
    return ValidatedUrl(
        original_url=raw_url.strip(),
        canonical_url=canonical_url,
        video_id=video_id,
    )
