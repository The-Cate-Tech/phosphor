// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.u.data

import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** A model worth having on a phone. `gated`: Hugging Face wants an account and a licence
 *  click first, and Phosphor never signs in for you, so the app opens the page instead. */
data class CatalogEntry(val name: String, val about: String, val repo: String, val file: String,
                        val approxGb: Double, val gated: Boolean = false) {
    val url get() = "https://huggingface.co/$repo/resolve/main/$file"
    val page get() = "https://huggingface.co/$repo"
}

object Catalog {
    val entries = listOf(
        CatalogEntry("Qwen3 1.7B", "llama.cpp · thinks, with an off switch · quick on any phone",
                     "Qwen/Qwen3-1.7B-GGUF", "Qwen3-1.7B-Q8_0.gguf", 1.8),
        CatalogEntry("Qwen3 4B", "llama.cpp · thinks, with an off switch · smarter, needs 8 GB RAM",
                     "Qwen/Qwen3-4B-GGUF", "Qwen3-4B-Q4_K_M.gguf", 2.5),
        CatalogEntry("Gemma 3 4B", "llama.cpp · Google's chat model · no thinking",
                     "unsloth/gemma-3-4b-it-GGUF", "gemma-3-4b-it-Q4_K_M.gguf", 2.5),
        CatalogEntry("Qwen2.5 1.5B (LiteRT)", "LiteRT-LM · runs on the GPU",
                     "litert-community/Qwen2.5-1.5B-Instruct",
                     "Qwen2.5-1.5B-Instruct_multi-prefill-seq_q8_ekv4096.litertlm", 1.6),
        CatalogEntry("Gemma 3 1B (LiteRT)", "LiteRT-LM · GPU · Google asks you to accept its licence on the page",
                     "litert-community/Gemma3-1B-IT", "gemma3-1b-it-int4.litertlm", 0.6, gated = true),
    )
}

/** Downloads a file into the models folder, resuming a cut-off download. The only
 *  network call Phosphor U makes, and only when you tap Download. */
object Downloader {
    fun fetch(url: String, dest: File, progress: (done: Long, total: Long) -> Unit,
              cancelled: () -> Boolean) {
        val part = File(dest.parentFile, dest.name + ".part")
        var done = if (part.exists()) part.length() else 0L
        var hops = 0
        var u = URL(url)
        while (true) {
            val c = u.openConnection() as HttpURLConnection
            c.instanceFollowRedirects = false  // followed below, so https → https only
            c.connectTimeout = 15_000
            c.readTimeout = 30_000
            c.setRequestProperty("User-Agent", "PhosphorU/0.1 (https://github.com/The-Cate-Tech/phosphor)")
            if (done > 0) c.setRequestProperty("Range", "bytes=$done-")
            val code = c.responseCode
            if (code in 300..399) {
                val loc = c.getHeaderField("Location") ?: throw IOException("a redirect without a place")
                c.disconnect()
                u = URL(u, loc)
                if (u.protocol != "https") throw IOException("refused a non-HTTPS redirect")
                if (++hops > 8) throw IOException("too many redirects")
                continue
            }
            if (code == 401 || code == 403) throw IOException("Hugging Face wants you signed in for this one; open its page instead")
            if (code == 416) { c.disconnect(); break }  // already complete
            if (code != 200 && code != 206) throw IOException("the server said $code")
            if (code == 200) done = 0  // no resume: start over
            val total = done + c.getHeaderFieldLong("Content-Length", -1L).let { if (it < 0) 0 else it }
            c.inputStream.use { input ->
                java.io.FileOutputStream(part, code == 206).use { out ->
                    val buf = ByteArray(1 shl 16)
                    var last = 0L
                    while (true) {
                        if (cancelled()) throw IOException("cancelled")
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        done += n
                        if (done - last > (1 shl 20)) { progress(done, total); last = done }
                    }
                }
            }
            break
        }
        if (!part.renameTo(dest)) throw IOException("couldn't finish writing ${dest.name}")
    }
}
