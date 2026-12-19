"""FETCH Sync page for QR/code device pairing, sending links, incoming inbox, and transfer history."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.core.models import PlatformId
from src.core.platform_detector import detect_platform_for_url, extract_urls_from_text
from src.core.sync_manager import FetchSyncManager
from src.ui.icons import get_platform_icon, get_ui_icon
from src.ui.themes import ThemePalette
from src.ui.widgets.banner import NotificationBanner
from src.ui.widgets.elided_label import ElidedPathLabel


class SyncPage(QWidget):
    """Cross-device encrypted link sharing & pairing workspace."""

    analyze_url_requested = Signal(str, object)  # url, PlatformId | None
    analyze_batch_requested = Signal(list)  # list[str]

    def __init__(self, sync_manager: FetchSyncManager, parent=None) -> None:
        super().__init__(parent)
        self._sync = sync_manager
        self._palette: ThemePalette | None = None
        self._pending_auth: dict | None = None

        self._build_ui()
        self._wire_signals()
        self.refresh_all()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        # Header + Connection Status + Rename Self
        top = QHBoxLayout()
        top.setSpacing(10)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("FETCH Sync")
        title.setProperty("role", "title")
        title_col.addWidget(title)
        self._status_lbl = QLabel(self._sync.connection_status_label())
        self._status_lbl.setProperty("role", "muted")
        title_col.addWidget(self._status_lbl)
        top.addLayout(title_col, 1)

        self._self_name_lbl = QLabel(self._sync.identity.device_name)
        self._self_name_lbl.setProperty("role", "badge")
        top.addWidget(self._self_name_lbl)

        self._rename_self_btn = QPushButton("Rename Device")
        self._rename_self_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._rename_self_btn.clicked.connect(self._on_rename_self)
        top.addWidget(self._rename_self_btn)

        self._refresh_btn = QPushButton("Sync Now")
        self._refresh_btn.setProperty("variant", "ghost")
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(lambda: self._sync.refresh_from_relay())
        top.addWidget(self._refresh_btn)
        root.addLayout(top)

        self._banner = NotificationBanner()
        root.addWidget(self._banner)

        # Explicit Pairing Authorization Prompt (shown when another device scans QR or submits code)
        self._auth_card = QFrame()
        self._auth_card.setProperty("card", True)
        self._auth_card.setVisible(False)
        al = QHBoxLayout(self._auth_card)
        al.setContentsMargins(14, 12, 14, 12)
        al.setSpacing(10)

        self._auth_lbl = QLabel("")
        self._auth_lbl.setWordWrap(True)
        al.addWidget(self._auth_lbl, 1)

        self._approve_btn = QPushButton("Approve Pairing")
        self._approve_btn.setProperty("variant", "primary")
        self._approve_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._approve_btn.clicked.connect(lambda: self._respond_auth(True))
        al.addWidget(self._approve_btn)

        self._decline_btn = QPushButton("Decline")
        self._decline_btn.setProperty("variant", "danger")
        self._decline_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._decline_btn.clicked.connect(lambda: self._respond_auth(False))
        al.addWidget(self._decline_btn)
        root.addWidget(self._auth_card)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        host.setObjectName("ScrollContent")
        self._body = QVBoxLayout(host)
        self._body.setContentsMargins(0, 0, 6, 12)
        self._body.setSpacing(12)

        # ------------------------------------------------------------------
        # Row 1: Pair New Device + Send Links side-by-side
        # ------------------------------------------------------------------
        top_grid = QHBoxLayout()
        top_grid.setSpacing(12)

        # Pair New Device Card
        pair_card = QFrame()
        pair_card.setProperty("card", True)
        pl = QVBoxLayout(pair_card)
        pl.setContentsMargins(16, 14, 16, 14)
        pl.setSpacing(10)

        ph_row = QHBoxLayout()
        ph = QLabel("Pair New Device")
        ph.setProperty("role", "heading")
        ph_row.addWidget(ph)
        ph_row.addStretch(1)
        self._gen_qr_btn = QPushButton("Generate QR & Code")
        self._gen_qr_btn.setProperty("variant", "primary")
        self._gen_qr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._gen_qr_btn.clicked.connect(self._sync.create_pairing_session_async)
        ph_row.addWidget(self._gen_qr_btn)
        pl.addLayout(ph_row)

        qr_row = QHBoxLayout()
        qr_row.setSpacing(12)

        self._qr_lbl = QLabel("Click 'Generate QR & Code'\nto pair a phone")
        self._qr_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._qr_lbl.setFixedSize(156, 156)
        self._qr_lbl.setProperty("surface", True)
        qr_row.addWidget(self._qr_lbl)

        code_col = QVBoxLayout()
        code_col.setSpacing(6)
        code_hint = QLabel("Scan this QR code from Android FETCH Sync, or enter this pairing code:")
        code_hint.setProperty("role", "muted")
        code_hint.setWordWrap(True)
        code_col.addWidget(code_hint)

        self._pair_code_lbl = QLabel("------")
        self._pair_code_lbl.setProperty("role", "title")
        self._pair_code_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        code_col.addWidget(self._pair_code_lbl)

        self._copy_code_btn = QPushButton("Copy Code")
        self._copy_code_btn.setEnabled(False)
        self._copy_code_btn.clicked.connect(self._on_copy_pair_code)
        code_col.addWidget(self._copy_code_btn, 0, Qt.AlignmentFlag.AlignLeft)

        code_col.addStretch(1)
        qr_row.addLayout(code_col, 1)
        pl.addLayout(qr_row)

        join_row = QHBoxLayout()
        join_row.setSpacing(8)
        self._join_input = QLineEdit()
        self._join_input.setPlaceholderText("Or enter pairing code from Android (e.g. K7M9P2)...")
        join_row.addWidget(self._join_input, 1)
        self._join_btn = QPushButton("Connect")
        self._join_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._join_btn.clicked.connect(lambda: self._sync.join_pairing_by_code_async(self._join_input.text()))
        join_row.addWidget(self._join_btn)
        pl.addLayout(join_row)

        top_grid.addWidget(pair_card, 1)

        # Send Links Card
        send_card = QFrame()
        send_card.setProperty("card", True)
        sl = QVBoxLayout(send_card)
        sl.setContentsMargins(16, 14, 16, 14)
        sl.setSpacing(10)

        sh = QLabel("Send Links to Device")
        sh.setProperty("role", "heading")
        sl.addWidget(sh)

        dest_row = QHBoxLayout()
        dest_row.setSpacing(8)
        dest_lbl = QLabel("Destination:")
        dest_lbl.setProperty("role", "subtitle")
        dest_row.addWidget(dest_lbl)
        self._dest_combo = QComboBox()
        self._dest_combo.setMinimumWidth(180)
        dest_row.addWidget(self._dest_combo, 1)
        sl.addLayout(dest_row)

        self._send_edit = QPlainTextEdit()
        self._send_edit.setFixedHeight(112)
        self._send_edit.setPlaceholderText(
            "Paste one or multiple supported URLs (one per line) to send end-to-end encrypted..."
        )
        sl.addWidget(self._send_edit)

        sact_row = QHBoxLayout()
        sact_row.setSpacing(8)
        self._send_paste_btn = QPushButton("Paste")
        self._send_paste_btn.clicked.connect(self._on_paste_send)
        sact_row.addWidget(self._send_paste_btn)

        sact_row.addStretch(1)
        self._send_btn = QPushButton("Send Links")
        self._send_btn.setProperty("variant", "primary")
        self._send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._send_btn.clicked.connect(self._on_send_clicked)
        sact_row.addWidget(self._send_btn)
        sl.addLayout(sact_row)

        top_grid.addWidget(send_card, 1)
        self._body.addLayout(top_grid)

        # ------------------------------------------------------------------
        # Connected Devices Dashboard (with live active downloads + wake-up alert)
        # ------------------------------------------------------------------
        dev_card = QFrame()
        dev_card.setProperty("card", True)
        dl = QVBoxLayout(dev_card)
        dl.setContentsMargins(16, 14, 16, 14)
        dl.setSpacing(8)
        dh = QLabel("Device Dashboard & Active Downloads")
        dh.setProperty("role", "heading")
        dl.addWidget(dh)
        self._peers_container = QVBoxLayout()
        self._peers_container.setSpacing(8)
        dl.addLayout(self._peers_container)
        self._body.addWidget(dev_card)

        # ------------------------------------------------------------------
        # Remote Clipboard & Sync Alerts Card
        # ------------------------------------------------------------------
        clip_card = QFrame()
        clip_card.setProperty("card", True)
        cll = QVBoxLayout(clip_card)
        cll.setContentsMargins(16, 14, 16, 14)
        cll.setSpacing(8)

        ch_row = QHBoxLayout()
        ch = QLabel("Remote Clipboard & Alerts")
        ch.setProperty("role", "heading")
        ch_row.addWidget(ch)
        ch_row.addStretch(1)
        self._push_clip_btn = QPushButton("Push My Clipboard")
        self._push_clip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._push_clip_btn.clicked.connect(self._on_push_my_clipboard)
        ch_row.addWidget(self._push_clip_btn)
        cll.addLayout(ch_row)

        toggles_row = QHBoxLayout()
        toggles_row.setSpacing(16)
        self._remote_clip_chk = QCheckBox("Auto-sync copied media URLs across devices")
        self._remote_clip_chk.setChecked(self._sync.identity.remote_clipboard_enabled)
        self._remote_clip_chk.toggled.connect(self._sync.set_remote_clipboard_enabled)
        toggles_row.addWidget(self._remote_clip_chk)

        self._remote_notif_chk = QCheckBox("Send/receive remote download finish alerts")
        self._remote_notif_chk.setChecked(self._sync.identity.remote_notifications_enabled)
        self._remote_notif_chk.toggled.connect(self._sync.set_remote_notifications_enabled)
        toggles_row.addWidget(self._remote_notif_chk)
        toggles_row.addStretch(1)
        cll.addLayout(toggles_row)

        self._remote_clip_box = QFrame()
        self._remote_clip_box.setProperty("surface", True)
        rcb_l = QHBoxLayout(self._remote_clip_box)
        rcb_l.setContentsMargins(12, 8, 10, 8)
        rcb_l.setSpacing(8)
        rcb_col = QVBoxLayout()
        rcb_col.setSpacing(2)
        self._remote_clip_url = ElidedPathLabel("No remote clipboard link received yet.")
        self._remote_clip_meta = QLabel("Copy a supported URL on a paired device to sync it here.")
        self._remote_clip_meta.setProperty("role", "muted")
        rcb_col.addWidget(self._remote_clip_url)
        rcb_col.addWidget(self._remote_clip_meta)
        rcb_l.addLayout(rcb_col, 1)

        self._remote_clip_an_btn = QPushButton("Analyze")
        self._remote_clip_an_btn.setProperty("variant", "primary")
        self._remote_clip_an_btn.setVisible(False)
        self._remote_clip_an_btn.clicked.connect(self._on_analyze_remote_clipboard)
        rcb_l.addWidget(self._remote_clip_an_btn)

        self._remote_clip_cp_btn = QPushButton("Copy")
        self._remote_clip_cp_btn.setVisible(False)
        self._remote_clip_cp_btn.clicked.connect(self._on_copy_remote_clipboard)
        rcb_l.addWidget(self._remote_clip_cp_btn)

        cll.addWidget(self._remote_clip_box)
        self._body.addWidget(clip_card)

        # ------------------------------------------------------------------
        # Incoming Links Card
        # ------------------------------------------------------------------
        in_card = QFrame()
        in_card.setProperty("card", True)
        inl = QVBoxLayout(in_card)
        inl.setContentsMargins(16, 14, 16, 14)
        inl.setSpacing(8)
        in_top = QHBoxLayout()
        inh = QLabel("Incoming Links")
        inh.setProperty("role", "heading")
        in_top.addWidget(inh)
        in_top.addStretch(1)
        self._clear_inbox_btn = QPushButton("Dismiss All")
        self._clear_inbox_btn.setProperty("variant", "ghost")
        self._clear_inbox_btn.clicked.connect(self._on_clear_inbox)
        in_top.addWidget(self._clear_inbox_btn)
        inl.addLayout(in_top)
        self._inbox_container = QVBoxLayout()
        self._inbox_container.setSpacing(6)
        inl.addLayout(self._inbox_container)
        self._body.addWidget(in_card)

        # ------------------------------------------------------------------
        # Sent Links & Transfer History Card
        # ------------------------------------------------------------------
        hist_card = QFrame()
        hist_card.setProperty("card", True)
        hl = QVBoxLayout(hist_card)
        hl.setContentsMargins(16, 14, 16, 14)
        hl.setSpacing(8)
        htop = QHBoxLayout()
        hh = QLabel("Sync History")
        hh.setProperty("role", "heading")
        htop.addWidget(hh)
        htop.addStretch(1)
        self._clear_hist_btn = QPushButton("Clear History")
        self._clear_hist_btn.setProperty("variant", "ghost")
        self._clear_hist_btn.clicked.connect(self._sync.clear_history)
        htop.addWidget(self._clear_hist_btn)
        hl.addLayout(htop)
        self._history_container = QVBoxLayout()
        self._history_container.setSpacing(6)
        hl.addLayout(self._history_container)
        self._body.addWidget(hist_card)

        # ------------------------------------------------------------------
        # Optional Advanced Cloud Relay URL Disclosure
        # ------------------------------------------------------------------
        adv_card = QFrame()
        adv_card.setProperty("surface", True)
        advl = QHBoxLayout(adv_card)
        advl.setContentsMargins(14, 10, 14, 10)
        advl.setSpacing(8)
        rl_lbl = QLabel("Cloud Relay:")
        rl_lbl.setProperty("role", "muted")
        advl.addWidget(rl_lbl)
        self._relay_edit = QLineEdit(self._sync.identity.relay_url)
        advl.addWidget(self._relay_edit, 1)
        save_relay_btn = QPushButton("Apply")
        save_relay_btn.clicked.connect(lambda: self._sync.set_relay_url(self._relay_edit.text()))
        advl.addWidget(save_relay_btn)
        self._body.addWidget(adv_card)

        self._body.addStretch(1)
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

    def _wire_signals(self) -> None:
        self._sync.state_changed.connect(self.refresh_all)
        self._sync.connection_status_changed.connect(self._status_lbl.setText)
        self._sync.pairing_session_created.connect(self._on_pairing_created)
        self._sync.pairing_request_received.connect(self._on_pairing_request)
        self._sync.pairing_completed.connect(self._on_pairing_completed)
        self._sync.status_message.connect(self._banner.show_message)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._refresh_btn.setIcon(get_ui_icon("refresh", palette.text_secondary, 13))
        self.refresh_all()

    def refresh_all(self) -> None:
        self._status_lbl.setText(self._sync.connection_status_label())
        self._self_name_lbl.setText(self._sync.identity.device_name)
        self._remote_clip_chk.blockSignals(True)
        self._remote_clip_chk.setChecked(self._sync.identity.remote_clipboard_enabled)
        self._remote_clip_chk.blockSignals(False)
        self._remote_notif_chk.blockSignals(True)
        self._remote_notif_chk.setChecked(self._sync.identity.remote_notifications_enabled)
        self._remote_notif_chk.blockSignals(False)
        self._refresh_peers()
        self._refresh_remote_clipboard()
        self._refresh_inbox()
        self._refresh_history()

    @staticmethod
    def _clear_layout(lay: QVBoxLayout) -> None:
        while lay.count():
            ch = lay.takeAt(0)
            w = ch.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def _refresh_peers(self) -> None:
        self._clear_layout(self._peers_container)
        peers = self._sync.list_peers()

        prev_id = self._dest_combo.currentData()
        self._dest_combo.clear()
        for p in peers:
            state = "Online" if p.online else ("LAN" if p.lan_port > 0 else "Offline")
            self._dest_combo.addItem(f"{p.display_name} ({state})", p.device_id)
        if prev_id:
            idx = self._dest_combo.findData(prev_id)
            if idx >= 0:
                self._dest_combo.setCurrentIndex(idx)
        self._send_btn.setEnabled(bool(peers))

        if not peers:
            lbl = QLabel("No connected devices yet. Generate a QR code or enter a pairing code above.")
            lbl.setProperty("role", "muted")
            self._peers_container.addWidget(lbl)
            return

        is_dark = self._palette.is_dark if self._palette else False
        for peer in peers:
            row_frame = QFrame()
            row_frame.setProperty("surface", True)
            outer_col = QVBoxLayout(row_frame)
            outer_col.setContentsMargins(12, 10, 10, 10)
            outer_col.setSpacing(8)

            rl = QHBoxLayout()
            rl.setSpacing(10)

            info_col = QVBoxLayout()
            info_col.setSpacing(2)
            name_lbl = QLabel(f"{peer.display_name}  ({peer.platform.capitalize()})")
            name_lbl.setProperty("role", "heading")
            info_col.addWidget(name_lbl)
            sub_parts = ["Online" if peer.online else "Offline"]
            if peer.lan_host and peer.lan_port > 0:
                sub_parts.append(f"LAN {peer.lan_host}:{peer.lan_port}")
            sub_parts.append("E2EE Verified")
            sub = QLabel(" · ".join(sub_parts))
            sub.setProperty("role", "muted")
            info_col.addWidget(sub)
            rl.addLayout(info_col, 1)

            wake_btn = QPushButton("Wake-up Alert: ON" if peer.notify_on_online else "Notify When Online")
            wake_btn.setProperty("variant", "primary" if peer.notify_on_online else "ghost")
            wake_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            wake_btn.clicked.connect(
                lambda _c=False, did=peer.device_id, nxt=not peer.notify_on_online: self._sync.set_peer_notify_on_online(did, nxt)
            )
            rl.addWidget(wake_btn)

            ren_btn = QPushButton("Rename")
            ren_btn.clicked.connect(lambda _c=False, p=peer: self._on_rename_peer(p.device_id, p.display_name))
            rl.addWidget(ren_btn)

            rem_btn = QPushButton("Remove")
            rem_btn.setProperty("variant", "danger")
            rem_btn.clicked.connect(lambda _c=False, did=peer.device_id: self._sync.remove_peer_async(did))
            rl.addWidget(rem_btn)

            outer_col.addLayout(rl)

            # Peer Live Active Downloads Telemetry
            telem = self._sync.get_peer_telemetry(peer.device_id)
            if telem is not None and (telem.downloads or telem.active_count > 0 or telem.queued_count > 0):
                summary = QLabel(
                    f"Active downloads: {telem.active_count} downloading · {telem.queued_count} queued"
                )
                summary.setProperty("role", "subtitle")
                outer_col.addWidget(summary)
                for dl in telem.downloads[:4]:
                    dl_row = QHBoxLayout()
                    dl_row.setSpacing(8)
                    plat = None
                    try:
                        plat = PlatformId(dl.platform)
                    except ValueError:
                        plat = None
                    if plat is not None:
                        pico = QLabel()
                        pico.setFixedSize(16, 16)
                        pico.setPixmap(get_platform_icon(plat, 16, is_dark).pixmap(16, 16))
                        dl_row.addWidget(pico)

                    t_lbl = ElidedPathLabel(dl.title)
                    dl_row.addWidget(t_lbl, 2)

                    pbar = QProgressBar()
                    pbar.setRange(0, 100)
                    pbar.setValue(int(round(dl.percent)))
                    pbar.setFixedHeight(8)
                    pbar.setTextVisible(False)
                    pbar.setFixedWidth(110)
                    dl_row.addWidget(pbar)

                    meta_parts = [f"{int(round(dl.percent))}%"]
                    if dl.speed_text:
                        meta_parts.append(dl.speed_text)
                    if dl.eta_text:
                        meta_parts.append(f"ETA {dl.eta_text}")
                    if dl.status != "downloading":
                        meta_parts = [dl.status.capitalize()]
                    m_lbl = QLabel(" · ".join(meta_parts))
                    m_lbl.setProperty("role", "muted")
                    dl_row.addWidget(m_lbl)
                    outer_col.addLayout(dl_row)
            else:
                idle_lbl = QLabel(
                    "Idle — no active downloads on this device"
                    if peer.online
                    else "Offline — wake-up alert ready & outgoing links will queue"
                )
                idle_lbl.setProperty("role", "muted")
                outer_col.addWidget(idle_lbl)

            self._peers_container.addWidget(row_frame)

    def _refresh_remote_clipboard(self) -> None:
        entry = self._sync.last_remote_clipboard()
        if entry is None:
            self._remote_clip_url.setText("No remote clipboard link received yet.")
            self._remote_clip_meta.setText("Copy a supported URL on a paired device to sync it here.")
            self._remote_clip_an_btn.setVisible(False)
            self._remote_clip_cp_btn.setVisible(False)
            return
        self._remote_clip_url.setText(entry.url)
        plat = detect_platform_for_url(entry.url)
        self._remote_clip_meta.setText(
            f"From {entry.from_device_name} · {plat.display_name if plat else 'Link'}"
        )
        self._remote_clip_an_btn.setVisible(True)
        self._remote_clip_cp_btn.setVisible(True)

    def _refresh_inbox(self) -> None:
        self._clear_layout(self._inbox_container)
        inbox = self._sync.list_inbox()
        self._clear_inbox_btn.setEnabled(bool(inbox))
        if not inbox:
            lbl = QLabel("No incoming links. Received URLs appear here without auto-downloading.")
            lbl.setProperty("role", "muted")
            self._inbox_container.addWidget(lbl)
            return

        is_dark = self._palette.is_dark if self._palette else False
        for item in inbox:
            card = QFrame()
            card.setProperty("surface", True)
            hl = QHBoxLayout(card)
            hl.setContentsMargins(12, 8, 10, 8)
            hl.setSpacing(10)

            plat = detect_platform_for_url(item.url)
            if plat is not None:
                icon_lbl = QLabel()
                icon_lbl.setFixedSize(20, 20)
                icon_lbl.setPixmap(get_platform_icon(plat, 20, is_dark).pixmap(20, 20))
                hl.addWidget(icon_lbl)

            col = QVBoxLayout()
            col.setSpacing(2)
            url_lbl = ElidedPathLabel(item.url)
            col.addWidget(url_lbl, 1)
            meta = QLabel(
                f"From {item.from_device_name} · {plat.display_name if plat else 'Link'} · {item.received_at}"
            )
            meta.setProperty("role", "muted")
            col.addWidget(meta)
            hl.addLayout(col, 1)

            an_btn = QPushButton("Analyze")
            an_btn.setProperty("variant", "primary")
            an_btn.clicked.connect(lambda _c=False, u=item.url, p=plat: self.analyze_url_requested.emit(u, p))
            hl.addWidget(an_btn)

            cp_btn = QPushButton("Copy")
            cp_btn.clicked.connect(lambda _c=False, u=item.url: QApplication.clipboard().setText(u))
            hl.addWidget(cp_btn)

            dm_btn = QPushButton("Dismiss")
            dm_btn.setProperty("variant", "ghost")
            dm_btn.clicked.connect(lambda _c=False, iid=item.id: self._sync.dismiss_inbox_item(iid))
            hl.addWidget(dm_btn)

            self._inbox_container.addWidget(card)

    def _refresh_history(self) -> None:
        self._clear_layout(self._history_container)
        history = self._sync.list_history()
        self._clear_hist_btn.setEnabled(bool(history))
        if not history:
            lbl = QLabel("No sync transfers recorded yet.")
            lbl.setProperty("role", "muted")
            self._history_container.addWidget(lbl)
            return

        for entry in history:
            card = QFrame()
            card.setProperty("surface", True)
            hl = QHBoxLayout(card)
            hl.setContentsMargins(12, 8, 10, 8)
            hl.setSpacing(10)

            col = QVBoxLayout()
            col.setSpacing(2)
            preview_url = entry.urls[0] if entry.urls else ""
            if len(entry.urls) > 1:
                preview_url = f"{preview_url} (+{len(entry.urls) - 1} more)"
            u_lbl = ElidedPathLabel(preview_url)
            col.addWidget(u_lbl, 1)

            sub_lbl = QLabel(
                f"{entry.from_device_name} -> {entry.to_device_name} · {entry.timestamp} · {entry.transport.upper()}"
            )
            sub_lbl.setProperty("role", "muted")
            col.addWidget(sub_lbl)
            hl.addLayout(col, 1)

            st_badge = QLabel(entry.status.capitalize())
            st_badge.setProperty("role", "accent-badge" if entry.status == "delivered" else "badge")
            hl.addWidget(st_badge)

            if entry.direction == "outgoing" and entry.status == "pending":
                c_btn = QPushButton("Cancel")
                c_btn.setProperty("variant", "danger")
                c_btn.clicked.connect(lambda _c=False, tid=entry.transfer_id: self._sync.cancel_transfer_async(tid))
                hl.addWidget(c_btn)

            del_btn = QPushButton("Remove")
            del_btn.setProperty("variant", "ghost")
            del_btn.clicked.connect(lambda _c=False, tid=entry.transfer_id: self._sync.remove_history_entry(tid))
            hl.addWidget(del_btn)

            self._history_container.addWidget(card)

    # ------------------------------------------------------------------
    # Handlers
    # ------------------------------------------------------------------
    def _on_pairing_created(self, info: dict) -> None:
        code = str(info.get("pairCode") or "------")
        self._pair_code_lbl.setText(code)
        self._copy_code_btn.setEnabled(True)
        png = info.get("qrPngBytes")
        if isinstance(png, (bytes, bytearray)):
            pm = QPixmap()
            pm.loadFromData(bytes(png), "PNG")
            self._qr_lbl.setPixmap(
                pm.scaled(148, 148, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
        self._banner.show_message(
            f"Pairing code {code} ready (expires in 5 minutes). Waiting for peer scan...",
            "info",
        )

    def _on_pairing_request(self, payload: dict) -> None:
        self._pending_auth = payload
        joiner = payload.get("joiner") or {}
        name = joiner.get("deviceName") or "Another device"
        plat = str(joiner.get("platform") or "device").capitalize()
        self._auth_lbl.setText(
            f"Authorization Required: '{name}' ({plat}) wants to pair using code {payload.get('pairCode', '')}."
        )
        self._auth_card.setVisible(True)

    def _respond_auth(self, approve: bool) -> None:
        req = self._pending_auth
        self._pending_auth = None
        self._auth_card.setVisible(False)
        if req:
            self._sync.authorize_pairing_async(
                str(req.get("sessionId") or ""),
                approve,
                is_lan=bool(req.get("isLan")),
            )

    def _on_pairing_completed(self, success: bool, message: str) -> None:
        self._auth_card.setVisible(False)
        self._banner.show_message(message, "success" if success else "warning")
        self.refresh_all()

    def _on_copy_pair_code(self) -> None:
        code = self._pair_code_lbl.text().strip()
        if code and code != "------":
            QApplication.clipboard().setText(code)
            self._banner.show_message(f"Copied pairing code {code}.", "info")

    def _on_rename_self(self) -> None:
        text, ok = QInputDialog.getText(
            self,
            "Rename This Device",
            "Device name visible to paired devices:",
            text=self._sync.identity.device_name,
        )
        if ok and text.strip():
            self._sync.rename_self(text.strip())

    def _on_rename_peer(self, device_id: str, current_name: str) -> None:
        text, ok = QInputDialog.getText(
            self,
            "Rename Connected Device",
            "Display name:",
            text=current_name,
        )
        if ok:
            self._sync.rename_peer(device_id, text.strip())

    def prefill_send_url(self, url: str) -> None:
        if url.strip():
            existing = extract_urls_from_text(self._send_edit.toPlainText())
            self._send_edit.setPlainText("\n".join(list(dict.fromkeys([*existing, url.strip()]))))

    def _on_paste_send(self) -> None:
        clip = QApplication.clipboard().text().strip()
        if clip:
            urls = extract_urls_from_text(clip) or [clip]
            existing = extract_urls_from_text(self._send_edit.toPlainText())
            self._send_edit.setPlainText("\n".join(list(dict.fromkeys([*existing, *urls]))))

    def _on_send_clicked(self) -> None:
        peer_id = self._dest_combo.currentData()
        if not peer_id:
            self._banner.show_message("Pair and select a destination device first.", "warning")
            return
        raw = self._send_edit.toPlainText().strip()
        if not raw:
            self._banner.show_message("Enter one or more supported URLs to send.", "warning")
            return
        self._sync.send_links_async(str(peer_id), raw)
        self._send_edit.clear()

    def _on_clear_inbox(self) -> None:
        self._sync._store.clear_inbox()
        self.refresh_all()

    def _on_push_my_clipboard(self) -> None:
        clip = QApplication.clipboard().text().strip()
        if not clip:
            self._banner.show_message("Clipboard is empty.", "warning")
            return
        urls = extract_urls_from_text(clip)
        target = urls[0] if urls else clip
        self._sync.send_clipboard_url_async(target, manual=True)

    def _on_analyze_remote_clipboard(self) -> None:
        entry = self._sync.last_remote_clipboard()
        if entry is not None:
            plat = detect_platform_for_url(entry.url)
            self.analyze_url_requested.emit(entry.url, plat)

    def _on_copy_remote_clipboard(self) -> None:
        entry = self._sync.last_remote_clipboard()
        if entry is not None:
            QApplication.clipboard().setText(entry.url)
            self._banner.show_message("Copied remote clipboard link.", "info")
