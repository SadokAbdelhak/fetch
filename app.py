"""Application entry point for YouTube Whisperer."""

from __future__ import annotations

import logging
import sys

from src.logging_setup import setup_logging
from src.ui.main_window import run_app


def main() -> int:
    setup_logging()
    logger = logging.getLogger(__name__)
    logger.info("Starting YouTube Whisperer (Python %s)", sys.version.split()[0])
    try:
        run_app()
        return 0
    except Exception:  # noqa: BLE001
        logger.exception("Unhandled fatal error in GUI loop")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
