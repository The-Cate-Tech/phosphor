// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle

/** Just enough Markdown for chat answers: headings, bullets, **bold**, *italic* and
 *  `code`. Anything else is shown as written. */
fun markdown(text: String, code: Color): AnnotatedString = buildAnnotatedString {
    val lines = text.split("\n")
    var inFence = false
    lines.forEachIndexed { n, raw ->
        if (raw.trimStart().startsWith("```")) {
            inFence = !inFence
            return@forEachIndexed
        }
        if (inFence) {
            withStyle(SpanStyle(fontFamily = FontFamily.Monospace, color = code)) { append(raw) }
        } else {
            var line = raw
            val heading = Regex("^#{1,6}\\s+").find(line)
            if (heading != null) {
                withStyle(SpanStyle(fontWeight = FontWeight.Bold)) {
                    inline(line.substring(heading.range.last + 1), code)
                }
            } else {
                Regex("^(\\s*)[-*+]\\s+").find(line)?.let {
                    append(it.groupValues[1] + "•  ")
                    line = line.substring(it.range.last + 1)
                }
                inline(line, code)
            }
        }
        if (n < lines.size - 1) append("\n")
    }
}

private val INLINE = Regex("\\*\\*(.+?)\\*\\*|`([^`]+)`|(?<![*\\w])\\*(?!\\s)(.+?)(?<!\\s)\\*(?![*\\w])")

private fun AnnotatedString.Builder.inline(s: String, code: Color) {
    var i = 0
    for (m in INLINE.findAll(s)) {
        append(s.substring(i, m.range.first))
        when {
            m.groups[1] != null -> withStyle(SpanStyle(fontWeight = FontWeight.Bold)) { append(m.groupValues[1]) }
            m.groups[2] != null -> withStyle(SpanStyle(fontFamily = FontFamily.Monospace, color = code)) { append(m.groupValues[2]) }
            else -> withStyle(SpanStyle(fontStyle = androidx.compose.ui.text.font.FontStyle.Italic)) { append(m.groupValues[3]) }
        }
        i = m.range.last + 1
    }
    append(s.substring(i))
}
