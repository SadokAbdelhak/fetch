"""Structured rotating-file and console logging setup."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from src.config import get_app_data_dir

_CONFIGURED = False


def setup_logging(log_dir: Path | None = None, level: int = logging.INFO) -> Path:
    """Configure application-wide logging once and return the log file path."""
    global _CONFIGURED
    target_dir = log_dir or (get_app_data_dir() / "logs")
    target_dir.mkdir(parents=True, exist_ok=True)
    log_file = target_dir / "youtube_whisperer.log"

    if _CONFIGURED:
        return log_file

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(level)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.setLevel(logging.WARNING)

    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)

    _CONFIGURED = True
    logging.getLogger(__name__).info("Logging initialized at %s", log_file)
    return log_file
