"""Home screen with minimalist branding and 6-platform selection grid."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.config import APP_NAME
from src.core.models import PlatformId
from src.ui.icons import get_app_logo_pixmap, get_platform_icon, get_ui_icon
from src.ui.themes import ThemePalette

_PLATFORM_DESCRIPTIONS: dict[PlatformId, str] = {
    PlatformId.YOUTUBE: "Videos, Shorts, HDR & audio",
    PlatformId.TIKTOK: "Videos (clean & original) & sound",
    PlatformId.INSTAGRAM: "Reels, videos, photos & carousels",
    PlatformId.TWITTER: "Videos, GIFs & post media",
    PlatformId.FACEBOOK: "Videos & Reels",
    PlatformId.REDDIT: "Videos, images, GIFs & galleries",
}


class HomePage(QWidget):
    """Minimalist landing screen for platform selection."""

    platform_selected = Signal(object)  # PlatformId
    open_settings = Signal()
    open_history = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._tile_buttons: dict[PlatformId, QPushButton] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 24)
        outer.setSpacing(0)

        # Top navigation row
        top_bar = QHBoxLayout()
        top_bar.setSpacing(10)

        self._logo_lbl = QLabel()
        self._logo_lbl.setFixedSize(28, 28)
        top_bar.addWidget(self._logo_lbl)

        brand_lbl = QLabel(APP_NAME)
        brand_lbl.setProperty("role", "heading")
        top_bar.addWidget(brand_lbl)
        top_bar.addStretch(1)

        self._history_btn = QPushButton("History")
        self._history_btn.setProperty("variant", "ghost")
        self._history_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._history_btn.clicked.connect(self.open_history.emit)
        top_bar.addWidget(self._history_btn)

        self._settings_btn = QPushButton("Settings")
        self._settings_btn.setProperty("variant", "ghost")
        self._settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._settings_btn.clicked.connect(self.open_settings.emit)
        top_bar.addWidget(self._settings_btn)

        outer.addLayout(top_bar)
        outer.addStretch(1)

        # Centered hero prompt + 6-platform grid
        center_wrap = QWidget()
        center_wrap.setMaximumWidth(760)
        center_layout = QVBoxLayout(center_wrap)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(8)

        heading = QLabel("What would you like to download?")
        heading.setProperty("role", "title")
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center_layout.addWidget(heading)

        sub = QLabel("Choose a platform to inspect available formats and download publicly accessible media.")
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

        align_row = QHBoxLayout()
        align_row.addStretch(1)
        align_row.addWidget(center_wrap, 1)
        align_row.addStretch(1)
        outer.addLayout(align_row)

        outer.addStretch(2)

        footer = QLabel("Only download media you have permission or a license to save.")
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

    def apply_theme(self, palette: ThemePalette) -> None:
        self._logo_lbl.setPixmap(get_app_logo_pixmap(palette.accent, 28))
        self._history_btn.setIcon(get_ui_icon("history", palette.text_secondary, 15))
        self._history_btn.setIconSize(QSize(15, 15))
        self._settings_btn.setIcon(get_ui_icon("settings", palette.text_secondary, 15))
        self._settings_btn.setIconSize(QSize(15, 15))

        for platform, btn in self._tile_buttons.items():
            for lbl in btn.findChildren(QLabel):
                if lbl.property("platform_icon") == platform.value:
                    lbl.setPixmap(get_platform_icon(platform, 34, palette.is_dark).pixmap(34, 34))
