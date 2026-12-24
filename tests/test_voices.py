# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The voice catalog, its licence rule, Kokoro, and /voice."""

import hashlib
import json
import threading
from http.server import ThreadingHTTPServer

import numpy as np
import pytest

from phosphor import config, getmodel, sums, voices
from phosphor.plugins import Registry, tts_kokoro

FREE = ("Apache-2.0", "MIT", "BSD", "CC0", "CC BY")


def _cfg(**tts):
    cfg = config.load(config.Path("/nonexistent/config.toml"))
    cfg["tts"].update(tts)
    return cfg


# ------------------------------------------------------------------ the rule

def test_every_listed_voice_is_free_to_use_weights_and_recordings():
    for files, lic in voices.PIPER_VOICES.values():
        assert lic.ok and lic.weights.startswith(FREE) and lic.data.startswith(FREE)
        assert "checked 2026" in lic.source
        assert all(f.license in ("MIT", "Apache-2.0") for f in files)
    assert voices.KOKORO_LICENCE.ok and voices.KOKORO_LICENCE.weights == "Apache-2.0"
    assert "commercial TTS" in voices.KOKORO_LICENCE.note  # the provenance is said, not hidden
    for name in voices.KOKORO_VOICES:
        assert voices.kokoro_voice_file(name).license == "Apache-2.0"
        assert name[:2] in ("af", "am", "bf", "bm")  # English: what espeak's phonemes suit


def test_voices_trained_on_restricted_recordings_are_flagged_not_listed():
    for start, lic in voices.FLAGGED_PIPER.items():
        assert not lic.ok and lic.note
        assert not any(stem.startswith(start) for stem in voices.PIPER_VOICES)
    lessac = voices.piper_licence(voices.VOICES_DIR / "en_US-lessac-medium.onnx")
    assert not lessac.ok and "research" in lessac.data
    unknown = voices.piper_licence(voices.VOICES_DIR / "de_DE-thorsten-medium.onnx")
    assert unknown.ok and "MODEL_CARD" in unknown.note


def test_the_default_is_kokoro_and_piper_defaults_to_libritts():
    cfg = _cfg()
    assert cfg["tts"]["backend"] == "kokoro"
    assert cfg["tts"]["piper_voice"].endswith("en_US-libritts_r-medium.onnx")
    example = (config.Path(__file__).parent.parent / "config.example.toml").read_text()
    assert 'backend = "kokoro"' in example and "lessac" not in example


# ------------------------------------------------------------------ files

def test_kokoro_needs_its_model_and_one_voice():
    cfg = _cfg(backend="kokoro", kokoro_voice="am_michael")
    got = voices.needed(cfg)
    assert [f.filename for f in got] == ["onnx/model.onnx", "voices/am_michael.bin"]
    assert voices.size_mb(got) == 326 and not voices.ready(cfg)
    for f in got:
        (voices.VOICES_DIR / f.local).parent.mkdir(parents=True, exist_ok=True)
        (voices.VOICES_DIR / f.local).write_bytes(b"x")
    assert voices.needed(cfg) == [] and voices.ready(cfg)
    small = _cfg(backend="kokoro", kokoro_model="model_quantized.onnx", kokoro_voice="nobody")
    assert voices.kokoro_choice(small) == ("model_quantized.onnx", "af_heart")
    assert voices.needed(small)[0].size_mb == 92


def test_an_old_install_keeps_lessac_until_it_chooses(monkeypatch):
    cfg = _cfg(backend="piper", piper_voice=str(voices.default_piper_path()))
    assert voices.needed(cfg)[0].filename.endswith("en_US-libritts_r-medium.onnx")
    (voices.VOICES_DIR / "en_US-lessac-medium.onnx").write_bytes(b"old")
    assert voices.piper_path(cfg).name == "en_US-lessac-medium.onnx"  # not mute
    assert voices.ready(cfg) and voices.needed(cfg) == []
    assert not voices.licence(cfg).ok  # and /voice says why it should change
    assert "Lessac" not in voices.describe(_cfg(backend="kokoro"))


def test_the_choice_is_remembered_and_wins_over_the_config():
    voices.save(backend="piper")
    voices.save(kokoro_voice="bf_emma")
    assert voices.saved() == {"backend": "piper", "kokoro_voice": "bf_emma"}
    cfg = voices.apply_saved(_cfg())
    assert cfg["tts"]["backend"] == "piper" and cfg["tts"]["kokoro_voice"] == "bf_emma"
    voices._choice_path().write_text("not json")
    assert voices.saved() == {}


class GitHandler(__import__("test_getmodel").Handler):
    """A small file Hugging Face keeps in git: no X-Linked-Etag, an oid in paths-info."""
    oid = ""

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = json.dumps([{"path": "x.onnx.json", "type": "file", "oid": GitHandler.oid,
                            "size": 1048576}]).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def git_hf(monkeypatch):
    import test_getmodel
    srv = ThreadingHTTPServer(("127.0.0.1", 0), GitHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(getmodel, "HF", f"http://127.0.0.1:{srv.server_address[1]}")
    blob = test_getmodel.BLOB
    GitHandler.oid = hashlib.sha1(f"blob {len(blob)}\0".encode() + blob).hexdigest()
    test_getmodel.Handler.hits, test_getmodel.Handler.fail = [], False
    yield srv
    srv.shutdown()


def test_a_git_kept_file_is_checked_by_its_git_object_id(git_hf, tmp_path):
    f = voices.PIPER_VOICES[voices.DEFAULT_PIPER][0][1]
    report = {}
    path = getmodel.download(f, tmp_path / "v", report=report, local_name="voice.json")
    assert path.name == "voice.json" and report["verified"] is True
    GitHandler.oid = "0" * 40
    with pytest.raises(OSError, match="arrived damaged"):
        getmodel.download(f, tmp_path / "w", local_name="voice.json")
    assert not list((tmp_path / "w").glob("voice.json*"))


def test_fetch_puts_voice_files_where_the_voice_looks(git_hf):
    cfg = _cfg(backend="kokoro", kokoro_voice="bm_george")
    paths = voices.fetch(voices.needed(cfg))
    assert [p.relative_to(voices.VOICES_DIR).as_posix() for p in paths] == [
        "kokoro/model.onnx", "kokoro/voices/bm_george.bin"]
    assert voices.ready(cfg)
    assert sums.read_sums(voices.VOICES_DIR / "kokoro")  # recorded like models


# ------------------------------------------------------------------ Kokoro

def test_phonemes_come_out_in_kokoro_s_vocabulary():
    pytest.importorskip("piper_tts")
    ph = tts_kokoro.phonemize("Hello there! I'm Phosphor, a voice for local AI.")
    assert "ˈ" in ph and "!" in ph and "," in ph and "  " not in ph
    assert all(c in tts_kokoro.VOCAB for c in ph)
    british = tts_kokoro.phonemize("Tomato, water.", "en")
    assert british != tts_kokoro.phonemize("Tomato, water.", "en-us")


def test_long_text_is_cut_at_pauses_within_the_model_s_limit():
    text = ("ðɪs ɪz ɐ lˈɔŋ sˈɛntəns, " * 40).strip()
    parts = tts_kokoro.chunks(text, 100)
    assert all(len(p) <= 100 for p in parts) and len(parts) > 5
    assert "".join(parts).replace(" ", "") == text.replace(" ", "")
    assert all(p.endswith(",") for p in parts[:-1])
    assert tts_kokoro.chunks("x" * 250, 100) == ["x" * 100, "x" * 100, "x" * 50]


def test_trim_keeps_the_sound_and_a_little_silence():
    a = np.zeros(24000, dtype=np.float32)
    a[10000:12000] = 0.5
    t = tts_kokoro.trim(a)
    assert len(t) == 2000 + 2 * 600 and np.abs(t).max() == 0.5
    assert tts_kokoro.trim(np.zeros(100, dtype=np.float32)).size == 0


class FakeSession:
    def __init__(self, names=("input_ids", "style", "speed"), speed_type="tensor(float)"):
        self.calls = []
        self.names = names
        self.speed_type = speed_type

    def get_inputs(self):
        class I:
            def __init__(s, n, t):
                s.name, s.type = n, t
        return [I(n, self.speed_type if n == "speed" else "tensor(float)") for n in self.names]

    def run(self, _outputs, feeds):
        self.calls.append(feeds)
        n = feeds[self.names[0]].shape[1]
        return [np.full((1, n * 300), 0.25, dtype=np.float32)]


def _kokoro_files(voice="af_heart", rows=510):
    model, vfile = voices.kokoro_paths(_cfg(kokoro_voice=voice))
    model.parent.mkdir(parents=True, exist_ok=True)
    vfile.parent.mkdir(parents=True, exist_ok=True)
    model.write_bytes(b"onnx")
    styles = np.arange(rows * 256, dtype=np.float32).reshape(rows, 1, 256) / 1e6
    styles.tofile(vfile)
    return styles


def test_kokoro_speaks_pcm_at_24k_with_the_style_for_its_length():
    styles = _kokoro_files()
    sess = FakeSession()
    tts = tts_kokoro.KokoroTTS(_cfg(), session_factory=lambda m, t: sess)
    pcm, rate = tts.synthesize("Hello there.")
    assert rate == 24000 and len(pcm) > 0 and len(pcm) % 2 == 0
    feeds = sess.calls[0]
    ids = feeds["input_ids"]
    assert ids.dtype == np.int64 and ids[0, 0] == 0 and ids[0, -1] == 0
    n = ids.shape[1] - 2
    assert np.array_equal(feeds["style"], styles[n - 1])  # one row per phoneme count
    assert feeds["speed"].dtype == np.float32 and feeds["speed"][0] == 1.0
    tts.synthesize("Hello there.", thought=True)
    assert sess.calls[-1]["speed"][0] > 1.1  # thoughts read faster, as with Piper
    assert tts.synthesize("") == (b"", 24000)


def test_kokoro_handles_older_exports_and_says_what_is_missing():
    with pytest.raises(FileNotFoundError, match="/voice kokoro"):
        tts_kokoro.KokoroTTS(_cfg(), session_factory=lambda m, t: FakeSession())
    _kokoro_files("bm_george")
    sess = FakeSession(("tokens", "style", "speed"), "tensor(int32)")
    tts = tts_kokoro.KokoroTTS(_cfg(kokoro_voice="bm_george"),
                               session_factory=lambda m, t: sess)
    assert tts.lang == "en"  # British voices get espeak's British English
    tts.synthesize("Good morning.")
    assert "tokens" in sess.calls[0] and sess.calls[0]["speed"].dtype == np.int32


def test_kokoro_runs_a_real_onnx_graph_with_the_published_inputs(tmp_path):
    onnx = pytest.importorskip("onnx")
    from onnx import TensorProto, helper
    # audio = tokens as floats / 1000 * speed: the same three inputs as the real model
    graph = helper.make_graph(
        [helper.make_node("Cast", ["input_ids"], ["f"], to=TensorProto.FLOAT),
         helper.make_node("Constant", [], ["k"], value=helper.make_tensor(
             "k", TensorProto.FLOAT, [], [0.001])),
         helper.make_node("Mul", ["f", "k"], ["g"]),
         helper.make_node("Mul", ["g", "speed"], ["h"]),
         helper.make_node("ReduceMean", ["style"], ["m"], keepdims=0),
         helper.make_node("Add", ["h", "m"], ["waveform"])],
        "fake-kokoro",
        [helper.make_tensor_value_info("input_ids", TensorProto.INT64, [1, None]),
         helper.make_tensor_value_info("style", TensorProto.FLOAT, [1, 256]),
         helper.make_tensor_value_info("speed", TensorProto.FLOAT, [1])],
        [helper.make_tensor_value_info("waveform", TensorProto.FLOAT, None)])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 8
    _kokoro_files()
    path, _ = voices.kokoro_paths(_cfg())
    onnx.save(model, str(path))
    tts = tts_kokoro.KokoroTTS(_cfg(kokoro_threads=1))
    pcm, rate = tts.synthesize("Phosphor.")
    samples = np.frombuffer(pcm, dtype="<i2")
    assert rate == 24000 and samples.size > 3 and samples.max() > 0


# ------------------------------------------------------------------ the registry

def test_a_missing_download_falls_back_to_a_voice_that_is_here():
    reg = Registry()

    def missing(cfg):
        raise FileNotFoundError("Kokoro isn't downloaded yet.")

    class Piper:
        name = "en_US-libritts_r-medium"
    reg.add_tts("kokoro", missing)
    reg.add_tts("piper", lambda cfg: Piper())
    tts = reg.make_tts(_cfg(backend="kokoro"))
    assert isinstance(tts, Piper) and "Speaking with piper" in tts.fallback_note
    reg.add_tts("piper", missing)
    with pytest.raises(FileNotFoundError):
        reg.make_tts(_cfg(backend="kokoro"))
    reg.add_tts("kokoro", lambda cfg: (_ for _ in ()).throw(ValueError("broken file")))
    with pytest.raises(ValueError):  # a broken voice is an error, not a silent swap
        reg.make_tts(_cfg(backend="kokoro"))


def test_get_voice_fetches_kokoro_and_refuses_nothing_silently(monkeypatch, capsys):
    from phosphor import __main__ as cli
    got = []

    def fake_fetch(files, progress=None, cancel=None):
        got.extend(f.filename for f in files)
        return [voices.VOICES_DIR / f.local for f in files]
    monkeypatch.setattr(voices, "fetch", fake_fetch)
    assert cli.get_voice("kokoro:am_puck", _cfg()) == 0
    assert got == ["onnx/model.onnx", "voices/am_puck.bin"]
    assert cli.get_voice(voices.DEFAULT_PIPER, _cfg()) == 0
    assert got[-2:] == [f.filename for f in voices.PIPER_VOICES[voices.DEFAULT_PIPER][0]]
    calls = []
    monkeypatch.setattr(cli.subprocess, "call", lambda cmd: calls.append(cmd) or 0)
    assert cli.get_voice("en_US-lessac-medium", _cfg()) == 0
    out = capsys.readouterr().out
    assert "isn't on Phosphor's list" in out and "research only" in out
    assert calls and "piper.download_voices" in calls[0]


# ------------------------------------------------------------------ /voice and /licence

from test_pages import HW, app, printed, pump, win  # noqa: E402,F401  (fixtures)


def test_voice_command_shows_the_licence_and_the_choices(app, win):
    win.cfg["tts"]["backend"] = "piper"
    (voices.VOICES_DIR / "en_US-lessac-medium.onnx").write_bytes(b"old")
    win.cfg["tts"]["piper_voice"] = str(voices.VOICES_DIR / "en_US-lessac-medium.onnx")
    win._send_text("/voice")
    text = printed(win)
    assert "## VOICE: Piper en_US-lessac-medium" in text and "research use only" in text
    assert "NOTE" in text and "kokoro   most natural" in text and "326 MB to fetch" in text
    win._send_text("/voice list")
    assert "am_michael" in printed(win) and "bf_emma" in printed(win)
    win._send_text("/voice kokoro nobdy")
    assert "No Kokoro voice 'nobdy'" in printed(win)


def test_voice_kokoro_fetches_switches_and_remembers(app, win, monkeypatch):
    got, reloads = [], []

    def fake_fetch(files, progress=None, cancel=None):
        for f in files:
            dest = voices.VOICES_DIR / f.local
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"x")
            got.append(f.filename)
        return []
    monkeypatch.setattr(voices, "fetch", fake_fetch)
    monkeypatch.setattr(win.engine, "reload_voice", lambda: reloads.append(1))
    win._send_text("/voice kokoro am_michael")
    assert pump(app, lambda: "Voice: Kokoro am_michael" in printed(win))
    assert got == ["onnx/model.onnx", "voices/am_michael.bin"] and reloads == [1]
    assert "Weights Apache-2.0" in printed(win)
    assert voices.saved() == {"backend": "kokoro", "kokoro_voice": "am_michael"}
    win._send_text("/voice bf_emma")
    assert pump(app, lambda: "Voice: Kokoro bf_emma" in printed(win))
    win._send_text("/voice small")
    assert pump(app, lambda: "8-bit" in printed(win))
    assert voices.saved()["kokoro_model"] == "model_quantized.onnx"


def test_a_failed_voice_download_changes_nothing(app, win, monkeypatch):
    def broken(files, progress=None, cancel=None):
        raise OSError("could not reach Hugging Face: offline")
    monkeypatch.setattr(voices, "fetch", broken)
    before = dict(win.cfg["tts"])
    win._send_text("/voice kokoro")
    assert pump(app, lambda: "didn't download" in printed(win))
    assert win.cfg["tts"] == before and voices.saved() == {}


def test_voice_test_times_the_voice(app, win, monkeypatch):
    win._send_text("/voice test")
    assert "No voice is loaded" in printed(win)

    class Quick:
        def synthesize(self, text, thought=False):
            return b"\0\0" * 48000, 24000  # 2 s of speech
    win.engine.tts = Quick()
    win._send_text("/voice test")
    assert pump(app, lambda: "2.0 s of speech" in printed(win))
    assert "faster than speech" in " ".join(printed(win).split())  # however it wraps


def test_licence_command_says_what_phosphor_is(app, win):
    win._send_text("/licence")
    text = printed(win)
    assert "GPL-3.0-or-later" in text and "Dennis Godowsky" in text
    assert "TRADEMARKS.md" in text and "docs/LICENSING.md" in text
    win._send_text("/license")  # either spelling
    assert printed(win).count("## LICENCE") == 2
