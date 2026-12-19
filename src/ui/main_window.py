"""Main PySide6 window integrating sidebar, all pages, drag-and-drop, clipboard, queue, and notifications."""

from __future__ import annotations

import platform as py_platform
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from src.config import APP_NAME, ensure_portable_readme
from src.core.analyzer import MediaAnalyzer
from src.core.database import HistoryDatabase, LinkHistoryDatabase
from src.core.dependencies import check_dependencies
from src.core.downloader import MediaDownloader
from src.core.media_tools import AUDIO_INPUT_EXTS, VIDEO_INPUT_EXTS
from src.core.models import (
    AppSettings,
    DownloadResult,
    MediaAnalysis,
    PlatformId,
    QueueItem,
    QueueStatus,
)
from src.core.platform_detector import detect_platform_for_url, extract_urls_from_text
from src.core.queue_manager import DownloadQueueManager
from src.core.settings_store import SettingsStore
from src.core.sync_manager import (
    FetchSyncManager,
    RemoteClipboardEntry,
    RemoteDownloadNotification,
)
from src.core.sync_store import SyncInboxItem, SyncPeer
from src.ui.clipboard_watcher import ClipboardWatcher
from src.ui.file_actions import open_folder_in_os
from src.ui.icons import get_app_logo_pixmap, get_platform_icon, get_ui_icon
from src.ui.notifications import NotificationManager
from src.ui.pages import (
    BatchPage,
    CompressorPage,
    ConverterPage,
    DuplicatesPage,
    HistoryPage,
    HomePage,
    InspectorPage,
    LinksPage,
    NotificationsPage,
    PlatformPage,
    QueuePage,
    SettingsPage,
    SyncPage,
    ThumbnailsPage,
    TrimmerPage,
)
from src.ui.sidebar import Sidebar
from src.ui.themes import build_stylesheet, get_theme


class MainWindow(QMainWindow):
    """FETCH unified window with clean sidebar navigation and portable persistence."""

    def __init__(
        self,
        *,
        settings_store: SettingsStore | None = None,
        history_db: HistoryDatabase | None = None,
        link_db: LinkHistoryDatabase | None = None,
        enable_clipboard: bool = True,
        enable_sync_network: bool = True,
    ) -> None:
        super().__init__()
        self.setObjectName("AppRoot")
        self.setWindowTitle(APP_NAME)
        self.resize(1120, 780)
        self.setMinimumSize(940, 640)
        self.setAcceptDrops(True)

        ensure_portable_readme()
        self._settings_store = settings_store or SettingsStore()
        self._settings: AppSettings = self._settings_store.load()
        self._history_db = history_db or HistoryDatabase()
        self._link_db = link_db or LinkHistoryDatabase()

        self._analyzer = MediaAnalyzer()
        self._downloader = MediaDownloader()
        self._queue = DownloadQueueManager(self._downloader, self._settings, parent=self)
        self._sync = FetchSyncManager(enable_network_loops=enable_sync_network, parent=self)

        win_icon = self._resolve_window_icon()
        self.setWindowIcon(win_icon)

        self._notifications = NotificationManager(win_icon, parent=self)
        self._notifications.set_enabled(self._settings.desktop_notifications_enabled)
        self._notifications.open_app_requested.connect(self._bring_to_front)

        self._clipboard_allowed = enable_clipboard
        self._clipboard = ClipboardWatcher(
            enabled=enable_clipboard
            and (self._settings.clipboard_monitoring_enabled or self._sync.identity.remote_clipboard_enabled),
            parent=self,
        )
        self._clipboard.url_detected.connect(self._on_clipboard_url_detected)
        self._pending_clipboard_url: tuple[str, PlatformId] | None = None

        # Layout: Sidebar | Right Content Area (Clipboard prompt + Page Stack)
        root_widget = QWidget()
        root_widget.setObjectName("AppRoot")
        self.setCentralWidget(root_widget)
        main_row = QHBoxLayout(root_widget)
        main_row.setContentsMargins(0, 0, 0, 0)
        main_row.setSpacing(0)

        self._sidebar = Sidebar()
        main_row.addWidget(self._sidebar)

        right_col = QWidget()
        right_layout = QVBoxLayout(right_col)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        # Subtle clipboard prompt bar (only shown when user copies a supported URL)
        self._clip_bar = QFrame()
        self._clip_bar.setProperty("surface", True)
        self._clip_bar.setVisible(False)
        cbl = QHBoxLayout(self._clip_bar)
        cbl.setContentsMargins(16, 8, 12, 8)
        cbl.setSpacing(10)

        self._clip_icon_lbl = QLabel()
        self._clip_icon_lbl.setFixedSize(18, 18)
        cbl.addWidget(self._clip_icon_lbl)

        self._clip_text_lbl = QLabel("")
        self._clip_text_lbl.setProperty("role", "subtitle")
        cbl.addWidget(self._clip_text_lbl, 1)

        self._clip_analyze_btn = QPushButton("Analyze Link")
        self._clip_analyze_btn.setProperty("variant", "primary")
        self._clip_analyze_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clip_analyze_btn.clicked.connect(self._on_accept_clipboard_url)
        cbl.addWidget(self._clip_analyze_btn)

        self._clip_dismiss_btn = QPushButton("Dismiss")
        self._clip_dismiss_btn.setProperty("variant", "ghost")
        self._clip_dismiss_btn.clicked.connect(self._clip_bar.hide)
        cbl.addWidget(self._clip_dismiss_btn)

        right_layout.addWidget(self._clip_bar)

        # Subtle incoming FETCH Sync notification bar (never auto-downloads!)
        self._sync_bar = QFrame()
        self._sync_bar.setProperty("surface", True)
        self._sync_bar.setVisible(False)
        sbl = QHBoxLayout(self._sync_bar)
        sbl.setContentsMargins(16, 8, 12, 8)
        sbl.setSpacing(8)

        self._sync_icon_lbl = QLabel()
        self._sync_icon_lbl.setFixedSize(18, 18)
        sbl.addWidget(self._sync_icon_lbl)

        self._sync_text_lbl = QLabel("")
        self._sync_text_lbl.setProperty("role", "subtitle")
        sbl.addWidget(self._sync_text_lbl, 1)

        self._sync_analyze_btn = QPushButton("Analyze")
        self._sync_analyze_btn.setProperty("variant", "primary")
        self._sync_analyze_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sync_analyze_btn.clicked.connect(self._on_analyze_incoming_sync)
        sbl.addWidget(self._sync_analyze_btn)

        self._sync_copy_btn = QPushButton("Copy URL")
        self._sync_copy_btn.clicked.connect(self._on_copy_incoming_sync)
        sbl.addWidget(self._sync_copy_btn)

        self._sync_dismiss_btn = QPushButton("Dismiss")
        self._sync_dismiss_btn.setProperty("variant", "ghost")
        self._sync_dismiss_btn.clicked.connect(self._on_dismiss_incoming_sync)
        sbl.addWidget(self._sync_dismiss_btn)
        self._active_incoming_sync: SyncInboxItem | None = None

        right_layout.addWidget(self._sync_bar)

        # Subtle startup dependency warning bar if FFmpeg/FFprobe missing
        self._dep_bar = QFrame()
        self._dep_bar.setProperty("surface", True)
        self._dep_bar.setVisible(False)
        dbl = QHBoxLayout(self._dep_bar)
        dbl.setContentsMargins(16, 8, 12, 8)
        self._dep_lbl = QLabel("")
        self._dep_lbl.setProperty("role", "subtitle")
        self._dep_lbl.setWordWrap(True)
        dbl.addWidget(self._dep_lbl, 1)
        dep_close = QPushButton("Dismiss")
        dep_close.setProperty("variant", "ghost")
        dep_close.clicked.connect(self._dep_bar.hide)
        dbl.addWidget(dep_close)
        right_layout.addWidget(self._dep_bar)

        self._stack = QStackedWidget()
        right_layout.addWidget(self._stack, 1)
        main_row.addWidget(right_col, 1)

        # Instantiate pages
        self._home_page = HomePage()
        self._platform_page = PlatformPage(
            self._analyzer,
            self._downloader,
            self._queue,
            self._link_db,
            self._settings,
        )
        self._queue_page = QueuePage(self._queue, self._settings)
        self._batch_page = BatchPage(self._analyzer, self._queue, self._link_db, self._settings)
        self._history_page = HistoryPage(self._history_db)
        self._links_page = LinksPage(self._link_db)
        self._sync_page = SyncPage(self._sync)
        self._converter_page = ConverterPage(self._settings)
        self._inspector_page = InspectorPage()
        self._thumbnails_page = ThumbnailsPage(self._analyzer, self._settings)
        self._trimmer_page = TrimmerPage(self._settings)
        self._compressor_page = CompressorPage(self._settings)
        self._duplicates_page = DuplicatesPage(self._settings)
        self._settings_page = SettingsPage(self._settings)
        self._notifications_page = NotificationsPage(self._notifications)

        self._pages_by_key: dict[str, QWidget] = {
            "home": self._home_page,
            "platform": self._platform_page,
            "queue": self._queue_page,
            "batch": self._batch_page,
            "history": self._history_page,
            "links": self._links_page,
            "sync": self._sync_page,
            "converter": self._converter_page,
            "inspector": self._inspector_page,
            "thumbnails": self._thumbnails_page,
            "trimmer": self._trimmer_page,
            "compressor": self._compressor_page,
            "duplicates": self._duplicates_page,
            "settings_prefs": self._settings_page,
            "settings_themes": self._settings_page,
            "settings_storage": self._settings_page,
            "notifications": self._notifications_page,
        }

        for widget in dict.fromkeys(self._pages_by_key.values()):
            self._stack.addWidget(widget)

        self._wire_signals()
        self.apply_theme(self._settings.theme)
        self._navigate_to("home")
        self._check_startup_dependencies()

    def _resolve_window_icon(self) -> QIcon:
        roots = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(Path(meipass))
        roots.append(Path(__file__).resolve().parents[2])
        for root in roots:
            ico = root / "assets" / "youtube_whisperer.ico"
            if ico.is_file():
                return QIcon(str(ico))
        return QIcon(get_app_logo_pixmap("#C96442", 64))

    def _check_startup_dependencies(self) -> None:
        deps = check_dependencies()
        if not deps.all_ready or not deps.ffprobe_available:
            self._dep_lbl.setText(
                f"Dependency check: {deps.summary_message()}. Place ffmpeg.exe / ffprobe.exe in tools/ or install FFmpeg on PATH."
            )
            self._dep_bar.setVisible(True)

    def _wire_signals(self) -> None:
        self._sidebar.navigate.connect(self._navigate_to)
        self._sidebar.open_notifications.connect(lambda: self._navigate_to("notifications"))

        self._home_page.platform_selected.connect(self._open_platform)
        self._home_page.urls_dropped.connect(self._on_urls_dropped)
        self._home_page.open_queue.connect(lambda: self._navigate_to("queue"))

        self._platform_page.back_requested.connect(lambda: self._navigate_to("home"))
        self._platform_page.open_queue.connect(lambda: self._navigate_to("queue"))
        self._platform_page.send_to_sync_requested.connect(self._on_platform_send_to_sync)
        self._platform_page.download_completed.connect(self._on_direct_download_completed)
        self._platform_page.download_failed.connect(self._on_direct_download_failed)

        self._queue_page.settings_changed.connect(self._on_settings_saved)
        self._queue_page.open_batch.connect(lambda: self._navigate_to("batch"))

        self._batch_page.open_queue.connect(lambda: self._navigate_to("queue"))
        self._links_page.reanalyze_requested.connect(
            lambda url, plat: self._open_platform(plat, prefill_url=url, auto_analyze=True)
        )
        self._sync_page.analyze_url_requested.connect(self._on_sync_analyze_url)
        self._sync.incoming_link_received.connect(self._on_sync_incoming_received)
        self._sync.remote_download_notified.connect(self._on_sync_remote_download_notified)
        self._sync.remote_clipboard_received.connect(self._on_sync_remote_clipboard_received)
        self._sync.peer_came_online.connect(self._on_sync_peer_came_online)
        self._sync.pairing_request_received.connect(self._on_sync_pairing_prompt_global)

        self._converter_page.conversion_finished.connect(self._on_conversion_finished)
        self._compressor_page.compression_finished.connect(self._on_compression_finished)

        self._settings_page.theme_changed.connect(self.apply_theme)
        self._settings_page.settings_changed.connect(self._on_settings_saved)

        self._queue.queue_changed.connect(self._refresh_queue_indicators)
        self._queue.queue_changed.connect(lambda: self._sync.update_local_queue_telemetry(self._queue.items(), force=True))
        self._queue.item_updated.connect(lambda _id: self._sync.update_local_queue_telemetry(self._queue.items(), force=False))
        self._queue.network_usage_updated.connect(lambda _bps: self._refresh_queue_indicators())
        self._queue.item_completed.connect(self._on_queue_item_completed)
        self._queue.item_failed.connect(self._on_queue_item_failed)
        self._queue.batch_completed.connect(self._on_batch_completed)

        self._notifications.notifications_changed.connect(
            lambda: self._sidebar.set_unread_notifications(self._notifications.unread_count())
        )

    def _bring_to_front(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _navigate_to(self, key: str) -> None:
        widget = self._pages_by_key.get(key, self._home_page)
        self._stack.setCurrentWidget(widget)
        self._sidebar.set_active("home" if key == "platform" else key)

        if key == "settings_prefs":
            self._settings_page.show_section("prefs")
        elif key == "settings_themes":
            self._settings_page.show_section("themes")
        elif key == "settings_storage":
            self._settings_page.show_section("storage")
        elif key == "history":
            self._history_page.refresh()
        elif key == "links":
            self._links_page.refresh()
        elif key == "sync":
            self._sync_page.refresh_all()
        elif key == "notifications":
            self._notifications.mark_all_read()
            self._notifications_page.refresh()

    def _open_platform(self, platform: PlatformId, *, prefill_url: str = "", auto_analyze: bool = False) -> None:
        self._platform_page.set_platform(platform, prefill_url=prefill_url, auto_analyze=auto_analyze)
        self._stack.setCurrentWidget(self._platform_page)
        self._sidebar.set_active("home")

    def apply_theme(self, theme_id: str) -> None:
        palette = get_theme(theme_id)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(palette))

        self._sidebar.apply_theme(palette)
        self._home_page.apply_theme(palette)
        self._platform_page.apply_theme(palette)
        self._queue_page.apply_theme(palette)
        self._batch_page.apply_theme(palette)
        self._history_page.apply_theme(palette)
        self._links_page.apply_theme(palette)
        self._sync_page.apply_theme(palette)
        self._converter_page.apply_theme(palette)
        self._inspector_page.apply_theme(palette)
        self._thumbnails_page.apply_theme(palette)
        self._trimmer_page.apply_theme(palette)
        self._compressor_page.apply_theme(palette)
        self._duplicates_page.apply_theme(palette)
        self._settings_page.apply_theme(palette)
        self._notifications_page.apply_theme(palette)
        self._clip_dismiss_btn.setIcon(get_ui_icon("cancel", palette.text_secondary, 12))

    def _on_settings_saved(self, settings: AppSettings) -> None:
        self._settings = settings
        self._settings_store.save(settings)
        self._queue.update_settings(settings)
        self._clipboard.set_enabled(
            self._clipboard_allowed
            and (settings.clipboard_monitoring_enabled or self._sync.identity.remote_clipboard_enabled)
        )
        self._notifications.set_enabled(settings.desktop_notifications_enabled)

        self._platform_page.apply_settings(settings)
        self._queue_page.apply_settings(settings)
        self._batch_page.apply_settings(settings)
        self._converter_page.apply_settings(settings)
        self._thumbnails_page.apply_settings(settings)
        self._trimmer_page.apply_settings(settings)
        self._compressor_page.apply_settings(settings)
        self._duplicates_page.apply_settings(settings)

    def _refresh_queue_indicators(self) -> None:
        items = self._queue.items()
        active = sum(1 for it in items if it.status == QueueStatus.DOWNLOADING)
        queued = sum(1 for it in items if it.status == QueueStatus.QUEUED)
        self._sidebar.set_queue_summary(active, queued)
        self._home_page.update_active_summary(active, queued, self._queue.total_speed_bps())

    # ------------------------------------------------------------------
    # History & Notifications Callbacks
    # ------------------------------------------------------------------
    def _record_history(self, analysis: MediaAnalysis, result: DownloadResult) -> None:
        target = result.output_file or (result.output_files[0] if result.output_files else None)
        if target is None:
            return
        self._history_db.add_history(
            platform=analysis.platform,
            title=analysis.title,
            file_name=target.name,
            file_path=str(target),
            thumbnail_url=analysis.thumbnail_url,
            file_size_bytes=result.file_size_bytes,
            format_label=result.format_label or "Media",
        )

    def _on_direct_download_completed(self, analysis: MediaAnalysis, result: DownloadResult) -> None:
        self._record_history(analysis, result)
        fname = result.output_file.name if result.output_file else analysis.title
        self._notifications.notify(
            event_key=f"direct_ok:{fname}:{result.file_size_bytes}",
            title="Download Complete",
            message=f"Saved {fname}",
            level="success",
            file_path=str(result.output_file) if result.output_file else None,
        )
        self._sync.broadcast_download_event_async(
            title=fname,
            platform=analysis.platform.value,
            status="completed",
        )

    def _on_direct_download_failed(self, analysis: MediaAnalysis, result: DownloadResult) -> None:
        self._notifications.notify(
            event_key=f"direct_err:{analysis.canonical_url}:{result.error_message}",
            title="Download Failed",
            message=f"{analysis.title}: {result.error_message or 'Download failed'}",
            level="error",
        )
        self._sync.broadcast_download_event_async(
            title=analysis.title,
            platform=analysis.platform.value,
            status="failed",
            detail=result.error_message or "Download failed",
        )

    def _on_queue_item_completed(self, item: QueueItem, result: DownloadResult) -> None:
        self._record_history(item.request.analysis, result)
        self._link_db.update_download_status(item.request.analysis.canonical_url, "downloaded")
        fname = result.output_file.name if result.output_file else item.request.analysis.title
        self._notifications.notify(
            event_key=f"q_ok:{item.id}",
            title="Download Complete",
            message=f"Saved {fname}",
            level="success",
            file_path=str(result.output_file) if result.output_file else None,
        )
        self._sync.broadcast_download_event_async(
            title=fname,
            platform=item.request.analysis.platform.value,
            status="completed",
        )
        if self._settings.auto_open_folder:
            open_folder_in_os(result.output_file, result.output_dir)

    def _on_queue_item_failed(self, item: QueueItem, result: DownloadResult) -> None:
        self._link_db.update_download_status(item.request.analysis.canonical_url, "failed")
        self._notifications.notify(
            event_key=f"q_err:{item.id}:{item.retry_count}",
            title="Download Failed",
            message=f"{item.request.analysis.title}: {result.error_message or 'Failed'}",
            level="error",
        )
        self._sync.broadcast_download_event_async(
            title=item.request.analysis.title,
            platform=item.request.analysis.platform.value,
            status="failed",
            detail=result.error_message or "Failed",
        )

    def _on_batch_completed(self, batch_id: str, succeeded: int, failed: int) -> None:
        level = "success" if failed == 0 else "warning"
        self._notifications.notify(
            event_key=f"batch:{batch_id}",
            title="Batch Finished",
            message=f"Batch complete: {succeeded} succeeded, {failed} failed.",
            level=level,
        )

    def _on_conversion_finished(self, name: str, success: bool, detail: str) -> None:
        self._notifications.notify(
            event_key=f"conv:{name}:{success}:{detail}",
            title="Conversion Complete" if success else "Conversion Failed",
            message=f"{name} ({detail})" if success else f"{name}: {detail}",
            level="success" if success else "error",
        )

    def _on_compression_finished(self, name: str, success: bool, detail: str) -> None:
        self._notifications.notify(
            event_key=f"comp:{name}:{success}:{detail}",
            title="Compression Complete" if success else "Compression Failed",
            message=f"{name} ({detail})" if success else f"{name}: {detail}",
            level="success" if success else "error",
        )

    # ------------------------------------------------------------------
    # Clipboard Detection & Global Drag-and-Drop Routing
    # ------------------------------------------------------------------
    def _on_clipboard_url_detected(self, url: str, platform: PlatformId) -> None:
        if self._sync.identity.remote_clipboard_enabled:
            self._sync.send_clipboard_url_async(url, platform.value)
        if not self._settings.clipboard_monitoring_enabled:
            return
        self._pending_clipboard_url = (url, platform)
        palette = get_theme(self._settings.theme)
        self._clip_icon_lbl.setPixmap(get_platform_icon(platform, 18, palette.is_dark).pixmap(18, 18))
        short_url = url if len(url) <= 68 else f"{url[:65]}..."
        self._clip_text_lbl.setText(f"Detected {platform.display_name} link in clipboard: {short_url}")
        self._clip_bar.setVisible(True)

    def _on_accept_clipboard_url(self) -> None:
        if not self._pending_clipboard_url:
            return
        url, platform = self._pending_clipboard_url
        self._clip_bar.hide()
        self._open_platform(platform, prefill_url=url, auto_analyze=True)

    def _on_urls_dropped(self, urls: list[str]) -> None:
        if len(urls) > 1:
            self._batch_page.set_urls(urls, auto_analyze=True)
            self._navigate_to("batch")
        elif len(urls) == 1:
            plat = detect_platform_for_url(urls[0])
            if plat is not None:
                self._open_platform(plat, prefill_url=urls[0], auto_analyze=True)
            else:
                self._batch_page.set_urls(urls, auto_analyze=False)
                self._navigate_to("batch")

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        md = event.mimeData()
        if md.hasUrls() or md.hasText():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        md = event.mimeData()
        local_files: list[Path] = []
        urls: list[str] = []

        if md.hasUrls():
            for u in md.urls():
                if u.isLocalFile():
                    p = Path(u.toLocalFile())
                    if p.is_file():
                        local_files.append(p)
                else:
                    urls.append(u.toString())
        if md.hasText():
            urls.extend(extract_urls_from_text(md.text()))

        if local_files:
            # Route local files intelligently to active tool or Inspector/Converter
            current = self._stack.currentWidget()
            if current is self._converter_page:
                self._converter_page.add_files(local_files)
            elif current is self._trimmer_page:
                self._trimmer_page.load_video(local_files[0])
            elif current is self._compressor_page:
                self._compressor_page.add_files(local_files)
            elif current is self._inspector_page:
                self._inspector_page.inspect_path(local_files[0])
            else:
                ext = local_files[0].suffix.lower()
                if len(local_files) > 1 and (ext in VIDEO_INPUT_EXTS or ext in AUDIO_INPUT_EXTS):
                    self._converter_page.add_files(local_files)
                    self._navigate_to("converter")
                elif ext in VIDEO_INPUT_EXTS or ext in AUDIO_INPUT_EXTS:
                    self._inspector_page.inspect_path(local_files[0])
                    self._navigate_to("inspector")
            event.acceptProposedAction()
            return

        unique_urls = list(dict.fromkeys(urls))
        if unique_urls:
            self._on_urls_dropped(unique_urls)
            event.acceptProposedAction()
            return

        event.ignore()

    # ------------------------------------------------------------------
    # FETCH Sync Handlers (Never auto-download!)
    # ------------------------------------------------------------------
    def _on_sync_incoming_received(self, item: SyncInboxItem) -> None:
        self._active_incoming_sync = item
        palette = get_theme(self._settings.theme)
        plat = detect_platform_for_url(item.url)
        if plat is not None:
            self._sync_icon_lbl.setPixmap(get_platform_icon(plat, 18, palette.is_dark).pixmap(18, 18))
            plat_label = plat.display_name
        else:
            self._sync_icon_lbl.setPixmap(get_ui_icon("link", palette.accent, 18).pixmap(18, 18))
            plat_label = "Link"
        short_url = item.url if len(item.url) <= 64 else f"{item.url[:61]}..."
        self._sync_text_lbl.setText(
            f"Received from {item.from_device_name} ({plat_label}): {short_url}"
        )
        self._sync_bar.setVisible(True)
        self._notifications.notify(
            event_key=f"sync_in:{item.id}",
            title=f"FETCH Sync · {item.from_device_name}",
            message=f"{plat_label}: {short_url}",
            level="info",
        )

    def _on_analyze_incoming_sync(self) -> None:
        item = self._active_incoming_sync
        if item is None:
            return
        self._sync_bar.hide()
        plat = detect_platform_for_url(item.url)
        self._on_sync_analyze_url(item.url, plat)

    def _on_copy_incoming_sync(self) -> None:
        item = self._active_incoming_sync
        if item is not None:
            QApplication.clipboard().setText(item.url)

    def _on_dismiss_incoming_sync(self) -> None:
        item = self._active_incoming_sync
        self._active_incoming_sync = None
        self._sync_bar.hide()
        if item is not None:
            self._sync.dismiss_inbox_item(item.id)

    def _on_sync_analyze_url(self, url: str, plat: PlatformId | None) -> None:
        if plat is not None:
            self._open_platform(plat, prefill_url=url, auto_analyze=True)
        else:
            self._batch_page.set_urls([url], auto_analyze=True)
            self._navigate_to("batch")

    def _on_platform_send_to_sync(self, url: str) -> None:
        self._sync_page.prefill_send_url(url)
        self._navigate_to("sync")

    def _on_sync_pairing_prompt_global(self, _payload: dict) -> None:
        self._navigate_to("sync")

    def _on_sync_remote_download_notified(self, notif: RemoteDownloadNotification) -> None:
        is_err = notif.status == "failed"
        title = (
            f"Remote Download Failed · {notif.from_device_name}"
            if is_err
            else f"Remote Download Finished · {notif.from_device_name}"
        )
        msg = f"{notif.title} ({notif.detail})" if is_err and notif.detail else notif.title
        self._notifications.notify(
            event_key=f"remote_dl:{notif.transfer_id}",
            title=title,
            message=msg,
            level="error" if is_err else "success",
        )

    def _on_sync_remote_clipboard_received(self, entry: RemoteClipboardEntry) -> None:
        if self._sync.identity.remote_clipboard_enabled:
            self._clipboard.suppress_next(entry.url)
            QApplication.clipboard().setText(entry.url)
        short = entry.url if len(entry.url) <= 60 else f"{entry.url[:57]}..."
        self._notifications.notify(
            event_key=f"remote_clip:{entry.transfer_id}",
            title=f"Remote Clipboard · {entry.from_device_name}",
            message=f"Ready to paste: {short}",
            level="info",
        )

    def _on_sync_peer_came_online(self, peer: SyncPeer) -> None:
        self._notifications.notify(
            event_key=f"wake:{peer.device_id}:{peer.last_seen}",
            title="Device Back Online",
            message=f"{peer.display_name} is back online.",
            level="info",
        )

    def closeEvent(self, event) -> None:  # noqa: N802
        self._queue.shutdown()
        self._batch_page.shutdown()
        self._sync.shutdown()
        super().closeEvent(event)
