"""Theme definitions, semantic color tokens, and QSS stylesheet builder."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from src.config import get_cache_dir


@dataclass(frozen=True)
class ThemePalette:
    id: str
    name: str
    subtitle: str
    is_dark: bool

    bg_app: str
    bg_surface: str
    bg_card: str
    bg_elevated: str
    bg_hover: str
    bg_input: str

    border: str
    border_strong: str

    text_primary: str
    text_secondary: str
    text_muted: str

    accent: str
    accent_hover: str
    accent_text: str
    accent_soft: str

    success: str
    success_bg: str
    warning: str
    warning_bg: str
    error: str
    error_bg: str


THEMES: dict[str, ThemePalette] = {
    "claude": ThemePalette(
        id="claude",
        name="Claude-inspired",
        subtitle="Warm off-white with muted terracotta accents",
        is_dark=False,
        bg_app="#FAF8F5",
        bg_surface="#F3EFE8",
        bg_card="#FFFDF9",
        bg_elevated="#EFEAE0",
        bg_hover="#EAE3D7",
        bg_input="#FFFFFF",
        border="#E5DFD3",
        border_strong="#D4CCC0",
        text_primary="#1F1E1C",
        text_secondary="#5B5750",
        text_muted="#8C857B",
        accent="#C96442",
        accent_hover="#B45434",
        accent_text="#FFFFFF",
        accent_soft="#F5E5DE",
        success="#2E7D5B",
        success_bg="#E6F3EC",
        warning="#B4691E",
        warning_bg="#F8EDE0",
        error="#C2413B",
        error_bg="#F9E7E6",
    ),
    "classy": ThemePalette(
        id="classy",
        name="Classy",
        subtitle="Refined warm grays and understated bronze",
        is_dark=False,
        bg_app="#F3F1ED",
        bg_surface="#EAE6DF",
        bg_card="#FFFFFF",
        bg_elevated="#E4DFD6",
        bg_hover="#DDD7CC",
        bg_input="#FAF9F7",
        border="#DBD5CA",
        border_strong="#C7BFB2",
        text_primary="#22201D",
        text_secondary="#5A554D",
        text_muted="#8A8378",
        accent="#78624D",
        accent_hover="#63503E",
        accent_text="#FFFFFF",
        accent_soft="#EDE7E0",
        success="#2F7356",
        success_bg="#E7F1EC",
        warning="#A66A24",
        warning_bg="#F5ECDF",
        error="#B5443E",
        error_bg="#F6E8E7",
    ),
    "minimal": ThemePalette(
        id="minimal",
        name="Minimal",
        subtitle="Crisp white canvas with hairline borders",
        is_dark=False,
        bg_app="#FFFFFF",
        bg_surface="#F9FAFB",
        bg_card="#FFFFFF",
        bg_elevated="#F3F4F6",
        bg_hover="#ECEEF1",
        bg_input="#FFFFFF",
        border="#E5E7EB",
        border_strong="#D1D5DB",
        text_primary="#111827",
        text_secondary="#4B5563",
        text_muted="#9CA3AF",
        accent="#18181B",
        accent_hover="#2E2E33",
        accent_text="#FFFFFF",
        accent_soft="#F1F2F4",
        success="#15803D",
        success_bg="#ECFDF3",
        warning="#B45309",
        warning_bg="#FFFBEB",
        error="#DC2626",
        error_bg="#FEF2F2",
    ),
    "dark": ThemePalette(
        id="dark",
        name="Dark",
        subtitle="Deep charcoal with subtle contrast",
        is_dark=True,
        bg_app="#151619",
        bg_surface="#1B1D22",
        bg_card="#1E2026",
        bg_elevated="#252830",
        bg_hover="#2C303A",
        bg_input="#181A1F",
        border="#2B2F39",
        border_strong="#3B404E",
        text_primary="#ECEEF2",
        text_secondary="#A1A7B5",
        text_muted="#6E7484",
        accent="#6B7FE3",
        accent_hover="#5A6ED4",
        accent_text="#FFFFFF",
        accent_soft="#262B47",
        success="#34D399",
        success_bg="#142C24",
        warning="#FBBF24",
        warning_bg="#2B2413",
        error="#F87171",
        error_bg="#2E181A",
    ),
    "midnight": ThemePalette(
        id="midnight",
        name="Midnight",
        subtitle="Near-black navy with cool understated accents",
        is_dark=True,
        bg_app="#0B0E14",
        bg_surface="#101520",
        bg_card="#121825",
        bg_elevated="#182032",
        bg_hover="#1F2940",
        bg_input="#0E131E",
        border="#1E273B",
        border_strong="#2C3854",
        text_primary="#EAF0FA",
        text_secondary="#97A4BC",
        text_muted="#606F89",
        accent="#4F8BFF",
        accent_hover="#3A77EB",
        accent_text="#FFFFFF",
        accent_soft="#172745",
        success="#34D399",
        success_bg="#0E2620",
        warning="#FBBF24",
        warning_bg="#272010",
        error="#FB7185",
        error_bg="#2A141D",
    ),
}


def get_theme(theme_id: str) -> ThemePalette:
    return THEMES.get(theme_id, THEMES["claude"])


def _ensure_qss_control_icons(t: ThemePalette) -> dict[str, str]:
    """Generate crisp theme-colored PNG arrows & checkmarks for Qt QSS subcontrols."""
    sig = f"{t.id}_{t.text_secondary.strip('#')}_{t.accent_text.strip('#')}"
    out_dir = get_cache_dir() / "qss_icons" / sig
    out_dir.mkdir(parents=True, exist_ok=True)

    paths: dict[str, str] = {}
    specs = {
        "up": (t.text_secondary, 24),
        "down": (t.text_secondary, 24),
        "check": (t.accent_text, 24),
    }

    for kind, (color_hex, s) in specs.items():
        target = out_dir / f"{kind}.png"
        if not target.exists():
            img = QImage(s, s, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            pen = QPen(
                QColor(color_hex),
                2.6,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            if kind == "up":
                p.drawLine(QPointF(s * 0.24, s * 0.64), QPointF(s * 0.50, s * 0.34))
                p.drawLine(QPointF(s * 0.50, s * 0.34), QPointF(s * 0.76, s * 0.64))
            elif kind == "down":
                p.drawLine(QPointF(s * 0.24, s * 0.36), QPointF(s * 0.50, s * 0.66))
                p.drawLine(QPointF(s * 0.50, s * 0.66), QPointF(s * 0.76, s * 0.36))
            else:  # check
                p.drawLine(QPointF(s * 0.22, s * 0.52), QPointF(s * 0.43, s * 0.73))
                p.drawLine(QPointF(s * 0.43, s * 0.73), QPointF(s * 0.78, s * 0.28))
            p.end()
            img.save(str(target), "PNG")
        paths[kind] = target.resolve().as_posix()

    return paths


def build_stylesheet(t: ThemePalette) -> str:
    """Generate a cohesive QSS stylesheet for all screens and widgets."""
    icons = _ensure_qss_control_icons(t)
    return f"""
    QMainWindow, QWidget#AppRoot, QScrollArea, QWidget#ScrollContent {{
        background-color: {t.bg_app};
        color: {t.text_primary};
        font-family: "Segoe UI", "Inter", -apple-system, sans-serif;
        font-size: 13px;
    }}

    QScrollArea {{
        border: none;
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {t.border_strong};
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {t.text_muted};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}

    QLabel {{
        color: {t.text_primary};
        background: transparent;
    }}
    QLabel[role="title"] {{
        font-size: 20px;
        font-weight: 600;
        color: {t.text_primary};
    }}
    QLabel[role="heading"] {{
        font-size: 15px;
        font-weight: 600;
        color: {t.text_primary};
    }}
    QLabel[role="subtitle"] {{
        font-size: 13px;
        color: {t.text_secondary};
    }}
    QLabel[role="muted"] {{
        font-size: 12px;
        color: {t.text_muted};
    }}
    QLabel[role="badge"] {{
        background-color: {t.bg_elevated};
        color: {t.text_secondary};
        border: 1px solid {t.border};
        border-radius: 6px;
        padding: 3px 8px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel[role="accent-badge"] {{
        background-color: {t.accent_soft};
        color: {t.accent};
        border: 1px solid {t.border};
        border-radius: 6px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: 600;
    }}

    QFrame[card="true"] {{
        background-color: {t.bg_card};
        border: 1px solid {t.border};
        border-radius: 10px;
    }}
    QFrame[surface="true"] {{
        background-color: {t.bg_surface};
        border: 1px solid {t.border};
        border-radius: 8px;
    }}
    QFrame[separator="true"] {{
        background-color: {t.border};
        max-height: 1px;
        min-height: 1px;
        border: none;
    }}

    QPushButton#PlatformTile {{
        background-color: {t.bg_card};
        border: 1px solid {t.border};
        border-radius: 10px;
        text-align: left;
        padding: 16px;
    }}
    QPushButton#PlatformTile:hover {{
        background-color: {t.bg_surface};
        border-color: {t.border_strong};
    }}
    QPushButton#PlatformTile:pressed {{
        background-color: {t.bg_elevated};
    }}

    QPushButton {{
        background-color: {t.bg_elevated};
        color: {t.text_primary};
        border: 1px solid {t.border};
        border-radius: 7px;
        padding: 7px 14px;
        font-size: 13px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        background-color: {t.bg_hover};
        border-color: {t.border_strong};
    }}
    QPushButton:pressed {{
        background-color: {t.bg_surface};
    }}
    QPushButton:disabled {{
        color: {t.text_muted};
        background-color: {t.bg_surface};
        border-color: {t.border};
    }}

    QPushButton[variant="primary"] {{
        background-color: {t.accent};
        color: {t.accent_text};
        border: 1px solid {t.accent};
        font-weight: 600;
    }}
    QPushButton[variant="primary"]:hover {{
        background-color: {t.accent_hover};
        border-color: {t.accent_hover};
    }}
    QPushButton[variant="primary"]:disabled {{
        background-color: {t.bg_elevated};
        color: {t.text_muted};
        border-color: {t.border};
    }}

    QPushButton[variant="ghost"] {{
        background-color: transparent;
        border: 1px solid transparent;
        color: {t.text_secondary};
        padding: 6px 10px;
    }}
    QPushButton[variant="ghost"]:hover {{
        background-color: {t.bg_elevated};
        color: {t.text_primary};
        border-color: {t.border};
    }}

    QPushButton[variant="danger"] {{
        background-color: {t.error_bg};
        color: {t.error};
        border: 1px solid {t.border};
    }}
    QPushButton[variant="danger"]:hover {{
        background-color: {t.error};
        color: #FFFFFF;
        border-color: {t.error};
    }}

    QPushButton[segmented="true"] {{
        background-color: {t.bg_surface};
        color: {t.text_secondary};
        border: 1px solid {t.border};
        border-radius: 6px;
        padding: 6px 14px;
        font-weight: 500;
    }}
    QPushButton[segmented="true"]:checked {{
        background-color: {t.accent};
        color: {t.accent_text};
        border-color: {t.accent};
        font-weight: 600;
    }}

    QLineEdit {{
        background-color: {t.bg_input};
        color: {t.text_primary};
        border: 1px solid {t.border};
        border-radius: 7px;
        padding: 8px 12px;
        font-size: 13px;
        selection-background-color: {t.accent};
    }}
    QLineEdit:focus {{
        border: 1px solid {t.accent};
    }}

    QComboBox {{
        background-color: {t.bg_input};
        color: {t.text_primary};
        border: 1px solid {t.border};
        border-radius: 7px;
        padding: 6px 28px 6px 10px;
        min-height: 20px;
        font-size: 13px;
    }}
    QComboBox:hover {{
        border-color: {t.border_strong};
    }}
    QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: 24px;
        border: none;
        background: transparent;
    }}
    QComboBox::down-arrow {{
        image: url("{icons['down']}");
        width: 11px;
        height: 11px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {t.bg_card};
        color: {t.text_primary};
        border: 1px solid {t.border_strong};
        selection-background-color: {t.accent_soft};
        selection-color: {t.text_primary};
        outline: none;
        padding: 4px;
    }}

    QPlainTextEdit {{
        background-color: {t.bg_surface};
        color: {t.text_secondary};
        border: 1px solid {t.border};
        border-radius: 7px;
        padding: 8px;
        font-size: 12px;
    }}

    QProgressBar {{
        background-color: {t.bg_elevated};
        border: 1px solid {t.border};
        border-radius: 4px;
        max-height: 8px;
        min-height: 8px;
        text-align: center;
    }}
    QProgressBar::chunk {{
        background-color: {t.accent};
        border-radius: 3px;
    }}

    QCheckBox {{
        color: {t.text_primary};
        spacing: 8px;
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 4px;
        border: 1px solid {t.border_strong};
        background-color: {t.bg_input};
    }}
    QCheckBox::indicator:checked {{
        background-color: {t.accent};
        border-color: {t.accent};
        image: url("{icons['check']}");
    }}

    /* Sidebar */
    QFrame#Sidebar {{
        background-color: {t.bg_surface};
        border-right: 1px solid {t.border};
    }}
    QLabel#SidebarSection {{
        color: {t.text_muted};
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 0.8px;
        padding: 8px 10px 3px 10px;
    }}
    QPushButton[nav="true"] {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 7px;
        color: {t.text_secondary};
        text-align: left;
        padding: 7px 10px;
        font-size: 12.5px;
        font-weight: 500;
    }}
    QPushButton[nav="true"]:hover {{
        background-color: {t.bg_hover};
        color: {t.text_primary};
    }}
    QPushButton[nav="true"][active="true"] {{
        background-color: {t.accent_soft};
        color: {t.accent};
        border: 1px solid {t.border};
        font-weight: 600;
    }}

    /* Drop Zone */
    QFrame[dropzone="true"] {{
        background-color: {t.bg_surface};
        border: 1.5px dashed {t.border_strong};
        border-radius: 10px;
    }}
    QFrame[dropzone="true"][dragover="true"] {{
        background-color: {t.accent_soft};
        border: 1.5px dashed {t.accent};
    }}

    /* Inputs & Sliders */
    QSpinBox, QDoubleSpinBox {{
        background-color: {t.bg_input};
        color: {t.text_primary};
        border: 1px solid {t.border};
        border-radius: 7px;
        padding: 5px 26px 5px 10px;
        min-height: 22px;
        font-size: 13px;
    }}
    QSpinBox:hover, QDoubleSpinBox:hover, QSpinBox:focus, QDoubleSpinBox:focus {{
        border-color: {t.border_strong};
    }}
    QSpinBox::up-button, QDoubleSpinBox::up-button {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: 22px;
        border: none;
        border-left: 1px solid {t.border};
        border-top-right-radius: 7px;
        background-color: {t.bg_surface};
    }}
    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover {{
        background-color: {t.bg_hover};
    }}
    QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-origin: border;
        subcontrol-position: bottom right;
        width: 22px;
        border: none;
        border-left: 1px solid {t.border};
        border-top: 1px solid {t.border};
        border-bottom-right-radius: 7px;
        background-color: {t.bg_surface};
    }}
    QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
        background-color: {t.bg_hover};
    }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
        image: url("{icons['up']}");
        width: 10px;
        height: 10px;
    }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
        image: url("{icons['down']}");
        width: 10px;
        height: 10px;
    }}
    QSlider::groove:horizontal {{
        background: {t.bg_elevated};
        border: 1px solid {t.border};
        height: 6px;
        border-radius: 3px;
    }}
    QSlider::sub-page:horizontal {{
        background: {t.accent};
        border-radius: 3px;
    }}
    QSlider::handle:horizontal {{
        background: {t.accent};
        border: 2px solid {t.bg_card};
        width: 14px;
        height: 14px;
        margin: -5px 0;
        border-radius: 7px;
    }}
    """
