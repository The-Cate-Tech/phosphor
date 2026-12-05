// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.u.engine

import com.google.ai.edge.litertlm.Backend
import com.google.ai.edge.litertlm.Content
import com.google.ai.edge.litertlm.Contents
import com.google.ai.edge.litertlm.Conversation
import com.google.ai.edge.litertlm.ConversationConfig
import com.google.ai.edge.litertlm.Engine
import com.google.ai.edge.litertlm.EngineConfig
import com.google.ai.edge.litertlm.Message
import com.google.ai.edge.litertlm.MessageCallback
import com.google.ai.edge.litertlm.SamplerConfig
import org.catetech.phosphor.u.data.ModelFile
import org.catetech.phosphor.u.data.Msg
import org.catetech.phosphor.u.data.Settings
import java.util.concurrent.CountDownLatch

/** Google's LiteRT-LM: .litertlm models (Gemma and the others Google converts), on the
 *  phone's GPU or CPU. Faster than llama.cpp on the GPU, but only for those files. The
 *  conversation is kept between turns of the same chat, so a turn reads only the new
 *  message. */
class LiteRtEngine : ChatEngine {
    override val name = "LiteRT-LM"
    private var engine: Engine? = null
    private var backendName = ""
    private var modelName = ""
    private var context = 4096
    private var conv: Conversation? = null
    private var convKey = ""  // chat id, system prompt and settings the conversation was made with
    private var convLen = 0   // how many of the chat's messages it already holds
    @Volatile private var stopping = false

    override fun load(model: ModelFile, settings: Settings, cacheDir: String): String? {
        unload()
        context = settings.context
        val tries = if (settings.liteRtBackend == "gpu") listOf("GPU", "CPU") else listOf("CPU")
        var last = ""
        for (b in tries) {
            try {
                val backend = if (b == "GPU") Backend.GPU() else Backend.CPU()
                val e = Engine(EngineConfig(modelPath = model.path, backend = backend,
                                            maxNumTokens = settings.context, cacheDir = cacheDir))
                e.initialize()
                engine = e
                backendName = b
                modelName = model.name
                return null
            } catch (t: Throwable) {
                last = t.message ?: t.toString()
            }
        }
        return "LiteRT-LM couldn't load it: $last"
    }

    override fun describe() = if (engine != null) "$modelName · LiteRT-LM on the $backendName · ctx $context" else ""
    override fun thinks() = false  // Gemma-style models answer straight; <think> tags are split if they come

    override fun generate(chatId: String, system: String, history: List<Msg>, opts: GenOptions,
                          onPiece: (String, String) -> Unit): GenResult {
        val e = engine ?: return GenResult("error", error = "No model is loaded.")
        val fit = fitHistory(history, system, context, opts.maxTokens)
        val question = fit.lastOrNull()?.takeIf { it.role == "user" }
            ?: return GenResult("error", error = "Nothing to answer.")
        val before = fit.dropLast(1)
        val key = "$chatId|${system.hashCode()}|${opts.temperature}|${opts.topP}"
        // same chat, and the conversation already holds everything before the question:
        // send only the question. Otherwise start it again from the history.
        if (conv == null || key != convKey || convLen != history.size - 1 || before.size != history.size - 1) {
            conv?.close()
            conv = e.createConversation(ConversationConfig(
                systemInstruction = if (system.isNotBlank()) Contents.of(system) else null,
                initialMessages = before.map {
                    if (it.role == "user") Message.user(it.content) else Message.model(it.content)
                },
                samplerConfig = SamplerConfig(topK = opts.topK, topP = opts.topP.toDouble(),
                                              temperature = opts.temperature.toDouble(), seed = 0)))
            convKey = key
        }
        val c = conv!!
        stopping = false
        val done = CountDownLatch(1)
        var error: String? = null
        var pieces = 0
        val split = ThinkSplitter(onPiece)
        val t0 = System.nanoTime()
        c.sendMessageAsync(question.content, object : MessageCallback {
            override fun onMessage(message: Message) {
                message.channels["thought"]?.takeIf { it.isNotEmpty() }?.let { onPiece("thought", it) }
                val text = message.contents.contents.filterIsInstance<Content.Text>().joinToString("") { it.text }
                if (text.isNotEmpty()) {
                    pieces++
                    split.feed(text)
                }
            }
            override fun onDone() { done.countDown() }
            override fun onError(throwable: Throwable) {
                if (!stopping) error = throwable.message ?: throwable.toString()
                done.countDown()
            }
        })
        done.await()
        split.flush()
        val secs = (System.nanoTime() - t0) / 1e9
        convLen = history.size + 1  // the question and the answer are in it now
        if (stopping) {
            conv?.close()  // a cut-off answer leaves it half-written: start again next time
            conv = null
        }
        return when {
            stopping -> GenResult("stopped", genTokens = pieces, genS = secs)
            error != null -> GenResult("error", error = "LiteRT-LM: $error").also { conv?.close(); conv = null }
            else -> GenResult("eos", genTokens = pieces, genS = secs)
        }
    }

    override fun stop() {
        stopping = true
        conv?.cancelProcess()
    }

    override fun unload() {
        runCatching { conv?.close() }
        conv = null
        runCatching { engine?.close() }
        engine = null
    }
}
