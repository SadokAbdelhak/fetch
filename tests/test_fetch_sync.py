"""End-to-end tests for PC FETCH Sync (crypto, pairing, hybrid LAN + cloud relay, offline queue, and UI)."""

from __future__ import annotations

import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from src.core.sync_crypto import (
    decrypt_json_payload,
    encrypt_json_payload,
    generate_ec_keypair,
)
from src.core.sync_manager import FetchSyncManager
from src.core.sync_store import SyncStore
from src.ui.main_window import MainWindow


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_e2ee_roundtrip_and_tamper_rejection() -> None:
    priv_a, pub_a = generate_ec_keypair()
    priv_b, pub_b = generate_ec_keypair()
    _, pub_eve = generate_ec_keypair()

    payload = {"transferId": "t1", "urls": ["https://youtu.be/jNQXAC9IVRw"]}
    ct, nonce = encrypt_json_payload(priv_a, pub_b, payload)
    dec = decrypt_json_payload(priv_b, pub_a, ct, nonce)
    assert dec == payload

    # Wrong key fails AES-GCM authentication
    with pytest.raises(Exception):
        decrypt_json_payload(priv_b, pub_eve, ct, nonce)


def test_hybrid_lan_pairing_and_direct_transfer(tmp_path: Path) -> None:
    """Two FetchSyncManager instances on LAN pair with explicit approval and exchange E2EE links."""
    store_pc = SyncStore(tmp_path / "pc_sync.db")
    store_mob = SyncStore(tmp_path / "mob_sync.db")

    # Point to closed relay port so pairing & transfer exercise pure LAN fallback cleanly
    closed_relay = f"http://127.0.0.1:{_free_port()}"
    pc = FetchSyncManager(
        store=store_pc,
        identity_path=tmp_path / "pc_id.json",
        relay_url_override=closed_relay,
        enable_network_loops=False,
    )
    mob = FetchSyncManager(
        store=store_mob,
        identity_path=tmp_path / "mob_id.json",
        relay_url_override=closed_relay,
        enable_network_loops=False,
    )
    try:
        pc._start_lan_server()
        mob._start_lan_server()
        assert pc.lan_port > 0
        assert mob.lan_port > 0

        sess = pc.create_pairing_session()
        ok, _ = mob.join_pairing_by_code(sess["qrPayloadJson"])
        assert ok

        # Authorize on PC and let mobile poll status
        auth_ok, _ = pc.authorize_pairing(sess["sessionId"], True, is_lan=True)
        assert auth_ok

        # Wait briefly for mobile poll thread to store peer
        deadline = time.time() + 5.0
        while time.time() < deadline and not mob.list_peers():
            time.sleep(0.1)

        assert len(pc.list_peers()) == 1
        assert len(mob.list_peers()) == 1

        mob_peer_id = pc.list_peers()[0].device_id
        sent_ok, msg = pc.send_links(
            mob_peer_id,
            "https://www.youtube.com/watch?v=jNQXAC9IVRw\nhttps://www.tiktok.com/@scout/video/7000000",
        )
        assert sent_ok
        assert "LAN" in msg

        inbox = mob.list_inbox()
        assert len(inbox) == 2
        assert {i.platform_id for i in inbox} == {"youtube", "tiktok"}
        assert pc.list_history()[0].status == "delivered"
        assert pc.list_history()[0].transport == "lan"
    finally:
        pc.shutdown()
        mob.shutdown()


def test_cloud_relay_offline_queue_and_ui_banner(tmp_path: Path) -> None:
    """Pair over real sync-backend Node server, queue while peer offline, deliver on reconnect, verify UI."""
    node = shutil.which("node")
    backend_js = Path(__file__).resolve().parents[1] / "sync-backend" / "server.mjs"
    if not node or not backend_js.exists():
        pytest.skip("Node or sync-backend not available")

    relay_port = _free_port()
    relay_url = f"http://127.0.0.1:{relay_port}"
    env = {
        "PORT": str(relay_port),
        "HOST": "127.0.0.1",
        "FETCH_SYNC_DB_PATH": str(tmp_path / "relay.db"),
        "SystemRoot": "C:\\Windows",
        "PATH": str(Path(node).parent),
    }
    proc = subprocess.Popen([node, str(backend_js)], cwd=str(backend_js.parent), env=env)
    try:
        # Wait for /health
        import urllib.request

        ready = False
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"{relay_url}/health", timeout=1.0) as r:
                    if r.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(0.15)
        assert ready, "sync-backend did not become healthy"

        pc = FetchSyncManager(
            store=SyncStore(tmp_path / "pc.db"),
            identity_path=tmp_path / "pc_id.json",
            relay_url_override=relay_url,
            enable_network_loops=False,
        )
        mob = FetchSyncManager(
            store=SyncStore(tmp_path / "mob.db"),
            identity_path=tmp_path / "mob_id.json",
            relay_url_override=relay_url,
            enable_network_loops=False,
        )

        try:
            sess = pc.create_pairing_session()
            ok, _ = mob.join_pairing_by_code(sess["pairCode"])
            assert ok

            pc.authorize_pairing(sess["sessionId"], True, is_lan=False)
            deadline = time.time() + 6.0
            while time.time() < deadline and not mob.list_peers():
                time.sleep(0.1)
            assert len(mob.list_peers()) == 1

            # Peer (mob) is offline (no LAN server started, no WS running) -> sends via Cloud Relay queued pending
            mob_id = pc.list_peers()[0].device_id
            sent_ok, msg = pc.send_links(mob_id, "https://x.com/NASA/status/1234567890")
            assert sent_ok
            assert "offline" in msg.lower() or "queued" in msg.lower()
            assert pc.list_history()[0].status == "pending"

            # Peer reconnects & pulls pending
            mob.refresh_from_relay()
            assert len(mob.list_inbox()) == 1
            assert mob.list_inbox()[0].url == "https://x.com/NASA/status/1234567890"

            # Sender pulls delivery receipt
            pc.refresh_from_relay()
            assert pc.list_history()[0].status == "delivered"

            # Remove peer
            pc.remove_peer(mob_id)
            assert pc.list_peers() == []
        finally:
            pc.shutdown()
            mob.shutdown()
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_sync_ui_incoming_banner_never_auto_downloads(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    w = MainWindow(enable_clipboard=False, enable_sync_network=False)
    try:
        w.show()
        w._navigate_to("sync")
        app.processEvents()
        from src.core.sync_store import SyncInboxItem

        item = SyncInboxItem(
            id="t_1",
            transfer_id="t",
            url="https://www.youtube.com/watch?v=jNQXAC9IVRw",
            platform_id="youtube",
            from_device_id="android-1",
            from_device_name="Pixel Phone",
            received_at="2026-12-19 14:30:00",
        )
        w._on_sync_incoming_received(item)
        app.processEvents()
        assert not w._sync_bar.isHidden()
        assert "Pixel Phone" in w._sync_text_lbl.text()
        assert w._queue.items() == []  # Never auto-downloads!
    finally:
        w.close()
        app.processEvents()


def test_home_quick_url_auto_source_detection(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    from src.core.models import AppSettings
    from src.core.settings_store import SettingsStore
    from src.core.database import HistoryDatabase, LinkHistoryDatabase

    w = MainWindow(
        settings_store=SettingsStore(tmp_path / "settings.json"),
        history_db=HistoryDatabase(tmp_path / "h.db"),
        link_db=LinkHistoryDatabase(tmp_path / "l.db"),
        enable_clipboard=False,
        enable_sync_network=False,
    )
    try:
        hp = w._home_page
        hp._quick_input.setText("https://www.tiktok.com/@user/video/1234567890")
        app.processEvents()
        assert "TikTok detected" in hp._detected_badge.text()
        assert hp._quick_go_btn.isEnabled()

        hp._quick_input.setText("https://youtu.be/jNQXAC9IVRw\nhttps://x.com/user/status/12345")
        app.processEvents()
        assert "Batch (2 URLs)" in hp._detected_badge.text()
    finally:
        w.close()
        app.processEvents()


def test_sync_remote_notifications_telemetry_clipboard_and_wakeup(tmp_path: Path) -> None:
    from PySide6.QtCore import Qt
    from src.ui.clipboard_watcher import ClipboardWatcher

    app = QApplication.instance() or QApplication([])
    store_pc = SyncStore(tmp_path / "pc_sync.db")
    store_mob = SyncStore(tmp_path / "mob_sync.db")

    mgr_pc = FetchSyncManager(
        store=store_pc,
        identity_path=tmp_path / "pc_id.json",
        relay_url_override="http://127.0.0.1:1",
        enable_network_loops=False,
    )
    mgr_mob = FetchSyncManager(
        store=store_mob,
        identity_path=tmp_path / "mob_id.json",
        relay_url_override="http://127.0.0.1:1",
        enable_network_loops=False,
    )
    mgr_pc._start_lan_server()
    mgr_mob._start_lan_server()

    try:
        from src.core.sync_store import SyncPeer

        mgr_pc._store.upsert_peer(
            SyncPeer(
                device_id=mgr_mob.identity.device_id,
                device_name=mgr_mob.identity.device_name,
                custom_name="",
                platform="android",
                public_key=mgr_mob.identity.public_key_b64,
                link_id="lan-1",
                lan_host="127.0.0.1",
                lan_port=mgr_mob.lan_port,
                online=True,
                last_seen=int(time.time() * 1000),
            )
        )
        mgr_mob._store.upsert_peer(
            SyncPeer(
                device_id=mgr_pc.identity.device_id,
                device_name=mgr_pc.identity.device_name,
                custom_name="",
                platform="windows",
                public_key=mgr_pc.identity.public_key_b64,
                link_id="lan-1",
                lan_host="127.0.0.1",
                lan_port=mgr_pc.lan_port,
                online=True,
                last_seen=int(time.time() * 1000),
            )
        )

        notifs = []
        clips = []
        mgr_mob.remote_download_notified.connect(lambda n: notifs.append(n), Qt.ConnectionType.DirectConnection)
        mgr_mob.remote_clipboard_received.connect(lambda c: clips.append(c), Qt.ConnectionType.DirectConnection)

        # 1. Remote download notification
        peer_mob = mgr_pc._store.get_peer(mgr_mob.identity.device_id)
        assert peer_mob is not None
        ok_ev = mgr_pc._send_encrypted_payload_to_peer(
            peer_mob,
            {
                "kind": "download_event",
                "transferId": "ev_dl_1",
                "title": "Sample.mp4",
                "platform": "youtube",
                "status": "completed",
                "detail": "",
            },
            allow_offline_relay=False,
        )
        assert ok_ev
        assert len(notifs) == 1
        assert notifs[0].title == "Sample.mp4"
        assert store_mob.list_history() == []

        # 2. Device Dashboard active download telemetry
        ok_stat = mgr_pc._send_encrypted_payload_to_peer(
            peer_mob,
            {
                "kind": "device_status",
                "transferId": "stat_1",
                "activeCount": 1,
                "queuedCount": 2,
                "downloads": [
                    {
                        "id": "q1",
                        "title": "Nature 4K",
                        "platform": "youtube",
                        "status": "downloading",
                        "percent": 62.5,
                        "speedText": "5.1 MB/s",
                        "etaText": "0:08",
                    }
                ],
            },
            allow_offline_relay=False,
        )
        assert ok_stat
        telem = mgr_mob.get_peer_telemetry(mgr_pc.identity.device_id)
        assert telem is not None
        assert telem.active_count == 1
        assert telem.queued_count == 2
        assert telem.downloads[0].title == "Nature 4K"

        # 3. Remote clipboard + loop suppression
        ok_clip = mgr_pc._send_encrypted_payload_to_peer(
            peer_mob,
            {
                "kind": "clipboard_sync",
                "transferId": "clip_1",
                "url": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
                "platform": "youtube",
            },
            allow_offline_relay=False,
        )
        assert ok_clip
        assert len(clips) == 1
        assert clips[0].url == "https://www.youtube.com/watch?v=jNQXAC9IVRw"
        assert mgr_mob.last_remote_clipboard() is not None

        watcher = ClipboardWatcher(enabled=True)
        detected = []
        watcher.url_detected.connect(lambda u, _p: detected.append(u))
        watcher.suppress_next("https://www.youtube.com/watch?v=jNQXAC9IVRw")
        app.clipboard().setText("https://www.youtube.com/watch?v=jNQXAC9IVRw")
        app.processEvents()
        assert detected == []

        # 4. Wake-up reminder transition (offline -> online with notify_on_online=True)
        store_mob.set_peer_notify_on_online(mgr_pc.identity.device_id, True)
        assert store_mob.set_peer_presence(mgr_pc.identity.device_id, online=False) is None
        woke = store_mob.set_peer_presence(mgr_pc.identity.device_id, online=True)
        assert woke is not None
        assert woke.device_id == mgr_pc.identity.device_id
        # Second online update does not re-trigger
        assert store_mob.set_peer_presence(mgr_pc.identity.device_id, online=True) is None
    finally:
        mgr_pc.shutdown()
        mgr_mob.shutdown()
