// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link

import org.catetech.phosphor.link.data.Pairing
import org.catetech.phosphor.link.data.Tailnet
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class PairingTest {
    private val tok = "a".repeat(43)

    @Test fun readsTheCodePhosphorShows() {
        val p = Pairing.parse("phosphor+link://100.101.102.103:8765/?t=$tok&n=Workstation&v=1&h=workstation.tail1234.ts.net")
        assertEquals("http://100.101.102.103:8765", p.base)
        assertEquals("http://workstation.tail1234.ts.net:8765", p.dnsBase)
        assertEquals(tok, p.token)
        assertEquals("Workstation", p.name)
    }

    @Test fun aCodeCopiedOffAWrappedScreenStillPairs() {
        // the shape a code has when copied off Phosphor's screen: wrapped, padded, indented
        // (made-up address, token and name)
        val pasted = "  phosphor+link://100.101.102.103:8765/?t=${tok.take(30)}\n" +
                     "${tok.drop(30)}&n=Phosphor&v=1&h=desktop.tail1234.ts.net  "
        val p = Pairing.parse(pasted)
        assertEquals("http://100.101.102.103:8765", p.base)
        assertEquals(tok, p.token)
        assertEquals("http://desktop.tail1234.ts.net:8765", p.dnsBase)
        // with words before it, as from a message, and junk stuck to the end of the name
        assertEquals(p, Pairing.parse("here it is: $pasted"))
        assertEquals(p.dns, Pairing.parse(pasted.trimEnd() + "thanks").dns)
    }

    @Test fun anOlderCodeWithoutTheNameStillWorks() {
        val p = Pairing.parse("  phosphor+link://100.64.0.9:9000/?t=$tok&v=1  ")
        assertEquals(9000, p.port)
        assertEquals("Phosphor", p.name)
        assertNull(p.dnsBase)
    }

    @Test fun ipv6TailscaleAddresses() {
        val p = Pairing.parse("phosphor+link://[fd7a:115c:a1e0::5]:8765/?t=$tok")
        assertEquals("http://[fd7a:115c:a1e0::5]:8765", p.base)
    }

    @Test fun refusesAnythingThatIsntTailscale() {
        listOf("phosphor+link://192.168.1.20:8765/?t=$tok", "phosphor+link://example.com/?t=$tok",
               "phosphor+link://100.63.0.1:8765/?t=$tok", "https://100.101.102.103/?t=$tok",
               "phosphor+link://100.101.102.103:8765/?t=short", "not a code at all").forEach {
            assertThrows(IllegalArgumentException::class.java) { Pairing.parse(it) }
        }
        // a name that isn't Tailscale's is dropped, the address still pairs
        assertNull(Pairing.parse("phosphor+link://100.101.102.103:8765/?t=$tok&h=evil.example.com").dns)
    }

    @Test fun theTailnetRule() {
        assertTrue(Tailnet.allowed("100.64.0.1")); assertTrue(Tailnet.allowed("100.127.255.254"))
        assertFalse(Tailnet.allowed("100.128.0.1")); assertFalse(Tailnet.allowed("10.0.0.1"))
        assertTrue(Tailnet.allowed("pc.tail1234.ts.net")); assertFalse(Tailnet.allowed("ts.net.evil.com"))
        assertTrue(Tailnet.allowed("[fd7a:115c:a1e0::1]")); assertFalse(Tailnet.allowed("fe80::1"))
        assertFalse(Tailnet.allowed("127.0.0.1")); assertFalse(Tailnet.allowed("localhost"))
    }
}
