package com.fetch.downloader.core.sync

import android.content.Context
import android.graphics.Bitmap
import com.fetch.downloader.core.data.FetchDatabase
import com.fetch.downloader.core.data.QueueEntity
import com.fetch.downloader.core.data.SyncHistoryEntity
import com.fetch.downloader.core.data.SyncInboxEntity
import com.fetch.downloader.core.data.SyncOutboxEntity
import com.fetch.downloader.core.data.SyncPeerEntity
import com.fetch.downloader.core.model.formatEta
import com.fetch.downloader.core.model.formatSpeed
import com.fetch.downloader.core.notifications.NotificationHelper
import com.fetch.downloader.core.platform.PlatformDetector
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.net.Inet4Address
import java.net.NetworkInterface
import java.net.ServerSocket
import java.net.Socket
import java.security.SecureRandom
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit

data class ActivePairingSession(
    val sessionId: String,
    val pairCode: String,
    val qrPayloadJson: String,
    val qrBitmap: Bitmap?,
    val expiresAt: Long,
    val mode: String,
)

data class IncomingPairingAuth(
    val sessionId: String,
    val pairCode: String,
    val joinerDeviceId: String,
    val joinerName: String,
    val joinerPlatform: String,
    val joinerPublicKey: String,
    val joinerLanHost: String,
    val joinerLanPort: Int,
    val isLan: Boolean,
)

data class PeerDownloadStatus(
    val id: String,
    val title: String,
    val platform: String,
    val status: String,
    val percent: Float,
    val speedText: String = "",
    val etaText: String = "",
)

data class PeerTelemetry(
    val deviceId: String,
    val activeCount: Int,
    val queuedCount: Int,
    val downloads: List<PeerDownloadStatus>,
    val updatedAtMs: Long,
)

data class RemoteClipboardEntry(
    val transferId: String,
    val url: String,
    val platform: String,
    val fromDeviceId: String,
    val fromDeviceName: String,
    val receivedAtMs: Long,
)

object FetchSyncManager {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val jsonMedia = "application/json; charset=utf-8".toMediaType()

    private val relayClient = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .pingInterval(25, TimeUnit.SECONDS)
        .build()

    private val lanClient = OkHttpClient.Builder()
        .connectTimeout(900, TimeUnit.MILLISECONDS)
        .readTimeout(2500, TimeUnit.MILLISECONDS)
        .build()

    @Volatile
    private var appContext: Context? = null
    @Volatile
    private var identity: SyncIdentity? = null
    @Volatile
    private var lanServer: ServerSocket? = null
    @Volatile
    private var lanPort: Int = 0
    @Volatile
    private var lanIp: String = "127.0.0.1"
    @Volatile
    private var relayConnected: Boolean = false
    @Volatile
    private var activeWs: WebSocket? = null

    private val localPairingSessions = ConcurrentHashMap<String, JSONObject>()
    private val seenEventIds = ConcurrentHashMap<String, Long>()
    @Volatile
    private var localTelemetrySnapshot = JSONObject()
        .put("activeCount", 0)
        .put("queuedCount", 0)
        .put("downloads", JSONArray())
    @Volatile
    private var lastTelemetryPushMs: Long = 0L

    private val _identityState = MutableStateFlow<SyncIdentity?>(null)
    val identityState: StateFlow<SyncIdentity?> = _identityState.asStateFlow()

    private val _connectionStatus = MutableStateFlow("Connecting...")
    val connectionStatus: StateFlow<String> = _connectionStatus.asStateFlow()

    private val _pairingSession = MutableStateFlow<ActivePairingSession?>(null)
    val pairingSession: StateFlow<ActivePairingSession?> = _pairingSession.asStateFlow()

    private val _pendingAuthRequest = MutableStateFlow<IncomingPairingAuth?>(null)
    val pendingAuthRequest: StateFlow<IncomingPairingAuth?> = _pendingAuthRequest.asStateFlow()

    private val _statusBanner = MutableStateFlow<Pair<String, String>?>(null)
    val statusBanner: StateFlow<Pair<String, String>?> = _statusBanner.asStateFlow()

    private val _incomingBannerItem = MutableStateFlow<SyncInboxEntity?>(null)
    val incomingBannerItem: StateFlow<SyncInboxEntity?> = _incomingBannerItem.asStateFlow()

    private val _peerTelemetry = MutableStateFlow<Map<String, PeerTelemetry>>(emptyMap())
    val peerTelemetry: StateFlow<Map<String, PeerTelemetry>> = _peerTelemetry.asStateFlow()

    private val _remoteClipboard = MutableStateFlow<RemoteClipboardEntry?>(null)
    val remoteClipboard: StateFlow<RemoteClipboardEntry?> = _remoteClipboard.asStateFlow()

    private val _pendingClipboardWrite = MutableStateFlow<String?>(null)
    val pendingClipboardWrite: StateFlow<String?> = _pendingClipboardWrite.asStateFlow()

    fun init(context: Context) {
        if (appContext != null) return
        val ctx = context.applicationContext
        appContext = ctx
        val ident = SyncCrypto.loadOrCreateIdentity(ctx)
        identity = ident
        _identityState.value = ident
        lanIp = detectLanIpv4()
        startLanServer()
        startRelayLoop()
        startPeriodicLoop()
    }

    private fun requireCtx(): Context =
        requireNotNull(appContext) { "FetchSyncManager.init must be called in Application." }

    private fun syncDao() = FetchDatabase.getInstance(requireCtx()).syncDao()

    fun observePeers(context: Context): Flow<List<SyncPeerEntity>> =
        FetchDatabase.getInstance(context).syncDao().observePeers()

    fun observeInbox(context: Context): Flow<List<SyncInboxEntity>> =
        FetchDatabase.getInstance(context).syncDao().observeInbox()

    fun observeHistory(context: Context): Flow<List<SyncHistoryEntity>> =
        FetchDatabase.getInstance(context).syncDao().observeHistory()

    fun dismissStatusBanner() {
        _statusBanner.value = null
    }

    fun dismissIncomingBanner() {
        val current = _incomingBannerItem.value
        _incomingBannerItem.value = null
        if (current != null) {
            scope.launch { syncDao().dismissInboxItem(current.id) }
        }
    }

    fun clearIncomingBannerOnly() {
        _incomingBannerItem.value = null
    }

    fun consumePendingClipboardWrite() {
        _pendingClipboardWrite.value = null
    }

    fun setRemoteClipboardEnabled(enabled: Boolean) {
        val ctx = appContext ?: return
        val cur = identity ?: return
        val updated = cur.copy(remoteClipboardEnabled = enabled)
        identity = updated
        _identityState.value = updated
        SyncCrypto.saveIdentity(ctx, updated)
    }

    fun setRemoteNotificationsEnabled(enabled: Boolean) {
        val ctx = appContext ?: return
        val cur = identity ?: return
        val updated = cur.copy(remoteNotificationsEnabled = enabled)
        identity = updated
        _identityState.value = updated
        SyncCrypto.saveIdentity(ctx, updated)
    }

    fun setNotifyOnOnline(deviceId: String, enabled: Boolean) {
        scope.launch { syncDao().setNotifyOnOnline(deviceId, enabled) }
    }

    private fun emitStatusLabel() {
        lanIp = detectLanIpv4()
        _connectionStatus.value = when {
            relayConnected && lanPort > 0 -> "Online · Cloud Relay + LAN ($lanIp:$lanPort)"
            relayConnected -> "Online · Cloud Relay"
            lanPort > 0 -> "LAN Ready ($lanIp:$lanPort) · Relay offline"
            else -> "Offline"
        }
    }

    private fun detectLanIpv4(): String {
        return runCatching {
            val ifaces = NetworkInterface.getNetworkInterfaces() ?: return "127.0.0.1"
            for (iface in ifaces.toList()) {
                if (!iface.isUp || iface.isLoopback) continue
                for (addr in iface.inetAddresses.toList()) {
                    if (addr is Inet4Address && !addr.isLoopbackAddress) {
                        val ip = addr.hostAddress ?: continue
                        if (!ip.startsWith("169.254.")) return ip
                    }
                }
            }
            "127.0.0.1"
        }.getOrDefault("127.0.0.1")
    }

    // ------------------------------------------------------------------
    // Lightweight LAN HTTP Server
    // ------------------------------------------------------------------
    private fun startLanServer() {
        if (lanServer != null) return
        scope.launch {
            runCatching {
                val ss = ServerSocket(0)
                lanServer = ss
                lanPort = ss.localPort
                emitStatusLabel()
                while (!ss.isClosed) {
                    val client = ss.accept()
                    scope.launch { handleLanSocket(client) }
                }
            }
        }
    }

    private suspend fun handleLanSocket(socket: Socket) {
        socket.use { sock ->
            sock.soTimeout = 4000
            val inp = BufferedInputStream(sock.getInputStream())
            val headerBytes = ByteArrayOutputStream()
            var prev4 = 0
            while (headerBytes.size() < 16 * 1024) {
                val b = inp.read()
                if (b == -1) break
                headerBytes.write(b)
                prev4 = (prev4 shl 8) or (b and 0xFF)
                if (prev4 == 0x0D0A0D0A) break
            }
            val headerText = headerBytes.toString("UTF-8")
            val lines = headerText.split("\r\n")
            val requestLine = lines.firstOrNull()?.split(" ") ?: return
            val method = requestLine.getOrNull(0)?.uppercase() ?: return
            val fullPath = requestLine.getOrNull(1) ?: "/"
            val path = fullPath.substringBefore("?")
            val query = fullPath.substringAfter("?", "")

            var contentLength = 0
            for (line in lines.drop(1)) {
                if (line.startsWith("Content-Length:", ignoreCase = true)) {
                    contentLength = line.substringAfter(":").trim().toIntOrNull() ?: 0
                }
            }
            val bodyStr = if (contentLength in 1..(256 * 1024)) {
                val buf = ByteArray(contentLength)
                var readTotal = 0
                while (readTotal < contentLength) {
                    val r = inp.read(buf, readTotal, contentLength - readTotal)
                    if (r <= 0) break
                    readTotal += r
                }
                String(buf, 0, readTotal, Charsets.UTF_8)
            } else {
                ""
            }
            val bodyJson = runCatching { if (bodyStr.isNotBlank()) JSONObject(bodyStr) else JSONObject() }.getOrElse { JSONObject() }

            val (code, respObj) = when {
                method == "GET" && path == "/lan/ping" -> 200 to lanInfoJson()
                method == "POST" && path == "/lan/pairing/join" -> handleLanPairingJoin(bodyJson)
                method == "GET" && path == "/lan/pairing/status" -> {
                    val sid = query.split("&").firstOrNull { it.startsWith("sessionId=") }?.substringAfter("=") ?: ""
                    handleLanPairingStatus(sid)
                }
                method == "POST" && path == "/lan/transfer" -> handleLanTransfer(bodyJson)
                else -> 404 to JSONObject().put("error", "Not found")
            }

            val bytes = respObj.toString().toByteArray(Charsets.UTF_8)
            val statusMsg = if (code in 200..299) "OK" else "ERR"
            val httpResp = "HTTP/1.1 $code $statusMsg\r\n" +
                "Content-Type: application/json; charset=utf-8\r\n" +
                "Content-Length: ${bytes.size}\r\n" +
                "Connection: close\r\n\r\n"
            sock.getOutputStream().write(httpResp.toByteArray(Charsets.UTF_8))
            sock.getOutputStream().write(bytes)
            sock.getOutputStream().flush()
        }
    }

    private fun lanInfoJson(): JSONObject {
        val ident = identity ?: return JSONObject()
        return JSONObject()
            .put("ok", true)
            .put("deviceId", ident.deviceId)
            .put("deviceName", ident.deviceName)
            .put("platform", ident.platform)
            .put("publicKey", ident.publicKeyB64)
            .put("lanHost", detectLanIpv4())
            .put("lanPort", lanPort)
    }

    // ------------------------------------------------------------------
    // HTTP Helpers
    // ------------------------------------------------------------------
    private fun httpJson(
        url: String,
        method: String = "GET",
        token: String? = null,
        body: JSONObject? = null,
        useLanTimeout: Boolean = false,
    ): Pair<Int, JSONObject> {
        val client = if (useLanTimeout) lanClient else relayClient
        val builder = Request.Builder().url(url).header("Accept", "application/json")
        if (!token.isNullOrBlank()) builder.header("Authorization", "Bearer $token")
        val reqBody = body?.toString()?.toRequestBody(jsonMedia)
        when (method.uppercase()) {
            "POST" -> builder.post(reqBody ?: "{}".toRequestBody(jsonMedia))
            "PATCH" -> builder.patch(reqBody ?: "{}".toRequestBody(jsonMedia))
            "DELETE" -> builder.delete(reqBody)
            else -> builder.get()
        }
        return try {
            client.newCall(builder.build()).execute().use { resp ->
                val raw = resp.body?.string().orEmpty().trim()
                val obj = runCatching { if (raw.isNotEmpty()) JSONObject(raw) else JSONObject() }.getOrElse { JSONObject() }
                resp.code to obj
            }
        } catch (e: Exception) {
            0 to JSONObject().put("error", e.message ?: "Network error")
        }
    }

    private fun toWsUrl(httpUrl: String, token: String): String {
        val trimmed = httpUrl.trimEnd('/')
        val wsBase = when {
            trimmed.startsWith("https://") -> "wss://${trimmed.removePrefix("https://")}"
            trimmed.startsWith("http://") -> "ws://${trimmed.removePrefix("http://")}"
            else -> trimmed
        }
        return "$wsBase/ws?token=$token"
    }

    private fun ensureRegistered(): SyncIdentity? {
        val ctx = appContext ?: return null
        val cur = identity ?: return null
        val relay = cur.relayUrl.trimEnd('/')
        if (relay.isBlank()) return null
        if (cur.authToken.isNotBlank() && cur.registeredRelayUrl == relay) return cur

        val body = JSONObject()
            .put("deviceId", cur.deviceId)
            .put("deviceName", cur.deviceName)
            .put("platform", cur.platform)
            .put("publicKey", cur.publicKeyB64)
            .put("lanHost", detectLanIpv4())
            .put("lanPort", lanPort)

        val (code, resp) = httpJson("$relay/api/devices/register", method = "POST", body = body)
        if ((code == 200 || code == 201) && resp.optString("authToken").isNotBlank()) {
            val updated = cur.copy(
                authToken = resp.optString("authToken"),
                registeredRelayUrl = relay,
            )
            identity = updated
            _identityState.value = updated
            SyncCrypto.saveIdentity(ctx, updated)
            return updated
        }
        return null
    }

    // ------------------------------------------------------------------
    // Background Relay + WebSocket + Outbox Loops
    // ------------------------------------------------------------------
    private fun startRelayLoop() {
        scope.launch {
            var backoffMs = 1500L
            while (true) {
                val ident = ensureRegistered()
                if (ident == null) {
                    relayConnected = false
                    emitStatusLabel()
                    delay(backoffMs)
                    backoffMs = minOf(15_000L, (backoffMs * 1.5).toLong())
                    continue
                }

                syncNow()
                val wsDone = kotlinx.coroutines.CompletableDeferred<Unit>()
                val req = Request.Builder().url(toWsUrl(ident.relayUrl, ident.authToken)).build()
                val ws = relayClient.newWebSocket(
                    req,
                    object : WebSocketListener() {
                        override fun onOpen(webSocket: WebSocket, response: Response) {
                            backoffMs = 1500L
                            relayConnected = true
                            emitStatusLabel()
                            scope.launch { syncNow() }
                        }

                        override fun onMessage(webSocket: WebSocket, text: String) {
                            scope.launch { handleWsMessage(text) }
                        }

                        override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                            relayConnected = false
                            emitStatusLabel()
                            wsDone.complete(Unit)
                        }

                        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                            relayConnected = false
                            emitStatusLabel()
                            wsDone.complete(Unit)
                        }
                    },
                )
                activeWs = ws
                wsDone.await()
                delay(backoffMs)
                backoffMs = minOf(15_000L, (backoffMs * 1.5).toLong())
            }
        }
    }

    private fun startPeriodicLoop() {
        scope.launch {
            while (true) {
                delay(8_000L)
                if (!relayConnected && identity?.authToken?.isNotBlank() == true) {
                    syncNow()
                } else if (syncDao().listRetryOutbox().isNotEmpty()) {
                    flushPendingAndOutbox()
                }
                pollActivePairingIfWaiting()
            }
        }
    }

    fun syncNowAsync() {
        scope.launch { syncNow() }
    }

    suspend fun syncNow() {
        val ident = ensureRegistered() ?: return
        val relay = ident.relayUrl.trimEnd('/')
        var (code, linksResp) = httpJson("$relay/api/devices/links", token = ident.authToken)
        if (code == 401) {
            identity = ident.copy(authToken = "")
            val re = ensureRegistered() ?: return
            val res2 = httpJson("$relay/api/devices/links", token = re.authToken)
            code = res2.first
            linksResp = res2.second
        }
        val activeIdent = identity ?: return
        if (code == 200) {
            val arr = linksResp.optJSONArray("devices") ?: JSONArray()
            val remoteIds = mutableSetOf<String>()
            val dao = syncDao()
            for (i in 0 until arr.length()) {
                val p = arr.optJSONObject(i) ?: continue
                val did = p.optString("deviceId")
                if (did.isBlank()) continue
                remoteIds.add(did)
                val existing = dao.getPeer(did)
                val nowOnline = p.optBoolean("online", false)
                val savedPeer = SyncPeerEntity(
                    deviceId = did,
                    deviceName = p.optString("deviceName", "FETCH Device"),
                    customName = existing?.customName.orEmpty(),
                    platform = p.optString("platform", "unknown"),
                    publicKey = p.optString("publicKey"),
                    linkId = p.optString("linkId"),
                    lanHost = p.optString("lanHost").ifBlank { existing?.lanHost.orEmpty() },
                    lanPort = p.optInt("lanPort", 0).let { if (it > 0) it else (existing?.lanPort ?: 0) },
                    online = nowOnline,
                    lastSeen = p.optLong("lastSeen", 0L),
                    notifyOnOnline = existing?.notifyOnOnline ?: false,
                )
                dao.upsertPeer(savedPeer)
                if (existing != null && !existing.online && nowOnline && existing.notifyOnOnline) {
                    notifyPeerBackOnline(savedPeer)
                }
            }
            for (local in dao.listPeersOnce()) {
                if (local.deviceId !in remoteIds && !local.linkId.startsWith("lan-")) {
                    dao.deletePeer(local.deviceId)
                }
            }
        }
        flushPendingAndOutbox()
    }

    private suspend fun flushPendingAndOutbox() {
        val ident = identity ?: return
        if (ident.authToken.isBlank()) return
        val relay = ident.relayUrl.trimEnd('/')
        val dao = syncDao()

        val (code, pendingResp) = httpJson("$relay/api/transfers/pending", token = ident.authToken)
        if (code == 200) {
            val incoming = pendingResp.optJSONArray("incoming") ?: JSONArray()
            val ackIds = JSONArray()
            for (i in 0 until incoming.length()) {
                val obj = incoming.optJSONObject(i) ?: continue
                if (processEncryptedIncoming(obj, transport = "relay")) {
                    ackIds.put(obj.optString("transferId"))
                }
            }
            if (ackIds.length() > 0) {
                httpJson(
                    "$relay/api/transfers/ack",
                    method = "POST",
                    token = ident.authToken,
                    body = JSONObject().put("transferIds", ackIds),
                )
            }

            val receipts = pendingResp.optJSONArray("receipts") ?: JSONArray()
            for (i in 0 until receipts.length()) {
                val rec = receipts.optJSONObject(i) ?: continue
                val tid = rec.optString("transferId")
                val st = rec.optString("status", "delivered")
                if (tid.isNotBlank()) {
                    dao.updateHistoryStatus(tid, st, "relay", "")
                    if (st == "delivered" || st == "cancelled") dao.deleteOutboxById(tid)
                }
            }
        }

        for (item in dao.listRetryOutbox()) {
            val (c2, _) = httpJson(
                "$relay/api/transfers/send",
                method = "POST",
                token = ident.authToken,
                body = JSONObject()
                    .put("transferId", item.transferId)
                    .put("toDeviceId", item.toDeviceId)
                    .put("ciphertextB64", item.ciphertextB64)
                    .put("nonceB64", item.nonceB64)
                    .put("senderPubKeyB64", item.senderPubKeyB64),
            )
            if (c2 == 200 || c2 == 202) {
                dao.updateOutboxStatus(item.transferId, "relay_pending")
                dao.updateHistoryStatus(item.transferId, "pending", "relay", "")
            }
        }
    }

    private suspend fun handleWsMessage(raw: String) {
        val obj = runCatching { JSONObject(raw) }.getOrNull() ?: return
        val type = obj.optString("type")
        val payload = obj.optJSONObject("payload") ?: JSONObject()
        val dao = syncDao()

        when (type) {
            "presence.update" -> {
                val did = payload.optString("deviceId")
                if (did.isNotBlank()) {
                    val prev = dao.getPeer(did)
                    val nowOnline = payload.optBoolean("online", false)
                    dao.updatePresence(
                        deviceId = did,
                        online = nowOnline,
                        lanHost = payload.optString("lanHost"),
                        lanPort = payload.optInt("lanPort", 0),
                        lastSeen = payload.optLong("lastSeen", 0L),
                    )
                    if (prev != null && !prev.online && nowOnline && prev.notifyOnOnline) {
                        notifyPeerBackOnline(prev)
                    }
                    if (nowOnline) {
                        val target = dao.getPeer(did)
                        if (target != null) {
                            scope.launch {
                                sendEncryptedPayloadToPeer(
                                    target,
                                    JSONObject(localTelemetrySnapshot.toString())
                                        .put("kind", "device_status")
                                        .put("transferId", "stat_${UUID.randomUUID()}"),
                                    allowOfflineRelay = false,
                                )
                            }
                        }
                    }
                }
            }
            "pairing.join_request" -> {
                val j = payload.optJSONObject("joiner") ?: return
                _pendingAuthRequest.value = IncomingPairingAuth(
                    sessionId = payload.optString("sessionId"),
                    pairCode = payload.optString("pairCode"),
                    joinerDeviceId = j.optString("deviceId"),
                    joinerName = j.optString("deviceName", "FETCH Device"),
                    joinerPlatform = j.optString("platform", "unknown"),
                    joinerPublicKey = j.optString("publicKey"),
                    joinerLanHost = j.optString("lanHost"),
                    joinerLanPort = j.optInt("lanPort", 0),
                    isLan = false,
                )
            }
            "pairing.authorized" -> {
                val p = payload.optJSONObject("peer") ?: return
                val did = p.optString("deviceId")
                if (did.isNotBlank()) {
                    dao.upsertPeer(
                        SyncPeerEntity(
                            deviceId = did,
                            deviceName = p.optString("deviceName", "FETCH Device"),
                            platform = p.optString("platform", "unknown"),
                            publicKey = p.optString("publicKey"),
                            linkId = payload.optString("linkId"),
                            lanHost = p.optString("lanHost"),
                            lanPort = p.optInt("lanPort", 0),
                            online = p.optBoolean("online", true),
                            lastSeen = System.currentTimeMillis(),
                        )
                    )
                    _pairingSession.value = null
                    _statusBanner.value = "Paired with ${p.optString("deviceName")}!" to "success"
                }
            }
            "pairing.rejected" -> {
                _pairingSession.value = null
                _statusBanner.value = "Pairing request was declined." to "warning"
            }
            "link.revoked" -> {
                val pid = payload.optString("peerDeviceId")
                if (pid.isNotBlank()) dao.deletePeer(pid)
            }
            "transfer.incoming" -> {
                if (processEncryptedIncoming(payload, transport = "relay")) {
                    val tid = payload.optString("transferId")
                    val ident = identity
                    if (tid.isNotBlank() && ident != null && ident.authToken.isNotBlank()) {
                        httpJson(
                            "${ident.relayUrl.trimEnd('/')}/api/transfers/ack",
                            method = "POST",
                            token = ident.authToken,
                            body = JSONObject().put("transferIds", JSONArray().put(tid)),
                        )
                    }
                }
            }
            "transfer.delivered" -> {
                val tid = payload.optString("transferId")
                if (tid.isNotBlank()) {
                    dao.updateHistoryStatus(tid, "delivered", "relay", "")
                    dao.deleteOutboxById(tid)
                }
            }
            "transfer.cancelled" -> {
                val tid = payload.optString("transferId")
                if (tid.isNotBlank()) dao.updateHistoryStatus(tid, "cancelled", null, "")
            }
        }
    }

    // ------------------------------------------------------------------
    // Device Naming & Relay Configuration
    // ------------------------------------------------------------------
    fun renameSelf(newName: String) {
        val ctx = appContext ?: return
        val cur = identity ?: return
        val clean = newName.trim().take(64)
        if (clean.isBlank()) return
        val updated = cur.copy(deviceName = clean)
        identity = updated
        _identityState.value = updated
        SyncCrypto.saveIdentity(ctx, updated)
        scope.launch {
            if (updated.authToken.isNotBlank()) {
                httpJson(
                    "${updated.relayUrl.trimEnd('/')}/api/devices/me",
                    method = "PATCH",
                    token = updated.authToken,
                    body = JSONObject()
                        .put("deviceName", clean)
                        .put("lanHost", detectLanIpv4())
                        .put("lanPort", lanPort),
                )
            }
        }
    }

    fun renamePeer(deviceId: String, alias: String) {
        scope.launch { syncDao().renamePeer(deviceId, alias.trim()) }
    }

    fun removePeer(deviceId: String) {
        scope.launch {
            val dao = syncDao()
            dao.cancelOutboxForPeer(deviceId)
            dao.deletePeer(deviceId)
            val ident = identity ?: return@launch
            if (ident.authToken.isNotBlank()) {
                httpJson(
                    "${ident.relayUrl.trimEnd('/')}/api/devices/links/$deviceId",
                    method = "DELETE",
                    token = ident.authToken,
                )
            }
        }
    }

    fun setRelayUrl(rawUrl: String) {
        val ctx = appContext ?: return
        val cur = identity ?: return
        val clean = rawUrl.trim().trimEnd('/').ifBlank { SyncCrypto.DEFAULT_RELAY_URL }
        if (clean == cur.relayUrl) return
        val updated = cur.copy(relayUrl = clean, authToken = "", registeredRelayUrl = "")
        identity = updated
        _identityState.value = updated
        SyncCrypto.saveIdentity(ctx, updated)
        relayConnected = false
        activeWs?.close(1000, "Relay changed")
        emitStatusLabel()
        syncNowAsync()
    }

    // ------------------------------------------------------------------
    // Pairing (QR + 6-Char Code + Explicit Authorization)
    // ------------------------------------------------------------------
    fun createPairingSession() {
        scope.launch {
            val ident = identity ?: return@launch
            val rnd = SecureRandom()
            val alpha = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
            var pairCode = (1..6).map { alpha[rnd.nextInt(alpha.length)] }.joinToString("")
            var sessionId = UUID.randomUUID().toString()
            var expiresAt = System.currentTimeMillis() + 300_000L
            var mode = "lan"

            val reg = ensureRegistered()
            if (reg != null) {
                val (code, resp) = httpJson(
                    "${reg.relayUrl.trimEnd('/')}/api/pairing/create",
                    method = "POST",
                    token = reg.authToken,
                    body = JSONObject().put("lanHost", detectLanIpv4()).put("lanPort", lanPort),
                )
                if (code == 201 && resp.optString("pairCode").isNotBlank()) {
                    sessionId = resp.optString("sessionId")
                    pairCode = resp.optString("pairCode")
                    expiresAt = resp.optLong("expiresAt", expiresAt)
                    mode = "relay"
                }
            }

            localPairingSessions[sessionId] = JSONObject()
                .put("sessionId", sessionId)
                .put("pairCode", pairCode)
                .put("status", "waiting")
                .put("expiresAt", expiresAt)
                .put("mode", mode)

            val qrJson = JSONObject()
                .put("v", 1)
                .put("sessionId", sessionId)
                .put("pairCode", pairCode)
                .put("relayUrl", ident.relayUrl.trimEnd('/'))
                .put("deviceId", ident.deviceId)
                .put("deviceName", ident.deviceName)
                .put("platform", ident.platform)
                .put("publicKey", ident.publicKeyB64)
                .put("lanHost", detectLanIpv4())
                .put("lanPort", lanPort)
                .put("expiresAt", expiresAt)
                .toString()

            _pairingSession.value = ActivePairingSession(
                sessionId = sessionId,
                pairCode = pairCode,
                qrPayloadJson = qrJson,
                qrBitmap = SyncCrypto.generateQrBitmap(qrJson),
                expiresAt = expiresAt,
                mode = mode,
            )
            _statusBanner.value = "Pairing code $pairCode ready. Scan QR or enter code on PC." to "info"
        }
    }

    private suspend fun pollActivePairingIfWaiting() {
        val sess = _pairingSession.value ?: return
        if (sess.mode != "relay") return
        val ident = identity ?: return
        if (ident.authToken.isBlank()) return
        val (code, resp) = httpJson(
            "${ident.relayUrl.trimEnd('/')}/api/pairing/status?sessionId=${sess.sessionId}",
            token = ident.authToken,
        )
        if (code == 200 && resp.optString("status") == "awaiting_authorization") {
            val j = resp.optJSONObject("peer") ?: return
            if (_pendingAuthRequest.value?.sessionId != sess.sessionId) {
                _pendingAuthRequest.value = IncomingPairingAuth(
                    sessionId = sess.sessionId,
                    pairCode = sess.pairCode,
                    joinerDeviceId = j.optString("deviceId"),
                    joinerName = j.optString("deviceName", "FETCH Device"),
                    joinerPlatform = j.optString("platform", "unknown"),
                    joinerPublicKey = j.optString("publicKey"),
                    joinerLanHost = j.optString("lanHost"),
                    joinerLanPort = j.optInt("lanPort", 0),
                    isLan = false,
                )
            }
        }
    }

    fun joinPairing(rawInput: String) {
        scope.launch {
            val text = rawInput.trim()
            if (text.isBlank()) {
                _statusBanner.value = "Enter a pairing code or scan a QR code." to "warning"
                return@launch
            }
            val qrObj = runCatching { if (text.startsWith("{")) JSONObject(text) else null }.getOrNull()
            val pairCode = qrObj?.optString("pairCode")?.ifBlank { text } ?: text
            val scannedRelay = qrObj?.optString("relayUrl")?.trim()?.trimEnd('/').orEmpty()

            if (scannedRelay.isNotBlank() && scannedRelay != identity?.relayUrl) {
                // Keep seamless connectivity if initiator pointed to an accessible relay
                val cur = identity
                if (cur != null && cur.authToken.isBlank()) {
                    setRelayUrl(scannedRelay)
                    delay(300)
                }
            }

            val reg = ensureRegistered()
            if (reg != null) {
                val body = JSONObject()
                    .put("lanHost", detectLanIpv4())
                    .put("lanPort", lanPort)
                if (qrObj != null && qrObj.optString("sessionId").isNotBlank()) {
                    body.put("sessionId", qrObj.optString("sessionId"))
                } else {
                    body.put("pairCode", pairCode.uppercase())
                }
                val (code, resp) = httpJson(
                    "${reg.relayUrl.trimEnd('/')}/api/pairing/join",
                    method = "POST",
                    token = reg.authToken,
                    body = body,
                )
                if (code == 200) {
                    val sid = resp.optString("sessionId")
                    _statusBanner.value = "Pairing request sent! Approve it on the other device." to "info"
                    waitForRelayAuth(sid)
                    return@launch
                } else if (code in listOf(400, 404, 409, 410)) {
                    _statusBanner.value = resp.optString("error", "Pairing failed.") to "error"
                    return@launch
                }
            }

            // LAN fallback from QR
            val lanHost = qrObj?.optString("lanHost").orEmpty()
            val lPort = qrObj?.optInt("lanPort", 0) ?: 0
            if (lanHost.isNotBlank() && lPort > 0) {
                val (code, resp) = httpJson(
                    "http://$lanHost:$lPort/lan/pairing/join",
                    method = "POST",
                    body = JSONObject()
                        .put("sessionId", qrObj?.optString("sessionId").orEmpty())
                        .put("pairCode", pairCode)
                        .put("joiner", lanInfoJson()),
                    useLanTimeout = true,
                )
                if (code == 200) {
                    val sid = resp.optString("sessionId")
                    _statusBanner.value = "LAN pairing request sent! Approve on the other device." to "info"
                    waitForLanAuth(lanHost, lPort, sid)
                    return@launch
                }
            }

            _statusBanner.value = "Could not reach Cloud Relay or peer LAN device." to "error"
        }
    }

    private suspend fun waitForRelayAuth(sessionId: String) {
        val deadline = System.currentTimeMillis() + 120_000L
        while (System.currentTimeMillis() < deadline) {
            val ident = identity ?: return
            val (code, resp) = httpJson(
                "${ident.relayUrl.trimEnd('/')}/api/pairing/status?sessionId=$sessionId",
                token = ident.authToken,
            )
            if (code == 200) {
                when (resp.optString("status")) {
                    "authorized" -> {
                        val p = resp.optJSONObject("peer") ?: return
                        syncDao().upsertPeer(
                            SyncPeerEntity(
                                deviceId = p.optString("deviceId"),
                                deviceName = p.optString("deviceName", "FETCH Device"),
                                platform = p.optString("platform", "unknown"),
                                publicKey = p.optString("publicKey"),
                                linkId = resp.optString("linkId"),
                                lanHost = p.optString("lanHost"),
                                lanPort = p.optInt("lanPort", 0),
                                online = true,
                                lastSeen = System.currentTimeMillis(),
                            )
                        )
                        _statusBanner.value = "Paired with ${p.optString("deviceName")}!" to "success"
                        return
                    }
                    "rejected", "expired" -> {
                        _statusBanner.value = "Pairing was ${resp.optString("status")}." to "warning"
                        return
                    }
                }
            }
            delay(1500L)
        }
    }

    private suspend fun waitForLanAuth(lanHost: String, lPort: Int, sessionId: String) {
        val deadline = System.currentTimeMillis() + 120_000L
        while (System.currentTimeMillis() < deadline) {
            val (code, resp) = httpJson(
                "http://$lanHost:$lPort/lan/pairing/status?sessionId=$sessionId",
                useLanTimeout = true,
            )
            if (code == 200) {
                when (resp.optString("status")) {
                    "authorized" -> {
                        val p = resp.optJSONObject("initiator") ?: return
                        syncDao().upsertPeer(
                            SyncPeerEntity(
                                deviceId = p.optString("deviceId"),
                                deviceName = p.optString("deviceName", "FETCH Device"),
                                platform = p.optString("platform", "unknown"),
                                publicKey = p.optString("publicKey"),
                                linkId = resp.optString("linkId").ifBlank { "lan-${UUID.randomUUID()}" },
                                lanHost = lanHost,
                                lanPort = lPort,
                                online = true,
                                lastSeen = System.currentTimeMillis(),
                            )
                        )
                        _statusBanner.value = "Paired via LAN with ${p.optString("deviceName")}!" to "success"
                        return
                    }
                    "rejected" -> {
                        _statusBanner.value = "Pairing declined." to "warning"
                        return
                    }
                }
            }
            delay(1200L)
        }
    }

    fun respondToAuth(auth: IncomingPairingAuth, approve: Boolean) {
        _pendingAuthRequest.value = null
        scope.launch {
            if (auth.isLan) {
                val sess = localPairingSessions[auth.sessionId] ?: return@launch
                if (!approve) {
                    sess.put("status", "rejected")
                    _statusBanner.value = "Pairing request declined." to "warning"
                    return@launch
                }
                val linkId = "lan-${UUID.randomUUID()}"
                sess.put("status", "authorized")
                sess.put("linkId", linkId)
                syncDao().upsertPeer(
                    SyncPeerEntity(
                        deviceId = auth.joinerDeviceId,
                        deviceName = auth.joinerName,
                        platform = auth.joinerPlatform,
                        publicKey = auth.joinerPublicKey,
                        linkId = linkId,
                        lanHost = auth.joinerLanHost,
                        lanPort = auth.joinerLanPort,
                        online = true,
                        lastSeen = System.currentTimeMillis(),
                    )
                )
                _pairingSession.value = null
                _statusBanner.value = "Paired via LAN with ${auth.joinerName}!" to "success"
                return@launch
            }

            val ident = identity ?: return@launch
            val (code, resp) = httpJson(
                "${ident.relayUrl.trimEnd('/')}/api/pairing/authorize",
                method = "POST",
                token = ident.authToken,
                body = JSONObject().put("sessionId", auth.sessionId).put("approve", approve),
            )
            if (code == 200) {
                if (!approve) {
                    _statusBanner.value = "Pairing request declined." to "warning"
                    return@launch
                }
                val p = resp.optJSONObject("peer")
                if (p != null) {
                    syncDao().upsertPeer(
                        SyncPeerEntity(
                            deviceId = p.optString("deviceId"),
                            deviceName = p.optString("deviceName", auth.joinerName),
                            platform = p.optString("platform", auth.joinerPlatform),
                            publicKey = p.optString("publicKey", auth.joinerPublicKey),
                            linkId = resp.optString("linkId"),
                            lanHost = p.optString("lanHost"),
                            lanPort = p.optInt("lanPort", 0),
                            online = true,
                            lastSeen = System.currentTimeMillis(),
                        )
                    )
                }
                _pairingSession.value = null
                _statusBanner.value = "Paired with ${auth.joinerName}!" to "success"
            } else {
                _statusBanner.value = resp.optString("error", "Authorization failed.") to "error"
            }
        }
    }

    private fun handleLanPairingJoin(body: JSONObject): Pair<Int, JSONObject> {
        val sid = body.optString("sessionId")
        val code = body.optString("pairCode").uppercase()
        val j = body.optJSONObject("joiner") ?: return 400 to JSONObject().put("error", "Missing joiner")
        val sess = (if (sid.isNotBlank()) localPairingSessions[sid] else null)
            ?: localPairingSessions.values.firstOrNull { it.optString("pairCode") == code }
            ?: return 404 to JSONObject().put("error", "Pairing session not found")
        if (sess.optLong("expiresAt", 0L) < System.currentTimeMillis()) {
            return 410 to JSONObject().put("error", "Pairing code expired")
        }
        sess.put("status", "awaiting_authorization")
        _pendingAuthRequest.value = IncomingPairingAuth(
            sessionId = sess.optString("sessionId"),
            pairCode = sess.optString("pairCode"),
            joinerDeviceId = j.optString("deviceId"),
            joinerName = j.optString("deviceName", "FETCH Device"),
            joinerPlatform = j.optString("platform", "unknown"),
            joinerPublicKey = j.optString("publicKey"),
            joinerLanHost = j.optString("lanHost"),
            joinerLanPort = j.optInt("lanPort", 0),
            isLan = true,
        )
        return 200 to JSONObject().put("sessionId", sess.optString("sessionId")).put("status", "awaiting_authorization")
    }

    private fun handleLanPairingStatus(sessionId: String): Pair<Int, JSONObject> {
        val sess = localPairingSessions[sessionId] ?: return 404 to JSONObject().put("error", "Not found")
        val out = JSONObject()
            .put("sessionId", sess.optString("sessionId"))
            .put("status", sess.optString("status"))
            .put("linkId", sess.optString("linkId"))
        if (sess.optString("status") == "authorized") {
            out.put("initiator", lanInfoJson())
        }
        return 200 to out
    }

    // ------------------------------------------------------------------
    // Sending, Receiving & Offline Queueing
    // ------------------------------------------------------------------
    fun sendLinks(peerDeviceId: String, rawText: String) {
        scope.launch {
            val urls = PlatformDetector.extractUrlsFromText(rawText)
                .filter { PlatformDetector.detectPlatformForUrl(it) != null }
            if (urls.isEmpty()) {
                _statusBanner.value = "No supported media URLs found." to "warning"
                return@launch
            }
            val dao = syncDao()
            val peer = dao.getPeer(peerDeviceId)
            val ident = identity
            if (peer == null || ident == null) {
                _statusBanner.value = "Select a connected destination device." to "error"
                return@launch
            }

            val transferId = UUID.randomUUID().toString()
            val nowMs = System.currentTimeMillis()
            val tsStr = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(Date(nowMs))

            val plaintext = JSONObject()
                .put("transferId", transferId)
                .put("urls", JSONArray(urls))
                .put("fromDeviceId", ident.deviceId)
                .put("fromDeviceName", ident.deviceName)
                .put("fromPlatform", ident.platform)
                .put("createdAt", nowMs)
                .toString()

            val (ctB64, nonceB64) = SyncCrypto.encryptJsonPayload(ident.privateKeyB64, peer.publicKey, plaintext)

            dao.upsertHistory(
                SyncHistoryEntity(
                    transferId = transferId,
                    urlsJson = JSONArray(urls).toString(),
                    fromDeviceName = ident.deviceName,
                    toDeviceName = peer.displayName,
                    direction = "outgoing",
                    transport = "queued",
                    status = "pending",
                    timestamp = tsStr,
                    createdAtMs = nowMs,
                )
            )
            dao.upsertOutbox(
                SyncOutboxEntity(
                    transferId = transferId,
                    toDeviceId = peer.deviceId,
                    ciphertextB64 = ctB64,
                    nonceB64 = nonceB64,
                    senderPubKeyB64 = ident.publicKeyB64,
                    status = "pending",
                    createdAtMs = nowMs,
                )
            )

            // 1. Try direct same-network LAN delivery first
            if (peer.lanHost.isNotBlank() && peer.lanPort > 0) {
                val (lc, lResp) = httpJson(
                    "http://${peer.lanHost}:${peer.lanPort}/lan/transfer",
                    method = "POST",
                    body = JSONObject()
                        .put("transferId", transferId)
                        .put("fromDeviceId", ident.deviceId)
                        .put("fromDeviceName", ident.deviceName)
                        .put("fromPlatform", ident.platform)
                        .put("ciphertextB64", ctB64)
                        .put("nonceB64", nonceB64)
                        .put("senderPubKeyB64", ident.publicKeyB64)
                        .put("createdAt", nowMs),
                    useLanTimeout = true,
                )
                if (lc == 200 && lResp.optBoolean("ok")) {
                    dao.updateHistoryStatus(transferId, "delivered", "lan", "")
                    dao.deleteOutboxById(transferId)
                    _statusBanner.value = "Delivered ${urls.size} link(s) to ${peer.displayName} via LAN." to "success"
                    return@launch
                }
            }

            // 2. Fallback to Cloud Relay
            val reg = ensureRegistered()
            if (reg != null) {
                val (rc, rResp) = httpJson(
                    "${reg.relayUrl.trimEnd('/')}/api/transfers/send",
                    method = "POST",
                    token = reg.authToken,
                    body = JSONObject()
                        .put("transferId", transferId)
                        .put("toDeviceId", peer.deviceId)
                        .put("ciphertextB64", ctB64)
                        .put("nonceB64", nonceB64)
                        .put("senderPubKeyB64", ident.publicKeyB64),
                )
                if (rc == 200 || rc == 202) {
                    dao.updateOutboxStatus(transferId, "relay_pending")
                    dao.updateHistoryStatus(transferId, "pending", "relay", "")
                    val online = rResp.optBoolean("recipientOnline", false)
                    _statusBanner.value = if (online) {
                        "Sent ${urls.size} link(s) to ${peer.displayName} via Cloud Relay." to "success"
                    } else {
                        "${peer.displayName} is offline — queued for delivery on reconnect." to "info"
                    }
                    return@launch
                } else if (rc == 403) {
                    dao.updateHistoryStatus(transferId, "failed", "relay", "Unpaired destination")
                    dao.deleteOutboxById(transferId)
                    _statusBanner.value = "Destination device is no longer paired." to "error"
                    return@launch
                }
            }

            _statusBanner.value = "Queued locally — will deliver when connection resumes." to "info"
        }
    }

    private fun notifyPeerBackOnline(peer: SyncPeerEntity) {
        val ctx = appContext ?: return
        NotificationHelper.notifyEvent(
            context = ctx,
            eventKey = "wake_${peer.deviceId}_${System.currentTimeMillis() / 15000L}",
            title = "Device Back Online",
            message = "${peer.displayName} is now online.",
            level = "info",
        )
        _statusBanner.value = "${peer.displayName} came back online." to "info"
    }

    private fun markEventSeen(transferId: String): Boolean {
        val nowMs = System.currentTimeMillis()
        if (seenEventIds.containsKey(transferId)) return false
        seenEventIds[transferId] = nowMs
        if (seenEventIds.size > 400) {
            seenEventIds.entries.sortedBy { it.value }.take(100).forEach { seenEventIds.remove(it.key) }
        }
        return true
    }

    private fun sendEncryptedPayloadToPeer(
        peer: SyncPeerEntity,
        payloadBody: JSONObject,
        allowOfflineRelay: Boolean,
    ): Boolean {
        val ident = identity ?: return false
        if (peer.publicKey.isBlank()) return false
        val transferId = payloadBody.optString("transferId").ifBlank { UUID.randomUUID().toString() }
        val nowMs = payloadBody.optLong("createdAt", System.currentTimeMillis())
        val payload = JSONObject(payloadBody.toString())
            .put("transferId", transferId)
            .put("fromDeviceId", ident.deviceId)
            .put("fromDeviceName", ident.deviceName)
            .put("fromPlatform", ident.platform)
            .put("createdAt", nowMs)
        val (ctB64, nonceB64) = SyncCrypto.encryptJsonPayload(ident.privateKeyB64, peer.publicKey, payload.toString())

        if (peer.lanHost.isNotBlank() && peer.lanPort > 0) {
            val (lc, lResp) = httpJson(
                "http://${peer.lanHost}:${peer.lanPort}/lan/transfer",
                method = "POST",
                body = JSONObject()
                    .put("transferId", transferId)
                    .put("fromDeviceId", ident.deviceId)
                    .put("fromDeviceName", ident.deviceName)
                    .put("fromPlatform", ident.platform)
                    .put("ciphertextB64", ctB64)
                    .put("nonceB64", nonceB64)
                    .put("senderPubKeyB64", ident.publicKeyB64)
                    .put("createdAt", nowMs),
                useLanTimeout = true,
            )
            if (lc == 200 && lResp.optBoolean("ok")) return true
        }

        if (!allowOfflineRelay && !peer.online) return false
        val reg = ensureRegistered() ?: return false
        val (rc, _) = httpJson(
            "${reg.relayUrl.trimEnd('/')}/api/transfers/send",
            method = "POST",
            token = reg.authToken,
            body = JSONObject()
                .put("transferId", transferId)
                .put("toDeviceId", peer.deviceId)
                .put("ciphertextB64", ctB64)
                .put("nonceB64", nonceB64)
                .put("senderPubKeyB64", ident.publicKeyB64),
        )
        return rc == 200 || rc == 202
    }

    fun broadcastDownloadEvent(title: String, platform: String, status: String, detail: String = "") {
        val ident = identity ?: return
        if (!ident.remoteNotificationsEnabled) return
        scope.launch {
            val peers = syncDao().listPeersOnce()
            for (peer in peers) {
                sendEncryptedPayloadToPeer(
                    peer,
                    JSONObject()
                        .put("kind", "download_event")
                        .put("transferId", "ev_${UUID.randomUUID()}")
                        .put("title", title.take(160))
                        .put("platform", platform)
                        .put("status", status)
                        .put("detail", detail.take(200)),
                    allowOfflineRelay = true,
                )
            }
        }
    }

    fun sendClipboardUrl(url: String, platform: String? = null, manual: Boolean = false) {
        val clean = url.trim()
        if (clean.isBlank()) return
        val detected = PlatformDetector.detectPlatformForUrl(clean)
        if (!manual && detected == null) return
        val ident = identity ?: return
        if (!manual && !ident.remoteClipboardEnabled) return

        scope.launch {
            val peers = syncDao().listPeersOnce()
            if (peers.isEmpty()) {
                if (manual) _statusBanner.value = "Pair a PC first to push clipboard." to "warning"
                return@launch
            }
            val platStr = platform ?: detected?.id ?: "unknown"
            var sent = 0
            for (peer in peers) {
                if (
                    sendEncryptedPayloadToPeer(
                        peer,
                        JSONObject()
                            .put("kind", "clipboard_sync")
                            .put("transferId", "clip_${UUID.randomUUID()}")
                            .put("url", clean)
                            .put("platform", platStr),
                        allowOfflineRelay = false,
                    )
                ) {
                    sent++
                }
            }
            if (manual) {
                _statusBanner.value = if (sent > 0) {
                    "Pushed clipboard URL to $sent online device(s)." to "success"
                } else {
                    "No paired devices are online to receive Remote Clipboard." to "warning"
                }
            }
        }
    }

    fun updateLocalQueueSnapshot(items: List<QueueEntity>, force: Boolean = false) {
        if (appContext == null) return
        val activeArr = JSONArray()
        var activeCount = 0
        var queuedCount = 0
        for (it in items) {
            if (it.status == "downloading") activeCount++
            else if (it.status == "queued") queuedCount++
            if ((it.status == "downloading" || it.status == "queued" || it.status == "paused") && activeArr.length() < 6) {
                activeArr.put(
                    JSONObject()
                        .put("id", it.id)
                        .put("title", it.title.take(90))
                        .put("platform", it.platform)
                        .put("status", it.status)
                        .put("percent", it.percent.toDouble())
                        .put("speedText", it.speedBps?.let { s -> formatSpeed(s) } ?: "")
                        .put("etaText", it.etaSeconds?.let { e -> formatEta(e) } ?: "")
                )
            }
        }
        val prevActive = localTelemetrySnapshot.optInt("activeCount", 0)
        val prevQueued = localTelemetrySnapshot.optInt("queuedCount", 0)
        val snap = JSONObject()
            .put("activeCount", activeCount)
            .put("queuedCount", queuedCount)
            .put("downloads", activeArr)
        localTelemetrySnapshot = snap

        val now = System.currentTimeMillis()
        val important = (activeCount != prevActive) || (queuedCount != prevQueued)
        if (!force && !important && (now - lastTelemetryPushMs) < 2000L) return
        lastTelemetryPushMs = now

        scope.launch {
            val peers = syncDao().listPeersOnce().filter { it.online || (it.lanHost.isNotBlank() && it.lanPort > 0) }
            for (peer in peers) {
                sendEncryptedPayloadToPeer(
                    peer,
                    JSONObject(snap.toString())
                        .put("kind", "device_status")
                        .put("transferId", "stat_${UUID.randomUUID()}"),
                    allowOfflineRelay = false,
                )
            }
        }
    }

    private suspend fun handleLanTransfer(body: JSONObject): Pair<Int, JSONObject> {
        return if (processEncryptedIncoming(body, transport = "lan")) {
            200 to JSONObject().put("ok", true).put("transferId", body.optString("transferId"))
        } else {
            403 to JSONObject().put("error", "Rejected untrusted or invalid encrypted payload")
        }
    }

    private suspend fun processEncryptedIncoming(raw: JSONObject, transport: String): Boolean {
        val transferId = raw.optString("transferId")
        val fromId = raw.optString("fromDeviceId")
        val ctB64 = raw.optString("ciphertextB64")
        val nonceB64 = raw.optString("nonceB64")
        if (transferId.isBlank() || fromId.isBlank() || ctB64.isBlank() || nonceB64.isBlank()) return false

        val dao = syncDao()
        val peer = dao.getPeer(fromId) ?: return false
        val ident = identity ?: return false

        if (dao.hasHistoryTransfer(transferId)) return true // Deduped
        if (seenEventIds.containsKey(transferId)) return true

        val ptJson = runCatching {
            SyncCrypto.decryptJsonPayload(ident.privateKeyB64, peer.publicKey, ctB64, nonceB64)
        }.getOrNull() ?: return false

        val decrypted = runCatching { JSONObject(ptJson) }.getOrNull() ?: return false
        val kind = decrypted.optString("kind", "links")
        val tsMs = decrypted.optLong("createdAt", System.currentTimeMillis())
        val nowMs = System.currentTimeMillis()

        when (kind) {
            "download_event" -> {
                if (!markEventSeen(transferId)) return true
                if (ident.remoteNotificationsEnabled) {
                    val dlTitle = decrypted.optString("title", "Download")
                    val dlStatus = decrypted.optString("status", "completed")
                    val detail = decrypted.optString("detail")
                    val ctx = appContext
                    if (ctx != null) {
                        val header = if (dlStatus == "failed") {
                            "Remote Download Failed · ${peer.displayName}"
                        } else {
                            "Remote Download Finished · ${peer.displayName}"
                        }
                        val msg = if (dlStatus == "failed" && detail.isNotBlank()) "$dlTitle ($detail)" else dlTitle
                        NotificationHelper.notifyEvent(
                            context = ctx,
                            eventKey = "remote_dl_$transferId",
                            title = header,
                            message = msg,
                            level = if (dlStatus == "failed") "error" else "success",
                        )
                    }
                }
                return true
            }
            "device_status" -> {
                if (!markEventSeen(transferId)) return true
                if (tsMs > 0L && kotlin.math.abs(nowMs - tsMs) > 90_000L) return true
                val dArr = decrypted.optJSONArray("downloads") ?: JSONArray()
                val dlList = (0 until dArr.length()).mapNotNull { i ->
                    val o = dArr.optJSONObject(i) ?: return@mapNotNull null
                    PeerDownloadStatus(
                        id = o.optString("id"),
                        title = o.optString("title", "Download"),
                        platform = o.optString("platform", "unknown"),
                        status = o.optString("status", "downloading"),
                        percent = o.optDouble("percent", 0.0).toFloat(),
                        speedText = o.optString("speedText"),
                        etaText = o.optString("etaText"),
                    )
                }
                val telem = PeerTelemetry(
                    deviceId = peer.deviceId,
                    activeCount = decrypted.optInt("activeCount", 0),
                    queuedCount = decrypted.optInt("queuedCount", 0),
                    downloads = dlList,
                    updatedAtMs = nowMs,
                )
                _peerTelemetry.value = _peerTelemetry.value + (peer.deviceId to telem)
                return true
            }
            "clipboard_sync" -> {
                if (!markEventSeen(transferId)) return true
                val url = decrypted.optString("url").trim()
                if (url.isBlank()) return true
                val plat = decrypted.optString("platform")
                    .ifBlank { PlatformDetector.detectPlatformForUrl(url)?.id ?: "unknown" }
                _remoteClipboard.value = RemoteClipboardEntry(
                    transferId = transferId,
                    url = url,
                    platform = plat,
                    fromDeviceId = peer.deviceId,
                    fromDeviceName = peer.displayName,
                    receivedAtMs = tsMs,
                )
                if (ident.remoteClipboardEnabled) {
                    _pendingClipboardWrite.value = url
                }
                return true
            }
        }

        val arr = decrypted.optJSONArray("urls") ?: return true
        val urls = (0 until arr.length()).mapNotNull { i -> arr.optString(i).trim().takeIf { it.isNotBlank() } }
        if (urls.isEmpty()) return true

        val tsStr = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(Date(tsMs))

        dao.upsertHistory(
            SyncHistoryEntity(
                transferId = transferId,
                urlsJson = JSONArray(urls).toString(),
                fromDeviceName = peer.displayName,
                toDeviceName = ident.deviceName,
                direction = "incoming",
                transport = transport,
                status = "delivered",
                timestamp = tsStr,
                createdAtMs = tsMs,
            )
        )

        val inboxItems = urls.mapIndexed { idx, u ->
            val plat = PlatformDetector.detectPlatformForUrl(u)?.id ?: "unknown"
            SyncInboxEntity(
                id = "${transferId}_$idx",
                transferId = transferId,
                url = u,
                platformId = plat,
                fromDeviceId = peer.deviceId,
                fromDeviceName = peer.displayName,
                receivedAt = tsStr,
                dismissed = false,
            )
        }
        dao.insertInbox(inboxItems)
        inboxItems.firstOrNull()?.let { first ->
            _incomingBannerItem.value = first
            val ctx = appContext
            if (ctx != null) {
                NotificationHelper.notifyEvent(
                    context = ctx,
                    eventKey = "sync_in_${first.id}",
                    title = "FETCH Sync · ${peer.displayName}",
                    message = if (urls.size > 1) "${urls.size} links received" else first.url,
                    level = "info",
                )
            }
        }
        return true
    }

    fun cancelTransfer(transferId: String) {
        scope.launch {
            syncDao().updateHistoryStatus(transferId, "cancelled", null, "")
            syncDao().deleteOutboxById(transferId)
            val ident = identity ?: return@launch
            if (ident.authToken.isNotBlank()) {
                httpJson(
                    "${ident.relayUrl.trimEnd('/')}/api/transfers/$transferId",
                    method = "DELETE",
                    token = ident.authToken,
                )
            }
        }
    }

    fun dismissInboxItem(itemId: String) {
        scope.launch {
            if (_incomingBannerItem.value?.id == itemId) _incomingBannerItem.value = null
            syncDao().dismissInboxItem(itemId)
        }
    }

    fun clearInbox() {
        scope.launch {
            _incomingBannerItem.value = null
            syncDao().clearInbox()
        }
    }

    fun removeHistoryEntry(transferId: String) {
        scope.launch { syncDao().deleteHistoryById(transferId) }
    }

    fun clearHistory() {
        scope.launch { syncDao().clearHistory() }
    }
}
