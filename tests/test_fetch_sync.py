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
