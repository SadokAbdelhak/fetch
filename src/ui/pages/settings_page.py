"""Settings screen with dedicated Preferences, Themes, and Storage & Downloads tabs."""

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
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from src.config import (
    APP_FULL_NAME,
    APP_VERSION,
    get_data_dir,
    get_default_download_dir,
    get_portable_root,
    to_portable_relative_path,
)
from src.core.dependencies import UpdateCheckResult, check_dependencies
from src.core.file_manager import SmartNamer
from src.core.models import AppSettings, PlatformId
from src.core.settings_store import SettingsStore
from src.ui.file_actions import open_folder_in_os
from src.ui.icons import get_platform_icon, get_ui_icon
from src.ui.themes import THEMES, ThemePalette
from src.ui.widgets.elided_label import ElidedPathLabel
from src.ui.workers import UpdateCheckWorker, YtDlpUpgradeWorker


class _ThemePreviewCard(QPushButton):
    def __init__(self, theme: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self.theme_id = theme.id
        self._theme = theme
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(90)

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
    """Unified settings view with Preferences, Themes, and Storage & Downloads sections."""

    theme_changed = Signal(str)
    settings_changed = Signal(object)  # AppSettings

    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._palette: ThemePalette | None = None
        self._theme_cards: dict[str, _ThemePreviewCard] = {}
        self._platform_dir_labels: dict[PlatformId, QLabel] = {}
        self._platform_icon_labels: dict[PlatformId, QLabel] = {}
        self._update_worker: UpdateCheckWorker | None = None
        self._upgrade_worker: YtDlpUpgradeWorker | None = None

        self._build_ui()
        self._load_values()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        top = QHBoxLayout()
        self._page_title = QLabel("Preferences")
        self._page_title.setProperty("role", "title")
        top.addWidget(self._page_title)
        top.addStretch(1)

        self._tab_btns: dict[str, QPushButton] = {}
        for key, label in (("prefs", "Preferences"), ("themes", "Themes"), ("storage", "Storage && Downloads")):
            btn = QPushButton(label)
            btn.setProperty("segmented", True)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, k=key: self.show_section(k))
            top.addWidget(btn)
            self._tab_btns[key] = btn

        root.addLayout(top)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_preferences_tab())
        self._stack.addWidget(self._build_themes_tab())
        self._stack.addWidget(self._build_storage_tab())
        root.addWidget(self._stack, 1)

        self.show_section("prefs")

    def show_section(self, section: str) -> None:
        idx = {"prefs": 0, "themes": 1, "storage": 2}.get(section, 0)
        self._stack.setCurrentIndex(idx)
        titles = {"prefs": "Preferences", "themes": "Themes", "storage": "Storage & Downloads"}
        self._page_title.setText(titles.get(section, "Preferences"))
        for k, btn in self._tab_btns.items():
            btn.setChecked(k == section)

    # ------------------------------------------------------------------
    # Tab 1: Preferences
    # ------------------------------------------------------------------
    def _build_preferences_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        host.setObjectName("ScrollContent")
        cl = QVBoxLayout(host)
        cl.setContentsMargins(0, 0, 6, 8)
        cl.setSpacing(12)

        # Behavior & Automation
        beh_card = QFrame()
        beh_card.setProperty("card", True)
        bl = QVBoxLayout(beh_card)
        bl.setContentsMargins(16, 14, 16, 16)
        bl.setSpacing(10)
        h1 = QLabel("General & Automation")
        h1.setProperty("role", "heading")
        bl.addWidget(h1)

        q_row = QHBoxLayout()
        ql = QLabel("Default video quality")
        ql.setFixedWidth(180)
        ql.setProperty("role", "subtitle")
        q_row.addWidget(ql)
        self._quality_combo = QComboBox()
        self._quality_combo.addItems(["best", "2160p", "1440p", "1080p", "720p", "480p"])
        self._quality_combo.currentTextChanged.connect(self._on_pref_changed)
        q_row.addWidget(self._quality_combo, 1)
        bl.addLayout(q_row)

        f_row = QHBoxLayout()
        fl = QLabel("Default file format")
        fl.setFixedWidth(180)
        fl.setProperty("role", "subtitle")
        f_row.addWidget(fl)
        self._format_combo = QComboBox()
        self._format_combo.addItems(["mp4", "webm", "m4a", "mp3"])
        self._format_combo.currentTextChanged.connect(self._on_pref_changed)
        f_row.addWidget(self._format_combo, 1)
        bl.addLayout(f_row)

        self._auto_open_cb = QCheckBox("Automatically open download folder after completion")
        self._auto_open_cb.toggled.connect(self._on_pref_changed)
        bl.addWidget(self._auto_open_cb)

        self._clipboard_cb = QCheckBox("Monitor clipboard for supported media URLs (suggests analysis only)")
        self._clipboard_cb.toggled.connect(self._on_pref_changed)
        bl.addWidget(self._clipboard_cb)

        self._notif_cb = QCheckBox("Show desktop notifications when downloads or conversions finish")
        self._notif_cb.toggled.connect(self._on_pref_changed)
        bl.addWidget(self._notif_cb)
        cl.addWidget(beh_card)

        # Smart File Naming
        naming_card = QFrame()
        naming_card.setProperty("card", True)
        nl = QVBoxLayout(naming_card)
        nl.setContentsMargins(16, 14, 16, 16)
        nl.setSpacing(10)
        h2 = QLabel("Smart File Naming")
        h2.setProperty("role", "heading")
        nl.addWidget(h2)

        self._smart_name_cb = QCheckBox("Enable automatic naming templates for downloaded media")
        self._smart_name_cb.toggled.connect(self._on_pref_changed)
        nl.addWidget(self._smart_name_cb)

        tpl_row = QHBoxLayout()
        tl = QLabel("Template")
        tl.setFixedWidth(110)
        tl.setProperty("role", "subtitle")
        tpl_row.addWidget(tl)
        self._naming_input = QLineEdit()
        self._naming_input.setPlaceholderText("{platform}_{creator}_{title}_{resolution}")
        self._naming_input.textChanged.connect(self._on_naming_changed)
        tpl_row.addWidget(self._naming_input, 1)

        reset_tpl = QPushButton("Reset")
        reset_tpl.setProperty("variant", "ghost")
        reset_tpl.clicked.connect(lambda: self._naming_input.setText("{platform}_{creator}_{title}_{resolution}"))
        tpl_row.addWidget(reset_tpl)
        nl.addLayout(tpl_row)

        tokens_lbl = QLabel(
            "Available tokens: {title}, {creator}, {platform}, {upload_date}, {download_date}, {resolution}, {format}"
        )
        tokens_lbl.setProperty("role", "muted")
        tokens_lbl.setWordWrap(True)
        nl.addWidget(tokens_lbl)

        self._naming_preview_lbl = QLabel("")
        self._naming_preview_lbl.setProperty("role", "accent-badge")
        nl.addWidget(self._naming_preview_lbl, 0, Qt.AlignmentFlag.AlignLeft)
        cl.addWidget(naming_card)

        # Dependencies, Updates & About
        about_card = QFrame()
        about_card.setProperty("card", True)
        al = QVBoxLayout(about_card)
        al.setContentsMargins(16, 14, 16, 16)
        al.setSpacing(8)
        h3 = QLabel("Dependencies, Portable Mode & Updates")
        h3.setProperty("role", "heading")
        al.addWidget(h3)

        deps = check_dependencies()
        ff_txt = f"FFmpeg: Ready ({deps.ffmpeg_path})" if deps.ffmpeg_available else "FFmpeg: Missing (place in tools/ffmpeg or system PATH)"
        fp_txt = f"FFprobe: Ready ({deps.ffprobe_path})" if deps.ffprobe_available else "FFprobe: Missing (needed for Media Inspector)"
        al.addWidget(self._muted_lbl(ff_txt))
        al.addWidget(self._muted_lbl(fp_txt))
        al.addWidget(self._muted_lbl(f"Portable Root: {get_portable_root()}  |  Data Folder: {get_data_dir()}"))
        al.addWidget(self._muted_lbl(f"{APP_FULL_NAME} v{APP_VERSION}  ·  yt-dlp {deps.yt_dlp_version or 'not found'}"))

        upd_row = QHBoxLayout()
        self._check_upd_btn = QPushButton("Check for Updates")
        self._check_upd_btn.clicked.connect(self._on_check_updates)
        upd_row.addWidget(self._check_upd_btn)

        self._upgrade_ytdlp_btn = QPushButton("Update yt-dlp")
        self._upgrade_ytdlp_btn.setProperty("variant", "primary")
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
        scroll.setWidget(host)
        return scroll

    @staticmethod
    def _muted_lbl(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setProperty("role", "subtitle")
        lbl.setWordWrap(True)
        return lbl

    # ------------------------------------------------------------------
    # Tab 2: Themes
    # ------------------------------------------------------------------
    def _build_themes_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        host.setObjectName("ScrollContent")
        vl = QVBoxLayout(host)
        vl.setContentsMargins(0, 0, 6, 8)
        vl.setSpacing(12)

        card = QFrame()
        card.setProperty("card", True)
        tl = QVBoxLayout(card)
        tl.setContentsMargins(16, 14, 16, 16)
        tl.setSpacing(10)

        h = QLabel("Choose Application Theme")
        h.setProperty("role", "heading")
        tl.addWidget(h)

        sub = QLabel("Themes apply instantly across every screen and persist locally in portable data/settings.json.")
        sub.setProperty("role", "muted")
        tl.addWidget(sub)

        grid = QGridLayout()
        grid.setSpacing(10)
        for idx, (tid, palette) in enumerate(THEMES.items()):
            tcard = _ThemePreviewCard(palette)
            tcard.clicked.connect(lambda _c=False, chosen=tid: self._on_theme_picked(chosen))
            self._theme_cards[tid] = tcard
            grid.addWidget(tcard, idx // 3, idx % 3)
        tl.addLayout(grid)

        vl.addWidget(card)
        vl.addStretch(1)
        scroll.setWidget(host)
        return scroll

    # ------------------------------------------------------------------
    # Tab 3: Storage & Downloads
    # ------------------------------------------------------------------
    def _build_storage_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        host.setObjectName("ScrollContent")
        vl = QVBoxLayout(host)
        vl.setContentsMargins(0, 0, 6, 8)
        vl.setSpacing(12)

        # Default download folder
        def_card = QFrame()
        def_card.setProperty("card", True)
        dl = QVBoxLayout(def_card)
        dl.setContentsMargins(16, 14, 16, 16)
        dl.setSpacing(10)
        dh = QLabel("Default Download Folder")
        dh.setProperty("role", "heading")
        dl.addWidget(dh)

        row = QHBoxLayout()
        self._default_dir_lbl = QLabel("")
        self._default_dir_lbl.setWordWrap(True)
        row.addWidget(self._default_dir_lbl, 1)

        browse_def = QPushButton("Browse")
        browse_def.clicked.connect(self._on_browse_default_dir)
        row.addWidget(browse_def)

        open_def = QPushButton("Open")
        open_def.clicked.connect(lambda: open_folder_in_os(None, SettingsStore.resolve_base_download_dir(self._settings)))
        row.addWidget(open_def)

        restore_def = QPushButton("Restore Default")
        restore_def.setProperty("variant", "ghost")
        restore_def.clicked.connect(self._on_restore_default_dir)
        row.addWidget(restore_def)
        dl.addLayout(row)
        vl.addWidget(def_card)

        # Per-platform folders
        plat_card = QFrame()
        plat_card.setProperty("card", True)
        pl = QVBoxLayout(plat_card)
        pl.setContentsMargins(16, 14, 16, 16)
        pl.setSpacing(8)
        ph = QLabel("Custom Folders Per Platform")
        ph.setProperty("role", "heading")
        pl.addWidget(ph)
        psub = QLabel("Leave as 'Use default' or assign a dedicated folder for each platform.")
        psub.setProperty("role", "muted")
        pl.addWidget(psub)

        for platform in PlatformId:
            prow = QHBoxLayout()
            prow.setSpacing(8)
            icon_lbl = QLabel()
            icon_lbl.setFixedSize(18, 18)
            self._platform_icon_labels[platform] = icon_lbl
            prow.addWidget(icon_lbl)

            name_lbl = QLabel(platform.display_name)
            name_lbl.setFixedWidth(96)
            prow.addWidget(name_lbl)

            path_lbl = ElidedPathLabel("Use default")
            path_lbl.setProperty("role", "muted")
            self._platform_dir_labels[platform] = path_lbl
            prow.addWidget(path_lbl, 1)

            b_btn = QPushButton("Choose")
            b_btn.clicked.connect(lambda _c=False, p=platform: self._on_browse_platform_dir(p))
            prow.addWidget(b_btn)

            o_btn = QPushButton("Open")
            o_btn.setProperty("variant", "ghost")
            o_btn.clicked.connect(lambda _c=False, p=platform: open_folder_in_os(None, SettingsStore.resolve_base_download_dir(self._settings, p)))
            prow.addWidget(o_btn)

            r_btn = QPushButton("Reset")
            r_btn.setProperty("variant", "ghost")
            r_btn.clicked.connect(lambda _c=False, p=platform: self._on_reset_platform_dir(p))
            prow.addWidget(r_btn)

            pl.addLayout(prow)
        vl.addWidget(plat_card)

        # Auto Organizer
        org_card = QFrame()
        org_card.setProperty("card", True)
        ol = QVBoxLayout(org_card)
        ol.setContentsMargins(16, 14, 16, 16)
        ol.setSpacing(10)
        oh = QLabel("Auto Organizer")
        oh.setProperty("role", "heading")
        ol.addWidget(oh)

        self._auto_org_cb = QCheckBox("Automatically organize completed downloads into subfolders")
        self._auto_org_cb.toggled.connect(self._on_pref_changed)
        ol.addWidget(self._auto_org_cb)

        mode_row = QHBoxLayout()
        ml = QLabel("Organize by")
        ml.setFixedWidth(120)
        ml.setProperty("role", "subtitle")
        mode_row.addWidget(ml)

        self._org_mode_combo = QComboBox()
        self._org_mode_combo.addItem("Platform (Downloads/YouTube, Downloads/TikTok...)", "platform")
        self._org_mode_combo.addItem("Creator / Channel", "creator")
        self._org_mode_combo.addItem("Media Type (Videos, Audio, Images, GIFs)", "media_type")
        self._org_mode_combo.addItem("Download Date (YYYY-MM-DD)", "download_date")
        self._org_mode_combo.addItem("Custom Rule", "custom")
        self._org_mode_combo.currentIndexChanged.connect(self._on_pref_changed)
        mode_row.addWidget(self._org_mode_combo, 1)
        ol.addLayout(mode_row)

        self._custom_org_row = QWidget()
        cor = QHBoxLayout(self._custom_org_row)
        cor.setContentsMargins(0, 0, 0, 0)
        clbl = QLabel("Custom rule")
        clbl.setFixedWidth(120)
        clbl.setProperty("role", "subtitle")
        cor.addWidget(clbl)
        self._custom_org_input = QLineEdit()
        self._custom_org_input.setPlaceholderText("{platform}/{creator}")
        self._custom_org_input.textChanged.connect(self._on_pref_changed)
        cor.addWidget(self._custom_org_input, 1)
        ol.addWidget(self._custom_org_row)

        vl.addWidget(org_card)
        vl.addStretch(1)
        scroll.setWidget(host)
        return scroll

    # ------------------------------------------------------------------
    # Load & Save
    # ------------------------------------------------------------------
    def _load_values(self) -> None:
        widgets = (
            self._quality_combo,
            self._format_combo,
            self._auto_open_cb,
            self._clipboard_cb,
            self._notif_cb,
            self._smart_name_cb,
            self._naming_input,
            self._auto_org_cb,
            self._org_mode_combo,
            self._custom_org_input,
        )
        for w in widgets:
            w.blockSignals(True)

        self._quality_combo.setCurrentText(self._settings.default_video_quality)
        self._format_combo.setCurrentText(self._settings.default_file_format)
        self._auto_open_cb.setChecked(self._settings.auto_open_folder)
        self._clipboard_cb.setChecked(self._settings.clipboard_monitoring_enabled)
        self._notif_cb.setChecked(self._settings.desktop_notifications_enabled)
        self._smart_name_cb.setChecked(self._settings.smart_naming_enabled)
        self._naming_input.setText(self._settings.naming_template)

        self._auto_org_cb.setChecked(self._settings.auto_organize_enabled)
        idx = self._org_mode_combo.findData(self._settings.organize_mode)
        self._org_mode_combo.setCurrentIndex(max(0, idx))
        self._custom_org_input.setText(self._settings.organize_custom_rule)
        self._custom_org_row.setVisible(self._settings.organize_mode == "custom")

        for w in widgets:
            w.blockSignals(False)

        self._refresh_storage_labels()
        self._refresh_naming_preview()

    def _refresh_storage_labels(self) -> None:
        self._default_dir_lbl.setText(str(SettingsStore.resolve_base_download_dir(self._settings)))
        for p, lbl in self._platform_dir_labels.items():
            raw = self._settings.platform_dirs.get(p.value, "").strip()
            lbl.setText(str(SettingsStore.resolve_base_download_dir(self._settings, p)) if raw else "Use default")

    def _refresh_naming_preview(self) -> None:
        tpl = self._naming_input.text().strip() or "{platform}_{creator}_{title}_{resolution}"
        preview = SmartNamer.preview_filename(tpl)
        self._naming_preview_lbl.setText(f"Preview: {preview}")

    def _on_naming_changed(self, _text: str) -> None:
        self._refresh_naming_preview()
        self._on_pref_changed()

    def _on_pref_changed(self, *_args) -> None:
        self._settings.default_video_quality = self._quality_combo.currentText()
        self._settings.default_file_format = self._format_combo.currentText()
        self._settings.auto_open_folder = self._auto_open_cb.isChecked()
        self._settings.clipboard_monitoring_enabled = self._clipboard_cb.isChecked()
        self._settings.desktop_notifications_enabled = self._notif_cb.isChecked()
        self._settings.smart_naming_enabled = self._smart_name_cb.isChecked()
        self._settings.naming_template = self._naming_input.text().strip() or "{platform}_{creator}_{title}_{resolution}"
        self._settings.auto_organize_enabled = self._auto_org_cb.isChecked()
        self._settings.organize_mode = self._org_mode_combo.currentData() or "platform"
        self._settings.organize_custom_rule = self._custom_org_input.text().strip() or "{platform}/{creator}"
        self._custom_org_row.setVisible(self._settings.organize_mode == "custom")
        self.settings_changed.emit(self._settings)

    def _on_theme_picked(self, theme_id: str) -> None:
        self._settings.theme = theme_id
        self.theme_changed.emit(theme_id)
        self.settings_changed.emit(self._settings)

    def _on_browse_default_dir(self) -> None:
        cur = str(SettingsStore.resolve_base_download_dir(self._settings))
        chosen = QFileDialog.getExistingDirectory(self, "Choose Default Download Directory", cur)
        if chosen:
            self._settings.download_dir = to_portable_relative_path(Path(chosen))
            self._refresh_storage_labels()
            self.settings_changed.emit(self._settings)

    def _on_restore_default_dir(self) -> None:
        self._settings.download_dir = to_portable_relative_path(get_default_download_dir())
        self._refresh_storage_labels()
        self.settings_changed.emit(self._settings)

    def _on_browse_platform_dir(self, platform: PlatformId) -> None:
        cur = str(SettingsStore.resolve_base_download_dir(self._settings, platform))
        chosen = QFileDialog.getExistingDirectory(self, f"Choose Folder for {platform.display_name}", cur)
        if chosen:
            self._settings.platform_dirs[platform.value] = to_portable_relative_path(Path(chosen))
            self._refresh_storage_labels()
            self.settings_changed.emit(self._settings)

    def _on_reset_platform_dir(self, platform: PlatformId) -> None:
        self._settings.platform_dirs.pop(platform.value, None)
        self._refresh_storage_labels()
        self.settings_changed.emit(self._settings)

    def _on_check_updates(self) -> None:
        self._check_upd_btn.setEnabled(False)
        self._check_upd_btn.setText("Checking...")
        self._update_status_lbl.setText("Checking PyPI for latest yt-dlp...")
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
        self._check_upd_btn.setIcon(get_ui_icon("refresh", palette.text_primary, 14))
        for tid, card in self._theme_cards.items():
            card.set_selected(tid == self._settings.theme, palette)
        for p, lbl in self._platform_icon_labels.items():
            lbl.setPixmap(get_platform_icon(p, 18, palette.is_dark).pixmap(18, 18))
