# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The Windows port, stage 1: what differs between the two systems goes through oscompat,
and sound on Windows goes through PortAudio. These run on both systems; PortAudio itself is
a stand-in here, so the framing, stopping and errors are what's tested."""

import subprocess
import sys
import threading
import time
import types

import numpy as np
import pytest

from test_pages import HW, app, win  # noqa: F401  (fixtures)

from phosphor import audio, oscompat
from phosphor.vad import FRAME_SAMPLES, SAMPLE_RATE


# ---------------------------------------------------------------- oscompat
def test_folders_follow_each_systems_rules(monkeypatch, tmp_path):
    monkeypatch.setattr(oscompat, "WINDOWS", True)
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert oscompat.config_dir() == tmp_path / "Roaming" / "Phosphor"
    assert oscompat.data_dir() == tmp_path / "Local" / "Phosphor"
    monkeypatch.setattr(oscompat, "WINDOWS", False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert oscompat.config_dir() == tmp_path / "cfg" / "phosphor"
    assert oscompat.data_dir() == tmp_path / "data" / "phosphor"


def test_a_helper_starts_in_its_own_group_and_stops_with_it():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                         **oscompat.own_group())
    try:
        assert oscompat.alive(p.pid)
        assert oscompat.stop_group(p.pid)
        p.wait(timeout=10)
        assert oscompat.stopped_by_us(p.returncode)
        assert not oscompat.crashed(p.returncode)
        assert not oscompat.alive(p.pid) or p.poll() is not None
    finally:
        if p.poll() is None:
            p.kill()
    assert oscompat.stop_group(p.pid) is False  # already gone


def test_checking_a_process_never_ends_it():
    # os.kill(pid, 0) only asks on Linux; on Windows it would end the process
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        for _ in range(3):
            assert oscompat.alive(p.pid)
        assert p.poll() is None
        # A program that has only just been started can have no command line yet: on Linux
        # /proc/PID/cmdline is empty for a moment while the program is put in place. This
        # test failed on that once in about twenty full runs; asked straight after the
        # start, 9 of 400 answers were empty. Phosphor itself only asks this of a
        # llama-server that an earlier start left behind, never of a new one.
        deadline = time.monotonic() + 5
        while not (argv := oscompat.command_line(p.pid)) and time.monotonic() < deadline:
            time.sleep(0.01)
        assert any("python" in a.lower() for a in argv[:1])
    finally:
        p.kill()
        p.wait()


def test_exit_codes_are_read_per_system(monkeypatch):
    monkeypatch.setattr(oscompat, "WINDOWS", False)
    assert oscompat.crashed(-11) and not oscompat.crashed(-15) and not oscompat.crashed(1)
    assert oscompat.stopped_by_us(-15) and oscompat.stopped_by_us(-9)
    monkeypatch.setattr(oscompat, "WINDOWS", True)
    assert oscompat.crashed(0xC0000005)  # access violation
    assert not oscompat.crashed(1) and not oscompat.crashed(0xC000013A)
    assert oscompat.stopped_by_us(1) and oscompat.stopped_by_us(0xC000013A)


# ---------------------------------------------------------------- PortAudio sound
class _FakeIn:
    """Calls back with 30 ms of rising samples, from its own thread, like PortAudio."""
    made: list = []

    def __init__(self, samplerate, channels, dtype, blocksize, callback, finished_callback):
        assert (samplerate, channels, dtype, blocksize) == (SAMPLE_RATE, 1, "int16",
                                                            FRAME_SAMPLES)
        self.callback, self.finished = callback, finished_callback
        self.running = False
        _FakeIn.made.append(self)

    def start(self):
        self.running = True

        def run():
            n = 0
            while self.running and n < 5:
                block = (np.arange(FRAME_SAMPLES, dtype=np.int16) + n).tobytes()
                self.callback(memoryview(block), FRAME_SAMPLES, None, None)
                n += 1
                time.sleep(0.005)
        threading.Thread(target=run, daemon=True).start()

    def stop(self):
        self.running = False

    def close(self):
        pass


class _FakeOut:
    def __init__(self, samplerate, channels, dtype):
        self.rate, self.written, self.aborted, self.stopped = samplerate, [], False, False
        _FakeOut.last = self

    def start(self):
        pass

    def write(self, data):
        self.written.append(bytes(data))
        time.sleep(0.002)

    def stop(self):
        self.stopped = True

    def abort(self):
        self.aborted = True

    def close(self):
        pass


@pytest.fixture
def portaudio(monkeypatch):
    fake = types.SimpleNamespace(RawInputStream=_FakeIn, RawOutputStream=_FakeOut)
    monkeypatch.setattr(audio, "_sd", lambda: fake)
    return fake


def test_windows_picks_portaudio_and_linux_keeps_its_tools(monkeypatch):
    monkeypatch.setattr(audio, "WINDOWS", True)
    assert audio.uses_portaudio("auto")
    assert not audio.uses_portaudio("arecord -q -f S16_LE -r {rate}")  # a chosen command wins
    monkeypatch.setattr(audio, "WINDOWS", False)
    assert not audio.uses_portaudio("auto")
    assert audio.uses_portaudio("sounddevice")


def test_the_mic_gives_30ms_frames(portaudio):
    got = []
    rec = audio.Recorder(got.append, setting="sounddevice")
    assert rec.start()
    deadline = time.monotonic() + 5
    while len(got) < 5 and time.monotonic() < deadline:
        time.sleep(0.01)
    rec.stop()
    assert len(got) == 5 and all(f.dtype == np.int16 and len(f) == FRAME_SAMPLES for f in got)
    assert got[1][0] == 1  # each frame its own copy, in order
    assert rec.frames == 5


def test_an_unplugged_mic_is_reported_once(portaudio):
    why = []
    rec = audio.Recorder(lambda f: None, setting="sounddevice", on_stop=why.append)
    rec.start()
    _FakeIn.made[-1].finished()  # PortAudio ends the stream by itself
    _FakeIn.made[-1].finished()
    assert len(why) == 1 and "microphone stopped" in why[0]


def test_no_portaudio_says_so(monkeypatch):
    def missing():
        raise OSError("PortAudio library not found")
    monkeypatch.setattr(audio, "_sd", missing)
    rec = audio.Recorder(lambda f: None, setting="sounddevice")
    assert not rec.start() and "PortAudio" in rec.error
    with pytest.raises(RuntimeError, match="PortAudio"):
        audio.Player(setting="sounddevice").play(b"\0\0" * 100, 22050)


def test_speech_plays_in_pieces_and_stops_at_once(portaudio):
    heard = []
    p = audio.Player(setting="sounddevice", on_frame=heard.append)
    pcm = (np.ones(22050, dtype=np.int16) * 100).tobytes()  # one second
    assert p.play(pcm, 22050) is True
    out = _FakeOut.last
    assert b"".join(out.written) == pcm and out.stopped and not out.aborted
    assert len(out.written) == 25  # 40 ms pieces
    assert not heard[-1].any()  # the scope falls quiet at the end

    p2 = audio.Player(setting="sounddevice")
    t = threading.Thread(target=lambda: p2.play(pcm * 20, 22050))
    t.start()
    time.sleep(0.05)
    p2.stop()
    t.join(timeout=5)
    assert not t.is_alive() and _FakeOut.last.aborted
    assert len(_FakeOut.last.written) < 500  # cut off, not played to the end


def test_the_shell_channel_says_its_linux_only_without_a_pty(win, monkeypatch):
    from phosphor.ui import terminal
    monkeypatch.setattr(terminal, "pty", None)
    t = win.term
    t.run("bash")
    assert not t.proc.running
    assert any("Linux" in ln for ln in t.term_screen.display)
