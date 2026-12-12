# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.18.14: scrolling the screen. A wheel notch moves three lines and a spin speeds up;
Shift+wheel moves a page; a touchpad's small movements add up; the bar on the right drags
and jumps; and new text no longer pulls you down while you read back."""

import time

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from test_pages import HW, app, pump, win  # noqa: F401  (fixtures)


def _wheel(t, dy, pixel=0, mods=Qt.NoModifier):
    ev = QWheelEvent(QPointF(50, 50), QPointF(50, 50), QPoint(0, pixel), QPoint(0, dy),
                     Qt.NoButton, mods, Qt.ScrollUpdate if pixel else Qt.NoScrollPhase, False)
    QApplication.sendEvent(t, ev)


def _fill(win, n=300):
    a = QApplication.instance()
    t = win.term
    pump(a, lambda: False, timeout=0.3)
    t.show_channel("chat")
    for i in range(n):
        t.chat_print(f"line {i} " + "word " * 8)
    assert pump(a, lambda: not t.tape.busy, timeout=60)
    t.scroll_to_bottom()
    return t


def test_a_notch_moves_three_lines_and_a_spin_goes_faster(win):
    t = _fill(win)
    _wheel(t, 120)
    assert t.lines_back == 3
    t.scroll_to_bottom()
    time.sleep(0.2)
    for _ in range(12):  # notches arriving close together: a spin
        _wheel(t, 120)
    assert t.lines_back > 12 * 3
    t.scroll_to_bottom()
    time.sleep(0.2)
    _wheel(t, 120, mods=Qt.ShiftModifier)
    assert t.lines_back == t.screen.lines - 1  # a page


def test_a_touchpad_scrolls_as_far_as_the_fingers_move(win):
    t = _fill(win)
    for _ in range(8):  # eight small movements of 10 pixels, not eight lines
        _wheel(t, 15, pixel=10)
    assert t.lines_back == int(80 / t.ch)
    t.scroll_to_bottom()
    _wheel(t, 4, pixel=3)  # less than a line: nothing yet…
    assert t.lines_back == 0


def test_new_text_waits_below_while_you_read_back(win):
    a = QApplication.instance()
    t = _fill(win)
    t.scroll_lines(-60)
    top = t.screen.display[0]
    t.chat_print("A NEW ANSWER ARRIVES")
    assert pump(a, lambda: not t.tape.busy, timeout=20)
    assert t.lines_back == 60 and t.screen.display[0] == top  # you stay where you were
    assert t.held and "new text below" in t._badge_text()
    t.scroll_lines(10**6)  # coming back down shows it
    assert not t.held and t.lines_back == 0
    assert any("A NEW ANSWER ARRIVES" in ln for ln in t.screen.display)


def test_typing_brings_the_new_text_too(win):
    a = QApplication.instance()
    t = _fill(win)
    t.scroll_lines(-20)
    t.chat_print("WHILE YOU WERE AWAY")
    assert pump(a, lambda: not t.tape.busy, timeout=20)
    t.scroll_to_bottom()
    assert any("WHILE YOU WERE AWAY" in ln for ln in t.screen.display)


def test_shell_output_waits_too(win):
    t = win.term
    t.show_channel("strata")
    for i in range(200):
        t.feed_text(f"log {i}\n")
    t.scroll_lines(-30)
    top = t.screen.display[0]
    t.feed_text("ENGINE SAYS SOMETHING\n")
    assert t.screen.display[0] == top and t.held
    t.scroll_to_bottom()
    assert any("ENGINE SAYS SOMETHING" in ln for ln in t.screen.display)


def test_the_bar_jumps_and_drags(win):
    t = _fill(win)
    assert t._bar_shown()
    bar = t._bar_rect()
    x = bar.center().x()

    def press(kind, y):
        ev = QMouseEvent(kind, QPointF(x, y), QPointF(x, y), Qt.LeftButton,
                         Qt.LeftButton if kind != QMouseEvent.MouseButtonRelease else Qt.NoButton,
                         Qt.NoModifier)
        QApplication.sendEvent(t, ev)

    press(QMouseEvent.MouseButtonPress, bar.top() + 1)  # the top of the track: the start
    press(QMouseEvent.MouseButtonRelease, bar.top() + 1)
    assert "line 0 " in "\n".join(t.screen.display)
    thumb = t._thumb_rect()
    press(QMouseEvent.MouseButtonPress, thumb.center().y())  # drag the thumb to the bottom
    press(QMouseEvent.MouseMove, bar.bottom() + 50)
    press(QMouseEvent.MouseButtonRelease, bar.bottom() + 50)
    assert t.lines_back == 0


def test_shift_home_and_end(win):
    from PySide6.QtGui import QKeyEvent
    t = _fill(win)
    QApplication.sendEvent(t, QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Home, Qt.ShiftModifier))
    assert "line 0 " in "\n".join(t.screen.display)
    QApplication.sendEvent(t, QKeyEvent(QKeyEvent.KeyPress, Qt.Key_End, Qt.ShiftModifier))
    assert t.lines_back == 0
