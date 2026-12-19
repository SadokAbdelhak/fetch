"""Hybrid LAN + Cloud Relay manager for FETCH Sync cross-device encrypted link sharing."""

from __future__ import annotations

import ipaddress
import json
import secrets
import socket
import threading
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

import websocket
from PySide6.QtCore import QObject, Signal

from src.config import DEFAULT_SYNC_RELAY_URL, get_sync_identity_path
from src.core.platform_detector import detect_platform_for_url, extract_urls_from_text
from src.core.sync_crypto import (
    DeviceIdentity,
    build_qr_png_bytes,
    decrypt_json_payload,
    encrypt_json_payload,
    load_or_create_identity,
    save_identity,
)
from src.core.sync_store import SyncHistoryEntry, SyncInboxItem, SyncPeer, SyncStore


def detect_local_lan_ip() -> str:
    """Detect primary LAN IPv4 address without sending external traffic."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        ip_obj = ipaddress.ip_address(ip)
        if not ip_obj.is_loopback:
            return ip
    except OSError:
        pass
    finally:
        sock.close()

    try:
        host_ips = socket.gethostbyname_ex(socket.gethostname())[2]
        for candidate in host_ips:
            if not candidate.startswith("127.") and ":" not in candidate:
                return candidate
    except OSError:
        pass
    return "127.0.0.1"


def _http_json(
    url: str,
    *,
    method: str = "GET",
    token: str | None = None,
    payload: dict[str, Any] | None = None,
    timeout: float = 10.0,
) -> tuple[int, dict[str, Any]]:
    headers = {"Accept": "application/json"}
    data_bytes = None
    if payload is not None:
        data_bytes = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace").strip()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace").strip()
        try:
            err_json = json.loads(raw) if raw else {}
        except ValueError:
            err_json = {"error": raw or exc.reason}
        return exc.code, err_json
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        return 0, {"error": str(exc)}


def _to_ws_url(http_url: str, token: str) -> str:
    parsed = urlparse(http_url.rstrip("/"))
    scheme = "wss" if parsed.scheme == "https" else "ws"
    base_path = parsed.path.rstrip("/")
    ws_path = f"{base_path}/ws"
    return urlunparse((scheme, parsed.netloc, ws_path, "", f"token={token}", ""))


class _LanRequestHandler(BaseHTTPRequestHandler):
    """Lightweight LAN HTTP handler for direct same-network E2EE transfers & fallback pairing."""

    server_version = "FETCHSyncLAN/1.0"

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _send(self, code: int, body: dict[str, Any]) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0 or length > 256 * 1024:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        try:
            obj = json.loads(raw)
            return obj if isinstance(obj, dict) else {}
        except ValueError:
            return {}

    def do_GET(self) -> None:  # noqa: N802
        mgr: FetchSyncManager = self.server.sync_manager  # type: ignore[attr-defined]
        parsed = urlparse(self.path)
        if parsed.path == "/lan/ping":
            self._send(200, mgr.lan_info_payload())
            return
        if parsed.path.startswith("/lan/pairing/status"):
            params = dict(p.split("=", 1) for p in parsed.query.split("&") if "=" in p)
            sid = params.get("sessionId", "")
            code, payload = mgr.handle_lan_pairing_status(sid)
            self._send(code, payload)
            return
        self._send(404, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        mgr: FetchSyncManager = self.server.sync_manager  # type: ignore[attr-defined]
        parsed = urlparse(self.path)
        body = self._read_json()
        if parsed.path == "/lan/pairing/join":
            code, payload = mgr.handle_lan_pairing_join(body)
            self._send(code, payload)
            return
        if parsed.path == "/lan/transfer":
            code, payload = mgr.handle_lan_transfer(body)
            self._send(code, payload)
            return
        self._send(404, {"error": "Not found"})


@dataclass(frozen=True)
class PeerDownloadStatus:
    id: str
    title: str
    platform: str
    status: str
    percent: float
    speed_text: str = ""
    eta_text: str = ""


@dataclass(frozen=True)
class PeerTelemetry:
    device_id: str
    active_count: int
    queued_count: int
    downloads: list[PeerDownloadStatus] = field(default_factory=list)
    updated_at_ms: int = 0


@dataclass(frozen=True)
class RemoteClipboardEntry:
    transfer_id: str
    url: str
    platform: str
    from_device_id: str
    from_device_name: str
    received_at_ms: int


@dataclass(frozen=True)
class RemoteDownloadNotification:
    transfer_id: str
    title: str
    platform: str
    status: str  # "completed" | "failed"
    detail: str
    from_device_id: str
    from_device_name: str


class FetchSyncManager(QObject):
    """Coordinates device identity, QR/code pairing, LAN receiver, Cloud Relay WS, and E2EE transfers."""

    state_changed = Signal()
    connection_status_changed = Signal(str)  # e.g. "Connected (Cloud Relay + LAN)" | "LAN Only (Relay Offline)"
    pairing_session_created = Signal(dict)  # { sessionId, pairCode, qrPayloadJson, qrPngBytes, expiresAt }
    pairing_request_received = Signal(dict)  # { sessionId, pairCode, joiner: {...}, isLan: bool }
    pairing_completed = Signal(bool, str)  # success, message
    incoming_link_received = Signal(object)  # SyncInboxItem
    remote_download_notified = Signal(object)  # RemoteDownloadNotification
    remote_clipboard_received = Signal(object)  # RemoteClipboardEntry
    peer_came_online = Signal(object)  # SyncPeer
    status_message = Signal(str, str)  # msg, level

    def __init__(
        self,
        *,
        store: SyncStore | None = None,
        identity_path: Path | None = None,
        relay_url_override: str | None = None,
        enable_network_loops: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._store = store or SyncStore()
        self._identity_path = identity_path or get_sync_identity_path()
        self._identity: DeviceIdentity = load_or_create_identity(
            self._identity_path,
            relay_url_override or DEFAULT_SYNC_RELAY_URL,
        )
        if relay_url_override:
            self._identity.relay_url = relay_url_override.rstrip("/")

        self._stop_event = threading.Event()
        self._lan_server: ThreadingHTTPServer | None = None
        self._lan_port: int = 0
        self._lan_ip: str = detect_local_lan_ip()
        self._relay_connected: bool = False
        self._ws_app: websocket.WebSocketApp | None = None
        self._local_pairing_sessions: dict[str, dict[str, Any]] = {}
        self._active_pairing_session: dict[str, Any] | None = None
        self._pairing_lock = threading.Lock()
        self._worker_threads: list[threading.Thread] = []
        self._peer_telemetry: dict[str, PeerTelemetry] = {}
        self._last_remote_clipboard: RemoteClipboardEntry | None = None
        self._seen_event_ids: dict[str, int] = {}
        self._telemetry_lock = threading.Lock()
        self._local_telemetry_snapshot: dict[str, Any] = {
            "activeCount": 0,
            "queuedCount": 0,
            "downloads": [],
        }
        self._last_telemetry_push_ts: float = 0.0
        self.destroyed.connect(lambda _obj=None: self.shutdown())

        if enable_network_loops:
            self.start()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        self._stop_event.clear()
        self._start_lan_server()

        bg = threading.Thread(target=self._relay_supervisor_loop, name="FetchSyncRelay", daemon=True)
        bg.start()
        self._worker_threads.append(bg)

        poll = threading.Thread(target=self._periodic_sync_loop, name="FetchSyncPoll", daemon=True)
        poll.start()
        self._worker_threads.append(poll)

    def shutdown(self) -> None:
        self._stop_event.set()
        if self._ws_app is not None:
            try:
                self._ws_app.close()
            except Exception:  # noqa: BLE001
                pass
        if self._lan_server is not None:
            try:
                self._lan_server.shutdown()
                self._lan_server.server_close()
            except Exception:  # noqa: BLE001
                pass
            self._lan_server = None

    def _safe_emit(self, signal, *args) -> None:
        if self._stop_event.is_set():
            return
        try:
            signal.emit(*args)
        except RuntimeError:
            # Qt C++ wrapper was destroyed during test/app teardown
            pass

    def _start_lan_server(self) -> None:
        if self._lan_server is not None:
            return
        try:
            srv = ThreadingHTTPServer(("0.0.0.0", 0), _LanRequestHandler)
            srv.sync_manager = self  # type: ignore[attr-defined]
            self._lan_server = srv
            self._lan_port = int(srv.server_address[1])
            self._lan_ip = detect_local_lan_ip()
            t = threading.Thread(target=srv.serve_forever, name="FetchSyncLanServer", daemon=True)
            t.start()
            self._worker_threads.append(t)
        except OSError:
            self._lan_port = 0

    # ------------------------------------------------------------------
    # Public State Accessors
    # ------------------------------------------------------------------
    @property
    def identity(self) -> DeviceIdentity:
        return self._identity

    @property
    def lan_port(self) -> int:
        return self._lan_port

    @property
    def lan_ip(self) -> str:
        return self._lan_ip

    @property
    def is_relay_connected(self) -> bool:
        return self._relay_connected

    def connection_status_label(self) -> str:
        if self._relay_connected and self._lan_port > 0:
            return f"Online · Cloud Relay + LAN ({self._lan_ip}:{self._lan_port})"
        if self._relay_connected:
            return "Online · Cloud Relay"
        if self._lan_port > 0:
            return f"LAN Ready ({self._lan_ip}:{self._lan_port}) · Relay offline"
        return "Offline"

    def list_peers(self) -> list[SyncPeer]:
        return self._store.list_peers()

    def list_inbox(self) -> list[SyncInboxItem]:
        return self._store.list_inbox()

    def list_history(self) -> list[SyncHistoryEntry]:
        return self._store.list_history()

    def get_peer_telemetry(self, device_id: str) -> PeerTelemetry | None:
        with self._telemetry_lock:
            return self._peer_telemetry.get(device_id)

    def last_remote_clipboard(self) -> RemoteClipboardEntry | None:
        with self._telemetry_lock:
            return self._last_remote_clipboard

    def lan_info_payload(self) -> dict[str, Any]:
        return {
            "ok": True,
            "deviceId": self._identity.device_id,
            "deviceName": self._identity.device_name,
            "platform": self._identity.platform,
            "publicKey": self._identity.public_key_b64,
            "lanHost": self._lan_ip,
            "lanPort": self._lan_port,
        }

    # ------------------------------------------------------------------
    # Device Identity & Server Config
    # ------------------------------------------------------------------
    def rename_self(self, new_name: str) -> None:
        clean = new_name.strip()[:64]
        if not clean:
            return
        self._identity.device_name = clean
        save_identity(self._identity_path, self._identity)
        self.state_changed.emit()

        def _push() -> None:
            if self._ensure_registered():
                _http_json(
                    f"{self._identity.relay_url}/api/devices/me",
                    method="PATCH",
                    token=self._identity.auth_token,
                    payload={"deviceName": clean, "lanHost": self._lan_ip, "lanPort": self._lan_port},
                )

        threading.Thread(target=_push, daemon=True).start()

    def rename_peer(self, device_id: str, custom_name: str) -> None:
        self._store.rename_peer(device_id, custom_name)
        self.state_changed.emit()

    def set_peer_notify_on_online(self, device_id: str, enabled: bool) -> None:
        self._store.set_peer_notify_on_online(device_id, enabled)
        self._safe_emit(self.state_changed)

    def set_remote_clipboard_enabled(self, enabled: bool) -> None:
        self._identity.remote_clipboard_enabled = bool(enabled)
        save_identity(self._identity_path, self._identity)
        self._safe_emit(self.state_changed)

    def set_remote_notifications_enabled(self, enabled: bool) -> None:
        self._identity.remote_notifications_enabled = bool(enabled)
        save_identity(self._identity_path, self._identity)
        self._safe_emit(self.state_changed)

    def set_relay_url(self, relay_url: str) -> None:
        cleaned = relay_url.strip().rstrip("/") or DEFAULT_SYNC_RELAY_URL
        if cleaned == self._identity.relay_url:
            return
        self._identity.relay_url = cleaned
        self._identity.auth_token = ""
        self._identity.registered_relay_url = ""
        save_identity(self._identity_path, self._identity)
        if self._ws_app is not None:
            try:
                self._ws_app.close()
            except Exception:  # noqa: BLE001
                pass
        self._relay_connected = False
        self._safe_emit(self.connection_status_changed, self.connection_status_label())
        threading.Thread(target=self.refresh_from_relay, daemon=True).start()

    # ------------------------------------------------------------------
    # Relay Registration & Background Loops
    # ------------------------------------------------------------------
    def _ensure_registered(self) -> bool:
        relay = self._identity.relay_url.rstrip("/")
        if not relay:
            return False
        if self._identity.auth_token and self._identity.registered_relay_url == relay:
            return True

        code, data = _http_json(
            f"{relay}/api/devices/register",
            method="POST",
            payload={
                "deviceId": self._identity.device_id,
                "deviceName": self._identity.device_name,
                "platform": self._identity.platform,
                "publicKey": self._identity.public_key_b64,
                "lanHost": self._lan_ip,
                "lanPort": self._lan_port,
            },
            timeout=8.0,
        )
        if code in (200, 201) and data.get("authToken"):
            self._identity.auth_token = str(data["authToken"])
            self._identity.registered_relay_url = relay
            save_identity(self._identity_path, self._identity)
            return True
        return False

    def refresh_from_relay(self) -> None:
        if not self._ensure_registered():
            return
        relay = self._identity.relay_url.rstrip("/")
        token = self._identity.auth_token

        code, peers_data = _http_json(f"{relay}/api/devices/links", token=token, timeout=8.0)
        if code == 401:
            self._identity.auth_token = ""
            if self._ensure_registered():
                code, peers_data = _http_json(f"{relay}/api/devices/links", token=self._identity.auth_token, timeout=8.0)
        if code == 200 and isinstance(peers_data.get("devices"), list):
            woke_peers = self._store.upsert_peers_from_relay(peers_data["devices"])
            self._safe_emit(self.state_changed)
            for wp in woke_peers:
                self._safe_emit(self.peer_came_online, wp)

        self._pull_pending_and_flush()

    def _pull_pending_and_flush(self) -> None:
        if not self._identity.auth_token:
            return
        relay = self._identity.relay_url.rstrip("/")
        token = self._identity.auth_token

        code, pending_data = _http_json(f"{relay}/api/transfers/pending", token=token, timeout=8.0)
        if code == 200:
            incoming = pending_data.get("incoming") or []
            receipts = pending_data.get("receipts") or []
            acked_ids: list[str] = []
            for item in incoming:
                if self._process_encrypted_incoming(item, transport="relay"):
                    acked_ids.append(str(item.get("transferId") or ""))
            if acked_ids:
                _http_json(
                    f"{relay}/api/transfers/ack",
                    method="POST",
                    token=token,
                    payload={"transferIds": acked_ids},
                    timeout=8.0,
                )
            for rec in receipts:
                tid = str(rec.get("transferId") or "")
                st = str(rec.get("status") or "delivered")
                if tid:
                    self._store.update_transfer_status(tid, status=st, transport="relay")
            if acked_ids or receipts:
                self._safe_emit(self.state_changed)

        # Retry any locally queued transfers
        for row in self._store.list_local_retry_outbox():
            c2, resp2 = _http_json(
                f"{relay}/api/transfers/send",
                method="POST",
                token=token,
                payload={
                    "transferId": row.transfer_id,
                    "toDeviceId": row.to_device_id,
                    "ciphertextB64": row.ciphertext_b64,
                    "nonceB64": row.nonce_b64,
                    "senderPubKeyB64": row.sender_pubkey_b64,
                },
                timeout=8.0,
            )
            if c2 in (200, 202):
                self._store.mark_outbox_uploaded_to_relay(row.transfer_id)
                self._safe_emit(self.state_changed)

    def _relay_supervisor_loop(self) -> None:
        backoff = 1.0
        while not self._stop_event.is_set():
            if not self._ensure_registered():
                self._relay_connected = False
                self._safe_emit(self.connection_status_changed, self.connection_status_label())
                self._stop_event.wait(min(15.0, backoff))
                backoff = min(15.0, backoff * 1.5)
                continue

            if self._stop_event.is_set():
                break

            self.refresh_from_relay()
            ws_url = _to_ws_url(self._identity.relay_url, self._identity.auth_token)

            def on_open(_ws) -> None:
                nonlocal backoff
                backoff = 1.0
                self._relay_connected = True
                self._safe_emit(self.connection_status_changed, self.connection_status_label())
                threading.Thread(target=self.refresh_from_relay, daemon=True).start()

            def on_message(_ws, raw: str) -> None:
                self._handle_ws_event(raw)

            def on_close(_ws, _code, _reason) -> None:
                self._relay_connected = False
                self._safe_emit(self.connection_status_changed, self.connection_status_label())

            def on_error(_ws, _err) -> None:
                self._relay_connected = False

            app = websocket.WebSocketApp(
                ws_url,
                on_open=on_open,
                on_message=on_message,
                on_close=on_close,
                on_error=on_error,
            )
            self._ws_app = app
            try:
                app.run_forever(ping_interval=25, ping_timeout=10)
            except Exception:  # noqa: BLE001
                pass

            self._relay_connected = False
            self._safe_emit(self.connection_status_changed, self.connection_status_label())
            if not self._stop_event.is_set():
                self._stop_event.wait(min(15.0, backoff))
                backoff = min(15.0, backoff * 1.5)

    def _periodic_sync_loop(self) -> None:
        while not self._stop_event.wait(8.0):
            if self._stop_event.is_set():
                break
            # Poll relay receipts/transfers when WS isn't open + check active pairing session
            if not self._relay_connected and self._identity.auth_token:
                self.refresh_from_relay()
            elif self._identity.auth_token and self._store.list_local_retry_outbox():
                self._pull_pending_and_flush()

            # Refresh peer LAN/online presence
            if self._identity.auth_token and self._relay_connected:
                self._poll_active_pairing_session()

    def _handle_ws_event(self, raw: str) -> None:
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        etype = msg.get("type")
        payload = msg.get("payload") or {}

        if etype == "presence.update":
            did = str(payload.get("deviceId") or "")
            is_online = bool(payload.get("online"))
            if did:
                woke_peer = self._store.set_peer_presence(
                    did,
                    online=is_online,
                    lan_host=str(payload.get("lanHost") or ""),
                    lan_port=int(payload.get("lanPort") or 0),
                    last_seen=int(payload.get("lastSeen") or 0),
                )
                self._safe_emit(self.state_changed)
                if woke_peer is not None:
                    self._safe_emit(self.peer_came_online, woke_peer)
                if is_online:
                    threading.Thread(
                        target=self._push_local_telemetry_to_peer,
                        args=(did,),
                        daemon=True,
                    ).start()

        elif etype == "pairing.join_request":
            self._safe_emit(self.pairing_request_received, {**payload, "isLan": False})

        elif etype == "pairing.authorized":
            peer_obj = payload.get("peer") or {}
            link_id = str(payload.get("linkId") or "")
            if peer_obj.get("deviceId"):
                self._store.upsert_peer(
                    SyncPeer(
                        device_id=str(peer_obj["deviceId"]),
                        device_name=str(peer_obj.get("deviceName") or "FETCH Device"),
                        custom_name="",
                        platform=str(peer_obj.get("platform") or "unknown"),
                        public_key=str(peer_obj.get("publicKey") or ""),
                        link_id=link_id,
                        lan_host=str(peer_obj.get("lanHost") or ""),
                        lan_port=int(peer_obj.get("lanPort") or 0),
                        online=bool(peer_obj.get("online", True)),
                        last_seen=int(time.time() * 1000),
                    )
                )
                self._safe_emit(self.state_changed)
                self._safe_emit(self.pairing_completed, True, f"Paired with {peer_obj.get('deviceName', 'device')}.")

        elif etype == "pairing.rejected":
            self._safe_emit(self.pairing_completed, False, "Pairing request was declined by the other device.")

        elif etype == "link.revoked":
            pid = str(payload.get("peerDeviceId") or "")
            if pid:
                self._store.remove_peer(pid)
                self._safe_emit(self.state_changed)

        elif etype == "transfer.incoming":
            if self._process_encrypted_incoming(payload, transport="relay"):
                tid = str(payload.get("transferId") or "")
                if tid and self._identity.auth_token:
                    threading.Thread(
                        target=_http_json,
                        args=(f"{self._identity.relay_url.rstrip('/')}/api/transfers/ack",),
                        kwargs={
                            "method": "POST",
                            "token": self._identity.auth_token,
                            "payload": {"transferIds": [tid]},
                        },
                        daemon=True,
                    ).start()
                self._safe_emit(self.state_changed)

        elif etype == "transfer.delivered":
            tid = str(payload.get("transferId") or "")
            if tid:
                self._store.update_transfer_status(tid, status="delivered", transport="relay")
                self._safe_emit(self.state_changed)

        elif etype == "transfer.cancelled":
            tid = str(payload.get("transferId") or "")
            if tid:
                self._store.update_transfer_status(tid, status="cancelled")
                self._safe_emit(self.state_changed)

    # ------------------------------------------------------------------
    # Pairing Workflows (QR + Code + Explicit Authorization)
    # ------------------------------------------------------------------
    def create_pairing_session_async(self) -> None:
        threading.Thread(target=self.create_pairing_session, daemon=True).start()

    def create_pairing_session(self) -> dict[str, Any]:
        """Create a pairing code + QR payload (on Relay when online, plus local LAN fallback)."""
        self._start_lan_server()
        session_id = str(uuid.uuid4())
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        pair_code = "".join(secrets.choice(alphabet) for _ in range(6))
        expires_at = int(time.time() * 1000) + 300_000
        mode = "lan"

        if self._ensure_registered():
            code, data = _http_json(
                f"{self._identity.relay_url.rstrip('/')}/api/pairing/create",
                method="POST",
                token=self._identity.auth_token,
                payload={"lanHost": self._lan_ip, "lanPort": self._lan_port},
                timeout=8.0,
            )
            if code == 201 and data.get("pairCode"):
                session_id = str(data["sessionId"])
                pair_code = str(data["pairCode"])
                expires_at = int(data.get("expiresAt") or expires_at)
                mode = "relay"

        with self._pairing_lock:
            self._local_pairing_sessions[session_id] = {
                "sessionId": session_id,
                "pairCode": pair_code,
                "status": "waiting",
                "expiresAt": expires_at,
                "joiner": None,
                "linkId": "",
                "mode": mode,
            }
            self._active_pairing_session = self._local_pairing_sessions[session_id]

        qr_obj = {
            "v": 1,
            "sessionId": session_id,
            "pairCode": pair_code,
            "relayUrl": self._identity.relay_url.rstrip("/"),
            "deviceId": self._identity.device_id,
            "deviceName": self._identity.device_name,
            "platform": self._identity.platform,
            "publicKey": self._identity.public_key_b64,
            "lanHost": self._lan_ip,
            "lanPort": self._lan_port,
            "expiresAt": expires_at,
        }
        qr_json = json.dumps(qr_obj, separators=(",", ":"))
        qr_png = build_qr_png_bytes(qr_json, box_size=7)
        result = {
            "sessionId": session_id,
            "pairCode": pair_code,
            "qrPayloadJson": qr_json,
            "qrPngBytes": qr_png,
            "expiresAt": expires_at,
            "mode": mode,
        }
        self.pairing_session_created.emit(result)
        return result

    def _poll_active_pairing_session(self) -> None:
        with self._pairing_lock:
            sess = dict(self._active_pairing_session) if self._active_pairing_session else None
        if not sess or sess.get("status") not in ("waiting", "awaiting_authorization"):
            return
        if sess.get("mode") != "relay" or not self._identity.auth_token:
            return
        code, data = _http_json(
            f"{self._identity.relay_url.rstrip('/')}/api/pairing/status?sessionId={sess['sessionId']}",
            token=self._identity.auth_token,
            timeout=6.0,
        )
        if code == 200 and data.get("status") == "awaiting_authorization" and data.get("peer"):
            with self._pairing_lock:
                if self._active_pairing_session and self._active_pairing_session["sessionId"] == sess["sessionId"]:
                    self._active_pairing_session["status"] = "awaiting_authorization"
            self.pairing_request_received.emit(
                {
                    "sessionId": sess["sessionId"],
                    "pairCode": sess["pairCode"],
                    "joiner": data["peer"],
                    "isLan": False,
                }
            )

    def join_pairing_by_code_async(self, raw_input: str) -> None:
        threading.Thread(target=self.join_pairing_by_code, args=(raw_input,), daemon=True).start()

    def join_pairing_by_code(self, raw_input: str) -> tuple[bool, str]:
        """Join an initiator's pairing session via 6-char code or pasted QR JSON payload."""
        text = raw_input.strip()
        if not text:
            self.pairing_completed.emit(False, "Enter a pairing code first.")
            return False, "Enter a pairing code first."

        qr_meta: dict[str, Any] = {}
        pair_code = text
        if text.startswith("{"):
            try:
                qr_meta = json.loads(text)
                pair_code = str(qr_meta.get("pairCode") or "")
            except ValueError:
                pass

        if self._ensure_registered():
            body: dict[str, Any] = {"lanHost": self._lan_ip, "lanPort": self._lan_port}
            if qr_meta.get("sessionId"):
                body["sessionId"] = qr_meta["sessionId"]
            else:
                body["pairCode"] = pair_code.upper()
            code, data = _http_json(
                f"{self._identity.relay_url.rstrip('/')}/api/pairing/join",
                method="POST",
                token=self._identity.auth_token,
                payload=body,
                timeout=8.0,
            )
            if code == 200:
                sid = str(data["sessionId"])
                self.status_message.emit(
                    "Pairing request sent! Approve it on the other device.",
                    "info",
                )
                threading.Thread(target=self._wait_for_relay_authorization, args=(sid,), daemon=True).start()
                return True, "Waiting for authorization on peer device..."
            elif code in (400, 404, 409, 410):
                msg = str(data.get("error") or "Pairing failed.")
                self.pairing_completed.emit(False, msg)
                return False, msg

        # LAN pairing fallback if QR contains lanHost & lanPort
        lan_host = str(qr_meta.get("lanHost") or "").strip()
        lan_port = int(qr_meta.get("lanPort") or 0)
        if lan_host and lan_port > 0:
            code, data = _http_json(
                f"http://{lan_host}:{lan_port}/lan/pairing/join",
                method="POST",
                payload={
                    "sessionId": qr_meta.get("sessionId", ""),
                    "pairCode": pair_code,
                    "joiner": self.lan_info_payload(),
                },
                timeout=3.0,
            )
            if code == 200:
                sid = str(data["sessionId"])
                threading.Thread(
                    target=self._wait_for_lan_authorization,
                    args=(lan_host, lan_port, sid),
                    daemon=True,
                ).start()
                return True, "Waiting for LAN authorization on peer device..."

        err = "Could not reach relay or peer device for pairing."
        self.pairing_completed.emit(False, err)
        return False, err

    def _wait_for_relay_authorization(self, session_id: str) -> None:
        deadline = time.time() + 120.0
        while time.time() < deadline and not self._stop_event.is_set():
            code, data = _http_json(
                f"{self._identity.relay_url.rstrip('/')}/api/pairing/status?sessionId={session_id}",
                token=self._identity.auth_token,
                timeout=6.0,
            )
            if code == 200:
                st = data.get("status")
                if st == "authorized" and data.get("peer"):
                    p = data["peer"]
                    self._store.upsert_peer(
                        SyncPeer(
                            device_id=str(p["deviceId"]),
                            device_name=str(p.get("deviceName") or "FETCH Device"),
                            custom_name="",
                            platform=str(p.get("platform") or "unknown"),
                            public_key=str(p.get("publicKey") or ""),
                            link_id=str(data.get("linkId") or ""),
                            lan_host=str(p.get("lanHost") or ""),
                            lan_port=int(p.get("lanPort") or 0),
                            online=True,
                            last_seen=int(time.time() * 1000),
                        )
                    )
                    self.state_changed.emit()
                    self.pairing_completed.emit(True, f"Paired with {p.get('deviceName', 'device')}.")
                    return
                if st in ("rejected", "expired"):
                    self.pairing_completed.emit(False, f"Pairing was {st}.")
                    return
            self._stop_event.wait(1.5)

    def _wait_for_lan_authorization(self, lan_host: str, lan_port: int, session_id: str) -> None:
        deadline = time.time() + 120.0
        while time.time() < deadline and not self._stop_event.is_set():
            code, data = _http_json(
                f"http://{lan_host}:{lan_port}/lan/pairing/status?sessionId={session_id}",
                timeout=2.5,
            )
            if code == 200:
                st = data.get("status")
                if st == "authorized" and data.get("initiator"):
                    p = data["initiator"]
                    self._store.upsert_peer(
                        SyncPeer(
                            device_id=str(p["deviceId"]),
                            device_name=str(p.get("deviceName") or "FETCH Device"),
                            custom_name="",
                            platform=str(p.get("platform") or "unknown"),
                            public_key=str(p.get("publicKey") or ""),
                            link_id=str(data.get("linkId") or f"lan-{uuid.uuid4()}"),
                            lan_host=lan_host,
                            lan_port=lan_port,
                            online=True,
                            last_seen=int(time.time() * 1000),
                        )
                    )
                    self.state_changed.emit()
                    self.pairing_completed.emit(True, f"Paired via LAN with {p.get('deviceName', 'device')}.")
                    return
                if st == "rejected":
                    self.pairing_completed.emit(False, "Pairing was declined.")
                    return
            self._stop_event.wait(1.2)

    def authorize_pairing_async(self, session_id: str, approve: bool, *, is_lan: bool = False) -> None:
        threading.Thread(
            target=self.authorize_pairing,
            args=(session_id, approve),
            kwargs={"is_lan": is_lan},
            daemon=True,
        ).start()

    def authorize_pairing(self, session_id: str, approve: bool, *, is_lan: bool = False) -> tuple[bool, str]:
        with self._pairing_lock:
            local = self._local_pairing_sessions.get(session_id)

        if is_lan and local is not None:
            if not approve:
                local["status"] = "rejected"
                self.pairing_completed.emit(False, "Pairing declined.")
                return False, "Declined"
            j = local.get("joiner") or {}
            link_id = f"lan-{uuid.uuid4()}"
            local["status"] = "authorized"
            local["linkId"] = link_id
            self._store.upsert_peer(
                SyncPeer(
                    device_id=str(j["deviceId"]),
                    device_name=str(j.get("deviceName") or "FETCH Device"),
                    custom_name="",
                    platform=str(j.get("platform") or "unknown"),
                    public_key=str(j.get("publicKey") or ""),
                    link_id=link_id,
                    lan_host=str(j.get("lanHost") or ""),
                    lan_port=int(j.get("lanPort") or 0),
                    online=True,
                    last_seen=int(time.time() * 1000),
                )
            )
            self.state_changed.emit()
            self.pairing_completed.emit(True, f"Paired via LAN with {j.get('deviceName', 'device')}.")
            return True, "Authorized"

        code, data = _http_json(
            f"{self._identity.relay_url.rstrip('/')}/api/pairing/authorize",
            method="POST",
            token=self._identity.auth_token,
            payload={"sessionId": session_id, "approve": approve},
            timeout=8.0,
        )
        if code == 200:
            if not approve:
                if local:
                    local["status"] = "rejected"
                self.pairing_completed.emit(False, "Pairing request declined.")
                return False, "Declined"
            p = data.get("peer") or {}
            if p.get("deviceId"):
                self._store.upsert_peer(
                    SyncPeer(
                        device_id=str(p["deviceId"]),
                        device_name=str(p.get("deviceName") or "FETCH Device"),
                        custom_name="",
                        platform=str(p.get("platform") or "unknown"),
                        public_key=str(p.get("publicKey") or ""),
                        link_id=str(data.get("linkId") or ""),
                        lan_host=str(p.get("lanHost") or ""),
                        lan_port=int(p.get("lanPort") or 0),
                        online=bool(p.get("online", True)),
                        last_seen=int(time.time() * 1000),
                    )
                )
            if local:
                local["status"] = "authorized"
            self.state_changed.emit()
            self.pairing_completed.emit(True, f"Paired with {p.get('deviceName', 'device')}.")
            return True, "Authorized"

        err = str(data.get("error") or "Failed to authorize pairing.")
        self.pairing_completed.emit(False, err)
        return False, err

    def handle_lan_pairing_join(self, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        sid = str(body.get("sessionId") or "").strip()
        code = str(body.get("pairCode") or "").strip().upper()
        joiner = body.get("joiner") or {}
        if not joiner.get("deviceId") or not joiner.get("publicKey"):
            return 400, {"error": "Invalid joiner payload."}

        with self._pairing_lock:
            sess = self._local_pairing_sessions.get(sid) if sid else next(
                (s for s in self._local_pairing_sessions.values() if s["pairCode"] == code),
                None,
            )
            if not sess:
                return 404, {"error": "Pairing session not found."}
            if sess["expiresAt"] < int(time.time() * 1000):
                return 410, {"error": "Pairing code expired."}
            if sess["status"] != "waiting":
                return 409, {"error": "Pairing session is no longer waiting."}
            sess["joiner"] = joiner
            sess["status"] = "awaiting_authorization"

        self.pairing_request_received.emit(
            {
                "sessionId": sess["sessionId"],
                "pairCode": sess["pairCode"],
                "joiner": joiner,
                "isLan": True,
            }
        )
        return 200, {"sessionId": sess["sessionId"], "status": "awaiting_authorization"}

    def handle_lan_pairing_status(self, session_id: str) -> tuple[int, dict[str, Any]]:
        with self._pairing_lock:
            sess = self._local_pairing_sessions.get(session_id)
        if not sess:
            return 404, {"error": "Session not found"}
        resp: dict[str, Any] = {
            "sessionId": sess["sessionId"],
            "status": sess["status"],
            "linkId": sess.get("linkId", ""),
        }
        if sess["status"] == "authorized":
            resp["initiator"] = self.lan_info_payload()
        return 200, resp

    def remove_peer_async(self, device_id: str) -> None:
        threading.Thread(target=self.remove_peer, args=(device_id,), daemon=True).start()

    def remove_peer(self, device_id: str) -> None:
        self._store.remove_peer(device_id)
        self.state_changed.emit()
        if self._identity.auth_token:
            _http_json(
                f"{self._identity.relay_url.rstrip('/')}/api/devices/links/{device_id}",
                method="DELETE",
                token=self._identity.auth_token,
                timeout=6.0,
            )

    # ------------------------------------------------------------------
    # Sending, Receiving, & Offline Queueing
    # ------------------------------------------------------------------
    def send_links_async(self, peer_device_id: str, raw_urls_text: str) -> None:
        threading.Thread(
            target=self.send_links,
            args=(peer_device_id, raw_urls_text),
            daemon=True,
        ).start()

    def send_links(self, peer_device_id: str, raw_urls_text: str) -> tuple[bool, str]:
        urls = extract_urls_from_text(raw_urls_text)
        valid_urls = [u for u in urls if detect_platform_for_url(u) is not None]
        if not valid_urls:
            msg = "No supported media URLs found (YouTube, TikTok, Instagram, X, Facebook, or Reddit)."
            self.status_message.emit(msg, "warning")
            return False, msg

        peer = self._store.get_peer(peer_device_id)
        if peer is None:
            msg = "Selected destination device is no longer paired."
            self.status_message.emit(msg, "error")
            return False, msg

        transfer_id = str(uuid.uuid4())
        now_ms = int(time.time() * 1000)
        plaintext = {
            "transferId": transfer_id,
            "urls": valid_urls,
            "fromDeviceId": self._identity.device_id,
            "fromDeviceName": self._identity.device_name,
            "fromPlatform": self._identity.platform,
            "createdAt": now_ms,
        }
        ciphertext_b64, nonce_b64 = encrypt_json_payload(
            self._identity.private_pem,
            peer.public_key,
            plaintext,
        )

        self._store.record_outgoing(
            transfer_id=transfer_id,
            urls=valid_urls,
            from_device_name=self._identity.device_name,
            to_device_id=peer.device_id,
            to_device_name=peer.display_name,
            ciphertext_b64=ciphertext_b64,
            nonce_b64=nonce_b64,
            sender_pubkey_b64=self._identity.public_key_b64,
            transport="queued",
            status="pending",
        )
        self.state_changed.emit()

        # 1. Try direct same-network LAN delivery first when peer advertises a LAN endpoint
        if peer.lan_host and peer.lan_port > 0:
            lan_code, lan_resp = _http_json(
                f"http://{peer.lan_host}:{peer.lan_port}/lan/transfer",
                method="POST",
                payload={
                    "transferId": transfer_id,
                    "fromDeviceId": self._identity.device_id,
                    "fromDeviceName": self._identity.device_name,
                    "fromPlatform": self._identity.platform,
                    "ciphertextB64": ciphertext_b64,
                    "nonceB64": nonce_b64,
                    "senderPubKeyB64": self._identity.public_key_b64,
                    "createdAt": now_ms,
                },
                timeout=0.85,
            )
            if lan_code == 200 and lan_resp.get("ok"):
                self._store.update_transfer_status(transfer_id, status="delivered", transport="lan")
                self.state_changed.emit()
                msg = f"Delivered {len(valid_urls)} link(s) to {peer.display_name} via LAN."
                self.status_message.emit(msg, "success")
                return True, msg

        # 2. Fallback to Cloud Relay (supports different networks + offline recipient queue)
        if self._ensure_registered():
            code, data = _http_json(
                f"{self._identity.relay_url.rstrip('/')}/api/transfers/send",
                method="POST",
                token=self._identity.auth_token,
                payload={
                    "transferId": transfer_id,
                    "toDeviceId": peer.device_id,
                    "ciphertextB64": ciphertext_b64,
                    "nonceB64": nonce_b64,
                    "senderPubKeyB64": self._identity.public_key_b64,
                },
                timeout=8.0,
            )
            if code in (200, 202):
                self._store.mark_outbox_uploaded_to_relay(transfer_id)
                self.state_changed.emit()
                rec_online = bool(data.get("recipientOnline"))
                msg = (
                    f"Sent {len(valid_urls)} link(s) to {peer.display_name} via Cloud Relay."
                    if rec_online
                    else f"{peer.display_name} is offline — queued for delivery on reconnect."
                )
                self.status_message.emit(msg, "success" if rec_online else "info")
                return True, msg
            elif code == 403:
                self._store.update_transfer_status(
                    transfer_id,
                    status="failed",
                    transport="relay",
                    error_message="Destination device is not paired.",
                )
                self.state_changed.emit()
                self.status_message.emit("Destination device rejected or is unpaired.", "error")
                return False, "Unpaired destination"

        # 3. Relay also currently unreachable -> remain pending in local outbox
        msg = f"Queued {len(valid_urls)} link(s) locally — will send when online."
        self.status_message.emit(msg, "info")
        return True, msg

    def _mark_event_seen(self, transfer_id: str) -> bool:
        """Return True if this non-history event transferId was NOT seen yet."""
        now_ms = int(time.time() * 1000)
        with self._telemetry_lock:
            if transfer_id in self._seen_event_ids:
                return False
            self._seen_event_ids[transfer_id] = now_ms
            if len(self._seen_event_ids) > 400:
                oldest = sorted(self._seen_event_ids.items(), key=lambda kv: kv[1])[:100]
                for k, _ in oldest:
                    self._seen_event_ids.pop(k, None)
            return True

    def _send_encrypted_payload_to_peer(
        self,
        peer: SyncPeer,
        payload_body: dict[str, Any],
        *,
        allow_offline_relay: bool,
    ) -> bool:
        if not peer.public_key:
            return False
        transfer_id = str(payload_body.get("transferId") or uuid.uuid4())
        now_ms = int(payload_body.get("createdAt") or int(time.time() * 1000))
        payload = {
            **payload_body,
            "transferId": transfer_id,
            "fromDeviceId": self._identity.device_id,
            "fromDeviceName": self._identity.device_name,
            "fromPlatform": self._identity.platform,
            "createdAt": now_ms,
        }
        ct_b64, nonce_b64 = encrypt_json_payload(self._identity.private_pem, peer.public_key, payload)

        if peer.lan_host and peer.lan_port > 0:
            lc, lresp = _http_json(
                f"http://{peer.lan_host}:{peer.lan_port}/lan/transfer",
                method="POST",
                payload={
                    "transferId": transfer_id,
                    "fromDeviceId": self._identity.device_id,
                    "fromDeviceName": self._identity.device_name,
                    "fromPlatform": self._identity.platform,
                    "ciphertextB64": ct_b64,
                    "nonceB64": nonce_b64,
                    "senderPubKeyB64": self._identity.public_key_b64,
                    "createdAt": now_ms,
                },
                timeout=0.8,
            )
            if lc == 200 and lresp.get("ok"):
                return True

        if not allow_offline_relay and not peer.online:
            return False

        if self._ensure_registered():
            rc, _ = _http_json(
                f"{self._identity.relay_url.rstrip('/')}/api/transfers/send",
                method="POST",
                token=self._identity.auth_token,
                payload={
                    "transferId": transfer_id,
                    "toDeviceId": peer.device_id,
                    "ciphertextB64": ct_b64,
                    "nonceB64": nonce_b64,
                    "senderPubKeyB64": self._identity.public_key_b64,
                },
                timeout=6.0,
            )
            return rc in (200, 202)
        return False

    def broadcast_download_event_async(
        self,
        *,
        title: str,
        platform: str,
        status: str,
        detail: str = "",
    ) -> None:
        """Notify paired devices (E2EE) when a download completes or fails on this PC."""
        if not self._identity.remote_notifications_enabled:
            return
        peers = self._store.list_peers()
        if not peers:
            return

        def _worker() -> None:
            body = {
                "kind": "download_event",
                "title": title[:160],
                "platform": platform,
                "status": status,
                "detail": detail[:200],
            }
            for peer in peers:
                self._send_encrypted_payload_to_peer(
                    peer,
                    {**body, "transferId": f"ev_{uuid.uuid4()}"},
                    allow_offline_relay=True,
                )

        threading.Thread(target=_worker, daemon=True).start()

    def send_clipboard_url_async(self, url: str, platform: str | None = None, *, manual: bool = False) -> None:
        """Push a copied supported media URL to online paired devices for Remote Clipboard."""
        clean = url.strip()
        if not clean:
            return
        plat_obj = detect_platform_for_url(clean)
        if not manual and plat_obj is None:
            return
        if not manual and not self._identity.remote_clipboard_enabled:
            return
        peers = self._store.list_peers()
        if not peers:
            if manual:
                self._safe_emit(self.status_message, "Pair a device first to push your clipboard.", "warning")
            return

        def _worker() -> None:
            plat_str = platform or (plat_obj.value if plat_obj else "unknown")
            sent = 0
            for peer in peers:
                if self._send_encrypted_payload_to_peer(
                    peer,
                    {
                        "kind": "clipboard_sync",
                        "transferId": f"clip_{uuid.uuid4()}",
                        "url": clean,
                        "platform": plat_str,
                    },
                    allow_offline_relay=False,
                ):
                    sent += 1
            if manual:
                if sent > 0:
                    self._safe_emit(
                        self.status_message,
                        f"Pushed clipboard URL to {sent} online device(s).",
                        "success",
                    )
                else:
                    self._safe_emit(
                        self.status_message,
                        "No paired devices are currently online to receive Remote Clipboard.",
                        "warning",
                    )

        threading.Thread(target=_worker, daemon=True).start()

    def update_local_queue_telemetry(self, items: list[Any], *, force: bool = False) -> None:
        """Throttled broadcast of active/queued downloads to online peers for Device Dashboard."""
        active_entries: list[dict[str, Any]] = []
        active_count = 0
        queued_count = 0
        for it in items:
            st = str(getattr(getattr(it, "status", ""), "value", getattr(it, "status", "")))
            if st == "downloading":
                active_count += 1
            elif st == "queued":
                queued_count += 1
            if st in ("downloading", "queued", "paused") and len(active_entries) < 6:
                analysis = getattr(getattr(it, "request", None), "analysis", None)
                title = getattr(analysis, "title", None) or getattr(it, "title", "Download")
                plat = getattr(getattr(analysis, "platform", None), "value", getattr(it, "platform", "unknown"))
                pct = float(getattr(it, "progress_percent", 0.0) or 0.0)
                active_entries.append(
                    {
                        "id": str(getattr(it, "id", "")),
                        "title": str(title)[:90],
                        "platform": str(plat),
                        "status": st,
                        "percent": round(pct, 1),
                        "speedText": str(getattr(it, "speed_text", "") or ""),
                        "etaText": str(getattr(it, "eta_text", "") or ""),
                    }
                )

        snapshot = {
            "activeCount": active_count,
            "queuedCount": queued_count,
            "downloads": active_entries,
        }
        now = time.monotonic()
        with self._telemetry_lock:
            prev_active = int(self._local_telemetry_snapshot.get("activeCount", 0))
            prev_queued = int(self._local_telemetry_snapshot.get("queuedCount", 0))
            self._local_telemetry_snapshot = snapshot
            important_change = (active_count != prev_active) or (queued_count != prev_queued)
            if not force and not important_change and (now - self._last_telemetry_push_ts) < 2.0:
                return
            self._last_telemetry_push_ts = now

        peers = [p for p in self._store.list_peers() if p.online or (p.lan_host and p.lan_port > 0)]
        if not peers:
            return
        threading.Thread(
            target=self._broadcast_telemetry_snapshot,
            args=(peers, snapshot),
            daemon=True,
        ).start()

    def _push_local_telemetry_to_peer(self, device_id: str) -> None:
        peer = self._store.get_peer(device_id)
        if peer is None:
            return
        with self._telemetry_lock:
            snapshot = dict(self._local_telemetry_snapshot)
        self._broadcast_telemetry_snapshot([peer], snapshot)

    def _broadcast_telemetry_snapshot(self, peers: list[SyncPeer], snapshot: dict[str, Any]) -> None:
        for peer in peers:
            self._send_encrypted_payload_to_peer(
                peer,
                {
                    "kind": "device_status",
                    "transferId": f"stat_{uuid.uuid4()}",
                    **snapshot,
                },
                allow_offline_relay=False,
            )

    def handle_lan_transfer(self, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        ok = self._process_encrypted_incoming(body, transport="lan")
        if ok:
            self._safe_emit(self.state_changed)
            return 200, {"ok": True, "transferId": body.get("transferId")}
        return 403, {"error": "Rejected encrypted transfer from unknown or invalid peer."}

    def _process_encrypted_incoming(self, raw: dict[str, Any], *, transport: str) -> bool:
        transfer_id = str(raw.get("transferId") or "").strip()
        from_id = str(raw.get("fromDeviceId") or "").strip()
        ciphertext_b64 = str(raw.get("ciphertextB64") or "").strip()
        nonce_b64 = str(raw.get("nonceB64") or "").strip()
        if not transfer_id or not from_id or not ciphertext_b64 or not nonce_b64:
            return False

        peer = self._store.get_peer(from_id)
        if peer is None or not peer.public_key:
            return False

        if self._store.has_transfer_in_history(transfer_id):
            return True  # Duplicate delivery already handled
        with self._telemetry_lock:
            if transfer_id in self._seen_event_ids:
                return True

        try:
            decrypted = decrypt_json_payload(
                self._identity.private_pem,
                peer.public_key,
                ciphertext_b64,
                nonce_b64,
            )
        except Exception:  # noqa: BLE001
            return False

        kind = str(decrypted.get("kind") or "links")
        created_at_ms = int(decrypted.get("createdAt") or raw.get("createdAt") or 0)
        now_ms = int(time.time() * 1000)

        if kind == "download_event":
            if not self._mark_event_seen(transfer_id):
                return True
            if self._identity.remote_notifications_enabled:
                notif = RemoteDownloadNotification(
                    transfer_id=transfer_id,
                    title=str(decrypted.get("title") or "Download"),
                    platform=str(decrypted.get("platform") or "unknown"),
                    status=str(decrypted.get("status") or "completed"),
                    detail=str(decrypted.get("detail") or ""),
                    from_device_id=peer.device_id,
                    from_device_name=peer.display_name,
                )
                self._safe_emit(self.remote_download_notified, notif)
            return True

        if kind == "device_status":
            if not self._mark_event_seen(transfer_id):
                return True
            if created_at_ms > 0 and abs(now_ms - created_at_ms) > 90_000:
                return True  # Ignore stale progress telemetry
            dl_list: list[PeerDownloadStatus] = []
            for d in decrypted.get("downloads") or []:
                if isinstance(d, dict):
                    dl_list.append(
                        PeerDownloadStatus(
                            id=str(d.get("id") or ""),
                            title=str(d.get("title") or "Download"),
                            platform=str(d.get("platform") or "unknown"),
                            status=str(d.get("status") or "downloading"),
                            percent=float(d.get("percent") or 0.0),
                            speed_text=str(d.get("speedText") or ""),
                            eta_text=str(d.get("etaText") or ""),
                        )
                    )
            telem = PeerTelemetry(
                device_id=peer.device_id,
                active_count=int(decrypted.get("activeCount") or 0),
                queued_count=int(decrypted.get("queuedCount") or 0),
                downloads=dl_list,
                updated_at_ms=now_ms,
            )
            with self._telemetry_lock:
                self._peer_telemetry[peer.device_id] = telem
            self._safe_emit(self.state_changed)
            return True

        if kind == "clipboard_sync":
            if not self._mark_event_seen(transfer_id):
                return True
            url = str(decrypted.get("url") or "").strip()
            if not url:
                return True
            plat = str(decrypted.get("platform") or "").strip()
            if not plat:
                detected = detect_platform_for_url(url)
                plat = detected.value if detected else "unknown"
            entry = RemoteClipboardEntry(
                transfer_id=transfer_id,
                url=url,
                platform=plat,
                from_device_id=peer.device_id,
                from_device_name=peer.display_name,
                received_at_ms=created_at_ms or now_ms,
            )
            with self._telemetry_lock:
                self._last_remote_clipboard = entry
            self._safe_emit(self.remote_clipboard_received, entry)
            self._safe_emit(self.state_changed)
            return True

        urls = [str(u).strip() for u in (decrypted.get("urls") or []) if str(u).strip()]
        if not urls:
            return True

        platforms = [
            (detect_platform_for_url(u).value if detect_platform_for_url(u) else "unknown")
            for u in urls
        ]
        created_items = self._store.record_incoming(
            transfer_id=transfer_id,
            urls=urls,
            platforms=platforms,
            from_device_id=peer.device_id,
            from_device_name=peer.display_name,
            to_device_name=self._identity.device_name,
            transport=transport,
            created_at_ms=created_at_ms or None,
        )
        for item in created_items:
            self._safe_emit(self.incoming_link_received, item)
        return True

    def cancel_transfer_async(self, transfer_id: str) -> None:
        threading.Thread(target=self.cancel_transfer, args=(transfer_id,), daemon=True).start()

    def cancel_transfer(self, transfer_id: str) -> None:
        self._store.update_transfer_status(transfer_id, status="cancelled")
        self.state_changed.emit()
        if self._identity.auth_token:
            _http_json(
                f"{self._identity.relay_url.rstrip('/')}/api/transfers/{transfer_id}",
                method="DELETE",
                token=self._identity.auth_token,
                timeout=6.0,
            )

    def dismiss_inbox_item(self, item_id: str) -> None:
        self._store.dismiss_inbox_item(item_id)
        self.state_changed.emit()

    def remove_history_entry(self, transfer_id: str) -> None:
        self._store.remove_history_entry(transfer_id)
        self.state_changed.emit()

    def clear_history(self) -> None:
        self._store.clear_history()
        self.state_changed.emit()
