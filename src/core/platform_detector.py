"""Per-platform URL detection, validation, and canonicalization."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from src.core.models import PlatformId

_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")

_PLATFORM_HOSTS: dict[PlatformId, set[str]] = {
    PlatformId.YOUTUBE: {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtube-nocookie.com",
        "www.youtube-nocookie.com",
        "youtu.be",
        "www.youtu.be",
    },
    PlatformId.TIKTOK: {
        "tiktok.com",
        "www.tiktok.com",
        "m.tiktok.com",
        "vm.tiktok.com",
        "vt.tiktok.com",
    },
    PlatformId.INSTAGRAM: {
        "instagram.com",
        "www.instagram.com",
        "m.instagram.com",
        "instagr.am",
    },
    PlatformId.TWITTER: {
        "twitter.com",
        "www.twitter.com",
        "mobile.twitter.com",
        "x.com",
        "www.x.com",
        "mobile.x.com",
        "fxtwitter.com",
        "vxtwitter.com",
    },
    PlatformId.FACEBOOK: {
        "facebook.com",
        "www.facebook.com",
        "m.facebook.com",
        "web.facebook.com",
        "fb.watch",
        "www.fb.watch",
    },
    PlatformId.REDDIT: {
        "reddit.com",
        "www.reddit.com",
        "old.reddit.com",
        "new.reddit.com",
        "m.reddit.com",
        "redd.it",
        "v.redd.it",
        "i.redd.it",
    },
}


@dataclass(frozen=True)
class ValidatedPlatformUrl:
    platform: PlatformId
    original_url: str
    canonical_url: str
    cache_key: str


class UrlValidationError(ValueError):
    """Raised when a URL is empty, malformed, or belongs to a different/unsupported platform."""


def detect_platform_from_host(host: str) -> PlatformId | None:
    normalized = host.lower().strip(".")
    for platform, hosts in _PLATFORM_HOSTS.items():
        if normalized in hosts:
            return platform
    return None


def _ensure_scheme(raw_url: str) -> str:
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise UrlValidationError("Please paste a URL first.")
    if "://" not in cleaned and "." in cleaned.split("/")[0]:
        cleaned = f"https://{cleaned}"
    return cleaned


def validate_platform_url(raw_url: str, expected_platform: PlatformId) -> ValidatedPlatformUrl:
    """Validate and normalize a URL for the selected platform screen."""
    cleaned = _ensure_scheme(raw_url)
    try:
        parsed = urlparse(cleaned)
    except ValueError as exc:
        raise UrlValidationError("That doesn't look like a valid URL.") from exc

    if parsed.scheme not in ("http", "https"):
        raise UrlValidationError("URL must start with http:// or https://.")

    host = (parsed.hostname or "").lower()
    detected = detect_platform_from_host(host)
    if detected is None:
        raise UrlValidationError(
            f"Please enter a valid {expected_platform.display_name} URL."
        )
    if detected != expected_platform:
        raise UrlValidationError(
            f"That looks like a {detected.display_name} link. Go back to Home and select {detected.display_name}."
        )

    path_parts = [p for p in parsed.path.split("/") if p]
    query = parse_qs(parsed.query)

    if expected_platform == PlatformId.YOUTUBE:
        video_id: str | None = None
        if host in ("youtu.be", "www.youtu.be"):
            if path_parts:
                video_id = path_parts[0]
        elif parsed.path == "/watch" or (path_parts and path_parts[0] == "watch"):
            v_vals = query.get("v")
            if v_vals:
                video_id = v_vals[0]
        elif len(path_parts) >= 2 and path_parts[0] in ("shorts", "live", "embed", "v"):
            video_id = path_parts[1]
        elif path_parts and path_parts[0] == "playlist":
            raise UrlValidationError(
                "Playlist-only URLs are not supported. Please paste a single YouTube video URL."
            )

        if not video_id or not _YT_ID_RE.match(video_id):
            raise UrlValidationError("Could not find a valid 11-character YouTube video ID in that URL.")

        canonical = f"https://www.youtube.com/watch?v={video_id}"
        return ValidatedPlatformUrl(
            platform=PlatformId.YOUTUBE,
            original_url=raw_url.strip(),
            canonical_url=canonical,
            cache_key=f"youtube:{video_id}",
        )

    if expected_platform == PlatformId.TIKTOK:
        is_short = host in ("vm.tiktok.com", "vt.tiktok.com")
        valid_full = (
            (len(path_parts) >= 3 and path_parts[1] in ("video", "photo"))
            or (len(path_parts) >= 2 and path_parts[0] == "t")
            or (len(path_parts) >= 1 and path_parts[0].startswith("@") and len(path_parts) >= 3)
        )
        if not ((is_short and path_parts) or valid_full):
            raise UrlValidationError(
                "Please enter a valid TikTok video URL (e.g. tiktok.com/@user/video/... or vm.tiktok.com/...)."
            )
        canonical = f"{parsed.scheme}://{host}{parsed.path}"
        return ValidatedPlatformUrl(
            platform=PlatformId.TIKTOK,
            original_url=raw_url.strip(),
            canonical_url=canonical,
            cache_key=f"tiktok:{canonical}",
        )

    if expected_platform == PlatformId.INSTAGRAM:
        if not path_parts or path_parts[0] not in ("p", "reel", "reels", "tv", "stories"):
            raise UrlValidationError(
                "Please enter a valid Instagram post, Reel, or story URL (e.g. instagram.com/reel/... or /p/...)."
            )
        if len(path_parts) < 2:
            raise UrlValidationError("Instagram URL appears incomplete.")
        canonical = f"https://www.instagram.com/{'/'.join(path_parts[:3])}/"
        return ValidatedPlatformUrl(
            platform=PlatformId.INSTAGRAM,
            original_url=raw_url.strip(),
            canonical_url=canonical,
            cache_key=f"instagram:{canonical}",
        )

    if expected_platform == PlatformId.TWITTER:
        if "status" not in path_parts and not (len(path_parts) >= 2 and path_parts[0] == "i" and path_parts[1] == "status"):
            raise UrlValidationError(
                "Please enter a valid X (Twitter) post URL (e.g. x.com/user/status/123456...)."
            )
        canonical = f"https://x.com/{'/'.join(path_parts)}"
        return ValidatedPlatformUrl(
            platform=PlatformId.TWITTER,
            original_url=raw_url.strip(),
            canonical_url=canonical,
            cache_key=f"twitter:{canonical}",
        )

    if expected_platform == PlatformId.FACEBOOK:
        has_watch_id = "v" in query
        valid_fb = (
            host in ("fb.watch", "www.fb.watch") and bool(path_parts)
        ) or has_watch_id or any(
            seg in path_parts for seg in ("videos", "reel", "reels", "share", "watch")
        )
        if not valid_fb:
            raise UrlValidationError(
                "Please enter a valid Facebook video or Reel URL (e.g. facebook.com/reel/... or fb.watch/...)."
            )
        canonical = cleaned
        return ValidatedPlatformUrl(
            platform=PlatformId.FACEBOOK,
            original_url=raw_url.strip(),
            canonical_url=canonical,
            cache_key=f"facebook:{canonical}",
        )

    if expected_platform == PlatformId.REDDIT:
        if host in ("redd.it", "v.redd.it", "i.redd.it"):
            if not path_parts:
                raise UrlValidationError("Reddit short/media URL appears incomplete.")
        elif not path_parts or (
            "comments" not in path_parts and "s" not in path_parts and "gallery" not in path_parts
        ):
            raise UrlValidationError(
                "Please enter a valid Reddit post URL (e.g. reddit.com/r/.../comments/... or v.redd.it/...)."
            )
        canonical = f"{parsed.scheme}://{host}{parsed.path}"
        if parsed.query and "url=" in parsed.query:
            canonical = cleaned
        return ValidatedPlatformUrl(
            platform=PlatformId.REDDIT,
            original_url=raw_url.strip(),
            canonical_url=canonical,
            cache_key=f"reddit:{canonical}",
        )

    raise UrlValidationError("Unsupported platform.")
