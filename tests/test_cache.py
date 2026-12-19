"""Unit tests for MediaAnalysis LRU/TTL memory + disk cache."""

import time
from pathlib import Path

from src.core.cache import MetadataCache
from src.core.models import MediaAnalysis, MediaType, PlatformId


def _sample(mid: str) -> MediaAnalysis:
    return MediaAnalysis(
        platform=PlatformId.YOUTUBE,
        media_id=mid,
        canonical_url=f"https://www.youtube.com/watch?v={mid}",
        media_type=MediaType.VIDEO,
        title=f"Video {mid}",
        creator="Channel",
    )


def test_cache_lru_eviction(tmp_path: Path) -> None:
    cache = MetadataCache(max_items=2, ttl_seconds=60, cache_dir=tmp_path)
    cache.set("a", _sample("a"))
    cache.set("b", _sample("b"))
    assert cache.get("a") is not None
    cache.set("c", _sample("c"))
    assert cache.get("b") is None
    assert cache.get("a") is not None
    assert cache.get("c") is not None


def test_cache_ttl_expiry(tmp_path: Path) -> None:
    cache = MetadataCache(max_items=4, ttl_seconds=1, cache_dir=tmp_path)
    cache.set("x", _sample("x"))
    assert cache.get("x") is not None
    time.sleep(1.1)
    assert cache.get("x") is None
