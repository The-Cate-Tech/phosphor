// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.u.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import org.catetech.phosphor.u.Live
import org.catetech.phosphor.u.UState
import org.catetech.phosphor.u.UViewModel
import org.catetech.phosphor.u.data.Catalog
import org.catetech.phosphor.u.data.LEVELS
import org.catetech.phosphor.u.data.Msg
import org.catetech.phosphor.u.data.Persona
import org.catetech.phosphor.u.voice.VOICES

@Composable
fun App(vm: UViewModel) {
    val s by vm.state.collectAsState()
    Box(Modifier.fillMaxSize().background(Modern.bg).statusBarsPadding().navigationBarsPadding().imePadding()) {
        BackHandler(enabled = s.screen != "chats") { vm.go("chats") }
        when (s.screen) {
            "chat" -> ChatScreen(vm, s)
            "models" -> ModelsScreen(vm, s)
            "personas" -> PersonasScreen(vm, s)
            "settings" -> SettingsScreen(vm, s)
            else -> ChatsScreen(vm, s)
        }
        s.notice?.let { msg ->
            LaunchedEffect(msg) { kotlinx.coroutines.delay(if (msg.length > 60) 5000L else 2500L); vm.dismissNotice() }
            Text(msg, color = Modern.text, fontSize = 14.sp, modifier = Modifier.align(Alignment.BottomCenter)
                .padding(bottom = 96.dp, start = 16.dp, end = 16.dp).clip(RoundedCornerShape(12.dp))
                .background(Modern.select).padding(horizontal = 16.dp, vertical = 10.dp))
        }
        s.lastCrash?.let { report ->
            val clip = androidx.compose.ui.platform.LocalClipboardManager.current
            AlertDialog(onDismissRequest = vm::dismissCrash, containerColor = Modern.face,
                title = { Text("Phosphor U stopped last time") },
                text = { Column {
                    Text("This is what went wrong. It stays on this phone; copy it into a bug " +
                         "report if you like.", color = Modern.label, fontSize = 13.sp)
                    Spacer(Modifier.height(8.dp))
                    Text(report.lineSequence().take(14).joinToString("\n"), color = Modern.dim,
                         fontSize = 11.sp, fontFamily = androidx.compose.ui.text.font.FontFamily.Monospace)
                } },
                confirmButton = { TextButton(onClick = {
                    clip.setText(androidx.compose.ui.text.AnnotatedString(report)); vm.dismissCrash()
                }) { Text("Copy") } },
                dismissButton = { TextButton(onClick = vm::dismissCrash) { Text("Close") } })
        }
        s.error?.let { msg ->
            AlertDialog(onDismissRequest = vm::dismissError, containerColor = Modern.face,
                confirmButton = { TextButton(onClick = vm::dismissError) { Text("OK") } },
                text = { Text(msg, color = Modern.text) })
        }
    }
}

// ---------------------------------------------------------------- shared pieces

@Composable
private fun TopBar(title: String, sub: String? = null, back: (() -> Unit)? = null,
                   actions: @Composable () -> Unit = {}) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        if (back != null) TextButton(onClick = back) { Text("‹", fontSize = 24.sp, color = Modern.label) }
        else Spacer(Modifier.width(8.dp))
        Column(Modifier.weight(1f)) {
            Text(title, color = Modern.text, fontSize = 20.sp, fontWeight = FontWeight.SemiBold,
                 maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (sub != null) Text(sub, color = Modern.dim, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        actions()
    }
    HorizontalDivider(color = Modern.edge)
}

@Composable
private fun Chip(label: String, modifier: Modifier = Modifier, enabled: Boolean = true, active: Boolean = false,
                 onClick: () -> Unit) {
    Text(label, color = if (!enabled) Modern.disabled else if (active) Modern.accent else Modern.label,
         fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
         modifier = modifier.clip(RoundedCornerShape(14.dp)).background(if (active) Modern.select else Modern.face)
             .border(1.dp, if (active) Modern.accent else Modern.edge, RoundedCornerShape(14.dp))
             .clickable(enabled = enabled, onClick = onClick).padding(horizontal = 12.dp, vertical = 6.dp))
}

@Composable
fun fieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = Modern.accent, unfocusedBorderColor = Modern.edge,
    focusedContainerColor = Modern.input, unfocusedContainerColor = Modern.input,
    cursorColor = Modern.accent, focusedTextColor = Modern.text, unfocusedTextColor = Modern.text)

private fun gb(bytes: Long) = "%.1f GB".format(bytes / 1e9)

// ---------------------------------------------------------------- chats

@Composable
fun ChatsScreen(vm: UViewModel, s: UState) {
    var deleting by remember { mutableStateOf<org.catetech.phosphor.u.data.Chat?>(null) }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Phosphor U", color = Modern.text, fontSize = 22.sp, fontWeight = FontWeight.SemiBold)
                Text(when {
                    s.loading != null -> "loading ${s.loading}…"
                    s.loaded != null -> s.described.ifBlank { s.loaded.name }
                    else -> "no model loaded: Models below"
                }, color = if (s.loaded != null) Modern.dim else Modern.amber, fontSize = 13.sp, maxLines = 1,
                     overflow = TextOverflow.Ellipsis)
            }
        }
        Row(Modifier.padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Chip("⌬ Models") { vm.go("models") }
            Chip("☺ Personalities") { vm.go("personas") }
            Chip("⚙ Settings") { vm.go("settings") }
        }
        Spacer(Modifier.height(8.dp))
        HorizontalDivider(color = Modern.edge)
        LazyColumn(Modifier.weight(1f)) {
            if (s.models.isEmpty() && s.loaded == null) item { StarterCard(vm, s) }
            if (s.chats.isEmpty()) item {
                Text(if (s.models.isEmpty()) "Everything here runs on this phone, offline. Start with ⌬ Models: " +
                    "download one, or import a .gguf you already have."
                else "No chats yet. Everything stays on this phone.", color = Modern.dim, modifier = Modifier.padding(16.dp))
            }
            items(s.chats.distinctBy { it.id }, key = { it.id }) { c ->
                Column(Modifier.fillMaxWidth().pointerInput(c.id) {
                    detectTapGestures(onTap = { vm.open(c) }, onLongPress = { deleting = c })
                }.padding(horizontal = 16.dp, vertical = 12.dp)) {
                    Text(c.title, color = Modern.text, fontSize = 16.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(vm.persona(c.persona).name + " · " +
                         (c.messages.lastOrNull { it.role == "assistant" }?.content?.lineSequence()?.firstOrNull() ?: ""),
                         color = Modern.dim, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                HorizontalDivider(color = Modern.edge.copy(alpha = 0.5f))
            }
        }
        Button(onClick = { vm.newChat() }, modifier = Modifier.fillMaxWidth().padding(16.dp)) { Text("New chat") }
    }
    deleting?.let { c ->
        AlertDialog(onDismissRequest = { deleting = null }, containerColor = Modern.face,
            title = { Text("Delete \"${c.title}\"?") },
            confirmButton = { TextButton(onClick = { vm.deleteChat(c); deleting = null }) { Text("Delete", color = Modern.red) } },
            dismissButton = { TextButton(onClick = { deleting = null }) { Text("Cancel") } })
    }
}

/** The first start: one model to begin with, a tap away (too big to ship inside the APK). */
@Composable
private fun StarterCard(vm: UViewModel, s: UState) {
    val e = Catalog.starter
    val progress = s.downloads[e.file]
    Column(Modifier.fillMaxWidth().padding(16.dp).clip(RoundedCornerShape(16.dp)).background(Modern.face)
        .padding(16.dp)) {
        Text("Start with a model", color = Modern.text, fontSize = 17.sp, fontWeight = FontWeight.SemiBold)
        Text("${e.name}, ${e.approxGb} GB: ${e.about}", color = Modern.dim, fontSize = 13.sp,
             modifier = Modifier.padding(vertical = 6.dp))
        Text("Downloaded from Hugging Face once, checked, then everything runs on this phone. " +
             "Wi-Fi recommended.", color = Modern.dim, fontSize = 12.sp)
        Spacer(Modifier.height(10.dp))
        if (progress != null) {
            if (progress >= 0) LinearProgressIndicator({ progress }, Modifier.fillMaxWidth())
            else LinearProgressIndicator(Modifier.fillMaxWidth())
            TextButton(onClick = { vm.cancelDownload(e.file) }) { Text("Cancel") }
        } else Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = { vm.download(e) }) { Text("Download it") }
            TextButton(onClick = { vm.go("models") }) { Text("Other models") }
        }
    }
}

// ---------------------------------------------------------------- one chat

@Composable
fun ChatScreen(vm: UViewModel, s: UState) {
    val chat = s.chat ?: return
    val ctx = LocalContext.current
    var text by remember { mutableStateOf("") }
    var personaMenu by remember { mutableStateOf(false) }
    var thinkMenu by remember { mutableStateOf(false) }
    val list = rememberLazyListState()
    val persona = vm.persona(chat.persona)
    val level = chat.thinking.ifBlank { persona.thinking }
    val mic = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (!ok) vm.dismissError()
    }
    val count = chat.messages.size + (if (s.live != null) 1 else 0)
    LaunchedEffect(count, s.live?.answer?.length) { if (count > 0) list.scrollToItem(count - 1) }

    Column(Modifier.fillMaxSize()) {
        TopBar(chat.title, s.loaded?.name ?: "no model loaded", back = { vm.go("chats") }) {
            TextButton(onClick = { vm.newChat(chat.persona) }) { Text("＋", color = Modern.label, fontSize = 20.sp) }
        }
        LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = list, verticalArrangement = Arrangement.spacedBy(10.dp),
                   contentPadding = PaddingValues(12.dp)) {
            if (chat.messages.isEmpty() && s.live == null) item {
                Text("${persona.name}, on ${s.loaded?.name ?: "no model yet"}. Everything stays on this phone." +
                     (if (s.loaded == null) " Load a model under ⌬ Models first." else ""), color = Modern.dim)
            }
            items(chat.messages) { m -> if (m.role == "user") YouBubble(m.content) else AiBubble(m, null) }
            s.live?.let { live -> item { AiBubble(null, live) } }
        }
        Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Box {
                Chip("☺ ${persona.name}") { personaMenu = true }
                DropdownMenu(personaMenu, { personaMenu = false }) {
                    s.personas.forEach { p ->
                        DropdownMenuItem(text = { Text(p.name) }, onClick = { vm.setPersona(p.id); personaMenu = false })
                    }
                }
            }
            Spacer(Modifier.width(8.dp))
            Box {
                Chip("Thinking: " + if (s.thinks) level.replaceFirstChar { it.uppercase() } else "n/a",
                     enabled = s.thinks) { thinkMenu = true }
                DropdownMenu(thinkMenu, { thinkMenu = false }) {
                    LEVELS.forEach { lv ->
                        DropdownMenuItem(text = { Text(lv.replaceFirstChar { it.uppercase() }) },
                                         onClick = { vm.setThinking(lv); thinkMenu = false })
                    }
                    Text("Off switches thinking off where the model can (Qwen3). gpt-oss always thinks; " +
                         "Low, Medium and High set how much.", color = Modern.dim, fontSize = 12.sp,
                         modifier = Modifier.padding(12.dp).widthIn(max = 260.dp))
                }
            }
            Spacer(Modifier.weight(1f))
            Chip(if (s.settings.speak) "🔊" else "🔇", active = s.settings.speak) {
                if (s.settings.speak) vm.speaker.hush()
                vm.saveSettings(s.settings.copy(speak = !s.settings.speak))
            }
        }
        Row(Modifier.fillMaxWidth().padding(12.dp), verticalAlignment = Alignment.Bottom) {
            // hold to talk: Whisper listens while the button is held
            val listening = s.listening
            Text(if (listening) "●" else "🎙", fontSize = 20.sp, color = if (listening) Modern.red else Modern.text,
                 modifier = Modifier.padding(bottom = 6.dp).clip(CircleShape)
                     .background(if (listening) Modern.select else Modern.bg)
                     .border(1.dp, if (listening) Modern.red else Modern.edge, CircleShape)
                     .pointerInput(s.live == null) {
                         detectTapGestures(onPress = {
                             if (ContextCompat.checkSelfPermission(ctx, Manifest.permission.RECORD_AUDIO)
                                 != PackageManager.PERMISSION_GRANTED) {
                                 mic.launch(Manifest.permission.RECORD_AUDIO)
                                 return@detectTapGestures
                             }
                             vm.listen()
                             tryAwaitRelease()
                             vm.stopListening()
                         })
                     }.padding(10.dp))
            Spacer(Modifier.width(8.dp))
            OutlinedTextField(text, { text = it }, Modifier.weight(1f), maxLines = 6, colors = fieldColors(),
                placeholder = { Text(when {
                    s.listening -> "Listening… let go to send"
                    s.transcribing -> "Writing down what you said…"
                    else -> "Message"
                }, color = Modern.dim) }, shape = RoundedCornerShape(20.dp))
            Spacer(Modifier.width(8.dp))
            if (s.live != null) {
                Button(onClick = vm::stop, shape = CircleShape, colors = ButtonDefaults.buttonColors(
                    containerColor = Modern.face, contentColor = Modern.red)) { Text("■") }
            } else {
                Button(onClick = { vm.send(text); text = "" }, shape = CircleShape,
                       enabled = text.isNotBlank() && s.loaded != null && s.loading == null) { Text("↑") }
            }
        }
    }
}

@Composable
private fun YouBubble(text: String) {
    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterEnd) {
        SelectionContainer {
            Text(text, color = Modern.text, fontSize = 16.sp, modifier = Modifier.widthIn(max = 320.dp)
                .clip(RoundedCornerShape(18.dp)).background(Modern.select).padding(horizontal = 14.dp, vertical = 10.dp))
        }
    }
}

@Composable
private fun AiBubble(m: Msg?, live: Live?) {
    val thought = m?.thought ?: live?.thought ?: ""
    val answer = m?.content ?: live?.answer ?: ""
    var open by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth(0.94f).clip(RoundedCornerShape(18.dp)).background(Modern.face).padding(14.dp)) {
        if (thought.isNotBlank()) {
            val words = thought.split(Regex("\\s+")).count { it.isNotBlank() }
            Text((if (open) "▾ " else "▸ ") + (if (live != null && answer.isEmpty()) "Thinking… " else "Thought ") +
                 "($words words)", color = Modern.dim, fontSize = 13.sp, modifier = Modifier.clickable { open = !open })
            if (open) SelectionContainer {
                Text(thought, color = Modern.dim, fontSize = 13.sp, modifier = Modifier.padding(vertical = 6.dp))
            }
        }
        if (answer.isNotEmpty()) SelectionContainer { Text(answer, color = Modern.text, fontSize = 16.sp) }
        else if (live != null && thought.isBlank()) Text(live.status.ifBlank { "…" }, color = Modern.dim, fontSize = 14.sp)
        if (m != null && (m.stats.isNotBlank() || m.stopped)) {
            Text(listOfNotNull(m.stats.ifBlank { null }, if (m.stopped) "stopped" else null).joinToString(" · "),
                 color = Modern.disabled, fontSize = 11.sp, modifier = Modifier.padding(top = 6.dp))
        }
    }
}

// ---------------------------------------------------------------- models

@Composable
fun ModelsScreen(vm: UViewModel, s: UState) {
    val ctx = LocalContext.current
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri != null) vm.import(uri)
    }
    Column(Modifier.fillMaxSize()) {
        TopBar("Models", "on this phone · one loaded at a time", back = { vm.go("chats") })
        LazyColumn(Modifier.weight(1f), contentPadding = PaddingValues(16.dp)) {
            item { Text("On this phone", color = Modern.text, fontSize = 15.sp, fontWeight = FontWeight.SemiBold) }
            if (s.models.isEmpty()) item {
                Text("None yet. Download one below, or import a .gguf or .litertlm you already have.",
                     color = Modern.dim, fontSize = 13.sp, modifier = Modifier.padding(vertical = 8.dp))
            }
            items(s.models, key = { "have:" + it.id }) { m ->
                var menu by remember { mutableStateOf(false) }
                Row(Modifier.fillMaxWidth().clickable(enabled = s.loading == null && s.loaded?.id != m.id) { vm.load(m) }
                    .padding(vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(m.name, color = Modern.text, fontSize = 15.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text("${gb(m.bytes)} · ${if (m.kind == "gguf") "llama.cpp (CPU)" else "LiteRT-LM (${s.settings.liteRtBackend.uppercase()})"}",
                             color = Modern.dim, fontSize = 12.sp)
                    }
                    when {
                        s.loading == m.name -> Text("loading…", color = Modern.amber, fontSize = 12.sp)
                        s.loaded?.id == m.id -> Text("loaded", color = Modern.green, fontSize = 12.sp)
                    }
                    Box {
                        TextButton(onClick = { menu = true }) { Text("⋮", color = Modern.label) }
                        DropdownMenu(menu, { menu = false }) {
                            if (s.loaded?.id == m.id) DropdownMenuItem(text = { Text("Unload (free the memory)") },
                                onClick = { vm.unload(); menu = false })
                            DropdownMenuItem(text = { Text("Delete from the phone", color = Modern.red) },
                                onClick = { vm.deleteModel(m); menu = false })
                        }
                    }
                }
                HorizontalDivider(color = Modern.edge.copy(alpha = 0.5f))
            }
            item {
                Spacer(Modifier.height(8.dp))
                Button(onClick = { pick.launch(arrayOf("*/*")) }, enabled = s.importing == null,
                       modifier = Modifier.fillMaxWidth()) {
                    Text(if (s.importing != null) "Copying ${s.importing}…" else "Import a model file")
                }
                if (s.importing != null) LinearProgressIndicator(Modifier.fillMaxWidth().padding(top = 4.dp))
                Spacer(Modifier.height(20.dp))
                Text("Download", color = Modern.text, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                Text("From Hugging Face, only when you tap. Phosphor U makes no other connection.",
                     color = Modern.dim, fontSize = 12.sp)
            }
            items(Catalog.entries, key = { "get:" + it.file }) { e ->
                val have = s.models.any { it.id == e.file }
                val progress = s.downloads[e.file]
                Column(Modifier.fillMaxWidth().padding(vertical = 10.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(e.name, color = Modern.text, fontSize = 15.sp)
                            Text("${e.about} · ~${e.approxGb} GB", color = Modern.dim, fontSize = 12.sp)
                        }
                        when {
                            have -> Text("on the phone", color = Modern.green, fontSize = 12.sp)
                            progress != null -> TextButton(onClick = { vm.cancelDownload(e.file) }) { Text("Cancel") }
                            e.gated -> TextButton(onClick = {
                                ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(e.page)))
                            }) { Text("Open page") }
                            else -> TextButton(onClick = { vm.download(e) }) { Text("Download") }
                        }
                    }
                    if (progress != null) {
                        if (progress >= 0) LinearProgressIndicator({ progress }, Modifier.fillMaxWidth().padding(top = 4.dp))
                        else LinearProgressIndicator(Modifier.fillMaxWidth().padding(top = 4.dp))
                    }
                }
                HorizontalDivider(color = Modern.edge.copy(alpha = 0.5f))
            }
            item {
                Text("Gated models: Hugging Face asks you to accept the licence while signed in. Download it " +
                     "in your browser, then Import it here. Phosphor never signs in for you.",
                     color = Modern.dim, fontSize = 12.sp, modifier = Modifier.padding(top = 12.dp))
            }
        }
    }
}

// ---------------------------------------------------------------- personalities

@Composable
fun PersonasScreen(vm: UViewModel, s: UState) {
    var editing by remember { mutableStateOf<Persona?>(null) }
    Column(Modifier.fillMaxSize()) {
        TopBar("Personalities", "who the model is in a chat", back = { vm.go("chats") })
        LazyColumn(Modifier.weight(1f)) {
            items(s.personas.distinctBy { it.id }, key = { it.id }) { p ->
                Column(Modifier.fillMaxWidth().clickable { editing = p }.padding(horizontal = 16.dp, vertical = 12.dp)) {
                    Text(p.name + if (p.builtIn) "" else "  ·  yours", color = Modern.text, fontSize = 16.sp)
                    Text(p.prompt.ifBlank { "No instructions: the model as it is." }, color = Modern.dim, fontSize = 13.sp,
                         maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
                HorizontalDivider(color = Modern.edge.copy(alpha = 0.5f))
            }
        }
        Button(onClick = {
            editing = Persona(id = "p" + System.currentTimeMillis().toString(36), name = "", prompt = "")
        }, modifier = Modifier.fillMaxWidth().padding(16.dp)) { Text("New personality") }
    }
    editing?.let { p -> PersonaEditor(p, onSave = { vm.savePersona(it); editing = null },
        onDelete = if (p.builtIn || s.personas.none { it.id == p.id }) null else ({ vm.deletePersona(p.id); editing = null }),
        onClose = { editing = null }) }
}

@Composable
private fun PersonaEditor(p: Persona, onSave: (Persona) -> Unit, onDelete: (() -> Unit)?, onClose: () -> Unit) {
    // a built-in one is saved as your own copy, so the original stays
    var name by remember { mutableStateOf(if (p.builtIn) "${p.name} (mine)" else p.name) }
    var prompt by remember { mutableStateOf(p.prompt) }
    var temp by remember { mutableStateOf(p.temperature) }
    var thinking by remember { mutableStateOf(p.thinking) }
    var voice by remember { mutableStateOf(p.voice) }
    var length by remember { mutableStateOf(p.maxTokens.toFloat()) }
    AlertDialog(onDismissRequest = onClose, containerColor = Modern.face,
        title = { Text(if (p.builtIn) "Copy ${p.name}" else if (p.name.isBlank()) "New personality" else p.name) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                OutlinedTextField(name, { name = it }, label = { Text("Name") }, singleLine = true, colors = fieldColors(),
                                  modifier = Modifier.fillMaxWidth())
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(prompt, { prompt = it }, label = { Text("Who they are, how they talk") },
                                  minLines = 4, maxLines = 10, colors = fieldColors(), modifier = Modifier.fillMaxWidth())
                Text("Temperature ${"%.1f".format(temp)}: low is steady, high is surprising", color = Modern.dim, fontSize = 12.sp,
                     modifier = Modifier.padding(top = 10.dp))
                Slider(temp, { temp = (it * 10).toInt() / 10f }, valueRange = 0f..1.5f)
                Text("Longest answer: ${length.toInt()} tokens", color = Modern.dim, fontSize = 12.sp)
                Slider(length, { length = (it / 100).toInt() * 100f }, valueRange = 200f..4000f)
                Text("Thinking", color = Modern.dim, fontSize = 12.sp)
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    LEVELS.forEach { lv -> Chip(lv, active = thinking == lv) { thinking = lv } }
                }
                Text("Voice", color = Modern.dim, fontSize = 12.sp, modifier = Modifier.padding(top = 10.dp))
                var voiceMenu by remember { mutableStateOf(false) }
                Box {
                    Chip(VOICES.getOrElse(voice) { VOICES[0] }) { voiceMenu = true }
                    DropdownMenu(voiceMenu, { voiceMenu = false }) {
                        VOICES.forEachIndexed { i, v -> DropdownMenuItem(text = { Text(v) }, onClick = { voice = i; voiceMenu = false }) }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(enabled = name.isNotBlank(), onClick = {
                onSave(p.copy(id = if (p.builtIn) "p" + System.currentTimeMillis().toString(36) else p.id,
                              name = name.trim(), prompt = prompt.trim(), temperature = temp, thinking = thinking,
                              voice = voice, maxTokens = length.toInt(), builtIn = false))
            }) { Text("Save") }
        },
        dismissButton = {
            Row {
                if (onDelete != null) TextButton(onClick = onDelete) { Text("Delete", color = Modern.red) }
                TextButton(onClick = onClose) { Text("Cancel") }
            }
        })
}

// ---------------------------------------------------------------- settings

@Composable
fun SettingsScreen(vm: UViewModel, s: UState) {
    val st = s.settings
    Column(Modifier.fillMaxSize()) {
        TopBar("Settings", back = { vm.go("chats") })
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(16.dp)) {
            Text("Context: ${st.context} tokens", color = Modern.text)
            Text("How much of the conversation the model holds. More takes more memory; a model " +
                 "reloads to use a new value.", color = Modern.dim, fontSize = 12.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(vertical = 8.dp)) {
                listOf(2048, 4096, 8192, 16384).forEach { n ->
                    Chip("${n / 1024}K", active = st.context == n) { vm.saveSettings(st.copy(context = n)) }
                }
            }
            Text("CPU threads: ${if (st.threads == 0) "automatic" else st.threads}", color = Modern.text,
                 modifier = Modifier.padding(top = 12.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(vertical = 8.dp)) {
                listOf(0, 2, 4, 6, 8).forEach { n ->
                    Chip(if (n == 0) "auto" else "$n", active = st.threads == n) { vm.saveSettings(st.copy(threads = n)) }
                }
            }
            Text("LiteRT-LM runs on", color = Modern.text, modifier = Modifier.padding(top = 12.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(vertical = 8.dp)) {
                Chip("GPU", active = st.liteRtBackend == "gpu") { vm.saveSettings(st.copy(liteRtBackend = "gpu")) }
                Chip("CPU", active = st.liteRtBackend == "cpu") { vm.saveSettings(st.copy(liteRtBackend = "cpu")) }
            }
            Text("The GPU falls back to the CPU by itself when it can't run a model. Tensor's TPU " +
                 "isn't open to apps outside Google's list yet.", color = Modern.dim, fontSize = 12.sp)
            Row(Modifier.fillMaxWidth().padding(top = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("Read answers out loud (Kokoro)", color = Modern.text, modifier = Modifier.weight(1f))
                Switch(st.speak, { vm.saveSettings(st.copy(speak = it)) })
            }
            Text("Speed ${"%.1f".format(st.speed)}×", color = Modern.dim, fontSize = 12.sp)
            Slider(st.speed, { vm.saveSettings(st.copy(speed = (it * 10).toInt() / 10f)) }, valueRange = 0.6f..1.6f)
            TextButton(onClick = { vm.speaker.say("This is Phosphor U, speaking from your phone.", 0) }) {
                Text("Test the voice")
            }
            if (s.loaded != null) {
                Text("Loaded: ${s.described}", color = Modern.dim, fontSize = 12.sp, modifier = Modifier.padding(top = 16.dp))
                TextButton(onClick = { s.loaded.let { vm.load(it) } }) { Text("Reload with these settings") }
            }
            var licences by remember { mutableStateOf(false) }
            Text("Phosphor U ${org.catetech.phosphor.u.BuildConfig.VERSION_NAME} by Cate-Tech · free software, " +
                 "GPL-3.0-or-later. Built on llama.cpp (MIT), LiteRT-LM (Apache-2.0), sherpa-onnx (Apache-2.0), " +
                 "Whisper (MIT) and Kokoro (Apache-2.0). Nothing you say or type leaves this phone.",
                 color = Modern.dim, fontSize = 12.sp, modifier = Modifier.padding(top = 24.dp))
            TextButton(onClick = { licences = true }) { Text("Licences and source") }
            if (licences) LicencesScreen { licences = false }
        }
    }
}
