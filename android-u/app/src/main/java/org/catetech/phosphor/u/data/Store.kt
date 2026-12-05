// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.u.data

import kotlinx.serialization.encodeToString
import java.io.File
import java.security.SecureRandom

/** Everything Phosphor U keeps, as JSON in the app's private storage: nothing leaves the
 *  phone, and Android's backup is off (AndroidManifest.xml). */
class Store(private val root: File) {
    private val chatsDir = File(root, "chats").apply { mkdirs() }
    val modelsDir = File(root, "models").apply { mkdirs() }
    private val lock = Any()

    private fun write(f: File, text: String) = synchronized(lock) {
        val tmp = File(f.parentFile, f.name + ".tmp")
        tmp.writeText(text)
        tmp.renameTo(f)
    }

    // -- chats
    fun chats(): List<Chat> = synchronized(lock) {
        chatsDir.listFiles { f -> f.name.endsWith(".json") }.orEmpty().mapNotNull {
            runCatching { json.decodeFromString<Chat>(it.readText()) }.getOrNull()
        }.sortedByDescending { it.updated }
    }

    fun chat(id: String): Chat? = synchronized(lock) {
        runCatching { json.decodeFromString<Chat>(File(chatsDir, "${safe(id)}.json").readText()) }.getOrNull()
    }

    fun save(chat: Chat) = write(File(chatsDir, "${safe(chat.id)}.json"),
                                 json.encodeToString(Chat.serializer(), chat))

    fun delete(chat: Chat) = synchronized(lock) { File(chatsDir, "${safe(chat.id)}.json").delete() }

    fun newId(): String {
        val b = ByteArray(8)
        SecureRandom().nextBytes(b)
        return b.joinToString("") { "%02x".format(it) }
    }

    // -- personalities: the built-in ones, then yours
    fun personas(): List<Persona> = Personas.builtIn + mine()

    private fun mine(): List<Persona> = synchronized(lock) {
        runCatching { json.decodeFromString<List<Persona>>(File(root, "personas.json").readText()) }
            .getOrDefault(emptyList())
    }

    fun savePersona(p: Persona) {
        val list = mine().filterNot { it.id == p.id } + p.copy(builtIn = false)
        write(File(root, "personas.json"), json.encodeToString(list))
    }

    fun deletePersona(id: String) {
        write(File(root, "personas.json"), json.encodeToString(mine().filterNot { it.id == id }))
    }

    // -- models on this phone
    fun models(): List<ModelFile> = synchronized(lock) {
        modelsDir.listFiles().orEmpty().filter { it.isFile && kindOf(it.name) != null }
            .map { ModelFile(it.name, it.name.substringBeforeLast('.'), it.absolutePath, kindOf(it.name)!!, it.length()) }
            .sortedBy { it.name.lowercase() }
    }

    // -- settings
    fun settings(): Settings = synchronized(lock) {
        runCatching { json.decodeFromString<Settings>(File(root, "settings.json").readText()) }
            .getOrDefault(Settings())
    }

    fun save(s: Settings) = write(File(root, "settings.json"), json.encodeToString(Settings.serializer(), s))

    companion object {
        fun kindOf(name: String): String? = when {
            name.endsWith(".gguf", true) -> "gguf"
            name.endsWith(".litertlm", true) || name.endsWith(".task", true) -> "litertlm"
            else -> null
        }
        private fun safe(id: String) = id.filter { it.isLetterOrDigit() }.take(32)
    }
}
