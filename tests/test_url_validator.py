"""Unit tests for YouTube URL validation and canonicalization."""

import pytest

from src.core.url_validator import UrlValidationError, validate_youtube_url


@pytest.mark.parametrize(
    ("raw_url", "expected_id"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("http://youtube.com/watch?v=YE7VzlLtp-4&t=42s", "YE7VzlLtp-4"),
        ("https://youtu.be/aqz-KE-bpKQ?si=test123", "aqz-KE-bpKQ"),
        ("https://www.youtube.com/shorts/abcdefghijk", "abcdefghijk"),
        ("https://www.youtube.com/live/12345678901", "12345678901"),
        ("https://m.youtube.com/watch?v=_-123456789", "_-123456789"),
        ("youtube.com/watch?v=YE7VzlLtp-4", "YE7VzlLtp-4"),
    ],
)
def test_valid_youtube_urls(raw_url: str, expected_id: str) -> None:
    result = validate_youtube_url(raw_url)
    assert result.video_id == expected_id
    assert result.canonical_url == f"https://www.youtube.com/watch?v={expected_id}"


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "not a url at all",
        "https://vimeo.com/123456789",
        "https://www.youtube.com/playlist?list=PL1234567890",
        "https://www.youtube.com/watch?v=tooshort",
        "ftp://www.youtube.com/watch?v=YE7VzlLtp-4",
    ],
)
def test_invalid_youtube_urls(bad_url: str) -> None:
    with pytest.raises(UrlValidationError):
        validate_youtube_url(bad_url)
