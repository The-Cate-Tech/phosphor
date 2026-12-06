// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.u

import android.app.Application
import android.net.Uri
import android.provider.OpenableColumns
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.catetech.phosphor.u.data.CatalogEntry
import org.catetech.phosphor.u.data.Chat
import org.catetech.phosphor.u.data.Downloader
import org.catetech.phosphor.u.data.ModelFile
import org.catetech.phosphor.u.data.Msg
import org.catetech.phosphor.u.data.Persona
import org.catetech.phosphor.u.data.Settings
import org.catetech.phosphor.u.data.Store
import org.catetech.phosphor.u.engine.ChatEngine
import org.catetech.phosphor.u.engine.GenOptions
import org.catetech.phosphor.u.engine.LiteRtEngine
import org.catetech.phosphor.u.engine.LlamaEngine
import org.catetech.phosphor.u.voice.Listener
import org.catetech.phosphor.u.voice.Speaker
import java.io.File
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/** The answer being written now. */
data class Live(val thought: String = "", val answer: String = "", val status: String = "")

data class UState(
    val screen: String = "chats",          // chats, chat, models, personas, settings
    val chats: List<Chat> = emptyList(),
    val chat: Chat? = null,
    val live: Live? = null,
    val personas: List<Persona> = emptyList(),
    val models: List<ModelFile> = emptyList(),
    val loaded: ModelFile? = null,
    val loading: String? = null,           // the model being loaded
    val described: String = "",
    val thinks: Boolean = false,
    val settings: Settings = Settings(),
    val downloads: Map<String, Float> = emptyMap(),  // file -> 0..1 (or -1 unknown)
    val importing: String? = null,
    val listening: Boolean = false,
    val transcribing: Boolean = false,
    val notice: String? = null,
    val error: String? = null,
    val lastCrash: String? = null,         // what went wrong the last time the app stopped
)

class UViewModel(app: Application) : AndroidViewModel(app) {
    private val store = Store(app.filesDir)
    private val _s = MutableStateFlow(UState())
    val state: StateFlow<UState> = _s
    // every engine call runs on this one thread: llama.cpp and LiteRT-LM are not
    // thread-safe, and the phone has one model in memory at a time
    private val worker = Executors.newSingleThreadExecutor { r -> Thread(r, "phosphor-u-engine") }
    private val engineDispatcher = worker.asCoroutineDispatcher()
    private var engine: ChatEngine? = null
    private val listener by lazy { Listener(app) }
    val speaker by lazy { Speaker(app) }
    private val cancelDownloads = HashMap<String, AtomicBoolean>()

    init {
        _s.update { it.copy(lastCrash = CrashLog.take(app)) }
        refresh()
        val s = store.settings()
        _s.update { it.copy(settings = s) }
        store.models().firstOrNull { it.id == s.model }?.let { load(it) }
    }

    private fun refresh() = _s.update {
        it.copy(chats = store.chats(), personas = store.personas(), models = store.models())
    }

    fun go(screen: String) = _s.update { it.copy(screen = screen) }
    fun dismissError() = _s.update { it.copy(error = null) }
    fun dismissCrash() = _s.update { it.copy(lastCrash = null) }
    fun dismissNotice() = _s.update { it.copy(notice = null) }
    private fun fail(msg: String) = _s.update { it.copy(error = msg) }

    // ------------------------------------------------------------ models
    fun load(m: ModelFile) {
        if (_s.value.loading != null || _s.value.live != null) return
        _s.update { it.copy(loading = m.name) }
        viewModelScope.launch {
            val err = withContext(engineDispatcher) {
                engine?.unload()
                val e: ChatEngine = if (m.kind == "gguf") LlamaEngine() else LiteRtEngine()
                engine = e
                try { e.load(m, _s.value.settings, getApplication<Application>().cacheDir.absolutePath) }
                catch (t: Throwable) { t.message ?: t.toString() }
            }
            if (err != null) {
                engine = null
                _s.update { it.copy(loading = null, loaded = null, described = "") }
                fail("${m.name} didn't load: $err")
                return@launch
            }
            val (desc, thinks) = withContext(engineDispatcher) { engine!!.describe() to engine!!.thinks() }
            saveSettings(_s.value.settings.copy(model = m.id))
            _s.update { it.copy(loading = null, loaded = m, described = desc, thinks = thinks) }
        }
    }

    fun unload() = viewModelScope.launch {
        if (_s.value.live != null) return@launch
        withContext(engineDispatcher) { engine?.unload(); engine = null }
        _s.update { it.copy(loaded = null, described = "", thinks = false) }
    }

    fun deleteModel(m: ModelFile) {
        if (_s.value.loaded?.id == m.id) unload()
        viewModelScope.launch(Dispatchers.IO) {
            File(m.path).delete()
            refresh()
        }
    }

    /** A model file picked from the phone (Android's file picker): copied into the app,
     *  where llama.cpp can map it straight from storage. */
    fun import(uri: Uri) {
        val cr = getApplication<Application>().contentResolver
        val name = cr.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
            if (it.moveToFirst()) it.getString(0) else null
        } ?: "model.gguf"
        if (Store.kindOf(name) == null) {
            fail("$name isn't a model Phosphor U can run: it takes .gguf (llama.cpp) and .litertlm (LiteRT-LM).")
            return
        }
        _s.update { it.copy(importing = name) }
        viewModelScope.launch(Dispatchers.IO) {
            val dest = File(store.modelsDir, name.replace(Regex("[^A-Za-z0-9._-]"), "_"))
            val part = File(dest.parentFile, dest.name + ".part")
            try {
                cr.openInputStream(uri)!!.use { i -> part.outputStream().use { i.copyTo(it, 1 shl 20) } }
                part.renameTo(dest)
                _s.update { it.copy(notice = "$name is on the phone now. Tap it to load.") }
            } catch (t: Throwable) {
                part.delete()
                fail("Couldn't copy $name: ${t.message}")
            }
            _s.update { it.copy(importing = null) }
            refresh()
        }
    }

    fun download(e: CatalogEntry) {
        if (e.file in _s.value.downloads) return
        val flag = AtomicBoolean(false)
        cancelDownloads[e.file] = flag
        _s.update { it.copy(downloads = it.downloads + (e.file to 0f)) }
        viewModelScope.launch(Dispatchers.IO) {
            try {
                Downloader.fetch(e.url, File(store.modelsDir, e.file), { done, total ->
                    _s.update { it.copy(downloads = it.downloads + (e.file to if (total > 0) done.toFloat() / total else -1f)) }
                }, { flag.get() }, e.sha256)
                _s.update { it.copy(notice = "${e.name} is downloaded. Tap it to load.") }
            } catch (t: Throwable) {
                if (!flag.get()) fail("${e.name} didn't download: ${t.message}")
            }
            _s.update { it.copy(downloads = it.downloads - e.file) }
            cancelDownloads.remove(e.file)
            refresh()
            // nothing loaded yet (the first start): load it, so the next tap is a chat
            if (_s.value.loaded == null && _s.value.loading == null) {
                _s.value.models.firstOrNull { it.id == e.file }?.let {
                    withContext(Dispatchers.Main) { load(it) }
                }
            }
        }
    }

    fun cancelDownload(file: String) { cancelDownloads[file]?.set(true) }

    // ------------------------------------------------------------ chats
    fun newChat(persona: String = _s.value.chat?.persona ?: "assistant") {
        val c = Chat(id = store.newId(), persona = persona)
        _s.update { it.copy(chat = c, screen = "chat", live = null) }
    }

    fun open(c: Chat) = _s.update { it.copy(chat = c, screen = "chat", live = null) }

    fun deleteChat(c: Chat) {
        store.delete(c)
        if (_s.value.chat?.id == c.id) _s.update { it.copy(chat = null, screen = "chats") }
        refresh()
    }

    fun setPersona(id: String) = updateChat { it.copy(persona = id) }
    fun setThinking(level: String) = updateChat { it.copy(thinking = level) }

    private inline fun updateChat(crossinline f: (Chat) -> Chat) {
        val c = _s.value.chat ?: return
        val n = f(c)
        if (n.messages.isNotEmpty()) store.save(n)
        _s.update { it.copy(chat = n) }
    }

    fun persona(id: String): Persona = _s.value.personas.firstOrNull { it.id == id } ?: _s.value.personas.first()

    fun send(text: String) {
        val q = text.trim()
        val c = _s.value.chat ?: return
        if (q.isEmpty() || _s.value.live != null) return
        val e = engine
        if (e == null || _s.value.loaded == null) {
            fail("No model is loaded. Pick one under Models.")
            return
        }
        speaker.hush()
        val p = persona(c.persona)
        val level = c.thinking.ifBlank { p.thinking }
        val asked = c.copy(messages = c.messages + Msg("user", q),
                           title = if (c.messages.isEmpty()) titleFrom(q) else c.title,
                           updated = System.currentTimeMillis())
        store.save(asked)
        _s.update { it.copy(chat = asked, live = Live(status = "reading…")) }
        val speak = _s.value.settings.speak
        viewModelScope.launch {
            val thought = StringBuilder()
            val answer = StringBuilder()
            val result = withContext(engineDispatcher) {
                try {
                    e.generate(asked.id, p.prompt, asked.messages,
                        GenOptions(p.temperature, p.topP, 40, p.maxTokens, level)) { kind, piece ->
                        if (kind == "thought") thought.append(piece) else {
                            answer.append(piece)
                            if (speak) speaker.feed(piece, p.voice)
                        }
                        _s.update { s -> s.copy(live = Live(thought.toString(), answer.toString())) }
                    }
                } catch (t: Throwable) {
                    org.catetech.phosphor.u.engine.GenResult("error", error = t.message ?: t.toString())
                }
            }
            if (speak) speaker.finish(p.voice)
            val stopped = result.stop == "stopped"
            val reply = Msg("assistant", answer.toString().trim(), thought.toString().trim(),
                            stats = result.summary(), stopped = stopped)
            val done = if (reply.content.isNotEmpty() || reply.thought.isNotEmpty())
                asked.copy(messages = asked.messages + reply, updated = System.currentTimeMillis()) else asked
            store.save(done)
            _s.update { it.copy(chat = if (it.chat?.id == done.id) done else it.chat, live = null) }
            if (result.error.isNotEmpty()) fail(result.error)
            refresh()
        }
    }

    fun stop() {
        engine?.stop()
        speaker.hush()
    }

    // ------------------------------------------------------------ voice
    fun listen() {
        if (_s.value.listening || _s.value.live != null) return
        speaker.hush()
        _s.update { it.copy(listening = true) }
        viewModelScope.launch(Dispatchers.Default) {
            val heard = try { listener.record() } catch (t: Throwable) {
                fail("The microphone didn't work: ${t.message}")
                ""
            }
            _s.update { it.copy(listening = false, transcribing = false) }
            if (heard.isNotBlank()) withContext(Dispatchers.Main) { send(heard) }
        }
    }

    fun stopListening() {
        _s.update { it.copy(transcribing = it.listening) }
        listener.stop()
    }

    // ------------------------------------------------------------ personalities, settings
    fun savePersona(p: Persona) {
        store.savePersona(p)
        refresh()
    }

    fun deletePersona(id: String) {
        store.deletePersona(id)
        refresh()
    }

    fun saveSettings(s: Settings) {
        store.save(s)
        speaker.speed = s.speed
        _s.update { it.copy(settings = s) }
    }

    override fun onCleared() {
        engine?.stop()
        worker.execute { engine?.unload() }
        worker.shutdown()
        listener.release()
        speaker.release()
    }

    companion object {
        fun titleFrom(text: String): String {
            val line = text.lineSequence().first().trim()
            return if (line.length <= 40) line else line.take(40).substringBeforeLast(' ') + "…"
        }
    }
}
