"""Link History and Broken Link Checker page backed by data/links.db."""

from __future__ import annotations

import threading

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.core.database import LinkHistoryDatabase
from src.core.link_checker import BrokenLinkChecker, LinkCheckResult
from src.core.models import LinkHistoryEntry, PlatformId
from src.ui.icons import get_platform_icon, get_ui_icon
from src.ui.themes import ThemePalette
from src.ui.widgets.banner import NotificationBanner


class _LinkCheckWorker(QThread):
    checked_one = Signal(int, object)  # entry_id, LinkCheckResult
    finished_all = Signal()

    def __init__(self, entries: list[LinkHistoryEntry]) -> None:
        super().__init__()
        self._entries = entries
        self._stop = threading.Event()
        self._checker = BrokenLinkChecker()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        for idx, entry in enumerate(self._entries):
            if self._stop.is_set():
                break
            res = self._checker.check_one(entry.url)
            self.checked_one.emit(entry.id, res)
            if idx + 1 < len(self._entries):
                self._stop.wait(0.6)
        self.finished_all.emit()


class LinksPage(QWidget):
    """Searchable analyzed link history with built-in Broken Link Checker."""

    reanalyze_requested = Signal(str, object)  # url, PlatformId

    def __init__(self, link_db: LinkHistoryDatabase, parent=None) -> None:
        super().__init__(parent)
        self._db = link_db
        self._palette: ThemePalette | None = None
        self._worker: _LinkCheckWorker | None = None
        self._entries: list[LinkHistoryEntry] = []

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        top = QHBoxLayout()
        title = QLabel("Link History")
        title.setProperty("role", "title")
        top.addWidget(title)
        top.addStretch(1)

        self._check_all_btn = QPushButton("Check All Links")
        self._check_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._check_all_btn.clicked.connect(self._on_check_all)
        top.addWidget(self._check_all_btn)

        self._clear_btn = QPushButton("Clear History")
        self._clear_btn.setProperty("variant", "ghost")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.clicked.connect(self._on_clear_all)
        top.addWidget(self._clear_btn)
        root.addLayout(top)

        self._banner = NotificationBanner()
        root.addWidget(self._banner)

        # Filter + direct URL check bar
        filter_card = QFrame()
        filter_card.setProperty("card", True)
        fl = QHBoxLayout(filter_card)
        fl.setContentsMargins(12, 10, 12, 10)
        fl.setSpacing(8)

        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Search URL, title, or creator...")
        self._search_input.textChanged.connect(lambda _t: self.refresh())
        fl.addWidget(self._search_input, 1)

        self._platform_filter = QComboBox()
        self._platform_filter.addItem("All Platforms", None)
        for p in PlatformId:
            self._platform_filter.addItem(p.display_name, p)
        self._platform_filter.currentIndexChanged.connect(lambda _i: self.refresh())
        fl.addWidget(self._platform_filter)
        root.addWidget(filter_card)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._host = QWidget()
        self._host.setObjectName("ScrollContent")
        self._list_layout = QVBoxLayout(self._host)
        self._list_layout.setContentsMargins(0, 0, 6, 8)
        self._list_layout.setSpacing(8)
        scroll.setWidget(self._host)
        root.addWidget(scroll, 1)

    def refresh(self) -> None:
        while self._list_layout.count():
            ch = self._list_layout.takeAt(0)
            if ch.widget():
                ch.widget().deleteLater()

        search = self._search_input.text()
        platform = self._platform_filter.currentData()
        self._entries = self._db.list_links(search=search, platform=platform)
        self._clear_btn.setEnabled(bool(self._entries))
        self._check_all_btn.setEnabled(bool(self._entries) and not (self._worker and self._worker.isRunning()))

        if not self._entries:
            empty = QFrame()
            empty.setProperty("card", True)
            el = QVBoxLayout(empty)
            el.setContentsMargins(24, 36, 24, 36)
            el.setSpacing(6)
            lbl = QLabel("No analyzed links recorded yet")
            lbl.setProperty("role", "heading")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(lbl)
            sub = QLabel("Links you analyze are saved separately from completed download history.")
            sub.setProperty("role", "muted")
            sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(sub)
            self._list_layout.addWidget(empty)
            self._list_layout.addStretch(1)
            return

        is_dark = self._palette.is_dark if self._palette else False
        fg = self._palette.text_primary if self._palette else "#ECEEF2"
        muted = self._palette.text_secondary if self._palette else "#A1A7B5"

        for entry in self._entries:
            card = QFrame()
            card.setProperty("card", True)
            hl = QHBoxLayout(card)
            hl.setContentsMargins(12, 10, 12, 10)
            hl.setSpacing(10)

            icon_lbl = QLabel()
            icon_lbl.setFixedSize(22, 22)
            icon_lbl.setPixmap(get_platform_icon(entry.platform, 22, is_dark).pixmap(22, 22))
            hl.addWidget(icon_lbl)

            col = QVBoxLayout()
            col.setSpacing(2)
            t_lbl = QLabel(entry.title or entry.url)
            t_lbl.setProperty("role", "heading")
            col.addWidget(t_lbl)

            u_lbl = QLabel(entry.url)
            u_lbl.setProperty("role", "muted")
            col.addWidget(u_lbl)

            meta_lbl = QLabel(
                f"{entry.platform.display_name} · {entry.creator} · {entry.analyzed_at} · "
                f"Download: {entry.download_status} · Link: {entry.availability_status}"
            )
            meta_lbl.setProperty("role", "muted")
            col.addWidget(meta_lbl)
            hl.addLayout(col, 1)

            check_btn = QPushButton("Check")
            check_btn.setIcon(get_ui_icon("refresh", fg, 13))
            check_btn.clicked.connect(lambda _c=False, e=entry: self._on_check_single(e))
            hl.addWidget(check_btn)

            open_btn = QPushButton("Open / Analyze")
            open_btn.setProperty("variant", "primary")
            open_btn.clicked.connect(
                lambda _c=False, u=entry.url, p=entry.platform: self.reanalyze_requested.emit(u, p)
            )
            hl.addWidget(open_btn)

            rm_btn = QPushButton()
            rm_btn.setProperty("variant", "ghost")
            rm_btn.setIcon(get_ui_icon("trash", muted, 13))
            rm_btn.setFixedSize(28, 28)
            rm_btn.clicked.connect(lambda _c=False, eid=entry.id: self._on_remove(eid))
            hl.addWidget(rm_btn)

            self._list_layout.addWidget(card)

        self._list_layout.addStretch(1)

    def _on_check_single(self, entry: LinkHistoryEntry) -> None:
        self._start_check([entry])

    def _on_check_all(self) -> None:
        if self._entries:
            self._start_check(list(self._entries))

    def _start_check(self, entries: list[LinkHistoryEntry]) -> None:
        if self._worker and self._worker.isRunning():
            return
        self._check_all_btn.setEnabled(False)
        self._check_all_btn.setText("Checking...")
        self._banner.show_message(f"Checking {len(entries)} link(s) politely...", "info")

        self._worker = _LinkCheckWorker(entries)
        self._worker.checked_one.connect(self._on_checked_one)
        self._worker.finished_all.connect(self._on_check_done)
        self._worker.start()

    def _on_checked_one(self, entry_id: int, res: LinkCheckResult) -> None:
        self._db.update_availability_status(entry_id, res.status)
        if len(self._entries) <= 3:
            lvl = "success" if res.status == "available" else ("warning" if res.status == "network_error" else "error")
            self._banner.show_message(f"{res.url}: {res.status.upper()} ({res.detail})", lvl)
        self.refresh()

    def _on_check_done(self) -> None:
        self._check_all_btn.setEnabled(bool(self._entries))
        self._check_all_btn.setText("Check All Links")
        self.refresh()

    def _on_remove(self, entry_id: int) -> None:
        self._db.remove_entry(entry_id)
        self.refresh()

    def _on_clear_all(self) -> None:
        self._db.clear()
        self.refresh()

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._banner.apply_theme(palette)
        self._check_all_btn.setIcon(get_ui_icon("refresh", palette.text_primary, 14))
        self._clear_btn.setIcon(get_ui_icon("trash", palette.text_secondary, 14))
        if self.isVisible():
            self.refresh()
