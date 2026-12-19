"""PySide6 UI tests covering navigation across all 6 platforms, all 5 themes, settings, and history."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QApplication

from src.config import AVAILABLE_THEMES
from src.core.database import AppDatabase
from src.core.models import DownloadResult, MediaAnalysis, MediaType, PlatformId
from src.ui.main_window import MainWindow


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_navigation_all_platforms_and_all_themes(tmp_path: Path) -> None:
    _ensure_qapp()
    db_path = tmp_path / "ui_test.db"
    db = AppDatabase(db_path)

    win = MainWindow(database=db)
    try:
        # Verify Home screen shows all 6 platforms
        assert len(win._home_page._tile_buttons) == 6
        for platform in PlatformId:
            win._home_page.platform_selected.emit(platform)
            assert win._stack.currentWidget() is win._platform_page
            assert win._platform_page._plat_title_lbl.text() == platform.display_name
            win._platform_page._on_back_clicked()
            assert win._stack.currentWidget() is win._home_page

        # Verify all 5 themes switch cleanly and update QApplication stylesheet
        for theme_id in AVAILABLE_THEMES:
            win._settings_page._on_theme_picked(theme_id)
            assert win._settings.theme == theme_id
            assert QApplication.instance().styleSheet() != ""

        # Verify settings persist across restart
        win2 = MainWindow(database=AppDatabase(db_path))
        try:
            assert win2._settings.theme == AVAILABLE_THEMES[-1]
        finally:
            win2.close()

        # Verify download history integration (without deleting disk files on removal)
        sample_file = tmp_path / "demo.mp4"
        sample_file.write_bytes(b"12345")
        analysis = MediaAnalysis(
            platform=PlatformId.REDDIT,
            media_id="demo1",
            canonical_url="https://www.reddit.com/r/test/comments/demo1/demo/",
            media_type=MediaType.VIDEO,
            title="Demo Clip",
            creator="r/test",
        )
        result = DownloadResult(
            success=True,
            output_file=sample_file,
            output_dir=tmp_path,
            format_label="MP4 · 720p",
            file_size_bytes=5,
        )
        win._record_history(analysis, result)
        win._open_history(0)
        assert len(db.list_history()) == 1
        win._history_page._on_remove_entry(db.list_history()[0].id)
        assert len(db.list_history()) == 0
        assert sample_file.exists()
    finally:
        win.close()
