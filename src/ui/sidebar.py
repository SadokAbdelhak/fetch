"""Minimalist left navigation sidebar organized into Home, Downloads, Media Tools, and Settings."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.config import APP_NAME
from src.ui.icons import get_app_logo_pixmap, get_ui_icon
from src.ui.themes import ThemePalette

NAV_ITEMS: list[tuple[str, list[tuple[str, str, str]]]] = [
    (
        "HOME",
        [
            ("home", "Home", "home"),
        ],
    ),
    (
        "DOWNLOADS",
        [
            ("queue", "Download Queue", "queue"),
            ("batch", "Batch Downloads", "batch"),
            ("history", "Download History", "history"),
            ("links", "Link History", "link"),
            ("sync", "FETCH Sync", "sync"),
        ],
    ),
    (
        "MEDIA TOOLS",
        [
            ("converter", "Format Converter", "convert"),
            ("inspector", "Media Inspector", "inspect"),
            ("thumbnails", "Thumbnail Downloader", "thumbnail"),
            ("trimmer", "Video Trimmer", "trim"),
            ("compressor", "Video Compressor", "compress"),
            ("duplicates", "Duplicate Detector", "duplicate"),
        ],
    ),
    (
        "SETTINGS",
        [
            ("settings_prefs", "Preferences", "settings"),
            ("settings_themes", "Themes", "palette"),
            ("settings_storage", "Storage && Downloads", "storage"),
        ],
    ),
]


class Sidebar(QFrame):
    """Understated, Linear-inspired navigation sidebar."""

    navigate = Signal(str)
    open_notifications = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(220)
        self._buttons: dict[str, tuple[QPushButton, str]] = {}
        self._active_key = "home"
        self._palette: ThemePalette | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 14, 10, 12)
        outer.setSpacing(6)

        # Brand header + Notification bell
        header = QHBoxLayout()
        header.setContentsMargins(6, 0, 2, 6)
        header.setSpacing(8)

        self._logo_lbl = QLabel()
        self._logo_lbl.setFixedSize(24, 24)
        header.addWidget(self._logo_lbl)

        brand = QLabel(APP_NAME)
        brand.setProperty("role", "heading")
        header.addWidget(brand)
        header.addStretch(1)

        self._notif_btn = QPushButton("")
        self._notif_btn.setProperty("variant", "ghost")
        self._notif_btn.setToolTip("Notifications")
        self._notif_btn.setFixedSize(28, 28)
        self._notif_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._notif_btn.clicked.connect(self.open_notifications.emit)
        header.addWidget(self._notif_btn)
        outer.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_host = QWidget()
        nav_host.setObjectName("ScrollContent")
        nav_lay = QVBoxLayout(nav_host)
        nav_lay.setContentsMargins(0, 0, 0, 0)
        nav_lay.setSpacing(2)

        for section_title, items in NAV_ITEMS:
            sec_lbl = QLabel(section_title)
            sec_lbl.setObjectName("SidebarSection")
            nav_lay.addWidget(sec_lbl)

            for key, label, icon_name in items:
                btn = QPushButton(label)
                btn.setProperty("nav", True)
                btn.setProperty("active", key == self._active_key)
                btn.setIconSize(QSize(15, 15))
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _c=False, k=key: self.navigate.emit(k))
                nav_lay.addWidget(btn)
                self._buttons[key] = (btn, icon_name)

        nav_lay.addStretch(1)
        scroll.setWidget(nav_host)
        outer.addWidget(scroll, 1)

        # Compact active queue status pill at bottom
        self._queue_pill = QLabel("Queue idle")
        self._queue_pill.setProperty("role", "muted")
        self._queue_pill.setContentsMargins(8, 6, 8, 2)
        outer.addWidget(self._queue_pill)

    def set_active(self, key: str) -> None:
        self._active_key = key
        for k, (btn, _) in self._buttons.items():
            btn.setProperty("active", k == key)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if self._palette:
            self._refresh_icons(self._palette)

    def set_queue_summary(self, active_count: int, queued_count: int) -> None:
        btn, _ = self._buttons["queue"]
        total = active_count + queued_count
        btn.setText(f"Download Queue ({total})" if total > 0 else "Download Queue")
        if active_count > 0:
            self._queue_pill.setText(f"{active_count} active · {queued_count} queued")
        elif queued_count > 0:
            self._queue_pill.setText(f"{queued_count} queued")
        else:
            self._queue_pill.setText("Queue idle")

    def set_unread_notifications(self, unread: int) -> None:
        self._notif_btn.setToolTip(
            f"Notifications ({unread} unread)" if unread > 0 else "Notifications"
        )
        self._notif_btn.setText(str(unread) if unread > 0 else "")

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._logo_lbl.setPixmap(get_app_logo_pixmap(palette.accent, 24))
        self._notif_btn.setIcon(get_ui_icon("bell", palette.text_secondary, 15))
        self._refresh_icons(palette)

    def _refresh_icons(self, palette: ThemePalette) -> None:
        for key, (btn, icon_name) in self._buttons.items():
            color = palette.accent if key == self._active_key else palette.text_secondary
            btn.setIcon(get_ui_icon(icon_name, color, 15))
