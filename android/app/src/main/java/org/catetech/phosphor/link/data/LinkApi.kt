// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link.data

import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import java.io.BufferedReader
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
class LinkApi(private val pairing: Pairing, private val connectTimeoutMs: Int = 6000,
              /** tests only: the app itself never changes this */
              private val allowed: (String) -> Boolean = Tailnet::allowed) {
    @Volatile var base: String = pairing.base
        private set

    private fun open(path: String, method: String, body: String?,
                     readTimeoutMs: Int): HttpURLConnection {
        val bases = listOfNotNull(base, pairing.base, pairing.dnsBase).distinct()
        var last: IOException? = null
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
            try {
                if (body != null) {
                    c.doOutput = true
                    c.setRequestProperty("Content-Type", "application/json")
                    c.outputStream.use { it.write(body.toByteArray()) }
                }
                c.responseCode  // connects; a refused or unreachable address throws here
                base = b
                return c
            } catch (e: IOException) {
                c.disconnect()
                last = e
            }
        }
        throw LinkException(0, "Can't reach ${pairing.name}. Is Tailscale on, on both? " +
                "(${last?.message ?: "no answer"})")
    }

    private fun check(c: HttpURLConnection) {
        if (c.responseCode in 200..299) return
        val raw = (c.errorStream ?: c.inputStream)?.bufferedReader()?.use { it.readText() } ?: ""
        val msg = try { json.decodeFromString<ApiError>(raw).error?.message } catch (_: Exception) { null }
        throw LinkException(c.responseCode, msg?.takeIf { it.isNotBlank() }
            ?: "The computer answered ${c.responseCode}")
    }

    private fun call(path: String, method: String = "GET", body: String? = null,
                     readTimeoutMs: Int = 30_000): String {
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
    fun newChat(): Chat = json.decodeFromString(call("/v1/chats", "POST", "{}"))
    fun chat(id: String): Chat = json.decodeFromString(call("/v1/chats/${safe(id)}"))
    fun rename(id: String, title: String): Chat =
        json.decodeFromString(call("/v1/chats/${safe(id)}/rename", "POST", obj("title" to title)))
    fun delete(id: String) { call("/v1/chats/${safe(id)}/delete", "POST", "{}") }
    fun stop(id: String) { call("/v1/chats/${safe(id)}/stop", "POST", "{}") }

    /** Ask, and get the answer as it comes: onEvent for every event, on this thread. */
    fun send(id: String, text: String, thinking: String, onEvent: (ChatEvent) -> Unit) {
        val body = json.encodeToString(buildJsonObject {
            put("text", JsonPrimitive(text)); put("thinking", JsonPrimitive(thinking))
        })
        // no read timeout: a long thought, or a picture from CH6, can be minutes of quiet
        val c = open("/v1/chats/${safe(id)}/messages", "POST", body, readTimeoutMs = 0)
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
