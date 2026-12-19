"""Subtle inline notification banner matching the active theme."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

from src.ui.icons import get_ui_icon
from src.ui.themes import ThemePalette


class NotificationBanner(QFrame):
    """Restrained inline status bar for errors, warnings, and completion messages."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setVisible(False)
        self._level = "info"
        self._palette: ThemePalette | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 9, 10, 9)
        layout.setSpacing(10)

        self._label = QLabel("")
        self._label.setWordWrap(True)
        layout.addWidget(self._label, 1)

        self._close_btn = QPushButton("")
        self._close_btn.setProperty("variant", "ghost")
        self._close_btn.setFixedSize(24, 24)
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.clicked.connect(self.hide)
        layout.addWidget(self._close_btn)

    def show_message(self, message: str, level: str = "info") -> None:
        self._level = level
        self._label.setText(message)
        self._apply_style()
        self.setVisible(True)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._apply_style()

    def _apply_style(self) -> None:
        if self._palette is None:
            return
        t = self._palette
        colors = {
            "info": (t.accent_soft, t.accent, t.border),
            "success": (t.success_bg, t.success, t.border),
            "warning": (t.warning_bg, t.warning, t.border),
            "error": (t.error_bg, t.error, t.border),
        }
        bg, fg, border = colors.get(self._level, colors["info"])
        self.setStyleSheet(
            f"NotificationBanner {{ background-color: {bg}; border: 1px solid {border}; border-radius: 8px; }}"
        )
        self._label.setStyleSheet(f"color: {fg}; font-size: 12px; font-weight: 500; background: transparent;")
        self._close_btn.setIcon(get_ui_icon("cancel", fg, 12))
