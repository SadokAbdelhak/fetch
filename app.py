"""Application entry point for Whisperer (Multi-Platform Media Downloader)."""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication

from src.config import APP_NAME
from src.logging_setup import setup_logging
from src.ui.main_window import MainWindow


def main() -> int:
    setup_logging()
    logger = logging.getLogger(__name__)
    logger.info("Starting %s (Python %s)", APP_NAME, sys.version.split()[0])

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
