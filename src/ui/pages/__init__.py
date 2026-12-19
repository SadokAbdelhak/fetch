"""Application pages."""

from src.ui.pages.batch_page import BatchPage
from src.ui.pages.history_page import HistoryPage
from src.ui.pages.home_page import HomePage
from src.ui.pages.links_page import LinksPage
from src.ui.pages.notifications_page import NotificationsPage
from src.ui.pages.platform_page import PlatformPage
from src.ui.pages.queue_page import QueuePage
from src.ui.pages.settings_page import SettingsPage
from src.ui.pages.sync_page import SyncPage
from src.ui.pages.tools import (
    CompressorPage,
    ConverterPage,
    DuplicatesPage,
    InspectorPage,
    ThumbnailsPage,
    TrimmerPage,
)

__all__ = [
    "BatchPage",
    "CompressorPage",
    "ConverterPage",
    "DuplicatesPage",
    "HistoryPage",
    "HomePage",
    "InspectorPage",
    "LinksPage",
    "NotificationsPage",
    "PlatformPage",
    "QueuePage",
    "SettingsPage",
    "SyncPage",
    "ThumbnailsPage",
    "TrimmerPage",
]
