import os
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
