# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.7: /start, /import, /engines, /doctor, /compare and /card, through a real
(offscreen) window with a fake llama-server and a mock Strata."""

import json

import pytest
from PySide6.QtGui import QImage

from phosphor import compare, importer, models
from phosphor.ui import card as card_mod

from test_pages import HW, app, page, printed, pump, win  # noqa: F401  (fixtures)


def folder_model(app, win):
    if not win.models_scanned():
        win.scan_models()
        assert pump(app, lambda: win.models_scanned(), 20)
    return next(p for p in win.known_profiles() if p.is_folder)


def test_start_walks_through_the_steps_as_things_happen(app, win):
    win.guide.reset()
    win._send_text("/start")
    text = printed(win)
    assert "## START HERE" in text or "## YOUR FIRST RUN" in text
    # the folder already holds a model, so step 1 is done and step 2 is shown
    assert "✓ 1. Get a model" in text and "▸ 2. Load it" in text
    assert "STEP 2 OF 7: LOAD IT" in text
    prof = folder_model(app, win)
    win.switch_model(prof)
    assert pump(app, lambda: "✓ STEP 2 DONE: Load it" in printed(win), 20)
    assert "STEP 3 OF 7: ASK IT SOMETHING" in printed(win)
    win._send_text("hello")
    assert pump(app, lambda: "✓ STEP 3 DONE" in printed(win), 20)
    win.term.show_channel("stats")
    assert pump(app, lambda: "✓ STEP 4 DONE" in printed(win))
    win.term.show_channel("experts")
    assert pump(app, lambda: "✓ STEP 5 DONE" in printed(win))
    win.term.show_channel("chat")
    win._send_text("/bench")
    assert pump(app, lambda: "✓ STEP 6 DONE" in printed(win), 20)
    win._send_text("/doctor")
    assert pump(app, lambda: "✓ STEP 7 DONE" in printed(win), 20)
    assert "last step of /start" in printed(win)
    assert not win.guide.active and win.guide.finished
    win._send_text("/start")
    assert "All seven done" in printed(win)
    win._send_text("/start off")
    assert win.guide.state.get("off")


def test_doctor_reads_the_running_folder_model(app, win):
    prof = folder_model(app, win)
    win.switch_model(prof)
    assert pump(app, lambda: win.engine.profile is prof and win.server_online(), 20)
    win._send_text("/doctor")
    assert pump(app, lambda: "## DOCTOR" in printed(win), 20)
    text = printed(win)
    assert "Tiny-MoE-A1B-Q4_K_M" in text and "Estimates come from memory bandwidth" in text
    assert any(m in text for m in ("✓ OK", "▸ FIX", "? CHECK"))


def test_engines_hide_and_show(app, win):
    win._send_text("/engines phosphor")
    text = printed(win)
    assert "LLAMA.CPP  on" in text and "LM STUDIO  off" in text and "STRATA     off" in text
    assert models.sources(win.cfg) == ["phosphor"]
    assert pump(app, lambda: win.models_scanned())
    assert all(p.is_folder for p in win.known_profiles())
    win._send_text("/engines all")
    assert models.sources(win.cfg) == list(models.ENGINES)
    assert pump(app, lambda: any(p.name == "Strata" for p in win.known_profiles()))


def test_import_dry_run_then_move_then_undo(app, win, tmp_path, monkeypatch):
    lms = tmp_path / "lms"
    f = lms / "pub" / "Repo-GGUF" / "Small-Q4_K_M.gguf"
    f.parent.mkdir(parents=True)
    from make_gguf import write_tiny
    write_tiny(f)
    monkeypatch.setattr(importer, "LOG_PATH", tmp_path / "imports.jsonl")
    monkeypatch.setattr(importer, "find", lambda source="all": importer.find_lmstudio([lms]))
    win._send_text("/import")
    assert pump(app, lambda: "## IMPORT   (a dry run" in printed(win), 20)
    assert f.exists()
    win._send_text("/import move")
    assert pump(app, lambda: "Done: 1 model(s) now in" in printed(win), 20)
    moved = win.folder / "pub" / "Repo-GGUF" / "Small-Q4_K_M.gguf"
    assert moved.exists() and not f.exists()
    assert pump(app, lambda: win.models_scanned() and any(
        p.path == str(moved) for p in win.known_profiles()), 10)
    win._send_text("/import undo")
    assert pump(app, lambda: "Put back 1 file(s)" in printed(win), 20)
    assert f.exists() and not moved.exists()


def test_compare_two_models_side_by_side_then_back(app, win, monkeypatch, tmp_path):
    monkeypatch.setattr(compare, "PATH", tmp_path / "compare.csv")
    assert pump(app, lambda: win.server_online())
    folder_model(app, win)
    win._send_text("/compare")
    assert "## COMPARE" in printed(win) and "/compare 1 2" in printed(win)
    names = [p.name for p in win.known_profiles()]
    a = names.index("Tiny-MoE-A1B-Q4_K_M") + 1
    b = names.index("Strata") + 1
    win._send_text(f"/compare {a} {b} -- say hello")
    assert pump(app, lambda: not win._comparing and "Which answer is better" in printed(win), 40)
    text = " ".join(printed(win).split())  # however the screen's width wrapped it
    # side by side on a wide screen, one under the other on a narrow one
    assert "question: say hello" in text and "tok/s" in text
    assert " │ " in text or "── Strata" in text
    rows = (tmp_path / "compare.csv").read_text().splitlines()
    assert len(rows) == 3 and "Tiny-MoE-A1B-Q4_K_M" in rows[1]
    # back on the model it started with (Strata), the engine stopped
    assert pump(app, lambda: win.engine.profile is not None
                and win.engine.profile.name == "Strata" and win.model_btn.isEnabled(), 20)
    win._send_text(f"/compare {a} {a}")
    assert "the same one twice" in printed(win)


def test_card_after_a_bench_is_a_real_png_with_no_private_names(app, win, tmp_path,
                                                                 monkeypatch):
    monkeypatch.setattr(card_mod, "card_dir", lambda: tmp_path / "cards")
    win._send_text("/card")
    assert "No benchmark yet" in printed(win)
    win._send_text("/bench")
    assert pump(app, lambda: win._last_bench is not None, 20)
    win._send_text("/card")
    assert win.last_card is not None and win.last_card.exists()
    img = QImage(str(win.last_card))
    assert (img.width(), img.height()) == (1200, 630)
    lines = card_mod.card_lines({"model": "m", "tok_s": 87.4, "gpu": "RTX 4060", "cpu": "R7",
                                 "pcie_now": "Gen4 x8", "pcie_max": "Gen4 x8",
                                 "mode": "full", "runs": 3, "version": "0.7.0",
                                 "counts": "server", "build": "b12017", "engine": "llama.cpp"})
    assert lines["big"] == "87.4" and "median of 3" in lines["engine"]
    assert "(max" not in lines["gpu"]  # the same link twice is said once
    import getpass
    import socket
    blob = json.dumps(lines)
    assert getpass.getuser() not in blob and socket.gethostname() not in blob


@pytest.mark.fresh
def test_a_fresh_start_loads_the_folder_model_by_itself(app, win):
    from phosphor import llamacpp
    # a first start reads the model cold: on GitHub's Windows machines (which scan each new
    # program) that alone can take longer than 20 s
    assert pump(app, lambda: win.engine.profile is not None and win.engine.profile.is_folder
                and win.server_online(), 60)
    assert llamacpp.current is not None and llamacpp.current.running
    assert win.engine_name() == "llamacpp" and not win.no_model
    # the button follows once the load is reported done (a moment after the server answers)
    assert pump(app, lambda: "Tiny-MoE-A1B-Q4_K_M" in win.model_btn.text(), 30)


def test_no_model_and_no_strata_means_the_guide(app, tmp_path, monkeypatch):
    from pathlib import Path

    from phosphor import bench, config, testlog
    from phosphor.plugins import load_registry
    from phosphor.ui import picker
    from phosphor.ui import window as window_mod
    monkeypatch.setattr(picker, "strata_installed", lambda: False)
    monkeypatch.setattr(window_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(models, "STATE_PATH", tmp_path / "models.json")
    monkeypatch.setattr(bench, "BENCH_PATH", tmp_path / "bench.csv")
    monkeypatch.setattr(testlog, "PATH", tmp_path / "testlog.csv")
    monkeypatch.setattr(models, "discover_lmstudio", lambda *a, **k: [])
    cfg = config.load(Path("/nonexistent.toml"))
    cfg["strata"]["url"] = "http://127.0.0.1:9"
    cfg["lmstudio"]["url"] = "http://127.0.0.1:9"
    cfg["tts"]["backend"] = "none"
    cfg["ui"]["boot_animation"] = False
    cfg["ui"]["show_hardware"] = False
    cfg["stt"]["preload"] = False
    cfg["models"]["folders"] = [str(tmp_path / "empty")]
    w = window_mod.MainWindow(cfg, load_registry(), hw=HW)
    try:
        w.show()
        assert w.no_model and w.engine_name() == "none"
        assert "none yet" in w.model_btn.text()
        assert not hasattr(w, "launch_btn") and not hasattr(w, "stop_btn")
        assert w.term.channel == "chat"  # it opens on CH2 (0.18.8); the boot screen is CH1
        w.term.show_channel("strata")
        boot = w.term.screen_text()
        assert "phosphor / llama.cpp" in boot and "none yet" in boot and "/start" in boot
        assert pump(app, lambda: "## START HERE" in printed(w), 20)  # first run
        w._send_text("what is up?")
        assert "No model yet" in "\n".join(a for a in [w.log.toPlainText()])
        w._send_text("/doctor")
        assert pump(app, lambda: "No model yet" in printed(w), 20)
    finally:
        w.closeEvent = lambda e: (w.engine.shutdown(), e.accept())
        w.close()


def test_shell_button_opens_a_shell_and_closes_it(app, win):
    assert win.shell_btn.text() == "$ SHELL" and win.shell_btn.isEnabled()
    win.shell_btn.click()
    assert pump(app, lambda: win.term.running, 20)
    assert win.shell_btn.text() == "✕ CLOSE SHELL" and win.shell_btn.isEnabled()
    win.shell_btn.click()
    assert pump(app, lambda: not win.term.running, 20)
    assert win.shell_btn.text() == "$ SHELL"


def test_cate_tech_is_credited_in_the_boot_screen_about_card_and_copies(app, win, monkeypatch):
    from phosphor import brand
    monkeypatch.setattr(brand, "_links", ["example.org/phosphor"])
    win.term.show_channel("strata")  # the boot screen
    assert "Cate-Tech" in win.term.screen_text()
    win._send_text("/about")
    text = printed(win)
    assert "Phosphor" in text and "by Cate-Tech" in text and "example.org/phosphor" in text
    foot = card_mod.card_lines({"model": "m", "tok_s": 1.0, "version": "0.7.6"})["foot"]
    assert "by Cate-Tech" in foot and "example.org/phosphor" in foot
    win._send_text("/copy bench")
    assert "No benchmark yet" in printed(win)
    win._send_text("/bench")
    assert pump(app, lambda: win._last_bench is not None, 20)
    win._send_text("/copy bench")
    assert pump(app, lambda: "ready to paste" in printed(win), 20)
    assert "by Cate-Tech" in win._last_bench_text and "example.org/phosphor" in win._last_bench_text


def test_closing_hides_at_once_and_cleans_up_on_another_thread(app, win, monkeypatch):
    import threading

    from PySide6.QtGui import QCloseEvent
    from PySide6.QtWidgets import QApplication

    from phosphor import llamacpp
    from phosphor.ui import window as window_mod
    stopped = {}
    monkeypatch.setattr(llamacpp, "stop_current",
                        lambda: stopped.setdefault("thread", threading.current_thread()))
    quits = []
    monkeypatch.setattr(QApplication, "quit", lambda *a: quits.append(1))
    monkeypatch.setattr(window_mod.QTimer, "singleShot", staticmethod(lambda *a: None))
    win.show()
    ev = QCloseEvent()
    window_mod.MainWindow.closeEvent(win, ev)
    assert not ev.isAccepted() and win.isHidden()  # the window is gone at once
    assert pump(app, lambda: bool(stopped), 20)
    assert stopped["thread"] is not threading.main_thread()  # the slow part is not on the GUI thread
    QApplication.setQuitOnLastWindowClosed(True)
    win._closing = False


def test_model_button_cancels_a_load_and_keeps_the_old_model(app, win, monkeypatch):
    monkeypatch.setenv("FAKE_LLAMA_SLOW", "30")
    before = win.engine.profile
    prof = folder_model(app, win)
    prof.want_context = 256  # a different command line, so it really restarts (slowly)
    win.switch_model(prof)
    assert pump(app, lambda: win.model_btn.text() == "✕ CANCEL LOAD", 20)
    win.model_btn.click()
    assert pump(app, lambda: "Load cancelled" in win.log.toPlainText(), 20)
    assert win._load_cancel is None and "CANCEL" not in win.model_btn.text()
    assert win.model_btn.isEnabled() and win.engine.profile is before


def test_stats_image_button_runs_a_bench_then_asks_where_downloads_first(app, win, tmp_path,
                                                                         monkeypatch):
    from phosphor.ui import card as card_mod
    from phosphor.ui import window as window_mod
    downloads = card_mod.downloads_dir()
    asked, offered = [], []
    monkeypatch.setattr(window_mod, "ask_run_bench", lambda parent: offered.append(1) or True)
    chosen = tmp_path / "Shared" / "my-card"  # no .png: one is added
    chosen.parent.mkdir()
    monkeypatch.setattr(window_mod, "ask_save_path",
                        lambda parent, start: asked.append(start) or str(chosen))
    assert pump(app, lambda: win.server_online(), 20)
    assert win.card_btn.text() == "⤓ STATS IMAGE" and win._last_bench is None
    win.card_btn.click()
    assert offered and win._card_after_bench
    assert pump(app, lambda: bool(asked), 30)  # the bench ran, then the dialog opened
    assert asked[0].parent == downloads and asked[0].name.startswith("phosphor-stats-")
    saved = chosen.with_name("my-card.png")
    assert pump(app, lambda: saved.exists(), 20) and win.last_card == saved
    assert QImage(str(saved)).width() == 1200
    assert "Saved the stats image to" in printed(win)
    # next time the dialog opens where the last one went
    asked.clear()
    win.save_stats_image()
    assert asked and asked[0].parent == chosen.parent
    # cancelling saves nothing
    monkeypatch.setattr(window_mod, "ask_save_path", lambda parent, start: "")
    before = set(chosen.parent.iterdir())
    win.save_stats_image()
    assert set(chosen.parent.iterdir()) == before
    assert "not saved" in win.statusBar().currentMessage()


def test_card_command_saves_to_downloads_or_a_folder_you_name(app, win, tmp_path):
    from phosphor.ui import card as card_mod
    win._send_text("/bench")
    assert pump(app, lambda: win._last_bench is not None, 20)
    win._send_text("/card")
    assert win.last_card.parent == card_mod.downloads_dir() and win.last_card.exists()
    elsewhere = tmp_path / "cards for posting"
    win._send_text(f"/card {elsewhere}")
    assert win.last_card.parent == elsewhere and win.last_card.exists()
    win._send_text("/card")  # the folder used last is remembered
    assert win.last_card.parent == elsewhere
