"""Tests for Portable Mode storage, JSON settings, HistoryDatabase, and LinkHistoryDatabase."""

import shutil
from pathlib import Path

from src.config import get_data_dir, set_portable_root_override
from src.core.database import HistoryDatabase, LinkHistoryDatabase
from src.core.models import AppSettings, PlatformId
from src.core.settings_store import SettingsStore


def test_portable_mode_relocation_preserves_data(tmp_path: Path) -> None:
    dir_a = tmp_path / "USB_A" / "FETCH"
    dir_b = tmp_path / "PC_B" / "FETCH"
    set_portable_root_override(dir_a)
    try:
        store_a = SettingsStore()
        custom_dl = dir_a / "downloads" / "YouTube"
        custom_dl.mkdir(parents=True, exist_ok=True)
        settings = AppSettings(
            theme="midnight",
            download_dir=str(dir_a / "downloads"),
            platform_dirs={"youtube": str(custom_dl)},
            smart_naming_enabled=True,
            auto_organize_enabled=True,
        )
        store_a.save(settings)

        hdb_a = HistoryDatabase()
        hdb_a.add_history(
            platform=PlatformId.YOUTUBE,
            title="Test Video",
            file_name="test.mp4",
            file_path=str(custom_dl / "test.mp4"),
            thumbnail_url=None,
            file_size_bytes=1024,
            format_label="MP4 · 1080p",
        )
        ldb_a = LinkHistoryDatabase()
        ldb_a.record_analyzed_link(
            url="https://www.youtube.com/watch?v=YE7VzlLtp-4",
            platform=PlatformId.YOUTUBE,
            title="Big Buck Bunny",
            creator="Blender",
        )
        assert (dir_a / "data" / "settings.json").exists()
        assert (dir_a / "data" / "history.db").exists()
        assert (dir_a / "data" / "links.db").exists()

        # Simulate moving the entire portable FETCH folder to another computer
        shutil.copytree(dir_a, dir_b)
        set_portable_root_override(dir_b)

        store_b = SettingsStore()
        loaded = store_b.load()
        assert loaded.theme == "midnight"
        assert loaded.smart_naming_enabled is True
        resolved_yt = SettingsStore.resolve_base_download_dir(loaded, PlatformId.YOUTUBE)
        assert resolved_yt.resolve() == (dir_b / "downloads" / "YouTube").resolve()

        hdb_b = HistoryDatabase()
        assert len(hdb_b.list_history()) == 1
        ldb_b = LinkHistoryDatabase()
        assert len(ldb_b.list_links()) == 1
        assert get_data_dir().resolve() == (dir_b / "data").resolve()
    finally:
        set_portable_root_override(None)


def test_history_and_link_history_operations(tmp_path: Path) -> None:
    hdb = HistoryDatabase(tmp_path / "history.db")
    media_file = tmp_path / "clip.mp4"
    media_file.write_bytes(b"123456")

    hid = hdb.add_history(
        platform=PlatformId.TIKTOK,
        title="Clip",
        file_name=media_file.name,
        file_path=str(media_file),
        thumbnail_url=None,
        file_size_bytes=6,
        format_label="MP4 · 1080p",
    )
    assert len(hdb.list_history()) == 1
    hdb.remove_history_entry(hid)
    assert len(hdb.list_history()) == 0
    assert media_file.exists()

    ldb = LinkHistoryDatabase(tmp_path / "links.db")
    lid1 = ldb.record_analyzed_link(
        url="https://www.youtube.com/watch?v=YE7VzlLtp-4",
        platform=PlatformId.YOUTUBE,
        title="Big Buck Bunny",
        creator="Blender",
    )
    ldb.record_analyzed_link(
        url="https://www.tiktok.com/@creator/video/1234567890",
        platform=PlatformId.TIKTOK,
        title="Dance",
        creator="Creator",
    )
    assert len(ldb.list_links(search="Bunny")) == 1
    assert len(ldb.list_links(platform=PlatformId.TIKTOK)) == 1
    ldb.update_availability_status(lid1, "available")
    ldb.update_download_status("https://www.youtube.com/watch?v=YE7VzlLtp-4", "downloaded")
    yt_entries = ldb.list_links(platform=PlatformId.YOUTUBE)
    assert yt_entries[0].availability_status == "available"
    assert yt_entries[0].download_status == "downloaded"
    ldb.remove_entry(lid1)
    assert len(ldb.list_links()) == 1
    ldb.clear()
    assert len(ldb.list_links()) == 0
