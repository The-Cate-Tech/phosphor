# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Speech to text on whichever Whisper engine the system has (0.21.0): faster-whisper, or
whisper.cpp through pywhispercpp (what Fedora ships). Tested with stand-ins here; the real
whisper.cpp was run on Fedora 45 by hand (docs/TESTING.md)."""
import io
import sys
import types
import wave

import numpy as np
import pytest

from phosphor import config, link, plugins, whisper_models
from phosphor.plugins import stt_whispercpp


def _installed(monkeypatch, *modules):
    """Only these speech libraries are installed, whatever this machine really has."""
    real = plugins.importlib.util.find_spec

    def find(name, *a, **k):
        if name in ("faster_whisper", "pywhispercpp"):
            return object() if name in modules else None
        return real(name, *a, **k)
    monkeypatch.setattr(plugins.importlib.util, "find_spec", find)
    monkeypatch.setattr(stt_whispercpp.importlib.util, "find_spec", find)


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(whisper_models, "DATA_DIR", tmp_path)
    c = config.load(tmp_path / "none.toml")
    c["stt"]["model"] = "tiny.en"
    return c


def test_the_engine_that_is_installed_is_the_one_used(monkeypatch, cfg):
    _installed(monkeypatch, "faster_whisper", "pywhispercpp")
    assert plugins.stt_backend(cfg) == "faster-whisper"      # as config.toml says
    cfg["stt"]["backend"] = "whisper.cpp"
    assert plugins.stt_backend(cfg) == "whisper.cpp"
    _installed(monkeypatch, "pywhispercpp")                  # Fedora: only whisper.cpp
    cfg["stt"]["backend"] = "faster-whisper"
    assert plugins.stt_backend(cfg) == "whisper.cpp"
    _installed(monkeypatch, "faster_whisper")
    cfg["stt"]["backend"] = "whisper.cpp"
    assert plugins.stt_backend(cfg) == "faster-whisper"
    cfg["stt"]["backend"] = "my-own-plugin"                  # a plugin is taken as named
    assert plugins.stt_backend(cfg) == "my-own-plugin"


def test_no_speech_library_is_said_in_a_sentence(monkeypatch, cfg):
    """Not "ModuleNotFoundError: No module named 'faster_whisper'"."""
    _installed(monkeypatch)
    reg = plugins.load_registry()
    assert "whisper.cpp" in reg.stt and "faster-whisper" in reg.stt
    with pytest.raises(RuntimeError, match="neither is installed"):
        reg.make_stt(cfg)
    from phosphor import howinstalled
    monkeypatch.setattr(howinstalled, "system_build", lambda: True)
    with pytest.raises(RuntimeError, match="sudo dnf install python3-pywhispercpp"):
        reg.make_stt(cfg)


class FakeModel:
    made = []

    def __init__(self, path, **kw):
        self.path, self.kw, self.heard = path, kw, []
        FakeModel.made.append(self)

    def transcribe(self, samples, **params):
        self.heard.append((samples, params))
        seg = types.SimpleNamespace
        return [seg(text=" Hello there. "), seg(text="General Kenobi.")]


@pytest.fixture
def whispercpp(monkeypatch):
    """pywhispercpp is 'installed': a stand-in that records what it was asked."""
    FakeModel.made.clear()
    pkg, model = types.ModuleType("pywhispercpp"), types.ModuleType("pywhispercpp.model")
    model.Model = FakeModel
    pkg.model = model
    monkeypatch.setitem(sys.modules, "pywhispercpp", pkg)
    monkeypatch.setitem(sys.modules, "pywhispercpp.model", model)
    _installed(monkeypatch, "pywhispercpp")
    return FakeModel


def test_whisper_cpp_transcribes_with_phosphors_own_model_file(whispercpp, cfg, tmp_path,
                                                             monkeypatch):
    (tmp_path / "whisper").mkdir()
    kept = tmp_path / "whisper" / "ggml-tiny.en.bin"
    kept.write_bytes(b"ggml")
    monkeypatch.setattr(stt_whispercpp, "fetch", lambda *a, **k: pytest.fail("no download"))
    assert whisper_models.installed(engine="whisper.cpp") == ["tiny.en"]
    assert whisper_models.installed() == []      # faster-whisper's kind: none
    assert stt_whispercpp.is_cached(cfg)
    stt = plugins.load_registry().make_stt(cfg)
    assert isinstance(stt, stt_whispercpp.WhisperCppSTT)
    made = whispercpp.made[0]
    assert made.path == str(kept) and made.kw["n_threads"] >= 2
    assert made.kw["print_progress"] is False and "whisper.cpp" in stt.where
    audio = (np.sin(np.arange(8000) / 20) * 9000).astype(np.int16)   # half a second
    assert stt.transcribe(audio) == "Hello there. General Kenobi."
    samples, params = made.heard[0]
    assert samples.dtype == np.float32 and abs(samples).max() <= 1.0
    assert len(samples) == 16000                 # padded: whisper.cpp wants a second
    assert params == {}                          # an English-only model takes no language
    assert stt.transcribe(np.zeros(0, np.int16)) == "" and len(made.heard) == 1
    # a model for every language is told which, or asked to find out
    (tmp_path / "whisper" / "ggml-base.bin").write_bytes(b"ggml")
    cfg["stt"]["model"], cfg["stt"]["language"] = "base", "de"
    stt = plugins.load_registry().make_stt(cfg)
    stt.transcribe(audio)
    assert whispercpp.made[1].heard[0][1] == {"language": "de"}


def test_a_missing_model_is_fetched_checked_and_a_strange_name_refused(whispercpp, cfg,
                                                                      tmp_path, monkeypatch):
    from phosphor import getmodel
    asked = []

    def download(what, folder, **kw):
        asked.append((what.repo, what.filename, folder, kw))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / what.filename).write_bytes(b"ggml")
        return folder / what.filename

    monkeypatch.setattr(getmodel, "download", download)
    assert not stt_whispercpp.is_cached(cfg)
    plugins.load_registry().make_stt(cfg)
    repo, name, folder, kw = asked[0]
    assert (repo, name) == ("ggerganov/whisper.cpp", "ggml-tiny.en.bin")
    assert folder == tmp_path / "whisper" and kw["require"] is True   # no checksum: not used
    assert stt_whispercpp.is_cached(cfg)
    cfg["stt"]["model"] = "distil-large-v3"       # faster-whisper has it, whisper.cpp doesn't
    with pytest.raises(OSError, match="whisper.cpp has no 'distil-large-v3'"):
        plugins.load_registry().make_stt(cfg)
    assert len(asked) == 1


def test_whisper_command_lists_for_the_engine_in_use(whispercpp, cfg, tmp_path):
    from phosphor.ui.commands import Commands
    said = []
    win = types.SimpleNamespace(cfg=cfg, engine=types.SimpleNamespace(stt="loaded"))
    c = Commands.__new__(Commands)
    c.win = win
    c.out = lambda text, kind="": said.append(text)
    c.say = lambda text: said.append(text)
    c.cmd_whisper("")
    assert "with whisper.cpp" in said[-1] and "fetched from Hugging Face and checked" in said[-1]
    c.cmd_whisper("distil-large-v3")
    assert "for whisper.cpp" in said[-1] and cfg["stt"]["model"] == "tiny.en"
    c.cmd_whisper("base.en")
    assert cfg["stt"]["model"] == "base.en" and win.engine.stt is None
    assert "fetched and checked the first time you talk" in said[-1]


# ------------------------------------------------------------------ audio from a phone
def _wav(rate, width, chans, seconds=0.5):
    n = int(rate * seconds)
    tone = np.sin(np.arange(n) * 2 * np.pi * 440 / rate)
    if width == 1:
        raw = ((tone * 46) + 128).astype(np.uint8)
    elif width == 2:
        raw = (tone * 12000).astype("<i2")
    elif width == 3:
        v = (tone * 12000 * 256).astype("<i4")
        raw = np.stack([v & 255, (v >> 8) & 255, (v >> 16) & 255], axis=1).astype(np.uint8)
    else:
        raw = (tone * 12000 * 65536).astype("<i4")
    if chans > 1:
        raw = np.repeat(raw.reshape(n, -1), chans, axis=0).reshape(n * chans, -1)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(chans)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(raw.tobytes())
    return buf.getvalue()


@pytest.mark.parametrize("rate, width, chans", [(16000, 2, 1), (48000, 2, 2), (44100, 2, 1),
                                                (8000, 1, 1), (48000, 3, 2), (22050, 4, 1)])
def test_any_plain_wav_is_decoded_without_another_library(monkeypatch, rate, width, chans):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    monkeypatch.setitem(sys.modules, "faster_whisper.audio", None)
    monkeypatch.setattr(link.shutil, "which", lambda name: None)
    out = link.decode_audio(_wav(rate, width, chans), ".wav")
    assert out.dtype == np.float32 and abs(len(out) - 8000) <= 2      # half a second at 16 kHz
    assert 5000 < abs(out).max() < 14000                               # int16 range kept


def test_other_formats_use_ffmpeg_when_pyav_is_not_installed(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    monkeypatch.setitem(sys.modules, "faster_whisper.audio", None)
    pcm = (np.arange(3200) % 200).astype("<i2").tobytes()
    ran = []

    def run(cmd, **kw):
        ran.append((cmd, kw))
        return types.SimpleNamespace(returncode=0, stdout=pcm, stderr=b"")

    monkeypatch.setattr(link.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(link.subprocess, "run", run)
    out = link.decode_audio(b"OggS not really", ".ogg")
    assert len(out) == 3200 and out.dtype == np.float32
    cmd, kw = ran[0]
    assert cmd[0] == "/usr/bin/ffmpeg" and "-nostdin" in cmd and cmd[-1] == "-"
    assert cmd[cmd.index("-ar") + 1] == "16000" and cmd[cmd.index("-i") + 1].endswith(".ogg")
    assert kw["stdin"] == link.subprocess.DEVNULL
    import os
    assert not os.path.exists(cmd[cmd.index("-i") + 1])     # the scratch file is gone
    monkeypatch.setattr(link.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="WAV recordings only"):
        link.decode_audio(b"OggS not really", ".ogg")
