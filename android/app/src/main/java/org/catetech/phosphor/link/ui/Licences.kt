// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link.ui

import android.content.Context
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** The licence texts that travel inside the APK (assets/licenses/), as the GPL and the
 *  Apache and MIT licences of the parts inside ask. NOTICES.md says what's what. */
fun licenceFiles(ctx: Context, dir: String = "licenses"): List<String> {
    val out = mutableListOf<String>()
    for (name in ctx.assets.list(dir).orEmpty().sorted()) {
        val path = "$dir/$name"
        val sub = ctx.assets.list(path).orEmpty()
        if (sub.isEmpty()) out += path else out += licenceFiles(ctx, path)
    }
    // the index first
    return out.sortedBy { if (it.endsWith("NOTICES.md")) "" else it }
}

@Composable
fun LicencesScreen(onClose: () -> Unit) {
    val ctx = LocalContext.current
    var open by remember { mutableStateOf<String?>(null) }
    Dialog(onDismissRequest = { if (open != null) open = null else onClose() },
           properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Column(Modifier.fillMaxSize().background(Modern.bg).statusBarsPadding().navigationBarsPadding()) {
            Row(Modifier.fillMaxWidth().padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
                TextButton(onClick = { if (open != null) open = null else onClose() }) {
                    Text("‹", fontSize = 24.sp, color = Modern.label)
                }
                Text(open?.substringAfter("licenses/") ?: "Phosphor Link: licences", color = Modern.text,
                     fontSize = 18.sp)
            }
            HorizontalDivider(color = Modern.edge)
            val file = open
            if (file == null) {
                LazyColumn(Modifier.fillMaxSize()) {
                    items(licenceFiles(ctx)) { f ->
                        Text(f.substringAfter("licenses/"), color = Modern.text, fontSize = 15.sp,
                             modifier = Modifier.fillMaxWidth().clickable { open = f }.padding(16.dp))
                        HorizontalDivider(color = Modern.edge.copy(alpha = 0.5f))
                    }
                }
            } else {
                // big notices files (LiteRT-LM's is 2 MB): one line per row, read off the main thread
                val lines by produceState(emptyList<String>(), file) {
                    value = withContext(Dispatchers.IO) {
                        ctx.assets.open(file).bufferedReader().use { it.readLines() }
                    }
                }
                LazyColumn(Modifier.fillMaxSize().padding(horizontal = 12.dp)) {
                    items(lines) { line ->
                        Text(line, color = Modern.label, fontSize = 12.sp, fontFamily = FontFamily.Monospace)
                    }
                }
            }
        }
    }
}
