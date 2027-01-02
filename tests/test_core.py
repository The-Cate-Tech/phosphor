# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
import threading
import time

import numpy as np
import pytest

from phosphor import config
from phosphor.engine import IDLE, LISTENING, Callbacks, VoiceEngine
from phosphor.llm import StrataClient
from phosphor.textproc import SentenceChunker, ThinkSplitter, clean_for_speech
from phosphor.vad import FRAME_SAMPLES, Endpointer

from mock_strata import ANSWER, MODEL, THOUGHT, serve


# ------------------------------------------------------------------ text

def test_think_splitter_handles_tags_split_across_chunks():
    sp = ThinkSplitter()
    text = "<think>plan it out</think>Here is the answer."
    out = []
    for i in range(0, len(text), 3):
        out += sp.feed(text[i:i + 3])
    out += sp.flush()
    thought = "".join(t for k, t in out if k == "thought")
    answer = "".join(t for k, t in out if k == "answer")
    assert thought == "plan it out"
    assert answer == "Here is the answer."


def test_think_splitter_plain_answer_passes_through():
    sp = ThinkSplitter()
    out = sp.feed("No reasoning here <b> at all.") + sp.flush()
    assert "".join(t for _, t in out) == "No reasoning here <b> at all."
    assert all(k == "answer" for k, _ in out)


def test_sentence_chunker():
    ch = SentenceChunker(max_chars=40)
    out = []
    for piece in ["Hello there. How", " are you? I am fine", " thanks"]:
        out += ch.feed(piece)
    out += ch.flush()
    assert out == ["Hello there.", "How are you?", "I am fine thanks"]


def test_sentence_chunker_breaks_long_runs():
    ch = SentenceChunker(max_chars=30)
    out = ch.feed("word " * 20) + ch.flush()
    assert all(len(p) <= 30 for p in out)
    assert " ".join(out).split() == ["word"] * 20


def test_clean_for_speech_strips_markdown():
    md = "## Title\n- **bold** item\n- `code` and [a link](http://x.y)\n```py\nprint(1)\n```"
    out = clean_for_speech(md)
    for bad in ("#", "*", "`", "](", "print(1)"):
        assert bad not in out
    assert "bold item" in out and "a link" in out


# ------------------------------------------------------------------ VAD

def _tone(ms, amp, rng):
    n = 16 * ms
    t = np.arange(n) / 16000
    sig = amp * np.sin(2 * np.pi * 220 * t) + rng.normal(0, 0.002, n)
    return (np.clip(sig, -1, 1) * 32767).astype(np.int16)


def _frames(audio):
    for i in range(0, len(audio) - FRAME_SAMPLES + 1, FRAME_SAMPLES):
        yield audio[i:i + FRAME_SAMPLES]


def test_endpointer_detects_one_turn():
    rng = np.random.default_rng(0)
    audio = np.concatenate([
        _tone(1000, 0.0, rng),   # room noise only: learns the floor
        _tone(1200, 0.2, rng),   # speech
        _tone(300, 0.0, rng),    # short pause: must NOT end the turn
        _tone(600, 0.2, rng),    # more speech
        _tone(1500, 0.0, rng),   # long silence: ends the turn
    ])
    ep = Endpointer(end_silence_ms=900)
    events = []
    for f in _frames(audio):
        events += ep.feed(f)
    kinds = [k for k, _ in events]
    assert kinds == ["start", "end"], kinds
    turn_audio = events[1][1]
    # 1.2 s + 0.3 s + 0.6 s of speech plus pre-roll and trailing silence
    assert 2.0 < len(turn_audio) / 16000 < 3.5


def test_endpointer_ignores_short_blip():
    rng = np.random.default_rng(1)
    audio = np.concatenate([_tone(1000, 0.0, rng), _tone(120, 0.3, rng), _tone(1500, 0.0, rng)])
    ep = Endpointer(end_silence_ms=900, min_speech_ms=300)
    kinds = [k for f in _frames(audio) for k, _ in ep.feed(f)]
    assert "end" not in kinds


def test_endpointer_caps_long_utterance():
    rng = np.random.default_rng(2)
    audio = np.concatenate([_tone(800, 0.0, rng), _tone(4000, 0.2, rng)])
    ep = Endpointer(max_utterance_s=2.0)
    kinds = [k for f in _frames(audio) for k, _ in ep.feed(f)]
    assert kinds.count("end") >= 1


# ------------------------------------------------------------------ LLM client

@pytest.mark.parametrize("style", ["tags", "field"])
def test_stream_separates_thoughts_and_answer(style):
    srv, handler, url = serve(style)
    try:
        client = StrataClient(url)
        assert client.ping() == MODEL
        thought, answer, done = "", "", None
        for kind, payload in client.stream_chat([{"role": "user", "content": "hi"}]):
            if kind == "thought":
                thought += payload
            elif kind == "answer":
                answer += payload
            else:
                done = payload
        assert thought == THOUGHT
        assert answer == ANSWER
        assert done["model"] == MODEL and done["pieces"] > 5
        assert handler.requests[-1]["stream"] is True
    finally:
        srv.shutdown()


def test_stream_cancel_stops_early():
    srv, _, url = serve("field", delay=0.02)
    try:
        cancel = threading.Event()
        got = 0
        for kind, payload in StrataClient(url).stream_chat([{"role": "user", "content": "x"}],
                                                           cancel=cancel):
            if kind == "done":
                assert payload["cancelled"]
                break
            got += 1
            if got == 3:
                cancel.set()
        assert got < 10
    finally:
        srv.shutdown()


def test_ping_offline_returns_none():
    assert StrataClient("http://127.0.0.1:9").ping() is None


# ------------------------------------------------------------------ engine

class FakeSTT:
    def __init__(self, text="what is a mixture of experts model"):
        self.text = text
        self.calls = 0

    def transcribe(self, audio):
        self.calls += 1
        return self.text


class FakeTTS:
    def __init__(self):
        self.spoken = []

    def synthesize(self, text, thought=False):
        self.spoken.append((text, thought))
        return b"\0\0" * 100, 22050


class FakePlayer:
    def __init__(self):
        self.played = 0
        self._stopped = threading.Event()

    def play(self, pcm, rate):
        self.played += 1
        time.sleep(0.01)
        return True

    def stop(self):
        self._stopped.set()

    def reset(self):
        self._stopped.clear()


class FakeRecorder:
    instance = None

    def __init__(self, on_frame, setting):
        self.on_frame = on_frame
        self.error = None
        FakeRecorder.instance = self

    def start(self):
        return True

    def stop(self):
        pass


class Reg:
    def __init__(self, stt, tts):
        self.stt_obj, self.tts_obj = stt, tts

    def make_stt(self, cfg):
        return self.stt_obj

    def make_tts(self, cfg):
        return self.tts_obj


def _wait(pred, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.01)
    return False


def _engine(url, stt, tts, **voice):
    cfg = config.load(config.CONFIG_DIR / "does-not-exist.toml")
    cfg["strata"]["url"] = url
    cfg["voice"].update(voice)
    states, events = [], []
    cb = Callbacks(
        state=states.append,
        user_text=lambda t: events.append(("you", t)),
        thought=lambda t: events.append(("thought", t)),
        answer=lambda t: events.append(("answer", t)),
        turn_done=lambda s: events.append(("done", s)),
        error=lambda m: events.append(("error", m)),
    )
    eng = VoiceEngine(cfg, Reg(stt, tts), cb, recorder_factory=FakeRecorder,
                      player=FakePlayer())
    eng.stt, eng.tts = stt, tts
    return eng, states, events


def test_voice_turn_end_to_end():
    srv, handler, url = serve("tags")
    stt, tts = FakeSTT(), FakeTTS()
    eng, states, events = _engine(url, stt, tts, speak_thoughts=True)
    try:
        assert eng.set_listening(True)
        rng = np.random.default_rng(3)
        audio = np.concatenate([_tone(800, 0.0, rng), _tone(1000, 0.2, rng),
                                _tone(1200, 0.0, rng)])
        for f in _frames(audio):
            FakeRecorder.instance.on_frame(f)
        assert _wait(lambda: any(k == "done" for k, _ in events))
        assert _wait(lambda: eng.state == LISTENING and eng.player.played > 0)
        assert stt.calls == 1
        assert ("you", stt.text) in events
        assert "".join(t for k, t in events if k == "answer") == ANSWER
        # thoughts are spoken first, then the answer, in order
        kinds = [th for _, th in tts.spoken]
        assert kinds[0] is True and kinds[-1] is False
        assert kinds == sorted(kinds, reverse=True)
        spoken_answer = " ".join(t for t, th in tts.spoken if not th)
        assert spoken_answer.split() == ANSWER.split()
        for s in ("hearing", "transcribing", "thinking", "speaking"):
            assert s in states, (s, states)
        # history keeps the exchange for the next turn
        assert [m["role"] for m in eng.history] == ["user", "assistant"]
        # the system prompt asked for plain speech
        assert handler.requests[-1]["messages"][0]["role"] == "system"
    finally:
        eng.shutdown()
        srv.shutdown()


def test_mic_ignored_while_speaking_without_barge_in():
    srv, _, url = serve("field", delay=0.01)
    stt, tts = FakeSTT(), FakeTTS()
    eng, states, events = _engine(url, stt, tts, barge_in=False)
    try:
        eng.set_listening(True)
        eng.send_text("hello")
        assert _wait(lambda: eng.state in ("thinking", "speaking"))
        rng = np.random.default_rng(4)
        for f in _frames(np.concatenate([_tone(1000, 0.3, rng), _tone(1200, 0.0, rng)])):
            FakeRecorder.instance.on_frame(f)
        assert _wait(lambda: any(k == "done" for k, _ in events))
        assert stt.calls == 0  # the speaker's own voice was not transcribed
    finally:
        eng.shutdown()
        srv.shutdown()


def test_cancel_returns_to_rest_and_drops_question():
    srv, _, url = serve("field", delay=0.05)
    eng, states, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.send_text("tell me a long story")
        assert _wait(lambda: eng.state == "thinking")
        time.sleep(0.15)
        eng.cancel()
        assert _wait(lambda: eng.state == IDLE)
        time.sleep(0.3)
        assert eng.history == []
    finally:
        eng.shutdown()
        srv.shutdown()


def test_typed_text_without_voice_output():
    srv, _, url = serve("tags")
    tts = FakeTTS()
    eng, states, events = _engine(url, FakeSTT(), tts, speak_replies=False)
    eng.speak_replies = False
    try:
        eng.send_text("hi")
        assert _wait(lambda: any(k == "done" for k, _ in events))
        assert _wait(lambda: eng.state == IDLE)
        assert tts.spoken == []
    finally:
        eng.shutdown()
        srv.shutdown()


def test_config_merge(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[voice]\nend_silence_ms = 1200\n[ui]\nphosphor = "amber"\n')
    cfg = config.load(p)
    assert cfg["voice"]["end_silence_ms"] == 1200
    assert cfg["voice"]["sensitivity"] == 3.0  # untouched defaults survive
    assert cfg["ui"]["phosphor"] == "amber"


# ------------------------------------------------------------------ audio plumbing

def test_recorder_reads_30ms_frames_from_command(tmp_path):
    import sys
    from phosphor.audio import Recorder
    frames = []
    cmd = (f"{sys.executable} -c \"import sys; sys.stdout.buffer.write(bytes(960*10)); "
           f"sys.stdout.flush()\"")
    rec = Recorder(frames.append, cmd)
    assert rec.start()
    assert _wait(lambda: len(frames) == 10)
    assert all(f.dtype == np.int16 and f.size == 480 for f in frames)
    rec.stop()


def test_what_a_recorder_wrote_before_it_ended_is_still_heard():
    # The program writes ten frames and is gone at once; whoever listens is slow. Before,
    # reading stopped with the program, and all but the first frames were dropped: this
    # test and the one above failed now and then on a busy machine.
    import sys
    from phosphor.audio import Recorder
    frames, said = [], []

    def slow(f):
        frames.append(f)
        time.sleep(0.05)

    cmd = (f"{sys.executable} -c \"import sys; sys.stdout.buffer.write(bytes(960*10)); "
           f"sys.stdout.flush()\"")
    rec = Recorder(slow, cmd, on_stop=said.append)
    assert rec.start()
    assert _wait(lambda: said)
    assert len(frames) == 10
    assert "stopped after 0 s" in said[0]          # ten frames of 30 ms, counted: not "before any sound"


def test_a_recorder_that_ends_in_the_middle_of_a_frame_drops_only_that_piece():
    import sys
    from phosphor.audio import Recorder
    frames, said = [], []
    cmd = (f"{sys.executable} -c \"import sys; sys.stdout.buffer.write(bytes(960*2 + 500)); "
           f"sys.stdout.flush()\"")
    rec = Recorder(frames.append, cmd, on_stop=said.append)
    assert rec.start()
    assert _wait(lambda: said)
    assert [f.size for f in frames] == [480, 480]


def test_player_pipes_pcm_to_command(tmp_path):
    from phosphor.audio import Player
    out = tmp_path / "out.raw"
    player = Player(f"dd of={out} status=none")
    assert player.play(b"\x01\x02" * 500, 22050)
    assert out.read_bytes() == b"\x01\x02" * 500


def test_player_stop_cuts_playback(tmp_path):
    from phosphor.audio import Player
    player = Player("sleep 5")
    t0 = time.time()
    threading.Timer(0.2, player.stop).start()
    assert player.play(b"\0" * 100, 22050) is False
    assert time.time() - t0 < 2


def test_registry_has_builtin_backends(tmp_path):
    from phosphor.plugins import load_registry
    plugin = tmp_path / "mine.py"
    plugin.write_text("def register(reg):\n    reg.add_tts('mine', lambda cfg: 'ok')\n")
    bad = tmp_path / "broken.py"
    bad.write_text("raise RuntimeError('boom')\n")
    reg = load_registry(tmp_path)
    assert {"faster-whisper"} <= set(reg.stt)
    assert {"piper", "espeak", "none", "mine"} <= set(reg.tts)
    assert any("broken.py" in e for e in reg.errors)


def test_example_config_parses_and_matches_defaults():
    from pathlib import Path
    cfg = config.load(Path(__file__).parent.parent / "config.example.toml")
    d = config.DEFAULTS
    for section in ("strata", "voice", "stt", "tts", "tools", "lmstudio", "ui"):
        for key, value in cfg[section].items():
            if key in ("piper_voice", "system_prompt"):
                continue
            assert key in d[section], (section, key)
            assert value == d[section][key], (section, key, value)


def test_second_model_load_is_not_dropped():
    class SlowTTS(FakeTTS):
        def __init__(self):
            time.sleep(0.3)
            super().__init__()

    class SlowReg:
        def make_stt(self, cfg):
            return FakeSTT()

        def make_tts(self, cfg):
            return SlowTTS()

    cfg = config.load(config.CONFIG_DIR / "does-not-exist.toml")
    eng = VoiceEngine(cfg, SlowReg(), Callbacks(), recorder_factory=FakeRecorder,
                      player=FakePlayer())
    try:
        eng.load_models(need_stt=False)   # startup: voice only
        eng.load_models(need_stt=True)    # VOICE switched on right away
        assert _wait(lambda: eng.stt is not None and eng.tts is not None)
    finally:
        eng.shutdown()


def test_speech_waits_for_whisper_to_finish_loading():
    class SlowSTT(FakeSTT):
        def __init__(self):
            time.sleep(0.6)
            super().__init__("hello there")

    class SlowReg:
        def make_stt(self, cfg):
            return SlowSTT()

        def make_tts(self, cfg):
            return FakeTTS()

    srv, _, url = serve("field")
    cfg = config.load(config.CONFIG_DIR / "does-not-exist.toml")
    cfg["strata"]["url"] = url
    events = []
    cb = Callbacks(user_text=lambda t: events.append(("you", t)),
                   turn_done=lambda s: events.append(("done",)),
                   error=lambda m: events.append(("error", m)),
                   info=lambda m: events.append(("info", m)))
    eng = VoiceEngine(cfg, SlowReg(), cb, recorder_factory=FakeRecorder, player=FakePlayer())
    try:
        eng.ptt_press()                      # starts loading Whisper
        rng = np.random.default_rng(5)
        for f in _frames(_tone(800, 0.2, rng)):
            FakeRecorder.instance.on_frame(f)
        eng.ptt_release()                    # done talking before Whisper is ready
        assert _wait(lambda: ("done",) in events, timeout=8)
        assert ("you", "hello there") in events
        assert not [e for e in events if e[0] == "error"]
    finally:
        eng.shutdown()
        srv.shutdown()


def test_whisper_load_failure_is_reported_with_the_reason():
    class BrokenReg:
        def make_stt(self, cfg):
            raise RuntimeError("model file missing")

        def make_tts(self, cfg):
            return FakeTTS()

    cfg = config.load(config.CONFIG_DIR / "does-not-exist.toml")
    errors = []
    eng = VoiceEngine(cfg, BrokenReg(), Callbacks(error=errors.append),
                      recorder_factory=FakeRecorder, player=FakePlayer())
    try:
        eng.ptt_press()
        rng = np.random.default_rng(6)
        for f in _frames(_tone(800, 0.2, rng)):
            FakeRecorder.instance.on_frame(f)
        eng.ptt_release()
        assert _wait(lambda: any("model file missing" in e for e in errors), timeout=5)
        assert _wait(lambda: eng.state == IDLE)
    finally:
        eng.shutdown()


def test_starting_never_downloads_whisper_talking_does(monkeypatch):
    """The preload at startup loads Whisper only when its model is on disk; the first
    time you talk fetches it (what the SET UP screen promises)."""
    from phosphor.plugins import stt_faster_whisper, stt_whispercpp
    made = []

    def cached(yes: bool) -> None:  # whichever speech engine this system has
        monkeypatch.setattr(stt_faster_whisper, "is_cached", lambda cfg: yes)
        monkeypatch.setattr(stt_whispercpp, "is_cached", lambda cfg: yes)

    class Reg:
        def make_stt(self, cfg):
            made.append("stt")
            return FakeSTT()

        def make_tts(self, cfg):
            return FakeTTS()

    cfg = config.load(config.CONFIG_DIR / "does-not-exist.toml")
    cfg["tts"]["backend"] = "none"
    infos = []
    cached(False)
    eng = VoiceEngine(cfg, Reg(), Callbacks(info=infos.append), recorder_factory=FakeRecorder,
                      player=FakePlayer())
    try:
        eng.load_models(need_stt=True, stt_cached_only=True)  # startup
        assert _wait(lambda: any("first time you talk" in m for m in infos))
        assert eng.stt is None and made == []
        eng.ptt_press()  # talking: now it loads (and would download)
        assert _wait(lambda: eng.stt is not None) and made == ["stt"]
        eng.ptt_release()
        cached(True)
        eng2 = VoiceEngine(cfg, Reg(), Callbacks(), recorder_factory=FakeRecorder,
                           player=FakePlayer())
        try:
            eng2.load_models(need_stt=True, stt_cached_only=True)  # already downloaded
            assert _wait(lambda: eng2.stt is not None)
        finally:
            eng2.shutdown()
    finally:
        eng.shutdown()


def test_is_cached_asks_nothing_of_the_network(tmp_path, monkeypatch):
    from phosphor.plugins import stt_faster_whisper
    assert stt_faster_whisper.is_cached({"stt": {"model": "phosphor-test/not-a-whisper"}}) \
        is False
    folder = tmp_path / "my-whisper"
    folder.mkdir()
    assert stt_faster_whisper.is_cached({"stt": {"model": str(folder)}}) is True
