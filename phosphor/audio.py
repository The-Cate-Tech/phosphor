# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Microphone capture and speaker playback.

On Linux, through the desktop's own command-line tools (PipeWire, PulseAudio or ALSA):
no extra audio libraries to install, raw 16-bit mono PCM through stdin/stdout.

On Windows, which has no such tools, through PortAudio (the sounddevice package, whose
Windows wheel carries PortAudio itself): the same 30 ms frames in, the same raw PCM out.
`record_cmd = "sounddevice"` and `playback_cmd = "sounddevice"` under [voice] pick it on Linux
too (it needs libportaudio2 there).
"""

from __future__ import annotations

import functools
import os
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Callable

import numpy as np

from .oscompat import WINDOWS
from .vad import FRAME_SAMPLES, SAMPLE_RATE


def uses_portaudio(setting: str = "auto") -> bool:
    """Is this the sounddevice (PortAudio) way? Windows' default; asked for by name
    elsewhere."""
    return setting == "sounddevice" or (setting == "auto" and WINDOWS)


def _sd():
    import sounddevice
    return sounddevice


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
    """Reads the mic in 30 ms frames on a background thread. If the recording program
    ends by itself (no microphone, the sound server went away), on_stop(why) is called
    once; before 0.12.4 the mic went dead without a word."""

    def __init__(self, on_frame: Callable[[np.ndarray], None], setting: str = "auto",
                 on_stop: Callable[[str], None] | None = None) -> None:
        self.on_frame = on_frame
        self.on_stop = on_stop
        self.setting = setting
        self.command: list[str] = []
        self.frames = 0
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self.error: str | None = None

    def start(self) -> bool:
        if uses_portaudio(self.setting):
            return self._start_portaudio()
        cmd = record_command(self.setting)
        if not cmd:
            self.error = "No recorder found (need pw-cat, parecord or arecord)."
            return False
        self.command = cmd
        try:
            # what it complains about goes to a scratch file (a pipe nobody reads fills up
            # and stops a talkative recorder), read only if it stops by itself
            self._errs = tempfile.TemporaryFile()
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=self._errs)
        except OSError as exc:
            self.error = f"Could not start recorder: {exc}"
            return False
        self._thread = threading.Thread(target=self._run, args=(self._proc,), daemon=True)
        self._thread.start()
        return True

    def _run(self, proc: subprocess.Popen) -> None:
        nbytes = FRAME_SAMPLES * 2
        stream = proc.stdout
        buf = b""

        def frame(raw: bytes) -> None:
            self.frames += 1
            self.on_frame(np.frombuffer(raw, dtype=np.int16).copy())

        while self._proc is proc and proc.poll() is None:
            chunk = stream.read(nbytes - len(buf))
            if not chunk:
                break
            buf += chunk
            if len(buf) == nbytes:
                frame(buf)
                buf = b""
        if self._proc is not proc:
            return  # stop() ended it: nothing to report
        # It ended by itself. What it wrote just before is still in the pipe; the loop above
        # leaves with the program, and used to drop that sound (a fraction of a second, and
        # the count in the message below). It is read on a thread of its own and waited for
        # a second at most: a pipe that something else still holds open never ends.
        rest: list[bytes] = []

        def read_rest() -> None:
            try:
                rest.append(stream.read())
            except (OSError, ValueError):
                pass

        reader = threading.Thread(target=read_rest, daemon=True)
        reader.start()
        reader.join(1.0)
        buf += rest[0] if rest else b""
        for at in range(0, len(buf) - nbytes + 1, nbytes):
            if self._proc is not proc:
                return
            frame(buf[at:at + nbytes])
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
        said = ""
        try:
            size = self._errs.seek(0, os.SEEK_END)
            self._errs.seek(max(0, size - 4000))
            said = self._errs.read().decode("utf-8", "replace").strip()
            self._errs.close()
        except (OSError, ValueError, AttributeError):
            pass
        last = said.splitlines()[-1].strip() if said else ""
        why = (f"The microphone recorder ({self.command[0]}) stopped"
               + (f" after {self.frames * 0.03:.0f} s" if self.frames else
                  " before any sound arrived")
               + (f": {last}" if last else f" (exit code {proc.returncode})") + ".")
        self.error = why
        self._proc = None
        if self.on_stop is not None:
            self.on_stop(why)

    # -- PortAudio (Windows)
    def _start_portaudio(self) -> bool:
        self.command = ["sounddevice"]
        try:
            sd = _sd()
        except (ImportError, OSError) as exc:  # OSError: no PortAudio library (Linux)
            self.error = f"No recorder: PortAudio isn't available ({exc})."
            return False

        def frame(indata, _frames, _time, _status) -> None:
            self.frames += 1
            self.on_frame(np.frombuffer(bytes(indata), dtype=np.int16).copy())

        def ended() -> None:  # the device went away (unplugged) or PortAudio stopped it
            if self._stream is not None and self.on_stop is not None:
                self._stream = None
                why = (f"The microphone stopped after {self.frames * 0.03:.0f} s "
                       "(unplugged, or taken by another program).")
                self.error = why
                self.on_stop(why)
        try:
            self._stream = sd.RawInputStream(samplerate=SAMPLE_RATE, channels=1,
                                             dtype="int16", blocksize=FRAME_SAMPLES,
                                             callback=frame, finished_callback=ended)
            self._stream.start()
        except Exception as exc:  # PortAudioError: no input device, device busy
            self._stream = None
            self.error = f"Could not open the microphone: {exc}"
            return False
        return True

    _stream = None

    def stop(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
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
        if uses_portaudio(self.setting):
            return self._play_portaudio(pcm, rate)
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

    def _play_portaudio(self, pcm: bytes, rate: int) -> bool:
        """Write in 40 ms pieces, so stop() cuts it off within one and the scope can
        follow what is heard."""
        try:
            sd = _sd()
        except (ImportError, OSError) as exc:
            raise RuntimeError(f"No audio player: PortAudio isn't available ({exc}).") from exc
        samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16)
        piece = max(1, int(rate * 0.04))
        try:
            stream = sd.RawOutputStream(samplerate=rate, channels=1, dtype="int16")
        except Exception as exc:
            raise RuntimeError(f"Could not open the speakers: {exc}") from exc
        with self._lock:
            self._stream = stream
        try:
            stream.start()
            for at in range(0, len(samples), piece):
                if self._stopped.is_set():
                    stream.abort()
                    break
                part = samples[at:at + piece]
                if self.on_frame is not None:
                    self.on_frame(part)
                stream.write(part.tobytes())
            else:
                stream.stop()  # lets what's queued finish playing
        finally:
            with self._lock:
                self._stream = None
            stream.close()
            if self.on_frame is not None:
                self.on_frame(np.zeros(piece, np.int16))
        return not self._stopped.is_set()

    _stream = None

    def stop(self) -> None:
        self._stopped.set()
        with self._lock:
            if self._proc and self._proc.poll() is None:
                self._proc.kill()
            if self._stream is not None:
                try:
                    self._stream.abort()
                except Exception:
                    pass

    def reset(self) -> None:
        self._stopped.clear()
