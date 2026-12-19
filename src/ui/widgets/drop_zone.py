"""Reusable drag-and-drop zone for local files and/or URLs."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QSizePolicy, QVBoxLayout

from src.core.platform_detector import extract_urls_from_text


class MediaDropZone(QFrame):
    """Visual drop target supporting local media files and/or text URLs."""

    files_dropped = Signal(list)  # list[Path]
    urls_dropped = Signal(list)  # list[str]
    browse_clicked = Signal()

    def __init__(
        self,
        title: str,
        subtitle: str,
        *,
        accept_files: bool = True,
        accept_urls: bool = False,
        allowed_extensions: set[str] | None = None,
        button_text: str = "Select File",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setProperty("dropzone", True)
        self.setProperty("dragover", False)
        self.setAcceptDrops(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.setMinimumHeight(148)
        self._accept_files = accept_files
        self._accept_urls = accept_urls
        self._allowed_exts = {e.lower() for e in allowed_extensions} if allowed_extensions else None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(8)

        lay.addStretch(1)

        self._title_lbl = QLabel(title)
        self._title_lbl.setProperty("role", "heading")
        self._title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay.addWidget(self._title_lbl)

        self._sub_lbl = QLabel(subtitle)
        self._sub_lbl.setProperty("role", "muted")
        self._sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._sub_lbl.setWordWrap(True)
        self._sub_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay.addWidget(self._sub_lbl)

        self._btn = QPushButton(button_text)
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.setMinimumHeight(36)
        self._btn.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self._btn.clicked.connect(self.browse_clicked.emit)
        lay.addSpacing(4)
        lay.addWidget(self._btn, 0, Qt.AlignmentFlag.AlignHCenter)

        lay.addStretch(1)

    def _set_drag_over(self, active: bool) -> None:
        self.setProperty("dragover", active)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        md = event.mimeData()
        ok = False
        if self._accept_files and md.hasUrls():
            for u in md.urls():
                if u.isLocalFile():
                    p = Path(u.toLocalFile())
                    if self._allowed_exts is None or p.suffix.lower() in self._allowed_exts or p.is_dir():
                        ok = True
                        break
        if not ok and self._accept_urls and (md.hasText() or md.hasUrls()):
            ok = True

        if ok:
            self._set_drag_over(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, _event: QDragLeaveEvent) -> None:
        self._set_drag_over(False)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_drag_over(False)
        md = event.mimeData()

        local_files: list[Path] = []
        web_urls: list[str] = []

        if md.hasUrls():
            for u in md.urls():
                if u.isLocalFile():
                    p = Path(u.toLocalFile())
                    if self._allowed_exts is None or p.suffix.lower() in self._allowed_exts or p.is_dir():
                        local_files.append(p)
                else:
                    web_urls.append(u.toString())

        if md.hasText():
            web_urls.extend(extract_urls_from_text(md.text()))

        if self._accept_files and local_files:
            self.files_dropped.emit(local_files)
            event.acceptProposedAction()
        elif self._accept_urls and web_urls:
            # Deduplicate preserving order
            unique = list(dict.fromkeys(web_urls))
            self.urls_dropped.emit(unique)
            event.acceptProposedAction()
        else:
            event.ignore()
