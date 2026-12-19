"""Asynchronous QThread workers for analysis, downloads, thumbnails, and updates."""

from __future__ import annotations

import ssl
import threading
import urllib.request
from collections import OrderedDict

from PySide6.QtCore import QThread, Signal

from src.config import SOCKET_TIMEOUT_SECONDS
from src.core.analyzer import MediaAnalyzer
from src.core.dependencies import UpdateCheckResult, check_for_updates, update_yt_dlp_package
from src.core.downloader import MediaDownloader
from src.core.models import (
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    MediaAnalysis,
    PlatformId,
)

_THUMB_CACHE_LOCK = threading.Lock()
_THUMB_BYTE_CACHE: OrderedDict[str, bytes] = OrderedDict()


def fetch_image_bytes_cached(url: str, timeout: int = 12) -> bytes | None:
    if not url:
        return None
    with _THUMB_CACHE_LOCK:
        cached = _THUMB_BYTE_CACHE.get(url)
        if cached is not None:
            _THUMB_BYTE_CACHE.move_to_end(url)
            return cached

    try:
        ctx = ssl.create_default_context()
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        )
        with urllib.request.urlopen(req, timeout=min(timeout, SOCKET_TIMEOUT_SECONDS), context=ctx) as resp:
            data = resp.read()
    except Exception:  # noqa: BLE001
        return None

    if data:
        with _THUMB_CACHE_LOCK:
            _THUMB_BYTE_CACHE[url] = data
            _THUMB_BYTE_CACHE.move_to_end(url)
            while len(_THUMB_BYTE_CACHE) > 64:
                _THUMB_BYTE_CACHE.popitem(last=False)
    return data


class AnalyzeWorker(QThread):
    finished = Signal(object)  # MediaAnalysis
    failed = Signal(str)

    def __init__(self, analyzer: MediaAnalyzer, url: str, platform: PlatformId) -> None:
        super().__init__()
        self._analyzer = analyzer
        self._url = url
        self._platform = platform

    def run(self) -> None:
        try:
            analysis = self._analyzer.analyze(self._url, self._platform)
            self.finished.emit(analysis)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class DownloadWorker(QThread):
    progress = Signal(object)  # DownloadProgress
    finished = Signal(object)  # DownloadResult

    def __init__(self, downloader: MediaDownloader, request: DownloadRequest, rate_limit_provider=None) -> None:
        super().__init__()
        self._downloader = downloader
        self._request = request
        self._rate_limit_provider = rate_limit_provider
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        result = self._downloader.download(
            self._request,
            lambda p: self.progress.emit(p),
            self.cancel_event,
            rate_limit_provider=self._rate_limit_provider,
        )
        self.finished.emit(result)


class ThumbnailWorker(QThread):
    loaded = Signal(str, bytes)

    def __init__(self, url: str) -> None:
        super().__init__()
        self._url = url

    def run(self) -> None:
        data = fetch_image_bytes_cached(self._url)
        if data:
            self.loaded.emit(self._url, data)


class UpdateCheckWorker(QThread):
    completed = Signal(object)  # UpdateCheckResult

    def run(self) -> None:
        res: UpdateCheckResult = check_for_updates()
        self.completed.emit(res)


class YtDlpUpgradeWorker(QThread):
    completed = Signal(bool, str)

    def run(self) -> None:
        ok, msg = update_yt_dlp_package()
        self.completed.emit(ok, msg)
