"""SQLite persistence layer for user preferences and download history."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from src.config import DEFAULT_THEME, get_database_path, get_default_download_dir
from src.core.models import AppSettings, HistoryEntry, PlatformId


class AppDatabase:
    """Thread-safe SQLite store for settings and download history."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or get_database_path()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS download_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    platform TEXT NOT NULL,
                    title TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    thumbnail_url TEXT,
                    file_size_bytes INTEGER,
                    format_label TEXT NOT NULL,
                    downloaded_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    # ------------------------------------------------------------------
    # Preferences
    # ------------------------------------------------------------------
    def load_settings(self) -> AppSettings:
        default_dir = str(get_default_download_dir())
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM preferences").fetchall()
        kv = {str(r["key"]): str(r["value"]) for r in rows}

        return AppSettings(
            theme=kv.get("theme") or DEFAULT_THEME,
            download_dir=kv.get("download_dir") or default_dir,
            default_video_quality=kv.get("default_video_quality") or "1080p",
            default_file_format=kv.get("default_file_format") or "mp4",
            auto_open_folder=kv.get("auto_open_folder", "0") == "1",
        )

    def save_settings(self, settings: AppSettings) -> None:
        pairs = {
            "theme": settings.theme,
            "download_dir": settings.download_dir,
            "default_video_quality": settings.default_video_quality,
            "default_file_format": settings.default_file_format,
            "auto_open_folder": "1" if settings.auto_open_folder else "0",
        }
        with self._lock, self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO preferences (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                list(pairs.items()),
            )
            conn.commit()

    # ------------------------------------------------------------------
    # Download History
    # ------------------------------------------------------------------
    def add_history(
        self,
        *,
        platform: PlatformId,
        title: str,
        file_name: str,
        file_path: str,
        thumbnail_url: str | None,
        file_size_bytes: int | None,
        format_label: str,
    ) -> int:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO download_history (
                    platform, title, file_name, file_path,
                    thumbnail_url, file_size_bytes, format_label, downloaded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    platform.value,
                    title,
                    file_name,
                    file_path,
                    thumbnail_url,
                    file_size_bytes,
                    format_label,
                    timestamp,
                ),
            )
            conn.commit()
            return int(cur.lastrowid or 0)

    def list_history(self, limit: int = 200) -> list[HistoryEntry]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, platform, title, file_name, file_path,
                       thumbnail_url, file_size_bytes, format_label, downloaded_at
                FROM download_history
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        entries: list[HistoryEntry] = []
        for r in rows:
            try:
                plat = PlatformId(str(r["platform"]))
            except ValueError:
                plat = PlatformId.YOUTUBE
            entries.append(
                HistoryEntry(
                    id=int(r["id"]),
                    platform=plat,
                    title=str(r["title"]),
                    file_name=str(r["file_name"]),
                    file_path=str(r["file_path"]),
                    thumbnail_url=r["thumbnail_url"],
                    file_size_bytes=r["file_size_bytes"],
                    format_label=str(r["format_label"]),
                    downloaded_at=str(r["downloaded_at"]),
                )
            )
        return entries

    def remove_history_entry(self, entry_id: int) -> None:
        """Delete a single entry from history without touching the file on disk."""
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM download_history WHERE id = ?", (entry_id,))
            conn.commit()

    def clear_history(self) -> None:
        """Clear all history records without touching downloaded files on disk."""
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM download_history")
            conn.commit()
