package com.fetch.downloader.core.sync

import android.content.Context
import android.graphics.Bitmap
import android.os.Build
import com.google.zxing.BarcodeFormat
import com.google.zxing.EncodeHintType
import com.google.zxing.qrcode.QRCodeWriter
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.io.File
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.SecureRandom
import java.security.spec.ECGenParameterSpec
import java.security.spec.PKCS8EncodedKeySpec
import java.security.spec.X509EncodedKeySpec
import java.util.Base64
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.KeyAgreement
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

@Serializable
data class SyncIdentity(
    val deviceId: String,
    val deviceName: String,
    val platform: String = "android",
    val privateKeyB64: String,
    val publicKeyB64: String, // X.509 SPKI DER base64
    val relayUrl: String = SyncCrypto.DEFAULT_RELAY_URL,
    val authToken: String = "",
    val registeredRelayUrl: String = "",
    val remoteClipboardEnabled: Boolean = true,
    val remoteNotificationsEnabled: Boolean = true,
)

object SyncCrypto {
    const val DEFAULT_RELAY_URL = "https://fetch-sync-relay.onrender.com"
    private val E2EE_SALT = "fetch-sync-e2ee-v1".toByteArray(Charsets.UTF_8)
    private val E2EE_INFO = "fetch-sync-transfer".toByteArray(Charsets.UTF_8)
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }

    private fun defaultDeviceName(): String {
        val model = Build.MODEL?.trim().orEmpty()
        return if (model.isNotBlank()) "$model (Android)" else "Android Device"
    }

    fun generateEcKeypairB64(): Pair<String, String> {
        val kpg = KeyPairGenerator.getInstance("EC")
        kpg.initialize(ECGenParameterSpec("secp256r1"))
        val kp = kpg.generateKeyPair()
        val privB64 = Base64.getEncoder().encodeToString(kp.private.encoded)
        val pubB64 = Base64.getEncoder().encodeToString(kp.public.encoded)
        return privB64 to pubB64
    }

    fun loadOrCreateIdentity(context: Context): SyncIdentity {
        val f = File(context.filesDir, "sync_identity.json")
        if (f.exists()) {
            runCatching {
                val parsed = json.decodeFromString<SyncIdentity>(f.readText())
                if (parsed.deviceId.isNotBlank() && parsed.privateKeyB64.isNotBlank() && parsed.publicKeyB64.isNotBlank()) {
                    return parsed
                }
            }
        }
        val (privB64, pubB64) = generateEcKeypairB64()
        val fresh = SyncIdentity(
            deviceId = UUID.randomUUID().toString(),
            deviceName = defaultDeviceName(),
            platform = "android",
            privateKeyB64 = privB64,
            publicKeyB64 = pubB64,
            relayUrl = DEFAULT_RELAY_URL,
        )
        saveIdentity(context, fresh)
        return fresh
    }

    fun saveIdentity(context: Context, identity: SyncIdentity) {
        val f = File(context.filesDir, "sync_identity.json")
        val tmp = File(context.filesDir, "sync_identity.tmp")
        tmp.writeText(json.encodeToString(identity))
        tmp.renameTo(f)
    }

    fun deriveSharedAesKey(privateKeyB64: String, peerPublicKeyB64: String): ByteArray {
        val kf = KeyFactory.getInstance("EC")
        val privKey = kf.generatePrivate(PKCS8EncodedKeySpec(Base64.getDecoder().decode(privateKeyB64)))
        val peerPub = kf.generatePublic(X509EncodedKeySpec(Base64.getDecoder().decode(peerPublicKeyB64)))

        val ka = KeyAgreement.getInstance("ECDH")
        ka.init(privKey)
        ka.doPhase(peerPub, true)
        val sharedSecret = ka.generateSecret()

        // RFC 5869 HKDF-SHA256 Extract + Expand (32 bytes)
        val prkMac = Mac.getInstance("HmacSHA256")
        prkMac.init(SecretKeySpec(E2EE_SALT, "HmacSHA256"))
        val prk = prkMac.doFinal(sharedSecret)

        val okmMac = Mac.getInstance("HmacSHA256")
        okmMac.init(SecretKeySpec(prk, "HmacSHA256"))
        okmMac.update(E2EE_INFO)
        okmMac.update(0x01.toByte())
        return okmMac.doFinal().copyOf(32)
    }

    fun encryptJsonPayload(
        privateKeyB64: String,
        peerPublicKeyB64: String,
        plaintextJson: String,
    ): Pair<String, String> {
        val key = deriveSharedAesKey(privateKeyB64, peerPublicKeyB64)
        val nonce = ByteArray(12)
        SecureRandom().nextBytes(nonce)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
        val ct = cipher.doFinal(plaintextJson.toByteArray(Charsets.UTF_8))
        return Base64.getEncoder().encodeToString(ct) to Base64.getEncoder().encodeToString(nonce)
    }

    fun decryptJsonPayload(
        privateKeyB64: String,
        peerPublicKeyB64: String,
        ciphertextB64: String,
        nonceB64: String,
    ): String {
        val key = deriveSharedAesKey(privateKeyB64, peerPublicKeyB64)
        val nonce = Base64.getDecoder().decode(nonceB64)
        val ct = Base64.getDecoder().decode(ciphertextB64)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
        val pt = cipher.doFinal(ct)
        return String(pt, Charsets.UTF_8)
    }

    fun generateQrBitmap(content: String, sizePx: Int = 520): Bitmap? {
        return runCatching {
            val hints = mapOf(EncodeHintType.MARGIN to 1)
            val matrix = QRCodeWriter().encode(content, BarcodeFormat.QR_CODE, sizePx, sizePx, hints)
            val bmp = Bitmap.createBitmap(sizePx, sizePx, Bitmap.Config.ARGB_8888)
            for (x in 0 until sizePx) {
                for (y in 0 until sizePx) {
                    bmp.setPixel(x, y, if (matrix.get(x, y)) 0xFF111114.toInt() else 0xFFFFFFFF.toInt())
                }
            }
            bmp
        }.getOrNull()
    }
}
