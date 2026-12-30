# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""A bug sweep, run by hand before a release (about a minute and a half):

    QT_QPA_PLATFORM=offscreen python -m pytest -q tests/sweep_commands.py -s

Every command that changes nothing outside the window, with no argument and with odd ones,
in both views; every page at many sizes; every look, view and channel at several window
sizes. Anything that raises is a bug. Not collected with the ordinary tests (its name)."""
import sys
import traceback

from test_commands import app, pump, win  # noqa: F401  (the real window fixture)

from phosphor import story
from phosphor.ui import commands as cmds
from phosphor.ui import terminal, theme

# these download, start servers, open file dialogs, or leave the window
SKIP = {"/get", "/setup", "/llama", "/import", "/menu", "/update", "/quit", "/exit", "/restart",
        "/link", "/remote", "/bench", "/image", "/verify", "/shell", "/strata", "/unload",
        "/reload", "/model", "/pick", "/start", "/voice", "/read", "/compare", "/save", "/bug",
        "/card", "/net", "/search", "/tour", "/welcome", "/folder", "/engines", "/send"}
ARGS = ["", "zzz", "off", "on", "list", "0", "-1", "999999999", "../../etc/passwd", "ünï çødé ✓",
        "a" * 600, "'; rm -rf / #", "%s %d {0} {x}", "  ", "1 2 3 4 5", "auto", "help"]


def test_sweep(app, win, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(story, "DATA_DIR", tmp_path)
    errors = []
    old = sys.excepthook
    sys.excepthook = lambda t, v, tb: errors.append(
        ("a Qt slot", "".join(traceback.format_exception(t, v, tb))[-900:]))
    names = [c for c in cmds.COMMANDS if c not in SKIP]
    print(f"\n{len(names)} commands x {len(ARGS)} arguments x 2 views")
    try:
        for view in ("full", "simple"):
            win.set_view(view)
            for name in names:
                for arg in ARGS:
                    line = f"{name} {arg}".rstrip()
                    try:
                        win.commands.handle(line)
                        pump(app, lambda: False, timeout=0.01)
                    except Exception:
                        errors.append((line, traceback.format_exc()[-900:]))
        win.set_view("full")
        for name, render in win.term.page_render.items():
            for cols in (1, 5, 20, 37, 60, 80, 132, 250):
                for rows in (0, 1, 5, 24, 80):
                    try:
                        render(cols, rows)
                    except Exception:
                        errors.append((f"page {name} at {cols}x{rows}", traceback.format_exc()[-900:]))
        for look in theme.ORDER:
            win.set_look(look)
            for view in ("full", "simple", "full"):
                win.set_view(view)
                for size in ((1280, 800), (900, 600), (700, 500), (1920, 1080)):
                    win.resize(*size)
                    for channel, _label in terminal.CHANNELS:
                        try:
                            win.term.show_channel(channel)
                            pump(app, lambda: False, timeout=0.02)
                            win.grab()
                        except Exception:
                            errors.append((f"{look} {view} {size} {channel}",
                                           traceback.format_exc()[-900:]))
    finally:
        sys.excepthook = old
    for where, tb in errors:
        print("=== ", where, "\n", tb)
    assert not errors, f"{len(errors)} error(s): {[w for w, _ in errors][:8]}"
