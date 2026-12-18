"""Reusable dark-theme UI widgets: notification banner, expandable description, badges."""

from __future__ import annotations

import logging
import ssl
import urllib.request

import customtkinter as ctk

from src.ui.icons import get_icon
from src.ui.theme import FONT_FAMILY, Palette, RADIUS_CONTROL, RADIUS_PILL

logger = logging.getLogger(__name__)


def fetch_thumbnail_bytes(url: str, timeout: int = 12) -> bytes | None:
    """Fetch thumbnail image bytes safely using certifi SSL context when available."""
    try:
        try:
            import certifi

            ctx = ssl.create_default_context(cafile=certifi.where())
        except Exception:  # noqa: BLE001
            ctx = ssl.create_default_context()

        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            return resp.read()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Thumbnail download failed for %s: %s", url, exc)
        return None


class NotificationBanner(ctk.CTkFrame):
    """Inline dismissible alert banner for success, error, warning, and info messages."""

    _STYLES = {
        "info": (Palette.INFO_BG, Palette.INFO_BORDER, Palette.INFO, "alert"),
        "success": (Palette.SUCCESS_BG, Palette.SUCCESS_BORDER, Palette.SUCCESS, "check"),
        "warning": (Palette.WARNING_BG, Palette.WARNING_BORDER, Palette.WARNING, "alert"),
        "error": (Palette.ERROR_BG, Palette.ERROR_BORDER, Palette.ERROR, "alert"),
    }

    def __init__(self, master: ctk.CTkBaseClass) -> None:
        super().__init__(
            master,
            fg_color=Palette.INFO_BG,
            border_color=Palette.INFO_BORDER,
            border_width=1,
            corner_radius=RADIUS_CONTROL,
        )
        self.grid_columnconfigure(1, weight=1)

        self._icon_label = ctk.CTkLabel(self, text="", width=20)
        self._icon_label.grid(row=0, column=0, padx=(12, 8), pady=10, sticky="w")

        self._message_label = ctk.CTkLabel(
            self,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            text_color=Palette.TEXT_PRIMARY,
            justify="left",
            anchor="w",
            wraplength=680,
        )
        self._message_label.grid(row=0, column=1, padx=(0, 8), pady=10, sticky="ew")

        self._close_btn = ctk.CTkButton(
            self,
            text="",
            image=get_icon("cancel", Palette.TEXT_SECONDARY, 14),
            width=26,
            height=26,
            corner_radius=6,
            fg_color="transparent",
            hover_color=Palette.BG_HOVER,
            command=self.hide,
        )
        self._close_btn.grid(row=0, column=2, padx=(0, 8), pady=6, sticky="e")

    def show(self, message: str, level: str = "info") -> None:
        bg, border, accent, icon_name = self._STYLES.get(level, self._STYLES["info"])
        self.configure(fg_color=bg, border_color=border)
        self._icon_label.configure(image=get_icon(icon_name, accent, 16))
        self._message_label.configure(text=message)
        if not self.winfo_ismapped():
            self.grid(row=2, column=0, sticky="ew", padx=20, pady=(0, 10))

    def hide(self) -> None:
        if self.winfo_ismapped():
            self.grid_forget()


class ExpandableDescription(ctk.CTkFrame):
    """Collapsible video description box with smooth toggle."""

    def __init__(self, master: ctk.CTkBaseClass) -> None:
        super().__init__(master, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        self._expanded = False
        self._has_content = False

        self._toggle_btn = ctk.CTkButton(
            self,
            text="Show description",
            image=get_icon("chevron_down", Palette.TEXT_SECONDARY, 14),
            compound="right",
            height=28,
            corner_radius=RADIUS_PILL,
            fg_color=Palette.BG_ELEVATED,
            hover_color=Palette.BG_HOVER,
            border_width=1,
            border_color=Palette.BORDER_SUBTLE,
            text_color=Palette.TEXT_SECONDARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self.toggle,
        )
        self._toggle_btn.grid(row=0, column=0, sticky="w")

        self._textbox = ctk.CTkTextbox(
            self,
            height=110,
            corner_radius=RADIUS_CONTROL,
            fg_color=Palette.BG_INPUT,
            border_color=Palette.BORDER_SUBTLE,
            border_width=1,
            text_color=Palette.TEXT_SECONDARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            wrap="word",
            activate_scrollbars=True,
        )

    def set_description(self, text: str) -> None:
        cleaned = text.strip()
        self._expanded = False
        self._textbox.grid_forget()
        self._toggle_btn.configure(
            text="Show description",
            image=get_icon("chevron_down", Palette.TEXT_SECONDARY, 14),
        )

        self._textbox.configure(state="normal")
        self._textbox.delete("1.0", "end")
        if cleaned:
            self._has_content = True
            self._textbox.insert("1.0", cleaned)
            self._toggle_btn.configure(state="normal", text="Show description")
        else:
            self._has_content = False
            self._textbox.insert("1.0", "No description provided for this video.")
            self._toggle_btn.configure(state="disabled", text="No description")
        self._textbox.configure(state="disabled")

    def toggle(self) -> None:
        if not self._has_content:
            return
        self._expanded = not self._expanded
        if self._expanded:
            self._toggle_btn.configure(
                text="Hide description",
                image=get_icon("chevron_up", Palette.TEXT_SECONDARY, 14),
            )
            self._textbox.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        else:
            self._toggle_btn.configure(
                text="Show description",
                image=get_icon("chevron_down", Palette.TEXT_SECONDARY, 14),
            )
            self._textbox.grid_forget()
