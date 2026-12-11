# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Every slash command, with no arguments and with a few odd ones, runs without a Python
error, before and after a model is loaded. Catches the crash nobody thought to test."""

import sys

import pytest

from phosphor.ui.commands import COMMANDS

from test_pages import HW, app, page, printed, pump, win  # noqa: F401  (fixtures)

ODD = {
    "/model": ["999", "zzz-no-such-model", "-1"], "/temp": ["abc", "9"], "/think": ["max"],
    "/context": ["0", "-5", "lots"], "/moe": ["x", "-2"], "/gpu": ["99", "cpu"],
    "/copy": ["nothing"], "/raw": ["x", "999"], "/tokens": ["999"], "/explain": ["zzz"],
    "/persona": ["zzz"], "/folder": ["remove /nope"], "/testlog": ["maybe"],
    "/engines": ["nonsense"], "/llama": ["use", "use x y", "check maybe"],
    "/theme": ["", "m"], "/compare": ["1", "1 1", "a b"], "/card": ["/proc/nope/x"],
    "/decode": ["1"], "/read": ["/nonexistent/file.txt"], "/web": ["maybe"],
    "/tools": ["web maybe", "zzz on", "find", "off", "auto"], "/task": ["zzz", "code", "off"],
    "/pick": ["zzz", "story"], "/remote": ["add nonsense", "add http://127.0.0.1:9 x",
                                         "remove nobody"],
    "/link": ["pair", "zzz"], "/verify": ["online"],
    "/character": ["zzz", "list", "off"], "/chats": ["1", "zzz"],
    "/story": ["zzz", "save", "load", "load /nonexistent/story.md", "remember"],
}
SKIP = {"/get", "/forget", "/clear", "/import", "/save", "/system", "/bench", "/compare",
        "/start", "/setup", "/image"}  # downloads, long runs, or wiping state: covered by their own tests


@pytest.fixture
def errors(monkeypatch):
    seen = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: seen.append(a))
    return seen


def run_all(app, win, errors):
    import re
    for cmd in COMMANDS:
        if cmd in SKIP:
            continue
        for arg in [""] + ODD.get(cmd, []):
            before = printed(win)
            win._send_text(f"{cmd} {arg}".strip())
            pump(app, lambda: False, 0.05)
            assert not errors, f"{cmd} {arg!r}: {errors[0][1]!r}"
            new = printed(win)[len(before):] if printed(win).startswith(before) else printed(win)
            # the command handler catches crashes and prints "<cmd> failed: SomeError: ..."
            crash = re.search(r"/\w+ failed: \w+(Error|Exception)\b.*", new)
            assert not crash, f"{cmd} {arg!r}: {crash.group(0)}"


def test_every_command_on_strata(app, win, errors):
    run_all(app, win, errors)


def test_every_command_on_a_folder_model(app, win, errors):
    if not win.models_scanned():
        win.scan_models()
        assert pump(app, lambda: win.models_scanned(), 20)
    prof = next(p for p in win.known_profiles() if p.is_folder)
    win.switch_model(prof)
    assert pump(app, lambda: win.engine.profile is prof and win.server_online(), 20)
    run_all(app, win, errors)


def test_switching_looks_while_a_model_loads_then_cancelling(app, win, errors, monkeypatch):
    from phosphor.ui import theme
    monkeypatch.setenv("FAKE_LLAMA_SLOW", "30")
    if not win.models_scanned():
        win.scan_models()
        assert pump(app, lambda: win.models_scanned(), 20)
    prof = next(p for p in win.known_profiles() if p.is_folder)
    prof.want_context = 384  # a new command line, so it really (slowly) starts
    win.switch_model(prof)
    assert pump(app, lambda: win.model_btn.text() == "✕ CANCEL LOAD", 20)
    for name in theme.ORDER * 2:
        win.set_look(name, say=False)
        pump(app, lambda: False, 0.05)
    assert win.model_btn.text() == "✕ CANCEL LOAD"  # a new look doesn't lose the load
    win.cancel_all()
    assert pump(app, lambda: "Load cancelled" in win.log.toPlainText(), 20)
    assert not errors
    win.set_look("crt", say=False)


def test_letters_stay_on_the_grid_when_the_font_renders_wider_or_narrower(app, win):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QFont, QFontMetricsF
    t = win.term
    t._measure()
    f = t._grid_font(False, t)
    assert f.letterSpacing() == 0  # measured on the same device: no nudge needed
    t.cw += 1.5  # as if the font had changed under it since it was measured
    t._grid_fonts = {}
    f = t._grid_font(False, t)
    assert f.letterSpacingType() == QFont.AbsoluteSpacing and abs(f.letterSpacing() - 1.5) < 0.05
    assert abs(QFontMetricsF(f, t).horizontalAdvance("MMMM") - 4 * t.cw) < 0.5
    # a real font change re-measures the grid and lays the screen out again
    cols = t.cols
    t.font_.setPointSize(t.font_.pointSize() + 4)
    t.bold_font.setPointSize(t.font_.pointSize())
    app.sendEvent(t, QEvent(QEvent.FontChange))
    assert pump(app, lambda: t.cols < cols, 20)
    assert abs(t.cw - QFontMetricsF(t.font_, t).horizontalAdvance("M")) < 0.001
