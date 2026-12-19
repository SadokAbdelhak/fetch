"""Playlist video selection widget for YouTube playlists."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.core.models import PlaylistVideoItem, format_bytes, format_duration
from src.ui.themes import ThemePalette
from src.ui.widgets.description_box import placeholder_pixmap, rounded_cover_pixmap
from src.ui.workers import ThumbnailWorker


class PlaylistSelectorWidget(QFrame):
    """Displays playlist items with thumbnails, durations, and Select All controls."""

    selection_changed = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setProperty("surface", True)
        self._items: list[PlaylistVideoItem] = []
        self._checkboxes: list[QCheckBox] = []
        self._thumb_labels: dict[str, QLabel] = {}
        self._workers: list[ThumbnailWorker] = []
        self._palette: ThemePalette | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        header = QHBoxLayout()
        self._header_lbl = QLabel("Playlist Videos")
        self._header_lbl.setProperty("role", "heading")
        header.addWidget(self._header_lbl)
        header.addStretch(1)

        self._size_lbl = QLabel("")
        self._size_lbl.setProperty("role", "muted")
        header.addWidget(self._size_lbl)

        self._select_all_btn = QPushButton("Select All")
        self._select_all_btn.setProperty("variant", "ghost")
        self._select_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._select_all_btn.clicked.connect(lambda: self._set_all(True))
        header.addWidget(self._select_all_btn)

        self._clear_btn = QPushButton("Deselect All")
        self._clear_btn.setProperty("variant", "ghost")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.clicked.connect(lambda: self._set_all(False))
        header.addWidget(self._clear_btn)
        root.addLayout(header)

        self._rows_host = QWidget()
        self._rows_layout = QVBoxLayout(self._rows_host)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(6)
        root.addWidget(self._rows_host)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette

    def set_items(self, items: list[PlaylistVideoItem]) -> None:
        self._items = items
        self._checkboxes.clear()
        self._thumb_labels.clear()
        self._workers.clear()

        while self._rows_layout.count():
            child = self._rows_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        self._header_lbl.setText(f"Playlist Videos ({len(items)})")
        bg = self._palette.bg_elevated if self._palette else "#252830"
        border = self._palette.border if self._palette else "#2B2F39"

        for item in items:
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(4, 2, 4, 2)
            rl.setSpacing(10)

            cb = QCheckBox()
            cb.setChecked(item.selected)
            cb.setEnabled(not item.is_unavailable)
            cb.toggled.connect(lambda checked, it=item: self._on_toggle(it, checked))
            self._checkboxes.append(cb)
            rl.addWidget(cb)

            thumb = QLabel()
            thumb.setFixedSize(64, 36)
            thumb.setPixmap(placeholder_pixmap(64, 36, bg, border, radius=5))
            rl.addWidget(thumb)

            dur_txt = format_duration(item.duration_seconds) if item.duration_seconds else "--:--"
            status_suffix = " (Unavailable)" if item.is_unavailable else f" · {dur_txt}"
            lbl = QLabel(f"{item.index}. {item.title}{status_suffix}")
            lbl.setWordWrap(True)
            if item.is_unavailable:
                lbl.setProperty("role", "muted")
            rl.addWidget(lbl, 1)

            self._rows_layout.addWidget(row)

            if item.thumbnail_url and not item.is_unavailable and len(self._workers) < 40:
                self._thumb_labels[item.thumbnail_url] = thumb
                w = ThumbnailWorker(item.thumbnail_url)
                w.loaded.connect(self._on_thumb_loaded)
                self._workers.append(w)
                w.start()

        self._refresh_totals()

    def _on_thumb_loaded(self, url: str, data: bytes) -> None:
        lbl = self._thumb_labels.get(url)
        if lbl is None:
            return
        bg = self._palette.bg_elevated if self._palette else "#252830"
        pm = rounded_cover_pixmap(data, 64, 36, radius=5, bg_hex=bg)
        if pm:
            lbl.setPixmap(pm)

    def _on_toggle(self, item: PlaylistVideoItem, checked: bool) -> None:
        item.selected = checked
        self._refresh_totals()

    def _set_all(self, value: bool) -> None:
        for item, cb in zip(self._items, self._checkboxes):
            if item.is_unavailable:
                continue
            item.selected = value
            cb.blockSignals(True)
            cb.setChecked(value)
            cb.blockSignals(False)
        self._refresh_totals()

    def _refresh_totals(self) -> None:
        selected = [it for it in self._items if it.selected and not it.is_unavailable]
        known_sizes = [it.estimated_bytes for it in selected if it.estimated_bytes]
        if known_sizes:
            self._size_lbl.setText(f"Est. total: {format_bytes(sum(known_sizes), approximate=True)}")
        else:
            self._size_lbl.setText("")
        self.selection_changed.emit(len(selected))

    def selected_items(self) -> list[PlaylistVideoItem]:
        return [it for it in self._items if it.selected and not it.is_unavailable]
