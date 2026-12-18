"""Modern dark-theme color tokens, typography, and spacing constants."""

from __future__ import annotations

import platform


class Palette:
    # Surfaces
    BG_APP = "#0C0D12"
    BG_CARD = "#14161F"
    BG_ELEVATED = "#1B1E2A"
    BG_INPUT = "#181B26"
    BG_HOVER = "#232738"

    # Borders
    BORDER_SUBTLE = "#242838"
    BORDER_FOCUS = "#6366F1"

    # Text
    TEXT_PRIMARY = "#F4F5F9"
    TEXT_SECONDARY = "#A2A8BE"
    TEXT_MUTED = "#6D748E"

    # Accents & Semantics
    ACCENT = "#6366F1"
    ACCENT_HOVER = "#4F46E5"
    ACCENT_SOFT = "#23254A"

    BRAND_CORAL = "#F43F5E"
    HDR_GOLD = "#F59E0B"
    HDR_BG = "#2C2212"

    SUCCESS = "#10B981"
    SUCCESS_HOVER = "#059669"
    SUCCESS_BG = "#112822"
    SUCCESS_BORDER = "#1F4D3F"

    WARNING = "#F59E0B"
    WARNING_BG = "#292011"
    WARNING_BORDER = "#574119"

    ERROR = "#EF4444"
    ERROR_HOVER = "#DC2626"
    ERROR_BG = "#2B1418"
    ERROR_BORDER = "#5B232A"

    INFO = "#6366F1"
    INFO_BG = "#171A33"
    INFO_BORDER = "#32386E"


def default_font_family() -> str:
    system = platform.system()
    if system == "Windows":
        return "Segoe UI"
    if system == "Darwin":
        return "SF Pro Text"
    return "Inter"


FONT_FAMILY = default_font_family()
RADIUS_CARD = 14
RADIUS_CONTROL = 10
RADIUS_PILL = 8
