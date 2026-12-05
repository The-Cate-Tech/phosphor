// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link

import org.catetech.phosphor.link.data.ChatEvent
import org.catetech.phosphor.link.data.LinkApi
import org.catetech.phosphor.link.data.Pairing
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test

/** This app's client against a real Phosphor Link server and a real model. Skipped unless
 *  PHOSPHOR_LINK_E2E holds a pairing code for a server reachable from where the tests run
 *  (scripts/link-e2e.py --serve prints one). */
class RealServerTest {
    @Test fun aRealChatWithARealModel() {
        val code = System.getenv("PHOSPHOR_LINK_E2E")
        assumeTrue("set PHOSPHOR_LINK_E2E to run this", !code.isNullOrBlank())
        val u = java.net.URI(code)
        val q = u.rawQuery.split("&").associate { it.substringBefore("=") to it.substringAfter("=") }
        val api = LinkApi(Pairing(u.host, u.port, q.getValue("t"), "E2E", null), allowed = { true })
        val st = api.status()
        assertEquals(2, st.api)
        val chat = api.newChat()
        val got = mutableListOf<ChatEvent>()
        api.send(chat.id, "Look it up on Wikipedia: in what year was the Cyrix 6x86 released?", "off") {
            got += it
            println("  event ${it.type}: ${(it.text + it.name + it.preview).take(80)}")
        }
        assertEquals("start", got.first().type)
        assertEquals("done", got.last().type)
        assertTrue(got.any { it.type == "tool" && it.name == "wikipedia" })
        val saved = api.chat(chat.id)
        assertEquals(2, saved.messages.size)
        assertTrue(saved.messages[1].content.isNotBlank())
        println("  answer: ${saved.messages[1].content}")
        assertTrue(api.chats().any { it.id == chat.id })
        api.delete(chat.id)
    }
}
