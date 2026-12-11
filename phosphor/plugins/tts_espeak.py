# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""espeak-ng text-to-speech: tiny, instant, and gloriously robotic. On theme."""

from __future__ import annotations

import shutil
import subprocess
import wave
import io


class EspeakTTS:
    def __init__(self, cfg: dict) -> None:
        self.exe = shutil.which("espeak-ng") or shutil.which("espeak")
        if not self.exe:
            from ..hardware import install_hint
            raise FileNotFoundError(f"espeak-ng is not installed ({install_hint('espeak-ng')}).")
        t = cfg["tts"]
        self.voice = t.get("espeak_voice", "en-us")
        self.speed = int(t.get("espeak_speed", 165))

    def synthesize(self, text: str, thought: bool = False) -> tuple[bytes, int]:
        speed = int(self.speed * 1.2) if thought else self.speed
        out = subprocess.run(
            [self.exe, "-v", self.voice, "-s", str(speed), "--stdout", text],
            capture_output=True,
            check=True,
        )
        with wave.open(io.BytesIO(out.stdout)) as w:
            return w.readframes(w.getnframes()), w.getframerate()


def register(reg) -> None:
    reg.add_tts("espeak", EspeakTTS)
