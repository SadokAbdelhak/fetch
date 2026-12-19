"""Thread-safe LRU + TTL cache for analyzed media metadata."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict

from src.config import METADATA_CACHE_MAX_ITEMS, METADATA_CACHE_TTL_SECONDS
from src.core.models import MediaAnalysis


class MetadataCache:
    """In-memory cache preventing redundant extraction calls."""

    def __init__(
        self,
        max_items: int = METADATA_CACHE_MAX_ITEMS,
        ttl_seconds: int = METADATA_CACHE_TTL_SECONDS,
    ) -> None:
        self._max_items = max(1, max_items)
        self._ttl_seconds = max(1, ttl_seconds)
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, tuple[float, MediaAnalysis]] = OrderedDict()

    def get(self, key: str) -> MediaAnalysis | None:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            expires_at, analysis = entry
            if now >= expires_at:
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return analysis

    def set(self, key: str, analysis: MediaAnalysis) -> None:
        expires_at = time.monotonic() + self._ttl_seconds
        with self._lock:
            self._entries[key] = (expires_at, analysis)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_items:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
