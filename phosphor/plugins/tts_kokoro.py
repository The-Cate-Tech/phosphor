# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Kokoro text-to-speech: an 82-million-parameter voice (Apache-2.0) that sounds far more
natural than Piper and still runs on the processor.

It needs no new packages: the model is ONNX, which onnxruntime (already here for Piper)
runs, and the phonemes come from espeak-ng through Piper's own bridge, the same way
Piper gets them. The files (about 330 MB, once) come from Hugging Face with /voice
kokoro or install.sh; see voices.py for where and under what licence.
"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path

import numpy as np

from .. import voices

SAMPLE_RATE = voices.KOKORO_RATE
MAX_TOKENS = 510  # the model's limit per run, without the two padding tokens
CHUNK_CHARS = 400  # split longer text at a pause or a space before it gets there

# Kokoro's phoneme vocabulary: the "vocab" table of Kokoro-82M's config.json
# (hexgrad/Kokoro-82M, Apache-2.0). A phoneme not in it is dropped.
VOCAB = {
    ";": 1, ":": 2, ",": 3, ".": 4, "!": 5, "?": 6, "—": 9, "…": 10, '"': 11, "(": 12,
    ")": 13, "“": 14, "”": 15, " ": 16, "̃": 17, "ʣ": 18, "ʥ": 19, "ʦ": 20, "ʨ": 21,
    "ᵝ": 22, "ꭧ": 23, "A": 24, "I": 25, "O": 31, "Q": 33, "S": 35, "T": 36, "W": 39,
    "Y": 41, "ᵊ": 42, "a": 43, "b": 44, "c": 45, "d": 46, "e": 47, "f": 48, "h": 50,
    "i": 51, "j": 52, "k": 53, "l": 54, "m": 55, "n": 56, "o": 57, "p": 58, "q": 59,
    "r": 60, "s": 61, "t": 62, "u": 63, "v": 64, "w": 65, "x": 66, "y": 67, "z": 68,
    "ɑ": 69, "ɐ": 70, "ɒ": 71, "æ": 72, "β": 75, "ɔ": 76, "ɕ": 77, "ç": 78, "ɖ": 80,
    "ð": 81, "ʤ": 82, "ə": 83, "ɚ": 85, "ɛ": 86, "ɜ": 87, "ɟ": 90, "ɡ": 92, "ɥ": 99,
    "ɨ": 101, "ɪ": 102, "ʝ": 103, "ɯ": 110, "ɰ": 111, "ŋ": 112, "ɳ": 113, "ɲ": 114,
    "ɴ": 115, "ø": 116, "ɸ": 118, "θ": 119, "œ": 120, "ɹ": 123, "ɾ": 125, "ɻ": 126,
    "ʁ": 128, "ɽ": 129, "ʂ": 130, "ʃ": 131, "ʈ": 132, "ʧ": 133, "ʊ": 135, "ʋ": 136,
    "ʌ": 138, "ɣ": 139, "ɤ": 140, "χ": 142, "ʎ": 143, "ʒ": 147, "ʔ": 148, "ˈ": 156,
    "ˌ": 157, "ː": 158, "ʰ": 162, "ʲ": 164, "↓": 169, "→": 171, "↗": 172, "↘": 173,
    "ᵻ": 177,
}

_espeak_lock = threading.Lock()  # espeak-ng keeps one global state per process
_espeak_ready = False


def phonemize(text: str, lang: str = "en-us") -> str:
    """Text to IPA phonemes with stress marks and punctuation, as Kokoro was trained on:
    espeak-ng's English, through the bridge Piper ships."""
    global _espeak_ready
    try:
        try:  # piper-tts 1.9 renamed its module; the old name goes in 2.0
            from piper_tts import espeakbridge
            from piper_tts.phonemize_espeak import ESPEAK_DATA_DIR
        except ImportError:
            from piper import espeakbridge
            from piper.phonemize_espeak import ESPEAK_DATA_DIR
    except ImportError as exc:  # pragma: no cover - piper-tts is a dependency
        raise RuntimeError("Kokoro needs piper-tts for its phonemes (pip install "
                           "piper-tts)") from exc
    with _espeak_lock:
        if not _espeak_ready:
            espeakbridge.initialize(str(ESPEAK_DATA_DIR))
            _espeak_ready = True
        espeakbridge.set_voice(lang)
        clauses = espeakbridge.get_phonemes(text)
    out = []
    for phonemes, terminator, _end in clauses:
        phonemes = re.sub(r"\([^)]+\)", "", phonemes)  # (fr) language-switch flags
        out.append(phonemes + terminator)
    return " ".join(" ".join(out).split())


def tokens_of(phonemes: str) -> list[int]:
    return [VOCAB[c] for c in phonemes if c in VOCAB]


def chunks(phonemes: str, limit: int = CHUNK_CHARS) -> list[str]:
    """Pieces short enough for one run, cut after punctuation where it can, else at a
    space, else anywhere."""
    out = []
    rest = phonemes.strip()
    while len(rest) > limit:
        cut = max(rest.rfind(p, 0, limit) for p in ".!?;:,")
        if cut < limit // 3:
            cut = rest.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit - 1
        out.append(rest[:cut + 1].strip())
        rest = rest[cut + 1:].strip()
    if rest:
        out.append(rest)
    return out


def trim(audio: np.ndarray, level: float = 0.004, keep: int = SAMPLE_RATE // 40) -> np.ndarray:
    """Drop the silence Kokoro puts at both ends of a run, keeping 25 ms of it."""
    loud = np.flatnonzero(np.abs(audio) > level)
    if not loud.size:
        return audio[:0]
    return audio[max(0, loud[0] - keep):min(len(audio), loud[-1] + 1 + keep)]


def _threads(cfg: dict) -> int:
    t = cfg.get("tts", {}).get("kokoro_threads", "auto")
    if isinstance(t, int) and t > 0:
        return t
    # Kokoro is ten times Piper's size: two threads keep up with speech on a modern
    # processor, four leave headroom; never more than half the cores.
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def _session(model: Path, threads: int):
    import onnxruntime
    opts = onnxruntime.SessionOptions()
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1
    return onnxruntime.InferenceSession(str(model), sess_options=opts,
                                        providers=["CPUExecutionProvider"])


class KokoroTTS:
    rate = SAMPLE_RATE

    def __init__(self, cfg: dict, session_factory=None) -> None:
        model, voice = voices.kokoro_paths(cfg)
        missing = [p for p in (model, voice) if not p.exists()]
        if missing:
            size = voices.size_mb(voices.needed(cfg, "kokoro"))
            raise FileNotFoundError(
                f"Kokoro isn't downloaded yet ({', '.join(p.name for p in missing)}): "
                f"/voice kokoro fetches it, about {size} MB once.")
        self.name = voices.kokoro_choice(cfg)[1]
        self.lang = "en" if self.name.startswith("b") else "en-us"  # espeak's "en" is British
        styles = np.fromfile(voice, dtype=np.float32)
        if styles.size % 256:
            raise ValueError(f"{voice.name} isn't a Kokoro voice file (wrong size)")
        self.styles = styles.reshape(-1, 1, 256)
        self.session = (session_factory or _session)(model, _threads(cfg))
        inputs = {i.name: i for i in self.session.get_inputs()}
        # the onnx-community export calls it input_ids, older exports tokens
        self.token_input = "input_ids" if "input_ids" in inputs else "tokens"
        speed_type = getattr(inputs.get("speed"), "type", "tensor(float)")
        self.speed_dtype = np.int32 if "int" in speed_type else np.float32
        t = cfg.get("tts", {})
        self.speed = float(t.get("kokoro_speed", 1.0) or 1.0)
        # thoughts read a little faster, as with Piper (length scale 0.85 = speed 1.18)
        self.thought_speed = self.speed / max(0.5, float(t.get("thought_length_scale", 0.85)))

    def _run(self, tokens: list[int], speed: float) -> np.ndarray:
        tokens = tokens[:MAX_TOKENS]
        style = self.styles[min(len(tokens), len(self.styles)) - 1]
        speed_value = speed if self.speed_dtype is np.float32 else max(1, round(speed))
        out = self.session.run(None, {
            self.token_input: np.array([[0, *tokens, 0]], dtype=np.int64),
            "style": np.asarray(style, dtype=np.float32),
            "speed": np.array([speed_value], dtype=self.speed_dtype),
        })
        return np.asarray(out[0], dtype=np.float32).ravel()

    def synthesize(self, text: str, thought: bool = False) -> tuple[bytes, int]:
        speed = min(2.0, max(0.5, self.thought_speed if thought else self.speed))
        pieces = []
        gap = np.zeros(int(SAMPLE_RATE * 0.12), dtype=np.float32)
        for part in chunks(phonemize(text, self.lang)):
            tokens = tokens_of(part)
            if not tokens:
                continue
            audio = trim(self._run(tokens, speed))
            if audio.size:
                if pieces:
                    pieces.append(gap)
                pieces.append(audio)
        if not pieces:
            return b"", SAMPLE_RATE
        audio = np.clip(np.concatenate(pieces), -1.0, 1.0)
        return (audio * 32767).astype("<i2").tobytes(), SAMPLE_RATE


def register(reg) -> None:
    reg.add_tts("kokoro", KokoroTTS)
