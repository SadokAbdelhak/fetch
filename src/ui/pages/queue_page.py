"""Download Queue page with concurrency controls, global bandwidth limit, pause/resume, retry, and reorder."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from src.core.models import (
    AppSettings,
    QueueItem,
    QueueStatus,
    format_bytes,
    format_eta,
    format_speed,
)
from src.core.queue_manager import DownloadQueueManager
from src.ui.file_actions import open_file_in_os, open_folder_in_os
from src.ui.icons import get_platform_icon, get_ui_icon
from src.ui.themes import ThemePalette


class _QueueRowWidget(QFrame):
    """Row widget representing a single DownloadQueueManager item."""

    def __init__(self, item: QueueItem, manager: DownloadQueueManager, palette: ThemePalette | None, parent=None) -> None:
        super().__init__(parent)
        self.setProperty("card", True)
        self._item = item
        self._manager = manager
        self._palette = palette

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        # Header row: platform icon + title + status badge + actions
        top = QHBoxLayout()
        top.setSpacing(8)

        icon_lbl = QLabel()
        icon_lbl.setFixedSize(18, 18)
        is_dark = palette.is_dark if palette else False
        icon_lbl.setPixmap(get_platform_icon(item.request.analysis.platform, 18, is_dark).pixmap(18, 18))
        top.addWidget(icon_lbl)

        title_lbl = QLabel(item.request.analysis.title)
        title_lbl.setProperty("role", "heading")
        top.addWidget(title_lbl, 1)

        self._status_badge = QLabel(item.status.value.upper())
        self._status_badge.setProperty("role", "badge")
        top.addWidget(self._status_badge)
        root.addLayout(top)

        # Progress bar
        self._pbar = QProgressBar()
        self._pbar.setRange(0, 1000)
        self._pbar.setTextVisible(False)
        root.addWidget(self._pbar)

        # Telemetry + Buttons row
        bottom = QHBoxLayout()
        bottom.setSpacing(8)

        self._meta_lbl = QLabel("")
        self._meta_lbl.setProperty("role", "muted")
        self._meta_lbl.setWordWrap(True)
        bottom.addWidget(self._meta_lbl, 1)

        fg = palette.text_primary if palette else "#ECEEF2"
        muted = palette.text_secondary if palette else "#A1A7B5"

        self._up_btn = QPushButton()
        self._up_btn.setProperty("variant", "ghost")
        self._up_btn.setToolTip("Move up")
        self._up_btn.setIcon(get_ui_icon("up", muted, 13))
        self._up_btn.setFixedSize(28, 28)
        self._up_btn.clicked.connect(lambda: self._manager.move_item(self._item.id, -1))
        bottom.addWidget(self._up_btn)

        self._down_btn = QPushButton()
        self._down_btn.setProperty("variant", "ghost")
        self._down_btn.setToolTip("Move down")
        self._down_btn.setIcon(get_ui_icon("down", muted, 13))
        self._down_btn.setFixedSize(28, 28)
        self._down_btn.clicked.connect(lambda: self._manager.move_item(self._item.id, 1))
        bottom.addWidget(self._down_btn)

        self._pause_btn = QPushButton("Pause")
        self._pause_btn.setIcon(get_ui_icon("pause", fg, 13))
        self._pause_btn.clicked.connect(lambda: self._manager.pause_item(self._item.id))
        bottom.addWidget(self._pause_btn)

        self._resume_btn = QPushButton("Resume")
        self._resume_btn.setProperty("variant", "primary")
        self._resume_btn.setIcon(get_ui_icon("play", palette.accent_text if palette else "#FFF", 13))
        self._resume_btn.clicked.connect(lambda: self._manager.resume_item(self._item.id))
        bottom.addWidget(self._resume_btn)

        self._retry_btn = QPushButton("Retry")
        self._retry_btn.setProperty("variant", "primary")
        self._retry_btn.setIcon(get_ui_icon("refresh", palette.accent_text if palette else "#FFF", 13))
        self._retry_btn.clicked.connect(lambda: self._manager.retry_item(self._item.id))
        bottom.addWidget(self._retry_btn)

        self._open_btn = QPushButton("Open")
        self._open_btn.setIcon(get_ui_icon("open_file", fg, 13))
        self._open_btn.clicked.connect(lambda: self._item.output_file and open_file_in_os(self._item.output_file))
        bottom.addWidget(self._open_btn)

        self._folder_btn = QPushButton("Folder")
        self._folder_btn.setIcon(get_ui_icon("folder", fg, 13))
        self._folder_btn.clicked.connect(
            lambda: open_folder_in_os(self._item.output_file, self._item.request.output_dir)
        )
        bottom.addWidget(self._folder_btn)

        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setProperty("variant", "danger")
        self._cancel_btn.clicked.connect(lambda: self._manager.cancel_item(self._item.id))
        bottom.addWidget(self._cancel_btn)

        self._remove_btn = QPushButton()
        self._remove_btn.setProperty("variant", "ghost")
        self._remove_btn.setToolTip("Remove from queue")
        self._remove_btn.setIcon(get_ui_icon("trash", muted, 13))
        self._remove_btn.setFixedSize(28, 28)
        self._remove_btn.clicked.connect(lambda: self._manager.remove_item(self._item.id))
        bottom.addWidget(self._remove_btn)

        root.addLayout(bottom)
        self.refresh_from_item(item)

    def refresh_from_item(self, item: QueueItem) -> None:
        self._item = item
        self._status_badge.setText(item.status.value.upper())
        self._pbar.setValue(int(round(max(0.0, min(100.0, item.percent)) * 10)))

        if item.status == QueueStatus.DOWNLOADING:
            dl = format_bytes(item.downloaded_bytes) if item.downloaded_bytes else "0 B"
            tot = format_bytes(item.total_bytes) if item.total_bytes else "--"
            spd = format_speed(item.speed_bps)
            eta = format_eta(item.eta_seconds)
            self._meta_lbl.setText(
                f"{item.percent:.1f}% · {spd} · {dl} / {tot} · ETA {eta} · {item.status_text}"
            )
        elif item.status == QueueStatus.COMPLETED:
            sz = format_bytes(item.file_size_bytes) if item.file_size_bytes else ""
            self._meta_lbl.setText(f"Completed · {item.format_label} {sz} · {item.output_file or item.request.output_dir}")
        elif item.status == QueueStatus.FAILED:
            self._meta_lbl.setText(f"Failed: {item.error_message or 'Unknown error'}")
        else:
            self._meta_lbl.setText(item.status_text)

        is_q = item.status == QueueStatus.QUEUED
        is_dl = item.status == QueueStatus.DOWNLOADING
        is_p = item.status == QueueStatus.PAUSED
        is_done = item.status == QueueStatus.COMPLETED
        is_fail = item.status in (QueueStatus.FAILED, QueueStatus.CANCELLED)

        self._up_btn.setVisible(is_q or is_p)
        self._down_btn.setVisible(is_q or is_p)
        self._pause_btn.setVisible(is_dl or is_q)
        self._resume_btn.setVisible(is_p)
        self._retry_btn.setVisible(is_fail)
        self._cancel_btn.setVisible(is_dl or is_q or is_p)
        self._open_btn.setVisible(is_done and item.output_file is not None)
        self._folder_btn.setVisible(is_done)
        self._remove_btn.setVisible(not is_dl)


class QueuePage(QWidget):
    """Download Queue and Bandwidth Limit management screen."""

    settings_changed = Signal(object)  # AppSettings
    open_batch = Signal()

    def __init__(
        self,
        manager: DownloadQueueManager,
        settings: AppSettings,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._manager = manager
        self._settings = settings
        self._palette: ThemePalette | None = None
        self._row_widgets: dict[str, _QueueRowWidget] = {}

        self._build_ui()
        self._manager.queue_changed.connect(self.rebuild_list)
        self._manager.item_updated.connect(self._on_item_updated)
        self._manager.network_usage_updated.connect(self._on_speed_updated)
        self._sync_controls_from_settings()
        self.rebuild_list()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        top = QHBoxLayout()
        title = QLabel("Download Queue")
        title.setProperty("role", "title")
        top.addWidget(title)
        top.addStretch(1)

        self._batch_btn = QPushButton("Batch URLs")
        self._batch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._batch_btn.clicked.connect(self.open_batch.emit)
        top.addWidget(self._batch_btn)

        self._retry_all_btn = QPushButton("Retry All Failed")
        self._retry_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._retry_all_btn.clicked.connect(self._manager.retry_all_failed)
        top.addWidget(self._retry_all_btn)

        self._clear_btn = QPushButton("Clear Finished")
        self._clear_btn.setProperty("variant", "ghost")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.clicked.connect(self._manager.clear_finished)
        top.addWidget(self._clear_btn)
        root.addLayout(top)

        # Concurrency & Bandwidth limit control bar
        ctrl_card = QFrame()
        ctrl_card.setProperty("card", True)
        cl = QHBoxLayout(ctrl_card)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(14)

        conc_lbl = QLabel("Simultaneous downloads:")
        conc_lbl.setProperty("role", "subtitle")
        cl.addWidget(conc_lbl)

        self._conc_spin = QSpinBox()
        self._conc_spin.setRange(1, 6)
        self._conc_spin.setFixedWidth(78)
        self._conc_spin.valueChanged.connect(self._on_controls_changed)
        cl.addWidget(self._conc_spin)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        cl.addWidget(sep)

        self._bw_enable_cb = QCheckBox("Speed limit")
        self._bw_enable_cb.toggled.connect(self._on_controls_changed)
        cl.addWidget(self._bw_enable_cb)

        self._bw_spin = QDoubleSpinBox()
        self._bw_spin.setRange(0.1, 10000.0)
        self._bw_spin.setDecimals(1)
        self._bw_spin.setFixedWidth(96)
        self._bw_spin.valueChanged.connect(self._on_controls_changed)
        cl.addWidget(self._bw_spin)

        self._bw_unit_combo = QComboBox()
        self._bw_unit_combo.addItems(["MB/s", "KB/s"])
        self._bw_unit_combo.setFixedWidth(96)
        self._bw_unit_combo.currentTextChanged.connect(self._on_controls_changed)
        cl.addWidget(self._bw_unit_combo)

        cl.addStretch(1)
        self._net_usage_lbl = QLabel("Network: 0 B/s")
        self._net_usage_lbl.setProperty("role", "accent-badge")
        cl.addWidget(self._net_usage_lbl)

        root.addWidget(ctrl_card)

        # Queue list
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._list_host = QWidget()
        self._list_host.setObjectName("ScrollContent")
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 6, 8)
        self._list_layout.setSpacing(8)
        scroll.setWidget(self._list_host)
        root.addWidget(scroll, 1)

    def _sync_controls_from_settings(self) -> None:
        self._conc_spin.blockSignals(True)
        self._bw_enable_cb.blockSignals(True)
        self._bw_spin.blockSignals(True)
        self._bw_unit_combo.blockSignals(True)

        self._conc_spin.setValue(self._settings.max_concurrent_downloads)
        self._bw_enable_cb.setChecked(self._settings.bandwidth_limit_enabled)
        self._bw_spin.setValue(self._settings.bandwidth_limit_value)
        self._bw_unit_combo.setCurrentText(self._settings.bandwidth_limit_unit)
        self._bw_spin.setEnabled(self._settings.bandwidth_limit_enabled)
        self._bw_unit_combo.setEnabled(self._settings.bandwidth_limit_enabled)

        self._conc_spin.blockSignals(False)
        self._bw_enable_cb.blockSignals(False)
        self._bw_spin.blockSignals(False)
        self._bw_unit_combo.blockSignals(False)

    def apply_settings(self, settings: AppSettings) -> None:
        self._settings = settings
        self._sync_controls_from_settings()

    def _on_controls_changed(self) -> None:
        self._settings.max_concurrent_downloads = self._conc_spin.value()
        self._settings.bandwidth_limit_enabled = self._bw_enable_cb.isChecked()
        self._settings.bandwidth_limit_value = float(self._bw_spin.value())
        self._settings.bandwidth_limit_unit = self._bw_unit_combo.currentText()  # type: ignore[assignment]
        self._bw_spin.setEnabled(self._settings.bandwidth_limit_enabled)
        self._bw_unit_combo.setEnabled(self._settings.bandwidth_limit_enabled)
        self._manager.update_settings(self._settings)
        self.settings_changed.emit(self._settings)

    def rebuild_list(self) -> None:
        self._row_widgets.clear()
        while self._list_layout.count():
            ch = self._list_layout.takeAt(0)
            w = ch.widget()
            if w:
                w.setParent(None)
                w.deleteLater()

        items = self._manager.items()
        has_failed = any(it.status == QueueStatus.FAILED for it in items)
        self._retry_all_btn.setEnabled(has_failed)
        self._clear_btn.setEnabled(
            any(it.status in (QueueStatus.COMPLETED, QueueStatus.FAILED, QueueStatus.CANCELLED) for it in items)
        )

        if not items:
            empty = QFrame()
            empty.setProperty("card", True)
            el = QVBoxLayout(empty)
            el.setContentsMargins(24, 36, 24, 36)
            el.setSpacing(6)
            lbl = QLabel("Download queue is empty")
            lbl.setProperty("role", "heading")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(lbl)
            sub = QLabel("Analyze a video, playlist, or batch of URLs and add them to the queue.")
            sub.setProperty("role", "muted")
            sub.setWordWrap(True)
            sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(sub)
            self._list_layout.addWidget(empty)
            self._list_layout.addStretch(1)
            return

        for item in items:
            row = _QueueRowWidget(item, self._manager, self._palette)
            self._row_widgets[item.id] = row
            self._list_layout.addWidget(row)
        self._list_layout.addStretch(1)

    def _on_item_updated(self, item_id: str) -> None:
        row = self._row_widgets.get(item_id)
        item = next((it for it in self._manager.items() if it.id == item_id), None)
        if row is not None and item is not None:
            row.refresh_from_item(item)

    def _on_speed_updated(self, bps: float) -> None:
        self._net_usage_lbl.setText(
            f"Network: {format_speed(bps)}" if bps > 0 else "Network: Idle"
        )

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._batch_btn.setIcon(get_ui_icon("batch", palette.text_primary, 14))
        self._retry_all_btn.setIcon(get_ui_icon("refresh", palette.text_primary, 14))
        self._clear_btn.setIcon(get_ui_icon("trash", palette.text_secondary, 14))
        self.rebuild_list()
