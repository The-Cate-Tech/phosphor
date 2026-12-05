// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.u.engine

/** Splits streamed text into thought and answer by <think>...</think> tags, for an engine
 *  that hands back the raw text (LiteRT-LM). A tag split across two pieces is held back
 *  until it is whole. */
class ThinkSplitter(private val emit: (kind: String, text: String) -> Unit) {
    private var inThought = false
    private var held = ""

    fun feed(piece: String) {
        held += piece
        while (true) {
            val tag = if (inThought) "</think>" else "<think>"
            val i = held.indexOf(tag)
            if (i >= 0) {
                out(held.substring(0, i))
                held = held.substring(i + tag.length)
                inThought = !inThought
                if (!inThought) held = held.trimStart('\n')
                continue
            }
            // keep back anything that could be the start of the tag
            val keep = (1 until tag.length).lastOrNull { held.endsWith(tag.substring(0, it)) } ?: 0
            out(held.substring(0, held.length - keep))
            held = held.substring(held.length - keep)
            return
        }
    }

    fun flush() {
        out(held)
        held = ""
    }

    private fun out(text: String) {
        if (text.isNotEmpty()) emit(if (inThought) "thought" else "answer", text)
    }
}
