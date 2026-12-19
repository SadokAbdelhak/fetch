"""Vector QPainter icons for all 6 supported platforms and monochrome UI controls."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

from src.core.models import PlatformId


def _new_pixmap(size: int, dpr: int = 2) -> tuple[QPixmap, QPainter, int]:
    px = size * dpr
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(dpr)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    return pm, painter, size


@lru_cache(maxsize=64)
def get_app_logo_pixmap(accent_hex: str, size: int = 28) -> QPixmap:
    pm, p, s = _new_pixmap(size)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(accent_hex))
    p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.24, s * 0.24)

    # Subtle minimal waveform/play glyph
    p.setBrush(QColor("#FFFFFF"))
    path = QPainterPath()
    path.moveTo(s * 0.39, s * 0.30)
    path.lineTo(s * 0.39, s * 0.70)
    path.lineTo(s * 0.71, s * 0.50)
    path.closeSubpath()
    p.drawPath(path)
    p.end()
    return pm


@lru_cache(maxsize=64)
def get_platform_pixmap(platform: PlatformId, size: int = 32, dark_surface: bool = False) -> QPixmap:
    """Draw a crisp, recognizable icon for each supported platform."""
    pm, p, s = _new_pixmap(size)
    p.setPen(Qt.PenStyle.NoPen)

    if platform == PlatformId.YOUTUBE:
        # Rounded red badge + white play triangle
        p.setBrush(QColor("#FF0000"))
        p.drawRoundedRect(QRectF(1, s * 0.14, s - 2, s * 0.72), s * 0.20, s * 0.20)
        p.setBrush(QColor("#FFFFFF"))
        tri = QPainterPath()
        tri.moveTo(s * 0.41, s * 0.34)
        tri.lineTo(s * 0.41, s * 0.66)
        tri.lineTo(s * 0.67, s * 0.50)
        tri.closeSubpath()
        p.drawPath(tri)

    elif platform == PlatformId.TIKTOK:
        p.setBrush(QColor("#111114"))
        p.setPen(QPen(QColor("#2E323D" if dark_surface else "#111114"), 1))
        p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.24, s * 0.24)

        def draw_note(dx: float, dy: float, color: str) -> None:
            pen = QPen(QColor(color), max(1.8, s * 0.10), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            # Stem + upper flag + lower hook
            path = QPainterPath()
            path.moveTo(s * 0.55 + dx, s * 0.24 + dy)
            path.lineTo(s * 0.55 + dx, s * 0.64 + dy)
            path.arcTo(QRectF(s * 0.31 + dx, s * 0.52 + dy, s * 0.24, s * 0.24), 0, -250)
            p.drawPath(path)
            flag = QPainterPath()
            flag.moveTo(s * 0.55 + dx, s * 0.24 + dy)
            flag.quadTo(s * 0.58 + dx, s * 0.38 + dy, s * 0.72 + dx, s * 0.39 + dy)
            p.drawPath(flag)

        draw_note(-s * 0.035, -s * 0.025, "#25F4EE")
        draw_note(s * 0.035, s * 0.025, "#FE2C55")
        draw_note(0.0, 0.0, "#FFFFFF")

    elif platform == PlatformId.INSTAGRAM:
        grad = QLinearGradient(0, s, s, 0)
        grad.setColorAt(0.0, QColor("#F58529"))
        grad.setColorAt(0.45, QColor("#DD2A7B"))
        grad.setColorAt(1.0, QColor("#8134AF"))
        p.setBrush(grad)
        p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.26, s * 0.26)

        pen = QPen(QColor("#FFFFFF"), max(1.6, s * 0.075))
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        inset = s * 0.22
        p.drawRoundedRect(QRectF(inset, inset, s - 2 * inset, s - 2 * inset), s * 0.16, s * 0.16)
        p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.14, s * 0.14)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QPointF(s * 0.67, s * 0.33), s * 0.045, s * 0.045)

    elif platform == PlatformId.TWITTER:
        p.setBrush(QColor("#0F1419"))
        p.setPen(QPen(QColor("#2E3440" if dark_surface else "#0F1419"), 1))
        p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.24, s * 0.24)

        # Clean X mark
        pen = QPen(QColor("#FFFFFF"), max(1.8, s * 0.085), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(s * 0.29, s * 0.27), QPointF(s * 0.65, s * 0.73))
        p.drawLine(QPointF(s * 0.35, s * 0.27), QPointF(s * 0.71, s * 0.73))
        p.drawLine(QPointF(s * 0.69, s * 0.27), QPointF(s * 0.29, s * 0.73))

    elif platform == PlatformId.FACEBOOK:
        p.setBrush(QColor("#1877F2"))
        p.drawEllipse(QRectF(1, 1, s - 2, s - 2))
        p.setPen(QColor("#FFFFFF"))
        font = QFont("Segoe UI", int(s * 0.58), QFont.Weight.Bold)
        p.setFont(font)
        p.drawText(QRectF(0, s * 0.06, s, s), Qt.AlignmentFlag.AlignCenter, "f")

    elif platform == PlatformId.REDDIT:
        p.setBrush(QColor("#FF4500"))
        p.drawEllipse(QRectF(1, 1, s - 2, s - 2))
        # Snoo silhouette
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QPointF(s * 0.50, s * 0.57), s * 0.26, s * 0.19)
        # Ears
        p.drawEllipse(QPointF(s * 0.23, s * 0.50), s * 0.065, s * 0.065)
        p.drawEllipse(QPointF(s * 0.77, s * 0.50), s * 0.065, s * 0.065)
        # Antenna
        p.setPen(QPen(QColor("#FFFFFF"), max(1.4, s * 0.06), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(s * 0.50, s * 0.38), QPointF(s * 0.56, s * 0.24))
        p.drawLine(QPointF(s * 0.56, s * 0.24), QPointF(s * 0.67, s * 0.27))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(s * 0.69, s * 0.27), s * 0.055, s * 0.055)
        # Eyes
        p.setBrush(QColor("#FF4500"))
        p.drawEllipse(QPointF(s * 0.40, s * 0.55), s * 0.045, s * 0.045)
        p.drawEllipse(QPointF(s * 0.60, s * 0.55), s * 0.045, s * 0.045)

    p.end()
    return pm


def get_platform_icon(platform: PlatformId, size: int = 32, dark_surface: bool = False) -> QIcon:
    return QIcon(get_platform_pixmap(platform, size, dark_surface))


@lru_cache(maxsize=128)
def get_ui_icon(name: str, color_hex: str, size: int = 16) -> QIcon:
    """Draw a clean, thin-stroke monochrome UI icon."""
    pm, p, s = _new_pixmap(size)
    pen = QPen(QColor(color_hex), max(1.4, s * 0.10), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if name == "back":
        p.drawLine(QPointF(s * 0.68, s * 0.22), QPointF(s * 0.34, s * 0.50))
        p.drawLine(QPointF(s * 0.34, s * 0.50), QPointF(s * 0.68, s * 0.78))
    elif name == "settings":
        p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.16, s * 0.16)
        import math

        for deg in range(0, 360, 45):
            rad = math.radians(deg)
            p.drawLine(
                QPointF(s * 0.5 + math.cos(rad) * s * 0.25, s * 0.5 + math.sin(rad) * s * 0.25),
                QPointF(s * 0.5 + math.cos(rad) * s * 0.36, s * 0.5 + math.sin(rad) * s * 0.36),
            )
    elif name == "history":
        p.drawArc(QRectF(s * 0.18, s * 0.18, s * 0.64, s * 0.64), 45 * 16, 270 * 16)
        p.drawLine(QPointF(s * 0.50, s * 0.32), QPointF(s * 0.50, s * 0.52))
        p.drawLine(QPointF(s * 0.50, s * 0.52), QPointF(s * 0.64, s * 0.58))
    elif name == "paste":
        p.drawRoundedRect(QRectF(s * 0.24, s * 0.22, s * 0.52, s * 0.64), 2, 2)
        p.drawLine(QPointF(s * 0.38, s * 0.16), QPointF(s * 0.62, s * 0.16))
        p.drawLine(QPointF(s * 0.36, s * 0.45), QPointF(s * 0.64, s * 0.45))
        p.drawLine(QPointF(s * 0.36, s * 0.62), QPointF(s * 0.58, s * 0.62))
    elif name == "analyze":
        p.drawEllipse(QPointF(s * 0.43, s * 0.43), s * 0.24, s * 0.24)
        p.drawLine(QPointF(s * 0.61, s * 0.61), QPointF(s * 0.82, s * 0.82))
    elif name == "download":
        p.drawLine(QPointF(s * 0.50, s * 0.18), QPointF(s * 0.50, s * 0.66))
        p.drawLine(QPointF(s * 0.30, s * 0.48), QPointF(s * 0.50, s * 0.68))
        p.drawLine(QPointF(s * 0.70, s * 0.48), QPointF(s * 0.50, s * 0.68))
        p.drawLine(QPointF(s * 0.20, s * 0.82), QPointF(s * 0.80, s * 0.82))
    elif name == "cancel":
        p.drawLine(QPointF(s * 0.26, s * 0.26), QPointF(s * 0.74, s * 0.74))
        p.drawLine(QPointF(s * 0.74, s * 0.26), QPointF(s * 0.26, s * 0.74))
    elif name == "folder":
        poly = QPainterPath()
        poly.moveTo(s * 0.14, s * 0.25)
        poly.lineTo(s * 0.42, s * 0.25)
        poly.lineTo(s * 0.50, s * 0.34)
        poly.lineTo(s * 0.86, s * 0.34)
        poly.lineTo(s * 0.86, s * 0.78)
        poly.lineTo(s * 0.14, s * 0.78)
        poly.closeSubpath()
        p.drawPath(poly)
    elif name == "open_file":
        p.drawRoundedRect(QRectF(s * 0.16, s * 0.16, s * 0.68, s * 0.68), 3, 3)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color_hex))
        tri = QPainterPath()
        tri.moveTo(s * 0.42, s * 0.33)
        tri.lineTo(s * 0.42, s * 0.67)
        tri.lineTo(s * 0.68, s * 0.50)
        tri.closeSubpath()
        p.drawPath(tri)
    elif name == "trash":
        p.drawLine(QPointF(s * 0.22, s * 0.28), QPointF(s * 0.78, s * 0.28))
        p.drawLine(QPointF(s * 0.38, s * 0.18), QPointF(s * 0.62, s * 0.18))
        p.drawRoundedRect(QRectF(s * 0.28, s * 0.28, s * 0.44, s * 0.54), 2, 2)
    elif name == "check":
        p.drawLine(QPointF(s * 0.22, s * 0.54), QPointF(s * 0.42, s * 0.74))
        p.drawLine(QPointF(s * 0.42, s * 0.74), QPointF(s * 0.80, s * 0.30))
    elif name == "refresh":
        p.drawArc(QRectF(s * 0.20, s * 0.20, s * 0.60, s * 0.60), 30 * 16, 280 * 16)
        p.drawLine(QPointF(s * 0.74, s * 0.20), QPointF(s * 0.76, s * 0.38))
        p.drawLine(QPointF(s * 0.76, s * 0.38), QPointF(s * 0.58, s * 0.38))
    elif name == "chevron_down":
        p.drawLine(QPointF(s * 0.26, s * 0.38), QPointF(s * 0.50, s * 0.62))
        p.drawLine(QPointF(s * 0.50, s * 0.62), QPointF(s * 0.74, s * 0.38))
    elif name == "chevron_up":
        p.drawLine(QPointF(s * 0.26, s * 0.62), QPointF(s * 0.50, s * 0.38))
        p.drawLine(QPointF(s * 0.50, s * 0.38), QPointF(s * 0.74, s * 0.62))
    elif name == "home":
        poly = QPainterPath()
        poly.moveTo(s * 0.16, s * 0.48)
        poly.lineTo(s * 0.50, s * 0.18)
        poly.lineTo(s * 0.84, s * 0.48)
        p.drawPath(poly)
        p.drawRoundedRect(QRectF(s * 0.25, s * 0.46, s * 0.50, s * 0.36), 2, 2)
    elif name == "queue":
        p.drawLine(QPointF(s * 0.20, s * 0.30), QPointF(s * 0.80, s * 0.30))
        p.drawLine(QPointF(s * 0.20, s * 0.52), QPointF(s * 0.80, s * 0.52))
        p.drawLine(QPointF(s * 0.20, s * 0.74), QPointF(s * 0.62, s * 0.74))
    elif name == "batch":
        p.drawRoundedRect(QRectF(s * 0.18, s * 0.22, s * 0.50, s * 0.50), 2, 2)
        p.drawLine(QPointF(s * 0.34, s * 0.82), QPointF(s * 0.82, s * 0.82))
        p.drawLine(QPointF(s * 0.82, s * 0.34), QPointF(s * 0.82, s * 0.82))
    elif name == "link":
        p.drawRoundedRect(QRectF(s * 0.16, s * 0.36, s * 0.42, s * 0.28), 3, 3)
        p.drawRoundedRect(QRectF(s * 0.42, s * 0.36, s * 0.42, s * 0.28), 3, 3)
    elif name == "convert":
        p.drawArc(QRectF(s * 0.20, s * 0.20, s * 0.60, s * 0.60), 20 * 16, 140 * 16)
        p.drawArc(QRectF(s * 0.20, s * 0.20, s * 0.60, s * 0.60), 200 * 16, 140 * 16)
        p.drawLine(QPointF(s * 0.72, s * 0.24), QPointF(s * 0.76, s * 0.40))
        p.drawLine(QPointF(s * 0.28, s * 0.76), QPointF(s * 0.24, s * 0.60))
    elif name == "inspect":
        p.drawRoundedRect(QRectF(s * 0.20, s * 0.16, s * 0.60, s * 0.68), 3, 3)
        p.drawLine(QPointF(s * 0.50, s * 0.44), QPointF(s * 0.50, s * 0.68))
        p.drawPoint(QPointF(s * 0.50, s * 0.32))
    elif name == "thumbnail":
        p.drawRoundedRect(QRectF(s * 0.16, s * 0.22, s * 0.68, s * 0.56), 3, 3)
        p.drawEllipse(QPointF(s * 0.36, s * 0.40), s * 0.06, s * 0.06)
        p.drawLine(QPointF(s * 0.22, s * 0.72), QPointF(s * 0.46, s * 0.52))
        p.drawLine(QPointF(s * 0.46, s * 0.52), QPointF(s * 0.76, s * 0.72))
    elif name == "trim":
        p.drawEllipse(QPointF(s * 0.30, s * 0.72), s * 0.12, s * 0.12)
        p.drawEllipse(QPointF(s * 0.70, s * 0.72), s * 0.12, s * 0.12)
        p.drawLine(QPointF(s * 0.36, s * 0.60), QPointF(s * 0.70, s * 0.22))
        p.drawLine(QPointF(s * 0.64, s * 0.60), QPointF(s * 0.30, s * 0.22))
    elif name == "compress":
        p.drawLine(QPointF(s * 0.22, s * 0.22), QPointF(s * 0.44, s * 0.44))
        p.drawLine(QPointF(s * 0.78, s * 0.78), QPointF(s * 0.56, s * 0.56))
        p.drawLine(QPointF(s * 0.44, s * 0.26), QPointF(s * 0.44, s * 0.44))
        p.drawLine(QPointF(s * 0.26, s * 0.44), QPointF(s * 0.44, s * 0.44))
        p.drawLine(QPointF(s * 0.56, s * 0.74), QPointF(s * 0.56, s * 0.56))
        p.drawLine(QPointF(s * 0.74, s * 0.56), QPointF(s * 0.56, s * 0.56))
    elif name == "duplicate":
        p.drawRoundedRect(QRectF(s * 0.18, s * 0.18, s * 0.46, s * 0.46), 2, 2)
        p.drawRoundedRect(QRectF(s * 0.36, s * 0.36, s * 0.46, s * 0.46), 2, 2)
    elif name == "bell":
        p.drawArc(QRectF(s * 0.26, s * 0.20, s * 0.48, s * 0.52), 0, 180 * 16)
        p.drawLine(QPointF(s * 0.20, s * 0.68), QPointF(s * 0.80, s * 0.68))
        p.drawLine(QPointF(s * 0.26, s * 0.46), QPointF(s * 0.24, s * 0.68))
        p.drawLine(QPointF(s * 0.74, s * 0.46), QPointF(s * 0.76, s * 0.68))
        p.drawArc(QRectF(s * 0.40, s * 0.68, s * 0.20, s * 0.14), 180 * 16, 180 * 16)
    elif name == "pause":
        p.drawLine(QPointF(s * 0.36, s * 0.24), QPointF(s * 0.36, s * 0.76))
        p.drawLine(QPointF(s * 0.64, s * 0.24), QPointF(s * 0.64, s * 0.76))
    elif name == "play":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color_hex))
        tri = QPainterPath()
        tri.moveTo(s * 0.34, s * 0.24)
        tri.lineTo(s * 0.34, s * 0.76)
        tri.lineTo(s * 0.74, s * 0.50)
        tri.closeSubpath()
        p.drawPath(tri)
    elif name == "up":
        p.drawLine(QPointF(s * 0.50, s * 0.76), QPointF(s * 0.50, s * 0.24))
        p.drawLine(QPointF(s * 0.30, s * 0.44), QPointF(s * 0.50, s * 0.24))
        p.drawLine(QPointF(s * 0.70, s * 0.44), QPointF(s * 0.50, s * 0.24))
    elif name == "down":
        p.drawLine(QPointF(s * 0.50, s * 0.24), QPointF(s * 0.50, s * 0.76))
        p.drawLine(QPointF(s * 0.30, s * 0.56), QPointF(s * 0.50, s * 0.76))
        p.drawLine(QPointF(s * 0.70, s * 0.56), QPointF(s * 0.50, s * 0.76))
    elif name == "copy":
        p.drawRoundedRect(QRectF(s * 0.32, s * 0.32, s * 0.48, s * 0.52), 2, 2)
        p.drawLine(QPointF(s * 0.20, s * 0.62), QPointF(s * 0.20, s * 0.20))
        p.drawLine(QPointF(s * 0.20, s * 0.20), QPointF(s * 0.62, s * 0.20))
    elif name == "palette":
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.32, s * 0.32)
        p.drawEllipse(QPointF(s * 0.38, s * 0.42), s * 0.05, s * 0.05)
        p.drawEllipse(QPointF(s * 0.54, s * 0.36), s * 0.05, s * 0.05)
        p.drawEllipse(QPointF(s * 0.62, s * 0.52), s * 0.05, s * 0.05)
    elif name == "storage":
        p.drawRoundedRect(QRectF(s * 0.18, s * 0.22, s * 0.64, s * 0.24), 2, 2)
        p.drawRoundedRect(QRectF(s * 0.18, s * 0.54, s * 0.64, s * 0.24), 2, 2)
        p.drawPoint(QPointF(s * 0.30, s * 0.34))
        p.drawPoint(QPointF(s * 0.30, s * 0.66))
    elif name == "sync":
        p.drawArc(QRectF(s * 0.18, s * 0.18, s * 0.64, s * 0.64), 30 * 16, 130 * 16)
        p.drawArc(QRectF(s * 0.18, s * 0.18, s * 0.64, s * 0.64), 210 * 16, 130 * 16)
        p.drawLine(QPointF(s * 0.72, s * 0.22), QPointF(s * 0.77, s * 0.40))
        p.drawLine(QPointF(s * 0.77, s * 0.40), QPointF(s * 0.60, s * 0.39))
        p.drawLine(QPointF(s * 0.28, s * 0.78), QPointF(s * 0.23, s * 0.60))
        p.drawLine(QPointF(s * 0.23, s * 0.60), QPointF(s * 0.40, s * 0.61))

    p.end()
    return QIcon(pm)
