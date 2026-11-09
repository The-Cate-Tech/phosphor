# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Models must hear only what they need: no hidden story, no invented user turns."""

import time

import pytest

from phosphor import config, models
from phosphor.engine import TOOL_PROMPT, date_prompt
from phosphor.models import Profile
from phosphor.textproc import TagSplitter, TurnGuard

from mock_strata import FABRICATED, serve
from test_core import FakeSTT, FakeTTS, _engine, _wait

FORBIDDEN = ["text-to-speech voice", "Stay in character", "did not hear", "training data",
             "popes", "voice partner", "This app", "If the user says"]


def _lm(url, persona="plain", **kw) -> Profile:
    return Profile(name="m", url=url, model="m", key="m", source="lmstudio", **kw) \
        .with_style(persona)


def _answer(events) -> str:
    return "".join(t for k, t in events if k == "answer")


# ------------------------------------------------------------------ what models are told
def test_no_prompt_tells_a_story_or_imagines_what_the_user_says():
    cfg = config.load(config.CONFIG_DIR / "nope.toml")
    texts = [cfg["strata"]["system_prompt"], date_prompt(), TOOL_PROMPT]
    texts += [s["system_prompt"] for s in models.STYLES.values()]
    for text in texts:
        for phrase in FORBIDDEN:
            assert phrase not in text, (phrase, text[:60])


def test_plain_sends_no_system_message_at_all():
    srv, handler, url = serve("tags")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.apply_profile(_lm(url))
        eng.send_text("hello")
        assert _wait(lambda: any(k == "done" for k, _ in events))
        req = handler.requests[-1]
        assert [m["role"] for m in req["messages"]] == ["user"]
        assert req["temperature"] == 0.8 and req["max_tokens"] == 1200
        assert eng.system_prompt() == ""
    finally:
        eng.shutdown()
        srv.shutdown()


def test_plain_with_web_search_gets_only_the_date_and_the_tool_note():
    srv, handler, url = serve("tags")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.apply_profile(_lm(url, tools=True))
        prompt = eng.system_prompt()
        assert prompt.startswith("Today's date is") and prompt.endswith(TOOL_PROMPT)
    finally:
        eng.shutdown()
        srv.shutdown()


def test_saved_profiles_with_the_old_texts_get_the_new_ones():
    cfg = config.load(config.CONFIG_DIR / "nope.toml")
    old_creative = next(t for t, k in models.OLD_PROMPTS.items() if k == "creative")
    p = Profile.from_dict({"name": "x", "source": "saved", "key": "x",
                           "system_prompt": old_creative})
    assert p.resolved_persona() == "creative"
    assert models.persona_prompt(p, cfg) == models.CREATIVE_PROMPT
    custom = Profile(name="y", system_prompt="You are a pirate.")
    assert models.persona_prompt(custom, cfg) == "You are a pirate."
    assert Profile(name="z", key="z", source="lmstudio").resolved_persona() == "plain"
    assert models.persona_prompt(models.builtin_profile(cfg), cfg) == \
        cfg["strata"]["system_prompt"]


def test_lm_studio_models_start_plain():
    found = models._profile_from_entry(
        {"key": "dolphin", "display_name": "Dolphin", "publisher": "", "arch": "llama",
         "quant": "Q4_K_M", "size_bytes": 4.9e9, "params": "8B", "max_context": 0,
         "path": "", "vision": False, "tool_use": False, "thinks": False, "loaded": []},
        "http://127.0.0.1:1234")
    assert found.persona == "plain" and found.temperature == 0.8 and not found.thinks
    assert models._thinks_by_name("Qwen3-4B-Thinking-2507-Q4_K_M")
    assert models._thinks_by_name("DeepSeek-R1-Distill-Qwen-7B")
    assert not models._thinks_by_name("dolphin3.0-llama3.1-8b")


# ------------------------------------------------------------------ invented turns
def test_turn_guard_cuts_where_the_model_writes_your_next_line():
    g = TurnGuard()
    out = "".join(g.feed(c) for c in ["Assis", "tant: Sure, here", " it is.\nUs",
                                      "er: and then?\nAssistant: more"]) + g.flush()
    assert out == "Sure, here it is." and g.stopped
    g = TurnGuard()
    out = "".join(g.feed(c) for c in ["Hi there!<|im_", "end|>\n<|im_start|>user\nhey"])
    assert out + g.flush() == "Hi there!" and g.stopped


def test_turn_guard_leaves_ordinary_text_alone():
    g = TurnGuard()
    text = "Line one\nUsers love it.\nThe user: interface is fine.\nHumans: a poem."
    out = "".join(g.feed(text[i:i + 3]) for i in range(0, len(text), 3)) + g.flush()
    assert out == text and not g.stopped


def test_engine_stops_a_reply_that_invents_the_users_turn():
    srv, handler, url = serve("fabricate")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    infos = []
    eng.cb.info = infos.append
    try:
        eng.apply_profile(_lm(url))
        eng.send_text("tell me a joke")
        assert _wait(lambda: any(k == "done" for k, _ in events))
        answer = _answer(events)
        assert answer == FABRICATED.split("\nUser:")[0]
        assert "trapped" not in answer and "trapped" not in eng.history[-1]["content"]
        assert any("your side of the conversation" in i for i in infos)
        assert "\nUser:" in handler.requests[-1]["stop"]
    finally:
        eng.shutdown()
        srv.shutdown()


def test_a_server_that_refuses_a_stop_list_still_works():
    srv, handler, url = serve("nostop")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.apply_profile(_lm(url))
        eng.send_text("hello")
        assert _wait(lambda: any(k == "done" for k, _ in events))
        assert _answer(events) and "stop" not in handler.requests[-1]
    finally:
        eng.shutdown()
        srv.shutdown()


def test_strata_keeps_its_requests_as_they_were():
    srv, handler, url = serve("tags")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.send_text("hello")
        assert _wait(lambda: any(k == "done" for k, _ in events))
        assert "stop" not in handler.requests[-1]
    finally:
        eng.shutdown()
        srv.shutdown()


# ------------------------------------------------------------------ thinking out loud
@pytest.mark.parametrize("chunks, implicit, expect", [
    (["Let me think", " about it.</thi", "nk>\n\nThe answer."], True,
     [("thought", "Let me think about it."), ("answer", "The answer.")]),
    (["<think>hmm</think>Answer"], True, [("thought", "hmm"), ("answer", "Answer")]),
    (["Just an answer, no tags."], True, [("answer", "Just an answer, no tags.")]),
    (["Thinking out loud.</think>Real answer"], False,
     [("answer", "Thinking out loud."), ("orphan_close", ""), ("answer", "Real answer")]),
    (["<thinking>plan</thinking>Done", " [THINK]x[/THINK] y"], False,
     [("thought", "plan"), ("answer", "Done "), ("thought", "x"), ("answer", "y")]),
])
def test_thinking_is_found_however_it_is_marked(chunks, implicit, expect):
    t = TagSplitter(implicit=implicit)
    out = [e for c in chunks for e in t.feed(c)] + t.flush()
    merged: list = []
    for k, v in out:
        if merged and merged[-1][0] == k and k != "orphan_close":
            merged[-1] = (k, merged[-1][1] + v)
        else:
            merged.append((k, v))
    assert merged == expect


def test_a_model_that_thinks_without_saying_so_is_caught_then_handled():
    srv, handler, url = serve("orphan")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    infos = []
    eng.cb.info = infos.append
    try:
        eng.apply_profile(_lm(url))
        eng.send_text("tell me a joke")
        assert _wait(lambda: sum(k == "done" for k, _ in events) == 1)
        assert eng.history[-1]["content"] == "Here is a short joke."
        assert any("thinking out loud" in i for i in infos)
        events.clear()
        infos.clear()
        eng.send_text("another")
        assert _wait(lambda: sum(k == "done" for k, _ in events) == 1)
        assert _answer(events) == "Here is a short joke."  # the thinking stayed out
        assert "".join(t for k, t in events if k == "thought").startswith("The user wants")
        assert not any("thinking out loud" in i for i in infos)
    finally:
        eng.shutdown()
        srv.shutdown()


def test_a_known_thinking_model_never_leaks_its_thinking():
    srv, handler, url = serve("orphan")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.apply_profile(_lm(url, thinks=True))
        eng.send_text("tell me a joke")
        assert _wait(lambda: any(k == "done" for k, _ in events))
        assert _answer(events) == "Here is a short joke."
        spoken = " ".join(t for t, thought in eng.tts.spoken if not thought)
        assert "The user wants" not in spoken
    finally:
        eng.shutdown()
        srv.shutdown()


# ------------------------------------------------------------------ hearing itself
def test_its_own_voice_and_whisper_phantoms_are_not_taken_as_you():
    eng, _, events = _engine("http://127.0.0.1:9", FakeSTT(), FakeTTS())
    try:
        eng._last_spoken = ("Mixture of experts models only wake up a few experts per word. "
                            "That is why they are fast.")
        eng._spoke_until = time.monotonic()
        assert "my own voice" in eng._ignore_heard("that is why they are fast")
        assert "makes that up" in eng._ignore_heard("Thanks for watching!")
        assert "right after I spoke" in eng._ignore_heard("Thank you.")
        assert eng._ignore_heard("what about dense models then") is None
        eng._spoke_until = time.monotonic() - 60
        assert eng._ignore_heard("Thank you.") is None  # later on, it is really you
    finally:
        eng.shutdown()
