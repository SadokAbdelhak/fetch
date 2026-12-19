"""Tests for DownloadQueueManager, BrokenLinkChecker, Thumbnail extraction, and YouTube Playlists."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QApplication

from src.core.adapters.youtube import parse_youtube_playlist
from src.core.analyzer import MediaAnalyzer
from src.core.downloader import MediaDownloader
from src.core.link_checker import BrokenLinkChecker
from src.core.models import (
    AppSettings,
    DownloadRequest,
    ImageOption,
    MediaAnalysis,
    MediaType,
    PlatformId,
    QueueStatus,
)
from src.core.queue_manager import DownloadQueueManager


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_queue_manager_ordering_pause_cancel_retry_and_bandwidth(tmp_path: Path) -> None:
    _ensure_qapp()
    settings = AppSettings(
        max_concurrent_downloads=2,
        bandwidth_limit_enabled=True,
        bandwidth_limit_value=2.0,
        bandwidth_limit_unit="MB/s",
    )
    mgr = DownloadQueueManager(MediaDownloader(), settings)
    assert mgr._per_worker_rate_limit() == 2 * 1024 * 1024

    def fake_req(idx: int) -> DownloadRequest:
        a = MediaAnalysis(
            platform=PlatformId.REDDIT,
            media_id=f"img_{idx}",
            canonical_url=f"https://i.redd.it/img_{idx}.jpg",
            media_type=MediaType.IMAGE,
            title=f"Item {idx}",
            creator="r/test",
            image_options=[ImageOption(url=f"https://i.redd.it/img_{idx}.jpg", ext="jpg")],
        )
        return DownloadRequest(analysis=a, mode="image", output_dir=tmp_path)

    # 1. With max_concurrent=1, second & third items remain QUEUED so we can test reorder/pause/cancel/retry deterministically
    settings.max_concurrent_downloads = 1
    mgr.update_settings(settings)

    i1 = mgr.enqueue(fake_req(1))
    i2 = mgr.enqueue(fake_req(2))
    i3 = mgr.enqueue(fake_req(3))
    assert i2.status == QueueStatus.QUEUED
    assert i3.status == QueueStatus.QUEUED

    assert mgr.move_item(i3.id, -1) is True
    assert mgr.items()[1].id == i3.id

    mgr.pause_item(i2.id)
    assert i2.status == QueueStatus.PAUSED
    mgr.resume_item(i2.id)
    assert i2.status == QueueStatus.QUEUED

    mgr.cancel_item(i2.id)
    assert i2.status == QueueStatus.CANCELLED
    mgr.retry_item(i2.id)
    assert i2.retry_count == 1
    assert i2.status == QueueStatus.QUEUED

    mgr.cancel_item(i1.id)
    mgr.cancel_item(i2.id)
    mgr.cancel_item(i3.id)
    mgr.shutdown()


def test_playlist_parsing() -> None:
    flat_info = {
        "id": "PLtest1234567",
        "title": "Blender Open Movies",
        "channel": "Blender Foundation",
        "entries": [
            {"id": "YE7VzlLtp-4", "title": "Big Buck Bunny", "duration": 597},
            {"id": "aqz-KE-bpKQ", "title": "Big Buck Bunny 60fps", "duration": 635},
            {"id": "priv123", "title": "[Private video]", "duration": None},
        ],
    }
    res = parse_youtube_playlist(flat_info, "https://www.youtube.com/playlist?list=PLtest1234567")
    assert res.media_type == MediaType.PLAYLIST
    assert len(res.playlist_items) == 3
    assert res.playlist_items[0].selected is True
    assert res.playlist_items[2].is_unavailable is True
    assert res.playlist_items[2].selected is False


def test_broken_link_checker_and_real_youtube_thumbnails() -> None:
    checker = BrokenLinkChecker()
    bad = checker.check_one("not a url")
    assert bad.status == "invalid"

    ok = checker.check_one("https://www.youtube.com/watch?v=YE7VzlLtp-4")
    assert ok.status == "available"

    analysis = MediaAnalyzer().analyze("https://www.youtube.com/watch?v=YE7VzlLtp-4", PlatformId.YOUTUBE)
    assert len(analysis.thumbnails) >= 1
    assert analysis.thumbnails[0].url.startswith("http")
