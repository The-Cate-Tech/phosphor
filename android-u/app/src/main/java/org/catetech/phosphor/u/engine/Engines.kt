// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.u.engine

import org.catetech.phosphor.u.data.ModelFile
import org.catetech.phosphor.u.data.Msg
import org.catetech.phosphor.u.data.Settings

data class GenOptions(val temperature: Float, val topP: Float, val topK: Int = 40,
                      val maxTokens: Int, val thinking: String)

/** How the answer ended, and how fast it was. */
data class GenResult(val stop: String, val promptTokens: Int = 0, val reused: Int = 0,
                     val genTokens: Int = 0, val promptS: Double = 0.0, val genS: Double = 0.0,
                     val error: String = "") {
    fun summary(): String {
        val tps = if (genS > 0) genTokens / genS else 0.0
        return buildString {
            if (genTokens > 0) append("%.1f tok/s · %d tokens".format(tps, genTokens))
            if (promptTokens > 0) append(" · read %d in %.1f s".format(promptTokens, promptS))
            if (reused > 0) append(" · %d remembered".format(reused))
        }
    }
}

/** One engine: llama.cpp for GGUF, LiteRT-LM for .litertlm. One model loaded at a time. */
interface ChatEngine {
    val name: String
    /** null when loaded, else why not, in words. */
    fun load(model: ModelFile, settings: Settings, cacheDir: String): String?
    fun describe(): String
    /** Whether the loaded model thinks (and so whether the levels mean anything). */
    fun thinks(): Boolean
    fun generate(chatId: String, system: String, history: List<Msg>, opts: GenOptions,
                 onPiece: (kind: String, text: String) -> Unit): GenResult
    fun stop()
    fun unload()
}

/** The conversation that fits: the newest messages, within the context the model has,
 *  leaving room for the answer. A phone's context is small; the oldest go first. */
fun fitHistory(history: List<Msg>, system: String, context: Int, maxTokens: Int): List<Msg> {
    val budget = context - maxTokens - 64 - approxTokens(system)
    var used = 0
    val out = ArrayDeque<Msg>()
    for (m in history.asReversed()) {
        val t = approxTokens(m.content) + 8
        if (out.isNotEmpty() && used + t > budget) break
        out.addFirst(m)
        used += t
    }
    // a conversation starts with you: drop a leading answer whose question fell off
    while (out.size > 1 && out.first().role == "assistant") out.removeFirst()
    return out.toList()
}

/** About right for English with most tokenizers: 3.5 characters a token. */
fun approxTokens(text: String) = (text.length / 3.5).toInt() + 1
