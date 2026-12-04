# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Whisper on a graphics card without NVIDIA's CUDA libraries: the first thing you said
failed with "libcublas.so.12 is not found". It now moves to the processor and still
hears you; and it checks the libraries before choosing the card at all."""

import sys
import types

import numpy as np

from phosphor import config, hardware
from phosphor.plugins import stt_faster_whisper as fw


class FakeModel:
    made = []

    def __init__(self, model, device="cpu", **kw):
        self.device = device
        FakeModel.made.append(device)

    def transcribe(self, samples, **kw):
        if self.device == "cuda":
            def boom():
                raise RuntimeError("Library libcublas.so.12 is not found or cannot be loaded")
                yield
            return boom(), None
        return iter([types.SimpleNamespace(text=" hello there ")]), None


def _setup(monkeypatch, cuda_ok):
    FakeModel.made = []
    monkeypatch.setitem(sys.modules, "faster_whisper",
                        types.SimpleNamespace(WhisperModel=FakeModel))
    hw = hardware.Hardware(physical_cores=12, threads=24, gpus=[
        hardware.GPU(0, "NVIDIA GeForce RTX 3050", 6144),
        hardware.GPU(1, "NVIDIA GeForce RTX 4070 Ti SUPER", 16376)])
    monkeypatch.setattr(hardware, "detect", lambda: hw)
    monkeypatch.setattr(fw, "_cuda_ok", lambda: cuda_ok)
    monkeypatch.setattr(fw, "cuda_libs_missing",
                        lambda: [] if cuda_ok else ["libcublas.so.12"])
    cfg = config.load(None)
    cfg["stt"]["device"] = "auto"
    return cfg


def test_a_card_that_fails_at_the_first_words_moves_to_the_processor(monkeypatch):
    cfg = _setup(monkeypatch, cuda_ok=True)
    stt = fw.FasterWhisperSTT(cfg)
    assert stt.on_cuda and "GPU" in stt.where  # the spare card, as before
    text = stt.transcribe(np.ones(16000, dtype=np.int16))
    assert text == "hello there"  # what you said is still heard
    assert not stt.on_cuda and stt.where.startswith("CPU")
    assert "libcublas" in stt.fallback_reason
    assert FakeModel.made == ["cuda", "cpu"]


def test_missing_libraries_mean_the_processor_from_the_start(monkeypatch):
    cfg = _setup(monkeypatch, cuda_ok=False)
    stt = fw.FasterWhisperSTT(cfg)
    assert FakeModel.made == ["cpu"] and stt.where.startswith("CPU")
    assert "--gpu-whisper" in stt.fallback_reason


def test_other_errors_are_not_hidden(monkeypatch):
    cfg = _setup(monkeypatch, cuda_ok=False)
    stt = fw.FasterWhisperSTT(cfg)

    def bad(*a, **k):
        raise RuntimeError("some unrelated decoding error")
    stt.model.transcribe = bad
    try:
        stt.transcribe(np.ones(10, dtype=np.int16))
    except RuntimeError as exc:
        assert "unrelated" in str(exc)
    else:
        raise AssertionError("a non-GPU error must not be swallowed")


def test_the_library_check_finds_pip_installed_ones(monkeypatch, tmp_path):
    lib = tmp_path / "site-packages" / "nvidia" / "cublas" / "lib"
    lib.mkdir(parents=True)
    monkeypatch.setattr(fw, "_pip_nvidia_dirs", lambda: [str(lib)])
    # nothing loadable here: both reported missing
    assert set(fw.cuda_libs_missing()) <= set(fw.CUDA_LIBS)
    assert fw.gpu_failure(RuntimeError("Library libcublas.so.12 is not found"))
    assert not fw.gpu_failure(RuntimeError("bad audio"))
