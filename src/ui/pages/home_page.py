"""Minimalist Home screen with 6-platform grid, URL drag-and-drop, and subtle active summary."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.core.models import PlatformId, format_speed
from src.core.platform_detector import detect_platform_for_url, extract_urls_from_text
from src.ui.icons import get_platform_icon, get_ui_icon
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
        self._palette: ThemePalette | None = None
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

        center_layout.addSpacing(14)

        # Quick URL Bar with automatic source detection
        quick_bar = QFrame()
        quick_bar.setProperty("surface", True)
        qbl = QHBoxLayout(quick_bar)
        qbl.setContentsMargins(10, 8, 10, 8)
        qbl.setSpacing(8)

        self._detected_icon = QLabel()
        self._detected_icon.setFixedSize(20, 20)
        self._detected_icon.setVisible(False)
        qbl.addWidget(self._detected_icon)

        self._quick_input = QLineEdit()
        self._quick_input.setPlaceholderText("Paste a URL here to auto-detect platform (or press Enter)...")
        self._quick_input.textChanged.connect(self._on_quick_text_changed)
        self._quick_input.returnPressed.connect(self._on_quick_analyze)
        qbl.addWidget(self._quick_input, 1)

        self._detected_badge = QLabel("")
        self._detected_badge.setProperty("role", "accent-badge")
        self._detected_badge.setVisible(False)
        qbl.addWidget(self._detected_badge)

        self._quick_paste_btn = QPushButton("Paste")
        self._quick_paste_btn.setProperty("variant", "ghost")
        self._quick_paste_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._quick_paste_btn.clicked.connect(self._on_quick_paste)
        qbl.addWidget(self._quick_paste_btn)

        self._quick_go_btn = QPushButton("Analyze")
        self._quick_go_btn.setProperty("variant", "primary")
        self._quick_go_btn.setEnabled(False)
        self._quick_go_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._quick_go_btn.clicked.connect(self._on_quick_analyze)
        qbl.addWidget(self._quick_go_btn)

        center_layout.addWidget(quick_bar)
        center_layout.addSpacing(14)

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
        self._palette = palette
        self._quick_paste_btn.setIcon(get_ui_icon("paste", palette.text_secondary, 13))
        for platform, btn in self._tile_buttons.items():
            for lbl in btn.findChildren(QLabel):
                if lbl.property("platform_icon") == platform.value:
                    lbl.setPixmap(get_platform_icon(platform, 34, palette.is_dark).pixmap(34, 34))
        self._on_quick_text_changed(self._quick_input.text())

    def _on_quick_paste(self) -> None:
        clip = QApplication.clipboard().text().strip()
        if clip:
            self._quick_input.setText(clip)

    def _on_quick_text_changed(self, text: str) -> None:
        urls = extract_urls_from_text(text)
        is_dark = self._palette.is_dark if self._palette else False
        if not urls:
            self._detected_icon.setVisible(False)
            self._detected_badge.setVisible(False)
            self._quick_go_btn.setText("Analyze")
            self._quick_go_btn.setEnabled(False)
            return

        if len(urls) > 1:
            self._detected_icon.setVisible(False)
            self._detected_badge.setText(f"Batch ({len(urls)} URLs)")
            self._detected_badge.setVisible(True)
            self._quick_go_btn.setText(f"Analyze {len(urls)}")
            self._quick_go_btn.setEnabled(True)
            return

        plat = detect_platform_for_url(urls[0])
        if plat is not None:
            self._detected_icon.setPixmap(get_platform_icon(plat, 18, is_dark).pixmap(18, 18))
            self._detected_icon.setVisible(True)
            self._detected_badge.setText(f"{plat.display_name} detected")
            self._detected_badge.setVisible(True)
            self._quick_go_btn.setText(f"Analyze {plat.display_name}")
            self._quick_go_btn.setEnabled(True)
        else:
            self._detected_icon.setVisible(False)
            self._detected_badge.setText("Unsupported URL")
            self._detected_badge.setVisible(True)
            self._quick_go_btn.setText("Analyze")
            self._quick_go_btn.setEnabled(True)

    def _on_quick_analyze(self) -> None:
        urls = extract_urls_from_text(self._quick_input.text())
        if not urls:
            return
        self._quick_input.clear()
        self.urls_dropped.emit(urls)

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
