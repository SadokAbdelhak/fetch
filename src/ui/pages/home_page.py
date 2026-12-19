"""Minimalist Home screen with 6-platform grid, URL drag-and-drop, and subtle active summary."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.core.models import PlatformId, format_speed
from src.core.platform_detector import extract_urls_from_text
from src.ui.icons import get_platform_icon
from src.ui.themes import ThemePalette

_PLATFORM_DESCRIPTIONS: dict[PlatformId, str] = {
    PlatformId.YOUTUBE: "Videos, Shorts, playlists & HDR",
    PlatformId.TIKTOK: "Videos (clean & original) & sound",
    PlatformId.INSTAGRAM: "Reels, videos, photos & carousels",
    PlatformId.TWITTER: "Videos, GIFs & post media",
    PlatformId.FACEBOOK: "Videos & Reels",
    PlatformId.REDDIT: "Videos, images, GIFs & galleries",
}


class HomePage(QWidget):
    """Clean landing screen focused on platform selection."""

    platform_selected = Signal(object)  # PlatformId
    urls_dropped = Signal(list)  # list[str]
    open_queue = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._tile_buttons: dict[PlatformId, QPushButton] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(32, 24, 32, 24)
        outer.setSpacing(0)

        outer.addStretch(1)

        center_wrap = QWidget()
        center_wrap.setMaximumWidth(780)
        center_layout = QVBoxLayout(center_wrap)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(8)

        heading = QLabel("What would you like to download?")
        heading.setProperty("role", "title")
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center_layout.addWidget(heading)

        sub = QLabel(
            "Select a platform below, or drop one or more supported media links anywhere here."
        )
        sub.setProperty("role", "subtitle")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setWordWrap(True)
        center_layout.addWidget(sub)

        center_layout.addSpacing(20)

        grid = QGridLayout()
        grid.setSpacing(12)
        platforms = [
            PlatformId.YOUTUBE,
            PlatformId.TIKTOK,
            PlatformId.INSTAGRAM,
            PlatformId.TWITTER,
            PlatformId.FACEBOOK,
            PlatformId.REDDIT,
        ]

        for idx, platform in enumerate(platforms):
            btn = self._create_platform_tile(platform)
            self._tile_buttons[platform] = btn
            grid.addWidget(btn, idx // 3, idx % 3)

        center_layout.addLayout(grid)

        # Tasteful active-downloads summary bar (hidden when idle)
        self._active_bar = QFrame()
        self._active_bar.setProperty("surface", True)
        self._active_bar.setVisible(False)
        abl = QHBoxLayout(self._active_bar)
        abl.setContentsMargins(14, 9, 10, 9)
        abl.setSpacing(10)

        self._active_lbl = QLabel("")
        self._active_lbl.setProperty("role", "subtitle")
        abl.addWidget(self._active_lbl, 1)

        view_q_btn = QPushButton("View Queue")
        view_q_btn.setProperty("variant", "ghost")
        view_q_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        view_q_btn.clicked.connect(self.open_queue.emit)
        abl.addWidget(view_q_btn)

        center_layout.addSpacing(14)
        center_layout.addWidget(self._active_bar)

        # Subtle drop hint banner shown while dragging URLs over home
        self._drop_hint = QFrame()
        self._drop_hint.setProperty("dropzone", True)
        self._drop_hint.setProperty("dragover", True)
        self._drop_hint.setVisible(False)
        dhl = QHBoxLayout(self._drop_hint)
        dhl.setContentsMargins(14, 10, 14, 10)
        dh_lbl = QLabel("Drop URL(s) to analyze automatically")
        dh_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dhl.addWidget(dh_lbl)
        center_layout.addSpacing(10)
        center_layout.addWidget(self._drop_hint)

        align_row = QHBoxLayout()
        align_row.addStretch(1)
        align_row.addWidget(center_wrap, 1)
        align_row.addStretch(1)
        outer.addLayout(align_row)

        outer.addStretch(2)

        footer = QLabel("Portable Mode · Only download publicly accessible media you are permitted to save.")
        footer.setProperty("role", "muted")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(footer)

    def _create_platform_tile(self, platform: PlatformId) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName("PlatformTile")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setMinimumHeight(92)
        btn.setMinimumWidth(220)
        btn.clicked.connect(lambda _c=False, p=platform: self.platform_selected.emit(p))

        lay = QHBoxLayout(btn)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(14)

        icon_lbl = QLabel()
        icon_lbl.setFixedSize(36, 36)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        icon_lbl.setProperty("platform_icon", platform.value)
        lay.addWidget(icon_lbl)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)

        name_lbl = QLabel(platform.display_name)
        name_lbl.setProperty("role", "heading")
        name_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        text_col.addWidget(name_lbl)

        desc_lbl = QLabel(_PLATFORM_DESCRIPTIONS[platform])
        desc_lbl.setProperty("role", "muted")
        desc_lbl.setWordWrap(True)
        desc_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        text_col.addWidget(desc_lbl)

        lay.addLayout(text_col, 1)
        return btn

    def update_active_summary(self, active: int, queued: int, total_speed_bps: float) -> None:
        if active == 0 and queued == 0:
            self._active_bar.setVisible(False)
            return
        spd = f" · {format_speed(total_speed_bps)}" if active > 0 and total_speed_bps > 0 else ""
        self._active_lbl.setText(
            f"Active downloads: {active} running, {queued} queued{spd}"
        )
        self._active_bar.setVisible(True)

    def apply_theme(self, palette: ThemePalette) -> None:
        for platform, btn in self._tile_buttons.items():
            for lbl in btn.findChildren(QLabel):
                if lbl.property("platform_icon") == platform.value:
                    lbl.setPixmap(get_platform_icon(platform, 34, palette.is_dark).pixmap(34, 34))

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        md = event.mimeData()
        if md.hasText() or md.hasUrls():
            self._drop_hint.setVisible(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, _event: QDragLeaveEvent) -> None:
        self._drop_hint.setVisible(False)

    def dropEvent(self, event: QDropEvent) -> None:
        self._drop_hint.setVisible(False)
        md = event.mimeData()
        urls: list[str] = []
        if md.hasUrls():
            for u in md.urls():
                if not u.isLocalFile():
                    urls.append(u.toString())
        if md.hasText():
            urls.extend(extract_urls_from_text(md.text()))
        unique = list(dict.fromkeys(urls))
        if unique:
            self.urls_dropped.emit(unique)
            event.acceptProposedAction()
        else:
            event.ignore()
