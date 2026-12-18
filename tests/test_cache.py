"""Unit tests for metadata LRU/TTL cache."""

import time

from src.core.cache import MetadataCache
from src.core.models import VideoMetadata


def _sample_meta(video_id: str) -> VideoMetadata:
    return VideoMetadata(
        video_id=video_id,
        canonical_url=f"https://www.youtube.com/watch?v={video_id}",
        title=f"Title {video_id}",
        channel="Test Channel",
        duration_seconds=60,
        upload_date_display="Dec 18, 2026",
        description="Test description",
        thumbnail_url=None,
        has_hdr=False,
    )


def test_cache_lru_eviction() -> None:
    cache = MetadataCache(max_items=2, ttl_seconds=60)
    cache.set("a", _sample_meta("a"))
    cache.set("b", _sample_meta("b"))
    assert cache.get("a") is not None  # Touch "a" so "b" is LRU
    cache.set("c", _sample_meta("c"))
    assert cache.get("b") is None
    assert cache.get("a") is not None
    assert cache.get("c") is not None


def test_cache_ttl_expiry() -> None:
    cache = MetadataCache(max_items=4, ttl_seconds=1)
    cache.set("x", _sample_meta("x"))
    assert cache.get("x") is not None
    time.sleep(1.1)
    assert cache.get("x") is None
