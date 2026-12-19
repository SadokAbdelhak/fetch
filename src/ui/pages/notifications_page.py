"""In-app Notification Center displaying recent download, batch, and tool alerts."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.ui.file_actions import open_folder_in_os
from src.ui.icons import get_ui_icon
from src.ui.notifications import NotificationManager
from src.ui.themes import ThemePalette


class NotificationsPage(QWidget):
    """Lightweight notification history viewer."""

    def __init__(self, manager: NotificationManager, parent=None) -> None:
        super().__init__(parent)
        self._manager = manager
        self._palette: ThemePalette | None = None
        self._build_ui()
        self._manager.notifications_changed.connect(self.refresh)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        top = QHBoxLayout()
        title = QLabel("Notifications")
        title.setProperty("role", "title")
        top.addWidget(title)
        top.addStretch(1)

        self._clear_btn = QPushButton("Clear All")
        self._clear_btn.setProperty("variant", "ghost")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.clicked.connect(self._manager.clear)
        top.addWidget(self._clear_btn)
        root.addLayout(top)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._host = QWidget()
        self._host.setObjectName("ScrollContent")
        self._list_layout = QVBoxLayout(self._host)
        self._list_layout.setContentsMargins(0, 0, 6, 8)
        self._list_layout.setSpacing(8)
        scroll.setWidget(self._host)
        root.addWidget(scroll, 1)

    def refresh(self) -> None:
        while self._list_layout.count():
            ch = self._list_layout.takeAt(0)
            if ch.widget():
                ch.widget().deleteLater()

        items = self._manager.items()
        self._clear_btn.setEnabled(bool(items))
        if not items:
            empty = QFrame()
            empty.setProperty("card", True)
            el = QVBoxLayout(empty)
            el.setContentsMargins(24, 36, 24, 36)
            lbl = QLabel("No notifications yet")
            lbl.setProperty("role", "heading")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(lbl)
            self._list_layout.addWidget(empty)
            self._list_layout.addStretch(1)
            return

        fg = self._palette.text_primary if self._palette else "#ECEEF2"
        for it in items:
            card = QFrame()
            card.setProperty("card", True)
            hl = QHBoxLayout(card)
            hl.setContentsMargins(14, 10, 14, 10)
            hl.setSpacing(10)

            col = QVBoxLayout()
            col.setSpacing(2)
            hlbl = QLabel(f"{it.title}  ·  {it.created_at}")
            hlbl.setProperty("role", "heading")
            col.addWidget(hlbl)
            mlbl = QLabel(it.message)
            mlbl.setProperty("role", "subtitle")
            mlbl.setWordWrap(True)
            col.addWidget(mlbl)
            hl.addLayout(col, 1)

            if it.file_path:
                fbtn = QPushButton("Folder")
                fbtn.setIcon(get_ui_icon("folder", fg, 13))
                p = Path(it.file_path)
                fbtn.clicked.connect(lambda _c=False, fp=p: open_folder_in_os(fp, fp.parent))
                hl.addWidget(fbtn)

            self._list_layout.addWidget(card)
        self._list_layout.addStretch(1)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._clear_btn.setIcon(get_ui_icon("trash", palette.text_secondary, 14))
        if self.isVisible():
            self.refresh()
