"""Settings screen with live theme switching, preview swatches, defaults, and update checks."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.config import APP_FULL_NAME, APP_VERSION, get_default_download_dir
from src.core.dependencies import UpdateCheckResult, check_dependencies
from src.core.models import AppSettings
from src.ui.icons import get_ui_icon
from src.ui.themes import THEMES, ThemePalette
from src.ui.workers import UpdateCheckWorker, YtDlpUpgradeWorker


class _ThemePreviewCard(QPushButton):
    """Clickable theme selector card with live palette color swatches."""

    def __init__(self, theme: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self.theme_id = theme.id
        self._theme = theme
        self._selected = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(88)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(5)
        for hex_color in (theme.bg_app, theme.bg_card, theme.text_primary, theme.accent):
            dot = QFrame()
            dot.setFixedSize(16, 16)
            dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            dot.setStyleSheet(
                f"background-color: {hex_color}; border: 1px solid {theme.border_strong}; border-radius: 4px;"
            )
            swatch_row.addWidget(dot)
        swatch_row.addStretch(1)
        layout.addLayout(swatch_row)

        self._name_lbl = QLabel(theme.name)
        self._name_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self._name_lbl)

        self._sub_lbl = QLabel(theme.subtitle)
        self._sub_lbl.setWordWrap(True)
        self._sub_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self._sub_lbl)

    def set_selected(self, selected: bool, active_palette: ThemePalette) -> None:
        self._selected = selected
        border = active_palette.accent if selected else active_palette.border
        bw = 2 if selected else 1
        bg = active_palette.accent_soft if selected else active_palette.bg_card
        self.setStyleSheet(
            f"_ThemePreviewCard {{ background-color: {bg}; border: {bw}px solid {border}; border-radius: 9px; text-align: left; }}"
        )
        self._name_lbl.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {active_palette.text_primary}; background: transparent;"
        )
        self._sub_lbl.setStyleSheet(
            f"font-size: 11px; color: {active_palette.text_muted}; background: transparent;"
        )


class SettingsPage(QWidget):
    """Clean settings page for themes, download defaults, updates, and about info."""

    back_requested = Signal()
    theme_changed = Signal(str)
    settings_changed = Signal(object)  # AppSettings

    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._palette: ThemePalette | None = None
        self._theme_cards: dict[str, _ThemePreviewCard] = {}
        self._update_worker: UpdateCheckWorker | None = None
        self._upgrade_worker: YtDlpUpgradeWorker | None = None

        self._build_ui()
        self._load_values()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(14)

        # Top header
        top = QHBoxLayout()
        self._back_btn = QPushButton("Back")
        self._back_btn.setProperty("variant", "ghost")
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_btn.clicked.connect(self.back_requested.emit)
        top.addWidget(self._back_btn)

        title = QLabel("Settings")
        title.setProperty("role", "title")
        top.addWidget(title)
        top.addStretch(1)
        root.addLayout(top)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("ScrollContent")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 6, 8)
        cl.setSpacing(14)

        # 1. Theme selection card
        theme_card = QFrame()
        theme_card.setProperty("card", True)
        tl = QVBoxLayout(theme_card)
        tl.setContentsMargins(16, 14, 16, 16)
        tl.setSpacing(10)

        t_heading = QLabel("Appearance & Theme")
        t_heading.setProperty("role", "heading")
        tl.addWidget(t_heading)

        t_grid = QGridLayout()
        t_grid.setSpacing(10)
        for idx, (tid, palette) in enumerate(THEMES.items()):
            card = _ThemePreviewCard(palette)
            card.clicked.connect(lambda _c=False, chosen=tid: self._on_theme_picked(chosen))
            self._theme_cards[tid] = card
            t_grid.addWidget(card, idx // 3, idx % 3)
        tl.addLayout(t_grid)
        cl.addWidget(theme_card)

        # 2. Download defaults card
        dl_card = QFrame()
        dl_card.setProperty("card", True)
        dl_lay = QVBoxLayout(dl_card)
        dl_lay.setContentsMargins(16, 14, 16, 16)
        dl_lay.setSpacing(12)

        dl_heading = QLabel("Download Preferences")
        dl_heading.setProperty("role", "heading")
        dl_lay.addWidget(dl_heading)

        # Default folder row
        folder_row = QHBoxLayout()
        folder_lbl = QLabel("Default folder")
        folder_lbl.setFixedWidth(160)
        folder_lbl.setProperty("role", "subtitle")
        folder_row.addWidget(folder_lbl)

        self._dir_value_lbl = QLabel("")
        folder_row.addWidget(self._dir_value_lbl, 1)

        self._browse_btn = QPushButton("Browse")
        self._browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._browse_btn.clicked.connect(self._on_browse)
        folder_row.addWidget(self._browse_btn)
        dl_lay.addLayout(folder_row)

        # Default quality row
        q_row = QHBoxLayout()
        q_lbl = QLabel("Default video quality")
        q_lbl.setFixedWidth(160)
        q_lbl.setProperty("role", "subtitle")
        q_row.addWidget(q_lbl)

        self._quality_combo = QComboBox()
        self._quality_combo.addItems(["best", "2160p", "1440p", "1080p", "720p", "480p"])
        self._quality_combo.currentTextChanged.connect(self._on_quality_changed)
        q_row.addWidget(self._quality_combo, 1)
        dl_lay.addLayout(q_row)

        # Default format row
        f_row = QHBoxLayout()
        f_lbl = QLabel("Default file format")
        f_lbl.setFixedWidth(160)
        f_lbl.setProperty("role", "subtitle")
        f_row.addWidget(f_lbl)

        self._format_combo = QComboBox()
        self._format_combo.addItems(["mp4", "webm", "m4a", "mp3"])
        self._format_combo.currentTextChanged.connect(self._on_format_changed)
        f_row.addWidget(self._format_combo, 1)
        dl_lay.addLayout(f_row)

        self._auto_open_cb = QCheckBox("Automatically open download folder after completion")
        self._auto_open_cb.toggled.connect(self._on_auto_open_toggled)
        dl_lay.addWidget(self._auto_open_cb)

        cl.addWidget(dl_card)

        # 3. Updates, FFmpeg & About card
        about_card = QFrame()
        about_card.setProperty("card", True)
        al = QVBoxLayout(about_card)
        al.setContentsMargins(16, 14, 16, 16)
        al.setSpacing(10)

        a_heading = QLabel("Dependencies, Updates & About")
        a_heading.setProperty("role", "heading")
        al.addWidget(a_heading)

        deps = check_dependencies()
        ff_text = (
            f"FFmpeg: Available ({deps.ffmpeg_path})"
            if deps.ffmpeg_available
            else "FFmpeg: Not found (install FFmpeg and add it to PATH)"
        )
        self._ffmpeg_lbl = QLabel(ff_text)
        self._ffmpeg_lbl.setProperty("role", "subtitle")
        self._ffmpeg_lbl.setWordWrap(True)
        al.addWidget(self._ffmpeg_lbl)

        self._about_lbl = QLabel(
            f"{APP_FULL_NAME} v{APP_VERSION}  ·  yt-dlp {deps.yt_dlp_version or 'not found'}"
        )
        self._about_lbl.setProperty("role", "subtitle")
        al.addWidget(self._about_lbl)

        upd_row = QHBoxLayout()
        self._check_upd_btn = QPushButton("Check for Updates")
        self._check_upd_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._check_upd_btn.clicked.connect(self._on_check_updates)
        upd_row.addWidget(self._check_upd_btn)

        self._upgrade_ytdlp_btn = QPushButton("Update yt-dlp")
        self._upgrade_ytdlp_btn.setProperty("variant", "primary")
        self._upgrade_ytdlp_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._upgrade_ytdlp_btn.setVisible(False)
        self._upgrade_ytdlp_btn.clicked.connect(self._on_upgrade_ytdlp)
        upd_row.addWidget(self._upgrade_ytdlp_btn)

        upd_row.addStretch(1)
        al.addLayout(upd_row)

        self._update_status_lbl = QLabel("")
        self._update_status_lbl.setProperty("role", "muted")
        self._update_status_lbl.setWordWrap(True)
        al.addWidget(self._update_status_lbl)

        cl.addWidget(about_card)
        cl.addStretch(1)

        scroll.setWidget(content)
        root.addWidget(scroll, 1)

    def _load_values(self) -> None:
        resolved = self._settings.resolved_download_dir(get_default_download_dir())
        self._dir_value_lbl.setText(str(resolved))

        self._quality_combo.blockSignals(True)
        self._quality_combo.setCurrentText(self._settings.default_video_quality)
        self._quality_combo.blockSignals(False)

        self._format_combo.blockSignals(True)
        self._format_combo.setCurrentText(self._settings.default_file_format)
        self._format_combo.blockSignals(False)

        self._auto_open_cb.blockSignals(True)
        self._auto_open_cb.setChecked(self._settings.auto_open_folder)
        self._auto_open_cb.blockSignals(False)

    def _on_theme_picked(self, theme_id: str) -> None:
        self._settings.theme = theme_id
        self.theme_changed.emit(theme_id)
        self.settings_changed.emit(self._settings)

    def _on_browse(self) -> None:
        start_dir = str(self._settings.resolved_download_dir(get_default_download_dir()))
        chosen = QFileDialog.getExistingDirectory(self, "Choose Default Download Folder", start_dir)
        if chosen:
            self._settings.download_dir = str(Path(chosen))
            self._dir_value_lbl.setText(self._settings.download_dir)
            self.settings_changed.emit(self._settings)

    def _on_quality_changed(self, value: str) -> None:
        self._settings.default_video_quality = value
        self.settings_changed.emit(self._settings)

    def _on_format_changed(self, value: str) -> None:
        self._settings.default_file_format = value
        self.settings_changed.emit(self._settings)

    def _on_auto_open_toggled(self, checked: bool) -> None:
        self._settings.auto_open_folder = checked
        self.settings_changed.emit(self._settings)

    def _on_check_updates(self) -> None:
        self._check_upd_btn.setEnabled(False)
        self._check_upd_btn.setText("Checking...")
        self._update_status_lbl.setText("Checking PyPI for the latest yt-dlp release...")
        self._update_worker = UpdateCheckWorker()
        self._update_worker.completed.connect(self._on_update_checked)
        self._update_worker.start()

    def _on_update_checked(self, res: UpdateCheckResult) -> None:
        self._check_upd_btn.setEnabled(True)
        self._check_upd_btn.setText("Check for Updates")
        self._update_status_lbl.setText(res.message)
        self._upgrade_ytdlp_btn.setVisible(res.yt_dlp_update_available and res.can_self_update_yt_dlp)

    def _on_upgrade_ytdlp(self) -> None:
        self._upgrade_ytdlp_btn.setEnabled(False)
        self._upgrade_ytdlp_btn.setText("Updating...")
        self._upgrade_worker = YtDlpUpgradeWorker()
        self._upgrade_worker.completed.connect(self._on_upgrade_done)
        self._upgrade_worker.start()

    def _on_upgrade_done(self, ok: bool, msg: str) -> None:
        self._upgrade_ytdlp_btn.setEnabled(True)
        self._upgrade_ytdlp_btn.setText("Update yt-dlp")
        if ok:
            self._upgrade_ytdlp_btn.setVisible(False)
        self._update_status_lbl.setText(msg)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._back_btn.setIcon(get_ui_icon("back", palette.text_secondary, 14))
        self._browse_btn.setIcon(get_ui_icon("folder", palette.text_primary, 14))
        self._check_upd_btn.setIcon(get_ui_icon("refresh", palette.text_primary, 14))

        for tid, card in self._theme_cards.items():
            card.set_selected(tid == self._settings.theme, palette)
