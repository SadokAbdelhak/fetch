"""Main desktop application window for YouTube Whisperer."""

from __future__ import annotations

import logging
import os
import platform
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import customtkinter as ctk

from src.config import APP_NAME, APP_VERSION, AppSettings, load_settings, save_settings
from src.core.analyzer import AnalysisError, VideoAnalyzer
from src.core.dependencies import check_dependencies
from src.core.downloader import VideoDownloader
from src.core.models import (
    AudioFormatOption,
    DependencyStatus,
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    VideoFormatOption,
    VideoMetadata,
    format_bytes,
    format_eta,
    format_speed,
)
from src.core.url_validator import UrlValidationError, validate_youtube_url
from src.ui.icons import get_icon, make_placeholder_thumbnail, make_rounded_thumbnail
from src.ui.theme import FONT_FAMILY, Palette, RADIUS_CARD, RADIUS_CONTROL, RADIUS_PILL
from src.ui.widgets import ExpandableDescription, NotificationBanner, fetch_thumbnail_bytes

logger = logging.getLogger(__name__)


class MainWindow(ctk.CTk):
    """Modern, minimal dark-theme YouTube downloader desktop window."""

    def __init__(self) -> None:
        super().__init__()

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        self.title(APP_NAME)
        self.geometry("880x780")
        self.minsize(760, 660)
        self.configure(fg_color=Palette.BG_APP)
        self._apply_window_icon()

        # Core services & state
        self._settings: AppSettings = load_settings()
        self._output_dir: Path = self._settings.resolved_download_dir()
        self._deps: DependencyStatus = check_dependencies()
        self._analyzer = VideoAnalyzer()
        self._downloader = VideoDownloader()

        self._event_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._metadata: VideoMetadata | None = None
        self._current_request_video_id: str | None = None
        self._cancel_event: threading.Event | None = None
        self._is_analyzing = False
        self._is_downloading = False
        self._last_result: DownloadResult | None = None

        # Smooth progress animation state
        self._display_percent = 0.0
        self._target_percent = 0.0

        # Option lookup maps
        self._container_label_to_ext: dict[str, str] = {}
        self._res_label_to_key: dict[str, tuple[int, int]] = {}
        self._codec_label_to_opt: dict[str, VideoFormatOption] = {}
        self._audio_container_label_to_ext: dict[str, str] = {}
        self._audio_label_to_opt: dict[str, AudioFormatOption] = {}

        self._selected_video_option: VideoFormatOption | None = None
        self._selected_audio_option: AudioFormatOption | None = None
        self._placeholder_thumb = make_placeholder_thumbnail()

        self._build_layout()
        self._update_dependency_badge()
        self.after(40, self._poll_events)
        self.after(33, self._animate_progress)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _apply_window_icon(self) -> None:
        if platform.system() != "Windows":
            return
        roots = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(Path(meipass))
        roots.append(Path(__file__).resolve().parents[2])
        for root in roots:
            ico_path = root / "assets" / "youtube_whisperer.ico"
            if ico_path.is_file():
                try:
                    self.iconbitmap(str(ico_path))
                except Exception:  # noqa: BLE001
                    pass
                break

    def _build_layout(self) -> None:
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._scroll = ctk.CTkScrollableFrame(
            self,
            fg_color=Palette.BG_APP,
            scrollbar_button_color=Palette.BG_ELEVATED,
            scrollbar_button_hover_color=Palette.BG_HOVER,
        )
        self._scroll.grid(row=0, column=0, sticky="nsew")
        self._scroll.grid_columnconfigure(0, weight=1)

        self._build_header()
        self._build_url_card()

        self._banner = NotificationBanner(self._scroll)
        self._build_empty_state()
        self._build_video_card()
        self._build_options_card()
        self._build_progress_card()

        if not self._deps.all_ready:
            self._banner.show(self._deps.summary_message(), level="warning")

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self._scroll, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(18, 12))
        header.grid_columnconfigure(1, weight=1)

        logo_label = ctk.CTkLabel(header, text="", image=get_icon("logo", Palette.ACCENT, 34))
        logo_label.grid(row=0, column=0, rowspan=2, padx=(0, 12), sticky="w")

        title_label = ctk.CTkLabel(
            header,
            text=APP_NAME,
            font=ctk.CTkFont(family=FONT_FAMILY, size=20, weight="bold"),
            text_color=Palette.TEXT_PRIMARY,
            anchor="w",
        )
        title_label.grid(row=0, column=1, sticky="sw")

        subtitle_label = ctk.CTkLabel(
            header,
            text=f"Minimal video & audio downloader  ·  v{APP_VERSION}",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=Palette.TEXT_MUTED,
            anchor="w",
        )
        subtitle_label.grid(row=1, column=1, sticky="nw")

        self._dep_badge = ctk.CTkButton(
            header,
            text="Checking...",
            height=28,
            corner_radius=RADIUS_PILL,
            fg_color=Palette.BG_ELEVATED,
            hover_color=Palette.BG_HOVER,
            border_width=1,
            border_color=Palette.BORDER_SUBTLE,
            text_color=Palette.TEXT_SECONDARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._on_dependency_badge_clicked,
        )
        self._dep_badge.grid(row=0, column=2, rowspan=2, sticky="e")

    def _build_url_card(self) -> None:
        card = ctk.CTkFrame(
            self._scroll,
            fg_color=Palette.BG_CARD,
            border_color=Palette.BORDER_SUBTLE,
            border_width=1,
            corner_radius=RADIUS_CARD,
        )
        card.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 12))
        card.grid_columnconfigure(0, weight=1)

        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.grid(row=0, column=0, sticky="ew", padx=14, pady=14)
        inner.grid_columnconfigure(0, weight=1)

        self._url_entry = ctk.CTkEntry(
            inner,
            height=42,
            corner_radius=RADIUS_CONTROL,
            fg_color=Palette.BG_INPUT,
            border_color=Palette.BORDER_SUBTLE,
            border_width=1,
            text_color=Palette.TEXT_PRIMARY,
            placeholder_text="Paste a YouTube video URL (youtube.com/watch?v=... or youtu.be/...)",
            placeholder_text_color=Palette.TEXT_MUTED,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
        )
        self._url_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self._url_entry.bind("<Return>", lambda _e: self._on_analyze_clicked())

        self._paste_btn = ctk.CTkButton(
            inner,
            text="Paste",
            image=get_icon("paste", Palette.TEXT_PRIMARY, 15),
            compound="left",
            width=92,
            height=42,
            corner_radius=RADIUS_CONTROL,
            fg_color=Palette.BG_ELEVATED,
            hover_color=Palette.BG_HOVER,
            border_width=1,
            border_color=Palette.BORDER_SUBTLE,
            text_color=Palette.TEXT_PRIMARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            command=self._on_paste_clicked,
        )
        self._paste_btn.grid(row=0, column=1, padx=(0, 8))

        self._analyze_btn = ctk.CTkButton(
            inner,
            text="Analyze",
            image=get_icon("analyze", "#FFFFFF", 15),
            compound="left",
            width=116,
            height=42,
            corner_radius=RADIUS_CONTROL,
            fg_color=Palette.ACCENT,
            hover_color=Palette.ACCENT_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            command=self._on_analyze_clicked,
        )
        self._analyze_btn.grid(row=0, column=2)

    def _build_empty_state(self) -> None:
        self._empty_card = ctk.CTkFrame(
            self._scroll,
            fg_color=Palette.BG_CARD,
            border_color=Palette.BORDER_SUBTLE,
            border_width=1,
            corner_radius=RADIUS_CARD,
        )
        self._empty_card.grid(row=3, column=0, sticky="ew", padx=20, pady=(4, 14))
        self._empty_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self._empty_card,
            text="Ready when you are",
            font=ctk.CTkFont(family=FONT_FAMILY, size=16, weight="bold"),
            text_color=Palette.TEXT_PRIMARY,
        ).grid(row=0, column=0, padx=24, pady=(28, 6))

        ctk.CTkLabel(
            self._empty_card,
            text="Paste a YouTube link above and click Analyze to inspect resolutions, codecs, HDR support, and file sizes.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            text_color=Palette.TEXT_SECONDARY,
            wraplength=560,
        ).grid(row=1, column=0, padx=24, pady=(0, 18))

        steps_frame = ctk.CTkFrame(self._empty_card, fg_color=Palette.BG_ELEVATED, corner_radius=RADIUS_CONTROL)
        steps_frame.grid(row=2, column=0, padx=24, pady=(0, 28))
        ctk.CTkLabel(
            steps_frame,
            text="1. Paste URL   →   2. Analyze   →   3. Choose Quality   →   4. Download",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=Palette.TEXT_SECONDARY,
        ).grid(row=0, column=0, padx=18, pady=10)

    def _build_video_card(self) -> None:
        self._video_card = ctk.CTkFrame(
            self._scroll,
            fg_color=Palette.BG_CARD,
            border_color=Palette.BORDER_SUBTLE,
            border_width=1,
            corner_radius=RADIUS_CARD,
        )
        self._video_card.grid_columnconfigure(1, weight=1)

        # Left column: thumbnail + overlay badges
        thumb_wrap = ctk.CTkFrame(self._video_card, fg_color="transparent")
        thumb_wrap.grid(row=0, column=0, padx=(16, 16), pady=16, sticky="nw")

        self._thumb_label = ctk.CTkLabel(thumb_wrap, text="", image=self._placeholder_thumb)
        self._thumb_label.grid(row=0, column=0)

        badge_row = ctk.CTkFrame(thumb_wrap, fg_color="transparent")
        badge_row.grid(row=1, column=0, sticky="ew", pady=(8, 0))

        self._duration_badge = ctk.CTkLabel(
            badge_row,
            text="--:--",
            fg_color=Palette.BG_ELEVATED,
            corner_radius=6,
            padx=8,
            pady=3,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=Palette.TEXT_PRIMARY,
        )
        self._duration_badge.pack(side="left", padx=(0, 6))

        self._hdr_badge = ctk.CTkLabel(
            badge_row,
            text="SDR",
            fg_color=Palette.BG_ELEVATED,
            corner_radius=6,
            padx=8,
            pady=3,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=Palette.TEXT_SECONDARY,
        )
        self._hdr_badge.pack(side="left")

        # Right column: title, channel, upload date, technical specs, expandable description
        info_col = ctk.CTkFrame(self._video_card, fg_color="transparent")
        info_col.grid(row=0, column=1, padx=(0, 16), pady=16, sticky="nsew")
        info_col.grid_columnconfigure(0, weight=1)

        self._video_title_label = ctk.CTkLabel(
            info_col,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=16, weight="bold"),
            text_color=Palette.TEXT_PRIMARY,
            justify="left",
            anchor="w",
            wraplength=510,
        )
        self._video_title_label.grid(row=0, column=0, sticky="ew")

        self._channel_meta_label = ctk.CTkLabel(
            info_col,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=Palette.TEXT_SECONDARY,
            anchor="w",
        )
        self._channel_meta_label.grid(row=1, column=0, sticky="ew", pady=(4, 10))

        specs_box = ctk.CTkFrame(
            info_col,
            fg_color=Palette.BG_ELEVATED,
            border_color=Palette.BORDER_SUBTLE,
            border_width=1,
            corner_radius=RADIUS_CONTROL,
        )
        specs_box.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        specs_box.grid_columnconfigure(1, weight=1)

        self._res_summary_label = self._add_spec_row(specs_box, 0, "Resolutions")
        self._codec_summary_label = self._add_spec_row(specs_box, 1, "Formats & Codecs")
        self._audio_summary_label = self._add_spec_row(specs_box, 2, "Audio Streams")

        self._description_widget = ExpandableDescription(info_col)
        self._description_widget.grid(row=3, column=0, sticky="ew")

    def _add_spec_row(self, parent: ctk.CTkFrame, row: int, key_text: str) -> ctk.CTkLabel:
        key_lbl = ctk.CTkLabel(
            parent,
            text=key_text,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=Palette.TEXT_MUTED,
            anchor="w",
            width=116,
        )
        key_lbl.grid(row=row, column=0, padx=(10, 8), pady=(6 if row == 0 else 2, 6 if row == 2 else 2), sticky="nw")

        val_lbl = ctk.CTkLabel(
            parent,
            text="--",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=Palette.TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=370,
        )
        val_lbl.grid(row=row, column=1, padx=(0, 10), pady=(6 if row == 0 else 2, 6 if row == 2 else 2), sticky="ew")
        return val_lbl

    def _build_options_card(self) -> None:
        self._options_card = ctk.CTkFrame(
            self._scroll,
            fg_color=Palette.BG_CARD,
            border_color=Palette.BORDER_SUBTLE,
            border_width=1,
            corner_radius=RADIUS_CARD,
        )
        self._options_card.grid_columnconfigure(0, weight=1)

        inner = ctk.CTkFrame(self._options_card, fg_color="transparent")
        inner.grid(row=0, column=0, sticky="ew", padx=16, pady=16)
        inner.grid_columnconfigure(0, weight=1)

        # Header row inside options card: Mode switch + Estimated Size pill
        top_row = ctk.CTkFrame(inner, fg_color="transparent")
        top_row.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        top_row.grid_columnconfigure(1, weight=1)

        self._mode_var = ctk.StringVar(value="Video")
        self._mode_switch = ctk.CTkSegmentedButton(
            top_row,
            values=["Video", "Audio Only"],
            variable=self._mode_var,
            command=self._on_mode_changed,
            height=34,
            corner_radius=RADIUS_CONTROL,
            fg_color=Palette.BG_INPUT,
            selected_color=Palette.ACCENT,
            selected_hover_color=Palette.ACCENT_HOVER,
            unselected_color=Palette.BG_INPUT,
            unselected_hover_color=Palette.BG_HOVER,
            text_color=Palette.TEXT_PRIMARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
        )
        self._mode_switch.grid(row=0, column=0, sticky="w")

        self._est_size_badge = ctk.CTkLabel(
            top_row,
            text="Estimated Size: --",
            fg_color=Palette.ACCENT_SOFT,
            corner_radius=RADIUS_PILL,
            padx=12,
            pady=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=Palette.TEXT_PRIMARY,
        )
        self._est_size_badge.grid(row=0, column=2, sticky="e")

        # Video selectors container
        self._video_controls = ctk.CTkFrame(inner, fg_color="transparent")
        self._video_controls.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        self._video_controls.grid_columnconfigure((0, 1, 2), weight=1)

        self._video_format_var = ctk.StringVar(value="")
        self._video_res_var = ctk.StringVar(value="")
        self._video_codec_var = ctk.StringVar(value="")

        self._video_format_menu = self._create_labeled_dropdown(
            self._video_controls, 0, "Format", self._video_format_var, self._on_video_format_changed
        )
        self._video_res_menu = self._create_labeled_dropdown(
            self._video_controls, 1, "Resolution", self._video_res_var, self._on_video_res_changed
        )
        self._video_codec_menu = self._create_labeled_dropdown(
            self._video_controls, 2, "Codec", self._video_codec_var, self._on_video_codec_changed
        )

        # Audio selectors container
        self._audio_controls = ctk.CTkFrame(inner, fg_color="transparent")
        self._audio_controls.grid_columnconfigure((0, 1), weight=1)

        self._audio_format_var = ctk.StringVar(value="")
        self._audio_quality_var = ctk.StringVar(value="")

        self._audio_format_menu = self._create_labeled_dropdown(
            self._audio_controls, 0, "Audio Format", self._audio_format_var, self._on_audio_format_changed
        )
        self._audio_quality_menu = self._create_labeled_dropdown(
            self._audio_controls, 1, "Bitrate / Quality", self._audio_quality_var, self._on_audio_quality_changed
        )

        # Destination folder row
        dest_row = ctk.CTkFrame(inner, fg_color=Palette.BG_ELEVATED, corner_radius=RADIUS_CONTROL)
        dest_row.grid(row=2, column=0, sticky="ew", pady=(0, 14))
        dest_row.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            dest_row,
            text="Save to",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=Palette.TEXT_MUTED,
        ).grid(row=0, column=0, padx=(12, 8), pady=10, sticky="w")

        self._dest_label = ctk.CTkLabel(
            dest_row,
            text=str(self._output_dir),
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=Palette.TEXT_SECONDARY,
            anchor="w",
        )
        self._dest_label.grid(row=0, column=1, padx=(0, 8), pady=10, sticky="ew")

        self._browse_btn = ctk.CTkButton(
            dest_row,
            text="Browse",
            image=get_icon("folder", Palette.TEXT_PRIMARY, 14),
            compound="left",
            width=96,
            height=30,
            corner_radius=8,
            fg_color=Palette.BG_INPUT,
            hover_color=Palette.BG_HOVER,
            border_width=1,
            border_color=Palette.BORDER_SUBTLE,
            text_color=Palette.TEXT_PRIMARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self._on_browse_clicked,
        )
        self._browse_btn.grid(row=0, column=2, padx=(0, 8), pady=6, sticky="e")

        # Download & Cancel actions
        action_row = ctk.CTkFrame(inner, fg_color="transparent")
        action_row.grid(row=3, column=0, sticky="ew")
        action_row.grid_columnconfigure(0, weight=1)

        self._download_btn = ctk.CTkButton(
            action_row,
            text="Download",
            image=get_icon("download", "#FFFFFF", 16),
            compound="left",
            height=44,
            corner_radius=RADIUS_CONTROL,
            fg_color=Palette.ACCENT,
            hover_color=Palette.ACCENT_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            command=self._on_download_clicked,
        )
        self._download_btn.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self._cancel_btn = ctk.CTkButton(
            action_row,
            text="Cancel",
            image=get_icon("cancel", Palette.TEXT_PRIMARY, 15),
            compound="left",
            width=112,
            height=44,
            corner_radius=RADIUS_CONTROL,
            fg_color=Palette.BG_ELEVATED,
            hover_color=Palette.ERROR_HOVER,
            border_width=1,
            border_color=Palette.BORDER_SUBTLE,
            text_color=Palette.TEXT_PRIMARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            state="disabled",
            command=self._on_cancel_clicked,
        )
        self._cancel_btn.grid(row=0, column=1)

    def _create_labeled_dropdown(
        self,
        parent: ctk.CTkFrame,
        column: int,
        label_text: str,
        variable: ctk.StringVar,
        command: Any,
    ) -> ctk.CTkOptionMenu:
        wrapper = ctk.CTkFrame(parent, fg_color="transparent")
        pad_right = 10 if column < 2 else 0
        wrapper.grid(row=0, column=column, sticky="ew", padx=(0, pad_right))
        wrapper.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            wrapper,
            text=label_text,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=Palette.TEXT_MUTED,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 4))

        menu = ctk.CTkOptionMenu(
            wrapper,
            variable=variable,
            values=[""],
            command=command,
            height=36,
            corner_radius=RADIUS_CONTROL,
            fg_color=Palette.BG_INPUT,
            button_color=Palette.BG_ELEVATED,
            button_hover_color=Palette.BG_HOVER,
            dropdown_fg_color=Palette.BG_ELEVATED,
            dropdown_hover_color=Palette.ACCENT,
            dropdown_text_color=Palette.TEXT_PRIMARY,
            text_color=Palette.TEXT_PRIMARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            dynamic_resizing=False,
        )
        menu.grid(row=1, column=0, sticky="ew")
        return menu

    def _build_progress_card(self) -> None:
        self._progress_card = ctk.CTkFrame(
            self._scroll,
            fg_color=Palette.BG_CARD,
            border_color=Palette.BORDER_SUBTLE,
            border_width=1,
            corner_radius=RADIUS_CARD,
        )
        self._progress_card.grid_columnconfigure(0, weight=1)

        inner = ctk.CTkFrame(self._progress_card, fg_color="transparent")
        inner.grid(row=0, column=0, sticky="ew", padx=16, pady=16)
        inner.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(inner, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        top.grid_columnconfigure(0, weight=1)

        self._progress_status_label = ctk.CTkLabel(
            top,
            text="Preparing download...",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=Palette.TEXT_PRIMARY,
            anchor="w",
        )
        self._progress_status_label.grid(row=0, column=0, sticky="w")

        self._progress_percent_label = ctk.CTkLabel(
            top,
            text="0.0%",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=Palette.ACCENT,
            anchor="e",
        )
        self._progress_percent_label.grid(row=0, column=1, sticky="e")

        self._progress_bar = ctk.CTkProgressBar(
            inner,
            height=10,
            corner_radius=5,
            fg_color=Palette.BG_INPUT,
            progress_color=Palette.ACCENT,
        )
        self._progress_bar.set(0.0)
        self._progress_bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        self._telemetry_label = ctk.CTkLabel(
            inner,
            text="Speed: -- MB/s   ·   Size: -- / --   ·   Remaining: --:--",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=Palette.TEXT_SECONDARY,
            anchor="w",
        )
        self._telemetry_label.grid(row=2, column=0, sticky="w")

        self._completion_actions = ctk.CTkFrame(inner, fg_color="transparent")
        self._open_file_btn = ctk.CTkButton(
            self._completion_actions,
            text="Open File",
            image=get_icon("open_file", "#FFFFFF", 14),
            compound="left",
            height=34,
            corner_radius=8,
            fg_color=Palette.SUCCESS,
            hover_color=Palette.SUCCESS_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self._on_open_file_clicked,
        )
        self._open_file_btn.pack(side="left", padx=(0, 8))

        self._open_folder_btn = ctk.CTkButton(
            self._completion_actions,
            text="Open Folder",
            image=get_icon("folder", Palette.TEXT_PRIMARY, 14),
            compound="left",
            height=34,
            corner_radius=8,
            fg_color=Palette.BG_ELEVATED,
            hover_color=Palette.BG_HOVER,
            border_width=1,
            border_color=Palette.BORDER_SUBTLE,
            text_color=Palette.TEXT_PRIMARY,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self._on_open_folder_clicked,
        )
        self._open_folder_btn.pack(side="left")

    # ------------------------------------------------------------------
    # Dependency status & UI Helpers
    # ------------------------------------------------------------------
    def _update_dependency_badge(self) -> None:
        if self._deps.all_ready:
            self._dep_badge.configure(
                text="FFmpeg Ready",
                image=get_icon("check", Palette.SUCCESS, 13),
                compound="left",
                fg_color=Palette.SUCCESS_BG,
                border_color=Palette.SUCCESS_BORDER,
                text_color=Palette.SUCCESS,
            )
        else:
            self._dep_badge.configure(
                text="FFmpeg Missing",
                image=get_icon("alert", Palette.WARNING, 13),
                compound="left",
                fg_color=Palette.WARNING_BG,
                border_color=Palette.WARNING_BORDER,
                text_color=Palette.WARNING,
            )

    def _on_dependency_badge_clicked(self) -> None:
        self._deps = check_dependencies()
        self._update_dependency_badge()
        if self._deps.all_ready:
            self._banner.show(
                f"yt-dlp {self._deps.yt_dlp_version or ''} and FFmpeg are ready.",
                level="success",
            )
        else:
            self._banner.show(
                f"{self._deps.summary_message()}. Install FFmpeg (e.g. 'winget install Gyan.FFmpeg') and restart.",
                level="warning",
            )

    def _set_controls_locked(self, locked: bool) -> None:
        state = "disabled" if locked else "normal"
        self._url_entry.configure(state=state)
        self._paste_btn.configure(state=state)
        self._analyze_btn.configure(state=state)
        self._mode_switch.configure(state=state)
        self._video_format_menu.configure(state=state)
        self._video_res_menu.configure(state=state)
        self._video_codec_menu.configure(state=state)
        self._audio_format_menu.configure(state=state)
        self._audio_quality_menu.configure(state=state)
        self._browse_btn.configure(state=state)
        self._download_btn.configure(state=state)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _on_paste_clicked(self) -> None:
        if self._is_analyzing or self._is_downloading:
            return
        try:
            clip = self.clipboard_get()
        except Exception:  # noqa: BLE001
            self._banner.show("Clipboard is empty or does not contain text.", level="info")
            return

        cleaned = str(clip).strip()
        if not cleaned:
            self._banner.show("Clipboard is empty.", level="info")
            return

        self._url_entry.delete(0, "end")
        self._url_entry.insert(0, cleaned)
        self._url_entry.focus_set()
        self._banner.hide()

    def _on_analyze_clicked(self) -> None:
        if self._is_analyzing or self._is_downloading:
            return

        raw_url = self._url_entry.get().strip()
        try:
            validated = validate_youtube_url(raw_url)
        except UrlValidationError as exc:
            self._banner.show(str(exc), level="error")
            return

        self._banner.hide()
        self._is_analyzing = True
        self._current_request_video_id = validated.video_id
        self._analyze_btn.configure(text="Analyzing...", state="disabled")
        self._download_btn.configure(state="disabled")

        def worker() -> None:
            try:
                meta = self._analyzer.analyze(validated.canonical_url)
                self._event_queue.put(("analysis_success", (validated.video_id, meta)))
            except Exception as exc:  # noqa: BLE001
                self._event_queue.put(("analysis_error", (validated.video_id, str(exc))))

        threading.Thread(target=worker, daemon=True).start()

    def _on_browse_clicked(self) -> None:
        if self._is_downloading:
            return
        chosen = ctk.filedialog.askdirectory(initialdir=str(self._output_dir), title="Choose Download Folder")
        if not chosen:
            return
        self._output_dir = Path(chosen)
        self._dest_label.configure(text=str(self._output_dir))
        self._settings.download_dir = str(self._output_dir)
        save_settings(self._settings)

    def _on_download_clicked(self) -> None:
        if self._is_downloading or self._is_analyzing or self._metadata is None:
            return

        mode = "video" if self._mode_var.get() == "Video" else "audio"
        if mode == "video" and self._selected_video_option is None:
            self._banner.show("Please select an available video resolution and format.", level="error")
            return
        if mode == "audio" and self._selected_audio_option is None:
            self._banner.show("Please select an available audio format and bitrate.", level="error")
            return

        request = DownloadRequest(
            metadata=self._metadata,
            mode=mode,
            output_dir=self._output_dir,
            video_option=self._selected_video_option if mode == "video" else None,
            audio_option=self._selected_audio_option if mode == "audio" else None,
        )

        self._banner.hide()
        self._last_result = None
        self._completion_actions.grid_forget()
        self._is_downloading = True
        self._cancel_event = threading.Event()
        self._display_percent = 0.0
        self._target_percent = 0.0
        self._progress_bar.configure(progress_color=Palette.ACCENT)
        self._progress_bar.set(0.0)
        self._progress_percent_label.configure(text="0.0%", text_color=Palette.ACCENT)
        self._progress_status_label.configure(text="Preparing download...")
        self._telemetry_label.configure(text="Speed: -- MB/s   ·   Size: -- / --   ·   Remaining: --:--")

        if not self._progress_card.winfo_ismapped():
            self._progress_card.grid(row=6, column=0, sticky="ew", padx=20, pady=(0, 20))

        self._set_controls_locked(True)
        self._cancel_btn.configure(state="normal")

        cancel_ev = self._cancel_event

        def progress_cb(prog: DownloadProgress) -> None:
            self._event_queue.put(("download_progress", prog))

        def worker() -> None:
            result = self._downloader.download(request, progress_cb, cancel_ev)
            self._event_queue.put(("download_finished", result))

        threading.Thread(target=worker, daemon=True).start()

    def _on_cancel_clicked(self) -> None:
        if not self._is_downloading or self._cancel_event is None:
            return
        self._cancel_event.set()
        self._cancel_btn.configure(state="disabled")
        self._progress_status_label.configure(text="Cancelling download...")

    def _on_open_file_clicked(self) -> None:
        if not self._last_result or not self._last_result.output_file:
            return
        target = self._last_result.output_file
        if not target.exists():
            self._banner.show("The downloaded file could not be found (it may have been moved).", level="warning")
            return
        self._open_path(target)

    def _on_open_folder_clicked(self) -> None:
        if not self._last_result:
            folder = self._output_dir
            file_target = None
        else:
            folder = self._last_result.output_dir or self._output_dir
            file_target = self._last_result.output_file

        if platform.system() == "Windows" and file_target and file_target.exists():
            try:
                subprocess.Popen(["explorer", "/select,", str(file_target)])
                return
            except OSError:
                pass
        if folder.exists():
            self._open_path(folder)

    @staticmethod
    def _open_path(path: Path) -> None:
        system = platform.system()
        try:
            if system == "Windows":
                os.startfile(str(path))  # type: ignore[attr-defined]
            elif system == "Darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to open path %s: %s", path, exc)

    # ------------------------------------------------------------------
    # Option Selection & Metadata Population
    # ------------------------------------------------------------------
    def _populate_metadata(self, meta: VideoMetadata) -> None:
        self._metadata = meta

        # Hide empty state, show video & options cards
        if self._empty_card.winfo_ismapped():
            self._empty_card.grid_forget()
        self._video_card.grid(row=4, column=0, sticky="ew", padx=20, pady=(0, 12))
        self._options_card.grid(row=5, column=0, sticky="ew", padx=20, pady=(0, 12))

        self._thumb_label.configure(image=self._placeholder_thumb)
        self._duration_badge.configure(text=meta.duration_display)

        if meta.has_hdr:
            hdr_text = " · ".join(meta.hdr_labels) if meta.hdr_labels else "HDR"
            self._hdr_badge.configure(
                text=f"HDR ({hdr_text})",
                fg_color=Palette.HDR_BG,
                text_color=Palette.HDR_GOLD,
            )
        else:
            self._hdr_badge.configure(
                text="SDR",
                fg_color=Palette.BG_ELEVATED,
                text_color=Palette.TEXT_MUTED,
            )

        self._video_title_label.configure(text=meta.title)
        self._channel_meta_label.configure(
            text=f"{meta.channel}  ·  Uploaded {meta.upload_date_display}  ·  Duration {meta.duration_display}"
        )

        self._res_summary_label.configure(
            text=" · ".join(meta.available_resolutions) if meta.available_resolutions else "None"
        )
        fmt_part = " · ".join(meta.available_containers) if meta.available_containers else "None"
        codec_part = " · ".join(meta.available_codecs) if meta.available_codecs else "None"
        self._codec_summary_label.configure(text=f"{fmt_part}  ({codec_part})")
        self._audio_summary_label.configure(
            text=" · ".join(meta.source_audio_streams[:4]) if meta.source_audio_streams else "Audio included in video"
        )
        self._description_widget.set_description(meta.description)

        # Fetch thumbnail asynchronously
        if meta.thumbnail_url:
            vid = meta.video_id
            turl = meta.thumbnail_url

            def thumb_worker() -> None:
                raw_bytes = fetch_thumbnail_bytes(turl)
                if raw_bytes:
                    self._event_queue.put(("thumbnail_ready", (vid, raw_bytes)))

            threading.Thread(target=thumb_worker, daemon=True).start()

        # Populate format & quality controls
        self._populate_video_selectors()
        self._populate_audio_selectors()

        if not meta.video_options and meta.audio_options:
            self._mode_var.set("Audio Only")
        elif self._settings.preferred_mode == "audio" and meta.audio_options:
            self._mode_var.set("Audio Only")
        else:
            self._mode_var.set("Video")
        self._apply_mode_visibility()

    def _populate_video_selectors(self) -> None:
        self._container_label_to_ext.clear()
        self._res_label_to_key.clear()
        self._codec_label_to_opt.clear()
        self._selected_video_option = None

        if not self._metadata or not self._metadata.video_options:
            self._video_format_menu.configure(values=["Unavailable"])
            self._video_format_var.set("Unavailable")
            self._video_res_menu.configure(values=["Unavailable"])
            self._video_res_var.set("Unavailable")
            self._video_codec_menu.configure(values=["Unavailable"])
            self._video_codec_var.set("Unavailable")
            return

        containers_ordered: list[str] = []
        for opt in self._metadata.video_options:
            if opt.container not in containers_ordered:
                containers_ordered.append(opt.container)
        containers_ordered.sort(key=lambda c: (0 if c == "mp4" else 1, c))

        labels: list[str] = []
        for ext in containers_ordered:
            label = "MP4 (Recommended)" if ext == "mp4" else ext.upper()
            self._container_label_to_ext[label] = ext
            labels.append(label)

        self._video_format_menu.configure(values=labels)
        preferred = self._settings.preferred_video_format
        default_label = next(
            (lbl for lbl, ext in self._container_label_to_ext.items() if ext == preferred),
            labels[0],
        )
        self._video_format_var.set(default_label)
        self._on_video_format_changed(default_label)

    def _on_video_format_changed(self, chosen_label: str) -> None:
        ext = self._container_label_to_ext.get(chosen_label)
        if not ext or not self._metadata:
            return
        self._settings.preferred_video_format = ext
        save_settings(self._settings)

        matching = [opt for opt in self._metadata.video_options if opt.container == ext]
        # Group by (height, fps_bucket) preserving highest resolution first
        res_groups: dict[tuple[int, int], list[VideoFormatOption]] = {}
        for opt in matching:
            fps_bucket = 60 if (opt.fps and opt.fps >= 48) else 30
            key = (opt.height, fps_bucket)
            res_groups.setdefault(key, []).append(opt)

        sorted_keys = sorted(res_groups.keys(), key=lambda k: (-k[0], -k[1]))
        self._res_label_to_key.clear()
        res_labels: list[str] = []
        for key in sorted_keys:
            variants = sorted(res_groups[key], key=lambda o: o.compatibility_rank)
            best = variants[0]
            fps_text = f" {best.fps}fps" if best.fps and best.fps > 30 else ""
            hdr_text = " · HDR" if any(v.is_hdr for v in variants) else ""
            lbl = f"{best.resolution_label}{fps_text}{hdr_text} · {best.size_label}"
            self._res_label_to_key[lbl] = key
            res_labels.append(lbl)

        self._video_res_menu.configure(values=res_labels)
        # Default to 1080p if available, otherwise highest available resolution
        default_res = next((r for r in res_labels if r.startswith("1080p")), res_labels[0])
        self._video_res_var.set(default_res)
        self._on_video_res_changed(default_res)

    def _on_video_res_changed(self, chosen_res_label: str) -> None:
        ext = self._container_label_to_ext.get(self._video_format_var.get())
        key = self._res_label_to_key.get(chosen_res_label)
        if not ext or not key or not self._metadata:
            return

        target_height, target_fps_bucket = key
        variants = [
            opt
            for opt in self._metadata.video_options
            if opt.container == ext
            and opt.height == target_height
            and (60 if (opt.fps and opt.fps >= 48) else 30) == target_fps_bucket
        ]
        variants.sort(key=lambda o: o.compatibility_rank)

        self._codec_label_to_opt.clear()
        codec_labels: list[str] = []
        for opt in variants:
            hdr_tag = f" {opt.dynamic_range}" if opt.is_hdr else ""
            compat_tag = " (Compatible)" if opt.compatibility_rank == 0 else ""
            lbl = f"{opt.video_codec}{hdr_tag}{compat_tag} · {opt.size_label}"
            # Disambiguate if rare collision occurs
            if lbl in self._codec_label_to_opt:
                lbl = f"{lbl} [{opt.format_id}]"
            self._codec_label_to_opt[lbl] = opt
            codec_labels.append(lbl)

        self._video_codec_menu.configure(values=codec_labels)
        self._video_codec_var.set(codec_labels[0])
        self._on_video_codec_changed(codec_labels[0])

    def _on_video_codec_changed(self, chosen_codec_label: str) -> None:
        self._selected_video_option = self._codec_label_to_opt.get(chosen_codec_label)
        self._refresh_selection_summary()

    def _populate_audio_selectors(self) -> None:
        self._audio_container_label_to_ext.clear()
        self._audio_label_to_opt.clear()
        self._selected_audio_option = None

        if not self._metadata or not self._metadata.audio_options:
            self._audio_format_menu.configure(values=["Unavailable"])
            self._audio_format_var.set("Unavailable")
            self._audio_quality_menu.configure(values=["Unavailable"])
            self._audio_quality_var.set("Unavailable")
            return

        containers: list[str] = []
        for opt in self._metadata.audio_options:
            if opt.target_container not in containers:
                containers.append(opt.target_container)

        labels: list[str] = []
        for ext in containers:
            lbl = "M4A (AAC · Fast)" if ext == "m4a" else "MP3 (Universal · FFmpeg)"
            self._audio_container_label_to_ext[lbl] = ext
            labels.append(lbl)

        self._audio_format_menu.configure(values=labels)
        preferred = self._settings.preferred_audio_format
        default_lbl = next(
            (lbl for lbl, ext in self._audio_container_label_to_ext.items() if ext == preferred),
            labels[0],
        )
        self._audio_format_var.set(default_lbl)
        self._on_audio_format_changed(default_lbl)

    def _on_audio_format_changed(self, chosen_label: str) -> None:
        ext = self._audio_container_label_to_ext.get(chosen_label)
        if not ext or not self._metadata:
            return
        self._settings.preferred_audio_format = ext
        save_settings(self._settings)

        matching = [opt for opt in self._metadata.audio_options if opt.target_container == ext]
        self._audio_label_to_opt.clear()
        q_labels: list[str] = []
        for opt in matching:
            lbl = f"{opt.display_label} · {opt.size_label}"
            self._audio_label_to_opt[lbl] = opt
            q_labels.append(lbl)

        self._audio_quality_menu.configure(values=q_labels)
        self._audio_quality_var.set(q_labels[0])
        self._on_audio_quality_changed(q_labels[0])

    def _on_audio_quality_changed(self, chosen_quality: str) -> None:
        self._selected_audio_option = self._audio_label_to_opt.get(chosen_quality)
        self._refresh_selection_summary()

    def _on_mode_changed(self, _value: str) -> None:
        mode = "video" if self._mode_var.get() == "Video" else "audio"
        self._settings.preferred_mode = mode
        save_settings(self._settings)
        self._apply_mode_visibility()

    def _apply_mode_visibility(self) -> None:
        if self._mode_var.get() == "Video":
            self._audio_controls.grid_forget()
            self._video_controls.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        else:
            self._video_controls.grid_forget()
            self._audio_controls.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        self._refresh_selection_summary()

    def _refresh_selection_summary(self) -> None:
        if self._mode_var.get() == "Video":
            opt = self._selected_video_option
            if opt is None:
                self._est_size_badge.configure(text="Estimated Size: Unavailable")
                self._download_btn.configure(text="Format Unavailable", state="disabled")
            else:
                self._est_size_badge.configure(text=f"Estimated Size: {opt.size_label}")
                self._download_btn.configure(
                    text=f"Download {opt.container.upper()} · {opt.resolution_label}",
                    state="normal" if not self._is_downloading and not self._is_analyzing else "disabled",
                )
        else:
            aopt = self._selected_audio_option
            if aopt is None:
                self._est_size_badge.configure(text="Estimated Size: Unavailable")
                self._download_btn.configure(text="Format Unavailable", state="disabled")
            else:
                self._est_size_badge.configure(text=f"Estimated Size: {aopt.size_label}")
                self._download_btn.configure(
                    text=f"Download {aopt.target_container.upper()} · {aopt.bitrate_kbps} kbps",
                    state="normal" if not self._is_downloading and not self._is_analyzing else "disabled",
                )

    # ------------------------------------------------------------------
    # Event Queue Polling & Smooth Progress Animation
    # ------------------------------------------------------------------
    def _poll_events(self) -> None:
        try:
            while True:
                event_type, payload = self._event_queue.get_nowait()
                self._handle_event(event_type, payload)
        except queue.Empty:
            pass
        self.after(40, self._poll_events)

    def _handle_event(self, event_type: str, payload: Any) -> None:
        if event_type == "analysis_success":
            vid, meta = payload
            if vid != self._current_request_video_id:
                return
            self._is_analyzing = False
            self._analyze_btn.configure(text="Analyze", state="normal")
            self._populate_metadata(meta)
        elif event_type == "analysis_error":
            vid, err_msg = payload
            if vid != self._current_request_video_id:
                return
            self._is_analyzing = False
            self._analyze_btn.configure(text="Analyze", state="normal")
            if self._metadata is not None:
                self._refresh_selection_summary()
            self._banner.show(err_msg, level="error")
        elif event_type == "thumbnail_ready":
            vid, raw_bytes = payload
            if self._metadata and self._metadata.video_id == vid:
                try:
                    ctk_thumb = make_rounded_thumbnail(raw_bytes)
                    self._thumb_label.configure(image=ctk_thumb)
                    self._thumb_label.image = ctk_thumb  # keep reference
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Thumbnail decode failed: %s", exc)
        elif event_type == "download_progress":
            prog: DownloadProgress = payload
            self._target_percent = max(0.0, min(100.0, prog.percent))
            if prog.status_text:
                self._progress_status_label.configure(text=prog.status_text)

            if prog.stage == "downloading":
                speed_str = format_speed(prog.speed_bytes_per_sec)
                dl_str = format_bytes(prog.downloaded_bytes) if prog.downloaded_bytes else "0 B"
                tot_str = format_bytes(prog.total_bytes) if prog.total_bytes else "--"
                eta_str = format_eta(prog.eta_seconds)
                self._telemetry_label.configure(
                    text=f"Speed: {speed_str}   ·   Size: {dl_str} / {tot_str}   ·   Remaining: {eta_str}"
                )
            elif prog.stage in ("merging", "converting"):
                self._telemetry_label.configure(text="Processing with FFmpeg — almost done...")
        elif event_type == "download_finished":
            result: DownloadResult = payload
            self._is_downloading = False
            self._last_result = result
            self._set_controls_locked(False)
            self._cancel_btn.configure(state="disabled")
            self._refresh_selection_summary()

            if result.success:
                self._target_percent = 100.0
                self._display_percent = 100.0
                self._progress_bar.configure(progress_color=Palette.SUCCESS)
                self._progress_bar.set(1.0)
                self._progress_percent_label.configure(text="100.0%", text_color=Palette.SUCCESS)
                self._progress_status_label.configure(text="Download complete!")
                filename = result.output_file.name if result.output_file else "media file"
                self._telemetry_label.configure(text=f"Saved to: {result.output_file or self._output_dir}")
                self._completion_actions.grid(row=3, column=0, sticky="w", pady=(12, 0))
                self._banner.show(f"Successfully downloaded '{filename}'.", level="success")
            elif result.cancelled:
                self._target_percent = 0.0
                self._display_percent = 0.0
                self._progress_bar.set(0.0)
                self._progress_percent_label.configure(text="0.0%", text_color=Palette.TEXT_MUTED)
                self._progress_status_label.configure(text="Download cancelled.")
                self._telemetry_label.configure(text="Cancelled by user. Partial files cleaned up.")
                self._banner.show("Download cancelled.", level="info")
            else:
                self._target_percent = 0.0
                self._display_percent = 0.0
                self._progress_bar.configure(progress_color=Palette.ERROR)
                self._progress_bar.set(0.0)
                self._progress_percent_label.configure(text="Failed", text_color=Palette.ERROR)
                self._progress_status_label.configure(text="Download failed.")
                err = result.error_message or "Download failed."
                self._telemetry_label.configure(text=err)
                self._banner.show(err, level="error")

    def _animate_progress(self) -> None:
        if self._is_downloading:
            diff = self._target_percent - self._display_percent
            if abs(diff) > 0.05:
                self._display_percent += diff * 0.28
            else:
                self._display_percent = self._target_percent
            self._progress_bar.set(max(0.0, min(1.0, self._display_percent / 100.0)))
            self._progress_percent_label.configure(text=f"{self._display_percent:.1f}%")
        self.after(33, self._animate_progress)


def run_app() -> None:
    """Launch the desktop GUI."""
    app = MainWindow()
    app.mainloop()
