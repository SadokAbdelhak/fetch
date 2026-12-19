"""Batch Downloads page supporting multi-URL paste, platform auto-detection, and bulk queueing."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.core.analyzer import MediaAnalyzer
from src.core.database import LinkHistoryDatabase
from src.core.models import (
    AppSettings,
    AudioFormatOption,
    DownloadRequest,
    MediaAnalysis,
    MediaType,
    PlatformId,
    VideoFormatOption,
)
from src.core.platform_detector import (
    UrlValidationError,
    extract_urls_from_text,
    validate_any_supported_url,
)
from src.core.queue_manager import DownloadQueueManager
from src.core.settings_store import SettingsStore
from src.ui.icons import get_platform_icon, get_ui_icon
from src.ui.themes import ThemePalette
from src.ui.widgets.banner import NotificationBanner
from src.ui.widgets.drop_zone import MediaDropZone
from src.ui.widgets.elided_label import ElidedPathLabel


@dataclass
class BatchAnalyzedItem:
    raw_url: str
    canonical_url: str
    platform: PlatformId | None
    status: str  # "ready", "invalid", "duplicate", "error"
    detail: str
    analysis: MediaAnalysis | None = None
    selected: bool = True


class _BatchAnalyzeWorker(QThread):
    item_ready = Signal(object)  # BatchAnalyzedItem
    finished_all = Signal()

    def __init__(self, analyzer: MediaAnalyzer, raw_lines: list[str]) -> None:
        super().__init__()
        self._analyzer = analyzer
        self._raw_lines = raw_lines

    def run(self) -> None:
        seen_keys: set[str] = set()
        valid_tasks: list[tuple[str, str, PlatformId]] = []

        for raw in self._raw_lines:
            try:
                validated = validate_any_supported_url(raw)
            except UrlValidationError as exc:
                self.item_ready.emit(
                    BatchAnalyzedItem(
                        raw_url=raw,
                        canonical_url=raw,
                        platform=None,
                        status="invalid",
                        detail=str(exc),
                        selected=False,
                    )
                )
                continue

            if validated.cache_key in seen_keys:
                self.item_ready.emit(
                    BatchAnalyzedItem(
                        raw_url=raw,
                        canonical_url=validated.canonical_url,
                        platform=validated.platform,
                        status="duplicate",
                        detail="Duplicate URL skipped",
                        selected=False,
                    )
                )
                continue
            seen_keys.add(validated.cache_key)
            valid_tasks.append((raw, validated.canonical_url, validated.platform))

        if valid_tasks:
            with ThreadPoolExecutor(max_workers=min(4, len(valid_tasks))) as pool:
                fut_map = {
                    pool.submit(self._analyzer.analyze, canon, plat): (raw, canon, plat)
                    for raw, canon, plat in valid_tasks
                }
                for fut in as_completed(fut_map):
                    raw, canon, plat = fut_map[fut]
                    try:
                        analysis = fut.result()
                        self.item_ready.emit(
                            BatchAnalyzedItem(
                                raw_url=raw,
                                canonical_url=canon,
                                platform=plat,
                                status="ready",
                                detail=analysis.creator,
                                analysis=analysis,
                                selected=True,
                            )
                        )
                    except Exception as exc:  # noqa: BLE001
                        self.item_ready.emit(
                            BatchAnalyzedItem(
                                raw_url=raw,
                                canonical_url=canon,
                                platform=plat,
                                status="error",
                                detail=str(exc),
                                selected=False,
                            )
                        )

        self.finished_all.emit()


def _pick_video_option(analysis: MediaAnalysis, quality_pref: str, fmt_pref: str) -> VideoFormatOption | None:
    if not analysis.video_options:
        return None
    opts = list(analysis.video_options)
    target_ext = fmt_pref if fmt_pref in ("mp4", "webm") else "mp4"
    same_ext = [o for o in opts if o.container == target_ext]
    pool = same_ext or opts

    if quality_pref == "best":
        return sorted(pool, key=lambda o: (1 if o.is_watermarked else 0, -o.height, o.compatibility_rank))[0]

    target_h = int("".join(ch for ch in quality_pref if ch.isdigit()) or "1080")
    exact = [o for o in pool if o.height == target_h]
    if exact:
        return sorted(exact, key=lambda o: (1 if o.is_watermarked else 0, o.compatibility_rank))[0]
    under = [o for o in pool if o.height <= target_h]
    if under:
        return sorted(under, key=lambda o: (1 if o.is_watermarked else 0, -o.height, o.compatibility_rank))[0]
    return sorted(pool, key=lambda o: (1 if o.is_watermarked else 0, o.height, o.compatibility_rank))[0]


def _pick_audio_option(analysis: MediaAnalysis, fmt_pref: str) -> AudioFormatOption | None:
    if not analysis.audio_options:
        return None
    target = fmt_pref if fmt_pref in ("mp3", "m4a") else "m4a"
    matches = [a for a in analysis.audio_options if a.target_container == target]
    return matches[0] if matches else analysis.audio_options[0]


class BatchPage(QWidget):
    """Analyze multiple URLs from any supported platform and queue them together."""

    open_queue = Signal()

    def __init__(
        self,
        analyzer: MediaAnalyzer,
        queue_manager: DownloadQueueManager,
        link_db: LinkHistoryDatabase,
        settings: AppSettings,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._analyzer = analyzer
        self._queue = queue_manager
        self._link_db = link_db
        self._settings = settings
        self._palette: ThemePalette | None = None
        self._output_dir: Path = SettingsStore.resolve_base_download_dir(settings)
        self._items: list[BatchAnalyzedItem] = []
        self._checkboxes: list[tuple[BatchAnalyzedItem, QCheckBox]] = []
        self._worker: _BatchAnalyzeWorker | None = None

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        top = QHBoxLayout()
        title = QLabel("Batch Downloads")
        title.setProperty("role", "title")
        top.addWidget(title)
        top.addStretch(1)

        self._paste_btn = QPushButton("Paste URLs")
        self._paste_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._paste_btn.clicked.connect(self._on_paste)
        top.addWidget(self._paste_btn)

        self._analyze_btn = QPushButton("Analyze All")
        self._analyze_btn.setProperty("variant", "primary")
        self._analyze_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._analyze_btn.clicked.connect(self._on_analyze_all)
        top.addWidget(self._analyze_btn)
        root.addLayout(top)

        self._banner = NotificationBanner()
        root.addWidget(self._banner)

        # Input + Drop zone
        input_card = QFrame()
        input_card.setProperty("card", True)
        il = QVBoxLayout(input_card)
        il.setContentsMargins(14, 12, 14, 12)
        il.setSpacing(8)

        lbl = QLabel("Paste multiple URLs (one per line) from YouTube, TikTok, Instagram, X, Facebook, or Reddit:")
        lbl.setProperty("role", "subtitle")
        il.addWidget(lbl)

        self._text_edit = QPlainTextEdit()
        self._text_edit.setFixedHeight(110)
        self._text_edit.setPlaceholderText(
            "https://www.youtube.com/watch?v=...\n"
            "https://www.tiktok.com/@user/video/...\n"
            "https://x.com/user/status/..."
        )
        il.addWidget(self._text_edit)

        self._drop_zone = MediaDropZone(
            "Drop URL list or links here",
            "Automatically detects platforms, duplicates, and invalid links",
            accept_files=False,
            accept_urls=True,
            button_text="Clear Input",
        )
        self._drop_zone.browse_clicked.connect(self._text_edit.clear)
        self._drop_zone.urls_dropped.connect(self._on_urls_dropped)
        il.addWidget(self._drop_zone)
        root.addWidget(input_card)

        # Shared batch settings bar
        opts_card = QFrame()
        opts_card.setProperty("card", True)
        ol = QHBoxLayout(opts_card)
        ol.setContentsMargins(14, 10, 14, 10)
        ol.setSpacing(10)

        ol.addWidget(QLabel("Format:"))
        self._fmt_combo = QComboBox()
        self._fmt_combo.addItems(["MP4 (Video)", "WebM (Video)", "M4A (Audio Only)", "MP3 (Audio Only)"])
        ol.addWidget(self._fmt_combo)

        ol.addWidget(QLabel("Quality:"))
        self._qual_combo = QComboBox()
        self._qual_combo.addItems(["best", "1080p", "720p", "480p"])
        self._qual_combo.setCurrentText(
            self._settings.default_video_quality if self._settings.default_video_quality in ("best", "1080p", "720p", "480p") else "1080p"
        )
        ol.addWidget(self._qual_combo)

        self._dest_lbl = ElidedPathLabel(str(self._output_dir))
        self._dest_lbl.setProperty("role", "muted")
        ol.addWidget(self._dest_lbl, 1)

        self._browse_btn = QPushButton("Folder")
        self._browse_btn.clicked.connect(self._on_browse)
        ol.addWidget(self._browse_btn)

        self._select_all_btn = QPushButton("Select Ready")
        self._select_all_btn.setProperty("variant", "ghost")
        self._select_all_btn.clicked.connect(lambda: self._set_all_ready(True))
        ol.addWidget(self._select_all_btn)

        self._queue_btn = QPushButton("Add Selected to Queue")
        self._queue_btn.setProperty("variant", "primary")
        self._queue_btn.setEnabled(False)
        self._queue_btn.clicked.connect(self._on_queue_selected)
        ol.addWidget(self._queue_btn)
        root.addWidget(opts_card)

        # Results list
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._res_host = QWidget()
        self._res_host.setObjectName("ScrollContent")
        self._res_layout = QVBoxLayout(self._res_host)
        self._res_layout.setContentsMargins(0, 0, 6, 8)
        self._res_layout.setSpacing(6)
        scroll.setWidget(self._res_host)
        root.addWidget(scroll, 1)

    def apply_settings(self, settings: AppSettings) -> None:
        self._settings = settings
        self._output_dir = SettingsStore.resolve_base_download_dir(settings)
        self._dest_lbl.setText(str(self._output_dir))

    def set_urls(self, urls: list[str], *, auto_analyze: bool = False) -> None:
        self._text_edit.setPlainText("\n".join(urls))
        if auto_analyze:
            self._on_analyze_all()

    def shutdown(self) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.wait(2000)

    def _on_urls_dropped(self, urls: list[str]) -> None:
        existing = extract_urls_from_text(self._text_edit.toPlainText())
        merged = list(dict.fromkeys([*existing, *urls]))
        self._text_edit.setPlainText("\n".join(merged))

    def _on_paste(self) -> None:
        clip = QApplication.clipboard().text().strip()
        if not clip:
            self._banner.show_message("Clipboard is empty.", "info")
            return
        urls = extract_urls_from_text(clip) or [l.strip() for l in clip.splitlines() if l.strip()]
        self._on_urls_dropped(urls)

    def _on_browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Choose Batch Download Folder", str(self._output_dir))
        if chosen:
            self._output_dir = Path(chosen)
            self._dest_lbl.setText(str(self._output_dir))

    def _on_analyze_all(self) -> None:
        if self._worker and self._worker.isRunning():
            return

        raw_lines = [line.strip() for line in self._text_edit.toPlainText().splitlines() if line.strip()]
        if not raw_lines:
            self._banner.show_message("Paste at least one URL first.", "error")
            return

        self._banner.hide()
        self._items.clear()
        self._checkboxes.clear()
        self._clear_results_ui()

        self._analyze_btn.setEnabled(False)
        self._analyze_btn.setText("Analyzing...")
        self._queue_btn.setEnabled(False)

        self._worker = _BatchAnalyzeWorker(self._analyzer, raw_lines)
        self._worker.item_ready.connect(self._on_item_ready)
        self._worker.finished_all.connect(self._on_all_finished)
        self._worker.start()

    def _clear_results_ui(self) -> None:
        while self._res_layout.count():
            ch = self._res_layout.takeAt(0)
            if ch.widget():
                ch.widget().deleteLater()

    def _on_item_ready(self, item: BatchAnalyzedItem) -> None:
        self._items.append(item)
        if item.analysis is not None:
            self._link_db.record_analyzed_link(
                url=item.analysis.canonical_url,
                platform=item.analysis.platform,
                title=item.analysis.title,
                creator=item.analysis.creator,
                availability_status="available",
            )

        card = QFrame()
        card.setProperty("card", True)
        hl = QHBoxLayout(card)
        hl.setContentsMargins(12, 9, 12, 9)
        hl.setSpacing(10)

        cb = QCheckBox()
        cb.setChecked(item.selected)
        cb.setEnabled(item.status == "ready")
        cb.toggled.connect(lambda checked, it=item: self._on_toggle(it, checked))
        self._checkboxes.append((item, cb))
        hl.addWidget(cb)

        icon_lbl = QLabel()
        icon_lbl.setFixedSize(20, 20)
        if item.platform:
            is_dark = self._palette.is_dark if self._palette else False
            icon_lbl.setPixmap(get_platform_icon(item.platform, 20, is_dark).pixmap(20, 20))
        hl.addWidget(icon_lbl)

        col = QVBoxLayout()
        col.setSpacing(2)
        title_txt = item.analysis.title if item.analysis else item.raw_url
        t_lbl = QLabel(title_txt)
        t_lbl.setProperty("role", "heading")
        col.addWidget(t_lbl)

        sub_txt = (
            f"{item.platform.display_name if item.platform else 'Unknown'} · {item.detail}"
            if item.status == "ready"
            else f"{item.status.upper()}: {item.detail}"
        )
        s_lbl = QLabel(sub_txt)
        s_lbl.setProperty("role", "muted")
        s_lbl.setWordWrap(True)
        col.addWidget(s_lbl)
        hl.addLayout(col, 1)

        badge = QLabel(item.analysis.media_type.value.upper() if item.analysis else item.status.upper())
        badge.setProperty("role", "badge")
        hl.addWidget(badge)

        self._res_layout.addWidget(card)
        self._refresh_queue_button()

    def _on_all_finished(self) -> None:
        self._analyze_btn.setEnabled(True)
        self._analyze_btn.setText("Analyze All")
        ready = sum(1 for it in self._items if it.status == "ready")
        dups = sum(1 for it in self._items if it.status == "duplicate")
        invalid = sum(1 for it in self._items if it.status in ("invalid", "error"))
        self._banner.show_message(
            f"Batch analysis complete: {ready} ready, {dups} duplicate, {invalid} invalid/unavailable.",
            "success" if ready > 0 else "warning",
        )
        self._refresh_queue_button()

    def _on_toggle(self, item: BatchAnalyzedItem, checked: bool) -> None:
        item.selected = checked
        self._refresh_queue_button()

    def _set_all_ready(self, val: bool) -> None:
        for item, cb in self._checkboxes:
            if item.status == "ready":
                item.selected = val
                cb.blockSignals(True)
                cb.setChecked(val)
                cb.blockSignals(False)
        self._refresh_queue_button()

    def _refresh_queue_button(self) -> None:
        cnt = sum(1 for it in self._items if it.status == "ready" and it.selected)
        self._queue_btn.setText(f"Add Selected to Queue ({cnt})")
        self._queue_btn.setEnabled(cnt > 0)

    def _on_queue_selected(self) -> None:
        fmt_choice = self._fmt_combo.currentText()
        qual_choice = self._qual_combo.currentText()
        want_audio = "Audio Only" in fmt_choice
        target_fmt = "mp3" if "MP3" in fmt_choice else ("m4a" if "M4A" in fmt_choice else ("webm" if "WebM" in fmt_choice else "mp4"))

        requests: list[DownloadRequest] = []
        for item in self._items:
            if item.status != "ready" or not item.selected or item.analysis is None:
                continue
            a = item.analysis
            base_dir = self._output_dir

            if a.media_type == MediaType.CAROUSEL:
                requests.append(DownloadRequest(analysis=a, mode="carousel", output_dir=base_dir, carousel_items=list(a.carousel_items)))
            elif a.media_type == MediaType.IMAGE:
                requests.append(DownloadRequest(analysis=a, mode="image", output_dir=base_dir, image_option=a.image_options[0] if a.image_options else None))
            elif want_audio and a.audio_options:
                aopt = _pick_audio_option(a, target_fmt)
                requests.append(DownloadRequest(analysis=a, mode="audio", output_dir=base_dir, audio_option=aopt))
            elif a.video_options:
                vopt = _pick_video_option(a, qual_choice, target_fmt)
                requests.append(DownloadRequest(analysis=a, mode="video", output_dir=base_dir, video_option=vopt))
            elif a.audio_options:
                aopt = _pick_audio_option(a, target_fmt)
                requests.append(DownloadRequest(analysis=a, mode="audio", output_dir=base_dir, audio_option=aopt))

        if not requests:
            return

        self._queue.enqueue_batch(requests)
        for req in requests:
            self._link_db.update_download_status(req.analysis.canonical_url, "queued")
        self._banner.show_message(f"Added {len(requests)} items to Download Queue.", "success")
        self.open_queue.emit()

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._banner.apply_theme(palette)
        self._paste_btn.setIcon(get_ui_icon("paste", palette.text_primary, 14))
        self._analyze_btn.setIcon(get_ui_icon("analyze", palette.accent_text, 14))
        self._browse_btn.setIcon(get_ui_icon("folder", palette.text_primary, 14))
