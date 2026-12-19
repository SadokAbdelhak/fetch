import crypto from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { WebSocketServer } from "ws";

const PORT = Number.parseInt(process.env.PORT || "8787", 10);
const HOST = process.env.HOST || "0.0.0.0";
const DB_PATH = path.resolve(process.env.FETCH_SYNC_DB_PATH || "./data/sync_relay.db");
const PAIRING_TTL_MS = Number.parseInt(process.env.PAIRING_TTL_SECONDS || "300", 10) * 1000;
const TRANSFER_RETENTION_MS = Number.parseInt(process.env.TRANSFER_RETENTION_SECONDS || "604800", 10) * 1000;

fs.mkdirSync(path.dirname(DB_PATH), { recursive: true });
const db = new DatabaseSync(DB_PATH);
db.exec("PRAGMA journal_mode = WAL;");
db.exec("PRAGMA foreign_keys = ON;");

db.exec(`
CREATE TABLE IF NOT EXISTS devices (
    device_id TEXT PRIMARY KEY,
    device_name TEXT NOT NULL,
    platform TEXT NOT NULL,
    public_key TEXT NOT NULL,
    auth_token_hash TEXT NOT NULL,
    lan_host TEXT DEFAULT '',
    lan_port INTEGER DEFAULT 0,
    last_seen INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS pairing_sessions (
    session_id TEXT PRIMARY KEY,
    pair_code TEXT NOT NULL UNIQUE,
    initiator_device_id TEXT NOT NULL,
    joiner_device_id TEXT,
    status TEXT NOT NULL, -- waiting | awaiting_authorization | authorized | rejected | expired
    link_id TEXT,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS device_links (
    link_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    peer_device_id TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    revoked_at INTEGER,
    PRIMARY KEY (device_id, peer_device_id)
);

CREATE TABLE IF NOT EXISTS relay_transfers (
    transfer_id TEXT PRIMARY KEY,
    from_device_id TEXT NOT NULL,
    to_device_id TEXT NOT NULL,
    ciphertext_b64 TEXT NOT NULL,
    nonce_b64 TEXT NOT NULL,
    sender_pubkey_b64 TEXT NOT NULL,
    status TEXT NOT NULL, -- pending | delivered | cancelled
    created_at INTEGER NOT NULL,
    delivered_at INTEGER
);

CREATE TABLE IF NOT EXISTS delivery_receipts (
    transfer_id TEXT PRIMARY KEY,
    from_device_id TEXT NOT NULL,
    to_device_id TEXT NOT NULL,
    status TEXT NOT NULL, -- delivered | cancelled
    updated_at INTEGER NOT NULL
);
`);

function sha256Hex(value) {
  return crypto.createHash("sha256").update(value, "utf8").digest("hex");
}

function makeCode(length = 6) {
  const alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  let out = "";
  for (let i = 0; i < length; i++) {
    out += alphabet[crypto.randomInt(0, alphabet.length)];
  }
  return out;
}

function sendJson(res, statusCode, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(statusCode, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": Buffer.byteLength(body),
    "Cache-Control": "no-store",
  });
  res.end(body);
}

async function readJsonBody(req, maxBytes = 256 * 1024) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let total = 0;
    req.on("data", (chunk) => {
      total += chunk.length;
      if (total > maxBytes) {
        reject(new Error("Payload too large"));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on("end", () => {
      const raw = Buffer.concat(chunks).toString("utf8").trim();
      if (!raw) return resolve({});
      try {
        resolve(JSON.parse(raw));
      } catch {
        reject(new Error("Invalid JSON"));
      }
    });
    req.on("error", reject);
  });
}

function authDevice(req) {
  const header = req.headers.authorization || "";
  const token = header.startsWith("Bearer ") ? header.slice(7).trim() : "";
  if (!token) return null;
  const hash = sha256Hex(token);
  const row = db
    .prepare("SELECT * FROM devices WHERE auth_token_hash = ? LIMIT 1")
    .get(hash);
  if (row) {
    db.prepare("UPDATE devices SET last_seen = ? WHERE device_id = ?").run(
      Date.now(),
      row.device_id
    );
  }
  return row || null;
}

// Connected WebSocket map: deviceId -> Set<WebSocket>
const wsClients = new Map();

function pushToDevice(deviceId, eventType, payload) {
  const set = wsClients.get(deviceId);
  if (!set || set.size === 0) return false;
  const msg = JSON.stringify({ type: eventType, payload });
  let pushed = false;
  for (const sock of set) {
    if (sock.readyState === 1) {
      sock.send(msg);
      pushed = true;
    }
  }
  return pushed;
}

function broadcastPresence(deviceId, online) {
  const peers = db
    .prepare(
      "SELECT peer_device_id FROM device_links WHERE device_id = ? AND revoked_at IS NULL"
    )
    .all(deviceId);
  const dev = db
    .prepare("SELECT device_id, lan_host, lan_port, last_seen FROM devices WHERE device_id = ?")
    .get(deviceId);
  for (const row of peers) {
    pushToDevice(row.peer_device_id, "presence.update", {
      deviceId,
      online,
      lanHost: dev?.lan_host || "",
      lanPort: dev?.lan_port || 0,
      lastSeen: dev?.last_seen || Date.now(),
    });
  }
}

function cleanupExpired() {
  const now = Date.now();
  db.prepare(
    "UPDATE pairing_sessions SET status = 'expired' WHERE status IN ('waiting', 'awaiting_authorization') AND expires_at < ?"
  ).run(now);
  const cutoff = now - TRANSFER_RETENTION_MS;
  db.prepare(
    "DELETE FROM relay_transfers WHERE status != 'pending' AND created_at < ?"
  ).run(cutoff);
  db.prepare("DELETE FROM delivery_receipts WHERE updated_at < ?").run(cutoff);
}

const server = http.createServer(async (req, res) => {
  try {
    const parsed = new URL(req.url || "/", `http://${req.headers.host || "localhost"}`);
    const pathname = parsed.pathname;
    const method = (req.method || "GET").toUpperCase();

    if (method === "GET" && pathname === "/health") {
      return sendJson(res, 200, {
        ok: true,
        service: "fetch-sync-relay",
        now: Date.now(),
      });
    }

    // 1. Device Registration & Credential Issuance
    if (method === "POST" && pathname === "/api/devices/register") {
      const body = await readJsonBody(req);
      const deviceId = String(body.deviceId || "").trim() || crypto.randomUUID();
      const deviceName = String(body.deviceName || "FETCH Device").trim().slice(0, 64);
      const platform = String(body.platform || "unknown").trim().slice(0, 24);
      const publicKey = String(body.publicKey || "").trim();
      const lanHost = String(body.lanHost || "").trim().slice(0, 64);
      const lanPort = Number.parseInt(String(body.lanPort || "0"), 10) || 0;

      if (!publicKey) {
        return sendJson(res, 400, { error: "Missing device publicKey." });
      }

      const existing = db
        .prepare("SELECT * FROM devices WHERE device_id = ?")
        .get(deviceId);
      const rawToken = crypto.randomBytes(32).toString("hex");
      const tokenHash = sha256Hex(rawToken);
      const now = Date.now();

      if (existing) {
        // Require valid current token if re-registering existing deviceId, or accept initial matching pubkey only if bearer matches
        const bearer = authDevice(req);
        if (bearer && bearer.device_id === deviceId) {
          db.prepare(
            `UPDATE devices SET device_name = ?, platform = ?, public_key = ?, lan_host = ?, lan_port = ?, last_seen = ?
             WHERE device_id = ?`
          ).run(deviceName, platform, publicKey, lanHost, lanPort, now, deviceId);
          return sendJson(res, 200, {
            deviceId,
            deviceName,
            authToken: req.headers.authorization.slice(7).trim(),
          });
        }
        if (existing.public_key !== publicKey) {
          return sendJson(res, 409, { error: "Device ID already registered to another key." });
        }
      }

      db.prepare(
        `INSERT INTO devices (device_id, device_name, platform, public_key, auth_token_hash, lan_host, lan_port, last_seen, created_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
         ON CONFLICT(device_id) DO UPDATE SET
           device_name = excluded.device_name,
           platform = excluded.platform,
           public_key = excluded.public_key,
           auth_token_hash = excluded.auth_token_hash,
           lan_host = excluded.lan_host,
           lan_port = excluded.lan_port,
           last_seen = excluded.last_seen`
      ).run(deviceId, deviceName, platform, publicKey, tokenHash, lanHost, lanPort, now, now);

      return sendJson(res, 201, {
        deviceId,
        deviceName,
        platform,
        authToken: rawToken,
      });
    }

    // All endpoints below require Bearer device auth
    const caller = authDevice(req);
    if (!caller) {
      return sendJson(res, 401, { error: "Unauthorized device token." });
    }

    cleanupExpired();

    if (method === "PATCH" && pathname === "/api/devices/me") {
      const body = await readJsonBody(req);
      const nextName = body.deviceName !== undefined
        ? String(body.deviceName).trim().slice(0, 64)
        : caller.device_name;
      const lanHost = body.lanHost !== undefined
        ? String(body.lanHost).trim().slice(0, 64)
        : caller.lan_host;
      const lanPort = body.lanPort !== undefined
        ? (Number.parseInt(String(body.lanPort), 10) || 0)
        : caller.lan_port;
      db.prepare(
        "UPDATE devices SET device_name = ?, lan_host = ?, lan_port = ?, last_seen = ? WHERE device_id = ?"
      ).run(nextName || caller.device_name, lanHost, lanPort, Date.now(), caller.device_id);
      broadcastPresence(caller.device_id, true);
      return sendJson(res, 200, { ok: true, deviceName: nextName || caller.device_name });
    }

    // 2. Device Pairing
    if (method === "POST" && pathname === "/api/pairing/create") {
      const body = await readJsonBody(req);
      if (body.lanHost !== undefined || body.lanPort !== undefined) {
        db.prepare("UPDATE devices SET lan_host = ?, lan_port = ? WHERE device_id = ?").run(
          String(body.lanHost || "").trim().slice(0, 64),
          Number.parseInt(String(body.lanPort || "0"), 10) || 0,
          caller.device_id
        );
      }

      const sessionId = crypto.randomUUID();
      let pairCode = makeCode(6);
      while (
        db.prepare("SELECT 1 FROM pairing_sessions WHERE pair_code = ? AND status IN ('waiting', 'awaiting_authorization')").get(pairCode)
      ) {
        pairCode = makeCode(6);
      }
      const now = Date.now();
      const expiresAt = now + PAIRING_TTL_MS;
      db.prepare(
        `INSERT INTO pairing_sessions (session_id, pair_code, initiator_device_id, status, created_at, expires_at)
         VALUES (?, ?, ?, 'waiting', ?, ?)`
      ).run(sessionId, pairCode, caller.device_id, now, expiresAt);

      return sendJson(res, 201, {
        sessionId,
        pairCode,
        expiresAt,
        initiator: {
          deviceId: caller.device_id,
          deviceName: caller.device_name,
          platform: caller.platform,
          publicKey: caller.public_key,
          lanHost: caller.lan_host,
          lanPort: caller.lan_port,
        },
      });
    }

    if (method === "POST" && pathname === "/api/pairing/join") {
      const body = await readJsonBody(req);
      const code = String(body.pairCode || "").trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
      const sid = String(body.sessionId || "").trim();

      if (body.lanHost !== undefined || body.lanPort !== undefined) {
        db.prepare("UPDATE devices SET lan_host = ?, lan_port = ? WHERE device_id = ?").run(
          String(body.lanHost || "").trim().slice(0, 64),
          Number.parseInt(String(body.lanPort || "0"), 10) || 0,
          caller.device_id
        );
      }

      const session = sid
        ? db.prepare("SELECT * FROM pairing_sessions WHERE session_id = ?").get(sid)
        : db.prepare("SELECT * FROM pairing_sessions WHERE pair_code = ? ORDER BY created_at DESC LIMIT 1").get(code);

      if (!session) {
        return sendJson(res, 404, { error: "Pairing session or code not found." });
      }
      if (session.expires_at < Date.now() || session.status === "expired") {
        return sendJson(res, 410, { error: "Pairing code has expired. Generate a new code." });
      }
      if (session.status !== "waiting") {
        return sendJson(res, 409, { error: `Pairing session is already ${session.status}.` });
      }
      if (session.initiator_device_id === caller.device_id) {
        return sendJson(res, 400, { error: "Cannot pair a device with itself." });
      }

      db.prepare(
        "UPDATE pairing_sessions SET joiner_device_id = ?, status = 'awaiting_authorization' WHERE session_id = ?"
      ).run(caller.device_id, session.session_id);

      const initiator = db
        .prepare("SELECT device_id, device_name, platform, public_key, lan_host, lan_port FROM devices WHERE device_id = ?")
        .get(session.initiator_device_id);

      pushToDevice(session.initiator_device_id, "pairing.join_request", {
        sessionId: session.session_id,
        pairCode: session.pair_code,
        joiner: {
          deviceId: caller.device_id,
          deviceName: caller.device_name,
          platform: caller.platform,
          publicKey: caller.public_key,
          lanHost: caller.lan_host,
          lanPort: caller.lan_port,
        },
      });

      return sendJson(res, 200, {
        sessionId: session.session_id,
        status: "awaiting_authorization",
        initiator: {
          deviceId: initiator.device_id,
          deviceName: initiator.device_name,
          platform: initiator.platform,
          publicKey: initiator.public_key,
          lanHost: initiator.lan_host,
          lanPort: initiator.lan_port,
        },
      });
    }

    if (method === "POST" && pathname === "/api/pairing/authorize") {
      const body = await readJsonBody(req);
      const sessionId = String(body.sessionId || "").trim();
      const approve = Boolean(body.approve);

      const session = db
        .prepare("SELECT * FROM pairing_sessions WHERE session_id = ?")
        .get(sessionId);
      if (!session) {
        return sendJson(res, 404, { error: "Pairing session not found." });
      }
      if (session.initiator_device_id !== caller.device_id) {
        return sendJson(res, 403, { error: "Only the session initiator can authorize pairing." });
      }
      if (session.status !== "awaiting_authorization" || !session.joiner_device_id) {
        return sendJson(res, 409, { error: "No pending authorization request for this session." });
      }

      if (!approve) {
        db.prepare("UPDATE pairing_sessions SET status = 'rejected' WHERE session_id = ?").run(sessionId);
        pushToDevice(session.joiner_device_id, "pairing.rejected", { sessionId });
        return sendJson(res, 200, { sessionId, status: "rejected" });
      }

      const linkId = crypto.randomUUID();
      const now = Date.now();
      db.prepare(
        "UPDATE pairing_sessions SET status = 'authorized', link_id = ? WHERE session_id = ?"
      ).run(linkId, sessionId);

      const upsertLink = db.prepare(
        `INSERT INTO device_links (link_id, device_id, peer_device_id, created_at, revoked_at)
         VALUES (?, ?, ?, ?, NULL)
         ON CONFLICT(device_id, peer_device_id) DO UPDATE SET
           link_id = excluded.link_id,
           created_at = excluded.created_at,
           revoked_at = NULL`
      );
      upsertLink.run(linkId, caller.device_id, session.joiner_device_id, now);
      upsertLink.run(linkId, session.joiner_device_id, caller.device_id, now);

      const joiner = db
        .prepare("SELECT device_id, device_name, platform, public_key, lan_host, lan_port, last_seen FROM devices WHERE device_id = ?")
        .get(session.joiner_device_id);

      pushToDevice(session.joiner_device_id, "pairing.authorized", {
        sessionId,
        linkId,
        peer: {
          deviceId: caller.device_id,
          deviceName: caller.device_name,
          platform: caller.platform,
          publicKey: caller.public_key,
          lanHost: caller.lan_host,
          lanPort: caller.lan_port,
          online: true,
        },
      });

      return sendJson(res, 200, {
        sessionId,
        status: "authorized",
        linkId,
        peer: {
          deviceId: joiner.device_id,
          deviceName: joiner.device_name,
          platform: joiner.platform,
          publicKey: joiner.public_key,
          lanHost: joiner.lan_host,
          lanPort: joiner.lan_port,
          online: (wsClients.get(joiner.device_id)?.size || 0) > 0,
        },
      });
    }

    if (method === "GET" && pathname === "/api/pairing/status") {
      const sessionId = parsed.searchParams.get("sessionId") || "";
      const session = db
        .prepare("SELECT * FROM pairing_sessions WHERE session_id = ?")
        .get(sessionId);
      if (!session) {
        return sendJson(res, 404, { error: "Pairing session not found." });
      }
      if (
        session.initiator_device_id !== caller.device_id &&
        session.joiner_device_id !== caller.device_id
      ) {
        return sendJson(res, 403, { error: "Forbidden." });
      }
      let peer = null;
      const peerId =
        session.initiator_device_id === caller.device_id
          ? session.joiner_device_id
          : session.initiator_device_id;
      if (peerId) {
        const p = db
          .prepare("SELECT device_id, device_name, platform, public_key, lan_host, lan_port, last_seen FROM devices WHERE device_id = ?")
          .get(peerId);
        if (p) {
          peer = {
            deviceId: p.device_id,
            deviceName: p.device_name,
            platform: p.platform,
            publicKey: p.public_key,
            lanHost: p.lan_host,
            lanPort: p.lan_port,
            online: (wsClients.get(p.device_id)?.size || 0) > 0,
          };
        }
      }
      return sendJson(res, 200, {
        sessionId: session.session_id,
        status: session.status,
        linkId: session.link_id,
        peer,
      });
    }

    // 3. Linked Devices Management
    if (method === "GET" && pathname === "/api/devices/links") {
      const rows = db
        .prepare(
          `SELECT l.link_id, d.device_id, d.device_name, d.platform, d.public_key, d.lan_host, d.lan_port, d.last_seen
           FROM device_links l
           JOIN devices d ON d.device_id = l.peer_device_id
           WHERE l.device_id = ? AND l.revoked_at IS NULL
           ORDER BY d.device_name ASC`
        )
        .all(caller.device_id);
      return sendJson(res, 200, {
        devices: rows.map((r) => ({
          linkId: r.link_id,
          deviceId: r.device_id,
          deviceName: r.device_name,
          platform: r.platform,
          publicKey: r.public_key,
          lanHost: r.lan_host,
          lanPort: r.lan_port,
          lastSeen: r.last_seen,
          online: (wsClients.get(r.device_id)?.size || 0) > 0,
        })),
      });
    }

    if (method === "DELETE" && pathname.startsWith("/api/devices/links/")) {
      const peerId = decodeURIComponent(pathname.slice("/api/devices/links/".length)).trim();
      const now = Date.now();
      db.prepare(
        "UPDATE device_links SET revoked_at = ? WHERE (device_id = ? AND peer_device_id = ?) OR (device_id = ? AND peer_device_id = ?)"
      ).run(now, caller.device_id, peerId, peerId, caller.device_id);
      db.prepare(
        "UPDATE relay_transfers SET status = 'cancelled' WHERE status = 'pending' AND ((from_device_id = ? AND to_device_id = ?) OR (from_device_id = ? AND to_device_id = ?))"
      ).run(caller.device_id, peerId, peerId, caller.device_id);
      pushToDevice(peerId, "link.revoked", { peerDeviceId: caller.device_id });
      return sendJson(res, 200, { ok: true, revokedPeerId: peerId });
    }

    // 4. Encrypted Transfers (Cloud Relay + Offline Queue + Deduplication)
    if (method === "POST" && pathname === "/api/transfers/send") {
      const body = await readJsonBody(req);
      const transferId = String(body.transferId || "").trim() || crypto.randomUUID();
      const toDeviceId = String(body.toDeviceId || "").trim();
      const ciphertextB64 = String(body.ciphertextB64 || "").trim();
      const nonceB64 = String(body.nonceB64 || "").trim();
      const senderPubKeyB64 = String(body.senderPubKeyB64 || caller.public_key).trim();

      if (!toDeviceId || !ciphertextB64 || !nonceB64) {
        return sendJson(res, 400, { error: "Missing transfer fields." });
      }

      const link = db
        .prepare(
          "SELECT 1 FROM device_links WHERE device_id = ? AND peer_device_id = ? AND revoked_at IS NULL"
        )
        .get(caller.device_id, toDeviceId);
      if (!link) {
        return sendJson(res, 403, { error: "Destination device is not paired/authorized." });
      }

      const existing = db
        .prepare("SELECT transfer_id, status FROM relay_transfers WHERE transfer_id = ?")
        .get(transferId);
      if (existing) {
        return sendJson(res, 200, {
          transferId: existing.transfer_id,
          status: existing.status,
          duplicate: true,
        });
      }

      const now = Date.now();
      db.prepare(
        `INSERT INTO relay_transfers (transfer_id, from_device_id, to_device_id, ciphertext_b64, nonce_b64, sender_pubkey_b64, status, created_at)
         VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)`
      ).run(transferId, caller.device_id, toDeviceId, ciphertextB64, nonceB64, senderPubKeyB64, now);

      const pushed = pushToDevice(toDeviceId, "transfer.incoming", {
        transferId,
        fromDeviceId: caller.device_id,
        fromDeviceName: caller.device_name,
        fromPlatform: caller.platform,
        toDeviceId,
        ciphertextB64,
        nonceB64,
        senderPubKeyB64,
        createdAt: now,
      });

      return sendJson(res, 202, {
        transferId,
        status: "pending",
        realtimePushed: pushed,
        recipientOnline: (wsClients.get(toDeviceId)?.size || 0) > 0,
      });
    }

    if (method === "GET" && pathname === "/api/transfers/pending") {
      const incoming = db
        .prepare(
          `SELECT t.transfer_id, t.from_device_id, d.device_name AS from_device_name, d.platform AS from_platform,
                  t.to_device_id, t.ciphertext_b64, t.nonce_b64, t.sender_pubkey_b64, t.created_at
           FROM relay_transfers t
           JOIN devices d ON d.device_id = t.from_device_id
           JOIN device_links l ON l.device_id = t.to_device_id AND l.peer_device_id = t.from_device_id AND l.revoked_at IS NULL
           WHERE t.to_device_id = ? AND t.status = 'pending'
           ORDER BY t.created_at ASC`
        )
        .all(caller.device_id);

      const receipts = db
        .prepare(
          "SELECT transfer_id, to_device_id, status, updated_at FROM delivery_receipts WHERE from_device_id = ?"
        )
        .all(caller.device_id);
      if (receipts.length > 0) {
        db.prepare("DELETE FROM delivery_receipts WHERE from_device_id = ?").run(caller.device_id);
      }

      return sendJson(res, 200, {
        incoming: incoming.map((r) => ({
          transferId: r.transfer_id,
          fromDeviceId: r.from_device_id,
          fromDeviceName: r.from_device_name,
          fromPlatform: r.from_platform,
          toDeviceId: r.to_device_id,
          ciphertextB64: r.ciphertext_b64,
          nonceB64: r.nonce_b64,
          senderPubKeyB64: r.sender_pubkey_b64,
          createdAt: r.created_at,
        })),
        receipts: receipts.map((r) => ({
          transferId: r.transfer_id,
          toDeviceId: r.to_device_id,
          status: r.status,
          deliveredAt: r.updated_at,
        })),
      });
    }

    if (method === "POST" && pathname === "/api/transfers/ack") {
      const body = await readJsonBody(req);
      const ids = Array.isArray(body.transferIds) ? body.transferIds.map(String) : [];
      const now = Date.now();
      const acked = [];

      for (const tid of ids) {
        const row = db
          .prepare("SELECT * FROM relay_transfers WHERE transfer_id = ? AND to_device_id = ?")
          .get(tid, caller.device_id);
        if (!row || row.status === "cancelled") continue;

        if (row.status === "pending") {
          db.prepare(
            "UPDATE relay_transfers SET status = 'delivered', delivered_at = ? WHERE transfer_id = ?"
          ).run(now, tid);
          const sentLive = pushToDevice(row.from_device_id, "transfer.delivered", {
            transferId: tid,
            toDeviceId: caller.device_id,
            deliveredAt: now,
          });
          if (!sentLive) {
            db.prepare(
              `INSERT OR REPLACE INTO delivery_receipts (transfer_id, from_device_id, to_device_id, status, updated_at)
               VALUES (?, ?, ?, 'delivered', ?)`
            ).run(tid, row.from_device_id, caller.device_id, now);
          }
        }
        acked.push(tid);
      }
      return sendJson(res, 200, { ok: true, acked });
    }

    if (method === "DELETE" && pathname.startsWith("/api/transfers/")) {
      const tid = decodeURIComponent(pathname.slice("/api/transfers/".length)).trim();
      const row = db
        .prepare("SELECT * FROM relay_transfers WHERE transfer_id = ? AND from_device_id = ?")
        .get(tid, caller.device_id);
      if (!row) {
        return sendJson(res, 404, { error: "Transfer not found." });
      }
      if (row.status !== "pending") {
        return sendJson(res, 409, { error: `Transfer is already ${row.status}.` });
      }
      db.prepare("UPDATE relay_transfers SET status = 'cancelled' WHERE transfer_id = ?").run(tid);
      pushToDevice(row.to_device_id, "transfer.cancelled", { transferId: tid });
      return sendJson(res, 200, { ok: true, status: "cancelled" });
    }

    return sendJson(res, 404, { error: "Not found" });
  } catch (err) {
    return sendJson(res, 500, { error: err?.message || "Internal server error" });
  }
});

const wss = new WebSocketServer({ server, path: "/ws" });
wss.on("connection", (ws, req) => {
  const url = new URL(req.url || "/ws", "http://localhost");
  const token = (url.searchParams.get("token") || "").trim();
  const device = token
    ? db.prepare("SELECT * FROM devices WHERE auth_token_hash = ?").get(sha256Hex(token))
    : null;

  if (!device) {
    ws.close(4001, "Unauthorized");
    return;
  }

  let set = wsClients.get(device.device_id);
  if (!set) {
    set = new Set();
    wsClients.set(device.device_id, set);
  }
  set.add(ws);
  db.prepare("UPDATE devices SET last_seen = ? WHERE device_id = ?").run(
    Date.now(),
    device.device_id
  );
  broadcastPresence(device.device_id, true);

  ws.on("message", (raw) => {
    try {
      const msg = JSON.parse(String(raw));
      if (msg?.type === "ping") {
        db.prepare("UPDATE devices SET last_seen = ? WHERE device_id = ?").run(
          Date.now(),
          device.device_id
        );
        ws.send(JSON.stringify({ type: "pong", payload: { now: Date.now() } }));
      }
    } catch {
      // ignore malformed keepalive
    }
  });

  ws.on("close", () => {
    const s = wsClients.get(device.device_id);
    if (s) {
      s.delete(ws);
      if (s.size === 0) {
        wsClients.delete(device.device_id);
        broadcastPresence(device.device_id, false);
      }
    }
  });
});

if (import.meta.url === `file://${process.argv[1]}` || process.argv[1]?.endsWith("server.mjs")) {
  server.listen(PORT, HOST, () => {
    console.log(`FETCH Sync Relay listening on http://${HOST}:${PORT} (db=${DB_PATH})`);
  });
}

export { server, db, cleanupExpired };
