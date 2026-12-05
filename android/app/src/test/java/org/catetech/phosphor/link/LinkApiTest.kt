// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link

import org.catetech.phosphor.link.data.ChatEvent
import org.catetech.phosphor.link.data.LinkApi
import org.catetech.phosphor.link.data.LinkException
import org.catetech.phosphor.link.data.Pairing
import org.catetech.phosphor.link.data.Sse
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import java.io.BufferedReader
import java.io.StringReader
import java.io.OutputStream
import java.net.InetAddress
import java.net.ServerSocket
import kotlin.concurrent.thread

/** The client against a stand-in for Phosphor's Link server (a few lines of socket server below):
 *  the shapes are the ones docs/LINK-API.md documents and tests/test_link_chats.py checks
 *  on the Python side. */
class LinkApiTest {
    private lateinit var server: ServerSocket
    private val token = "t".repeat(43)
    private val seen = mutableListOf<String>()
    private val cid = "0123456789abcdef"
    @Volatile private var slow = false

    /** One request: method, path, headers, body. Enough HTTP/1.1 for this client. */
    private class Req(val method: String, val path: String, val headers: Map<String, String>, val body: String)

    private fun reply(o: OutputStream, code: Int, text: String, type: String = "application/json") {
        val b = text.toByteArray()
        o.write("HTTP/1.1 $code X\r\nContent-Type: $type\r\nContent-Length: ${b.size}\r\nConnection: close\r\n\r\n".toByteArray())
        o.write(b); o.flush()
    }

    private fun handle(r: Req, o: OutputStream) {
        seen += "${r.method} ${r.path} ${r.body}"
        if ("${r.method} ${r.path}" == "POST /v1/pair") {
            if (r.body.contains("K7QM4XRP") || r.body.contains("K7QM-4XRP"))
                reply(o, 200, """{"token":"$token","name":"Workstation","port":${server.localPort},"dns":"desktop.tail1234.ts.net","api":2}""")
            else reply(o, 401, """{"error":{"message":"wrong or expired code: show a new one with /link pair","code":401}}""")
            return
        }
        if (r.headers["authorization"] != "Bearer $token") {
            reply(o, 401, """{"error":{"message":"missing or wrong token","code":401}}"""); return
        }
        if (slow && r.path == "/v1/link") { Thread.sleep(1500); return }
        when ("${r.method} ${r.path}") {
            "POST /v1/chats/$cid/picture" -> {
                o.write("HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n".toByteArray())
                listOf("""{"type":"start","chat":"$cid","model":"","thinking":"off"}""",
                       """{"type":"tool","name":"generate_image","args":{"prompt":"a harbour"},"cue":"Drawing."}""",
                       """{"type":"picture","name":"pic.png","url":"/v1/media/$cid/pic.png","caption":"a harbour"}""",
                       """{"type":"tool_done","name":"generate_image","ok":true,"preview":""}""",
                       """{"type":"done","message":{"role":"assistant","content":"","pictures":[{"name":"pic.png","url":"/v1/media/$cid/pic.png"}]}}""")
                    .forEach { o.write("data: $it\n\n".toByteArray()); o.flush() }
            }
            "GET /v1/link" -> reply(o, 200, """{"app":"phosphor","version":"0.17.0","name":"Workstation","api":2,
                "loading":false,"answering":null,"model":{"id":"Qwen","ready":true,"engine":"llamacpp"},
                "thinking":{"can_think":true,"can_turn_off":true,"levels":false,"note":"n"},
                "tools":[{"name":"wikipedia","label":"Wikipedia"}],"pictures":true,"future":{"x":1}}""")
            "GET /v1/chats" -> reply(o, 200, """{"object":"list","data":[{"id":"$cid","title":"Cyrix","updated":1.5,
                "model":"Qwen","messages":2,"preview":"1995"}]}""")
            "POST /v1/chats" -> if (r.body.contains("ana-ruiz"))
                reply(o, 201, """{"id":"$cid","title":"Ana Ruiz","thinking":"off","messages":[{"role":"assistant",
                    "content":"Sit.","opening":true}],"character":{"name":"Ana Ruiz","mode":"roleplay",
                    "you_name":"Marcus Hale","memory":"","who":"a detective"}}""")
                else reply(o, 201, """{"id":"$cid","title":"New chat","messages":[]}""")
            "GET /v1/characters" -> reply(o, 200, """{"object":"list","data":[{"id":"ana-ruiz","name":"Ana Ruiz",
                "mode":"roleplay","mode_label":"role-play","you_play":"Marcus Hale","about":"A detective."}]}""")
            "POST /v1/chats/$cid/remember" -> reply(o, 200, """{"ok":true,"memory":"Marcus gave up the Buick."}""")
            "GET /v1/chats/$cid/export" -> reply(o, 200, "# Ana Ruiz\n\n**Marcus Hale:** hi\n", "text/markdown")
            "POST /v1/chats/$cid/messages" -> {
                o.write("HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n".toByteArray())
                listOf("""{"type":"start","chat":"$cid","model":"Qwen","thinking":"off"}""",
                       """{"type":"tool","name":"wikipedia","args":{"topic":"Cyrix 6x86"},"cue":"Checking Wikipedia."}""",
                       """{"type":"tool_done","name":"wikipedia","ok":true,"preview":"Wikipedia: Cyrix 6x86"}""",
                       """{"type":"answer","text":"In 1995."}""",
                       """{"type":"error","text":"a test error"}""",
                       """{"type":"done","message":{"role":"assistant","content":"In 1995.","tools":[{"name":"wikipedia","ok":true}]}}""")
                    .forEach { o.write("data: $it\n\n".toByteArray()); o.flush() }
            }
            "POST /v1/chats/$cid/stop" -> reply(o, 200, """{"ok":true,"stopped":true}""")
            "GET /v1/media/$cid/pic.png" -> reply(o, 200, "PNGDATA", "image/png")
            else -> reply(o, 404, """{"error":{"message":"no such thing","code":404}}""")
        }
    }

    @Before fun start() {
        server = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
        thread(isDaemon = true) {
            while (!server.isClosed) {
                val sock = try { server.accept() } catch (_: Exception) { break }
                thread(isDaemon = true) {
                    sock.use { c ->
                        val inp = c.getInputStream().buffered()
                        fun line(): String {
                            val sb = StringBuilder()
                            while (true) {
                                val ch = inp.read(); if (ch < 0 || ch == '\n'.code) break
                                if (ch != '\r'.code) sb.append(ch.toChar())
                            }
                            return sb.toString()
                        }
                        val first = line().split(" ")
                        if (first.size < 2) return@use
                        val headers = HashMap<String, String>()
                        while (true) {
                            val h = line(); if (h.isEmpty()) break
                            val i = h.indexOf(':'); if (i > 0) headers[h.substring(0, i).lowercase()] = h.substring(i + 1).trim()
                        }
                        val n = headers["content-length"]?.toIntOrNull() ?: 0
                        val b = ByteArray(n); var got = 0
                        while (got < n) { val k = inp.read(b, got, n - got); if (k < 0) break; got += k }
                        handle(Req(first[0], first[1], headers, b.decodeToString()), c.getOutputStream())
                    }
                }
            }
        }
    }

    @After fun stopServer() = server.close()

    private fun api(tok: String = token, port: Int = server.localPort) =
        LinkApi(Pairing("127.0.0.1", port, tok, "Workstation", null), allowed = { true })

    @Test fun aPictureStreamsBackWithoutTheChatModel() {
        val got = mutableListOf<ChatEvent>()
        api().picture(cid, "a harbour") { got += it }
        assertEquals(listOf("start", "tool", "picture", "tool_done", "done"), got.map { it.type })
        assertEquals("/v1/media/$cid/pic.png", got[2].url)
        assertTrue(seen.any { it.startsWith("POST /v1/chats/$cid/picture") && it.contains("a harbour") })
    }

    @Test fun aComputerThatIsSlowToAnswerIsNotAskedAgainElsewhere() {
        // reached, but busy: that is not "unreachable", and the request isn't repeated
        // on the Tailscale name (a load or unload would run twice)
        slow = true
        val a = LinkApi(Pairing("127.0.0.1", server.localPort, token, "Workstation", "localhost"),
                        readTimeoutDefaultMs = 400, allowed = { true })
        try { a.status(); fail() } catch (e: LinkException) {
            assertTrue(e.message!!, e.message!!.contains("didn't answer"))
        }
        assertEquals(1, seen.count { it.startsWith("GET /v1/link") })
    }

    @Test fun statusWithFieldsFromANewerPhosphorIgnored() {
        val st = api().status()
        assertEquals("Workstation", st.name); assertEquals(2, st.api)
        assertEquals("Qwen", st.model.id); assertTrue(!st.thinking.levels)
        assertEquals("Wikipedia", st.tools.single().label)
    }

    @Test fun chatsListAndCreate() {
        assertEquals("Cyrix", api().chats().single().title)
        assertEquals(cid, api().newChat().id)
    }

    @Test fun anAnswerStreamsEventByEvent() {
        val got = mutableListOf<ChatEvent>()
        api().send(cid, "when was the 6x86 released?", "off") { got += it }
        assertEquals(listOf("start", "tool", "tool_done", "answer", "error", "done"), got.map { it.type })
        assertEquals("Cyrix 6x86", got[1].args!!["topic"].toString().trim('"'))
        assertEquals("a test error", got[4].text)
        assertEquals("In 1995.", got.last().message!!.content)
        assertTrue(seen.any { it.contains(""""thinking":"off"""") && it.contains("6x86 released") })
    }

    @Test fun charactersChatsWithOneTheStorySoFarAndExport() {
        val c = api().characters().single()
        assertEquals("ana-ruiz", c.id); assertEquals("Marcus Hale", c.you_play)
        val chat = api().newChat("ana-ruiz")
        assertEquals("Ana Ruiz", chat.character!!.name); assertEquals("off", chat.thinking)
        assertEquals("Sit.", chat.messages.single().content)
        assertTrue(seen.any { it.startsWith("POST /v1/chats ") && it.contains(""""character":"ana-ruiz"""") })
        assertEquals("Marcus gave up the Buick.", api().remember(cid))
        assertTrue(api().export(cid).startsWith("# Ana Ruiz"))
        assertEquals(null, api().newChat().character)  // a plain chat has none
    }

    @Test fun pairingWithTheComputersNameAndTheShortCode() {
        val port = server.localPort
        val resolve = { n: String -> if (n == "desktop") listOf("127.0.0.1") else emptyList() }
        val p = org.catetech.phosphor.link.data.ShortCode.pair("desktop:$port", "k7qm-4xrp",
            resolve = resolve, allowed = { it == "127.0.0.1" || it.endsWith(".ts.net") })
        assertEquals("127.0.0.1", p.host); assertEquals(token, p.token)
        assertEquals("Workstation", p.name); assertEquals("desktop.tail1234.ts.net", p.dns)
        assertTrue(seen.any { it.startsWith("POST /v1/pair") })
        // a wrong code: the computer's own words
        try {
            org.catetech.phosphor.link.data.ShortCode.pair("desktop:$port", "AAAA-AAAA",
                resolve = resolve, allowed = { it == "127.0.0.1" }); fail()
        } catch (e: IllegalArgumentException) { assertTrue(e.message!!.startsWith("wrong or expired code")) }
        // a name that isn't a Tailscale address is never contacted
        try {
            org.catetech.phosphor.link.data.ShortCode.pair("somewhere", "K7QM-4XRP",
                resolve = { listOf("192.168.1.20") }); fail()
        } catch (e: IllegalArgumentException) { assertTrue(e.message!!.startsWith("Can't find \"somewhere\" on Tailscale")) }
    }

    @Test fun picturesAndStop() {
        assertEquals("PNGDATA", api().media("/v1/media/$cid/pic.png").decodeToString())
        api().stop(cid)
        assertTrue(seen.any { it.startsWith("POST /v1/chats/$cid/stop") })
    }

    @Test fun theComputersOwnWordsComeBackOnAnError() {
        try { api(tok = "wrong".repeat(9)).status(); fail() } catch (e: LinkException) {
            assertEquals(401, e.code); assertEquals("missing or wrong token", e.message)
        }
    }

    @Test fun anUnreachableComputerSaysSo() {
        val dead = LinkApi(Pairing("127.0.0.1", 9, token, "Workstation", null), 500, allowed = { true })
        try { dead.status(); fail() } catch (e: LinkException) {
            assertTrue(e.message!!.startsWith("Can't reach Workstation."))
            // each address tried is named with the reason, not just the last one
            assertTrue(e.message!!, e.message!!.contains("• 127.0.0.1: "))
            assertTrue(e.message!!, e.message!!.contains("refused") || e.message!!.contains("no answer"))
        }
    }

    @Test fun onlyTailscaleUnlessATestSaysOtherwise() {
        val real = LinkApi(Pairing("127.0.0.1", server.localPort, token, "W", null))
        try { real.status(); fail() } catch (e: IllegalArgumentException) {
            assertEquals("not a Tailscale address", e.message)
        }
    }

    @Test fun idsAndPicturePathsAreChecked() {
        try { api().chat("../../etc"); fail() } catch (_: IllegalArgumentException) {}
        try { api().media("http://evil.example/x.png"); fail() } catch (_: IllegalArgumentException) {}
    }

    @Test fun sseSplitsOnBlankLinesAndSkipsJunk() {
        val got = mutableListOf<ChatEvent>()
        Sse.read(BufferedReader(StringReader(
            "data: {\"type\":\"answer\",\"text\":\"a\"}\n\n: comment\n\ndata: not json\n\ndata: {\"type\":\"done\"}\n"))) { got += it }
        assertEquals(listOf("answer", "done"), got.map { it.type })
    }
}
