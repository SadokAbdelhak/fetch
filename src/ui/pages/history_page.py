"""Lightweight download history screen backed by SQLite."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.core.database import AppDatabase
from src.core.models import HistoryEntry, format_bytes
from src.ui.file_actions import open_file_in_os, open_folder_in_os
from src.ui.icons import get_platform_icon, get_ui_icon
from src.ui.themes import ThemePalette
from src.ui.widgets.banner import NotificationBanner
from src.ui.widgets.description_box import placeholder_pixmap, rounded_cover_pixmap
from src.ui.workers import ThumbnailWorker


class HistoryPage(QWidget):
    """Displays completed downloads with open, reveal, and remove-entry actions."""

    back_requested = Signal()

    def __init__(self, database: AppDatabase, parent=None) -> None:
        super().__init__(parent)
        self._db = database
        self._palette: ThemePalette | None = None
        self._thumb_labels: dict[str, list[QLabel]] = {}
        self._workers: list[ThumbnailWorker] = []

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        top = QHBoxLayout()
        self._back_btn = QPushButton("Back")
        self._back_btn.setProperty("variant", "ghost")
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_btn.clicked.connect(self.back_requested.emit)
        top.addWidget(self._back_btn)

        title = QLabel("Download History")
        title.setProperty("role", "title")
        top.addWidget(title)
        top.addStretch(1)

        self._clear_btn = QPushButton("Clear History")
        self._clear_btn.setProperty("variant", "ghost")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.clicked.connect(self._on_clear_all)
        top.addWidget(self._clear_btn)
        root.addLayout(top)

        self._banner = NotificationBanner()
        root.addWidget(self._banner)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._list_host = QWidget()
        self._list_host.setObjectName("ScrollContent")
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 6, 8)
        self._list_layout.setSpacing(8)
        self._scroll.setWidget(self._list_host)
        root.addWidget(self._scroll, 1)

    def refresh(self) -> None:
        self._banner.hide()
        self._thumb_labels.clear()
        self._workers.clear()

        while self._list_layout.count():
            child = self._list_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        entries = self._db.list_history()
        self._clear_btn.setEnabled(bool(entries))

        if not entries:
            empty_card = QFrame()
            empty_card.setProperty("card", True)
            el = QVBoxLayout(empty_card)
            el.setContentsMargins(24, 36, 24, 36)
            el.setSpacing(6)

            lbl = QLabel("No downloads yet")
            lbl.setProperty("role", "heading")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(lbl)

            sub = QLabel("Completed downloads will appear here. Removing entries never deletes files on disk.")
            sub.setProperty("role", "muted")
            sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(sub)

            self._list_layout.addWidget(empty_card)
            self._list_layout.addStretch(1)
            return

        for entry in entries:
            self._list_layout.addWidget(self._build_entry_row(entry))
        self._list_layout.addStretch(1)

    def _build_entry_row(self, entry: HistoryEntry) -> QFrame:
        card = QFrame()
        card.setProperty("card", True)
        lay = QHBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(12)

        bg = self._palette.bg_elevated if self._palette else "#252830"
        border = self._palette.border if self._palette else "#2B2F39"

        thumb_lbl = QLabel()
        thumb_lbl.setFixedSize(88, 50)
        thumb_lbl.setPixmap(placeholder_pixmap(88, 50, bg, border, radius=6))
        lay.addWidget(thumb_lbl)

        if entry.thumbnail_url:
            if entry.thumbnail_url not in self._thumb_labels:
                self._thumb_labels[entry.thumbnail_url] = []
                w = ThumbnailWorker(entry.thumbnail_url)
                w.loaded.connect(self._on_thumb_loaded)
                self._workers.append(w)
                w.start()
            self._thumb_labels[entry.thumbnail_url].append(thumb_lbl)

        info_col = QVBoxLayout()
        info_col.setSpacing(3)

        name_lbl = QLabel(entry.file_name or entry.title)
        name_lbl.setProperty("role", "heading")
        info_col.addWidget(name_lbl)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(6)
        plat_icon = QLabel()
        plat_icon.setFixedSize(15, 15)
        is_dark = self._palette.is_dark if self._palette else False
        plat_icon.setPixmap(get_platform_icon(entry.platform, 15, is_dark).pixmap(15, 15))
        meta_row.addWidget(plat_icon)

        size_str = format_bytes(entry.file_size_bytes) if entry.file_size_bytes else "Unknown size"
        meta_lbl = QLabel(
            f"{entry.platform.display_name}  ·  {entry.format_label}  ·  {size_str}  ·  {entry.downloaded_at}"
        )
        meta_lbl.setProperty("role", "muted")
        meta_row.addWidget(meta_lbl, 1)
        info_col.addLayout(meta_row)

        lay.addLayout(info_col, 1)

        text_color = self._palette.text_primary if self._palette else "#ECEEF2"
        muted_color = self._palette.text_secondary if self._palette else "#A1A7B5"

        open_btn = QPushButton("Open")
        open_btn.setIcon(get_ui_icon("open_file", text_color, 14))
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(lambda _c=False, p=entry.file_path: self._on_open_file(p))
        lay.addWidget(open_btn)

        folder_btn = QPushButton("Folder")
        folder_btn.setIcon(get_ui_icon("folder", text_color, 14))
        folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        folder_btn.clicked.connect(lambda _c=False, p=entry.file_path: self._on_open_folder(p))
        lay.addWidget(folder_btn)

        rm_btn = QPushButton()
        rm_btn.setProperty("variant", "ghost")
        rm_btn.setToolTip("Remove from history (keeps file on disk)")
        rm_btn.setIcon(get_ui_icon("trash", muted_color, 14))
        rm_btn.setFixedSize(30, 30)
        rm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rm_btn.clicked.connect(lambda _c=False, eid=entry.id: self._on_remove_entry(eid))
        lay.addWidget(rm_btn)

        return card

    def _on_thumb_loaded(self, url: str, data: bytes) -> None:
        bg = self._palette.bg_elevated if self._palette else "#252830"
        pm = rounded_cover_pixmap(data, 88, 50, radius=6, bg_hex=bg)
        if not pm:
            return
        for lbl in self._thumb_labels.get(url, []):
            lbl.setPixmap(pm)

    def _on_open_file(self, file_path: str) -> None:
        if not open_file_in_os(Path(file_path)):
            self._banner.show_message("File not found on disk (it may have been moved or deleted).", "warning")

    def _on_open_folder(self, file_path: str) -> None:
        target = Path(file_path)
        if not open_folder_in_os(target, target.parent):
            self._banner.show_message("Containing folder could not be opened.", "warning")

    def _on_remove_entry(self, entry_id: int) -> None:
        self._db.remove_history_entry(entry_id)
        self.refresh()

    def _on_clear_all(self) -> None:
        self._db.clear_history()
        self.refresh()

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._banner.apply_theme(palette)
        self._back_btn.setIcon(get_ui_icon("back", palette.text_secondary, 14))
        self._clear_btn.setIcon(get_ui_icon("trash", palette.text_secondary, 14))
        if self.isVisible():
            self.refresh()
