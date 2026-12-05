// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.u.engine

import org.catetech.phosphor.u.data.ModelFile
import org.catetech.phosphor.u.data.Msg
import org.catetech.phosphor.u.data.Settings

/** The native side (src/main/cpp/jni.cpp). */
object LlamaNative {
    init { System.loadLibrary("phosphor_u") }
    @JvmStatic external fun create(): Long
    @JvmStatic external fun destroy(h: Long)
    @JvmStatic external fun load(h: Long, path: String, nCtx: Int, nThreads: Int): String
    @JvmStatic external fun unload(h: Long)
    @JvmStatic external fun describe(h: Long): String
    @JvmStatic external fun templateThinks(h: Long): Boolean
    @JvmStatic external fun stop(h: Long)
    @JvmStatic external fun generate(h: Long, roles: Array<String>, contents: Array<String>,
                                     temp: Float, topP: Float, topK: Int, maxTokens: Int,
                                     thinking: String, sink: Sink): String

    interface Sink { fun piece(kind: String, text: String) }
}

/** llama.cpp: any GGUF, on the phone's CPU (ARM's KleidiAI kernels). The model's own chat
 *  template (Jinja) builds the prompt, with its thinking switch; the conversation the
 *  model already read is kept between turns, so only the new message is read. */
class LlamaEngine : ChatEngine {
    override val name = "llama.cpp"
    private var h = 0L
    private var thinks = false
    private var context = 4096

    override fun load(model: ModelFile, settings: Settings, cacheDir: String): String? {
        if (h == 0L) h = LlamaNative.create()
        context = settings.context
        val err = LlamaNative.load(h, model.path, settings.context, settings.threads)
        if (err.isNotEmpty()) return err
        thinks = LlamaNative.templateThinks(h)
        return null
    }

    override fun describe() = if (h != 0L) LlamaNative.describe(h) else ""
    override fun thinks() = thinks

    override fun generate(chatId: String, system: String, history: List<Msg>, opts: GenOptions,
                          onPiece: (String, String) -> Unit): GenResult {
        val fit = fitHistory(history, system, context, opts.maxTokens)
        val msgs = (if (system.isNotBlank()) listOf("system" to system) else emptyList()) +
            fit.map { it.role to it.content }
        val raw = LlamaNative.generate(h, msgs.map { it.first }.toTypedArray(),
            msgs.map { it.second }.toTypedArray(), opts.temperature, opts.topP, opts.topK,
            opts.maxTokens, opts.thinking, object : LlamaNative.Sink {
                override fun piece(kind: String, text: String) = onPiece(kind, text)
            })
        return parseResult(raw)
    }

    override fun stop() { if (h != 0L) LlamaNative.stop(h) }

    override fun unload() {
        if (h != 0L) {
            LlamaNative.destroy(h)
            h = 0L
        }
    }

    companion object {
        fun parseResult(raw: String): GenResult {
            val p = raw.split("|")
            return GenResult(stop = p.getOrElse(0) { "error" },
                promptTokens = p.getOrNull(1)?.toIntOrNull() ?: 0,
                reused = p.getOrNull(2)?.toIntOrNull() ?: 0,
                genTokens = p.getOrNull(3)?.toIntOrNull() ?: 0,
                promptS = p.getOrNull(4)?.toDoubleOrNull() ?: 0.0,
                genS = p.getOrNull(5)?.toDoubleOrNull() ?: 0.0,
                error = when (p.getOrNull(0)) {
                    "context" -> "The conversation is longer than the model's context. Start a " +
                        "new chat, or raise the context in Settings."
                    "error" -> "llama.cpp couldn't run the model (out of memory?)."
                    else -> ""
                })
        }
    }
}
