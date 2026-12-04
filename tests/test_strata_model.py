# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Strata is a model like any other: picking it under MODEL starts it, UNLOAD stops it,
RELOAD starts it again. There is no LAUNCH STRATA or STOP STRATA button."""

import socket
import sys
from pathlib import Path

import pytest

from phosphor import llamacpp, models

from test_pages import HW, app, pump, win  # noqa: F401  (fixtures)
from test_unload import _load_folder_model
from test_unload import printed as _printed

TESTS = Path(__file__).resolve().parent


def printed(w) -> str:
    return " ".join(_printed(w).split())


@pytest.fixture
def strata(win, tmp_path):
    """A stand-in Strata that isn't running yet: a start command that serves the mock on a
    free port, and a stop command that ends it."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    pid = tmp_path / "strata.pid"
    script = tmp_path / "fake_strata.py"
    script.write_text(
        "import os, sys\n"
        f"sys.path.insert(0, {str(TESTS)!r})\n"
        "from mock_strata import serve\n"
        f"open({str(pid)!r}, 'w').write(str(os.getpid()))\n"
        f"srv, _, url = serve('tags', {port}, 0.002)\n"
        "print('stand-in strata at', url, flush=True)\n"
        "srv.serve_forever()\n")
    win.cfg["strata"]["url"] = f"http://127.0.0.1:{port}"
    win.cfg["strata"]["command"] = f"exec {sys.executable} {script}"
    win.cfg["strata"]["stop_command"] = f"kill $(cat {pid})"
    yield win
    if pid.exists():
        import os
        import signal
        try:
            os.kill(int(pid.read_text()), signal.SIGTERM)
        except (OSError, ValueError):
            pass


def test_there_are_no_strata_buttons_and_the_panel_is_grouped_by_job(app, win):
    assert not hasattr(win, "launch_btn") and not hasattr(win, "stop_btn")
    win.show()
    app.processEvents()
    same_row = lambda *bs: len({b.mapTo(win, b.rect().topLeft()).y() for b in bs}) == 1  # noqa: E731
    # TALK, MODEL (+ the GPU row, ENGINE/BENCH/STATS), MAKE, SYSTEM: top to bottom
    assert same_row(win.voice_btn, win.ptt_btn, win.hush_btn)
    assert same_row(win.effort_btn, win.forget_btn)
    assert same_row(win.model_btn, win.unload_btn)
    assert same_row(win.engine_btn, win.bench_btn, win.card_btn)
    assert same_row(win.pictures_btn, win.tools_btn)
    assert same_row(win.simple_btn, win.look_btn)  # 0.16: the view switch beside the look
    assert same_row(win.font_btn, win.shell_btn, win.bug_btn)
    y = lambda b: b.mapTo(win, b.rect().topLeft()).y()  # noqa: E731
    assert y(win.hush_btn) < y(win.model_btn) < y(win.engine_btn) < y(win.pictures_btn) \
        < y(win.look_btn)
    assert win.model_btn.width() > win.unload_btn.width()


def test_picking_strata_starts_it_unload_stops_it_reload_starts_it_again(app, strata):
    win = strata
    _load_folder_model(app, win)  # away from Strata, as on a computer that runs both
    win.switch_model(models.builtin_profile(win.cfg))
    assert pump(app, lambda: "Starting Strata (CH1 shows it)" in printed(win), 10)
    assert pump(app, lambda: "Now talking to Strata" in printed(win), 30)
    assert win.term.running and win._ch1_strata
    assert pump(app, lambda: win.server_online(), 10)
    assert llamacpp.current is None  # the folder model's engine was stopped for it
    assert win.unload_btn.text() == "⏏ UNLOAD"
    win.unload_btn.click()
    assert pump(app, lambda: "Unloaded Strata" in printed(win), 20)
    assert pump(app, lambda: not win.server_online(), 10)
    assert win.unload_btn.text() == "↻ RELOAD"
    assert pump(app, lambda: not win.term.running, 15)  # its monitor on CH1 closed
    win.unload_btn.click()
    assert pump(app, lambda: printed(win).count("Now talking to Strata") == 2, 30)
    assert pump(app, lambda: win.server_online(), 10)


def test_strata_cannot_start_while_your_shell_has_ch1(app, strata):
    win = strata
    _load_folder_model(app, win)
    win.shell_btn.click()
    assert pump(app, lambda: win.term.running, 10)
    win.switch_model(models.builtin_profile(win.cfg))
    assert pump(app, lambda: "CH1 is busy with your shell" in printed(win), 10)
    assert pump(app, lambda: "Strata is not available; staying on" in printed(win), 10)
    assert win.engine.profile.is_folder
    win.shell_btn.click()


def test_strata_that_is_not_installed_says_so(app, strata, monkeypatch):
    win = strata
    from phosphor.ui import picker
    monkeypatch.setattr(picker, "strata_installed", lambda: False)
    win.cfg["strata"]["command"] = "auto"
    _load_folder_model(app, win)
    win.switch_model(models.builtin_profile(win.cfg))
    assert pump(app, lambda: "Strata isn't installed on this computer" in printed(win), 10)
    assert win.engine.profile.is_folder and not win.term.running


def test_a_strata_that_dies_while_starting_is_reported(app, strata):
    win = strata
    win.cfg["strata"]["command"] = "echo 'strata: no such model'; exit 3"
    _load_folder_model(app, win)
    win.switch_model(models.builtin_profile(win.cfg))
    assert pump(app, lambda: "Strata stopped before it was ready" in printed(win), 20)
    assert win.engine.profile.is_folder
