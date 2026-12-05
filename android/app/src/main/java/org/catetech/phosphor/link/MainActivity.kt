// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import org.catetech.phosphor.link.ui.App
import org.catetech.phosphor.link.ui.PhosphorTheme

class MainActivity : ComponentActivity() {
    private val vm: AppViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        // a pairing code opened as a link (phosphor+link://...) pairs at once
        intent?.dataString?.takeIf { it.startsWith("phosphor+link://") }?.let { vm.pair(it) }
        setContent { PhosphorTheme { App(vm) } }
    }

    override fun onStart() { super.onStart(); vm.setVisible(true) }
    override fun onStop() { vm.setVisible(false); super.onStop() }
}
