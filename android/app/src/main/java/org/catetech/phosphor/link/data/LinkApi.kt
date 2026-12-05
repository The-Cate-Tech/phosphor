// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link.data

import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import java.io.BufferedReader
import java.net.InetAddress
import java.io.IOException
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.Proxy
import java.net.URI
import java.net.URL

class LinkException(val code: Int, message: String) : IOException(message)

/** The computer's side of the app (docs/LINK-API.md), over plain HTTP inside the tailnet:
 *  WireGuard encrypts every packet. Blocking calls: use them from Dispatchers.IO.
 *  Tries the address first, then the computer's Tailscale name, and remembers which one
 *  answered, so a new tailnet address doesn't break the pairing. */
class LinkApi(private val pairing: Pairing, private val connectTimeoutMs: Int = 10_000,
              private val readTimeoutDefaultMs: Int = 30_000,
              /** tests only: the app itself never changes this */
              private val allowed: (String) -> Boolean = Tailnet::allowed) {
    @Volatile var base: String = pairing.base
        private set

    private fun open(path: String, method: String, body: String?,
                     readTimeoutMs: Int): HttpURLConnection {
        val bases = listOfNotNull(base, pairing.base, pairing.dnsBase).distinct()
        val tried = mutableListOf<String>()  // every address and why it failed, in order
        for (b in bases) {
            val url = URL(b + path)
            require(allowed(url.host)) { "not a Tailscale address" }
            // never through a proxy: the tailnet is the only route
            val c = url.openConnection(Proxy.NO_PROXY) as HttpURLConnection
            c.requestMethod = method
            c.connectTimeout = connectTimeoutMs
            c.readTimeout = readTimeoutMs
            c.setRequestProperty("Authorization", "Bearer ${pairing.token}")
            c.setRequestProperty("Accept", "application/json, text/event-stream")
            if (body != null) {
                c.doOutput = true
                c.setRequestProperty("Content-Type", "application/json")
            }
            try {
                c.connect()  // a refused or unreachable address throws here: try the next
            } catch (e: IOException) {
                c.disconnect()
                tried += "${URL(b).host}: ${why(e)}"
                continue
            }
            // connected: the computer is there. Anything from here on is its answer (or
            // its silence), and the request is never sent again to another address
            try {
                if (body != null) c.outputStream.use { it.write(body.toByteArray()) }
                c.responseCode
            } catch (e: java.net.SocketTimeoutException) {
                c.disconnect()
                throw LinkException(0, "${pairing.name} took the request but didn't answer " +
                    "in ${readTimeoutMs / 1000} s. Phosphor there may be busy (a model " +
                    "loading or unloading); it will catch up.")
            } catch (e: IOException) {
                c.disconnect()
                throw LinkException(0, "${pairing.name} dropped the connection (${why(e)}).")
            }
            base = b
            return c
        }
        throw LinkException(0, "Can't reach ${pairing.name}.\n" +
                tried.joinToString("\n") { "• $it" })
    }

    /** What went wrong, in words someone can act on, with Android's own words after. */
    private fun why(e: IOException): String {
        val raw = "${e.javaClass.simpleName}: ${e.message ?: ""}".trim()
        val hint = when {
            e is java.net.SocketTimeoutException -> "no answer in ${connectTimeoutMs / 1000} s " +
                "(Tailscale off on one side, or a firewall on the computer)"
            e is java.net.ConnectException && (e.message ?: "").contains("refused", true) ->
                "the computer refused it (is Phosphor's Link on? /link on)"
            e is java.net.UnknownHostException -> "the name doesn't resolve here (Private DNS " +
                "can hide Tailscale names; the address still works)"
            e is java.net.UnknownServiceException -> "Android blocked plain HTTP to it"
            (e.message ?: "").contains("EACCES", true) || e is SecurityException ->
                "Android didn't let this app use the network"
            else -> ""
        }
        return if (hint.isEmpty()) raw else "$hint. ($raw)"
    }

    private fun check(c: HttpURLConnection) {
        if (c.responseCode in 200..299) return
        val raw = (c.errorStream ?: c.inputStream)?.bufferedReader()?.use { it.readText() } ?: ""
        val msg = try { json.decodeFromString<ApiError>(raw).error?.message } catch (_: Exception) { null }
        throw LinkException(c.responseCode, msg?.takeIf { it.isNotBlank() }
            ?: "The computer answered ${c.responseCode}")
    }

    private fun call(path: String, method: String = "GET", body: String? = null,
                     readTimeoutMs: Int = readTimeoutDefaultMs): String {
        val c = open(path, method, body, readTimeoutMs)
        try {
            check(c)
            return c.inputStream.bufferedReader().use { it.readText() }
        } finally { c.disconnect() }
    }

    fun status(): Status = json.decodeFromString(call("/v1/link"))
    fun models(): List<ModelEntry> = json.decodeFromString<ModelList>(call("/v1/models")).data
    fun load(id: String) {
        call("/v1/models/load", "POST", obj("model" to id), readTimeoutMs = 960_000)
    }
    fun unload() { call("/v1/models/unload", "POST", "{}", readTimeoutMs = 90_000) }

    fun chats(): List<ChatSummary> = json.decodeFromString<ChatList>(call("/v1/chats")).data
    fun newChat(character: String? = null): Chat = json.decodeFromString(
        call("/v1/chats", "POST", if (character == null) "{}" else obj("character" to character)))
    fun characters(): List<CharacterInfo> =
        json.decodeFromString<CharacterList>(call("/v1/characters")).data
    /** The model writes this chat's story so far (a minute or two on a big model). */
    fun remember(id: String): String = json.decodeFromString<Remembered>(
        call("/v1/chats/${safe(id)}/remember", "POST", "{}", readTimeoutMs = 600_000)).memory
    /** The chat as Markdown: a story's handoff (loads back on the computer), or a transcript. */
    fun export(id: String, fountain: Boolean = false): String =
        call("/v1/chats/${safe(id)}/export" + if (fountain) "?format=fountain" else "")
    fun chat(id: String): Chat = json.decodeFromString(call("/v1/chats/${safe(id)}"))
    fun rename(id: String, title: String): Chat =
        json.decodeFromString(call("/v1/chats/${safe(id)}/rename", "POST", obj("title" to title)))
    fun delete(id: String) { call("/v1/chats/${safe(id)}/delete", "POST", "{}") }
    fun stop(id: String) { call("/v1/chats/${safe(id)}/stop", "POST", "{}") }

    /** Ask, and get the answer as it comes: onEvent for every event, on this thread. */
    fun send(id: String, text: String, thinking: String, onEvent: (ChatEvent) -> Unit) =
        stream("/v1/chats/${safe(id)}/messages", json.encodeToString(buildJsonObject {
            put("text", JsonPrimitive(text)); put("thinking", JsonPrimitive(thinking))
        }), onEvent)

    /** A picture drawn by the computer's picture engine (CH6), no chat model needed. */
    fun picture(id: String, prompt: String, onEvent: (ChatEvent) -> Unit) = try {
        stream("/v1/chats/${safe(id)}/picture", obj("prompt" to prompt), onEvent)
    } catch (e: LinkException) {
        if (e.code != 404) throw e
        throw LinkException(404, "Phosphor on ${pairing.name} is older than 0.18.1, which " +
            "draws pictures for the phone. Update it there (git pull, then ./install.sh).")
    }

    private fun stream(path: String, body: String, onEvent: (ChatEvent) -> Unit) {
        // no read timeout: a long thought, or a picture from CH6, can be minutes of quiet
        val c = open(path, "POST", body, readTimeoutMs = 0)
        try {
            check(c)
            BufferedReader(InputStreamReader(c.inputStream, Charsets.UTF_8)).use { r ->
                Sse.read(r) { onEvent(it) }
            }
        } finally { c.disconnect() }
    }

    /** A picture from a chat (its `url` is a path on the computer). */
    fun media(url: String): ByteArray {
        require(url.startsWith("/v1/media/")) { "not a picture of this chat" }
        val c = open(URI(url).rawPath, "GET", null, 60_000)
        try {
            check(c)
            return c.inputStream.use { it.readBytes() }
        } finally { c.disconnect() }
    }

    private fun obj(vararg kv: Pair<String, String>) = json.encodeToString(buildJsonObject {
        kv.forEach { (k, v) -> put(k, JsonPrimitive(v)) }
    })

    private fun safe(id: String): String {
        require(Regex("^[0-9a-f]{16}$").matches(id)) { "not a chat id" }
        return id
    }
}

@kotlinx.serialization.Serializable
private data class PairReply(val token: String = "", val name: String = "Phosphor",
                             val port: Int = 0, val dns: String = "")

/** Pairing with the computer's name and the short code `/link pair` shows (0.18.0). The
 *  name ("desktop", "desktop:9000", a 100.x address or a .ts.net name) must resolve to a
 *  Tailscale address; the computer answers the right code, once, with the token. */
object ShortCode {
    fun pair(computer: String, code: String,
             resolve: (String) -> List<String> = { n -> InetAddress.getAllByName(n).mapNotNull { it.hostAddress } },
             allowed: (String) -> Boolean = Tailnet::allowed): Pairing {
        val typed = computer.trim().removePrefix("http://")
        require(typed.isNotEmpty()) { "Type the computer's name (the one /link pair shows)." }
        require(code.count { it.isLetterOrDigit() } >= 8) { "The code has eight letters and digits." }
        val (name, port) = splitPort(typed)
        val ip = if (allowed(name) && (name.firstOrNull()?.isDigit() == true || ':' in name)) name
            else (try { resolve(name) } catch (e: Exception) { emptyList() })
                .map { it.substringBefore('%') }.firstOrNull { allowed(it) }
                ?: throw IllegalArgumentException("Can't find \"$name\" on Tailscale. Is Tailscale " +
                    "on, on both? You can type the computer's 100.x address instead.")
        val host = if (':' in ip) "[$ip]" else ip
        val c = URL("http://$host:$port/v1/pair").openConnection(Proxy.NO_PROXY) as HttpURLConnection
        try {
            c.requestMethod = "POST"; c.connectTimeout = 8000; c.readTimeout = 15000
            c.doOutput = true
            c.setRequestProperty("Content-Type", "application/json")
            c.outputStream.use { it.write(json.encodeToString(buildJsonObject {
                put("code", JsonPrimitive(code.filter { it.isLetterOrDigit() }.uppercase())) }).toByteArray()) }
            val status = try { c.responseCode } catch (e: IOException) {
                throw IllegalArgumentException("Can't reach $name on port $port. Is Phosphor's " +
                    "Link on there (/link on)?")
            }
            val raw = (if (status in 200..299) c.inputStream else c.errorStream)
                ?.bufferedReader()?.use { it.readText() } ?: ""
            if (status !in 200..299) {
                val msg = try { json.decodeFromString<ApiError>(raw).error?.message } catch (_: Exception) { null }
                throw IllegalArgumentException(msg ?: "The computer said no ($status).")
            }
            val r = json.decodeFromString<PairReply>(raw)
            require(r.token.length >= 20) { "The computer's answer had no token." }
            val dns = r.dns.ifBlank { null } ?: name.takeIf { it.endsWith(".ts.net") }
            return Pairing(ip, if (r.port > 0) r.port else port, r.token, r.name.ifBlank { "Phosphor" }, dns)
        } finally { c.disconnect() }
    }

    private fun splitPort(t: String): Pair<String, Int> {
        if (t.startsWith("[")) {  // [fd7a:...]:8765
            val end = t.indexOf(']')
            val p = t.substring(end + 1).removePrefix(":").toIntOrNull() ?: Pairing.DEFAULT_PORT
            return t.substring(1, end) to p
        }
        if (t.count { it == ':' } == 1) {
            val (h, p) = t.split(":")
            return h to (p.toIntOrNull() ?: Pairing.DEFAULT_PORT)
        }
        return t to Pairing.DEFAULT_PORT
    }
}

/** Server-sent events: `data: {...}` lines, a blank line between events. */
object Sse {
    fun read(r: BufferedReader, onEvent: (ChatEvent) -> Unit) {
        val data = StringBuilder()
        while (true) {
            val line = r.readLine() ?: break
            when {
                line.startsWith("data:") -> data.append(line.removePrefix("data:").trimStart())
                line.isEmpty() && data.isNotEmpty() -> {
                    parse(data.toString())?.let(onEvent)
                    data.clear()
                }
            }
        }
        if (data.isNotEmpty()) parse(data.toString())?.let(onEvent)
    }

    fun parse(payload: String): ChatEvent? =
        try { json.decodeFromString<ChatEvent>(payload) } catch (_: Exception) { null }
}
