# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.13.0: Strata's state in words on the status line: STARTING (how long, and the last
thing it printed), READY, NOT ANSWERING, STOPPED."""

import time

from test_pages import HW, app, pump, win  # noqa: F401  (fixtures)
from test_unload import printed


def _strata(win):
    prof = win.engine.profile
    assert prof is None or prof.kind == "strata"  # the tests start on built-in Strata


def test_stopped_says_how_to_start_it(app, win):
    _strata(win)
    win._ch1_strata = False
    win._on_server(None)
    assert win.server_label.text().startswith("STRATA: STOPPED")


def test_starting_counts_up_and_shows_its_last_line(app, win):
    _strata(win)
    # the window pings its server every 3 s in the background, and the test window's fake
    # server answers: on a slow run a ping landed mid-test and counted as Strata having
    # answered (NOT ANSWERING instead of STARTING). Here Strata answers only when the test
    # says so.
    win.client.ping = lambda *a, **k: None
    win.cfg["strata"]["command"] = "echo 'loading qwen36 ud-q4_k_xl: 41%'; sleep 30"
    assert win._start_strata_monitor() == ""
    assert pump(app, lambda: "41%" in win.term.last_line(), 20)
    # backdated right before the check: set earlier, the wait above (seconds, on a busy
    # machine) pushed the count past 1:19 and the test failed for no reason
    win._strata_began = time.monotonic() - 75
    win._strata_answered = False  # a ping sent before the line above can't have counted
    win._on_server(None)
    text = win.server_label.text()
    assert text.startswith("STRATA: STARTING 1:1") and "loading qwen36 ud-q4_k_xl: 41%" in text
    win._on_server("qwen36")  # it answers
    assert win.server_label.text() == "STRATA: READY  qwen36"
    assert "Strata is ready (" in printed(win)
    win._on_server(None)  # still running, stopped answering
    assert win.server_label.text().startswith("STRATA: NOT ANSWERING")
    win.term.terminate()
    assert pump(app, lambda: not win.term.running, 20)


def test_a_strata_that_dies_while_starting_is_said(app, win):
    _strata(win)
    win.cfg["strata"]["command"] = "echo 'error: port 8081 is already in use'; exit 1"
    assert win._start_strata_monitor() == ""
    assert pump(app, lambda: "Strata stopped before it answered" in printed(win), 20)
    win._on_server(None)
    assert win.server_label.text().startswith("STRATA: STOPPED")


def test_a_folder_model_shows_the_plain_server_line(app, win):
    from test_unload import _load_folder_model
    from phosphor import llamacpp
    _load_folder_model(app, win)
    win._on_server("whatever")
    assert win.server_label.text().startswith("SERVER: ONLINE")
    llamacpp.stop_current()
