"""Unit tests for multi-platform URL detection and validation."""

import pytest

from src.core.models import PlatformId
from src.core.platform_detector import UrlValidationError, validate_platform_url


@pytest.mark.parametrize(
    ("platform", "url"),
    [
        (PlatformId.YOUTUBE, "https://www.youtube.com/watch?v=YE7VzlLtp-4"),
        (PlatformId.YOUTUBE, "https://youtu.be/aqz-KE-bpKQ"),
        (PlatformId.YOUTUBE, "https://www.youtube.com/shorts/abcdefghijk"),
        (PlatformId.TIKTOK, "https://www.tiktok.com/@blender/video/7123456789012345678"),
        (PlatformId.TIKTOK, "https://vm.tiktok.com/ZM123456/"),
        (PlatformId.INSTAGRAM, "https://www.instagram.com/reel/Cx123456789/"),
        (PlatformId.INSTAGRAM, "https://www.instagram.com/p/Cx123456789/"),
        (PlatformId.TWITTER, "https://x.com/Blender/status/1234567890123456789"),
        (PlatformId.TWITTER, "https://twitter.com/nasa/status/9876543210"),
        (PlatformId.FACEBOOK, "https://www.facebook.com/reel/1234567890123"),
        (PlatformId.FACEBOOK, "https://fb.watch/abc123XYZ/"),
        (PlatformId.REDDIT, "https://www.reddit.com/r/blender/comments/abc123/test_post/"),
        (PlatformId.REDDIT, "https://v.redd.it/xyz987654321"),
        (PlatformId.REDDIT, "https://i.redd.it/sample123.jpg"),
    ],
)
def test_valid_platform_urls(platform: PlatformId, url: str) -> None:
    res = validate_platform_url(url, platform)
    assert res.platform == platform
    assert res.canonical_url.startswith("https://") or res.canonical_url.startswith("http://")


def test_cross_platform_mismatch_gives_clear_hint() -> None:
    with pytest.raises(UrlValidationError, match="YouTube"):
        validate_platform_url("https://www.youtube.com/watch?v=YE7VzlLtp-4", PlatformId.TIKTOK)

    with pytest.raises(UrlValidationError, match="TikTok"):
        validate_platform_url("https://www.tiktok.com/@user/video/7123456789", PlatformId.INSTAGRAM)


@pytest.mark.parametrize(
    ("platform", "bad_url"),
    [
        (PlatformId.YOUTUBE, ""),
        (PlatformId.YOUTUBE, "https://www.youtube.com/playlist?list=PL123"),
        (PlatformId.TIKTOK, "https://www.tiktok.com/@onlyprofile"),
        (PlatformId.INSTAGRAM, "https://www.instagram.com/explore/"),
        (PlatformId.TWITTER, "https://x.com/home"),
        (PlatformId.FACEBOOK, "https://www.facebook.com/groups/123"),
        (PlatformId.REDDIT, "https://www.reddit.com/r/python/"),
    ],
)
def test_invalid_platform_urls(platform: PlatformId, bad_url: str) -> None:
    with pytest.raises(UrlValidationError):
        validate_platform_url(bad_url, platform)
