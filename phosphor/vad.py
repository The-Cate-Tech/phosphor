# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""End-of-turn detection: decides when you started talking and when you stopped.

Energy-based with an adaptive noise floor, so it needs no extra model. It tracks
how loud the room is when you are quiet, treats sound well above that as speech,
and ends your turn after `end_silence_ms` of quiet.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000  # 480


def frame_rms(frame: np.ndarray) -> float:
    if frame.size == 0:
        return 0.0
    f = frame.astype(np.float32) / 32768.0
    return float(np.sqrt(np.mean(f * f)))


@dataclass
class Endpointer:
    end_silence_ms: int = 900
    min_speech_ms: int = 300
    max_utterance_s: float = 30.0
    sensitivity: float = 3.0
    min_level: float = 0.006  # absolute floor so a dead-quiet room still needs real sound
    preroll_ms: int = 300  # keep a little audio from before speech was detected

    noise_floor: float = 0.004
    in_speech: bool = False
    _speech_frames: int = 0
    _silence_frames: int = 0
    _audio: list = field(default_factory=list)
    _preroll: list = field(default_factory=list)

    def reset(self) -> None:
        self.in_speech = False
        self._speech_frames = 0
        self._silence_frames = 0
        self._audio = []
        self._preroll = []

    @property
    def threshold(self) -> float:
        return max(self.min_level, self.noise_floor * self.sensitivity)

    def feed(self, frame: np.ndarray) -> list[tuple[str, object]]:
        """Feed one 30 ms int16 frame. Returns events: ('start', None) / ('end', audio)."""
        level = frame_rms(frame)
        loud = level > self.threshold
        events: list[tuple[str, object]] = []

        if not self.in_speech:
            # learn the room noise only while nobody is talking
            if not loud:
                self.noise_floor = 0.95 * self.noise_floor + 0.05 * level
            self._preroll.append(frame)
            if len(self._preroll) > self.preroll_ms // FRAME_MS:
                self._preroll.pop(0)
            if loud:
                self._speech_frames += 1
                # require a few loud frames in a row so a click does not count
                if self._speech_frames >= 3:
                    self.in_speech = True
                    self._silence_frames = 0
                    self._audio = list(self._preroll)
                    self._preroll = []
                    events.append(("start", None))
            else:
                self._speech_frames = 0
            return events

        self._audio.append(frame)
        if loud:
            self._speech_frames += 1
            self._silence_frames = 0
        else:
            self._silence_frames += 1

        too_long = len(self._audio) * FRAME_MS >= self.max_utterance_s * 1000
        quiet_long_enough = self._silence_frames * FRAME_MS >= self.end_silence_ms
        if quiet_long_enough or too_long:
            audio = np.concatenate(self._audio) if self._audio else np.zeros(0, np.int16)
            spoke_ms = self._speech_frames * FRAME_MS
            self.reset()
            if spoke_ms >= self.min_speech_ms:
                events.append(("end", audio))
            else:
                events.append(("discard", None))
        return events
