# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Whisper speech-to-text via faster-whisper (CTranslate2). Runs offline after the
first model download.

device = "auto" picks the CPU, or a spare NVIDIA card on multi-GPU machines (see
hardware.whisper_placement). If the GPU fails to load for any reason it falls
back to the CPU instead of failing.
"""

from __future__ import annotations

import os

import numpy as np

from .. import hardware


def _cuda_ok() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


class FasterWhisperSTT:
    def __init__(self, cfg: dict) -> None:
        from faster_whisper import WhisperModel  # imported lazily: it is heavy

        from .. import whisper_models
        s = cfg["stt"]
        model = whisper_models.path_for(str(s["model"]))  # Phosphor's own copy first
        self.language = s.get("language") or None
        hw = hardware.detect()
        setting = str(s.get("device", "auto"))
        device, index = hardware.whisper_placement(
            hw, setting, cuda_ok=setting != "cpu" and _cuda_ok())
        threads = hardware.cpu_threads(hw, s.get("cpu_threads", "auto"))
        self.model = None
        if device == "cuda":
            try:
                self.model = WhisperModel(model, device="cuda", device_index=index,
                                          compute_type=s.get("cuda_compute_type", "float16"))
                name = next((g.short for g in hw.gpus if g.index == index), f"GPU {index}")
                self.where = f"{name} (GPU {index})"
            except Exception as exc:  # missing CUDA libraries, out of memory, ...
                self.fallback_reason = str(exc)
                self.model = None
        if self.model is None:
            self.model = WhisperModel(model, device="cpu",
                                      compute_type=s.get("compute_type", "int8"),
                                      cpu_threads=threads)
            self.where = f"CPU, {threads} threads"

    def transcribe(self, audio: np.ndarray) -> str:
        if audio.size == 0:
            return ""
        samples = audio.astype(np.float32) / 32768.0
        segments, _info = self.model.transcribe(
            samples,
            language=self.language,
            beam_size=1,
            vad_filter=False,  # Phosphor already cut the audio at your pauses
            condition_on_previous_text=False,
        )
        return " ".join(seg.text.strip() for seg in segments).strip()


def is_cached(cfg: dict) -> bool:
    """Is this Whisper model already on disk? Asks nothing of the network: a model that
    isn't here is fetched the first time you talk, not when Phosphor starts."""
    from .. import whisper_models
    name = whisper_models.path_for(str(cfg["stt"]["model"]))
    if os.path.isdir(os.path.expanduser(name)):
        return True  # a model folder of your own (WhisperModel takes a path too)
    try:
        from faster_whisper.utils import download_model
        download_model(name, local_files_only=True)
        return True
    except Exception:
        return False


def register(reg) -> None:
    reg.add_stt("faster-whisper", FasterWhisperSTT)
