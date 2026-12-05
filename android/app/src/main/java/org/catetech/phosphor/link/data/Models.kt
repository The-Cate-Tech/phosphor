// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link.data

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject

/** The shapes docs/LINK-API.md describes. Unknown fields are ignored, so a newer
 *  Phosphor never breaks this app. */
val json = Json { ignoreUnknownKeys = true; explicitNulls = false; coerceInputValues = true }

@Serializable data class Status(
    val app: String = "", val version: String = "", val name: String = "Phosphor",
    val api: Int = 1, val loading: Boolean = false, val answering: String? = null,
    val model: LoadedModel = LoadedModel(), val thinking: Thinking = Thinking(),
    val tools: List<ToolInfo> = emptyList(), val pictures: Boolean = false,
    val pictures_note: String = "", val machine: String = "")

@Serializable data class LoadedModel(val id: String = "", val engine: String = "",
                                     val ready: Boolean = false, val context: Int = 0)

@Serializable data class Thinking(val can_think: Boolean = true,
                                  val can_turn_off: Boolean = true,
                                  val levels: Boolean = true, val note: String = "")

@Serializable data class ToolInfo(val name: String, val label: String = "")

@Serializable data class ModelEntry(
    val id: String, val engine: String = "", val loaded: Boolean = false,
    val size_gb: Double? = null, val params: String? = null, val quant: String? = null,
    val runs: Boolean = true, val note: String = "", val kind: String = "chat")

@Serializable data class ModelList(val data: List<ModelEntry> = emptyList())

@Serializable data class ChatSummary(
    val id: String, val title: String = "New chat", val updated: Double = 0.0,
    val model: String = "", val messages: Int = 0, val preview: String = "",
    val character: String = "")

/** A character card from the computer's library (0.18.0). */
@Serializable data class CharacterInfo(
    val id: String, val name: String, val mode: String = "roleplay",
    val mode_label: String = "", val you_play: String = "", val about: String = "")

@Serializable data class CharacterList(val data: List<CharacterInfo> = emptyList())

/** The chat's own copy of its card: the story so far is this chat's. */
@Serializable data class ChatCharacter(
    val name: String = "", val mode: String = "roleplay", val you_name: String = "",
    val memory: String = "", val scene: String = "")

@Serializable data class Remembered(val memory: String = "")

@Serializable data class ChatList(val data: List<ChatSummary> = emptyList())

@Serializable data class ToolStep(val name: String, val args: JsonObject? = null,
                                  val result: String? = null, val ok: Boolean? = null)

@Serializable data class Picture(val name: String = "", val url: String = "",
                                 val caption: String = "")

@Serializable data class Message(
    val role: String, val content: String = "", val thought: String = "",
    val tools: List<ToolStep> = emptyList(), val pictures: List<Picture> = emptyList(),
    val notes: List<String> = emptyList(), val model: String = "",
    val thinking: String = "", val stopped: Boolean = false, val error: Boolean = false,
    val time: Double = 0.0)

@Serializable data class Chat(
    val id: String, val title: String = "New chat", val thinking: String = "medium",
    val model: String = "", val answering: Boolean = false,
    val messages: List<Message> = emptyList(), val character: ChatCharacter? = null)

/** One server-sent event from POST /v1/chats/<id>/messages. */
@Serializable data class ChatEvent(
    val type: String, val text: String = "", val name: String = "",
    val args: JsonObject? = null, val cue: String = "", val ok: Boolean = true,
    val preview: String = "", val url: String = "", val caption: String = "",
    val state: String = "", val message: Message? = null, val model: String = "")

@Serializable data class ApiError(val error: ErrorBody? = null)
@Serializable data class ErrorBody(val message: String = "", val code: Int = 0)
