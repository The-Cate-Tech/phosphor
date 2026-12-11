# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.13.0: Strata's state in words on the status line: STARTING (how long, and the last
thing it printed), READY, NOT ANSWERING, STOPPED."""

import time

import pytest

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


# ------------------------------------------------------------------ 0.18.11: no Strata, no word of it

@pytest.mark.no_strata
@pytest.mark.fresh
def test_a_fresh_install_without_strata_never_mentions_it(app, win):
    """Friends without Strata were told "STRATA: STOPPED (pick it under MODEL to start
    it)", with no Strata to pick."""
    win.engine.profile = None  # nothing picked yet
    win._on_server(None)
    text = win.server_label.text()
    assert text.startswith("NO MODEL YET") and "STRATA" not in text.upper()


@pytest.mark.no_strata
def test_without_strata_it_is_not_in_the_model_list(app, win):
    from phosphor import models
    names = [p.name for p in models.all_profiles(win.cfg, win.known_profiles())]
    assert "Strata" not in names


def test_with_strata_installed_it_is_listed(app, win):
    from phosphor import models
    names = [p.name for p in models.all_profiles(win.cfg, win.known_profiles())]
    assert "Strata" in names


def test_the_menu_entry_offers_strata_only_where_it_is_installed(tmp_path):
    from phosphor import desktop
    app_path = tmp_path / "Phosphor.AppImage"
    without = desktop.entry_text(app_path, "0.18.11", strata=False)
    with_it = desktop.entry_text(app_path, "0.18.11", strata=True)
    assert "Start with Strata" not in without and "Actions=" not in without
    assert "Start with Strata" in with_it and "Actions=launch;" in with_it
    assert "[Desktop Entry]" in without and "Exec=" in without


def test_the_self_check_skips_strata_when_it_is_absent(monkeypatch, capsys, tmp_path):
    import shutil as sh
    from phosphor import __main__ as main_mod, config
    from phosphor.llm import StrataClient
    real_which = sh.which
    monkeypatch.setattr(main_mod.shutil, "which",
                        lambda name, *a, **k: None if name == "strata" else real_which(name, *a, **k))
    monkeypatch.setenv("HOME", str(tmp_path))  # no ~/.local/bin/strata either
    monkeypatch.setattr(StrataClient, "ping", lambda self, *a, **k: None)
    cfg = config.load(tmp_path / "none.toml")
    try:
        main_mod.check(cfg)
    except SystemExit:
        pass
    out = capsys.readouterr().out
    assert "Strata isn't installed, and isn't needed" in out
    assert "Picking Strata under MODEL" not in out and "strata server" not in out
