# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.18.14: the manual. Its text, the parts filled in from the code, finding the passage that
answers a question, CH7 and /manual, the Simple view's window, and the model getting the
manual's passages with a question about Phosphor (and not with any other)."""

import re

from PySide6.QtWidgets import QApplication, QDialog, QTextBrowser

from phosphor import learn, manual
from phosphor.ui.commands import COMMANDS, HELP
from mock_strata import serve
from test_core import FakeSTT, FakeTTS, _engine, _wait
from test_pages import HW, app, pump, win  # noqa: F401  (fixtures)
from test_unload import printed


# ---------------------------------------------------------------- the text
def test_the_manual_is_whole_and_in_order():
    secs = manual.sections()
    assert [int(s.split(".")[0]) for s in secs] == list(range(1, len(secs) + 1))
    assert len(manual.entries()) > 100
    assert "{{" not in manual.text()  # every generated part filled in


def test_the_generated_parts_come_from_the_code():
    t = manual.text()
    for line in HELP.splitlines()[1:6]:
        assert line in t  # the command list is /help's
    for title, _text in learn.GLOSSARY.values():
        assert f"### {title}" in t  # the glossary is /explain's
    for name in learn.QUANTS:
        assert f"**{name}**" in t


def test_every_command_the_manual_names_exists():
    named = set(re.findall(r"(?<![\w/~.])/([a-z]+)\b", manual.SOURCE.read_text()))
    # commands typed on CH6 belong to the picture channel, not CH2's list
    ch6 = {"size", "steps", "cfg", "seed", "neg", "frames", "fps", "preview", "stop"}
    paths = {"mnt", "home", "tmp", "path", "command"}  # "a `/command`": any of them
    unknown = sorted(n for n in named - ch6 - paths if f"/{n}" not in COMMANDS)
    assert unknown == []


def test_every_channel_is_in_the_manual():
    from phosphor.ui.terminal import CHANNELS
    t = manual.text()
    for _name, label in CHANNELS:
        assert label in t


# ---------------------------------------------------------------- finding the answer
def test_questions_find_the_entry_that_answers_them():
    cases = {
        "how do I unload the model in phosphor": "What does UNLOAD do?",
        "what does Q4_K_M mean": "What is quantization",
        "what is an abliterated model": "abliterated",
        "how do I connect my phone to phosphor": "How do I connect my phone?",
        "how do I update phosphor": "How do I update Phosphor?",
        "what is /doctor": "Why is it as fast",
        "how do I scroll back faster": "How do I scroll back?",
        "where are my pictures saved": "Where are pictures saved?",
    }
    for q, want in cases.items():
        got = [e.question for e in manual.find(q, 2)]
        assert any(want in g for g in got), (q, got)


def test_only_questions_about_phosphor_get_the_manual():
    yes = ["how do I use phosphor?", "what does /moe do", "what's on CH4",
           "where is the HUSH button", "how do I change the font in this app",
           "how does push to talk work"]
    no = ["what is the capital of France?", "write a poem about the sea",
          "how do I bake bread", "explain quantum computing", "can you help with my essay",
          ""]
    assert all(manual.about_phosphor(q) for q in yes)
    assert not any(manual.about_phosphor(q) for q in no)
    assert manual.for_question("write a poem about the sea") == ""
    extra = manual.for_question("how do I unload the model in phosphor")
    assert extra.startswith(manual.INTRO) and "What does UNLOAD do?" in extra
    assert len(extra) < 3200  # small enough for a small model's context


def test_the_system_prompt_is_kept_and_the_manual_added():
    assert manual.with_manual("Be brief.", "what is the weather") == "Be brief."
    s = manual.with_manual("Be brief.", "how do I update phosphor")
    assert s.startswith("Be brief.\n\n") and "<phosphor_manual>" in s
    assert manual.with_manual("", "how do I update phosphor").startswith(manual.INTRO)
    assert manual.with_manual("Be brief.", "how do I update phosphor", enabled=False) \
        == "Be brief."


# ---------------------------------------------------------------- the model gets it
def test_a_question_about_phosphor_reaches_the_model_with_the_manual():
    srv, handler, url = serve("tags")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.send_text("how do I update phosphor?")
        assert _wait(lambda: sum(k == "done" for k, _ in events) == 1)
        sent = handler.requests[-1]["messages"]
        assert sent[0]["role"] == "system" and "How do I update Phosphor?" in sent[0]["content"]
        assert sent[-1]["content"] == "how do I update phosphor?"  # the question untouched
        eng.send_text("what rhymes with orange?")
        assert _wait(lambda: sum(k == "done" for k, _ in events) == 2)
        assert all("phosphor_manual" not in m.get("content", "")
                   for m in handler.requests[-1]["messages"])
        # kept out of the conversation: the next request's history has no manual in it
        assert "phosphor_manual" not in str(eng.history)
        eng.manual_help = False  # /manual answers off
        eng.send_text("how do I update phosphor?")
        assert _wait(lambda: sum(k == "done" for k, _ in events) == 3)
        assert "phosphor_manual" not in str(handler.requests[-1]["messages"])
    finally:
        eng.shutdown()
        srv.shutdown()


def test_never_inside_a_story():
    srv, handler, url = serve("tags")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.story_active = True
        eng.send_text("where is the HUSH button in this app?")
        assert _wait(lambda: sum(k == "done" for k, _ in events) == 1)
        assert "phosphor_manual" not in str(handler.requests[-1]["messages"])
    finally:
        eng.shutdown()
        srv.shutdown()


# ---------------------------------------------------------------- CH7 and the window
def test_ch7_shows_the_manual_and_manual_jumps(win):
    a = QApplication.instance()
    t = win.term
    pump(a, lambda: False, timeout=0.5)  # let the window settle (size, opening channel)
    win.commands.handle("/manual")
    assert pump(a, lambda: t.channel == "manual")
    shown = "\n".join(t.screen.display)
    assert "THE PHOSPHOR MANUAL" in shown and "CONTENTS" in shown
    win.commands.handle("/manual 17")
    assert pump(a, lambda: "17. TROUBLESHOOTING" in t.screen.display[0])
    win.commands.handle("/manual how do I update phosphor")
    assert pump(a, lambda: "How do I update Phosphor?" in t.screen.display[0])
    # the end of a long manual is still there, and the start (no scrollback lost)
    t.scroll_lines(10**7)
    assert any("Android apps" in ln for ln in t.screen.display)
    t.scroll_lines(-10**7)
    assert "THE PHOSPHOR MANUAL" in t.screen.display[0]
    win.commands.handle("/manual zzqqxx")
    assert pump(a, lambda: "nothing on" in printed(win))


def test_alt_7_and_the_bezel_button(win):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    a = QApplication.instance()
    pump(a, lambda: False, timeout=0.5)  # let the window settle (its opening channel)
    win.eventFilter(win.term, QKeyEvent(QKeyEvent.KeyPress, Qt.Key_7, Qt.AltModifier))
    assert win.term.channel == "manual"
    assert "manual" in [n for n, _l, _r in win.term._channel_buttons()]


def test_answers_can_be_switched_off(win):
    win.commands.handle("/manual answers off")
    assert win.engine.manual_help is False
    win.commands.handle("/manual answers on")
    assert win.engine.manual_help is True


def test_the_simple_views_manual_window(win):
    a = QApplication.instance()
    win.open_manual_window()
    assert pump(a, lambda: win.findChild(QDialog, "manualWindow") is not None)
    dlg = win.findChild(QDialog, "manualWindow")
    view = dlg.findChild(QTextBrowser, "manualText")
    assert "What is Phosphor?" in view.toPlainText()
    win.open_manual_window()  # a second press brings the same window forward
    assert len(win.findChildren(QDialog, "manualWindow")) == 1
    dlg.close()
