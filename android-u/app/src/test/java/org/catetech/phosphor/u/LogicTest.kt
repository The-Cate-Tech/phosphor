// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.u

import org.catetech.phosphor.u.data.Msg
import org.catetech.phosphor.u.data.Personas
import org.catetech.phosphor.u.data.Store
import org.catetech.phosphor.u.engine.LlamaEngine
import org.catetech.phosphor.u.engine.ThinkSplitter
import org.catetech.phosphor.u.engine.fitHistory
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class LogicTest {
    private fun split(vararg pieces: String): Pair<String, String> {
        val t = StringBuilder(); val a = StringBuilder()
        val s = ThinkSplitter { kind, text -> (if (kind == "thought") t else a).append(text) }
        pieces.forEach(s::feed)
        s.flush()
        return t.toString() to a.toString()
    }

    @Test fun thinkTagsSplitEvenWhenCutAcrossPieces() {
        assertEquals("hmm" to "Paris", split("<think>hmm</think>\nParis"))
        assertEquals("a b" to "Answer.", split("<thi", "nk>a ", "b</th", "ink>", "Answer."))
        assertEquals("" to "No tags at all.", split("No tags ", "at all."))
        // a "<" that turns out not to be a tag is not swallowed
        assertEquals("" to "1 < 2 and <b>", split("1 <", " 2 and <b>"))
    }

    @Test fun theNewestMessagesThatFitAreKept() {
        val long = "word ".repeat(400)  // ~570 tokens each
        val h = (1..10).flatMap { listOf(Msg("user", "$it $long"), Msg("assistant", "a$it $long")) } +
            Msg("user", "the question")
        val fit = fitHistory(h, "be brief", context = 2048, maxTokens = 512)
        assertEquals("the question", fit.last().content)
        assertEquals("user", fit.first().role)  // never starts with an orphaned answer
        assertTrue(fit.size in 2..4)
        // a single message larger than the context is still sent (the engine says it's too long)
        assertEquals(1, fitHistory(listOf(Msg("user", "x".repeat(50_000))), "", 2048, 512).size)
    }

    @Test fun theEngineSaysHowItEnded() {
        val r = LlamaEngine.parseResult("eos|37|120|42|0.5|3.0")
        assertEquals("eos", r.stop); assertEquals(42, r.genTokens); assertEquals(120, r.reused)
        assertTrue(r.summary().startsWith("14.0 tok/s · 42 tokens"))
        assertTrue(LlamaEngine.parseResult("context|0|0|0|0|0").error.contains("longer than"))
    }

    @Test fun modelFilesAreKnownByTheirEnding() {
        assertEquals("gguf", Store.kindOf("Qwen3-4B-Q4_K_M.gguf"))
        assertEquals("litertlm", Store.kindOf("gemma3-1b-it-int4.litertlm"))
        assertEquals(null, Store.kindOf("notes.txt"))
    }

    @Test fun builtInPersonalitiesHaveUniqueIds() {
        val ids = Personas.builtIn.map { it.id }
        assertEquals(ids.size, ids.toSet().size)
        assertTrue(Personas.builtIn.first().id == "assistant")
    }

    @Test fun titlesAreCutAtAWord() {
        assertEquals("short one", UViewModel.titleFrom("short one\nsecond line"))
        assertTrue(UViewModel.titleFrom("a ".repeat(40)).endsWith("…"))
    }
}

class CatalogTest {
    @Test fun theStarterIsPinnedAndFirst() {
        val s = org.catetech.phosphor.u.data.Catalog.starter
        assertEquals(s, org.catetech.phosphor.u.data.Catalog.entries.first())
        assertEquals(64, s.sha256!!.length)
        assertTrue(s.url.startsWith("https://huggingface.co/") && !s.gated)
    }

    @Test fun catalogFilesAreUnique() {
        val files = org.catetech.phosphor.u.data.Catalog.entries.map { it.file }
        assertEquals(files.size, files.toSet().size)
    }

    @Test fun sha256OfAFile() {
        val f = java.io.File.createTempFile("phosphor-u", ".bin")
        f.writeText("abc")
        assertEquals("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
                     org.catetech.phosphor.u.data.Downloader.sha256Of(f))
        f.delete()
    }
}
