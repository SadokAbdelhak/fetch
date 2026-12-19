"""Dedicated platform download screen adapting cleanly to video, audio, image, GIF, and carousels."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.config import get_default_download_dir
from src.core.analyzer import MediaAnalyzer
from src.core.downloader import MediaDownloader
from src.core.models import (
    AppSettings,
    AudioFormatOption,
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    ImageOption,
    MediaAnalysis,
    MediaType,
    PlatformId,
    VideoFormatOption,
    format_bytes,
    format_eta,
    format_speed,
)
from src.core.platform_detector import UrlValidationError, validate_platform_url
from src.ui.file_actions import open_file_in_os, open_folder_in_os
from src.ui.icons import get_platform_icon, get_ui_icon
from src.ui.themes import ThemePalette
from src.ui.widgets.banner import NotificationBanner
from src.ui.widgets.carousel_grid import CarouselSelectorWidget
from src.ui.widgets.description_box import (
    ExpandableDescription,
    placeholder_pixmap,
    rounded_cover_pixmap,
)
from src.ui.workers import AnalyzeWorker, DownloadWorker, ThumbnailWorker

_URL_PLACEHOLDERS: dict[PlatformId, str] = {
    PlatformId.YOUTUBE: "Paste a YouTube link (youtube.com/watch?v=... or youtu.be/...)",
    PlatformId.TIKTOK: "Paste a TikTok link (tiktok.com/@user/video/... or vm.tiktok.com/...)",
    PlatformId.INSTAGRAM: "Paste an Instagram link (instagram.com/reel/... or /p/...)",
    PlatformId.TWITTER: "Paste an X (Twitter) link (x.com/user/status/...)",
    PlatformId.FACEBOOK: "Paste a Facebook link (facebook.com/reel/... or fb.watch/...)",
    PlatformId.REDDIT: "Paste a Reddit link (reddit.com/r/.../comments/... or v.redd.it/...)",
}


class PlatformPage(QWidget):
    """Dedicated analysis and download screen for the active platform."""

    back_requested = Signal()
    open_settings = Signal()
    open_history = Signal()
    download_completed = Signal(object, object)  # MediaAnalysis, DownloadResult

    def __init__(
        self,
        analyzer: MediaAnalyzer,
        downloader: MediaDownloader,
        settings: AppSettings,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._analyzer = analyzer
        self._downloader = downloader
        self._settings = settings
        self._platform = PlatformId.YOUTUBE
        self._palette: ThemePalette | None = None

        self._output_dir: Path = settings.resolved_download_dir(get_default_download_dir())
        self._analysis: MediaAnalysis | None = None
        self._last_result: DownloadResult | None = None

        self._analyze_worker: AnalyzeWorker | None = None
        self._download_worker: DownloadWorker | None = None
        self._thumb_worker: ThumbnailWorker | None = None

        self._display_pct = 0.0
        self._target_pct = 0.0
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(33)
        self._anim_timer.timeout.connect(self._tick_progress_animation)

        # Lookup maps for option dropdowns
        self._container_map: dict[str, str] = {}
        self._res_map: dict[str, tuple[int, int, bool]] = {}
        self._codec_map: dict[str, VideoFormatOption] = {}
        self._audio_fmt_map: dict[str, str] = {}
        self._audio_opt_map: dict[str, AudioFormatOption] = {}

        self._selected_video: VideoFormatOption | None = None
        self._selected_audio: AudioFormatOption | None = None
        self._selected_image: ImageOption | None = None

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        # Top bar
        top = QHBoxLayout()
        top.setSpacing(10)

        self._back_btn = QPushButton("Back")
        self._back_btn.setProperty("variant", "ghost")
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_btn.clicked.connect(self._on_back_clicked)
        top.addWidget(self._back_btn)

        self._plat_icon_lbl = QLabel()
        self._plat_icon_lbl.setFixedSize(26, 26)
        top.addWidget(self._plat_icon_lbl)

        self._plat_title_lbl = QLabel("YouTube")
        self._plat_title_lbl.setProperty("role", "title")
        top.addWidget(self._plat_title_lbl)

        top.addStretch(1)

        self._history_btn = QPushButton("History")
        self._history_btn.setProperty("variant", "ghost")
        self._history_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._history_btn.clicked.connect(self.open_history.emit)
        top.addWidget(self._history_btn)

        self._settings_btn = QPushButton("Settings")
        self._settings_btn.setProperty("variant", "ghost")
        self._settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._settings_btn.clicked.connect(self.open_settings.emit)
        top.addWidget(self._settings_btn)

        root.addLayout(top)

        # Main scroll area for clean responsiveness
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("ScrollContent")
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(0, 0, 6, 8)
        self._content_layout.setSpacing(12)

        # URL input card
        url_card = QFrame()
        url_card.setProperty("card", True)
        ul = QHBoxLayout(url_card)
        ul.setContentsMargins(12, 12, 12, 12)
        ul.setSpacing(8)

        self._url_input = QLineEdit()
        self._url_input.returnPressed.connect(self._on_analyze_clicked)
        ul.addWidget(self._url_input, 1)

        self._paste_btn = QPushButton("Paste")
        self._paste_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._paste_btn.clicked.connect(self._on_paste_clicked)
        ul.addWidget(self._paste_btn)

        self._analyze_btn = QPushButton("Analyze")
        self._analyze_btn.setProperty("variant", "primary")
        self._analyze_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._analyze_btn.clicked.connect(self._on_analyze_clicked)
        ul.addWidget(self._analyze_btn)

        self._content_layout.addWidget(url_card)

        self._banner = NotificationBanner()
        self._content_layout.addWidget(self._banner)

        # Analysis Card
        self._analysis_card = QFrame()
        self._analysis_card.setProperty("card", True)
        self._analysis_card.setVisible(False)
        al = QVBoxLayout(self._analysis_card)
        al.setContentsMargins(16, 16, 16, 16)
        al.setSpacing(12)

        preview_row = QHBoxLayout()
        preview_row.setSpacing(16)

        thumb_col = QVBoxLayout()
        thumb_col.setSpacing(8)
        self._thumb_lbl = QLabel()
        self._thumb_lbl.setFixedSize(240, 135)
        thumb_col.addWidget(self._thumb_lbl)

        badge_row = QHBoxLayout()
        badge_row.setSpacing(6)
        self._duration_badge = QLabel("--:--")
        self._duration_badge.setProperty("role", "badge")
        badge_row.addWidget(self._duration_badge)

        self._special_badge = QLabel("")
        self._special_badge.setProperty("role", "accent-badge")
        self._special_badge.setVisible(False)
        badge_row.addWidget(self._special_badge)
        badge_row.addStretch(1)
        thumb_col.addLayout(badge_row)
        thumb_col.addStretch(1)
        preview_row.addLayout(thumb_col)

        meta_col = QVBoxLayout()
        meta_col.setSpacing(6)

        self._media_title_lbl = QLabel("")
        self._media_title_lbl.setProperty("role", "heading")
        self._media_title_lbl.setWordWrap(True)
        meta_col.addWidget(self._media_title_lbl)

        self._creator_lbl = QLabel("")
        self._creator_lbl.setProperty("role", "subtitle")
        self._creator_lbl.setWordWrap(True)
        meta_col.addWidget(self._creator_lbl)

        self._specs_frame = QFrame()
        self._specs_frame.setProperty("surface", True)
        self._specs_layout = QVBoxLayout(self._specs_frame)
        self._specs_layout.setContentsMargins(10, 8, 10, 8)
        self._specs_layout.setSpacing(4)
        meta_col.addWidget(self._specs_frame)

        self._desc_box = ExpandableDescription()
        meta_col.addWidget(self._desc_box)
        meta_col.addStretch(1)

        preview_row.addLayout(meta_col, 1)
        al.addLayout(preview_row)

        self._carousel_selector = CarouselSelectorWidget()
        self._carousel_selector.setVisible(False)
        self._carousel_selector.selection_changed.connect(self._on_carousel_selection_changed)
        al.addWidget(self._carousel_selector)

        self._content_layout.addWidget(self._analysis_card)

        # Download Options Card
        self._options_card = QFrame()
        self._options_card.setProperty("card", True)
        self._options_card.setVisible(False)
        ol = QVBoxLayout(self._options_card)
        ol.setContentsMargins(16, 16, 16, 16)
        ol.setSpacing(12)

        mode_row = QHBoxLayout()
        self._mode_group = QButtonGroup(self)
        self._video_mode_btn = QPushButton("Video")
        self._video_mode_btn.setProperty("segmented", True)
        self._video_mode_btn.setCheckable(True)
        self._video_mode_btn.setChecked(True)
        self._video_mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self._audio_mode_btn = QPushButton("Audio Only")
        self._audio_mode_btn.setProperty("segmented", True)
        self._audio_mode_btn.setCheckable(True)
        self._audio_mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self._mode_group.addButton(self._video_mode_btn)
        self._mode_group.addButton(self._audio_mode_btn)
        self._video_mode_btn.clicked.connect(self._on_mode_switched)
        self._audio_mode_btn.clicked.connect(self._on_mode_switched)

        mode_row.addWidget(self._video_mode_btn)
        mode_row.addWidget(self._audio_mode_btn)
        mode_row.addStretch(1)

        self._est_size_badge = QLabel("Estimated Size: --")
        self._est_size_badge.setProperty("role", "accent-badge")
        mode_row.addWidget(self._est_size_badge)
        ol.addLayout(mode_row)

        # Video options row
        self._video_opts_row = QWidget()
        vor = QHBoxLayout(self._video_opts_row)
        vor.setContentsMargins(0, 0, 0, 0)
        vor.setSpacing(10)

        self._fmt_combo = self._add_dropdown_col(vor, "Format", self._on_video_format_changed)
        self._res_combo = self._add_dropdown_col(vor, "Quality / Resolution", self._on_video_res_changed)
        self._codec_col, self._codec_combo = self._add_dropdown_col_with_wrap(
            vor, "Codec", self._on_video_codec_changed
        )
        ol.addWidget(self._video_opts_row)

        # Audio options row
        self._audio_opts_row = QWidget()
        aor = QHBoxLayout(self._audio_opts_row)
        aor.setContentsMargins(0, 0, 0, 0)
        aor.setSpacing(10)
        self._audio_fmt_combo = self._add_dropdown_col(aor, "Audio Format", self._on_audio_fmt_changed)
        self._audio_qual_combo = self._add_dropdown_col(aor, "Bitrate / Quality", self._on_audio_qual_changed)
        self._audio_opts_row.setVisible(False)
        ol.addWidget(self._audio_opts_row)

        # Image / Carousel summary note
        self._asset_note_lbl = QLabel("")
        self._asset_note_lbl.setProperty("role", "subtitle")
        self._asset_note_lbl.setVisible(False)
        ol.addWidget(self._asset_note_lbl)

        # Destination folder row
        dest_frame = QFrame()
        dest_frame.setProperty("surface", True)
        dl = QHBoxLayout(dest_frame)
        dl.setContentsMargins(12, 8, 8, 8)
        dl.setSpacing(10)

        save_lbl = QLabel("Save to")
        save_lbl.setProperty("role", "muted")
        dl.addWidget(save_lbl)

        self._dest_lbl = QLabel(str(self._output_dir))
        dl.addWidget(self._dest_lbl, 1)

        self._browse_btn = QPushButton("Browse")
        self._browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._browse_btn.clicked.connect(self._on_browse_clicked)
        dl.addWidget(self._browse_btn)
        ol.addWidget(dest_frame)

        # Action buttons
        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self._download_btn = QPushButton("Download")
        self._download_btn.setProperty("variant", "primary")
        self._download_btn.setMinimumHeight(38)
        self._download_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._download_btn.clicked.connect(self._on_download_clicked)
        act_row.addWidget(self._download_btn, 1)

        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setProperty("variant", "danger")
        self._cancel_btn.setMinimumHeight(38)
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.clicked.connect(self._on_cancel_clicked)
        act_row.addWidget(self._cancel_btn)
        ol.addLayout(act_row)

        self._content_layout.addWidget(self._options_card)

        # Progress & Completion Card
        self._progress_card = QFrame()
        self._progress_card.setProperty("card", True)
        self._progress_card.setVisible(False)
        pl = QVBoxLayout(self._progress_card)
        pl.setContentsMargins(16, 14, 16, 16)
        pl.setSpacing(8)

        ptop = QHBoxLayout()
        self._prog_status_lbl = QLabel("Preparing...")
        self._prog_status_lbl.setProperty("role", "heading")
        ptop.addWidget(self._prog_status_lbl)
        ptop.addStretch(1)
        self._prog_pct_lbl = QLabel("0.0%")
        self._prog_pct_lbl.setProperty("role", "heading")
        ptop.addWidget(self._prog_pct_lbl)
        pl.addLayout(ptop)

        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 1000)
        self._progress_bar.setValue(0)
        self._progress_bar.setTextVisible(False)
        pl.addWidget(self._progress_bar)

        self._telemetry_lbl = QLabel("Speed: -- MB/s   ·   Size: -- / --   ·   Remaining: --:--")
        self._telemetry_lbl.setProperty("role", "muted")
        pl.addWidget(self._telemetry_lbl)

        self._done_actions = QWidget()
        self._done_actions.setVisible(False)
        dal = QHBoxLayout(self._done_actions)
        dal.setContentsMargins(0, 6, 0, 0)
        dal.setSpacing(8)

        self._open_file_btn = QPushButton("Open File")
        self._open_file_btn.setProperty("variant", "primary")
        self._open_file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._open_file_btn.clicked.connect(self._on_open_file)
        dal.addWidget(self._open_file_btn)

        self._open_folder_btn = QPushButton("Open Folder")
        self._open_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._open_folder_btn.clicked.connect(self._on_open_folder)
        dal.addWidget(self._open_folder_btn)
        dal.addStretch(1)
        pl.addWidget(self._done_actions)

        self._content_layout.addWidget(self._progress_card)
        self._content_layout.addStretch(1)

        scroll.setWidget(content)
        root.addWidget(scroll, 1)

    def _add_dropdown_col(self, parent_layout: QHBoxLayout, label: str, callback) -> QComboBox:
        _, combo = self._add_dropdown_col_with_wrap(parent_layout, label, callback)
        return combo

    def _add_dropdown_col_with_wrap(
        self, parent_layout: QHBoxLayout, label: str, callback
    ) -> tuple[QWidget, QComboBox]:
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lbl = QLabel(label)
        lbl.setProperty("role", "muted")
        lay.addWidget(lbl)
        combo = QComboBox()
        combo.currentTextChanged.connect(callback)
        lay.addWidget(combo)
        parent_layout.addWidget(wrap, 1)
        return wrap, combo

    # ------------------------------------------------------------------
    # Public Lifecycle
    # ------------------------------------------------------------------
    def set_platform(self, platform: PlatformId) -> None:
        self._platform = platform
        self._plat_title_lbl.setText(platform.display_name)
        self._url_input.setPlaceholderText(_URL_PLACEHOLDERS[platform])
        self._url_input.clear()
        self._banner.hide()
        self._analysis = None
        self._last_result = None
        self._analysis_card.setVisible(False)
        self._options_card.setVisible(False)
        self._progress_card.setVisible(False)
        self._done_actions.setVisible(False)
        self.apply_settings(self._settings)
        self._refresh_platform_icon()
        self._url_input.setFocus()

    def apply_settings(self, settings: AppSettings) -> None:
        self._settings = settings
        self._output_dir = settings.resolved_download_dir(get_default_download_dir())
        self._dest_lbl.setText(str(self._output_dir))

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._banner.apply_theme(palette)
        self._desc_box.apply_theme(palette)
        self._carousel_selector.apply_theme(palette)

        self._back_btn.setIcon(get_ui_icon("back", palette.text_secondary, 14))
        self._history_btn.setIcon(get_ui_icon("history", palette.text_secondary, 14))
        self._settings_btn.setIcon(get_ui_icon("settings", palette.text_secondary, 14))
        self._paste_btn.setIcon(get_ui_icon("paste", palette.text_primary, 14))
        self._analyze_btn.setIcon(get_ui_icon("analyze", palette.accent_text, 14))
        self._browse_btn.setIcon(get_ui_icon("folder", palette.text_primary, 14))
        self._download_btn.setIcon(get_ui_icon("download", palette.accent_text, 15))
        self._cancel_btn.setIcon(get_ui_icon("cancel", palette.error, 14))
        self._open_file_btn.setIcon(get_ui_icon("open_file", palette.accent_text, 14))
        self._open_folder_btn.setIcon(get_ui_icon("folder", palette.text_primary, 14))

        self._refresh_platform_icon()
        if self._analysis is None:
            self._thumb_lbl.setPixmap(placeholder_pixmap(240, 135, palette.bg_elevated, palette.border))

    def _refresh_platform_icon(self) -> None:
        is_dark = self._palette.is_dark if self._palette else False
        self._plat_icon_lbl.setPixmap(get_platform_icon(self._platform, 26, is_dark).pixmap(26, 26))

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _on_back_clicked(self) -> None:
        if self._download_worker and self._download_worker.isRunning():
            self._banner.show_message("Cancel or wait for the active download before leaving this screen.", "warning")
            return
        self.back_requested.emit()

    def _on_paste_clicked(self) -> None:
        clip = QApplication.clipboard().text().strip()
        if not clip:
            self._banner.show_message("Clipboard is empty.", "info")
            return
        self._url_input.setText(clip)
        self._url_input.setFocus()
        self._banner.hide()

    def _on_analyze_clicked(self) -> None:
        if self._analyze_worker and self._analyze_worker.isRunning():
            return
        if self._download_worker and self._download_worker.isRunning():
            return

        raw = self._url_input.text().strip()
        try:
            validated = validate_platform_url(raw, self._platform)
        except UrlValidationError as exc:
            self._banner.show_message(str(exc), "error")
            return

        self._banner.hide()
        self._analyze_btn.setEnabled(False)
        self._analyze_btn.setText("Analyzing...")
        self._download_btn.setEnabled(False)

        self._analyze_worker = AnalyzeWorker(self._analyzer, validated.canonical_url, self._platform)
        self._analyze_worker.finished.connect(self._on_analysis_success)
        self._analyze_worker.failed.connect(self._on_analysis_failed)
        self._analyze_worker.start()

    def _on_analysis_failed(self, err: str) -> None:
        self._analyze_btn.setEnabled(True)
        self._analyze_btn.setText("Analyze")
        if self._analysis is not None:
            self._refresh_download_button()
        self._banner.show_message(err, "error")

    def _on_analysis_success(self, analysis: MediaAnalysis) -> None:
        self._analyze_btn.setEnabled(True)
        self._analyze_btn.setText("Analyze")
        self._analysis = analysis

        bg = self._palette.bg_elevated if self._palette else "#252830"
        border = self._palette.border if self._palette else "#2B2F39"
        self._thumb_lbl.setPixmap(placeholder_pixmap(240, 135, bg, border))

        if analysis.thumbnail_url:
            self._thumb_worker = ThumbnailWorker(analysis.thumbnail_url)
            self._thumb_worker.loaded.connect(self._on_thumb_loaded)
            self._thumb_worker.start()

        self._media_title_lbl.setText(analysis.title)
        creator_bits = [analysis.creator]
        if analysis.creator_handle and analysis.creator_handle not in analysis.creator:
            creator_bits.append(analysis.creator_handle)
        creator_bits.append(analysis.upload_date_display)
        self._creator_lbl.setText("  ·  ".join(creator_bits))

        self._duration_badge.setText(
            analysis.media_type.value.upper()
            if analysis.media_type in (MediaType.IMAGE, MediaType.CAROUSEL)
            else analysis.duration_display
        )

        if analysis.has_hdr:
            self._special_badge.setText(f"HDR ({', '.join(analysis.hdr_labels)})")
            self._special_badge.setVisible(True)
        elif analysis.platform == PlatformId.TIKTOK and analysis.has_watermark_free_option:
            self._special_badge.setText("Watermark-Free Available")
            self._special_badge.setVisible(True)
        elif analysis.media_type == MediaType.GIF:
            self._special_badge.setText("GIF")
            self._special_badge.setVisible(True)
        else:
            self._special_badge.setVisible(False)

        self._populate_specs_box(analysis)
        self._desc_box.set_description(analysis.description)
        self._analysis_card.setVisible(True)
        self._options_card.setVisible(True)

        self._populate_download_options(analysis)

    def _on_thumb_loaded(self, url: str, data: bytes) -> None:
        if not self._analysis or self._analysis.thumbnail_url != url:
            return
        bg = self._palette.bg_elevated if self._palette else "#252830"
        pm = rounded_cover_pixmap(data, 240, 135, radius=8, bg_hex=bg)
        if pm:
            self._thumb_lbl.setPixmap(pm)

    def _populate_specs_box(self, analysis: MediaAnalysis) -> None:
        while self._specs_layout.count():
            ch = self._specs_layout.takeAt(0)
            if ch.widget():
                ch.widget().deleteLater()

        rows: list[tuple[str, str]] = []
        if analysis.available_resolutions:
            rows.append(("Resolutions", " · ".join(analysis.available_resolutions)))
        if analysis.available_containers or analysis.available_codecs:
            fmt_txt = " · ".join(analysis.available_containers)
            cdc_txt = " · ".join(analysis.available_codecs)
            val = f"{fmt_txt} ({cdc_txt})" if cdc_txt else fmt_txt
            rows.append(("Formats & Codecs", val))
        if analysis.source_audio_streams:
            rows.append(("Audio", " · ".join(analysis.source_audio_streams[:4])))
        elif analysis.audio_options:
            rows.append(("Audio", "Available (M4A / MP3 extraction)"))

        for k, v in analysis.extra_metadata.items():
            rows.append((k, v))

        if not rows:
            rows.append(("Type", analysis.media_type.value.capitalize()))

        for key, val in rows:
            line = QWidget()
            hl = QHBoxLayout(line)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(8)
            kl = QLabel(key)
            kl.setProperty("role", "muted")
            kl.setFixedWidth(116)
            hl.addWidget(kl)
            vl = QLabel(val)
            vl.setWordWrap(True)
            hl.addWidget(vl, 1)
            self._specs_layout.addWidget(line)

    # ------------------------------------------------------------------
    # Adaptive Download Options
    # ------------------------------------------------------------------
    def _populate_download_options(self, analysis: MediaAnalysis) -> None:
        self._carousel_selector.setVisible(False)
        self._video_opts_row.setVisible(False)
        self._audio_opts_row.setVisible(False)
        self._asset_note_lbl.setVisible(False)

        if analysis.media_type == MediaType.CAROUSEL:
            self._video_mode_btn.setVisible(False)
            self._audio_mode_btn.setVisible(False)
            self._carousel_selector.set_items(analysis.carousel_items)
            self._carousel_selector.setVisible(True)
            self._asset_note_lbl.setText("Select which carousel items to download.")
            self._asset_note_lbl.setVisible(True)
            self._refresh_download_button()
            return

        if analysis.media_type == MediaType.IMAGE:
            self._video_mode_btn.setVisible(False)
            self._audio_mode_btn.setVisible(False)
            self._selected_image = analysis.image_options[0] if analysis.image_options else None
            if self._selected_image:
                self._asset_note_lbl.setText(
                    f"Image Format: {self._selected_image.ext.upper()}  ·  {self._selected_image.resolution_label}"
                )
                self._est_size_badge.setText(f"Estimated Size: {self._selected_image.size_label}")
            self._asset_note_lbl.setVisible(True)
            self._refresh_download_button()
            return

        # Video or GIF with optional audio
        has_video = bool(analysis.video_options)
        has_audio = bool(analysis.audio_options)
        self._video_mode_btn.setVisible(has_video)
        self._audio_mode_btn.setVisible(has_audio)

        self._populate_video_combos(analysis)
        self._populate_audio_combos(analysis)

        # Honor default format preference if audio-only format is configured
        if self._settings.default_file_format in ("m4a", "mp3") and has_audio:
            self._audio_mode_btn.setChecked(True)
        elif has_video:
            self._video_mode_btn.setChecked(True)
        elif has_audio:
            self._audio_mode_btn.setChecked(True)

        self._on_mode_switched()

    def _populate_video_combos(self, analysis: MediaAnalysis) -> None:
        self._container_map.clear()
        self._res_map.clear()
        self._codec_map.clear()
        self._selected_video = None

        if not analysis.video_options:
            return

        containers: list[str] = []
        for o in analysis.video_options:
            if o.container not in containers:
                containers.append(o.container)
        containers.sort(key=lambda c: (0 if c == "mp4" else (2 if c == "gif" else 1), c))

        labels: list[str] = []
        for ext in containers:
            lbl = "MP4 (Recommended)" if ext == "mp4" else ext.upper()
            self._container_map[lbl] = ext
            labels.append(lbl)

        self._fmt_combo.blockSignals(True)
        self._fmt_combo.clear()
        self._fmt_combo.addItems(labels)
        preferred = self._settings.default_file_format
        default_lbl = next((l for l, e in self._container_map.items() if e == preferred), labels[0])
        self._fmt_combo.setCurrentText(default_lbl)
        self._fmt_combo.blockSignals(False)
        self._on_video_format_changed(default_lbl)

    def _on_video_format_changed(self, chosen_label: str) -> None:
        ext = self._container_map.get(chosen_label)
        if not ext or not self._analysis:
            return

        matching = [o for o in self._analysis.video_options if o.container == ext]
        groups: dict[tuple[int, int, bool], list[VideoFormatOption]] = {}
        for opt in matching:
            fps_bucket = 60 if (opt.fps and opt.fps >= 48) else 30
            key = (opt.height, fps_bucket, opt.is_watermarked)
            groups.setdefault(key, []).append(opt)

        sorted_keys = sorted(groups.keys(), key=lambda k: (1 if k[2] else 0, -k[0], -k[1]))
        self._res_map.clear()
        res_labels: list[str] = []
        for key in sorted_keys:
            variants = sorted(groups[key], key=lambda o: o.compatibility_rank)
            best = variants[0]
            fps_part = f" {best.fps}fps" if best.fps and best.fps > 30 else ""
            hdr_part = " · HDR" if any(v.is_hdr for v in variants) else ""
            note_part = f" · {best.variant_note}" if best.variant_note else ""
            lbl = f"{best.resolution_label}{fps_part}{hdr_part}{note_part} · {best.size_label}"
            self._res_map[lbl] = key
            res_labels.append(lbl)

        self._res_combo.blockSignals(True)
        self._res_combo.clear()
        self._res_combo.addItems(res_labels)
        pref_q = self._settings.default_video_quality
        default_res = res_labels[0]
        if pref_q != "best":
            match = next((r for r in res_labels if pref_q in r), None)
            if match:
                default_res = match
        self._res_combo.setCurrentText(default_res)
        self._res_combo.blockSignals(False)
        self._on_video_res_changed(default_res)

    def _on_video_res_changed(self, chosen_res: str) -> None:
        ext = self._container_map.get(self._fmt_combo.currentText())
        key = self._res_map.get(chosen_res)
        if not ext or not key or not self._analysis:
            return

        h, fps_b, wm = key
        variants = [
            o
            for o in self._analysis.video_options
            if o.container == ext
            and o.height == h
            and (60 if (o.fps and o.fps >= 48) else 30) == fps_b
            and o.is_watermarked == wm
        ]
        variants.sort(key=lambda o: o.compatibility_rank)

        self._codec_map.clear()
        c_labels: list[str] = []
        for opt in variants:
            hdr_tag = f" {opt.dynamic_range}" if opt.is_hdr else ""
            lbl = f"{opt.video_codec}{hdr_tag} · {opt.size_label}"
            if lbl in self._codec_map:
                lbl = f"{lbl} [{opt.format_id}]"
            self._codec_map[lbl] = opt
            c_labels.append(lbl)

        self._codec_combo.blockSignals(True)
        self._codec_combo.clear()
        self._codec_combo.addItems(c_labels)
        self._codec_combo.setCurrentIndex(0)
        self._codec_combo.blockSignals(False)
        self._codec_col.setVisible(len(c_labels) > 1 or bool(variants and variants[0].video_codec != "GIF"))
        self._on_video_codec_changed(c_labels[0])

    def _on_video_codec_changed(self, chosen_codec: str) -> None:
        self._selected_video = self._codec_map.get(chosen_codec)
        self._refresh_download_button()

    def _populate_audio_combos(self, analysis: MediaAnalysis) -> None:
        self._audio_fmt_map.clear()
        self._audio_opt_map.clear()
        self._selected_audio = None
        if not analysis.audio_options:
            return

        containers: list[str] = []
        for a in analysis.audio_options:
            if a.target_container not in containers:
                containers.append(a.target_container)

        labels: list[str] = []
        for ext in containers:
            lbl = "M4A (AAC)" if ext == "m4a" else "MP3 (FFmpeg)"
            self._audio_fmt_map[lbl] = ext
            labels.append(lbl)

        self._audio_fmt_combo.blockSignals(True)
        self._audio_fmt_combo.clear()
        self._audio_fmt_combo.addItems(labels)
        pref = self._settings.default_file_format
        default_lbl = next((l for l, e in self._audio_fmt_map.items() if e == pref), labels[0])
        self._audio_fmt_combo.setCurrentText(default_lbl)
        self._audio_fmt_combo.blockSignals(False)
        self._on_audio_fmt_changed(default_lbl)

    def _on_audio_fmt_changed(self, chosen_lbl: str) -> None:
        ext = self._audio_fmt_map.get(chosen_lbl)
        if not ext or not self._analysis:
            return
        matching = [a for a in self._analysis.audio_options if a.target_container == ext]
        self._audio_opt_map.clear()
        q_labels: list[str] = []
        for opt in matching:
            lbl = f"{opt.display_label} · {opt.size_label}"
            self._audio_opt_map[lbl] = opt
            q_labels.append(lbl)

        self._audio_qual_combo.blockSignals(True)
        self._audio_qual_combo.clear()
        self._audio_qual_combo.addItems(q_labels)
        self._audio_qual_combo.setCurrentIndex(0)
        self._audio_qual_combo.blockSignals(False)
        self._on_audio_qual_changed(q_labels[0])

    def _on_audio_qual_changed(self, chosen_qual: str) -> None:
        self._selected_audio = self._audio_opt_map.get(chosen_qual)
        self._refresh_download_button()

    def _on_mode_switched(self) -> None:
        is_audio = self._audio_mode_btn.isChecked()
        self._video_opts_row.setVisible(not is_audio)
        self._audio_opts_row.setVisible(is_audio)
        self._refresh_download_button()

    def _on_carousel_selection_changed(self, _count: int) -> None:
        self._refresh_download_button()

    def _refresh_download_button(self) -> None:
        running = bool(self._download_worker and self._download_worker.isRunning())
        if self._analysis is None:
            self._download_btn.setEnabled(False)
            return

        if self._analysis.media_type == MediaType.CAROUSEL:
            cnt = self._carousel_selector.selected_count()
            self._est_size_badge.setText(f"Selected: {cnt} item{'s' if cnt != 1 else ''}")
            self._download_btn.setText(f"Download Selected ({cnt})")
            self._download_btn.setEnabled(cnt > 0 and not running)
            return

        if self._analysis.media_type == MediaType.IMAGE:
            size_txt = self._selected_image.size_label if self._selected_image else "Unknown"
            self._est_size_badge.setText(f"Estimated Size: {size_txt}")
            self._download_btn.setText("Download Image")
            self._download_btn.setEnabled(self._selected_image is not None and not running)
            return

        if self._audio_mode_btn.isChecked():
            a = self._selected_audio
            if a is None:
                self._est_size_badge.setText("Estimated Size: Unavailable")
                self._download_btn.setText("Audio Unavailable")
                self._download_btn.setEnabled(False)
            else:
                self._est_size_badge.setText(f"Estimated Size: {a.size_label}")
                self._download_btn.setText(f"Download {a.target_container.upper()} · {a.bitrate_kbps} kbps")
                self._download_btn.setEnabled(not running)
        else:
            v = self._selected_video
            if v is None:
                self._est_size_badge.setText("Estimated Size: Unavailable")
                self._download_btn.setText("Format Unavailable")
                self._download_btn.setEnabled(False)
            else:
                self._est_size_badge.setText(f"Estimated Size: {v.size_label}")
                self._download_btn.setText(f"Download {v.container.upper()} · {v.resolution_label}")
                self._download_btn.setEnabled(not running)

    # ------------------------------------------------------------------
    # Download Execution & Progress
    # ------------------------------------------------------------------
    def _on_browse_clicked(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Choose Download Folder", str(self._output_dir))
        if chosen:
            self._output_dir = Path(chosen)
            self._dest_lbl.setText(str(self._output_dir))

    def _set_inputs_locked(self, locked: bool) -> None:
        self._url_input.setEnabled(not locked)
        self._paste_btn.setEnabled(not locked)
        self._analyze_btn.setEnabled(not locked)
        self._video_mode_btn.setEnabled(not locked)
        self._audio_mode_btn.setEnabled(not locked)
        self._fmt_combo.setEnabled(not locked)
        self._res_combo.setEnabled(not locked)
        self._codec_combo.setEnabled(not locked)
        self._audio_fmt_combo.setEnabled(not locked)
        self._audio_qual_combo.setEnabled(not locked)
        self._browse_btn.setEnabled(not locked)
        self._download_btn.setEnabled(not locked)
        self._carousel_selector.setEnabled(not locked)

    def _on_download_clicked(self) -> None:
        if self._analysis is None:
            return
        if self._download_worker and self._download_worker.isRunning():
            return

        if self._analysis.media_type == MediaType.CAROUSEL:
            req = DownloadRequest(
                analysis=self._analysis,
                mode="carousel",
                output_dir=self._output_dir,
                carousel_items=[it for it in self._analysis.carousel_items if it.selected],
            )
        elif self._analysis.media_type == MediaType.IMAGE:
            req = DownloadRequest(
                analysis=self._analysis,
                mode="image",
                output_dir=self._output_dir,
                image_option=self._selected_image,
            )
        elif self._audio_mode_btn.isChecked():
            req = DownloadRequest(
                analysis=self._analysis,
                mode="audio",
                output_dir=self._output_dir,
                audio_option=self._selected_audio,
            )
        else:
            req = DownloadRequest(
                analysis=self._analysis,
                mode="video",
                output_dir=self._output_dir,
                video_option=self._selected_video,
            )

        self._banner.hide()
        self._last_result = None
        self._done_actions.setVisible(False)
        self._progress_card.setVisible(True)
        self._display_pct = 0.0
        self._target_pct = 0.0
        self._progress_bar.setValue(0)
        self._prog_pct_lbl.setText("0.0%")
        self._prog_status_lbl.setText("Preparing download...")
        self._telemetry_lbl.setText("Speed: -- MB/s   ·   Size: -- / --   ·   Remaining: --:--")

        self._set_inputs_locked(True)
        self._cancel_btn.setEnabled(True)
        self._anim_timer.start()

        self._download_worker = DownloadWorker(self._downloader, req)
        self._download_worker.progress.connect(self._on_download_progress)
        self._download_worker.finished.connect(self._on_download_finished)
        self._download_worker.start()

    def _on_cancel_clicked(self) -> None:
        if self._download_worker and self._download_worker.isRunning():
            self._download_worker.cancel()
            self._cancel_btn.setEnabled(False)
            self._prog_status_lbl.setText("Cancelling...")

    def _on_download_progress(self, prog: DownloadProgress) -> None:
        self._target_pct = max(0.0, min(100.0, prog.percent))
        if prog.status_text:
            self._prog_status_lbl.setText(prog.status_text)

        if prog.stage == "downloading":
            spd = format_speed(prog.speed_bytes_per_sec)
            dl = format_bytes(prog.downloaded_bytes) if prog.downloaded_bytes else "0 B"
            tot = format_bytes(prog.total_bytes) if prog.total_bytes else "--"
            eta = format_eta(prog.eta_seconds)
            self._telemetry_lbl.setText(f"Speed: {spd}   ·   Size: {dl} / {tot}   ·   Remaining: {eta}")
        elif prog.stage in ("merging", "converting"):
            self._telemetry_lbl.setText("Processing with FFmpeg...")

    def _tick_progress_animation(self) -> None:
        diff = self._target_pct - self._display_pct
        if abs(diff) > 0.08:
            self._display_pct += diff * 0.28
        else:
            self._display_pct = self._target_pct
        self._progress_bar.setValue(int(round(self._display_pct * 10)))
        self._prog_pct_lbl.setText(f"{self._display_pct:.1f}%")

    def _on_download_finished(self, result: DownloadResult) -> None:
        self._anim_timer.stop()
        self._set_inputs_locked(False)
        self._cancel_btn.setEnabled(False)
        self._last_result = result
        self._refresh_download_button()

        if result.success:
            self._progress_bar.setValue(1000)
            self._prog_pct_lbl.setText("100.0%")
            self._prog_status_lbl.setText("Download complete")
            dest_display = (
                f"{len(result.output_files)} files saved to {result.output_dir}"
                if len(result.output_files) > 1
                else f"Saved to: {result.output_file or result.output_dir}"
            )
            self._telemetry_lbl.setText(dest_display)
            self._done_actions.setVisible(True)
            self._open_file_btn.setVisible(result.output_file is not None)
            self._banner.show_message("Download finished successfully.", "success")

            if self._analysis is not None:
                self.download_completed.emit(self._analysis, result)

            if self._settings.auto_open_folder:
                open_folder_in_os(result.output_file, result.output_dir)

        elif result.cancelled:
            self._progress_bar.setValue(0)
            self._prog_pct_lbl.setText("0.0%")
            self._prog_status_lbl.setText("Download cancelled")
            self._telemetry_lbl.setText("Cancelled by user.")
            self._banner.show_message("Download cancelled.", "info")
        else:
            self._progress_bar.setValue(0)
            self._prog_pct_lbl.setText("Failed")
            self._prog_status_lbl.setText("Download failed")
            err = result.error_message or "Download failed."
            self._telemetry_lbl.setText(err)
            self._banner.show_message(err, "error")

    def _on_open_file(self) -> None:
        if self._last_result and self._last_result.output_file:
            if not open_file_in_os(self._last_result.output_file):
                self._banner.show_message("Downloaded file could not be opened.", "warning")

    def _on_open_folder(self) -> None:
        if self._last_result:
            open_folder_in_os(self._last_result.output_file, self._last_result.output_dir)
        else:
            open_folder_in_os(None, self._output_dir)
