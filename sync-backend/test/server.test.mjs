import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, before, test } from "node:test";
import { WebSocket } from "ws";

const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "fetch-sync-test-"));
process.env.FETCH_SYNC_DB_PATH = path.join(tmpDir, "test_relay.db");
process.env.PORT = "0";

const { server, db } = await import("../server.mjs");

let baseUrl = "";
let wsBaseUrl = "";

async function api(route, { method = "GET", token = null, body = null } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(`${baseUrl}${route}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json();
  return { status: res.status, data };
}

function makeEcPair() {
  return crypto.generateKeyPairSync("ec", { namedCurve: "P-256" });
}

function pubB64(keyPair) {
  return keyPair.publicKey.export({ type: "spki", format: "der" }).toString("base64");
}

function deriveAesKey(privKey, peerPubB64) {
  const peerPub = crypto.createPublicKey({
    key: Buffer.from(peerPubB64, "base64"),
    format: "der",
    type: "spki",
  });
  const shared = crypto.diffieHellman({ privateKey: privKey, publicKey: peerPub });
  return crypto.hkdfSync(
    "sha256",
    shared,
    Buffer.from("fetch-sync-e2ee-v1", "utf8"),
    Buffer.from("fetch-sync-transfer", "utf8"),
    32
  );
}

function encryptPayload(key, obj) {
  const nonce = crypto.randomBytes(12);
  const cipher = crypto.createCipheriv("aes-256-gcm", key, nonce);
  const ct = Buffer.concat([cipher.update(JSON.stringify(obj), "utf8"), cipher.final()]);
  const tag = cipher.getAuthTag();
  return {
    nonceB64: nonce.toString("base64"),
    ciphertextB64: Buffer.concat([ct, tag]).toString("base64"),
  };
}

function decryptPayload(key, nonceB64, ciphertextB64) {
  const raw = Buffer.from(ciphertextB64, "base64");
  const ct = raw.subarray(0, raw.length - 16);
  const tag = raw.subarray(raw.length - 16);
  const decipher = crypto.createDecipheriv("aes-256-gcm", key, Buffer.from(nonceB64, "base64"));
  decipher.setAuthTag(tag);
  const pt = Buffer.concat([decipher.update(ct), decipher.final()]).toString("utf8");
  return JSON.parse(pt);
}

before(async () => {
  await new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      baseUrl = `http://127.0.0.1:${addr.port}`;
      wsBaseUrl = `ws://127.0.0.1:${addr.port}/ws`;
      resolve();
    });
  });
});

after(async () => {
  await new Promise((resolve) => server.close(resolve));
  db.close();
  fs.rmSync(tmpDir, { recursive: true, force: true });
});

test("device pairing with explicit authorization, E2EE delivery, offline queue & revocation", async () => {
  const pcKeys = makeEcPair();
  const phoneKeys = makeEcPair();

  const regPc = await api("/api/devices/register", {
    method: "POST",
    body: {
      deviceId: "pc-1",
      deviceName: "Workstation PC",
      platform: "windows",
      publicKey: pubB64(pcKeys),
      lanHost: "192.168.1.20",
      lanPort: 48787,
    },
  });
  assert.equal(regPc.status, 201);
  const pcToken = regPc.data.authToken;

  const regPhone = await api("/api/devices/register", {
    method: "POST",
    body: {
      deviceId: "android-1",
      deviceName: "Pixel Phone",
      platform: "android",
      publicKey: pubB64(phoneKeys),
    },
  });
  assert.equal(regPhone.status, 201);
  const phoneToken = regPhone.data.authToken;

  // Reject unauthenticated access
  const unauth = await api("/api/devices/links");
  assert.equal(unauth.status, 401);

  // PC creates pairing session
  const created = await api("/api/pairing/create", { method: "POST", token: pcToken, body: {} });
  assert.equal(created.status, 201);
  const { sessionId, pairCode } = created.data;
  assert.equal(pairCode.length, 6);

  // Before authorization, transferring must fail
  const blocked = await api("/api/transfers/send", {
    method: "POST",
    token: pcToken,
    body: {
      transferId: "t-blocked",
      toDeviceId: "android-1",
      ciphertextB64: "abc",
      nonceB64: "def",
    },
  });
  assert.equal(blocked.status, 403);

  // Phone joins using pairing code
  const joined = await api("/api/pairing/join", {
    method: "POST",
    token: phoneToken,
    body: { pairCode },
  });
  assert.equal(joined.status, 200);
  assert.equal(joined.data.status, "awaiting_authorization");

  // PC explicitly authorizes pairing
  const authRes = await api("/api/pairing/authorize", {
    method: "POST",
    token: pcToken,
    body: { sessionId, approve: true },
  });
  assert.equal(authRes.status, 200);
  assert.equal(authRes.data.status, "authorized");

  // Both sides list linked peer
  const phoneLinks = await api("/api/devices/links", { token: phoneToken });
  assert.equal(phoneLinks.data.devices.length, 1);
  assert.equal(phoneLinks.data.devices[0].deviceId, "pc-1");

  // PC sends E2EE link while Phone is offline (no WS open yet)
  const pcSharedKey = deriveAesKey(pcKeys.privateKey, pubB64(phoneKeys));
  const enc1 = encryptPayload(pcSharedKey, {
    urls: ["https://www.youtube.com/watch?v=jNQXAC9IVRw"],
    note: "Offline test",
  });

  const sendOffline = await api("/api/transfers/send", {
    method: "POST",
    token: pcToken,
    body: {
      transferId: "tr-offline-1",
      toDeviceId: "android-1",
      ciphertextB64: enc1.ciphertextB64,
      nonceB64: enc1.nonceB64,
      senderPubKeyB64: pubB64(pcKeys),
    },
  });
  assert.equal(sendOffline.status, 202);
  assert.equal(sendOffline.data.realtimePushed, false);

  // Duplicate send returns duplicate=true cleanly
  const dup = await api("/api/transfers/send", {
    method: "POST",
    token: pcToken,
    body: {
      transferId: "tr-offline-1",
      toDeviceId: "android-1",
      ciphertextB64: enc1.ciphertextB64,
      nonceB64: enc1.nonceB64,
      senderPubKeyB64: pubB64(pcKeys),
    },
  });
  assert.equal(dup.status, 200);
  assert.equal(dup.data.duplicate, true);

  // Send second transfer and cancel it before Phone reconnects
  const sendCancel = await api("/api/transfers/send", {
    method: "POST",
    token: pcToken,
    body: {
      transferId: "tr-cancel-2",
      toDeviceId: "android-1",
      ciphertextB64: enc1.ciphertextB64,
      nonceB64: enc1.nonceB64,
      senderPubKeyB64: pubB64(pcKeys),
    },
  });
  assert.equal(sendCancel.status, 202);
  const cancelRes = await api("/api/transfers/tr-cancel-2", { method: "DELETE", token: pcToken });
  assert.equal(cancelRes.status, 200);

  // Phone connects & pulls pending transfers
  const pendingPhone = await api("/api/transfers/pending", { token: phoneToken });
  assert.equal(pendingPhone.status, 200);
  assert.equal(pendingPhone.data.incoming.length, 1);
  assert.equal(pendingPhone.data.incoming[0].transferId, "tr-offline-1");

  const phoneSharedKey = deriveAesKey(
    phoneKeys.privateKey,
    pendingPhone.data.incoming[0].senderPubKeyB64
  );
  const decrypted = decryptPayload(
    phoneSharedKey,
    pendingPhone.data.incoming[0].nonceB64,
    pendingPhone.data.incoming[0].ciphertextB64
  );
  assert.deepEqual(decrypted.urls, ["https://www.youtube.com/watch?v=jNQXAC9IVRw"]);

  // Phone acks delivery -> PC receives receipt
  const ack = await api("/api/transfers/ack", {
    method: "POST",
    token: phoneToken,
    body: { transferIds: ["tr-offline-1"] },
  });
  assert.equal(ack.status, 200);
  assert.deepEqual(ack.data.acked, ["tr-offline-1"]);

  const pcReceipts = await api("/api/transfers/pending", { token: pcToken });
  assert.equal(pcReceipts.data.receipts.length, 1);
  assert.equal(pcReceipts.data.receipts[0].transferId, "tr-offline-1");
  assert.equal(pcReceipts.data.receipts[0].status, "delivered");

  // Real-time WebSocket push Android -> PC
  const pcWs = new WebSocket(`${wsBaseUrl}?token=${pcToken}`);
  const incomingViaWs = new Promise((resolve) => {
    pcWs.on("message", (raw) => {
      const msg = JSON.parse(String(raw));
      if (msg.type === "transfer.incoming") resolve(msg.payload);
    });
  });
  await new Promise((resolve) => pcWs.on("open", resolve));

  const enc2 = encryptPayload(phoneSharedKey, {
    urls: ["https://www.tiktok.com/@scout/video/1", "https://x.com/user/status/2"],
  });
  const sendLive = await api("/api/transfers/send", {
    method: "POST",
    token: phoneToken,
    body: {
      transferId: "tr-live-3",
      toDeviceId: "pc-1",
      ciphertextB64: enc2.ciphertextB64,
      nonceB64: enc2.nonceB64,
      senderPubKeyB64: pubB64(phoneKeys),
    },
  });
  assert.equal(sendLive.status, 202);
  assert.equal(sendLive.data.realtimePushed, true);

  const wsPayload = await incomingViaWs;
  assert.equal(wsPayload.transferId, "tr-live-3");
  const pcDecryptedLive = decryptPayload(pcSharedKey, wsPayload.nonceB64, wsPayload.ciphertextB64);
  assert.equal(pcDecryptedLive.urls.length, 2);
  pcWs.close();

  // Revoke link & verify blocked
  const del = await api("/api/devices/links/android-1", { method: "DELETE", token: pcToken });
  assert.equal(del.status, 200);
  const blockedAfterRevoke = await api("/api/transfers/send", {
    method: "POST",
    token: pcToken,
    body: {
      transferId: "tr-after-revoke",
      toDeviceId: "android-1",
      ciphertextB64: enc1.ciphertextB64,
      nonceB64: enc1.nonceB64,
    },
  });
  assert.equal(blockedAfterRevoke.status, 403);
});
