package com.fetch.downloader

import com.fetch.downloader.core.sync.SyncCrypto
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import javax.crypto.AEADBadTagException

class SyncCryptoTest {
    @Test
    fun ecdhAesGcmRoundTripAndAuthentication() {
        val (privA, pubA) = SyncCrypto.generateEcKeypairB64()
        val (privB, pubB) = SyncCrypto.generateEcKeypairB64()
        val (_, pubEve) = SyncCrypto.generateEcKeypairB64()

        val payload = """{"transferId":"tx-1","urls":["https://youtu.be/jNQXAC9IVRw"]}"""
        val (ct, nonce) = SyncCrypto.encryptJsonPayload(privA, pubB, payload)
        assertNotEquals(payload, ct)

        val decrypted = SyncCrypto.decryptJsonPayload(privB, pubA, ct, nonce)
        assertEquals(payload, decrypted)

        assertThrows(AEADBadTagException::class.java) {
            SyncCrypto.decryptJsonPayload(privB, pubEve, ct, nonce)
        }
    }
}
