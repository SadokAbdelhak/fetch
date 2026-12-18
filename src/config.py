"""Application configuration and lightweight settings persistence."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

APP_NAME = "YouTube Whisperer"
APP_VERSION = "1.0.0"
METADATA_CACHE_TTL_SECONDS = 900  # 15 minutes
METADATA_CACHE_MAX_ITEMS = 32
SOCKET_TIMEOUT_SECONDS = 20


def get_app_data_dir() -> Path:
    """Return the per-user application data directory for logs and settings."""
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


@dataclass
class AppSettings:
    """User preferences persisted between launches."""

    download_dir: str = ""
    preferred_mode: str = "video"  # "video" | "audio"
    preferred_video_format: str = "mp4"
    preferred_audio_format: str = "m4a"

    def resolved_download_dir(self) -> Path:
        if self.download_dir:
            candidate = Path(self.download_dir)
            if candidate.exists() and candidate.is_dir():
                return candidate
        return get_default_download_dir()


def load_settings(settings_path: Path | None = None) -> AppSettings:
    """Load persisted settings, returning defaults on missing or invalid JSON."""
    path = settings_path or (get_app_data_dir() / "settings.json")
    if not path.exists():
        return AppSettings(download_dir=str(get_default_download_dir()))
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return AppSettings(
            download_dir=str(raw.get("download_dir") or get_default_download_dir()),
            preferred_mode=str(raw.get("preferred_mode") or "video"),
            preferred_video_format=str(raw.get("preferred_video_format") or "mp4"),
            preferred_audio_format=str(raw.get("preferred_audio_format") or "m4a"),
        )
    except (OSError, ValueError, TypeError):
        return AppSettings(download_dir=str(get_default_download_dir()))


def save_settings(settings: AppSettings, settings_path: Path | None = None) -> None:
    """Persist settings safely to disk."""
    path = settings_path or (get_app_data_dir() / "settings.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
