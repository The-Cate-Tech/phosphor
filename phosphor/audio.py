# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Microphone capture and speaker playback through PipeWire / PulseAudio / ALSA tools.

Using the desktop's own command-line tools means no extra audio libraries to
install. Raw 16-bit mono PCM goes through stdin/stdout.
"""

from __future__ import annotations

import functools
import shlex
import shutil
import subprocess
import threading
import time
from typing import Callable

import numpy as np

from .vad import FRAME_SAMPLES, SAMPLE_RATE


@functools.lru_cache(maxsize=1)
def _pw_cat_has_raw() -> bool:
    """Asked once: this used to run `pw-cat --help` before every spoken sentence."""
    exe = shutil.which("pw-cat")
    if not exe:
        return False
    try:
        out = subprocess.run([exe, "--help"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return "--raw" in (out.stdout + out.stderr)


def record_command(setting: str = "auto") -> list[str] | None:
    if setting != "auto":
        return shlex.split(setting.format(rate=SAMPLE_RATE))
    if _pw_cat_has_raw():
        return ["pw-cat", "--record", "--raw", "--rate", str(SAMPLE_RATE),
                "--channels", "1", "--format", "s16", "-"]
    if shutil.which("parecord"):
        return ["parecord", "--raw", f"--rate={SAMPLE_RATE}", "--channels=1",
                "--format=s16le"]
    if shutil.which("arecord"):
        return ["arecord", "-q", "-f", "S16_LE", "-r", str(SAMPLE_RATE), "-c", "1",
                "-t", "raw"]
    return None


def playback_command(rate: int, setting: str = "auto") -> list[str] | None:
    if setting != "auto":
        return shlex.split(setting.format(rate=rate))
    if _pw_cat_has_raw():
        return ["pw-cat", "--playback", "--raw", "--rate", str(rate),
                "--channels", "1", "--format", "s16", "-"]
    if shutil.which("paplay"):
        return ["paplay", "--raw", f"--rate={rate}", "--channels=1", "--format=s16le"]
    if shutil.which("aplay"):
        return ["aplay", "-q", "-f", "S16_LE", "-r", str(rate), "-c", "1", "-t", "raw"]
    return None


class Recorder:
    """Reads the mic in 30 ms frames on a background thread."""

    def __init__(self, on_frame: Callable[[np.ndarray], None], setting: str = "auto") -> None:
        self.on_frame = on_frame
        self.setting = setting
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self.error: str | None = None

    def start(self) -> bool:
        cmd = record_command(self.setting)
        if not cmd:
            self.error = "No recorder found (need pw-cat, parecord or arecord)."
            return False
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError as exc:
            self.error = f"Could not start recorder: {exc}"
            return False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return True

    def _run(self) -> None:
        nbytes = FRAME_SAMPLES * 2
        stream = self._proc.stdout
        buf = b""
        while self._proc and self._proc.poll() is None:
            chunk = stream.read(nbytes - len(buf))
            if not chunk:
                break
            buf += chunk
            if len(buf) == nbytes:
                self.on_frame(np.frombuffer(buf, dtype=np.int16).copy())
                buf = b""

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()


class Player:
    """Plays raw int16 mono audio; stop() cuts it off immediately.

    If `on_frame` is given it is called about 30 times a second with the slice of
    audio being heard right now, so the GUI can draw the voice as it speaks.
    """

    def __init__(self, setting: str = "auto",
                 on_frame: Callable[[np.ndarray], None] | None = None) -> None:
        self.setting = setting
        self.on_frame = on_frame
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._stopped = threading.Event()

    def play(self, pcm: bytes, rate: int) -> bool:
        """Blocks until playback finishes or stop() is called. Returns False if stopped."""
        if self._stopped.is_set():
            return False
        cmd = playback_command(rate, self.setting)
        if not cmd:
            raise RuntimeError("No audio player found (need pw-cat, paplay or aplay).")
        with self._lock:
            self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        proc = self._proc

        def feed():
            try:
                proc.stdin.write(pcm)
                proc.stdin.close()
            except (BrokenPipeError, OSError, ValueError):
                pass

        writer = threading.Thread(target=feed, daemon=True)
        writer.start()
        if self.on_frame is not None:
            samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16)
            window = max(1, int(rate * 0.04))
            t0 = time.monotonic()
            while proc.poll() is None and not self._stopped.is_set():
                pos = int((time.monotonic() - t0) * rate)
                self.on_frame(samples[pos:pos + window] if pos < len(samples)
                              else np.zeros(window, np.int16))
                time.sleep(1 / 30)
            self.on_frame(np.zeros(window, np.int16))
        proc.wait()
        writer.join(timeout=1)
        return not self._stopped.is_set()

    def stop(self) -> None:
        self._stopped.set()
        with self._lock:
            if self._proc and self._proc.poll() is None:
                self._proc.kill()

    def reset(self) -> None:
        self._stopped.clear()
