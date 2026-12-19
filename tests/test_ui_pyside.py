"""PySide6 UI tests covering Sidebar navigation, all 5 themes, clipboard, drag-and-drop, and persistence."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication

from src.config import AVAILABLE_THEMES, set_portable_root_override
from src.core.database import HistoryDatabase, LinkHistoryDatabase
from src.core.models import DownloadResult, MediaAnalysis, MediaType, PlatformId
from src.core.settings_store import SettingsStore
from src.ui.main_window import MainWindow


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_full_ui_sidebar_themes_clipboard_dnd_and_persistence(tmp_path: Path) -> None:
    _ensure_qapp()
    portable_dir = tmp_path / "FETCH_PORTABLE"
    set_portable_root_override(portable_dir)
    try:
        store = SettingsStore()
        hdb = HistoryDatabase()
        ldb = LinkHistoryDatabase()

        win = MainWindow(
            settings_store=store,
            history_db=hdb,
            link_db=ldb,
            enable_clipboard=True,
        )
        try:
            # 1. Verify Home screen has 6 platforms
            assert len(win._home_page._tile_buttons) == 6
            for platform in PlatformId:
                win._home_page.platform_selected.emit(platform)
                assert win._stack.currentWidget() is win._platform_page
                assert win._platform_page._plat_title_lbl.text() == platform.display_name
                win._platform_page._on_back_clicked()
                assert win._stack.currentWidget() is win._home_page

            # 2. Verify every sidebar navigation key switches to the right screen
            expected_nav = [
                "home",
                "queue",
                "batch",
                "history",
                "links",
                "converter",
                "inspector",
                "thumbnails",
                "trimmer",
                "compressor",
                "duplicates",
                "settings_prefs",
                "settings_themes",
                "settings_storage",
                "notifications",
            ]
            for key in expected_nav:
                win._navigate_to(key)
                assert win._stack.currentWidget() is win._pages_by_key[key]

            # 3. Verify all 5 themes switch live and persist in portable settings.json
            for theme_id in AVAILABLE_THEMES:
                win._settings_page._on_theme_picked(theme_id)
                assert win._settings.theme == theme_id
                assert QApplication.instance().styleSheet() != ""

            # 4. Verify Clipboard detection suggests analysis without auto-downloading
            win._on_clipboard_url_detected("https://www.tiktok.com/@user/video/7123456789012345678", PlatformId.TIKTOK)
            assert not win._clip_bar.isHidden()
            assert win._queue.active_count() == 0

            # 5. Verify Multi-URL Drag & Drop routes to Batch page
            mime = QMimeData()
            mime.setText(
                "https://www.youtube.com/watch?v=YE7VzlLtp-4\n"
                "https://x.com/NASA/status/1234567890123456789"
            )
            drop_ev = QDropEvent(
                QPoint(10, 10),
                Qt.DropAction.CopyAction,
                mime,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            win._home_page.dropEvent(drop_ev)
            assert win._stack.currentWidget() is win._batch_page
            assert "youtube.com" in win._batch_page._text_edit.toPlainText()
            if win._batch_page._worker and win._batch_page._worker.isRunning():
                win._batch_page._worker.wait(10000)

            # 6. Verify Local File Drag & Drop routes to Inspector
            sample_mp4 = tmp_path / "local_clip.mp4"
            sample_mp4.write_bytes(b"0000")
            file_mime = QMimeData()
            file_mime.setUrls([QUrl.fromLocalFile(str(sample_mp4))])
            win._navigate_to("home")
            file_drop = QDropEvent(
                QPoint(10, 10),
                Qt.DropAction.CopyAction,
                file_mime,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            win.dropEvent(file_drop)
            assert win._stack.currentWidget() is win._inspector_page

            # 7. Verify History & Notifications recording (keeping disk file when removed)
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
            win._on_direct_download_completed(analysis, result)
            assert len(hdb.list_history()) == 1
            assert len(win._notifications.items()) >= 1
            hdb.remove_history_entry(hdb.list_history()[0].id)
            assert sample_file.exists()

            # 8. Verify settings persist on restart
            win2 = MainWindow(
                settings_store=SettingsStore(),
                history_db=HistoryDatabase(),
                link_db=LinkHistoryDatabase(),
                enable_clipboard=False,
            )
            try:
                assert win2._settings.theme == AVAILABLE_THEMES[-1]
            finally:
                win2.close()
        finally:
            win.close()
    finally:
        set_portable_root_override(None)
