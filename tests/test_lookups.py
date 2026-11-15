# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.12.4: a question with lookups always ends in an answer (or says plainly why not),
tool calls a model writes out as text are never shown as the answer, searches are
spaced out, and the microphone says so when it stops."""

import sys
import time

import numpy as np
import pytest

import mock_strata
import mock_web
from phosphor import config, journal, tools
from phosphor.engine import ANSWER_NOW, IDLE, Callbacks, VoiceEngine
from phosphor.llm import POSITIONAL, StrataClient, parse_tool_text
from phosphor.textproc import TOOL_SEP, TagSplitter
from test_core import FakePlayer, FakeRecorder, FakeSTT, FakeTTS, Reg, _wait
from test_tools import _engine


# ------------------------------------------------------------------ written-out tool calls

def test_lfm2_tool_call_text_is_never_answer_text():
    sp = TagSplitter()
    text = ("Reading it. <|tool_call_start|>[read_page(url='https://en.wikipedia.org/wiki/"
            "Elements_of_Harmony')]<|tool_call_end|>")
    out = []
    for i in range(0, len(text), 5):  # the markers arrive in pieces
        out += sp.feed(text[i:i + 5])
    out += sp.flush()
    answer = "".join(t for k, t in out if k == "answer")
    tool = "".join(t for k, t in out if k == "tool")
    assert answer == "Reading it. "
    assert tool == "[read_page(url='https://en.wikipedia.org/wiki/Elements_of_Harmony')]" + TOOL_SEP


@pytest.mark.parametrize("blob, want", [
    ("[read_page(url='https://example.org/a')]",
     [("read_page", {"url": "https://example.org/a"})]),
    ('[web_search(query="first five Vocaloids", max_results=10)]',
     [("web_search", {"query": "first five Vocaloids", "max_results": 10})]),
    ("[web_search(query='a'), read_page(url='https://example.org', focus='b')]",
     [("web_search", {"query": "a"}),
      ("read_page", {"url": "https://example.org", "focus": "b"})]),
    ("[read_page('https://example.org/a', 'the list')]",
     [("read_page", {POSITIONAL: ["https://example.org/a", "the list"]})]),
    ("web_search(query='bare call', safe=true)",
     [("web_search", {"query": "bare call", "safe": True})]),
    ('{"name": "web_search", "arguments": {"query": "json still works"}}',
     [("web_search", {"query": "json still works"})]),
    ("just some words (with brackets)", []),
    ("[__import__('os').system('true')]", []),
    ("", []),
])
def test_parse_written_out_calls(blob, want):
    assert [(c["name"], c["arguments"]) for c in parse_tool_text(blob)] == want


def test_two_written_out_calls_in_a_row_are_two_calls():
    sp = TagSplitter()
    out = sp.feed("<|tool_call_start|>[web_search(query='a')]<|tool_call_end|>"
                  "<|tool_call_start|>[web_search(query='b')]<|tool_call_end|>")
    blobs = "".join(t for k, t in out if k == "tool").split(TOOL_SEP)
    calls = [c for b in blobs for c in parse_tool_text(b)]
    assert [c["arguments"]["query"] for c in calls] == ["a", "b"]


def test_client_turns_lfm2_text_into_a_call():
    srv, _, url = mock_strata.serve("lfm2")
    try:
        events = list(StrataClient(url).stream_chat([{"role": "user", "content": "q"}]))
        assert "".join(p for k, p in events if k == "answer") == ""
        calls = [p for k, p in events if k == "tool_call"]
        assert [(c["name"], c["arguments"]) for c in calls] == [
            ("read_page", {"url": "https://example.org/next"})]
    finally:
        srv.shutdown()


def test_toolbox_fits_unnamed_arguments(monkeypatch):
    cfg = config.load(config.CONFIG_DIR / "nope.toml")
    box = tools.Toolbox(cfg)
    seen = {}
    monkeypatch.setattr(box.all["read_page"], "run",
                        lambda **kw: seen.update(kw) or "ok")
    assert box.call("read_page", {POSITIONAL: ["https://example.org/a", "the list"]}) == "ok"
    assert seen["url"] == "https://example.org/a" and seen["focus"] == "the list"


# ------------------------------------------------------------------ the lookup budget

class Box:
    """A toolbox whose lookups work, or fail, as told."""

    def __init__(self, results=None):
        self.tools = {"web_search": object()}
        self.calls = []
        self.results = list(results or [])

    def specs(self):
        return [{"type": "function", "function": {"name": "web_search"}}]

    def cue(self, name):
        return ""

    def call(self, name, args, cancel=None):
        self.calls.append((name, args))
        return self.results.pop(0) if self.results else "[1] Elements of Harmony\n    https://example.org"


def test_when_lookups_run_out_the_model_is_told_and_answers():
    """Dennis, 0.12.3: after the third lookup the reply was the raw text
    <|tool_call_start|>[read_page(...)]<|tool_call_end|> and no answer."""
    srv, handler, url = mock_strata.serve("lfm2")
    box = Box()
    eng, log = _engine(url, FakeTTS(), box)
    eng.max_tool_rounds = 3
    try:
        eng.send_text("what are the six elements of harmony?")
        assert _wait(lambda: ("done",) in log)
        answer = "".join(e[1] for e in log if e[0] == "answer")
        assert answer == mock_strata.TOOL_ANSWER
        assert "tool_call" not in answer and "<|" not in answer
        assert len(box.calls) == 3                      # the budget, and no more
        final = handler.requests[-1]
        assert not final.get("tools")
        assert final["messages"][-1] == {"role": "user", "content": ANSWER_NOW}
        assert any(e[0] == "info" and "Lookup limit reached" in e[1] for e in log)
        assert not [e for e in log if e[0] == "error"]
        # the instruction was for that request only: it is not in the conversation
        assert [m["role"] for m in eng.history] == ["user", "assistant"]
        assert all(ANSWER_NOW not in (m.get("content") or "") for m in eng._last_tools)
        assert any("Lookup limit reached" in n for n in eng.traces[-1]["notes"])
    finally:
        eng.shutdown()
        srv.shutdown()


def test_a_model_that_only_asks_for_lookups_gets_a_plain_error_not_raw_text():
    srv, handler, url = mock_strata.serve("lfm2stubborn")
    box = Box()
    eng, log = _engine(url, FakeTTS(), box)
    eng.max_tool_rounds = 2
    try:
        eng.send_text("what are the six elements of harmony?")
        assert _wait(lambda: ("done",) in log)
        assert "".join(e[1] for e in log if e[0] == "answer") == ""
        errors = [e[1] for e in log if e[0] == "error"]
        assert len(errors) == 1 and "kept asking for more lookups" in errors[0]
        assert len(box.calls) == 2                      # the written-out call was not run
        assert len(handler.requests) == 4               # 2 lookups, told, told again
        assert eng.history == []
        assert any("was not run" in n for n in eng.traces[-1]["notes"])
    finally:
        eng.shutdown()
        srv.shutdown()


def test_lookups_that_fail_do_not_use_up_the_budget():
    """Three refused searches used to be the whole budget (HTTP 202, then no answer)."""
    srv, handler, url = mock_strata.serve("lfm2")
    box = Box(["Error: web search is being refused right now", "Error: x answered HTTP 403"])
    eng, log = _engine(url, FakeTTS(), box)
    eng.max_tool_rounds = 2
    try:
        eng.send_text("q")
        assert _wait(lambda: ("done",) in log)
        assert len(box.calls) == 4                      # 2 that failed + 2 that worked
        assert "".join(e[1] for e in log if e[0] == "answer") == mock_strata.TOOL_ANSWER
    finally:
        eng.shutdown()
        srv.shutdown()


def test_lookups_that_always_fail_still_end():
    srv, handler, url = mock_strata.serve("lfm2")
    box = Box(["Error: refused"] * 50)
    eng, log = _engine(url, FakeTTS(), box)
    eng.max_tool_rounds = 3
    try:
        eng.send_text("q")
        assert _wait(lambda: ("done",) in log)
        assert len(box.calls) == 6                      # twice the budget at most
        assert "".join(e[1] for e in log if e[0] == "answer") == mock_strata.TOOL_ANSWER
    finally:
        eng.shutdown()
        srv.shutdown()


# ------------------------------------------------------------------ searching politely

@pytest.fixture
def web(monkeypatch):
    srv, base = mock_web.serve()
    monkeypatch.setattr(tools, "ALLOW_PRIVATE", True)
    monkeypatch.setattr(tools, "DDG_HTML", f"{base}/ddg/html/")
    monkeypatch.setattr(tools, "DDG_LITE", f"{base}/ddg/lite/")
    mock_web.Handler.hits.clear()
    yield base
    srv.shutdown()


def _searches():
    return [h for h in mock_web.Handler.hits if h[0].startswith("/ddg/")]


def test_the_same_search_twice_asks_once(web):
    a = tools.ddg_search("Laudato  Si")
    b = tools.ddg_search("laudato si")
    assert a == b and len(_searches()) == 1


def test_searches_are_spaced_out(web, monkeypatch):
    monkeypatch.setattr(tools, "SEARCH_GAP", 0.3)
    tools.ddg_search("one")
    t = time.monotonic()
    tools.ddg_search("two")
    assert time.monotonic() - t >= 0.25


def test_a_refused_search_is_tried_once_more_then_says_what_to_do(web):
    with pytest.raises(tools.ToolError) as err:
        tools.ddg_search("blocked query")
    assert len(_searches()) == 4                        # both addresses, twice
    text = str(err.value)
    assert "HTTP 202" in text and "Do not search again" in text and "wikipedia" in text
    assert text.count("HTTP 202") == 1                  # said once, not four times


def test_a_refused_search_that_then_works(web, monkeypatch):
    real, n = tools._ddg_once, []

    def flaky(query, count, timeout):
        n.append(1)
        return ([], ["the site refused an automated request (HTTP 202)"]) if len(n) == 1 \
            else real(query, count, timeout)
    monkeypatch.setattr(tools, "_ddg_once", flaky)
    assert tools.ddg_search("laudato si") and len(n) == 2


def test_read_page_tries_as_a_browser_when_turned_away(monkeypatch):
    seen = []

    def fetch(url, timeout=12.0, browser=False, **kw):
        seen.append(browser)
        if not browser:
            raise tools.ToolError("mlp.fandom.com answered HTTP 403")
        return url, "<html><title>Elements</title><body><p>Honesty, kindness.</p></body></html>"
    monkeypatch.setattr(tools, "fetch", fetch)
    assert "Honesty" in tools.read_page("https://mlp.fandom.com/wiki/Elements_of_Harmony")
    assert seen == [False, True]


def test_read_page_says_to_try_another_link(monkeypatch):
    def fetch(url, timeout=12.0, browser=False, **kw):
        raise tools.ToolError("mlp.fandom.com answered HTTP 403")
    monkeypatch.setattr(tools, "fetch", fetch)
    with pytest.raises(tools.ToolError, match="read a different link"):
        tools.read_page("https://mlp.fandom.com/wiki/Elements_of_Harmony")


# ------------------------------------------------------------------ the microphone

def _mic_engine(**cb):
    cfg = config.load(config.CONFIG_DIR / "nope.toml")
    eng = VoiceEngine(cfg, Reg(FakeSTT(), FakeTTS()), Callbacks(**cb),
                      recorder_factory=FakeRecorder, player=FakePlayer())
    eng.stt = FakeSTT()
    return eng


def test_recorder_that_stops_by_itself_says_why():
    from phosphor.audio import Recorder
    said = []
    cmd = (f"{sys.executable} -c \"import sys; sys.stdout.buffer.write(bytes(960*3)); "
           f"sys.stdout.flush(); sys.stderr.write('no such source\\n'); sys.exit(3)\"")
    frames = []
    rec = Recorder(frames.append, cmd, on_stop=said.append)
    assert rec.start()
    assert _wait(lambda: said)
    assert len(frames) == 3
    assert "stopped" in said[0] and "no such source" in said[0]


def test_recorder_stopped_on_purpose_says_nothing():
    from phosphor.audio import Recorder
    said = []
    rec = Recorder(lambda f: None, f"{sys.executable} -c \"import time; time.sleep(30)\"",
                   on_stop=said.append)
    assert rec.start()
    rec.stop()
    time.sleep(0.3)
    assert said == []


def test_engine_tells_you_when_the_mic_stops_and_can_start_it_again():
    errors, stopped = [], []
    journal.clear()
    eng = _mic_engine(error=errors.append, mic_stopped=lambda: stopped.append(1))
    try:
        assert eng.set_listening(True)
        first = FakeRecorder.instance
        first.on_stop("The microphone recorder (pw-cat) stopped after 4 s: no such source.")
        assert errors and "stopped after 4 s" in errors[0] and "F9" in errors[0]
        assert stopped == [1] and eng.listening is False and eng.state == IDLE
        assert any(k == "error" and "mic:" in t for _, k, t in journal.recent())
        assert eng.set_listening(True)                 # a new recorder, not the dead one
        assert FakeRecorder.instance is not first
    finally:
        eng.shutdown()


def test_a_muted_mic_is_pointed_out_once():
    infos = []
    eng = _mic_engine(info=infos.append)
    try:
        assert eng.set_listening(True)
        quiet = np.zeros(480, dtype=np.int16)
        for _ in range(eng.SILENT_FRAMES * 3):
            eng._on_frame(quiet)
        assert len([m for m in infos if "pure silence" in m]) == 1
        infos.clear()
        hiss = (np.random.default_rng(1).normal(0, 3, 480)).astype(np.int16)
        for _ in range(eng.SILENT_FRAMES * 2):       # a live but quiet mic is not "muted"
            eng._on_frame(hiss)
        assert infos == []
    finally:
        eng.shutdown()


def test_a_quiet_mic_still_draws_a_wave():
    pytest.importorskip("PySide6")
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from phosphor.ui.scope import Oscilloscope
    QApplication.instance() or QApplication([])

    def swing(amplitude):
        sc = Oscilloscope()
        sc.resize(400, 120)
        t = np.arange(480)
        for i in range(40):
            sc.push((np.sin(t / 6.0 + i) * amplitude).astype(np.int16))
        ys = [p.y() for p in sc._trace(200, 60)]
        sc._timer.stop()
        return max(ys) - min(ys)

    assert swing(150) > 25      # a mic at half a percent of full scale: was about 1 px
    assert swing(9000) > 25     # a normal one is unchanged in kind
    assert swing(20) < 3        # hiss is not blown up into a wave
