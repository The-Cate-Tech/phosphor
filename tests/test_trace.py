# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
from phosphor import __version__
from phosphor.models import Profile
from phosphor.trace import SEP, format_trace, last_pieces

from mock_strata import serve
from test_core import FakeSTT, FakeTTS, _engine, _wait


def test_a_misbehaving_reply_is_recorded_exactly_and_explained():
    srv, handler, url = serve("fabricate")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.apply_profile(Profile(name="dolphin", url=url, model="dolphin", key="dolphin",
                                  source="lmstudio").with_style("plain"))
        eng.send_text("tell me a joke")
        assert _wait(lambda: any(k == "done" for k, _ in events))
        t = eng.traces[-1]
        assert t["input"] == "tell me a joke" and not t["heard"] and t["persona"] == "plain"
        r = t["rounds"][0]
        assert r["request"]["stop"] and r["closed_early"]
        raw = "".join(x for k, x in r["pieces"] if k == "content")
        assert raw.endswith("\nUser: ")  # what it really sent, up to where Phosphor stopped it
        text = format_trace(t, __version__)
        assert "(no system prompt)" in text and "stop: 14 strings" in text
        assert "Turn guard" in text and SEP in text
        assert text.rstrip().endswith(t["answer"]) and "trapped" not in t["answer"]
        assert last_pieces(t)
    finally:
        eng.shutdown()
        srv.shutdown()


def test_thinking_the_server_sends_separately_is_shown_as_such():
    srv, _, url = serve("field")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.send_text("hi")
        assert _wait(lambda: any(k == "done" for k, _ in events))
        text = format_trace(eng.traces[-1], __version__, tokens=False)
        assert "reasoning_content" in text and "reasoning_effort none" in text
        assert "[system]" in text and SEP not in text.split("--- reply 1")[1]
    finally:
        eng.shutdown()
        srv.shutdown()


def test_ignored_transcripts_are_recorded_too():
    import time
    eng, _, events = _engine("http://127.0.0.1:9", FakeSTT("Thanks for watching!"), FakeTTS())
    try:
        eng._spoke_until = time.monotonic()
        eng._submit(("audio", __import__("numpy").zeros(8000, "int16")))
        assert _wait(lambda: eng.traces)
        assert eng.traces[-1]["ignored"]
        assert "makes that up" in format_trace(eng.traces[-1], __version__)
    finally:
        eng.shutdown()


def test_traces_keep_only_recent_exchanges():
    eng, _, _ = _engine("http://127.0.0.1:9", FakeSTT(), FakeTTS())
    try:
        for i in range(30):
            eng.traces.append({"time": str(i)})
        assert len(eng.traces) == 20 and eng.traces[0]["time"] == "10"
    finally:
        eng.shutdown()
