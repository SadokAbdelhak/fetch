"""Local SQLite persistence for FETCH Sync peers, inbox, outbox, and transfer history."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from src.config import get_sync_db_path


@dataclass
class SyncPeer:
    device_id: str
    device_name: str
    custom_name: str
    platform: str
    public_key: str
    link_id: str
    lan_host: str = ""
    lan_port: int = 0
    online: bool = False
    last_seen: int = 0
    notify_on_online: bool = False

    @property
    def display_name(self) -> str:
        return self.custom_name.strip() or self.device_name


@dataclass(frozen=True)
class SyncInboxItem:
    id: str
    transfer_id: str
    url: str
    platform_id: str
    from_device_id: str
    from_device_name: str
    received_at: str
    dismissed: bool = False


@dataclass(frozen=True)
class SyncHistoryEntry:
    transfer_id: str
    urls: list[str]
    from_device_name: str
    to_device_name: str
    direction: str  # "outgoing" | "incoming"
    transport: str  # "lan" | "relay" | "queued"
    status: str  # "pending" | "delivered" | "failed" | "cancelled"
    timestamp: str
    error_message: str = ""


@dataclass(frozen=True)
class SyncOutboxRecord:
    transfer_id: str
    to_device_id: str
    ciphertext_b64: str
    nonce_b64: str
    sender_pubkey_b64: str
    status: str
    created_at_ms: int


def _fmt_ts(ts_ms: int | None = None) -> str:
    sec = (ts_ms / 1000.0) if ts_ms else time.time()
    return datetime.fromtimestamp(sec).strftime("%Y-%m-%d %H:%M:%S")


class SyncStore:
    """Thread-safe SQLite store (data/sync.db) for FETCH Sync."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or get_sync_db_path()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sync_peers (
                    device_id TEXT PRIMARY KEY,
                    device_name TEXT NOT NULL,
                    custom_name TEXT NOT NULL DEFAULT '',
                    platform TEXT NOT NULL,
                    public_key TEXT NOT NULL,
                    link_id TEXT NOT NULL,
                    lan_host TEXT NOT NULL DEFAULT '',
                    lan_port INTEGER NOT NULL DEFAULT 0,
                    online INTEGER NOT NULL DEFAULT 0,
                    last_seen INTEGER NOT NULL DEFAULT 0,
                    notify_on_online INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS sync_inbox (
                    id TEXT PRIMARY KEY,
                    transfer_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    platform_id TEXT NOT NULL,
                    from_device_id TEXT NOT NULL,
                    from_device_name TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    dismissed INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(transfer_id, url)
                );

                CREATE TABLE IF NOT EXISTS sync_history (
                    transfer_id TEXT PRIMARY KEY,
                    urls_json TEXT NOT NULL,
                    from_device_name TEXT NOT NULL,
                    to_device_name TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    transport TEXT NOT NULL,
                    status TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    created_at_ms INTEGER NOT NULL,
                    error_message TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS sync_outbox (
                    transfer_id TEXT PRIMARY KEY,
                    to_device_id TEXT NOT NULL,
                    ciphertext_b64 TEXT NOT NULL,
                    nonce_b64 TEXT NOT NULL,
                    sender_pubkey_b64 TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at_ms INTEGER NOT NULL
                );
                """
            )
            cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(sync_peers)").fetchall()}
            if "notify_on_online" not in cols:
                conn.execute("ALTER TABLE sync_peers ADD COLUMN notify_on_online INTEGER NOT NULL DEFAULT 0")
            conn.commit()

    # ------------------------------------------------------------------
    # Peers
    # ------------------------------------------------------------------
    def upsert_peers_from_relay(self, remote_peers: list[dict]) -> list[SyncPeer]:
        """Sync peer list from relay and return peers that transitioned offline -> online with wake-up enabled."""
        remote_ids = {str(p.get("deviceId") or "") for p in remote_peers if p.get("deviceId")}
        woke_up: list[SyncPeer] = []
        with self._lock, self._conn() as conn:
            prev_map = {
                str(r["device_id"]): (bool(r["online"]), bool(r["notify_on_online"]))
                for r in conn.execute("SELECT device_id, online, notify_on_online FROM sync_peers").fetchall()
            }
            for p in remote_peers:
                did = str(p.get("deviceId") or "").strip()
                if not did:
                    continue
                is_online = bool(p.get("online"))
                conn.execute(
                    """
                    INSERT INTO sync_peers (device_id, device_name, custom_name, platform, public_key, link_id, lan_host, lan_port, online, last_seen)
                    VALUES (?, ?, '', ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(device_id) DO UPDATE SET
                        device_name = excluded.device_name,
                        platform = excluded.platform,
                        public_key = excluded.public_key,
                        link_id = excluded.link_id,
                        lan_host = CASE WHEN excluded.lan_host != '' THEN excluded.lan_host ELSE sync_peers.lan_host END,
                        lan_port = CASE WHEN excluded.lan_port > 0 THEN excluded.lan_port ELSE sync_peers.lan_port END,
                        online = excluded.online,
                        last_seen = excluded.last_seen
                    """,
                    (
                        did,
                        str(p.get("deviceName") or "FETCH Device"),
                        str(p.get("platform") or "unknown"),
                        str(p.get("publicKey") or ""),
                        str(p.get("linkId") or ""),
                        str(p.get("lanHost") or ""),
                        int(p.get("lanPort") or 0),
                        1 if is_online else 0,
                        int(p.get("lastSeen") or 0),
                    ),
                )
                prev = prev_map.get(did)
                if prev is not None and not prev[0] and is_online and prev[1]:
                    row = conn.execute("SELECT * FROM sync_peers WHERE device_id = ?", (did,)).fetchone()
                    if row is not None:
                        woke_up.append(self._row_to_peer(row))
            # Remove peers revoked elsewhere
            existing_rows = conn.execute("SELECT device_id, link_id FROM sync_peers").fetchall()
            for r in existing_rows:
                if r["device_id"] not in remote_ids and not str(r["link_id"]).startswith("lan-"):
                    conn.execute("DELETE FROM sync_peers WHERE device_id = ?", (r["device_id"],))
            conn.commit()
        return woke_up

    def upsert_peer(self, peer: SyncPeer) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT INTO sync_peers (device_id, device_name, custom_name, platform, public_key, link_id, lan_host, lan_port, online, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    device_name = excluded.device_name,
                    platform = excluded.platform,
                    public_key = excluded.public_key,
                    link_id = excluded.link_id,
                    lan_host = CASE WHEN excluded.lan_host != '' THEN excluded.lan_host ELSE sync_peers.lan_host END,
                    lan_port = CASE WHEN excluded.lan_port > 0 THEN excluded.lan_port ELSE sync_peers.lan_port END,
                    online = excluded.online,
                    last_seen = excluded.last_seen
                """,
                (
                    peer.device_id,
                    peer.device_name,
                    peer.custom_name,
                    peer.platform,
                    peer.public_key,
                    peer.link_id,
                    peer.lan_host,
                    peer.lan_port,
                    1 if peer.online else 0,
                    peer.last_seen,
                ),
            )
            conn.commit()

    def set_peer_presence(
        self,
        device_id: str,
        online: bool,
        lan_host: str = "",
        lan_port: int = 0,
        last_seen: int = 0,
    ) -> SyncPeer | None:
        """Update peer presence; returns the SyncPeer if it transitioned offline -> online with wake-up enabled."""
        woke_peer: SyncPeer | None = None
        with self._lock, self._conn() as conn:
            prev = conn.execute(
                "SELECT online, notify_on_online FROM sync_peers WHERE device_id = ?",
                (device_id,),
            ).fetchone()
            conn.execute(
                """
                UPDATE sync_peers
                SET online = ?,
                    lan_host = CASE WHEN ? != '' THEN ? ELSE lan_host END,
                    lan_port = CASE WHEN ? > 0 THEN ? ELSE lan_port END,
                    last_seen = CASE WHEN ? > 0 THEN ? ELSE last_seen END
                WHERE device_id = ?
                """,
                (1 if online else 0, lan_host, lan_host, lan_port, lan_port, last_seen, last_seen, device_id),
            )
            if prev is not None and not bool(prev["online"]) and online and bool(prev["notify_on_online"]):
                row = conn.execute("SELECT * FROM sync_peers WHERE device_id = ?", (device_id,)).fetchone()
                if row is not None:
                    woke_peer = self._row_to_peer(row)
            conn.commit()
        return woke_peer

    def set_peer_notify_on_online(self, device_id: str, enabled: bool) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                "UPDATE sync_peers SET notify_on_online = ? WHERE device_id = ?",
                (1 if enabled else 0, device_id),
            )
            conn.commit()

    def rename_peer(self, device_id: str, new_name: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                "UPDATE sync_peers SET custom_name = ? WHERE device_id = ?",
                (new_name.strip(), device_id),
            )
            conn.commit()

    def remove_peer(self, device_id: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM sync_peers WHERE device_id = ?", (device_id,))
            conn.execute("UPDATE sync_outbox SET status = 'cancelled' WHERE to_device_id = ? AND status = 'pending'", (device_id,))
            conn.commit()

    def get_peer(self, device_id: str) -> SyncPeer | None:
        with self._lock, self._conn() as conn:
            r = conn.execute("SELECT * FROM sync_peers WHERE device_id = ?", (device_id,)).fetchone()
            return self._row_to_peer(r) if r else None

    def list_peers(self) -> list[SyncPeer]:
        with self._lock, self._conn() as conn:
            rows = conn.execute("SELECT * FROM sync_peers ORDER BY device_name ASC").fetchall()
            return [self._row_to_peer(r) for r in rows]

    @staticmethod
    def _row_to_peer(r: sqlite3.Row) -> SyncPeer:
        return SyncPeer(
            device_id=str(r["device_id"]),
            device_name=str(r["device_name"]),
            custom_name=str(r["custom_name"] or ""),
            platform=str(r["platform"]),
            public_key=str(r["public_key"]),
            link_id=str(r["link_id"]),
            lan_host=str(r["lan_host"] or ""),
            lan_port=int(r["lan_port"] or 0),
            online=bool(r["online"]),
            last_seen=int(r["last_seen"] or 0),
            notify_on_online=bool(r["notify_on_online"]) if "notify_on_online" in r.keys() else False,
        )

    # ------------------------------------------------------------------
    # Deduplication + Inbox + Outbox + History
    # ------------------------------------------------------------------
    def has_transfer_in_history(self, transfer_id: str) -> bool:
        with self._lock, self._conn() as conn:
            row = conn.execute("SELECT 1 FROM sync_history WHERE transfer_id = ?", (transfer_id,)).fetchone()
            return row is not None

    def record_incoming(
        self,
        *,
        transfer_id: str,
        urls: list[str],
        platforms: list[str],
        from_device_id: str,
        from_device_name: str,
        to_device_name: str,
        transport: str,
        created_at_ms: int | None = None,
    ) -> list[SyncInboxItem]:
        """Store incoming links idempotently (returns empty list if transfer_id already processed)."""
        ts_str = _fmt_ts(created_at_ms)
        now_ms = created_at_ms or int(time.time() * 1000)
        created_items: list[SyncInboxItem] = []

        with self._lock, self._conn() as conn:
            exists = conn.execute(
                "SELECT 1 FROM sync_history WHERE transfer_id = ?",
                (transfer_id,),
            ).fetchone()
            if exists:
                return []

            conn.execute(
                """
                INSERT INTO sync_history (transfer_id, urls_json, from_device_name, to_device_name, direction, transport, status, timestamp, created_at_ms, error_message)
                VALUES (?, ?, ?, ?, 'incoming', ?, 'delivered', ?, ?, '')
                """,
                (transfer_id, json.dumps(urls), from_device_name, to_device_name, transport, ts_str, now_ms),
            )
            for idx, (url, plat_id) in enumerate(zip(urls, platforms)):
                item_id = f"{transfer_id}_{idx}"
                conn.execute(
                    """
                    INSERT OR IGNORE INTO sync_inbox (id, transfer_id, url, platform_id, from_device_id, from_device_name, received_at, dismissed)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (item_id, transfer_id, url, plat_id, from_device_id, from_device_name, ts_str),
                )
                created_items.append(
                    SyncInboxItem(
                        id=item_id,
                        transfer_id=transfer_id,
                        url=url,
                        platform_id=plat_id,
                        from_device_id=from_device_id,
                        from_device_name=from_device_name,
                        received_at=ts_str,
                    )
                )
            conn.commit()
        return created_items

    def list_inbox(self) -> list[SyncInboxItem]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM sync_inbox WHERE dismissed = 0 ORDER BY rowid DESC LIMIT 200"
            ).fetchall()
            return [
                SyncInboxItem(
                    id=str(r["id"]),
                    transfer_id=str(r["transfer_id"]),
                    url=str(r["url"]),
                    platform_id=str(r["platform_id"]),
                    from_device_id=str(r["from_device_id"]),
                    from_device_name=str(r["from_device_name"]),
                    received_at=str(r["received_at"]),
                    dismissed=bool(r["dismissed"]),
                )
                for r in rows
            ]

    def dismiss_inbox_item(self, item_id: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("UPDATE sync_inbox SET dismissed = 1 WHERE id = ?", (item_id,))
            conn.commit()

    def clear_inbox(self) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("UPDATE sync_inbox SET dismissed = 1")
            conn.commit()

    def record_outgoing(
        self,
        *,
        transfer_id: str,
        urls: list[str],
        from_device_name: str,
        to_device_id: str,
        to_device_name: str,
        ciphertext_b64: str,
        nonce_b64: str,
        sender_pubkey_b64: str,
        transport: str = "queued",
        status: str = "pending",
    ) -> None:
        now_ms = int(time.time() * 1000)
        ts_str = _fmt_ts(now_ms)
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO sync_history (transfer_id, urls_json, from_device_name, to_device_name, direction, transport, status, timestamp, created_at_ms, error_message)
                VALUES (?, ?, ?, ?, 'outgoing', ?, ?, ?, ?, '')
                """,
                (transfer_id, json.dumps(urls), from_device_name, to_device_name, transport, status, ts_str, now_ms),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO sync_outbox (transfer_id, to_device_id, ciphertext_b64, nonce_b64, sender_pubkey_b64, status, created_at_ms)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (transfer_id, to_device_id, ciphertext_b64, nonce_b64, sender_pubkey_b64, status, now_ms),
            )
            conn.commit()

    def update_transfer_status(
        self,
        transfer_id: str,
        *,
        status: str,
        transport: str | None = None,
        error_message: str = "",
    ) -> None:
        with self._lock, self._conn() as conn:
            if transport is not None:
                conn.execute(
                    "UPDATE sync_history SET status = ?, transport = ?, error_message = ? WHERE transfer_id = ?",
                    (status, transport, error_message, transfer_id),
                )
            else:
                conn.execute(
                    "UPDATE sync_history SET status = ?, error_message = ? WHERE transfer_id = ?",
                    (status, error_message, transfer_id),
                )
            if status in ("delivered", "cancelled"):
                conn.execute("DELETE FROM sync_outbox WHERE transfer_id = ?", (transfer_id,))
            else:
                conn.execute("UPDATE sync_outbox SET status = ? WHERE transfer_id = ?", (status, transfer_id))
            conn.commit()

    def mark_outbox_uploaded_to_relay(self, transfer_id: str) -> None:
        """Keep history status pending (awaiting recipient ack), remove local retry need."""
        with self._lock, self._conn() as conn:
            conn.execute(
                "UPDATE sync_history SET transport = 'relay', status = 'pending' WHERE transfer_id = ? AND status != 'delivered'",
                (transfer_id,),
            )
            conn.execute(
                "UPDATE sync_outbox SET status = 'relay_pending' WHERE transfer_id = ?",
                (transfer_id,),
            )
            conn.commit()

    def list_local_retry_outbox(self) -> list[SyncOutboxRecord]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM sync_outbox WHERE status IN ('pending', 'failed') ORDER BY created_at_ms ASC"
            ).fetchall()
            return [
                SyncOutboxRecord(
                    transfer_id=str(r["transfer_id"]),
                    to_device_id=str(r["to_device_id"]),
                    ciphertext_b64=str(r["ciphertext_b64"]),
                    nonce_b64=str(r["nonce_b64"]),
                    sender_pubkey_b64=str(r["sender_pubkey_b64"]),
                    status=str(r["status"]),
                    created_at_ms=int(r["created_at_ms"]),
                )
                for r in rows
            ]

    def list_history(self, limit: int = 300) -> list[SyncHistoryEntry]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM sync_history ORDER BY created_at_ms DESC LIMIT ?",
                (limit,),
            ).fetchall()
            out: list[SyncHistoryEntry] = []
            for r in rows:
                try:
                    urls = list(json.loads(str(r["urls_json"])))
                except ValueError:
                    urls = []
                out.append(
                    SyncHistoryEntry(
                        transfer_id=str(r["transfer_id"]),
                        urls=urls,
                        from_device_name=str(r["from_device_name"]),
                        to_device_name=str(r["to_device_name"]),
                        direction=str(r["direction"]),
                        transport=str(r["transport"]),
                        status=str(r["status"]),
                        timestamp=str(r["timestamp"]),
                        error_message=str(r["error_message"] or ""),
                    )
                )
            return out

    def remove_history_entry(self, transfer_id: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM sync_history WHERE transfer_id = ?", (transfer_id,))
            conn.commit()

    def clear_history(self) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM sync_history")
            conn.commit()
