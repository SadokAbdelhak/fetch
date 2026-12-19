"""Application configuration and standard user paths."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "Whisperer"
APP_FULL_NAME = "Media Whisperer"
APP_VERSION = "2.0.0"
METADATA_CACHE_TTL_SECONDS = 900
METADATA_CACHE_MAX_ITEMS = 48
SOCKET_TIMEOUT_SECONDS = 20

DEFAULT_THEME = "claude"
AVAILABLE_THEMES = ("claude", "classy", "minimal", "dark", "midnight")


def get_app_data_dir() -> Path:
    """Return the per-user application data directory for SQLite DB and logs."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    app_dir = base / "YouTubeWhisperer"
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir


def get_default_download_dir() -> Path:
    """Return the user's Downloads directory, creating a fallback if needed."""
    downloads = Path.home() / "Downloads"
    if downloads.exists() and downloads.is_dir():
        return downloads
    fallback = Path.cwd() / "downloads"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def get_database_path() -> Path:
    """Return path to the SQLite database storing settings and download history."""
    return get_app_data_dir() / "whisperer.db"
