# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
import time

from phosphor import models, reader
from phosphor.engine import IDLE

from mock_strata import ANSWER, serve
from test_core import FakeSTT, FakeTTS, _engine, _wait


def test_a_read_file_goes_with_the_next_question_only(tmp_path):
    srv, handler, url = serve("tags")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        f = tmp_path / "recipe.txt"
        f.write_text("Add two cups of flour.")
        eng.attach_document(reader.read_document(str(f)))
        eng.send_text("how much flour?")
        assert _wait(lambda: sum(k == "done" for k, _ in events) == 1)
        first = handler.requests[-1]["messages"][-1]["content"]
        assert first.startswith('<file name="recipe.txt">\nAdd two cups of flour.\n</file>')
        assert first.endswith("how much flour?")
        assert ("you", "how much flour?") in events  # the screen shows just the question
        eng.send_text("and sugar?")
        assert _wait(lambda: sum(k == "done" for k, _ in events) == 2)
        assert handler.requests[-1]["messages"][-1]["content"] == "and sugar?"
        assert eng.attachments == []
    finally:
        eng.shutdown()
        srv.shutdown()


def test_turn_done_reports_how_full_the_context_is():
    srv, _, url = serve("tags")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.send_text("hello")
        assert _wait(lambda: any(k == "done" for k, _ in events))
        stats = [p for k, p in events if k == "done"][0]
        system = eng.system_prompt()
        expected = reader.approx_tokens(system) + reader.approx_tokens(ANSWER)
        assert expected <= stats["ctx_tokens"] <= expected + 20
    finally:
        eng.shutdown()
        srv.shutdown()


def test_personality_change_keeps_the_conversation():
    srv, handler, url = serve("tags")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.send_text("hello")
        assert _wait(lambda: any(k == "done" for k, _ in events))
        eng.update_settings(system_prompt=models.COACH_PROMPT, temperature=0.4)
        eng.send_text("teach me ls")
        assert _wait(lambda: sum(k == "done" for k, _ in events) == 2)
        req = handler.requests[-1]
        assert req["messages"][0]["content"].startswith(models.COACH_PROMPT)
        assert req["temperature"] == 0.4
        assert [m["role"] for m in req["messages"][1:]] == ["user", "assistant", "user"]
        assert eng.system_prompt().startswith(models.COACH_PROMPT)
    finally:
        eng.shutdown()
        srv.shutdown()


def test_bench_runs_greedy_without_history_and_reports_speed():
    srv, handler, url = serve("tags")
    results = []
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    eng.cb.bench_done = results.append
    try:
        eng.history.append({"role": "user", "content": "old"})
        eng.run_bench()
        assert _wait(lambda: results)
        req = handler.requests[-1]
        assert req["temperature"] == 0.0 and req["reasoning_effort"] == "none"
        assert len(req["messages"]) == 2 and "CRT" in req["messages"][1]["content"]
        r = results[0]
        assert r["tok_s"] and r["tokens"] > 5 and r["error"] is None
        assert eng.history == [{"role": "user", "content": "old"}]  # untouched
        assert _wait(lambda: eng.state == IDLE)
    finally:
        eng.shutdown()
        srv.shutdown()


def test_hush_frees_the_worker_while_a_slow_server_is_still_reading_the_prompt():
    slow, _, slow_url = serve("slow")
    eng, states, events = _engine(slow_url, FakeSTT(), FakeTTS())
    try:
        eng.send_text("a long question")
        assert _wait(lambda: "thinking" in states)
        time.sleep(0.4)  # the server is busy "reading the prompt" for 6 seconds
        t0 = time.monotonic()
        eng.cancel()
        # the next question must not wait for the old stream's first token
        fast, _, fast_url = serve("tags")
        try:
            eng.client.base = fast_url
            eng.send_text("a short one")
            assert _wait(lambda: any(k == "done" for k, _ in events), timeout=4)
            assert time.monotonic() - t0 < 3
        finally:
            fast.shutdown()
    finally:
        eng.shutdown()
        slow.shutdown()
