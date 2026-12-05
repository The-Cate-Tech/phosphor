// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link

import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.InvertedLuminanceSource
import com.google.zxing.LuminanceSource
import com.google.zxing.NotFoundException
import com.google.zxing.RGBLuminanceSource
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import org.junit.Assert.assertEquals
import org.junit.Assert.fail
import org.junit.Test

/** The QR Phosphor draws on CH2 (half-block characters, light on a dark screen), read by
 *  ZXing, the library the app scans with. Fixtures: what Phosphor 0.18.0 draws, and what
 *  0.17 drew (inverted), both made by phosphor/link.py from a made-up code. */
class QrTest {
    private fun screen(name: String): Pair<String, LuminanceSource> {
        val lines = javaClass.classLoader!!.getResource(name).readText().trimEnd('\n').split("\n")
        val uri = lines.first()
        val rows = lines.drop(1)
        val scale = 6
        val w = rows.maxOf { it.length } * scale
        val h = rows.size * 2 * scale
        val pad = 10 * scale  // the dark screen around the code
        val W = w + 2 * pad; val H = h + 2 * pad
        val px = IntArray(W * H) { 0xFF0A0A0A.toInt() }  // the screen is dark
        rows.forEachIndexed { r, line ->
            line.forEachIndexed { c, ch ->
                val top = ch == '█' || ch == '▀'
                val bottom = ch == '█' || ch == '▄'
                for (dy in 0 until 2 * scale) for (dx in 0 until scale) {
                    val lit = if (dy < scale) top else bottom  // characters are drawn light
                    if (lit) px[(pad + r * 2 * scale + dy) * W + pad + c * scale + dx] = 0xFFE0FFE8.toInt()
                }
            }
        }
        return uri to RGBLuminanceSource(W, H, px)
    }

    private fun read(src: LuminanceSource): String =
        QRCodeReader().decode(BinaryBitmap(HybridBinarizer(src)),
                              mapOf(DecodeHintType.TRY_HARDER to true)).text

    @Test fun theCodePhosphorDrawsNowScansAsIs() {
        val (uri, src) = screen("qr-0.18.txt")
        assertEquals(uri, read(src))
    }

    @Test fun theOldInvertedCodeOnlyScansWhenTheScannerAlsoTriesInverted() {
        val (uri, src) = screen("qr-0.17.txt")
        try { read(src); fail("ZXing read an inverted code without being asked to") } catch (_: NotFoundException) {}
        assertEquals(uri, read(InvertedLuminanceSource(src)))  // what MIXED_SCAN adds
    }
}
