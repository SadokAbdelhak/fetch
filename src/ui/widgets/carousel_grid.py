"""Selectable item list for Instagram carousels and Reddit galleries."""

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

from src.core.models import CarouselItem
from src.ui.themes import ThemePalette
from src.ui.widgets.description_box import placeholder_pixmap, rounded_cover_pixmap
from src.ui.workers import ThumbnailWorker


class CarouselSelectorWidget(QFrame):
    """Compact list allowing multi-media selection for carousel/gallery posts."""

    selection_changed = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setProperty("surface", True)
        self._items: list[CarouselItem] = []
        self._checkboxes: list[QCheckBox] = []
        self._thumb_labels: dict[str, QLabel] = {}
        self._workers: list[ThumbnailWorker] = []
        self._palette: ThemePalette | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        header = QHBoxLayout()
        self._header_lbl = QLabel("Carousel Items")
        self._header_lbl.setProperty("role", "heading")
        header.addWidget(self._header_lbl)
        header.addStretch(1)

        self._select_all_btn = QPushButton("Select All")
        self._select_all_btn.setProperty("variant", "ghost")
        self._select_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._select_all_btn.clicked.connect(lambda: self._set_all(True))
        header.addWidget(self._select_all_btn)

        self._clear_btn = QPushButton("Clear")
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

    def set_items(self, items: list[CarouselItem]) -> None:
        self._items = items
        self._checkboxes.clear()
        self._thumb_labels.clear()
        self._workers.clear()

        while self._rows_layout.count():
            child = self._rows_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        self._header_lbl.setText(f"Media Items ({len(items)})")
        bg = self._palette.bg_elevated if self._palette else "#252830"
        border = self._palette.border if self._palette else "#2B2F39"

        for item in items:
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(4, 2, 4, 2)
            rl.setSpacing(10)

            cb = QCheckBox()
            cb.setChecked(item.selected)
            cb.toggled.connect(lambda checked, it=item: self._on_toggle(it, checked))
            self._checkboxes.append(cb)
            rl.addWidget(cb)

            thumb = QLabel()
            thumb.setFixedSize(48, 36)
            thumb.setPixmap(placeholder_pixmap(48, 36, bg, border, radius=5))
            rl.addWidget(thumb)

            lbl = QLabel(item.summary_label)
            rl.addWidget(lbl, 1)

            self._rows_layout.addWidget(row)

            if item.thumbnail_url:
                self._thumb_labels[item.thumbnail_url] = thumb
                w = ThumbnailWorker(item.thumbnail_url)
                w.loaded.connect(self._on_thumb_loaded)
                self._workers.append(w)
                w.start()

        self.selection_changed.emit(self.selected_count())

    def _on_thumb_loaded(self, url: str, data: bytes) -> None:
        lbl = self._thumb_labels.get(url)
        if lbl is None:
            return
        bg = self._palette.bg_elevated if self._palette else "#252830"
        pm = rounded_cover_pixmap(data, 48, 36, radius=5, bg_hex=bg)
        if pm:
            lbl.setPixmap(pm)

    def _on_toggle(self, item: CarouselItem, checked: bool) -> None:
        item.selected = checked
        self.selection_changed.emit(self.selected_count())

    def _set_all(self, value: bool) -> None:
        for item, cb in zip(self._items, self._checkboxes):
            item.selected = value
            cb.blockSignals(True)
            cb.setChecked(value)
            cb.blockSignals(False)
        self.selection_changed.emit(self.selected_count())

    def selected_count(self) -> int:
        return sum(1 for it in self._items if it.selected)
