"""Tests for runtime dependency verification."""

from src.core.dependencies import check_dependencies


def test_dependencies_check() -> None:
    status = check_dependencies()
    assert status.yt_dlp_available is True
    assert status.ffmpeg_available is True
    assert status.all_ready is True
