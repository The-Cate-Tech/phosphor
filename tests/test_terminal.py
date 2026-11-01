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
