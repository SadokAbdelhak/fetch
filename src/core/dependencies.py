"""Runtime dependency checks and yt-dlp update checker."""

from __future__ import annotations

import json
import logging
import os
import shutil
import ssl
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from src.config import APP_VERSION, get_tools_dir
from src.core.models import DependencyStatus

logger = logging.getLogger(__name__)


def _find_binary(name: str) -> str | None:
    """Locate an executable in portable tools/, PyInstaller bundle, PATH, or common folders."""
    exe_name = f"{name}.exe" if (os.name == "nt" and not name.endswith(".exe")) else name
    stem = name.replace(".exe", "")

    bundle_dirs: list[Path] = [
        get_tools_dir() / stem,
        get_tools_dir(),
    ]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundle_dirs.append(Path(meipass))
    if getattr(sys, "frozen", False):
        bundle_dirs.append(Path(sys.executable).resolve().parent)

    for bdir in bundle_dirs:
        candidate = bdir / exe_name
        if candidate.is_file():
            return str(candidate)

    found = shutil.which(name)
    if found:
        return found

    if os.name == "nt":
        candidates = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / exe_name,
            Path("C:/ffmpeg/bin") / exe_name,
            Path("C:/Program Files/ffmpeg/bin") / exe_name,
        ]
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)

        winget_pkgs = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        if winget_pkgs.is_dir():
            for match in winget_pkgs.glob(f"Gyan.FFmpeg*/**/bin/{exe_name}"):
                if match.is_file():
                    return str(match)
    return None


def check_dependencies() -> DependencyStatus:
    """Verify yt-dlp, ffmpeg, and ffprobe availability."""
    yt_dlp_available = False
    yt_dlp_version: str | None = None
    try:
        import yt_dlp  # noqa: PLC0415

        yt_dlp_available = True
        yt_dlp_version = getattr(yt_dlp.version, "__version__", None)
    except Exception as exc:  # noqa: BLE001
        logger.warning("yt-dlp import failed: %s", exc)

    ffmpeg_path = _find_binary("ffmpeg")
    ffprobe_path = _find_binary("ffprobe")

    return DependencyStatus(
        yt_dlp_available=yt_dlp_available,
        yt_dlp_version=yt_dlp_version,
        ffmpeg_available=ffmpeg_path is not None,
        ffmpeg_path=ffmpeg_path,
        ffprobe_available=ffprobe_path is not None,
        ffprobe_path=ffprobe_path,
    )


@dataclass(frozen=True)
class UpdateCheckResult:
    app_version: str
    yt_dlp_current: str | None
    yt_dlp_latest: str | None
    yt_dlp_update_available: bool
    can_self_update_yt_dlp: bool
    message: str


def check_for_updates(timeout: int = 8) -> UpdateCheckResult:
    """Check PyPI for the latest yt-dlp version compared to the active installation."""
    deps = check_dependencies()
    current = deps.yt_dlp_version
    is_frozen = bool(getattr(sys, "frozen", False))

    try:
        ctx = ssl.create_default_context()
        req = urllib.request.Request(
            "https://pypi.org/pypi/yt-dlp/json",
            headers={"User-Agent": f"Whisperer/{APP_VERSION}"},
        )
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        latest = str(payload.get("info", {}).get("version") or "").strip() or None
    except Exception as exc:  # noqa: BLE001
        logger.warning("Update check failed: %s", exc)
        return UpdateCheckResult(
            app_version=APP_VERSION,
            yt_dlp_current=current,
            yt_dlp_latest=None,
            yt_dlp_update_available=False,
            can_self_update_yt_dlp=not is_frozen,
            message="Could not reach PyPI to check for yt-dlp updates. Check your internet connection.",
        )

    update_avail = bool(current and latest and latest != current)
    if update_avail:
        msg = (
            f"yt-dlp {latest} is available (installed: {current})."
            if not is_frozen
            else f"yt-dlp {latest} is available (bundled: {current}). Rebuild the executable to update bundled yt-dlp."
        )
    else:
        msg = f"Everything is up to date (App v{APP_VERSION}, yt-dlp {current or 'unknown'})."

    return UpdateCheckResult(
        app_version=APP_VERSION,
        yt_dlp_current=current,
        yt_dlp_latest=latest,
        yt_dlp_update_available=update_avail,
        can_self_update_yt_dlp=not is_frozen,
        message=msg,
    )


def update_yt_dlp_package() -> tuple[bool, str]:
    """Upgrade yt-dlp via pip when running in a Python environment."""
    if getattr(sys, "frozen", False):
        return False, "Bundled executables cannot self-upgrade pip packages. Run build_exe.py in your Python environment to update."
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode == 0:
            return True, "yt-dlp updated successfully. Restart the app to load the new version."
        return False, (proc.stderr or proc.stdout or "pip upgrade failed.").strip()
    except Exception as exc:  # noqa: BLE001
        return False, f"Failed to upgrade yt-dlp: {exc}"
