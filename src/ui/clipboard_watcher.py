"""Optional clipboard URL detector using Qt's clipboard dataChanged signal."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from src.core.platform_detector import detect_platform_for_url


class ClipboardWatcher(QObject):
    """Detects supported media URLs copied to the clipboard without auto-downloading."""

    url_detected = Signal(str, object)  # url, PlatformId

    def __init__(self, enabled: bool = True, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._enabled = enabled
        self._last_seen_text = ""
        self._suppressed_text = ""

        cb = QApplication.clipboard()
        if cb is not None:
            self._last_seen_text = (cb.text() or "").strip()
            cb.dataChanged.connect(self._on_clipboard_changed)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled

    def suppress_next(self, text: str) -> None:
        """Prevent re-broadcasting a URL just written by Remote Clipboard."""
        clean = text.strip()
        self._suppressed_text = clean
        self._last_seen_text = clean

    def _on_clipboard_changed(self) -> None:
        if not self._enabled:
            return
        cb = QApplication.clipboard()
        if cb is None:
            return
        text = (cb.text() or "").strip()
        if text and text == self._suppressed_text:
            self._suppressed_text = ""
            self._last_seen_text = text
            return
        if not text or text == self._last_seen_text or "\n" in text or len(text) > 600:
            return
        self._last_seen_text = text
        platform = detect_platform_for_url(text)
        if platform is not None:
            self.url_detected.emit(text, platform)
