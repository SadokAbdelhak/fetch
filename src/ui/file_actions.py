"""Cross-platform helpers for opening downloaded files and folders."""

from __future__ import annotations

import logging
import os
import platform
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def open_file_in_os(path: Path) -> bool:
    if not path.exists():
        return False
    system = platform.system()
    try:
        if system == "Windows":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif system == "Darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to open file %s: %s", path, exc)
        return False


def open_folder_in_os(file_path: Path | None, folder_path: Path | None = None) -> bool:
    system = platform.system()
    if system == "Windows" and file_path is not None and file_path.exists():
        try:
            subprocess.Popen(["explorer", "/select,", str(file_path)])
            return True
        except OSError:
            pass

    target = folder_path or (file_path.parent if file_path else None)
    if target is None or not target.exists():
        return False
    try:
        if system == "Windows":
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif system == "Darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to open folder %s: %s", target, exc)
        return False
