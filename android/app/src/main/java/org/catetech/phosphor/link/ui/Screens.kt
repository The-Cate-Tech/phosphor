// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link.ui

import android.graphics.Bitmap
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import org.catetech.phosphor.link.AppViewModel
import org.catetech.phosphor.link.Live
import org.catetech.phosphor.link.UiState
import org.catetech.phosphor.link.data.Message
import org.catetech.phosphor.link.data.Picture
import org.catetech.phosphor.link.data.ToolStep
import java.text.DateFormat
import java.util.Date

@Composable
fun App(vm: AppViewModel) {
    val s by vm.state.collectAsState()
    Box(Modifier.fillMaxSize().background(Modern.bg).statusBarsPadding().navigationBarsPadding()) {
        when {
            s.pairing == null -> PairScreen(vm)
            s.chat == null -> ChatListScreen(vm, s)
            else -> ChatScreen(vm, s)
        }
        s.notice?.let { msg ->
            LaunchedEffect(msg) { kotlinx.coroutines.delay(if (msg.length > 60) 6000L else 2500L); vm.dismissNotice() }
            Text(msg, color = Modern.text, fontSize = 14.sp, modifier = Modifier
                .align(Alignment.BottomCenter).padding(bottom = 96.dp)
                .clip(RoundedCornerShape(12.dp)).background(Modern.select)
                .padding(horizontal = 16.dp, vertical = 10.dp))
        }
        s.lastCrash?.let { report ->
            val clip = androidx.compose.ui.platform.LocalClipboardManager.current
            AlertDialog(onDismissRequest = vm::dismissCrash, containerColor = Modern.face,
                title = { Text("Phosphor Link stopped last time") },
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
            AlertDialog(onDismissRequest = vm::dismissError,
                confirmButton = { TextButton(onClick = vm::dismissError) { Text("OK") } },
                text = { Text(msg, color = Modern.text) }, containerColor = Modern.face)
        }
    }
}

// ---------------------------------------------------------------- pairing

@Composable
fun PairScreen(vm: AppViewModel) {
    var code by remember { mutableStateOf("") }
    var problem by remember { mutableStateOf<String?>(null) }
    var computer by remember { mutableStateOf("") }
    var short by remember { mutableStateOf("") }
    var pairing by remember { mutableStateOf(false) }
    val scan = rememberLauncherForActivityResult(ScanContract()) { r ->
        r.contents?.let { problem = vm.pair(it) }
    }
    Column(Modifier.fillMaxSize().padding(24.dp), verticalArrangement = Arrangement.Center) {
        Text("Phosphor Link", color = Modern.text, fontSize = 28.sp, fontWeight = FontWeight.SemiBold)
        Spacer(Modifier.height(8.dp))
        Text("Chat with the models on your own computer, over Tailscale. Your chats stay " +
             "on the computer; this phone keeps only the key to it.", color = Modern.label)
        Spacer(Modifier.height(24.dp))
        Text("On the computer, in Phosphor: /link on, then /link pair. Tailscale on, on both.", color = Modern.dim)
        Spacer(Modifier.height(16.dp))
        Button(onClick = {
            scan.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                .setBeepEnabled(false).setOrientationLocked(false)
                // light-on-dark codes too (Phosphor before 0.18.0 drew them that way)
                .addExtra(com.google.zxing.client.android.Intents.Scan.SCAN_TYPE,
                          com.google.zxing.client.android.Intents.Scan.MIXED_SCAN)
                .setPrompt("Point at the code Phosphor shows"))
        }, modifier = Modifier.fillMaxWidth()) { Text("Scan the code") }
        Spacer(Modifier.height(20.dp))
        Text("Or type the computer and the code /link pair shows", color = Modern.dim)
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(computer, { computer = it; problem = null }, Modifier.weight(1f),
                placeholder = { Text("computer (desktop)", color = Modern.dim) }, singleLine = true,
                colors = fieldColors())
            Spacer(Modifier.width(8.dp))
            OutlinedTextField(short, { short = it.uppercase(); problem = null }, Modifier.weight(1f),
                placeholder = { Text("code", color = Modern.dim) }, singleLine = true,
                colors = fieldColors())
        }
        Spacer(Modifier.height(8.dp))
        TextButton(onClick = {
            pairing = true
            vm.pairWithCode(computer, short) { pairing = false; problem = it }
        }, enabled = !pairing && computer.isNotBlank() && short.count { it.isLetterOrDigit() } >= 8) {
            Text(if (pairing) "Pairing…" else "Pair")
        }
        Spacer(Modifier.height(20.dp))
        Text("Or paste the whole code", color = Modern.dim)
        OutlinedTextField(code, { code = it; problem = null }, Modifier.fillMaxWidth(),
            placeholder = { Text("phosphor+link://100.…", color = Modern.dim) },
            singleLine = true, colors = fieldColors())
        Spacer(Modifier.height(8.dp))
        TextButton(onClick = { problem = vm.pair(code) }, enabled = code.isNotBlank()) {
            Text("Connect")
        }
        problem?.let { Text(it, color = Modern.red) }
    }
}

// ---------------------------------------------------------------- chat list

@OptIn(ExperimentalFoundationApi::class)
@Composable
fun ChatListScreen(vm: AppViewModel, s: UiState) {
    var menu by remember { mutableStateOf(false) }
    var renaming by remember { mutableStateOf<Pair<String, String>?>(null) }
    var deleting by remember { mutableStateOf<String?>(null) }
    var models by remember { mutableStateOf(false) }
    var picking by remember { mutableStateOf(false) }
    var licences by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { vm.refreshChats(); vm.refreshCharacters() }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(10.dp).clip(CircleShape)
                .background(if (s.online) Modern.green else Modern.disabled))
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(s.status?.name ?: s.pairing?.name ?: "Phosphor", color = Modern.text,
                     fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
                Text(statusLine(s), color = Modern.dim, fontSize = 13.sp, maxLines = 1,
                     overflow = TextOverflow.Ellipsis,
                     modifier = Modifier.clickable(enabled = s.offlineWhy != null) { vm.explainOffline() })
            }
            Box {
                TextButton(onClick = { menu = true }) { Text("⋮", fontSize = 22.sp, color = Modern.label) }
                DropdownMenu(menu, { menu = false }) {
                    DropdownMenuItem({ Text("Models") }, { menu = false; models = true; vm.refreshModels() })
                    DropdownMenuItem({ Text("Unpair this phone") }, { menu = false; vm.unpair() })
                    DropdownMenuItem({ Text("About & licences") }, { menu = false; licences = true })
                }
            }
        }
        if (licences) LicencesScreen { licences = false }
        HorizontalDivider(color = Modern.edge)
        if (s.chats.isEmpty()) {
            Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                Text("No chats yet.", color = Modern.dim)
            }
        } else {
            LazyColumn(Modifier.weight(1f)) {
                items(s.chats, key = { it.id }) { c ->
                    var open by remember { mutableStateOf(false) }
                    Box {
                        Column(Modifier.fillMaxWidth()
                            .combinedClickable(onClick = { vm.openChat(c.id) },
                                               onLongClick = { open = true })
                            .padding(horizontal = 16.dp, vertical = 12.dp)) {
                            Text(c.title, color = Modern.text, fontSize = 16.sp, maxLines = 1,
                                 overflow = TextOverflow.Ellipsis)
                            if (c.preview.isNotBlank()) Text(c.preview, color = Modern.dim,
                                fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(listOf(when_(c.updated), c.character.takeIf { it.isNotBlank() }
                                ?.let { "🎭 $it" } ?: "", c.model).filter { it.isNotBlank() }
                                .joinToString(" · "), color = Modern.disabled, fontSize = 12.sp)
                        }
                        DropdownMenu(open, { open = false }) {
                            DropdownMenuItem({ Text("Rename") }, { open = false; renaming = c.id to c.title })
                            DropdownMenuItem({ Text("Delete", color = Modern.red) }, { open = false; deleting = c.id })
                        }
                    }
                    HorizontalDivider(color = Modern.edge.copy(alpha = 0.5f))
                }
            }
        }
        Button(onClick = { if (s.characters.isEmpty()) vm.newChat() else picking = true },
               enabled = s.online, modifier = Modifier.fillMaxWidth().padding(16.dp)) { Text("New chat") }
    }
    renaming?.let { (id, title) ->
        var t by remember { mutableStateOf(title) }
        AlertDialog(onDismissRequest = { renaming = null }, containerColor = Modern.face,
            title = { Text("Rename") },
            text = { OutlinedTextField(t, { t = it }, singleLine = true, colors = fieldColors()) },
            confirmButton = { TextButton(onClick = { vm.rename(id, t); renaming = null }) { Text("Save") } },
            dismissButton = { TextButton(onClick = { renaming = null }) { Text("Cancel") } })
    }
    deleting?.let { id ->
        AlertDialog(onDismissRequest = { deleting = null }, containerColor = Modern.face,
            title = { Text("Delete this chat?") },
            text = { Text("It is deleted from the computer, with its pictures.", color = Modern.label) },
            confirmButton = { TextButton(onClick = { vm.delete(id); deleting = null }) { Text("Delete", color = Modern.red) } },
            dismissButton = { TextButton(onClick = { deleting = null }) { Text("Cancel") } })
    }
    if (models) ModelSheet(vm, s) { models = false }
    if (picking) CharacterSheet(s, onPick = { vm.newChat(it); picking = false }) { picking = false }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun CharacterSheet(s: UiState, onPick: (String?) -> Unit, onClose: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onClose, containerColor = Modern.panel) {
        Column(Modifier.padding(horizontal = 16.dp).padding(bottom = 24.dp)) {
            Text("New chat", color = Modern.text, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(8.dp))
            Row(Modifier.fillMaxWidth().clickable { onPick(null) }.padding(vertical = 12.dp)) {
                Text("Just chat", color = Modern.text, fontSize = 15.sp)
            }
            HorizontalDivider(color = Modern.edge)
            Text("Or with a character from ${s.status?.name ?: "the computer"}:",
                 color = Modern.dim, fontSize = 13.sp, modifier = Modifier.padding(top = 10.dp, bottom = 4.dp))
            LazyColumn(Modifier.weight(1f, fill = false)) {
                items(s.characters, key = { it.id }) { c ->
                    Column(Modifier.fillMaxWidth().clickable { onPick(c.id) }.padding(vertical = 10.dp)) {
                        Text("🎭 ${c.name}", color = Modern.text, fontSize = 15.sp)
                        Text(listOf(c.mode_label.ifBlank { c.mode },
                                    if (c.you_play.isNotBlank()) "you play ${c.you_play}" else "")
                                 .filter { it.isNotBlank() }.joinToString(" · "),
                             color = Modern.amber, fontSize = 12.sp)
                        if (c.about.isNotBlank()) Text(c.about, color = Modern.dim, fontSize = 12.sp,
                            maxLines = 2, overflow = TextOverflow.Ellipsis)
                    }
                    HorizontalDivider(color = Modern.edge.copy(alpha = 0.5f))
                }
            }
        }
    }
}

private fun statusLine(s: UiState): String {
    val offline = if (s.offlineWhy != null) "not reachable, retrying · tap for why"
                  else "not reachable: is Tailscale on?"
    val st = s.status ?: return if (s.online) "connecting…" else offline
    if (!s.online) return offline
    if (st.loading) return "loading a model…"
    return st.model.id.ifBlank { "no model loaded" }
}

private fun when_(t: Double): String =
    if (t <= 0) "" else DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT)
        .format(Date((t * 1000).toLong()))

// ---------------------------------------------------------------- one chat

private val LEVELS = listOf("off", "low", "medium", "high")

@Composable
fun ChatScreen(vm: AppViewModel, s: UiState) {
    val chat = s.chat ?: return
    var text by remember { mutableStateOf("") }
    var models by remember { mutableStateOf(false) }
    var thinkMenu by remember { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    var showMemory by remember { mutableStateOf(false) }
    val list = rememberLazyListState()
    val context = LocalContext.current
    val saveAs = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("text/markdown")) { uri ->
        if (uri != null) vm.export { text ->
            context.contentResolver.openOutputStream(uri)?.use { it.write(text.toByteArray()) }
                ?: error("the file couldn't be opened")
        }
    }
    val saveScript = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("text/plain")) { uri ->
        if (uri != null) vm.export(fountain = true) { text ->
            context.contentResolver.openOutputStream(uri)?.use { it.write(text.toByteArray()) }
                ?: error("the file couldn't be opened")
        }
    }
    BackHandler { vm.closeChat() }
    val count = chat.messages.size + (if (s.live != null) 1 else 0)
    LaunchedEffect(count, s.live?.answer?.length, s.live?.thought?.length) {
        if (count > 0) list.animateScrollToItem(count - 1)
    }
    val think = s.status?.thinking
    Column(Modifier.fillMaxSize().imePadding()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = { vm.closeChat() }) { Text("‹", fontSize = 26.sp, color = Modern.label) }
            Column(Modifier.weight(1f)) {
                Text(chat.title, color = Modern.text, fontSize = 17.sp, fontWeight = FontWeight.Medium,
                     maxLines = 1, overflow = TextOverflow.Ellipsis)
                chat.character?.let { c ->
                    Text("🎭 ${c.name} · " + (if (c.mode == "roleplay") "role-play" else if (c.mode == "cowrite") "co-write" else c.mode)
                         + (if (c.you_name.isNotBlank() && c.mode == "roleplay") " · you play ${c.you_name}" else ""),
                         color = Modern.amber, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
            Box {
                TextButton(onClick = { menu = true }) { Text("⋮", fontSize = 22.sp, color = Modern.label) }
                DropdownMenu(menu, { menu = false }) {
                    if (chat.character != null) {
                        DropdownMenuItem({ Text(if (s.remembering) "Updating the story so far…" else "Update the story so far") },
                            enabled = !s.remembering && !s.sending && chat.messages.size > 1,
                            onClick = { menu = false; vm.remember() })
                        DropdownMenuItem({ Text("The story so far") }, { menu = false; showMemory = true })
                    }
                    DropdownMenuItem({ Text("Save as a file (Markdown)") }, { menu = false; saveAs.launch(vm.exportName()) })
                    if (chat.character?.mode == "screenplay") DropdownMenuItem({ Text("Save as a screenplay (Fountain)") },
                        { menu = false; saveScript.launch(vm.exportName(fountain = true)) })
                }
            }
        }
        if (!s.online && s.pairing != null) Text("Not connected to ${s.pairing.name}. Retrying… (tap for why)",
            color = Modern.amber, fontSize = 12.sp,
            modifier = Modifier.fillMaxWidth().clickable { vm.explainOffline() }
                .padding(horizontal = 16.dp, vertical = 4.dp))
        if (s.remembering) Text("The model is writing the story so far…", color = Modern.dim, fontSize = 12.sp,
                                modifier = Modifier.padding(horizontal = 16.dp))
        HorizontalDivider(color = Modern.edge)
        LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = list,
                   verticalArrangement = Arrangement.spacedBy(10.dp),
                   contentPadding = androidx.compose.foundation.layout.PaddingValues(12.dp)) {
            if (chat.messages.isEmpty() && s.live == null) item {
                Text("Ask anything. It's answered by ${s.status?.model?.id?.ifBlank { null } ?: "the model on your computer"}" +
                     (if (s.status?.tools?.isNotEmpty() == true)
                         ", which can use " + s.status.tools.joinToString(", ") { it.label.ifBlank { it.name } }.lowercase()
                     else "") + ".", color = Modern.dim)
            }
            items(chat.messages) { m ->
                if (m.role == "user") YouBubble(m.content, chat.character?.you_name?.takeIf {
                    it.isNotBlank() && chat.character.mode == "roleplay" })
                else AiBubble(vm, m, null, chat.character?.name)
            }
            s.live?.let { live -> item { AiBubble(vm, null, live, chat.character?.name) } }
        }
        // the bar: model chip, thinking chip, input, send/stop
        Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Chip("⌬ " + (s.status?.model?.id?.ifBlank { "no model" } ?: "…"), Modifier.weight(1f, fill = false)) {
                models = true; vm.refreshModels()
            }
            Spacer(Modifier.width(8.dp))
            Box {
                val usable = think?.can_think != false
                Chip("Thinking: " + (if (!usable) "n/a" else s.thinking.replaceFirstChar { it.uppercase() }),
                     enabled = usable) { thinkMenu = true }
                DropdownMenu(thinkMenu, { thinkMenu = false }) {
                    LEVELS.forEach { lv ->
                        val ok = when {
                            think == null -> true
                            lv == "off" -> think.can_turn_off
                            lv == "medium" -> true
                            else -> think.levels
                        }
                        DropdownMenuItem(text = { Text(lv.replaceFirstChar { it.uppercase() },
                            color = if (ok) Modern.text else Modern.disabled) },
                            enabled = ok, onClick = { vm.setThinking(lv); thinkMenu = false })
                    }
                    think?.note?.takeIf { it.isNotBlank() }?.let {
                        Text(it, color = Modern.dim, fontSize = 12.sp,
                             modifier = Modifier.padding(12.dp).widthIn(max = 260.dp))
                    }
                }
            }
        }
        Row(Modifier.fillMaxWidth().padding(12.dp), verticalAlignment = Alignment.Bottom) {
            // 🖼: the next message is drawn by the computer's picture engine (CH6)
            val canDraw = s.status?.pictures == true
            Text("🖼", fontSize = 20.sp, modifier = Modifier.padding(bottom = 6.dp)
                .clip(CircleShape)
                .background(if (s.pictureMode) Modern.select else Modern.bg)
                .border(1.dp, if (s.pictureMode) Modern.accent else Modern.edge, CircleShape)
                .clickable(enabled = !s.sending, onClick = vm::togglePicture)
                .padding(10.dp)
                .then(if (canDraw || s.pictureMode) Modifier else Modifier.alpha(0.45f)))
            Spacer(Modifier.width(8.dp))
            OutlinedTextField(text, { text = it }, Modifier.weight(1f),
                placeholder = { Text(if (s.pictureMode) "Describe the picture" else "Message",
                                     color = Modern.dim) }, maxLines = 6,
                colors = fieldColors(), shape = RoundedCornerShape(20.dp))
            Spacer(Modifier.width(8.dp))
            if (s.sending) {
                Button(onClick = vm::stop, colors = ButtonDefaults.buttonColors(containerColor = Modern.face,
                       contentColor = Modern.red), shape = CircleShape) { Text("■") }
            } else {
                // a picture needs no chat model; a message needs one
                val ready = s.pictureMode || text.trimStart().startsWith("/image ", true) ||
                    s.status?.model?.ready != false
                Button(onClick = { vm.send(text); text = "" }, shape = CircleShape,
                       enabled = text.isNotBlank() && s.online && s.status?.loading != true && ready) {
                    Text(if (s.pictureMode) "🖼" else "↑") }
            }
        }
    }
    if (models) ModelSheet(vm, s) { models = false }
    if (showMemory) AlertDialog(onDismissRequest = { showMemory = false }, containerColor = Modern.face,
        title = { Text("The story so far") },
        text = { SelectionContainer { Text(chat.character?.memory?.ifBlank { null }
            ?: "Nothing yet. \"Update the story so far\" asks the model to write it.", color = Modern.label) } },
        confirmButton = { TextButton(onClick = { showMemory = false }) { Text("OK") } })
}

@Composable
private fun ModelRow(vm: AppViewModel, s: UiState, m: org.catetech.phosphor.link.data.ModelEntry) {
    Row(Modifier.fillMaxWidth()
        .clickable(enabled = m.runs && !m.loaded && s.loadingModel == null) { vm.loadModel(m.id, m.kind == "picture") }
        .padding(vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(m.id, color = if (m.runs) Modern.text else Modern.disabled, fontSize = 15.sp,
                 maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(listOfNotNull(m.params, m.quant, m.size_gb?.let { "%.1f GB".format(it) },
                               m.engine.ifBlank { null }.takeIf { m.kind != "picture" },
                               m.note.ifBlank { null })
                .joinToString(" · "), color = Modern.dim, fontSize = 12.sp, maxLines = 1,
                 overflow = TextOverflow.Ellipsis)
        }
        if (m.loaded) Text(if (m.kind == "picture") "chosen" else "loaded", color = Modern.green, fontSize = 12.sp)
    }
    HorizontalDivider(color = Modern.edge.copy(alpha = 0.5f))
}

@Composable
private fun Chip(label: String, modifier: Modifier = Modifier, enabled: Boolean = true, onClick: () -> Unit) {
    Text(label, color = if (enabled) Modern.label else Modern.disabled, fontSize = 13.sp, maxLines = 1,
         overflow = TextOverflow.Ellipsis,
         modifier = modifier.clip(RoundedCornerShape(14.dp)).background(Modern.face)
             .border(1.dp, Modern.edge, RoundedCornerShape(14.dp))
             .clickable(enabled = enabled, onClick = onClick)
             .padding(horizontal = 12.dp, vertical = 6.dp))
}

@Composable
private fun YouBubble(text: String, who: String? = null) {
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End) {
        who?.let { Text(it, color = Modern.dim, fontSize = 11.sp, modifier = Modifier.padding(end = 6.dp, bottom = 2.dp)) }
        SelectionContainer {
            Text(text, color = Modern.text, modifier = Modifier.widthIn(max = 300.dp)
                .clip(RoundedCornerShape(16.dp, 16.dp, 4.dp, 16.dp)).background(Modern.select)
                .padding(horizontal = 14.dp, vertical = 10.dp))
        }
    }
}

/** An answer: the saved message `m`, or the one being written (`live`). */
@Composable
private fun AiBubble(vm: AppViewModel, m: Message?, live: Live?, who: String? = null) {
    val thought = m?.thought ?: live?.thought ?: ""
    val answer = m?.content ?: live?.answer ?: ""
    val tools = m?.tools ?: live?.tools ?: emptyList()
    val pictures = m?.pictures ?: live?.pictures ?: emptyList()
    val notes = m?.notes ?: live?.notes ?: emptyList()
    Column(Modifier.fillMaxWidth(0.94f).clip(RoundedCornerShape(16.dp, 16.dp, 16.dp, 4.dp))
        .background(Modern.face).padding(horizontal = 14.dp, vertical = 10.dp).animateContentSize()) {
        who?.let { Text(it, color = Modern.amber, fontSize = 11.sp, modifier = Modifier.padding(bottom = 2.dp)) }
        if (thought.isNotBlank()) ThoughtLine(thought, writing = live != null && answer.isEmpty())
        tools.forEach { ToolLine(it) }
        live?.running?.let {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 4.dp)) {
                CircularProgressIndicator(Modifier.size(12.dp), strokeWidth = 1.5.dp, color = Modern.accent)
                Spacer(Modifier.width(8.dp))
                Text(if (it == "thinking") "Thinking…" else if (it == "answering") "Still answering on the computer…" else it,
                     color = Modern.dim, fontSize = 13.sp)
            }
        }
        if (answer.isNotBlank()) SelectionContainer {
            Text(markdown(answer, Modern.amber), color = Modern.text, fontSize = 15.sp, lineHeight = 21.sp)
        }
        pictures.forEach { PictureView(vm, it) }
        notes.forEach { Text(it, color = Modern.dim, fontSize = 12.sp, modifier = Modifier.padding(top = 4.dp)) }
        if (m?.stopped == true && notes.isEmpty()) Text("Stopped.", color = Modern.dim, fontSize = 12.sp)
    }
}

@Composable
private fun ThoughtLine(thought: String, writing: Boolean) {
    var open by remember { mutableStateOf(false) }
    val words = thought.split(Regex("\\s+")).count { it.isNotBlank() }
    Column(Modifier.padding(bottom = 6.dp)) {
        Text((if (open) "▾ " else "▸ ") + (if (writing) "Thinking… " else "Thought ") + "($words words)",
             color = Modern.dim, fontSize = 13.sp, modifier = Modifier.clickable { open = !open })
        if (open) Text(thought.trim(), color = Modern.dim, fontSize = 13.sp,
                       modifier = Modifier.padding(start = 12.dp, top = 4.dp))
    }
}

@Composable
private fun ToolLine(step: ToolStep) {
    var open by remember { mutableStateOf(false) }
    val what = step.args?.values?.firstOrNull()?.toString()?.trim('"') ?: ""
    val mark = when (step.ok) { null -> "…"; true -> "✓"; false -> "✕" }
    Column(Modifier.padding(bottom = 4.dp)) {
        Text("⚙ ${step.name.replace('_', ' ')}" + (if (what.isNotBlank()) ": $what" else "") + "  $mark",
             color = if (step.ok == false) Modern.red else Modern.search, fontSize = 13.sp,
             maxLines = if (open) 6 else 1, overflow = TextOverflow.Ellipsis,
             modifier = Modifier.clickable(enabled = !step.result.isNullOrBlank()) { open = !open })
        if (open) step.result?.let {
            Text(it.take(1500), color = Modern.dim, fontSize = 12.sp, modifier = Modifier.padding(start = 12.dp))
        }
    }
}

@Composable
private fun PictureView(vm: AppViewModel, pic: Picture) {
    val bmp by produceState<Bitmap?>(null, pic.url) { value = vm.picture(pic.url) }
    Column(Modifier.padding(top = 8.dp)) {
        val b = bmp
        if (b == null) Text("🖼 loading the picture…", color = Modern.dim, fontSize = 13.sp)
        else Image(b.asImageBitmap(), pic.caption, Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)),
                   contentScale = ContentScale.FillWidth)
        if (pic.caption.isNotBlank()) Text(pic.caption, color = Modern.dim, fontSize = 12.sp)
    }
}

// ---------------------------------------------------------------- models

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ModelSheet(vm: AppViewModel, s: UiState, onClose: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onClose, containerColor = Modern.panel) {
        Column(Modifier.padding(horizontal = 16.dp).padding(bottom = 24.dp)) {
            Text("Models on ${s.status?.name ?: "your computer"}", color = Modern.text,
                 fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(4.dp))
            when (val busy = s.loadingModel) {
                null -> Text("Loading one takes the other out of memory.", color = Modern.dim, fontSize = 13.sp)
                "" -> Text("Unloading…", color = Modern.amber, fontSize = 13.sp)
                else -> Text("Loading $busy… (big models take a minute or two)", color = Modern.amber, fontSize = 13.sp)
            }
            Spacer(Modifier.height(8.dp))
            LazyColumn(Modifier.weight(1f, fill = false)) {
                // two engines can offer a model of the same name: keys must be unique
                val all = s.models.distinctBy { it.id + "\u0000" + it.engine }
                val (pics, chat) = all.partition { it.kind == "picture" }
                items(chat, key = { "c\u0000" + it.id + "\u0000" + it.engine }) { m -> ModelRow(vm, s, m) }
                if (pics.isNotEmpty()) {
                    item(key = "pictures-heading") {
                        Column(Modifier.padding(top = 18.dp, bottom = 4.dp)) {
                            Text("Picture models", color = Modern.text, fontSize = 15.sp,
                                 fontWeight = FontWeight.SemiBold)
                            Text("🖼 draws with the one you pick. The chat model stays loaded " +
                                 "until a picture needs the room.", color = Modern.dim, fontSize = 12.sp)
                        }
                    }
                    items(pics, key = { "p\u0000" + it.id }) { m -> ModelRow(vm, s, m) }
                }
            }
            Spacer(Modifier.height(12.dp))
            TextButton(onClick = vm::unloadModel, enabled = s.loadingModel == null && s.status?.model?.ready == true) {
                Text("Unload (free the computer's memory)", color = Modern.label)
            }
        }
    }
}

@Composable
private fun fieldColors() = OutlinedTextFieldDefaults.colors(
    focusedTextColor = Modern.text, unfocusedTextColor = Modern.text,
    focusedContainerColor = Modern.input, unfocusedContainerColor = Modern.input,
    focusedBorderColor = Modern.accent, unfocusedBorderColor = Modern.edge, cursorColor = Modern.accent)

@Suppress("unused") private val keepColor = Color.Unspecified
