"""Whisper speech-to-text via faster-whisper (CTranslate2). Runs offline after the
first model download."""

from __future__ import annotations

import numpy as np


class FasterWhisperSTT:
    def __init__(self, cfg: dict) -> None:
        from faster_whisper import WhisperModel  # imported lazily: it is heavy

        s = cfg["stt"]
        self.language = s.get("language") or None
        self.model = WhisperModel(
            s["model"],
            device=s.get("device", "cpu"),
            compute_type=s.get("compute_type", "int8"),
            cpu_threads=int(s.get("cpu_threads", 0)),
        )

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


def register(reg) -> None:
    reg.add_stt("faster-whisper", FasterWhisperSTT)
