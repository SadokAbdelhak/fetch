# FETCH Sync Cloud Relay Backend

Minimal, standalone **Node.js + SQLite (`node:sqlite`) + WebSocket** relay server for **FETCH Sync**.
It brokers QR/code pairing with explicit initiator approval and stores/relays **end-to-end encrypted (`P-256 ECDH + HKDF-SHA256 + AES-256-GCM`)** link payloads so the server never sees plaintext URLs or media metadata.

## Requirements
- **Node.js >= 22** (uses built-in `node:sqlite`, `node:crypto`, and `node:http`, with only `ws` as an external dependency).

## Local Setup & Run

```powershell
cd sync-backend
npm install
npm test
npm start
```

Server defaults:
- HTTP API: `http://0.0.0.0:8787`
- WebSocket: `ws://0.0.0.0:8787/ws`
- SQLite DB: `./data/sync_relay.db`

## Free / Low-Cost Cloud Hosting Options

### Option 1 — Render (Free Web Service)
1. Push this repository (containing `sync-backend/`) to GitHub.
2. In Render Dashboard -> **New +** -> **Blueprint** (or **Web Service**), connect your repo using `sync-backend/render.yaml` (`rootDir: sync-backend`).
3. Deploy — Render gives you an HTTPS URL like `https://fetch-sync-relay.onrender.com` (WebSocket `wss://fetch-sync-relay.onrender.com/ws`).

### Option 2 — Fly.io (Free Allowance)
1. Install `flyctl` and sign in (`fly auth login`).
2. From `sync-backend/`:
   ```bash
   fly launch --no-deploy
   fly volumes create fetch_sync_data --size 1
   fly deploy
   ```
3. Mount `/app/data` in `fly.toml` if you want persistent disk across restarts.

### Option 3 — Docker / Self-Hosted VPS
```bash
cd sync-backend
docker build -t fetch-sync-relay .
docker run -d -p 8787:8787 -v fetch_sync_data:/app/data --name fetch-sync fetch-sync-relay
```

## Security & Privacy Model
- Each device generates a local **NIST P-256** keypair and registers its public key in exchange for a revocable per-device bearer token (stored SHA-256 hashed on the server).
- Pairing requires an explicit approval call (`/api/pairing/authorize`) from the device that created the QR code / 6-character pairing code.
- Shared URL batches are encrypted client-side with **ECDH shared secret -> HKDF-SHA256 -> AES-256-GCM** before reaching the relay or local LAN endpoint.
- Offline transfers stay queued encrypted in SQLite until delivered and acknowledged (`/api/transfers/ack`), or cancelled (`/api/transfers/:id`).
