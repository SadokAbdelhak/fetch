"""Thread-safe memory + portable disk LRU/TTL metadata cache in data/cache/."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict
from dataclasses import asdict
from pathlib import Path
from typing import Any

from src.config import METADATA_CACHE_MAX_ITEMS, METADATA_CACHE_TTL_SECONDS, get_cache_dir
from src.core.models import (
    AudioFormatOption,
    CarouselItem,
    ImageOption,
    MediaAnalysis,
    MediaType,
    PlatformId,
    PlaylistVideoItem,
    ThumbnailInfo,
    VideoFormatOption,
)


class MetadataCache:
    """In-memory LRU cache backed by portable JSON files in data/cache/."""

    def __init__(
        self,
        max_items: int = METADATA_CACHE_MAX_ITEMS,
        ttl_seconds: int = METADATA_CACHE_TTL_SECONDS,
        cache_dir: Path | None = None,
    ) -> None:
        self._max_items = max(1, max_items)
        self._ttl_seconds = max(1, ttl_seconds)
        self._cache_dir = cache_dir or get_cache_dir()
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, tuple[float, MediaAnalysis]] = OrderedDict()

    def _disk_path(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
        return self._cache_dir / f"meta_{digest}.json"

    def get(self, key: str) -> MediaAnalysis | None:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None:
                expires_at, analysis = entry
                if now < expires_at:
                    self._entries.move_to_end(key)
                    return analysis
                del self._entries[key]

        # Check disk cache for cross-restart fast lookups
        disk_file = self._disk_path(key)
        if disk_file.exists():
            try:
                raw = json.loads(disk_file.read_text(encoding="utf-8"))
                saved_ts = float(raw.get("saved_epoch", 0))
                if time.time() - saved_ts < self._ttl_seconds:
                    analysis = _analysis_from_dict(raw["analysis"])
                    with self._lock:
                        self._entries[key] = (now + self._ttl_seconds, analysis)
                        self._entries.move_to_end(key)
                    return analysis
                disk_file.unlink(missing_ok=True)
            except Exception:  # noqa: BLE001
                disk_file.unlink(missing_ok=True)
        return None

    def set(self, key: str, analysis: MediaAnalysis) -> None:
        expires_at = time.monotonic() + self._ttl_seconds
        evicted_keys: list[str] = []
        with self._lock:
            self._entries[key] = (expires_at, analysis)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_items:
                evicted_key, _ = self._entries.popitem(last=False)
                evicted_keys.append(evicted_key)

        for ek in evicted_keys:
            try:
                self._disk_path(ek).unlink(missing_ok=True)
            except OSError:
                pass

        try:
            payload = {
                "saved_epoch": time.time(),
                "analysis": _analysis_to_dict(analysis),
            }
            self._disk_path(key).write_text(json.dumps(payload), encoding="utf-8")
        except OSError:
            pass

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
        try:
            for f in self._cache_dir.glob("meta_*.json"):
                f.unlink(missing_ok=True)
        except OSError:
            pass

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


def _analysis_to_dict(a: MediaAnalysis) -> dict[str, Any]:
    d = asdict(a)
    d["platform"] = a.platform.value
    d["media_type"] = a.media_type.value
    for ci in d.get("carousel_items", []):
        if isinstance(ci.get("media_type"), MediaType):
            ci["media_type"] = ci["media_type"].value
    return d


def _analysis_from_dict(d: dict[str, Any]) -> MediaAnalysis:
    return MediaAnalysis(
        platform=PlatformId(d["platform"]),
        media_id=d["media_id"],
        canonical_url=d["canonical_url"],
        media_type=MediaType(d["media_type"]),
        title=d["title"],
        creator=d["creator"],
        creator_handle=d.get("creator_handle"),
        duration_seconds=d.get("duration_seconds"),
        upload_date_raw=d.get("upload_date_raw"),
        upload_date_display=d.get("upload_date_display", "Unknown date"),
        description=d.get("description", ""),
        thumbnail_url=d.get("thumbnail_url"),
        thumbnails=[ThumbnailInfo(**t) for t in d.get("thumbnails", [])],
        has_hdr=bool(d.get("has_hdr", False)),
        hdr_labels=list(d.get("hdr_labels", [])),
        available_resolutions=list(d.get("available_resolutions", [])),
        available_containers=list(d.get("available_containers", [])),
        available_codecs=list(d.get("available_codecs", [])),
        source_audio_streams=list(d.get("source_audio_streams", [])),
        video_options=[VideoFormatOption(**v) for v in d.get("video_options", [])],
        audio_options=[AudioFormatOption(**a) for a in d.get("audio_options", [])],
        image_options=[ImageOption(**i) for i in d.get("image_options", [])],
        carousel_items=[
            CarouselItem(
                index=ci["index"],
                item_id=ci["item_id"],
                media_type=MediaType(ci["media_type"]),
                title=ci["title"],
                source_url=ci["source_url"],
                thumbnail_url=ci.get("thumbnail_url"),
                duration_seconds=ci.get("duration_seconds"),
                video_options=[VideoFormatOption(**v) for v in ci.get("video_options", [])],
                image_options=[ImageOption(**i) for i in ci.get("image_options", [])],
                selected=bool(ci.get("selected", True)),
            )
            for ci in d.get("carousel_items", [])
        ],
        playlist_items=[PlaylistVideoItem(**p) for p in d.get("playlist_items", [])],
        extra_metadata=dict(d.get("extra_metadata", {})),
        is_live=bool(d.get("is_live", False)),
        has_watermark_free_option=bool(d.get("has_watermark_free_option", False)),
    )
