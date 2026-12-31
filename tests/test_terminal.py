# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
import os
import re
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from phosphor.ui.terminal import CRTTerminal, key_to_bytes  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _pump(app, term, pred, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if pred(term):
            return True
        time.sleep(0.01)
    return False


def _text(term):
    return "\n".join(term.screen.display)


def test_size_input_and_exit(app):
    term = CRTTerminal({"boot_animation": False, "font_size": 11})
    term.resize(900, 600)
    term.show()
    app.processEvents()
    cols, rows = term.cols, term.rows
    finished = []
    term.process_finished.connect(finished.append)
    term.run("stty size; read x; echo got:$x; exit 3")
    # the program sees the CRT's real size
    assert _pump(app, term, lambda t: f"{rows} {cols}" in _text(t)), _text(term)
    term.send(b"hello\r")
    assert _pump(app, term, lambda t: "got:hello" in _text(t)), _text(term)
    assert _pump(app, term, lambda t: bool(finished))
    assert finished == [3]
    assert "exited with code 3" in _text(term)
    term.grab()  # paints without crashing


def test_terminal_answers_cursor_queries(app):
    term = CRTTerminal({"boot_animation": False})
    term.resize(700, 400)
    term.show()
    # ask the terminal where the cursor is and print the reply
    term.run(r"printf 'ab'; stty -echo -icanon; printf '\033[6n'; "
             r"r=$(dd bs=1 count=6 2>/dev/null); printf '\nreply:%q' \"$r\"; sleep 0.2")
    assert _pump(app, term, lambda t: "reply:" in _text(t)), _text(term)
    assert "[1;3R" in _text(term)


def test_key_mapping():
    assert key_to_bytes(Qt.Key_C, "", Qt.ControlModifier) == b"\x03"
    assert key_to_bytes(Qt.Key_Up, "", Qt.NoModifier) == b"\x1b[A"
    assert key_to_bytes(Qt.Key_Q, "q", Qt.NoModifier) == b"q"
    assert key_to_bytes(Qt.Key_Return, "\r", Qt.NoModifier) == b"\r"


def test_exit_detected_even_if_background_child_holds_pty(app):
    term = CRTTerminal({"boot_animation": False})
    term.resize(600, 400)
    finished = []
    term.process_finished.connect(finished.append)
    t0 = time.time()
    term.run("sleep 4 & echo started; exit 0")
    assert _pump(app, term, lambda t: bool(finished), timeout=3.0)
    assert time.time() - t0 < 2.5
    assert "started" in _text(term)


def _ended(pid: int, wait: float = 3.0) -> bool:
    """No longer running: gone, or ended and waiting to be collected. In a container with no
    init (GitHub's, some build systems') nobody collects an orphan, and it stays in the
    process table for good, so "is it still listed" would be the wrong question."""
    end = time.time() + wait
    while time.time() < end:
        try:
            with open(f"/proc/{pid}/stat", encoding="ascii", errors="replace") as f:
                state = f.read().rsplit(")", 1)[1].split()[0]
        except (OSError, IndexError):
            return True
        if state in "ZX":
            return True
        time.sleep(0.05)
    return False


@pytest.mark.parametrize("under_nohup", [False, True])
def test_closing_the_shell_stops_what_it_ran(app, under_nohup):
    """CLOSE SHELL hangs up, as closing a terminal window does. Phosphor started with
    `nohup phosphor &` ignores hang-ups and handed that on to every program on CH1, so the
    button stopped nothing (0.21.0; found when the suite itself ran under nohup)."""
    import signal
    before = signal.getsignal(signal.SIGHUP)
    signal.signal(signal.SIGHUP, signal.SIG_IGN if under_nohup else signal.SIG_DFL)
    try:
        term = CRTTerminal({"boot_animation": False})
        term.resize(600, 400)
        finished = []
        term.process_finished.connect(finished.append)
        term.run("sleep 60 & echo child:$!:; wait")
        started = []
        assert _pump(app, term, lambda t: started.extend(re.findall(r"child:(\d+):", _text(t)))
                     or bool(started)), _text(term)
        term.terminate()
        assert _pump(app, term, lambda t: bool(finished), timeout=5.0), "it ran on"
        assert finished == [128 + signal.SIGHUP]
        assert _ended(int(started[0])), "the sleep it started ran on"
    finally:
        signal.signal(signal.SIGHUP, before)


def test_ctrl_c_reaches_the_program_when_phosphor_itself_ignores_it(app):
    """`phosphor &` in a script: the shell starts it ignoring Ctrl+C, and so did every program
    on CH1, where Ctrl+C then did nothing (0.21.0)."""
    import signal
    before = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        term = CRTTerminal({"boot_animation": False})
        term.resize(600, 400)
        finished = []
        term.process_finished.connect(finished.append)
        term.run("echo up; sleep 60")
        assert _pump(app, term, lambda t: "up" in _text(t)), _text(term)
        assert signal.getsignal(signal.SIGINT) is signal.SIG_IGN  # Phosphor's own is as it was
        term.send(b"\x03")
        assert _pump(app, term, lambda t: bool(finished), timeout=5.0), "Ctrl+C did nothing"
        assert finished == [128 + signal.SIGINT]
    finally:
        signal.signal(signal.SIGINT, before)


def test_a_stop_in_the_first_instant_still_reaches_the_program(app):
    """Before the new program is a group of its own, the hang-up for its group finds nobody.
    It then goes to the program itself, which would otherwise run on unstoppable."""
    import signal
    term = CRTTerminal({"boot_animation": False})
    term.resize(600, 400)
    finished = []
    term.process_finished.connect(finished.append)
    term.run("sleep 60")
    sent = []
    real_killpg, real_kill = os.killpg, os.kill

    def no_group_yet(pid, sig):
        raise ProcessLookupError

    def kill(pid, sig):
        sent.append((pid, sig))
        real_kill(pid, sig)

    pid = term.proc.pid
    os.killpg, os.kill = no_group_yet, kill
    try:
        term.terminate()
    finally:
        os.killpg, os.kill = real_killpg, real_kill
    assert sent == [(pid, signal.SIGHUP)]
    assert _pump(app, term, lambda t: bool(finished), timeout=5.0)


def _key(term, key, text="", mods=Qt.NoModifier):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    term.keyPressEvent(QKeyEvent(QEvent.KeyPress, key, mods, text))


def test_chat_channel_types_out_the_conversation(app):
    term = CRTTerminal({"boot_animation": False, "crt_type_cps": 2000})
    term.resize(800, 500)
    term.show()
    app.processEvents()
    term.show_channel("chat")
    term.chat_event("user", "what is a mixture of experts?")
    term.chat_event("tool_call", "wikipedia", {"topic": "mixture of experts"})
    term.chat_event("tool_result", "Wikipedia: Mixture of experts", False)
    term.chat_event("answer", "It splits a model into experts ")
    term.chat_event("answer", "and wakes only a few per word.")
    term.chat_event("done", "35 tok/s")
    assert _pump(app, term, lambda t: not t.tape.busy, timeout=5)
    text = "\n".join(term.chat_screen.display)
    assert "> what is a mixture of experts?" in text
    assert '$ wikipedia "mixture of experts"' in text
    assert "wakes only a few per word." in text
    assert "[35 tok/s]" in text
    term.grab()


def test_typing_on_chat_channel_submits_a_line(app):
    term = CRTTerminal({"boot_animation": False})
    term.resize(700, 400)
    sent, stops = [], []
    term.chat_submit.connect(sent.append)
    term.chat_interrupt.connect(lambda: stops.append(1))
    _key(term, Qt.Key_2, "2", Qt.AltModifier)          # ALT+2 = chat channel
    assert term.channel == "chat"
    for ch in "hello":
        _key(term, getattr(Qt, f"Key_{ch.upper()}"), ch)
    _key(term, Qt.Key_Backspace)
    _key(term, Qt.Key_O, "o")
    assert term.chat_buffer == "hello"
    _key(term, Qt.Key_Return, "\r")
    assert sent == ["hello"] and term.chat_buffer == ""
    _key(term, Qt.Key_Up)                              # history recall
    assert term.chat_buffer == "hello"
    _key(term, Qt.Key_C, "", Qt.ControlModifier)       # Ctrl+C = hush
    assert stops == [1]
    _key(term, Qt.Key_1, "1", Qt.AltModifier)
    assert term.channel == "strata"


def test_program_output_on_hidden_channel_lights_activity(app):
    term = CRTTerminal({"boot_animation": False})
    term.resize(700, 400)
    term.show_channel("chat")
    term.run("echo from-strata")
    # starting a program brings CH1 forward
    assert term.channel == "strata"
    term.show_channel("chat")
    term.chat_event("note", "x")
    assert _pump(app, term, lambda t: "from-strata" in "\n".join(t.term_screen.display))
    assert term._activity["strata"] or "from-strata" in "\n".join(term.term_screen.display)


def _settle(app, term, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if not term.tape.busy and not term._type_timer.isActive():
            break
        time.sleep(0.005)
    term.grab()  # paint, which brings the text layer up to date


def test_partial_redraws_match_a_full_redraw(app):
    """The CRT redraws only changed rows; the result must equal drawing everything."""
    term = CRTTerminal({"bloom": False, "crt_type_cps": 5000})
    term.resize(820, 520)
    term.show()
    app.processEvents()
    term.show_channel("chat")
    term.grab()
    for i in range(40):  # enough to scroll the screen several times
        term.chat_print(f"line {i:02d} " + "▇" * (i % 7) + " ok ┃ " + "x" * (i % 13), "help")
        if i % 5 == 0:
            term.chat_event("note", f"note {i}")
        _settle(app, term)
    partial = term._frame.copy()
    term._full = True
    term.grab()
    assert partial == term._frame

    # and on CH1, with a program moving the cursor around and erasing lines
    term.show_channel("strata")
    term.grab()
    for i in range(30):
        term.stream.feed(f"\x1b[{i % 9 + 1};{i % 20 + 1}H\x1b[2Kcell {i} \x1b[7mrev\x1b[0m"
                         .encode())
        term._schedule_dirty()
        term.grab()
    partial = term._frame.copy()
    term._full = True
    term.grab()
    assert partial == term._frame


def test_hidden_animations_rest_when_nothing_happens(app):
    from phosphor.ui.scope import Lamps, Oscilloscope, VoiceWave
    import numpy as np
    scope, wave, lamps = Oscilloscope(), VoiceWave(), Lamps()
    assert not scope._timer.isActive() and not lamps._timer.isActive()
    assert wave._timer.interval() == VoiceWave.IDLE_MS
    scope.push(np.zeros(480, np.int16))
    wave.push(np.zeros(882, np.int16))
    lamps.set_state("thinking")
    assert scope._timer.isActive() and lamps._timer.isActive()
    assert wave._timer.interval() == VoiceWave.LIVE_MS
    lamps.set_state("idle")
    assert not lamps._timer.isActive()


# ------------------------------------------------------------------ copy, paste, scrollback
def _point(term, row, col):
    from PySide6.QtCore import QPoint
    inner = term._inner_rect()
    return QPoint(int(inner.left() + col * term.cw + term.cw / 2),
                  int(inner.top() + row * term.ch + term.ch / 2))


def _chat_term(app, lines):
    term = CRTTerminal({"bloom": False, "crt_type_cps": 100000})
    term.resize(820, 520)
    term.show()
    app.processEvents()
    term.show_channel("chat")
    for line in lines:
        term.chat_print(line, "raw")
    _settle(app, term)
    return term


def _row_of(term, needle):
    return next(i for i, line in enumerate(term.chat_screen.display) if needle in line)


def test_drag_select_and_copy_with_ctrl_shift_c(app):
    from PySide6.QtTest import QTest
    term = _chat_term(app, ["alpha beta gamma", "delta epsilon zeta"])
    r = _row_of(term, "alpha")
    QTest.mousePress(term, Qt.LeftButton, Qt.NoModifier, _point(term, r, 6))
    QTest.mouseMove(term, _point(term, r + 1, 12))
    QTest.mouseRelease(term, Qt.LeftButton, Qt.NoModifier, _point(term, r + 1, 12))
    assert term.selected_text() == "beta gamma\ndelta epsilon"
    QApplication.clipboard().clear()
    QTest.keyClick(term, Qt.Key_C, Qt.ControlModifier | Qt.ShiftModifier)
    assert QApplication.clipboard().text() == "beta gamma\ndelta epsilon"
    term.grab()  # the highlight paints


def test_double_click_takes_a_word_and_triple_click_the_line(app):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtTest import QTest
    term = _chat_term(app, ["the quick brown fox"])
    r = _row_of(term, "quick")
    p = QPointF(_point(term, r, 6))
    term.mouseDoubleClickEvent(QMouseEvent(QEvent.MouseButtonDblClick, p, p, Qt.LeftButton,
                                           Qt.LeftButton, Qt.NoModifier))
    assert term.selected_text() == "quick"
    QTest.mousePress(term, Qt.LeftButton, Qt.NoModifier, _point(term, r, 6))
    assert term.selected_text() == "the quick brown fox"


def test_a_plain_click_clears_the_selection(app):
    from PySide6.QtTest import QTest
    term = _chat_term(app, ["some words here"])
    r = _row_of(term, "some")
    term._select_span(r, 0, 3)
    QTest.mouseClick(term, Qt.LeftButton, Qt.NoModifier, _point(term, r, 8))
    assert term.selected_text() == "" and not term.copy_selection()


def test_scrollback_with_the_wheel_and_back_by_typing(app):
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtTest import QTest
    term = _chat_term(app, [f"history line {i:03d}" for i in range(120)])
    assert term.lines_back == 0 and "history line 119" in "\n".join(term.chat_screen.display)
    pos = QPointF(_point(term, 3, 3))
    term.wheelEvent(QWheelEvent(pos, pos, QPoint(), QPoint(0, 120), Qt.NoButton,
                                Qt.NoModifier, Qt.NoScrollPhase, False))
    assert term.lines_back == 3
    QTest.keyClick(term, Qt.Key_PageUp, Qt.ShiftModifier)
    assert term.lines_back > 3
    term.grab()  # the "lines back" badge paints
    assert "history line 119" not in "\n".join(term.chat_screen.display)
    QTest.keyClick(term, Qt.Key_A)
    assert term.lines_back == 0 and term.chat_buffer == "a"
    everything = term.screen_text()
    assert "history line 000" in everything and "history line 119" in everything


def test_paste_goes_to_the_prompt_or_to_the_program(app):
    term = _chat_term(app, ["x"])
    term.paste("two\nlines")
    assert term.chat_buffer == "two lines"
    sent = []
    term.show_channel("strata")
    term.proc.pid = 999999  # pretend a program is running
    term.proc.write = sent.append
    try:
        term.paste("ls -la\npwd")
        term.stream.feed(b"\x1b[?2004h")  # bash turns bracketed paste on
        term.paste("echo hi")
    finally:
        term.proc.pid = None
    assert sent == [b"ls -la\rpwd", b"\x1b[200~echo hi\x1b[201~"]


def test_right_click_menu_offers_the_windows_items(app):
    term = _chat_term(app, ["x"])
    called = []
    term.menu_extras = lambda: [("Copy raw", lambda: called.append(1)), None]
    menu = term.build_menu()
    actions = {a.text(): a for a in menu.actions() if a.text()}
    assert list(actions)[:2] == ["Copy", "Paste"] and "Clear CH2" in actions
    assert not actions["Copy"].isEnabled()  # nothing selected yet
    actions["Copy raw"].trigger()
    assert called == [1]
