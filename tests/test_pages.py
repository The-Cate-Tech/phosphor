# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""CH3 STATS and CH4 EXPERTS, the new /commands, and switching to a folder model run
by (a stand-in for) llama-server, all through a real offscreen main window."""

import os
import stat
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

pytest.importorskip("gguf")

from phosphor import bench, config, getmodel, hardware, llamacpp, models, testlog  # noqa: E402
from phosphor.plugins import load_registry  # noqa: E402
from phosphor.ui import screens  # noqa: E402
from phosphor.ui import window as window_mod  # noqa: E402

from make_gguf import write_tiny  # noqa: E402
from mock_strata import serve  # noqa: E402

FAKE = Path(__file__).with_name("fake_llama_server.py")
from fakeprog import end_leftovers, python_program  # noqa: E402
HW = hardware.Hardware(
    cpu_model="AMD Ryzen 9 5900X 12-Core Processor", physical_cores=12, threads=24, avx2=True,
    ram_gb=125.7, cpu_vendor="amd", cpu_family=25, cpu_model_id=0x21,
    distro="Rocky Linux 10.2 (Red Quartz)", distro_id="rocky",
    gpus=[hardware.GPU(0, "NVIDIA GeForce RTX 4070 Ti SUPER", 16376, used_mb=900, util=4.0,
                       temp=41.0, power=22.0, power_limit=285.0, bus_id="0000:2b:00.0",
                       pcie_gen=1, pcie_width=16, pcie_gen_max=4, pcie_width_max=16,
                       driver="580.95"),
          hardware.GPU(1, "NVIDIA GeForce RTX 4060", 8188, bus_id="0000:05:00.0", pcie_gen=1,
                       pcie_width=4, pcie_gen_max=3, pcie_width_max=4, driver="580.95")])


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app, tmp_path, monkeypatch, request):
    exe = python_program(tmp_path / "bin" / "llama-server", FAKE)  # .cmd on Windows
    monkeypatch.setattr(window_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(window_mod, "transcript_dir", lambda: tmp_path / "transcripts")
    monkeypatch.setattr(models, "STATE_PATH", tmp_path / "models.json")
    monkeypatch.setattr(bench, "BENCH_PATH", tmp_path / "bench.csv")
    monkeypatch.setattr(testlog, "PATH", tmp_path / "testlog.csv")
    monkeypatch.setattr(models, "discover_lmstudio", lambda *a, **k: [])
    monkeypatch.setattr(hardware, "query_gpus", lambda timeout=3.0: HW.gpus)
    srv, handler, url = serve("tags")
    folder = tmp_path / "models"
    folder.mkdir()
    write_tiny(folder / "Tiny-MoE-A1B-Q4_K_M.gguf", n_expert=8, n_expert_used=2, n_layer=6)
    cfg = config.load(Path("/nonexistent.toml"))
    cfg["strata"]["url"] = url
    cfg["lmstudio"]["url"] = "http://127.0.0.1:9"
    cfg["tts"]["backend"] = "none"
    cfg["ui"]["boot_animation"] = False
    cfg["ui"]["show_hardware"] = False
    cfg["stt"]["preload"] = False
    cfg["models"]["folders"] = [str(folder)]
    cfg["llamacpp"]["command"] = str(exe)
    cfg["llamacpp"]["port"] = 18600 + os.getpid() % 300
    if "fresh" not in request.keywords:  # most tests: Strata was picked last time
        models.set_active("Strata", tmp_path / "models.json")
    w = window_mod.MainWindow(cfg, load_registry(), hw=HW)
    # The start-up notice about the web tools is on a timer of 0.8 s. A test that is about
    # the notice asks for it itself; left running, the timer opened a real notice before
    # the test's stand-in for it was in place whenever a runner was slow enough, and
    # every notice after it was then skipped ("one at a time").
    w._web_notice_timer.stop()
    w.handler = handler
    w.folder = folder
    w.resize(1280, 820)
    w.show()
    if "fresh" not in request.keywords:
        pump(app, lambda: w.server_online())
    # A first start greets on CH2 0.3 s after the window opens. Let it, before the test
    # begins: it took the screen back in the middle of a test on GitHub's runners twice
    # with 0.21.0, a different test each time (one had gone to CH8, the other to CH6).
    pump(app, lambda: (tmp_path / "welcomed").exists(), 5)
    yield w
    # as the real closeEvent does: stop a model that is still loading, and an engine job,
    # and wait for them, so no llama-server starts after the test is over
    for job in (w._load_cancel, getattr(w, "_llama_job", None)):
        if job is not None:
            job.set()
    pump(app, lambda: w._load_cancel is None and getattr(w, "_llama_job", None) is None, 20)
    w.closeEvent = lambda e: (w.engine.shutdown(), llamacpp.stop_current(), e.accept())
    w.close()
    srv.shutdown()
    llamacpp.stop_current()
    end_leftovers(str(tmp_path), request.node.name)  # Windows: note any it didn't stop
    # closed is not gone: a closed window keeps its timers (the 3-second server ping and
    # more), and a whole run left hundreds of them ticking, each test slower than the last.
    # Stop them, delete the window, and let Qt carry out the delete now.
    from PySide6.QtCore import QEvent, QTimer
    for t in w.findChildren(QTimer):
        t.stop()
    w.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)


def pump(app, pred, timeout=20.0):
    # waits until pred() is true: a generous limit costs nothing when it is, and keeps a
    # busy machine (GitHub's two-core runners, the full suite) from failing a test early
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.01)
    app.processEvents()
    return pred()


def printed(w) -> str:
    return "\n".join(str(a[0]) for k, a in w.term.tape.events if k == "print")


def page(w, name) -> str:
    return w.term.screen_text() if w.term.channel == name else ""


def test_alt_keys_and_buttons_reach_all_eight_channels(app, win):
    for key, name in ((Qt.Key_3, "stats"), (Qt.Key_4, "experts"), (Qt.Key_5, "vram"),
                      (Qt.Key_6, "pictures"), (Qt.Key_7, "manual"), (Qt.Key_8, "cast"),
                      (Qt.Key_2, "chat"), (Qt.Key_1, "strata")):
        ev = QKeyEvent(QKeyEvent.KeyPress, key, Qt.AltModifier)
        win.eventFilter(win.term, ev)
        assert win.term.channel == name
    labels = [lbl for _, lbl, _ in win.term._channel_buttons()]
    assert labels == ["CH1 ENGINE", "CH2 CHAT", "CH3 STATS", "CH4 EXPERTS", "CH5 VRAM",
                      "CH6 PICTURES", "CH7 MANUAL", "CH8 CAST"]
    rects = [r for _, _, r in win.term._channel_buttons()]
    assert all(a.right() < b.left() for a, b in zip(rects, rects[1:]))  # no overlap


def test_stats_page_shows_machine_pcie_and_bench(app, win):
    win.term.show_channel("stats")
    text = page(win, "stats")
    assert "MACHINE" in text and "Ryzen 9 5900X" in text and "Zen 3 (Ryzen 5000" in text
    assert "Rocky Linux 10.2" in text
    assert "GPU0 RTX 4070 Ti SUPER 16 GB   PCIe Gen1 x16 (max Gen4 x16)" in text
    assert "GPU1 RTX 4060 8 GB   PCIe Gen1 x4 (max Gen3 x4)" in text
    assert "no runs yet on this machine" in text
    assert "not test-logged on this machine" in text
    assert win._page_timer.isActive()
    win.term.show_channel("chat")
    assert not win._page_timer.isActive()  # nothing runs while the page is hidden


def test_quick_and_full_bench_fill_the_stats_page(app, win):
    win._send_text("/bench")
    assert pump(app, lambda: win._last_bench is not None, 20)
    assert "## BENCH" in printed(win) and "estimated" in printed(win)
    win._last_bench = None
    win._send_text("/bench full")
    assert pump(app, lambda: win._last_bench is not None, 30)
    lb = win._last_bench
    assert lb["mode"] == "full" and len(lb["runs"]) == bench.FULL_RUNS
    assert lb["prompt"] and lb["prompt"].get("prompt_tok_s")
    assert lb["monitor"]["gpus"][0]["pcie_gen_max"] == 4
    rows = bench.rows()
    assert rows[-1]["mode"] == "full" and rows[-1]["distro"].startswith("Rocky")
    assert rows[-1]["pcie_max"] == "Gen4 x16" and rows[-1]["engine"] == "strata"
    win.term.show_channel("stats")
    text = page(win, "stats")
    assert "LAST BENCH" in text and "median of 3" in text and "PCIe" in text


def test_folder_model_runs_on_phosphors_engine(app, win):
    win._send_text("/folder")
    assert pump(app, lambda: "YOUR MODEL FOLDERS" in printed(win))
    flat = "".join(printed(win).split())  # however the screen's width wrapped it
    assert "Tiny-MoE-A1B-Q4_K_M" in flat and "llama-server:" in flat
    prof = next(p for p in win.known_profiles() if p.is_folder)
    prof.device = "gpu:1"
    prof.cpu_moe = 2
    win.switch_model(prof)
    assert pump(app, lambda: win.engine.profile is prof and win.model_btn.isEnabled()
                and win.server_online(), 20)
    srv = llamacpp.current
    assert srv is not None and srv.running
    assert srv.cmd[srv.cmd.index("--device") + 1] == "CUDA1"  # GPU 1 matched by name
    assert srv.cmd[srv.cmd.index("--n-cpu-moe") + 1] == "2"
    assert win.engine_name() == "llamacpp" and win.device_label() == "CUDA1"
    assert win.context_limit() == 512
    # CH1 showed the engine's log while it loaded
    win.term.show_channel("strata")
    assert "model buffer size" in win.term.screen_text()
    # an answer with the server's exact counts
    win._send_text("hello")
    assert pump(app, lambda: win._stats["answers"] == 1, 20)
    assert win._last_turn.get("gen_tokens") and win._last_turn.get("prompt_tok_s")
    # CH4: the file's layout and the placement the engine reported
    win.term.show_channel("experts")
    assert pump(app, lambda: "WHERE THE BYTES ARE" in win.term.screen_text(), 20)
    text = win.term.screen_text()
    assert "8 experts per layer, 2 fire per token" in text and "6 layers" in text
    assert "CUDA1" in text and "engine says" in text and "PER TOKEN" in text
    assert "LAYER MAP" in text and "the experts of the first 2 layers live" in text
    # /gpu lists cards with links; /gpu 0 restarts on the other card
    win._send_text("/gpu")
    assert "RTX 4060" in printed(win) and "PCIe Gen1 x4 (max Gen3 x4)" in printed(win)
    win._send_text("/gpu 0")
    assert pump(app, lambda: llamacpp.current is not None and llamacpp.current is not srv
                and llamacpp.current.report.ready and win.model_btn.isEnabled(), 20)
    assert llamacpp.current.cmd[llamacpp.current.cmd.index("--device") + 1] == "CUDA0"
    win._send_text("/copy log")
    assert "llama-server's command line and log" in printed(win)
    assert QApplication.clipboard().text().startswith("$ ")
    # back to Strata frees the engine
    win.term.show_channel("chat")
    win._launch_back = True
    builtin = models.builtin_profile(win.cfg)
    win.switch_model(builtin)
    assert pump(app, lambda: llamacpp.current is None and win.engine.profile.name == "Strata", 20)


def test_engine_settings_commands_only_for_folder_models(app, win):
    win._send_text("/gpu 1")
    assert "applies to models from your own folder" in printed(win)
    win._send_text("/moe")
    assert "Strata picks this itself" in " ".join(printed(win).split())
    win._send_text("/context 8k")
    assert "/folder shows your folder models" in " ".join(printed(win).split())


def test_experts_page_for_strata_and_the_off_switch(app, win):
    win.term.show_channel("experts")
    text = page(win, "experts")
    assert "EXPERTS" in text and "can't find this model's file" in text
    win._send_text("/experts off")
    assert win.term.channel == "experts" and "switched off" in win.term.screen_text()
    assert win._placement() == (None, None, None)
    win._send_text("/experts on")
    assert "switched off" not in win.term.screen_text()


def test_get_lists_starters_and_downloads(app, win, monkeypatch):
    win._send_text("/get")
    assert "STARTER MODELS" in printed(win) and "qwen3-0.6b" in printed(win)

    def fake_download(starter, folder, progress=None, timeout=60.0, report=None, **kw):
        p = folder / starter.filename
        write_tiny(p)
        if progress:
            progress(50, 100)
            progress(100, 100)
        return p
    monkeypatch.setattr(getmodel, "download", fake_download)
    win._send_text("/get qwen3-0.6b")
    assert pump(app, lambda: "Saved " in printed(win), 20)
    assert (win.folder / "Qwen3-0.6B-Q8_0.gguf").exists() and "(100%)" in printed(win)
    assert pump(app, lambda: any(p.name == "Qwen3-0.6B-Q8_0" for p in win.known_profiles()
                                 if win.models_scanned()), 10)
    win._send_text("/get qwen3-0.6b")
    assert "is already in" in printed(win)


def test_folder_add_and_testlog(app, win, tmp_path):
    extra = tmp_path / "more"
    extra.mkdir()
    write_tiny(extra / "Another-1B.gguf")
    win._send_text(f"/folder add {extra}")
    assert pump(app, lambda: "Another-1B" in printed(win), 20)
    win._send_text("/testlog")
    assert "Nothing logged yet" in printed(win)
    win._send_text("/testlog ok voice and folder models fine")
    st = testlog.status(bench.machine_name(win.hw), win.hw.distro)
    assert st["result"] == "ok" and st["notes"] == "voice and folder models fine"
    win.term.show_channel("stats")
    assert "Tested here: Phosphor" in win.term.screen_text()
    win._send_text("/testlog list")
    assert "| machine | OS |" in printed(win)


def test_copy_stats_page_as_plain_text(app, win):
    win._send_text("/copy stats")
    text = QApplication.clipboard().text()
    assert text.startswith("Phosphor ") and "MACHINE" in text and "\x1b" not in text


def test_screens_render_without_data():
    out = screens.render_stats({}, 80, 24)
    assert "STATS" in out and "none yet" in out
    out = screens.render_experts({"model": {}}, 80, 24)
    assert "No model is running" in out


def test_long_pages_open_at_the_top_and_keep_their_place(app, win):
    t = win.term
    t.set_page_text("stats", "\r\n".join(f"line {i}" for i in range(120)))
    t.show_channel("stats")
    assert t.screen.display[0].startswith("line 0") and t.lines_back > 0
    t.keyPressEvent(QKeyEvent(QKeyEvent.KeyPress, Qt.Key_PageDown, Qt.NoModifier))
    top = t.screen.display[0]
    assert top.startswith("line ") and top != "line 0".ljust(len(top))
    t.refresh_page("stats")  # a redraw keeps the reader where they were
    assert t.screen.display[0] == top


def test_underscores_are_drawn_inside_the_cell(app, win):
    t = win.term
    assert 0 < t.underline_y <= t.ch - 1.5


def test_pages_wrap_at_words_and_ignore_colour_codes():
    line = "  \x1b[1mper token\x1b[0m about 2.6 GB is read of the 18.9 GB: that is why a mixture"
    parts = screens.wrap_ansi(line, 40)
    plain = [screens._ESC.sub("", p) for p in parts]
    assert all(len(p) <= 40 for p in plain)
    assert " ".join(p.strip() for p in plain) == screens._ESC.sub("", line).strip()
    assert plain[1].startswith("    ") and not plain[1].startswith("     ")
    assert parts[0].startswith("  \x1b[1mper token\x1b[0m")
    assert screens.wrap_ansi("short", 40) == ["short"]
    long_word = screens.wrap_ansi("x" * 100, 40)
    assert all(len(p) <= 40 for p in long_word) and "".join(p.strip() for p in long_word) == "x" * 100


def test_integrated_gpu_shows_reserved_memory_and_no_pcie(app, win, monkeypatch):
    from phosphor import hardware
    from phosphor.ui import screens
    igpu = hardware.GPU(index=1, name="AMD Radeon 680M", vram_mb=512, used_mb=512, vendor="amd",
                        integrated=True, gtt_mb=15000, pcie_gen=4, pcie_width=16,
                        pcie_gen_max=4, pcie_width_max=16)
    assert screens._mem_gb(512) == "0.5" and screens._mem_gb(8188) == "8" and screens._mem_gb(16376) == "16"
    monkeypatch.setattr(win.hw, "gpus", [igpu])  # HW is shared: put its cards back after
    win.term.show_channel("stats")
    text = page(win, "stats")
    assert "0.5 GB reserved" in text and "of system RAM" in text
    assert "PCIe" not in text.split("LIVE")[0].split("GPU1")[-1]


def test_opens_on_the_conversation_channel(win):
    """0.18.8: Phosphor opens on CH2, the conversation; the boot screen is still on CH1."""
    assert win.term.channel == "chat"
    win.term.show_channel("strata")
    assert "PHOSPHOR" in win.term.screen_text().upper()


def test_start_channel_setting_is_kept_and_checked():
    from phosphor import config
    cfg = config.load(Path("/nonexistent.toml"))
    assert cfg["ui"]["start_channel"] == "chat"
