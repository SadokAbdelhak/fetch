"""Unit tests for SQLite preferences and download history persistence."""

from pathlib import Path

from src.core.database import AppDatabase
from src.core.models import AppSettings, PlatformId


def test_settings_persistence_across_restarts(tmp_path: Path) -> None:
    db_file = tmp_path / "test_whisperer.db"
    db1 = AppDatabase(db_file)
    settings = AppSettings(
        theme="midnight",
        download_dir=str(tmp_path),
        default_video_quality="720p",
        default_file_format="webm",
        auto_open_folder=True,
    )
    db1.save_settings(settings)

    # Reopen from a fresh AppDatabase instance (simulating restart)
    db2 = AppDatabase(db_file)
    loaded = db2.load_settings()
    assert loaded.theme == "midnight"
    assert loaded.download_dir == str(tmp_path)
    assert loaded.default_video_quality == "720p"
    assert loaded.default_file_format == "webm"
    assert loaded.auto_open_folder is True


def test_history_crud_preserves_disk_file_on_remove(tmp_path: Path) -> None:
    db_file = tmp_path / "test_history.db"
    db = AppDatabase(db_file)

    media_file = tmp_path / "clip.mp4"
    media_file.write_bytes(b"sample-video-bytes")

    entry_id = db.add_history(
        platform=PlatformId.TIKTOK,
        title="Sample TikTok",
        file_name=media_file.name,
        file_path=str(media_file),
        thumbnail_url="https://example.com/thumb.jpg",
        file_size_bytes=len(b"sample-video-bytes"),
        format_label="MP4 · 1080p",
    )

    entries = db.list_history()
    assert len(entries) == 1
    assert entries[0].id == entry_id
    assert entries[0].platform == PlatformId.TIKTOK

    db.remove_history_entry(entry_id)
    assert db.list_history() == []
    assert media_file.exists()  # Must NEVER delete actual file on disk
