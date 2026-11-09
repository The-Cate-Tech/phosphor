# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
import re

import pyte

from phosphor.ui.chattape import ChatTape, Formatter, render

ANSI = re.compile(r"\x1b\[[0-9;]*m")


def screen_lines(chunks, cols=40, rows=40):
    scr = pyte.Screen(cols, rows)
    pyte.Stream(scr).feed(render(chunks))
    return [line.rstrip() for line in scr.display]


def test_wraps_on_word_boundaries_with_hanging_indent():
    f = Formatter(30)
    chunks = f.user("what does laudato si say about the care for creation and our common home")
    lines = [ln for ln in screen_lines(chunks, cols=30) if ln]
    assert lines[0].startswith("> what does laudato si")
    assert all(len(ln) <= 30 for ln in lines)
    assert all(ln.startswith("  ") for ln in lines[1:])        # hanging indent
    words = " ".join(ln.strip("> ").strip() for ln in lines).split()
    assert words == "what does laudato si say about the care for creation and our common home".split()


def test_tool_call_looks_like_a_shell_command():
    f = Formatter(60)
    lines = [ln for ln in screen_lines(f.tool_call("web_search", {"query": "pope leo ai"}), 60)
             if ln]
    assert lines == ['$ web_search "pope leo ai"']


def test_thoughts_are_capped():
    f = Formatter(80, thought_cap=50)
    text = render(f.thought("x " * 100))
    assert "…" in ANSI.sub("", text)
    assert render(f.thought("more thinking")) == ""


def test_streamed_words_are_never_split_across_lines():
    tape = ChatTape(cols=20, cps=10_000)
    # "Magnifica" arrives in two pieces right where a line would wrap
    for piece in ["The letter is called Mag", "nifica Humanitas and it ", "is about AI."]:
        tape.add("answer", piece)
    tape.add("done", "35 tok/s")
    scr = pyte.Screen(20, 20)
    stream = pyte.Stream(scr)
    while tape.busy:
        stream.feed(tape.take(1.0))
    lines = [ln.rstrip() for ln in scr.display if ln.strip()]
    assert "Magnifica" in " ".join(lines).split()
    assert all("Mag" != ln.split()[-1] for ln in lines)


def test_typist_paces_visible_text_but_not_escape_codes():
    tape = ChatTape(cols=80, cps=100)
    tape.add("answer", "abcdefghijklmnopqrstuvwxyz ")
    first = tape.take(0.05)                     # 100 cps * 50 ms = 5 chars
    assert len(ANSI.sub("", first)) == 5
    assert first.startswith("\x1b[")            # style code came through at once
    rest = ""
    while tape.busy:
        rest += tape.take(0.05)
    assert ANSI.sub("", first + rest).strip() == "abcdefghijklmnopqrstuvwxyz"


def test_relayout_rewraps_everything_at_new_width():
    tape = ChatTape(cols=80)
    tape.add("user", "hello there")
    tape.add("answer", "General Kenobi, ")
    tape.add("answer", "you are a bold one indeed and this line is long enough to wrap.")
    tape.add("done", "")
    narrow = screen_lines(tape.relayout(24), cols=24)
    assert all(len(ln) <= 24 for ln in narrow)
    joined = " ".join(narrow).split()
    assert "Kenobi," in joined and "indeed" in joined


def test_a_note_in_the_middle_of_an_answer_waits_for_the_end():
    tape = ChatTape(60)
    tape.add("user", "what is a mixture of experts?")
    tape.add("answer", "Mix")
    tape.add("note", "Whisper ready.")
    tape.add("answer", "ture of experts models are fast.")
    tape.add("done", "38 tok/s")
    tape.flush()
    out = re.sub(r"\x1b\[[0-9;]*m", "", render(tape.pending))
    assert "Mixture of experts models are fast." in out
    assert out.index("Mixture") < out.index("[38 tok/s]") < out.index("Whisper ready.")


def test_a_waiting_note_shows_if_the_answer_stalls():
    tape = ChatTape(60)
    tape.add("answer", "Partial answer that stops")
    tape.add("note", "error: connection lost")
    first = tape.take(0.1)
    assert "connection lost" not in first and tape.busy
    later = "".join(tape.take(0.5) for _ in range(4))
    assert "connection lost" in later and "stops" in first + later


def test_notes_before_a_new_question_come_out_first():
    tape = ChatTape(60)
    tape.add("answer", "An answer")
    tape.add("print", "TIP: try /fit")
    tape.add("user", "next question")
    out = render(tape.pending)
    assert out.index("TIP") < out.index("next question")
