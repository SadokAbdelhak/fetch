"""SQLite databases for portable download history (data/history.db) and link history (data/links.db)."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from src.config import get_history_db_path, get_links_db_path
from src.core.models import HistoryEntry, LinkHistoryEntry, PlatformId


def _open_tx_connection(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


class HistoryDatabase:
    """Thread-safe SQLite store for completed download history in data/history.db."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or get_history_db_path()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, _open_tx_connection(self._db_path) as conn:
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
        with self._lock, _open_tx_connection(self._db_path) as conn:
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

    def list_history(self, limit: int = 300) -> list[HistoryEntry]:
        with self._lock, _open_tx_connection(self._db_path) as conn:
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
        with self._lock, _open_tx_connection(self._db_path) as conn:
            conn.execute("DELETE FROM download_history WHERE id = ?", (entry_id,))
            conn.commit()

    def clear_history(self) -> None:
        with self._lock, _open_tx_connection(self._db_path) as conn:
            conn.execute("DELETE FROM download_history")
            conn.commit()


class LinkHistoryDatabase:
    """Separate SQLite database (data/links.db) tracking analyzed URLs and availability."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or get_links_db_path()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, _open_tx_connection(self._db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS link_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL UNIQUE,
                    platform TEXT NOT NULL,
                    title TEXT NOT NULL,
                    creator TEXT NOT NULL,
                    analyzed_at TEXT NOT NULL,
                    download_status TEXT NOT NULL DEFAULT 'analyzed',
                    availability_status TEXT NOT NULL DEFAULT 'unchecked'
                )
                """
            )
            conn.commit()

    def record_analyzed_link(
        self,
        *,
        url: str,
        platform: PlatformId,
        title: str,
        creator: str,
        download_status: str = "analyzed",
        availability_status: str = "available",
    ) -> int:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        with self._lock, _open_tx_connection(self._db_path) as conn:
            conn.execute(
                """
                INSERT INTO link_history (
                    url, platform, title, creator, analyzed_at, download_status, availability_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    platform = excluded.platform,
                    title = excluded.title,
                    creator = excluded.creator,
                    analyzed_at = excluded.analyzed_at,
                    availability_status = excluded.availability_status
                """,
                (url, platform.value, title, creator, timestamp, download_status, availability_status),
            )
            row = conn.execute("SELECT id FROM link_history WHERE url = ?", (url,)).fetchone()
            conn.commit()
            return int(row["id"]) if row else 0

    def update_download_status(self, url: str, status: str) -> None:
        with self._lock, _open_tx_connection(self._db_path) as conn:
            conn.execute("UPDATE link_history SET download_status = ? WHERE url = ?", (status, url))
            conn.commit()

    def update_availability_status(self, entry_id: int, availability_status: str) -> None:
        with self._lock, _open_tx_connection(self._db_path) as conn:
            conn.execute(
                "UPDATE link_history SET availability_status = ? WHERE id = ?",
                (availability_status, entry_id),
            )
            conn.commit()

    def list_links(
        self,
        *,
        search: str = "",
        platform: PlatformId | None = None,
        limit: int = 400,
    ) -> list[LinkHistoryEntry]:
        clauses: list[str] = []
        params: list[object] = []

        if platform is not None:
            clauses.append("platform = ?")
            params.append(platform.value)
        if search.strip():
            q = f"%{search.strip()}%"
            clauses.append("(url LIKE ? OR title LIKE ? OR creator LIKE ?)")
            params.extend([q, q, q])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT id, url, platform, title, creator, analyzed_at, download_status, availability_status
            FROM link_history
            {where_sql}
            ORDER BY id DESC
            LIMIT ?
        """
        params.append(limit)

        with self._lock, _open_tx_connection(self._db_path) as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()

        results: list[LinkHistoryEntry] = []
        for r in rows:
            try:
                plat = PlatformId(str(r["platform"]))
            except ValueError:
                plat = PlatformId.YOUTUBE
            results.append(
                LinkHistoryEntry(
                    id=int(r["id"]),
                    url=str(r["url"]),
                    platform=plat,
                    title=str(r["title"]),
                    creator=str(r["creator"]),
                    analyzed_at=str(r["analyzed_at"]),
                    download_status=str(r["download_status"]),
                    availability_status=str(r["availability_status"]),
                )
            )
        return results

    def remove_entry(self, entry_id: int) -> None:
        with self._lock, _open_tx_connection(self._db_path) as conn:
            conn.execute("DELETE FROM link_history WHERE id = ?", (entry_id,))
            conn.commit()

    def clear(self) -> None:
        with self._lock, _open_tx_connection(self._db_path) as conn:
            conn.execute("DELETE FROM link_history")
            conn.commit()


# Backward-compatible alias if any external code imports AppDatabase
AppDatabase = HistoryDatabase
