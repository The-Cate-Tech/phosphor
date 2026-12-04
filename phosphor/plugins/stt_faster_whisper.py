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


# what CTranslate2 needs from NVIDIA to run Whisper on a card. The driver alone makes it
# see the card, but these are only loaded at the first transcription: without them, the
# first thing you say fails with "libcublas.so.12 is not found".
CUDA_LIBS = ("libcublas.so.12", "libcublasLt.so.12")
_GPU_ERROR = ("libcublas", "libcudnn", "cuda", "cublas", "cudnn", "out of memory")


def _pip_nvidia_dirs() -> list[str]:
    """Where pip puts NVIDIA's libraries (nvidia-cublas-cu12 and friends)."""
    import site
    import sys
    out = []
    for base in [*site.getsitepackages(), site.getusersitepackages(),
                 *[p for p in sys.path if p.endswith("site-packages")]]:
        nv = os.path.join(base, "nvidia")
        if os.path.isdir(nv):
            for sub in sorted(os.listdir(nv)):
                lib = os.path.join(nv, sub, "lib")
                if os.path.isdir(lib) and lib not in out:
                    out.append(lib)
    return out


def cuda_libs_missing() -> list[str]:
    """The CUDA libraries Whisper needs that can't be loaded here ([] = all fine)."""
    import ctypes
    missing = []
    for name in CUDA_LIBS:
        try:
            ctypes.CDLL(name)
            continue
        except OSError:
            pass
        for d in _pip_nvidia_dirs():
            path = os.path.join(d, name)
            if os.path.exists(path):
                try:
                    ctypes.CDLL(path)
                    break
                except OSError:
                    pass
        else:
            missing.append(name)
    return missing


def _cuda_ok() -> bool:
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() <= 0:
            return False
    except Exception:
        return False
    return not cuda_libs_missing()


def gpu_failure(exc: BaseException) -> bool:
    """Did Whisper fail because of the graphics card (its libraries, its memory)?"""
    text = str(exc).lower()
    return any(k in text for k in _GPU_ERROR)


class FasterWhisperSTT:
    def __init__(self, cfg: dict) -> None:
        from faster_whisper import WhisperModel  # imported lazily: it is heavy

        from .. import whisper_models
        s = cfg["stt"]
        model = whisper_models.path_for(str(s["model"]))  # Phosphor's own copy first
        self.language = s.get("language") or None
        hw = hardware.detect()
        setting = str(s.get("device", "auto"))
        cuda_ok = setting != "cpu" and _cuda_ok()
        self.fallback_reason = ""
        if setting != "cpu" and not cuda_ok and any(g.vendor == "nvidia" for g in hw.gpus) \
                and cuda_libs_missing():
            self.fallback_reason = ("NVIDIA's CUDA libraries for Whisper aren't installed ("
                                    + ", ".join(cuda_libs_missing()) + "): "
                                    "./install.sh --gpu-whisper adds them")
        device, index = hardware.whisper_placement(hw, setting, cuda_ok=cuda_ok)
        threads = hardware.cpu_threads(hw, s.get("cpu_threads", "auto"))
        self._cpu_args = (model, s.get("compute_type", "int8"), threads)
        self.on_cuda = False
        self.model = None
        if device == "cuda":
            try:
                self.model = WhisperModel(model, device="cuda", device_index=index,
                                          compute_type=s.get("cuda_compute_type", "float16"))
                name = next((g.short for g in hw.gpus if g.index == index), f"GPU {index}")
                self.where = f"{name} (GPU {index})"
                self.on_cuda = True
            except Exception as exc:  # missing CUDA libraries, out of memory, ...
                self.fallback_reason = str(exc)
                self.model = None
        if self.model is None:
            self._to_cpu()

    def _to_cpu(self) -> None:
        from faster_whisper import WhisperModel
        model, compute, threads = self._cpu_args
        self.model = WhisperModel(model, device="cpu", compute_type=compute,
                                  cpu_threads=threads)
        self.where = f"CPU, {threads} threads"
        self.on_cuda = False

    def transcribe(self, audio: np.ndarray) -> str:
        if audio.size == 0:
            return ""
        samples = audio.astype(np.float32) / 32768.0
        try:
            return self._transcribe(samples)
        except RuntimeError as exc:
            # the card's libraries are only loaded now, at the first transcription: if
            # they can't be, carry on on the processor and say why, rather than losing
            # what you just said
            if not (self.on_cuda and gpu_failure(exc)):
                raise
            self.fallback_reason = str(exc)
            self._to_cpu()
            return self._transcribe(samples)

    def _transcribe(self, samples) -> str:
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
