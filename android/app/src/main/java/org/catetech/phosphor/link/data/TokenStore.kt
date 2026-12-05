// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** The pairing, with its token sealed by a key that never leaves the phone's Keystore
 *  (hardware-backed where the phone has it). The app keeps nothing else: the chats live
 *  on the computer. Excluded from backups (res/xml/backup_rules.xml). */
class TokenStore(context: Context) {
    private val prefs = context.getSharedPreferences("link", Context.MODE_PRIVATE)

    fun load(): Pairing? {
        val host = prefs.getString("host", null) ?: return null
        val sealed = prefs.getString("token", null) ?: return null
        val token = try { open(sealed) } catch (_: Exception) { return null }
        return Pairing(host, prefs.getInt("port", Pairing.DEFAULT_PORT), token,
                       prefs.getString("name", null) ?: "Phosphor", prefs.getString("dns", null))
    }

    fun save(p: Pairing) {
        prefs.edit().putString("host", p.host).putInt("port", p.port)
            .putString("name", p.name).putString("dns", p.dns)
            .putString("token", seal(p.token)).apply()
    }

    fun forget() {
        prefs.edit().clear().apply()
        try { keyStore().deleteEntry(ALIAS) } catch (_: Exception) {}
    }

    private fun keyStore() = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    private fun key(): SecretKey {
        (keyStore().getEntry(ALIAS, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(KeyGenParameterSpec.Builder(ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256).build())
        return gen.generateKey()
    }

    private fun seal(plain: String): String {
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.ENCRYPT_MODE, key())
        val out = c.iv + c.doFinal(plain.toByteArray())
        return Base64.encodeToString(out, Base64.NO_WRAP)
    }

    private fun open(sealed: String): String {
        val raw = Base64.decode(sealed, Base64.NO_WRAP)
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, raw, 0, 12))
        return String(c.doFinal(raw, 12, raw.size - 12))
    }

    private companion object { const val ALIAS = "phosphor-link-token" }
}
