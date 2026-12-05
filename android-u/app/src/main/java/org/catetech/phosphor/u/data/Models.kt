// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.u.data

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

val json = Json { ignoreUnknownKeys = true; encodeDefaults = true; prettyPrint = false }

/** A personality: who the model is, and the dials that suit it. */
@Serializable data class Persona(
    val id: String, val name: String, val prompt: String,
    val temperature: Float = 0.7f, val topP: Float = 0.95f, val maxTokens: Int = 1024,
    val thinking: String = "medium",  // off, low, medium, high
    val voice: Int = 0,               // Kokoro speaker
    val builtIn: Boolean = false,
)

@Serializable data class Msg(
    val role: String, val content: String, val thought: String = "",
    val time: Long = System.currentTimeMillis(), val stats: String = "",
    val stopped: Boolean = false,
)

@Serializable data class Chat(
    val id: String, val title: String = "New chat", val persona: String = "assistant",
    val thinking: String = "", val messages: List<Msg> = emptyList(),
    val updated: Long = System.currentTimeMillis(),
)

/** A model file on this phone. kind: "gguf" (llama.cpp) or "litertlm" (LiteRT-LM). */
@Serializable data class ModelFile(
    val id: String, val name: String, val path: String, val kind: String, val bytes: Long,
)

@Serializable data class Settings(
    val model: String = "",             // ModelFile.id loaded last
    val context: Int = 4096,            // tokens; a phone's RAM goes fast
    val threads: Int = 0,               // 0: half the cores
    val liteRtBackend: String = "gpu",  // gpu or cpu
    val speak: Boolean = false,         // read answers out loud (Kokoro)
    val speed: Float = 1.0f,
)

val LEVELS = listOf("off", "low", "medium", "high")
