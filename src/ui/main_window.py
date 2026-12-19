"""Main PySide6 window coordinating navigation, theme switching, SQLite DB, and pages."""

from __future__ import annotations

import platform as py_platform
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMainWindow, QStackedWidget

from src.config import APP_NAME
from src.core.analyzer import MediaAnalyzer
from src.core.database import AppDatabase
from src.core.downloader import MediaDownloader
from src.core.models import (
    AppSettings,
    DownloadResult,
    MediaAnalysis,
    PlatformId,
)
from src.ui.icons import get_app_logo_pixmap
from src.ui.pages import HistoryPage, HomePage, PlatformPage, SettingsPage
from src.ui.themes import build_stylesheet, get_theme


class MainWindow(QMainWindow):
    """Single clean window with stacked navigation across Home, Platform, Settings, and History."""

    def __init__(self, database: AppDatabase | None = None) -> None:
        super().__init__()
        self.setObjectName("AppRoot")
        self.setWindowTitle(APP_NAME)
        self.resize(920, 740)
        self.setMinimumSize(780, 620)

        self._db = database or AppDatabase()
        self._settings: AppSettings = self._db.load_settings()
        self._analyzer = MediaAnalyzer()
        self._downloader = MediaDownloader()

        self._stack = QStackedWidget()
        self.setCentralWidget(self._stack)

        self._home_page = HomePage()
        self._platform_page = PlatformPage(self._analyzer, self._downloader, self._settings)
        self._settings_page = SettingsPage(self._settings)
        self._history_page = HistoryPage(self._db)

        self._stack.addWidget(self._home_page)
        self._stack.addWidget(self._platform_page)
        self._stack.addWidget(self._settings_page)
        self._stack.addWidget(self._history_page)

        self._return_page_index = 0

        # Wire navigation & events
        self._home_page.platform_selected.connect(self._open_platform)
        self._home_page.open_settings.connect(lambda: self._open_settings(0))
        self._home_page.open_history.connect(lambda: self._open_history(0))

        self._platform_page.back_requested.connect(self._go_home)
        self._platform_page.open_settings.connect(lambda: self._open_settings(1))
        self._platform_page.open_history.connect(lambda: self._open_history(1))
        self._platform_page.download_completed.connect(self._record_history)

        self._settings_page.back_requested.connect(self._go_back_from_utility)
        self._settings_page.theme_changed.connect(self.apply_theme)
        self._settings_page.settings_changed.connect(self._on_settings_saved)

        self._history_page.back_requested.connect(self._go_back_from_utility)

        self._apply_window_icon()
        self.apply_theme(self._settings.theme)

    def _apply_window_icon(self) -> None:
        roots = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(Path(meipass))
        roots.append(Path(__file__).resolve().parents[2])
        for root in roots:
            ico = root / "assets" / "youtube_whisperer.ico"
            if ico.is_file():
                self.setWindowIcon(QIcon(str(ico)))
                return
        if py_platform.system() != "Windows":
            self.setWindowIcon(QIcon(get_app_logo_pixmap("#C96442", 64)))

    def apply_theme(self, theme_id: str) -> None:
        palette = get_theme(theme_id)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(palette))

        self._home_page.apply_theme(palette)
        self._platform_page.apply_theme(palette)
        self._settings_page.apply_theme(palette)
        self._history_page.apply_theme(palette)

    def _open_platform(self, platform: PlatformId) -> None:
        self._platform_page.set_platform(platform)
        self._stack.setCurrentWidget(self._platform_page)

    def _open_settings(self, from_index: int) -> None:
        self._return_page_index = from_index
        self._stack.setCurrentWidget(self._settings_page)

    def _open_history(self, from_index: int) -> None:
        self._return_page_index = from_index
        self._history_page.refresh()
        self._stack.setCurrentWidget(self._history_page)

    def _go_home(self) -> None:
        self._stack.setCurrentWidget(self._home_page)

    def _go_back_from_utility(self) -> None:
        self._stack.setCurrentIndex(self._return_page_index)

    def _on_settings_saved(self, settings: AppSettings) -> None:
        self._settings = settings
        self._db.save_settings(settings)
        self._platform_page.apply_settings(settings)

    def _record_history(self, analysis: MediaAnalysis, result: DownloadResult) -> None:
        target = result.output_file
        if target is None and result.output_files:
            target = result.output_files[0]
        if target is None:
            return
        self._db.add_history(
            platform=analysis.platform,
            title=analysis.title,
            file_name=target.name,
            file_path=str(target),
            thumbnail_url=analysis.thumbnail_url,
            file_size_bytes=result.file_size_bytes,
            format_label=result.format_label or "Media",
        )
