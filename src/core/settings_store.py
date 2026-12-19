"""Portable JSON settings persistence in data/settings.json."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from src.config import (
    DEFAULT_THEME,
    get_default_download_dir,
    get_settings_path,
    load_json_dict,
    resolve_portable_path,
    save_json_dict_atomic,
    to_portable_relative_path,
)
from src.core.models import AppSettings, PlatformId


class SettingsStore:
    """Loads and persists AppSettings cleanly to data/settings.json."""

    def __init__(self, settings_path: Path | None = None) -> None:
        self._path = settings_path or get_settings_path()

    def load(self) -> AppSettings:
        raw = load_json_dict(self._path)
        default_dir = to_portable_relative_path(get_default_download_dir())

        plat_dirs_raw = raw.get("platform_dirs")
        plat_dirs: dict[str, str] = {}
        if isinstance(plat_dirs_raw, dict):
            for k, v in plat_dirs_raw.items():
                if isinstance(k, str) and isinstance(v, str) and v.strip():
                    plat_dirs[k] = v.strip()

        bw_unit = raw.get("bandwidth_limit_unit", "MB/s")
        if bw_unit not in ("KB/s", "MB/s"):
            bw_unit = "MB/s"

        org_mode = raw.get("organize_mode", "platform")
        if org_mode not in ("platform", "creator", "media_type", "download_date", "custom"):
            org_mode = "platform"

        try:
            max_conc = max(1, min(6, int(raw.get("max_concurrent_downloads", 2))))
        except (TypeError, ValueError):
            max_conc = 2

        try:
            bw_val = max(0.1, float(raw.get("bandwidth_limit_value", 5.0)))
        except (TypeError, ValueError):
            bw_val = 5.0

        return AppSettings(
            theme=str(raw.get("theme") or DEFAULT_THEME),
            download_dir=str(raw.get("download_dir") or default_dir),
            platform_dirs=plat_dirs,
            default_video_quality=str(raw.get("default_video_quality") or "1080p"),
            default_file_format=str(raw.get("default_file_format") or "mp4"),
            auto_open_folder=bool(raw.get("auto_open_folder", False)),
            max_concurrent_downloads=max_conc,
            bandwidth_limit_enabled=bool(raw.get("bandwidth_limit_enabled", False)),
            bandwidth_limit_value=bw_val,
            bandwidth_limit_unit=bw_unit,  # type: ignore[arg-type]
            smart_naming_enabled=bool(raw.get("smart_naming_enabled", False)),
            naming_template=str(raw.get("naming_template") or "{platform}_{creator}_{title}_{resolution}"),
            auto_organize_enabled=bool(raw.get("auto_organize_enabled", False)),
            organize_mode=org_mode,  # type: ignore[arg-type]
            organize_custom_rule=str(raw.get("organize_custom_rule") or "{platform}/{creator}"),
            clipboard_monitoring_enabled=bool(raw.get("clipboard_monitoring_enabled", True)),
            desktop_notifications_enabled=bool(raw.get("desktop_notifications_enabled", True)),
        )

    def save(self, settings: AppSettings) -> None:
        payload = asdict(settings)
        if settings.download_dir:
            payload["download_dir"] = to_portable_relative_path(resolve_portable_path(settings.download_dir))
        if settings.platform_dirs:
            payload["platform_dirs"] = {
                k: to_portable_relative_path(resolve_portable_path(v))
                for k, v in settings.platform_dirs.items()
                if v
            }
        save_json_dict_atomic(self._path, payload)

    @staticmethod
    def resolve_base_download_dir(settings: AppSettings, platform: PlatformId | None = None) -> Path:
        """Resolve the default or platform-specific download directory safely."""
        fallback = get_default_download_dir()
        if platform is not None:
            raw_plat = settings.platform_dirs.get(platform.value, "").strip()
            if raw_plat:
                resolved = resolve_portable_path(raw_plat, fallback)
                try:
                    resolved.mkdir(parents=True, exist_ok=True)
                    return resolved
                except OSError:
                    pass

        resolved_default = resolve_portable_path(settings.download_dir, fallback)
        try:
            resolved_default.mkdir(parents=True, exist_ok=True)
            return resolved_default
        except OSError:
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback
