"""Thumbnail pixmap helpers and expandable description widget."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from src.ui.icons import get_ui_icon
from src.ui.themes import ThemePalette


def rounded_cover_pixmap(
    raw_bytes: bytes,
    width: int,
    height: int,
    radius: int = 8,
    bg_hex: str = "#1E2026",
) -> QPixmap | None:
    src = QPixmap()
    if not src.loadFromData(raw_bytes) or src.isNull():
        return None

    scaled = src.scaled(
        width,
        height,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    x_off = max(0, (scaled.width() - width) // 2)
    y_off = max(0, (scaled.height() - height) // 2)
    cropped = scaled.copy(x_off, y_off, width, height)

    out = QPixmap(width, height)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    path = QPainterPath()
    path.addRoundedRect(0, 0, width, height, radius, radius)
    p.setClipPath(path)
    p.fillRect(0, 0, width, height, QColor(bg_hex))
    p.drawPixmap(0, 0, cropped)
    p.end()
    return out


def placeholder_pixmap(width: int, height: int, bg_hex: str, border_hex: str, radius: int = 8) -> QPixmap:
    out = QPixmap(width, height)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setBrush(QColor(bg_hex))
    p.setPen(QColor(border_hex))
    p.drawRoundedRect(0, 0, width - 1, height - 1, radius, radius)
    p.end()
    return out


class ExpandableDescription(QWidget):
    """Collapsible description / caption viewer."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._expanded = False
        self._has_text = False
        self._icon_color = "#6E7484"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._toggle_btn = QPushButton("Show description")
        self._toggle_btn.setProperty("variant", "ghost")
        self._toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle_btn.setFixedHeight(28)
        self._toggle_btn.clicked.connect(self.toggle)
        layout.addWidget(self._toggle_btn, 0, Qt.AlignmentFlag.AlignLeft)

        self._text_box = QPlainTextEdit()
        self._text_box.setReadOnly(True)
        self._text_box.setFixedHeight(104)
        self._text_box.setVisible(False)
        layout.addWidget(self._text_box)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._icon_color = palette.text_secondary
        self._refresh_button_icon()

    def set_description(self, text: str) -> None:
        cleaned = (text or "").strip()
        self._expanded = False
        self._text_box.setVisible(False)
        if cleaned:
            self._has_text = True
            self._text_box.setPlainText(cleaned)
            self._toggle_btn.setEnabled(True)
            self._toggle_btn.setText("Show description")
        else:
            self._has_text = False
            self._text_box.setPlainText("")
            self._toggle_btn.setEnabled(False)
            self._toggle_btn.setText("No description")
        self._refresh_button_icon()

    def toggle(self) -> None:
        if not self._has_text:
            return
        self._expanded = not self._expanded
        self._text_box.setVisible(self._expanded)
        self._toggle_btn.setText("Hide description" if self._expanded else "Show description")
        self._refresh_button_icon()

    def _refresh_button_icon(self) -> None:
        icon_name = "chevron_up" if self._expanded else "chevron_down"
        self._toggle_btn.setIcon(get_ui_icon(icon_name, self._icon_color, 13))
