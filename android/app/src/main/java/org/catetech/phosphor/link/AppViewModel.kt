// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link

import android.app.Application
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.catetech.phosphor.link.data.CharacterInfo
import org.catetech.phosphor.link.data.Chat
import org.catetech.phosphor.link.data.ChatSummary
import org.catetech.phosphor.link.data.LinkApi
import org.catetech.phosphor.link.data.Message
import org.catetech.phosphor.link.data.ModelEntry
import org.catetech.phosphor.link.data.Pairing
import org.catetech.phosphor.link.data.Picture
import org.catetech.phosphor.link.data.Status
import org.catetech.phosphor.link.data.ToolStep
import org.catetech.phosphor.link.data.TokenStore

/** The answer being written right now, built from the events as they arrive. */
data class Live(val thought: String = "", val answer: String = "",
                val tools: List<ToolStep> = emptyList(), val running: String? = null,
                val pictures: List<Picture> = emptyList(), val notes: List<String> = emptyList())

data class UiState(
    val pairing: Pairing? = null,
    val status: Status? = null,
    val online: Boolean = false,
    val chats: List<ChatSummary> = emptyList(),
    val chat: Chat? = null,
    val live: Live? = null,           // set while an answer is streaming
    val sending: Boolean = false,
    val thinking: String = "medium",
    val models: List<ModelEntry> = emptyList(),
    val loadingModel: String? = null,
    val error: String? = null,
    val characters: List<CharacterInfo> = emptyList(),
    val remembering: Boolean = false,
    val notice: String? = null,       // a short note that goes away (saved, updated)
    val pictureMode: Boolean = false, // 🖼: the next message is a picture to draw
    val lastCrash: String? = null,    // what went wrong the last time the app stopped
    val offlineWhy: String? = null,   // why the last status check failed (shown quietly)
)

class AppViewModel(app: Application) : AndroidViewModel(app) {
    private val store = TokenStore(app)
    private val _state = MutableStateFlow(UiState(pairing = store.load()))
    val state: StateFlow<UiState> = _state
    private var api: LinkApi? = _state.value.pairing?.let { LinkApi(it) }
    private var poller: Job? = null
    private val pictures = HashMap<String, Bitmap>()

    init {
        _state.update { it.copy(lastCrash = CrashLog.take(getApplication())) }
        if (api != null) start()
    }

    fun dismissCrash() = _state.update { it.copy(lastCrash = null) }

    /** 🖼: draw the next message as a picture on the computer, or say why it can't. */
    fun togglePicture() {
        val st = _state.value.status
        if (!_state.value.pictureMode && st != null && !st.pictures) {
            _state.update { it.copy(notice = "No pictures right now: " +
                st.pictures_note.ifBlank { "the computer has no picture engine set up" }) }
            return
        }
        _state.update { it.copy(pictureMode = !it.pictureMode) }
    }

    fun exportName(fountain: Boolean = false): String {
        val t = _state.value.chat?.title ?: "chat"
        return t.replace(Regex("[^A-Za-z0-9._-]+"), "-").trim('-').take(60).ifBlank { "chat" } +
            if (fountain) ".fountain" else ".md"
    }

    // ------------------------------------------------------------ pairing
    fun pair(code: String): String? {
        val p = try { Pairing.parse(code) } catch (e: IllegalArgumentException) {
            return e.message
        }
        store.save(p)
        api = LinkApi(p)
        _state.update { UiState(pairing = p) }
        start()
        return null
    }

    /** Pairing with the computer's name and the short code; the answer (null when it
     *  worked, else what went wrong) comes back on the main thread. */
    fun pairWithCode(computer: String, code: String, done: (String?) -> Unit) {
        viewModelScope.launch {
            val result = withContext(Dispatchers.IO) {
                try { Result.success(org.catetech.phosphor.link.data.ShortCode.pair(computer, code)) }
                catch (e: Exception) { Result.failure(e) }
            }
            result.onSuccess { p ->
                store.save(p)
                api = LinkApi(p)
                _state.update { UiState(pairing = p) }
                start()
                done(null)
            }.onFailure { done(it.message ?: "That didn't work.") }
        }
    }

    fun unpair() {
        poller?.cancel()
        store.forget()
        api = null
        pictures.clear()
        _state.value = UiState()
    }

    /** On screen or not (MainActivity's onStart/onStop): no polling in the background. */
    private val visible = MutableStateFlow(true)
    fun setVisible(on: Boolean) { visible.value = on }

    private fun start() {
        poller?.cancel()
        poller = viewModelScope.launch {
            refreshChats()
            var wasOnline = true
            while (isActive) {
                visible.first { it }  // waits while the app is in the background
                // the status check is quiet: being offline shows as a line, not a dialog
                // every few seconds (0.18.2)
                var why: String? = null
                val st = withContext(Dispatchers.IO) {
                    try { api?.status() } catch (e: Exception) { why = e.message ?: e.toString(); null }
                }
                _state.update { it.copy(status = st ?: it.status, online = st != null,
                                        offlineWhy = if (st != null) null else why) }
                if (st != null && !wasOnline) refreshChats()  // back: catch up
                wasOnline = st != null
                delay(when { st?.loading == true -> 2000L; st == null -> 4000L; else -> 6000L })
            }
        }
    }

    fun dismissError() = _state.update { it.copy(error = null) }

    fun explainOffline() = _state.update { it.copy(error = it.offlineWhy ?: "Checking again…") }

    private suspend fun <T> io(block: () -> T): T? = withContext(Dispatchers.IO) {
        try { block() } catch (e: Exception) {
            _state.update { it.copy(error = e.message ?: e.toString()) }
            null
        }
    }

    // ------------------------------------------------------------ chats
    fun refreshChats() = viewModelScope.launch {
        io { api?.chats() }?.let { list -> _state.update { it.copy(chats = list) } }
    }

    fun newChat(character: String? = null) = viewModelScope.launch {
        io { api?.newChat(character) }?.let { c ->
            _state.update { it.copy(chat = c, live = null, thinking = c.thinking.ifBlank { it.thinking }) }
            refreshChats()
        }
    }

    fun refreshCharacters() = viewModelScope.launch {
        io { api?.characters() }?.let { list -> _state.update { it.copy(characters = list) } }
    }

    fun dismissNotice() = _state.update { it.copy(notice = null) }

    /** The model writes this chat's story so far; the chat is read back with it. */
    fun remember() {
        val id = _state.value.chat?.id ?: return
        if (_state.value.remembering || _state.value.sending) return
        _state.update { it.copy(remembering = true) }
        viewModelScope.launch {
            val note = io { api?.remember(id) }
            val fresh = io { api?.chat(id) }
            _state.update { s -> s.copy(remembering = false,
                chat = if (fresh != null && s.chat?.id == id) fresh else s.chat,
                notice = if (note != null) "The story so far is updated." else s.notice) }
        }
    }

    /** The chat as a Markdown file, written where the person chose (Android's picker). */
    /** fountain: the script as a Fountain screenplay (screenplay apps lay it out). */
    fun export(fountain: Boolean = false, write: (String) -> Unit) {
        val id = _state.value.chat?.id ?: return
        viewModelScope.launch {
            val text = io { api?.export(id, fountain) } ?: return@launch
            val ok = withContext(Dispatchers.IO) {
                try { write(text); true } catch (e: Exception) {
                    _state.update { it.copy(error = "Couldn't save it: ${e.message}") }; false
                }
            }
            if (ok) _state.update { it.copy(notice = "Saved.") }
        }
    }

    fun openChat(id: String) = viewModelScope.launch {
        io { api?.chat(id) }?.let { c ->
            _state.update { it.copy(chat = c, thinking = c.thinking.ifBlank { it.thinking }) }
            if (c.answering) followUntilDone(id)
        }
    }

    fun closeChat() {
        _state.update { it.copy(chat = null, live = null) }
        refreshChats()
    }

    fun rename(id: String, title: String) = viewModelScope.launch {
        io { api?.rename(id, title) }?.let { c ->
            _state.update { s -> s.copy(chat = if (s.chat?.id == id) c else s.chat) }
            refreshChats()
        }
    }

    fun delete(id: String) = viewModelScope.launch {
        io { api?.delete(id) }
        _state.update { s -> s.copy(chat = if (s.chat?.id == id) null else s.chat) }
        refreshChats()
    }

    fun setThinking(level: String) = _state.update { it.copy(thinking = level) }

    /** The app left while an answer was being written: look again until it's done. */
    private fun followUntilDone(id: String) = viewModelScope.launch {
        _state.update { it.copy(sending = true, live = Live(running = "answering")) }
        while (isActive) {
            delay(3000)
            val c = io { api?.chat(id) } ?: break
            if (_state.value.chat?.id != id) break
            if (!c.answering) {
                _state.update { it.copy(chat = c, sending = false, live = null) }
                return@launch
            }
        }
        _state.update { it.copy(sending = false, live = null) }
    }

    fun send(text: String) {
        val chat = _state.value.chat ?: return
        val q = text.trim()
        if (q.isEmpty() || _state.value.sending) return
        val level = _state.value.thinking
        // 🖼 on, or "/image ..." typed as on the desktop: the computer draws it
        val typed = Regex("^/(image|draw|picture)\\s+(.+)$", setOf(RegexOption.IGNORE_CASE,
            RegexOption.DOT_MATCHES_ALL)).find(q)?.groupValues?.get(2)?.trim()
        val drawing = typed ?: q.takeIf { _state.value.pictureMode }
        val asked = Message(role = "user", content = if (drawing != null) "/image $drawing" else q)
        _state.update { it.copy(sending = true, pictureMode = false,
                                live = Live(running = if (drawing != null) "Drawing the picture on the computer…" else "thinking"),
                                chat = chat.copy(messages = chat.messages + asked)) }
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                try {
                    if (drawing != null) api?.picture(chat.id, drawing) { ev -> onEvent(ev) }
                    else api?.send(chat.id, q, level) { ev -> onEvent(ev) }
                } catch (e: Exception) {
                    _state.update { it.copy(error = e.message) }
                }
            }
            // whatever happened, the computer has the true story: read it back
            val fresh = io { api?.chat(chat.id) }
            _state.update { s ->
                s.copy(sending = false, live = null,
                       chat = if (fresh != null && s.chat?.id == chat.id) fresh else s.chat)
            }
            refreshChats()
        }
    }

    private fun onEvent(ev: org.catetech.phosphor.link.data.ChatEvent) {
        _state.update { s ->
            val l = s.live ?: Live()
            val live = when (ev.type) {
                "thought" -> l.copy(thought = l.thought + ev.text, running = null)
                "answer" -> l.copy(answer = l.answer + ev.text, running = null)
                "reset" -> l.copy(thought = l.thought + l.answer, answer = "")
                "tool" -> l.copy(tools = l.tools + ToolStep(ev.name, ev.args),
                                 running = ev.cue.ifBlank { "Using ${ev.name}…" })
                "tool_done" -> l.copy(running = null, tools = l.tools.toMutableList().also { t ->
                    val i = t.indexOfLast { it.name == ev.name && it.ok == null }
                    if (i >= 0) t[i] = t[i].copy(ok = ev.ok, result = ev.preview)
                })
                "picture" -> l.copy(pictures = l.pictures + Picture(ev.name, ev.url, ev.caption))
                "info" -> l.copy(notes = l.notes + ev.text)
                "state" -> if (ev.state == "searching") l else l.copy(running = l.running)
                "error" -> l.copy(notes = l.notes + ev.text.ifBlank { "Something went wrong." })
                else -> l
            }
            s.copy(live = live)
        }
    }

    fun stop() {
        val id = _state.value.chat?.id ?: return
        viewModelScope.launch { io { api?.stop(id) } }
    }

    // ------------------------------------------------------------ models
    fun refreshModels() = viewModelScope.launch {
        io { api?.models() }?.let { m -> _state.update { it.copy(models = m) } }
    }

    fun loadModel(id: String, picture: Boolean = false) = viewModelScope.launch {
        _state.update { it.copy(loadingModel = id) }
        val ok = io { api?.load(id); true } == true
        _state.update { it.copy(loadingModel = null,
            notice = if (ok && picture) "🖼 now draws with $id" else it.notice) }
        io { api?.status() }?.let { st -> _state.update { it.copy(status = st) } }
        refreshModels()
    }

    fun unloadModel() = viewModelScope.launch {
        _state.update { it.copy(loadingModel = "") }
        io { api?.unload() }
        _state.update { it.copy(loadingModel = null) }
        io { api?.status() }?.let { st -> _state.update { it.copy(status = st) } }
        refreshModels()
    }

    // ------------------------------------------------------------ pictures
    suspend fun picture(url: String): Bitmap? {
        pictures[url]?.let { return it }
        val bytes = withContext(Dispatchers.IO) {
            try { api?.media(url) } catch (_: Exception) { null }
        } ?: return null
        val bmp = withContext(Dispatchers.Default) {
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
        } ?: return null
        pictures[url] = bmp
        return bmp
    }
}
