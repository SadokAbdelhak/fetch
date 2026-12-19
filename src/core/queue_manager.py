"""Concurrent Download Queue manager with pause, resume, retry, reorder, and bandwidth limit."""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from src.core.downloader import MediaDownloader, build_unique_base_path
from src.core.file_manager import AutoOrganizer, SmartNamer
from src.core.models import (
    AppSettings,
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    QueueItem,
    QueueStatus,
)

logger = logging.getLogger(__name__)


@dataclass
class _ActiveHandle:
    worker: "_QueueWorker"
    cancel_event: threading.Event
    pause_event: threading.Event
    base_path_override: Path | None = None


class _QueueWorker(QThread):
    progress_emitted = Signal(str, object)  # item_id, DownloadProgress
    finished_emitted = Signal(str, object)  # item_id, DownloadResult

    def __init__(
        self,
        item_id: str,
        downloader: MediaDownloader,
        request: DownloadRequest,
        cancel_event: threading.Event,
        pause_event: threading.Event,
        rate_limit_provider: Callable[[], int | None],
        resumable_base_override: Path | None = None,
    ) -> None:
        super().__init__()
        self._item_id = item_id
        self._downloader = downloader
        self._request = request
        self._cancel_event = cancel_event
        self._pause_event = pause_event
        self._rate_limit_provider = rate_limit_provider
        self._resumable_base = resumable_base_override

    def run(self) -> None:
        res = self._downloader.download(
            self._request,
            lambda prog: self.progress_emitted.emit(self._item_id, prog),
            self._cancel_event,
            pause_event=self._pause_event,
            rate_limit_provider=self._rate_limit_provider,
            resumable_base_override=self._resumable_base,
        )
        self.finished_emitted.emit(self._item_id, res)


class DownloadQueueManager(QObject):
    """Manages simultaneous downloads, queue ordering, retries, and global bandwidth limits."""

    queue_changed = Signal()
    item_updated = Signal(str)
    item_completed = Signal(object, object)  # QueueItem, DownloadResult
    item_failed = Signal(object, object)  # QueueItem, DownloadResult
    batch_completed = Signal(str, int, int)  # batch_id, succeeded_count, failed_count
    network_usage_updated = Signal(float)  # total bytes/sec across active downloads

    def __init__(
        self,
        downloader: MediaDownloader,
        settings: AppSettings,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._downloader = downloader
        self._settings = settings
        self._items: list[QueueItem] = []
        self._active: dict[str, _ActiveHandle] = {}
        self._paused_bases: dict[str, Path] = {}
        self._batch_totals: dict[str, set[str]] = {}
        self._finished_workers: list[_QueueWorker] = []

    def update_settings(self, settings: AppSettings) -> None:
        self._settings = settings
        self._schedule_next()

    def items(self) -> list[QueueItem]:
        return list(self._items)

    def active_count(self) -> int:
        return len(self._active)

    def total_speed_bps(self) -> float:
        return sum(
            (it.speed_bps or 0.0)
            for it in self._items
            if it.status == QueueStatus.DOWNLOADING
        )

    def _per_worker_rate_limit(self) -> int | None:
        total_limit = self._settings.bandwidth_limit_bps()
        if not total_limit:
            return None
        active = max(1, len(self._active))
        return max(1024, total_limit // active)

    def prepare_request(self, request: DownloadRequest) -> DownloadRequest:
        """Apply Smart File Naming and Auto Organizer rules unless already customized."""
        target_dir = AutoOrganizer.resolve_target_dir(
            request.output_dir,
            self._settings,
            request.analysis,
            mode_override=request.mode,
            use_auto_organizer=request.use_auto_organizer,
        )

        custom_stem = request.custom_filename_stem
        if not custom_stem and request.use_smart_naming and self._settings.smart_naming_enabled:
            res_lbl = ""
            fmt_ext = "mp4"
            if request.mode == "video" and request.video_option:
                res_lbl = request.video_option.resolution_label
                fmt_ext = "gif" if request.video_option.convert_to_gif else request.video_option.container
            elif request.mode == "audio" and request.audio_option:
                res_lbl = f"{request.audio_option.bitrate_kbps}kbps"
                fmt_ext = request.audio_option.target_container
            elif request.mode == "image" and request.image_option:
                res_lbl = request.image_option.resolution_label
                fmt_ext = request.image_option.ext
            custom_stem = SmartNamer.build_stem(
                template=self._settings.naming_template,
                analysis=request.analysis,
                resolution=res_lbl,
                file_format=fmt_ext,
                use_smart_naming=True,
            )

        return DownloadRequest(
            analysis=request.analysis,
            mode=request.mode,
            output_dir=target_dir,
            video_option=request.video_option,
            audio_option=request.audio_option,
            image_option=request.image_option,
            carousel_items=request.carousel_items,
            custom_filename_stem=custom_stem,
            use_smart_naming=request.use_smart_naming,
            use_auto_organizer=request.use_auto_organizer,
            resumable=request.resumable,
        )

    def enqueue(self, request: DownloadRequest, *, batch_id: str | None = None) -> QueueItem:
        prepared = self.prepare_request(request)
        item_id = uuid.uuid4().hex[:12]
        item = QueueItem(
            id=item_id,
            request=prepared,
            status=QueueStatus.QUEUED,
            status_text="Queued",
            batch_id=batch_id,
        )
        self._items.append(item)
        if batch_id:
            self._batch_totals.setdefault(batch_id, set()).add(item_id)
        self.queue_changed.emit()
        self._schedule_next()
        return item

    def enqueue_batch(self, requests: list[DownloadRequest]) -> list[QueueItem]:
        batch_id = uuid.uuid4().hex[:10]
        created: list[QueueItem] = []
        for req in requests:
            prepared = self.prepare_request(req)
            item_id = uuid.uuid4().hex[:12]
            item = QueueItem(
                id=item_id,
                request=prepared,
                status=QueueStatus.QUEUED,
                status_text="Queued",
                batch_id=batch_id,
            )
            self._items.append(item)
            self._batch_totals.setdefault(batch_id, set()).add(item_id)
            created.append(item)
        self.queue_changed.emit()
        self._schedule_next()
        return created

    def pause_item(self, item_id: str) -> None:
        item = self._get_item(item_id)
        if item is None:
            return
        if item.status == QueueStatus.QUEUED:
            item.status = QueueStatus.PAUSED
            item.status_text = "Paused"
            self.item_updated.emit(item_id)
            self.queue_changed.emit()
        elif item.status == QueueStatus.DOWNLOADING and item_id in self._active:
            handle = self._active[item_id]
            handle.pause_event.set()
            item.status_text = "Pausing..."
            self.item_updated.emit(item_id)

    def resume_item(self, item_id: str) -> None:
        item = self._get_item(item_id)
        if item is None or item.status != QueueStatus.PAUSED:
            return
        item.status = QueueStatus.QUEUED
        item.status_text = "Queued (resuming)"
        self.item_updated.emit(item_id)
        self.queue_changed.emit()
        self._schedule_next()

    def cancel_item(self, item_id: str) -> None:
        item = self._get_item(item_id)
        if item is None:
            return
        if item.status in (QueueStatus.QUEUED, QueueStatus.PAUSED):
            item.status = QueueStatus.CANCELLED
            item.status_text = "Cancelled"
            item.speed_bps = None
            self._paused_bases.pop(item_id, None)
            self.item_updated.emit(item_id)
            self.queue_changed.emit()
            self._schedule_next()
        elif item.status == QueueStatus.DOWNLOADING and item_id in self._active:
            self._active[item_id].cancel_event.set()
            item.status_text = "Cancelling..."
            self.item_updated.emit(item_id)

    def retry_item(self, item_id: str, *, delay_ms: int = 0) -> None:
        item = self._get_item(item_id)
        if item is None or item.status not in (QueueStatus.FAILED, QueueStatus.CANCELLED):
            return
        item.retry_count += 1
        item.error_message = None
        item.percent = 0.0
        item.speed_bps = None
        item.eta_seconds = None

        if delay_ms > 0:
            item.status = QueueStatus.QUEUED
            item.status_text = f"Retrying in {delay_ms // 1000}s..."
            self.item_updated.emit(item_id)
            QTimer.singleShot(delay_ms, self._schedule_next)
        else:
            item.status = QueueStatus.QUEUED
            item.status_text = f"Queued (retry #{item.retry_count})"
            self.item_updated.emit(item_id)
            self.queue_changed.emit()
            self._schedule_next()

    def retry_all_failed(self) -> int:
        retried = 0
        for idx, item in enumerate(self._items):
            if item.status == QueueStatus.FAILED:
                # Stagger transient network retries cleanly
                delay = 1500 * idx if item.is_transient_error and idx > 0 else 0
                self.retry_item(item.id, delay_ms=delay)
                retried += 1
        return retried

    def move_item(self, item_id: str, direction: int) -> bool:
        """Move a queued/paused item up (-1) or down (+1) in the queue."""
        idx = next((i for i, it in enumerate(self._items) if it.id == item_id), -1)
        if idx < 0:
            return False
        new_idx = idx + direction
        if new_idx < 0 or new_idx >= len(self._items):
            return False
        self._items[idx], self._items[new_idx] = self._items[new_idx], self._items[idx]
        self.queue_changed.emit()
        return True

    def remove_item(self, item_id: str) -> bool:
        item = self._get_item(item_id)
        if item is None:
            return False
        if item.status == QueueStatus.DOWNLOADING:
            self.cancel_item(item_id)
        self._items = [it for it in self._items if it.id != item_id]
        self._paused_bases.pop(item_id, None)
        self.queue_changed.emit()
        return True

    def clear_finished(self) -> None:
        self._items = [
            it
            for it in self._items
            if it.status in (QueueStatus.QUEUED, QueueStatus.DOWNLOADING, QueueStatus.PAUSED)
        ]
        self.queue_changed.emit()

    def shutdown(self) -> None:
        for handle in list(self._active.values()):
            handle.cancel_event.set()
        for handle in list(self._active.values()):
            handle.worker.wait(2000)

    def _get_item(self, item_id: str) -> QueueItem | None:
        return next((it for it in self._items if it.id == item_id), None)

    def _schedule_next(self) -> None:
        limit = max(1, self._settings.max_concurrent_downloads)
        while len(self._active) < limit:
            next_item = next(
                (it for it in self._items if it.status == QueueStatus.QUEUED and "Retrying in" not in it.status_text),
                None,
            )
            if next_item is None:
                break
            self._start_item(next_item)
        self.network_usage_updated.emit(self.total_speed_bps())

    def _start_item(self, item: QueueItem) -> None:
        cancel_ev = threading.Event()
        pause_ev = threading.Event()
        item.status = QueueStatus.DOWNLOADING
        item.status_text = "Starting..."

        base_override = self._paused_bases.get(item.id)
        if base_override is None and item.request.mode in ("video", "audio"):
            stem = item.request.custom_filename_stem or item.request.analysis.title
            ext = "mp4"
            if item.request.mode == "video" and item.request.video_option:
                ext = "gif" if item.request.video_option.convert_to_gif else item.request.video_option.container
            elif item.request.mode == "audio" and item.request.audio_option:
                ext = item.request.audio_option.target_container
            base_override = build_unique_base_path(item.request.output_dir, stem, ext)
            self._paused_bases[item.id] = base_override

        worker = _QueueWorker(
            item.id,
            self._downloader,
            item.request,
            cancel_ev,
            pause_ev,
            self._per_worker_rate_limit,
            resumable_base_override=base_override,
        )
        worker.progress_emitted.connect(self._on_worker_progress)
        worker.finished_emitted.connect(self._on_worker_finished)

        self._active[item.id] = _ActiveHandle(
            worker=worker,
            cancel_event=cancel_ev,
            pause_event=pause_ev,
            base_path_override=base_override,
        )
        worker.start()
        self.item_updated.emit(item.id)
        self.queue_changed.emit()

    def _on_worker_progress(self, item_id: str, prog: DownloadProgress) -> None:
        item = self._get_item(item_id)
        if item is None:
            return
        item.percent = prog.percent
        item.downloaded_bytes = prog.downloaded_bytes
        item.total_bytes = prog.total_bytes
        item.speed_bps = prog.speed_bytes_per_sec
        item.eta_seconds = prog.eta_seconds
        item.status_text = prog.status_text
        self.item_updated.emit(item_id)
        self.network_usage_updated.emit(self.total_speed_bps())

    def _on_worker_finished(self, item_id: str, result: DownloadResult) -> None:
        handle = self._active.pop(item_id, None)
        if handle is not None:
            self._finished_workers.append(handle.worker)
            # Prune finished QThread references cleanly
            self._finished_workers = [w for w in self._finished_workers if w.isRunning()]

        item = self._get_item(item_id)
        if item is not None:
            item.speed_bps = None
            item.eta_seconds = None
            if result.success:
                item.status = QueueStatus.COMPLETED
                item.percent = 100.0
                item.status_text = "Completed"
                item.output_file = result.output_file
                item.format_label = result.format_label
                item.file_size_bytes = result.file_size_bytes
                self._paused_bases.pop(item_id, None)
                self.item_completed.emit(item, result)
            elif result.paused:
                item.status = QueueStatus.PAUSED
                item.status_text = "Paused"
            elif result.cancelled:
                item.status = QueueStatus.CANCELLED
                item.percent = 0.0
                item.status_text = "Cancelled"
                self._paused_bases.pop(item_id, None)
            else:
                item.status = QueueStatus.FAILED
                item.error_message = result.error_message or "Download failed"
                item.is_transient_error = result.is_transient_network_error
                item.status_text = item.error_message
                self.item_failed.emit(item, result)

            self.item_updated.emit(item_id)
            self._check_batch_completion(item.batch_id)

        self.queue_changed.emit()
        self._schedule_next()

    def _check_batch_completion(self, batch_id: str | None) -> None:
        if not batch_id:
            return
        member_ids = self._batch_totals.get(batch_id)
        if not member_ids:
            return
        members = [it for it in self._items if it.id in member_ids]
        if any(it.status in (QueueStatus.QUEUED, QueueStatus.DOWNLOADING, QueueStatus.PAUSED) for it in members):
            return
        succeeded = sum(1 for it in members if it.status == QueueStatus.COMPLETED)
        failed = sum(1 for it in members if it.status == QueueStatus.FAILED)
        del self._batch_totals[batch_id]
        self.batch_completed.emit(batch_id, succeeded, failed)
