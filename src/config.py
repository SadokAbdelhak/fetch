"""Portable-first configuration, directory layout, and JSON preferences store."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

APP_NAME = "FETCH"
APP_FULL_NAME = "FETCH Media Downloader"
APP_VERSION = "3.0.0"
METADATA_CACHE_TTL_SECONDS = 900
METADATA_CACHE_MAX_ITEMS = 64
SOCKET_TIMEOUT_SECONDS = 20

DEFAULT_THEME = "claude"
AVAILABLE_THEMES = ("claude", "classy", "minimal", "dark", "midnight")
DEFAULT_SYNC_RELAY_URL = os.environ.get("FETCH_SYNC_RELAY_URL", "https://fetch-sync-relay.onrender.com")

_PORTABLE_ROOT_OVERRIDE: Path | None = None


def set_portable_root_override(path: Path | None) -> None:
    """Override the portable root directory (primarily for isolated tests)."""
    global _PORTABLE_ROOT_OVERRIDE
    _PORTABLE_ROOT_OVERRIDE = path


def get_portable_root() -> Path:
    """Return the portable application root directory.

    In frozen builds (FETCH.exe), this is the folder containing FETCH.exe.
    From source, this is the project root (or FETCH_PORTABLE_DIR if set).
    """
    if _PORTABLE_ROOT_OVERRIDE is not None:
        _PORTABLE_ROOT_OVERRIDE.mkdir(parents=True, exist_ok=True)
        return _PORTABLE_ROOT_OVERRIDE

    env_root = os.environ.get("FETCH_PORTABLE_DIR")
    if env_root:
        p = Path(env_root).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent

    return Path(__file__).resolve().parents[1]


def get_data_dir() -> Path:
    """Return the portable `data/` directory (settings, DBs, cache, logs)."""
    d = get_portable_root() / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_cache_dir() -> Path:
    d = get_data_dir() / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_logs_dir() -> Path:
    d = get_data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_tools_dir() -> Path:
    """Return portable `tools/` directory for bundled/external ffmpeg & ffprobe."""
    return get_portable_root() / "tools"


def get_default_download_dir() -> Path:
    """Return the portable `downloads/` folder alongside the executable."""
    dl = get_portable_root() / "downloads"
    dl.mkdir(parents=True, exist_ok=True)
    return dl


def get_settings_path() -> Path:
    return get_data_dir() / "settings.json"


def get_history_db_path() -> Path:
    return get_data_dir() / "history.db"


def get_links_db_path() -> Path:
    return get_data_dir() / "links.db"


def get_sync_db_path() -> Path:
    return get_data_dir() / "sync.db"


def get_sync_identity_path() -> Path:
    return get_data_dir() / "sync_identity.json"


def to_portable_relative_path(path: Path) -> str:
    """Store paths relative to the portable root when inside it for cross-PC portability."""
    root = get_portable_root().resolve()
    try:
        resolved = path.resolve()
        rel = resolved.relative_to(root)
        return "." if str(rel) == "." else rel.as_posix()
    except ValueError:
        return str(path)


def resolve_portable_path(raw: str, fallback: Path | None = None) -> Path:
    """Resolve a stored relative or absolute path safely, handling missing drives."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return fallback or get_default_download_dir()

    candidate = Path(cleaned)
    if not candidate.is_absolute():
        candidate = (get_portable_root() / candidate).resolve()

    try:
        # Validate parent or drive exists without failing on removable drives
        drive = candidate.drive
        if drive and not Path(f"{drive}\\").exists():
            return fallback or get_default_download_dir()
        return candidate
    except OSError:
        return fallback or get_default_download_dir()


def ensure_portable_readme() -> None:
    """Create a concise README.txt in portable root if missing."""
    readme_txt = get_portable_root() / "README.txt"
    if readme_txt.exists():
        return
    try:
        readme_txt.write_text(
            "FETCH Portable Media Downloader\n"
            "===============================\n\n"
            "All settings, download history, link history, cache, and logs are stored\n"
            "inside the local 'data/' folder. Downloads default to 'downloads/'.\n"
            "You can move this entire folder to another computer or USB drive without\n"
            "losing preferences or history.\n",
            encoding="utf-8",
        )
    except OSError:
        pass


def load_json_dict(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_json_dict_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)
