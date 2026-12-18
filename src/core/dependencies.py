"""Runtime dependency verification for yt-dlp and FFmpeg/FFprobe."""

from __future__ import annotations

import logging
import os
import shutil
import sys
from pathlib import Path

from src.core.models import DependencyStatus

logger = logging.getLogger(__name__)


def _find_binary(name: str) -> str | None:
    """Locate an executable in a bundled PyInstaller archive, on PATH, or in common folders."""
    exe_name = f"{name}.exe" if (os.name == "nt" and not name.endswith(".exe")) else name

    # 1. Bundled inside PyInstaller (--onefile _MEIPASS or --onedir executable folder)
    bundle_dirs: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundle_dirs.append(Path(meipass))
    if getattr(sys, "frozen", False):
        bundle_dirs.append(Path(sys.executable).resolve().parent)

    for bdir in bundle_dirs:
        candidate = bdir / exe_name
        if candidate.is_file():
            return str(candidate)

    # 2. System PATH
    found = shutil.which(name)
    if found:
        return found

    # 3. Common Windows installation folders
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
    """Verify that yt-dlp, ffmpeg, and ffprobe are accessible."""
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

    status = DependencyStatus(
        yt_dlp_available=yt_dlp_available,
        yt_dlp_version=yt_dlp_version,
        ffmpeg_available=ffmpeg_path is not None,
        ffmpeg_path=ffmpeg_path,
        ffprobe_available=ffprobe_path is not None,
        ffprobe_path=ffprobe_path,
    )
    logger.info(
        "Dependency check: yt-dlp=%s (%s), ffmpeg=%s, ffprobe=%s",
        status.yt_dlp_available,
        status.yt_dlp_version,
        status.ffmpeg_path,
        status.ffprobe_path,
    )
    return status
