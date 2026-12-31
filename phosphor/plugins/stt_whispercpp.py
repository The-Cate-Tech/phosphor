# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Whisper speech-to-text via whisper.cpp (the pywhispercpp binding), 0.21.0.

The second speech engine, for systems whose distribution ships whisper.cpp's Python
binding and not faster-whisper (Fedora: python3-pywhispercpp). Same Whisper models, in
whisper.cpp's own file format (one ggml-NAME.bin each). Runs on the processor.

The model file is kept by Phosphor (~/.local/share/phosphor/whisper/ggml-NAME.bin). When
it isn't there yet it is fetched from Hugging Face the first time you talk, like the
other engine's, and checked against Hugging Face's SHA-256 before it is used."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

from .. import hardware

REPO = "ggerganov/whisper.cpp"  # whisper.cpp's own model files, by its author
# the names /whisper knows that whisper.cpp has a file for
NAMES = ("tiny.en", "base.en", "small.en", "medium.en", "tiny", "base", "small", "medium",
         "large-v3", "large-v3-turbo")


def available() -> bool:
    return importlib.util.find_spec("pywhispercpp") is not None


def file_name(name: str) -> str:
    return f"ggml-{name}.bin"


def model_path(name: str, data_dir: Path | None = None) -> Path | None:
    """The model's file when it is on disk: your own path, or Phosphor's copy."""
    from .. import whisper_models
    given = Path(name).expanduser()
    if given.suffix == ".bin" and given.is_file():
        return given
    kept = whisper_models.root(data_dir) / file_name(name)
    return kept if kept.is_file() else None


def is_cached(cfg: dict) -> bool:
    return model_path(str(cfg["stt"]["model"])) is not None


def fetch(name: str, data_dir: Path | None = None, progress=None, cancel=None) -> Path:
    """Download the model's file, checked. OSError with a sentence when it can't be."""
    from .. import getmodel, whisper_models
    if name not in NAMES:
        raise OSError(f"whisper.cpp has no '{name}' model. It has: {', '.join(NAMES)} "
                      "(/whisper NAME picks one)")
    what = getmodel.Starter(f"whisper-{name}", f"Whisper {name} (whisper.cpp)", REPO,
                            file_name(name), whisper_models.ABOUT.get(name, ("", 0))[1],
                            "MIT", "speech to text", 0.0, "starter")
    # require: a speech model Hugging Face gives no checksum for isn't used
    return getmodel.download(what, whisper_models.root(data_dir), progress=progress,
                             cancel=cancel, require=True)


class WhisperCppSTT:
    on_cuda = False  # whisper.cpp as distributions build it runs on the processor

    def __init__(self, cfg: dict) -> None:
        from pywhispercpp.model import Model  # imported lazily: it loads the library

        s = cfg["stt"]
        name = str(s["model"])
        path = model_path(name) or fetch(name)
        lang = s.get("language") or None
        # an English-only model takes no language; the others are told, or find out
        self.language = None if name.endswith(".en") else (lang or "auto")
        threads = hardware.cpu_threads(hardware.detect(), s.get("cpu_threads", "auto"))
        self.fallback_reason = ""
        self.model = Model(str(path), n_threads=threads, print_realtime=False,
                           print_progress=False, redirect_whispercpp_logs_to=None)
        self.where = f"CPU, {threads} threads (whisper.cpp)"

    def transcribe(self, audio: np.ndarray) -> str:
        if audio.size == 0:
            return ""
        samples = np.ascontiguousarray(audio, dtype=np.float32) / 32768.0
        if samples.size < 16000:
            # whisper.cpp refuses less than a second of sound: pad a short "yes" with quiet
            samples = np.concatenate([samples, np.zeros(16000 - samples.size, np.float32)])
        params = {"language": self.language} if self.language else {}
        segments = self.model.transcribe(samples, **params)
        text = " ".join(seg.text.strip() for seg in segments).strip()
        # what whisper.cpp writes for sound without speech
        return "" if text in ("[BLANK_AUDIO]", "(silence)", "[ Silence ]") else text


def register(reg) -> None:
    reg.add_stt("whisper.cpp", WhisperCppSTT)
