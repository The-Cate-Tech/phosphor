// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link.data

import java.net.URI
import java.net.URLDecoder

/** A computer this app may talk to, from the code `/link pair` shows:
 *  phosphor+link://100.101.102.103:8765/?t=TOKEN&n=NAME&v=1&h=workstation.tail1234.ts.net */
data class Pairing(val host: String, val port: Int, val token: String, val name: String,
                   val dns: String?) {
    val base: String get() = baseFor(host)
    val dnsBase: String? get() = dns?.let { baseFor(it) }
    private fun baseFor(h: String) = "http://${if (':' in h) "[$h]" else h}:$port"

    companion object {
        const val SCHEME = "phosphor+link"
        const val DEFAULT_PORT = 8765

        /** The pairing code, or an IllegalArgumentException that says what's wrong. */
        fun parse(text: String): Pairing {
            // a code copied off the screen arrives wrapped (line breaks, padding) and
            // sometimes with words around it: a real code has no whitespace, so take the
            // phosphor+link:// part and drop every space and line break in it
            val joined = text.replace(Regex("\\s+"), "")
            val start = joined.indexOf("$SCHEME://")
            val clean = if (start >= 0) joined.substring(start) else joined
            val uri = try { URI(clean) } catch (e: Exception) {
                throw IllegalArgumentException("That isn't a Phosphor Link code.")
            }
            require(uri.scheme == SCHEME && !uri.host.isNullOrBlank()) {
                "That isn't a Phosphor Link code. On the computer: /link pair."
            }
            val q = (uri.rawQuery ?: "").split("&").filter { '=' in it }.associate {
                val (k, v) = it.split("=", limit = 2)
                k to URLDecoder.decode(v, "UTF-8")
            }
            val token = q["t"] ?: ""
            require(token.length >= 20) { "The code has no token. Show a new one: /link pair." }
            val host = uri.host.removePrefix("[").removeSuffix("]")
            require(Tailnet.allowed(host)) {
                "That address isn't on Tailscale. Phosphor Link only talks over Tailscale."
            }
            // the Tailscale name ends at .ts.net, whatever was pasted after it
            val dns = q["h"]?.let { Regex("^[A-Za-z0-9.-]*?\\.ts\\.net").find(it)?.value }
                ?.takeIf { Tailnet.allowed(it) }
            return Pairing(host, if (uri.port > 0) uri.port else DEFAULT_PORT, token,
                           q["n"]?.takeIf { it.isNotBlank() } ?: "Phosphor", dns)
        }
    }
}

/** Where this app is willing to send anything: Tailscale addresses and names only. */
object Tailnet {
    fun allowed(host: String): Boolean {
        val h = host.trim().lowercase().removePrefix("[").removeSuffix("]")
        if (h.endsWith(".ts.net")) return true
        val v4 = h.split(".")
        if (v4.size == 4 && v4.all { p -> p.toIntOrNull()?.let { it in 0..255 } == true }) {
            val a = v4[0].toInt(); val b = v4[1].toInt()
            return a == 100 && b in 64..127  // 100.64.0.0/10
        }
        if (':' in h) return h.startsWith("fd7a:115c:a1e0:")  // fd7a:115c:a1e0::/48
        return false
    }
}
