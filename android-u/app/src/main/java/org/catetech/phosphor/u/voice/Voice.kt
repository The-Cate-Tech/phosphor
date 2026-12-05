// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.u.voice

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import com.k2fsa.sherpa.onnx.OfflineModelConfig
import com.k2fsa.sherpa.onnx.OfflineRecognizer
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig
import com.k2fsa.sherpa.onnx.OfflineTts
import com.k2fsa.sherpa.onnx.OfflineTtsConfig
import com.k2fsa.sherpa.onnx.OfflineTtsKokoroModelConfig
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig
import com.k2fsa.sherpa.onnx.OfflineWhisperModelConfig
import java.io.File
import java.util.concurrent.LinkedBlockingQueue
import kotlin.concurrent.thread

/** Kokoro's voices (v0.19), in the order of voices.bin. */
val VOICES = listOf("Heart (US)", "Bella (US)", "Nicole (US)", "Sarah (US)", "Sky (US)",
                    "Adam (US)", "Michael (US)", "Emma (UK)", "Isabella (UK)", "George (UK)",
                    "Lewis (UK)")

/** Whisper tiny.en: hold the mic, let go, get the words. All on the phone. */
class Listener(private val ctx: Context) {
    private var recognizer: OfflineRecognizer? = null
    @Volatile private var recording = false
    private val rate = 16000

    private fun recognizer(): OfflineRecognizer = recognizer ?: OfflineRecognizer(ctx.assets,
        OfflineRecognizerConfig(modelConfig = OfflineModelConfig(
            whisper = OfflineWhisperModelConfig(encoder = "voice/whisper/encoder.int8.onnx",
                                                decoder = "voice/whisper/decoder.int8.onnx",
                                                language = "en", task = "transcribe"),
            tokens = "voice/whisper/tokens.txt", numThreads = 2, modelType = "whisper")))
        .also { recognizer = it }

    /** Records until stop(), then returns what was said ("" for silence). Blocks. */
    @SuppressLint("MissingPermission")  // asked for before the mic button works
    fun record(): String {
        val min = AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val rec = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, rate,
                              AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, min * 4)
        val samples = ArrayList<FloatArray>()
        val buf = ShortArray(min)
        recording = true
        rec.startRecording()
        val limit = rate * 60  // a minute at most
        var total = 0
        while (recording && total < limit) {
            val n = rec.read(buf, 0, buf.size)
            if (n > 0) {
                samples += FloatArray(n) { buf[it] / 32768f }
                total += n
            }
        }
        rec.stop()
        rec.release()
        if (total < rate / 4) return ""  // under a quarter second: a tap, not speech
        val all = FloatArray(total)
        var at = 0
        for (s in samples) { s.copyInto(all, at); at += s.size }
        val r = recognizer()
        val stream = r.createStream()
        stream.acceptWaveform(all, rate)
        r.decode(stream)
        val text = r.getResult(stream).text.trim()
        stream.release()
        return text
    }

    fun stop() { recording = false }
    fun release() { recognizer?.release(); recognizer = null }
}

/** Kokoro: reads the answer out loud as it streams in, a sentence at a time. */
class Speaker(private val ctx: Context) {
    private var tts: OfflineTts? = null
    private val queue = LinkedBlockingQueue<Pair<String, Int>>()
    @Volatile private var generation = 0
    private var track: AudioTrack? = null
    var speed = 1.0f
    private val worker = thread(name = "kokoro", isDaemon = true) { loop() }
    private val pending = StringBuilder()

    private fun tts(): OfflineTts {
        tts?.let { return it }
        // espeak-ng's data must be real files; the model itself is read from the APK
        val data = File(ctx.filesDir, "espeak-ng-data")
        if (!File(data, ".complete").exists()) {
            copyAssets("voice/kokoro/espeak-ng-data", data)
            File(data, ".complete").writeText("1")
        }
        return OfflineTts(ctx.assets, OfflineTtsConfig(model = OfflineTtsModelConfig(
            kokoro = OfflineTtsKokoroModelConfig(model = "voice/kokoro/model.int8.onnx",
                voices = "voice/kokoro/voices.bin", tokens = "voice/kokoro/tokens.txt",
                dataDir = data.absolutePath),
            numThreads = 2))).also { tts = it }
    }

    private fun copyAssets(from: String, to: File) {
        val list = ctx.assets.list(from).orEmpty()
        if (list.isEmpty()) {
            to.parentFile?.mkdirs()
            ctx.assets.open(from).use { i -> to.outputStream().use { i.copyTo(it) } }
            return
        }
        to.mkdirs()
        for (name in list) copyAssets("$from/$name", File(to, name))
    }

    /** Streamed answer text: whole sentences are spoken as soon as they're complete. */
    fun feed(text: String, voice: Int) {
        pending.append(text)
        while (true) {
            val m = Regex("""[.!?…]["')\]]?(\s|$)|\n\n""").find(pending) ?: return
            if (m.range.last + 1 >= pending.length && !pending.endsWith("\n\n") &&
                !pending.last().isWhitespace()) return  // the end might not be the end yet
            val sentence = pending.substring(0, m.range.last + 1).trim()
            pending.delete(0, m.range.last + 1)
            say(sentence, voice)
        }
    }

    fun finish(voice: Int) {
        val rest = pending.toString().trim()
        pending.clear()
        say(rest, voice)
    }

    fun say(text: String, voice: Int) {
        val clean = text.replace(Regex("""[*_`#>|~]"""), "").trim()
        if (clean.any { it.isLetterOrDigit() }) queue.put(clean to voice)
    }

    /** Silence now: what's queued and what's playing. */
    fun hush() {
        generation++
        queue.clear()
        pending.clear()
        track?.let { runCatching { it.pause(); it.flush() } }
    }

    private fun loop() {
        while (true) {
            val (text, voice) = queue.take()
            val gen = generation
            val audio = runCatching { tts().generate(text, voice, speed) }.getOrNull() ?: continue
            if (gen != generation) continue
            val t = track ?: AudioTrack.Builder()
                .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_FLOAT)
                    .setSampleRate(audio.sampleRate).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
                .setTransferMode(AudioTrack.MODE_STREAM).build().also { track = it }
            t.play()
            t.write(audio.samples, 0, audio.samples.size, AudioTrack.WRITE_BLOCKING)
        }
    }

    fun release() {
        hush()
        runCatching { track?.release() }
        track = null
        tts?.release()
        tts = null
    }
}
