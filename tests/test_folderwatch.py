# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""A .gguf dropped into the models folder (or onto the window) registers by itself."""

import os
from pathlib import Path

import gguf
import numpy as np
import pytest

from phosphor.ui.folderwatch import FolderWatch

from make_gguf import write_tiny
from test_pages import HW, app, page, printed, pump, win  # noqa: F401  (fixtures)


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(FolderWatch, "CHECK_MS", 150)


def test_a_file_is_announced_only_once_it_has_finished_arriving(app, tmp_path, fast):
    root = tmp_path / "models"
    root.mkdir()
    added, removed = [], []
    fw = FolderWatch(lambda: [root])
    fw.added.connect(added.extend)
    fw.removed.connect(removed.extend)
    big = root / "Big-Q4_K_M.gguf"
    with open(big, "wb") as fh:  # a copy in progress: it keeps growing for a while
        for _ in range(6):
            fh.write(b"\0" * 4096)
            fh.flush()
            pump(app, lambda: False, 0.12)
            assert not added
    assert pump(app, lambda: added == [str(big)], 20)
    # a new sub-folder (publisher/repo) is watched too
    sub = root / "pub" / "Repo-GGUF"
    sub.mkdir(parents=True)
    assert pump(app, lambda: str(sub) in fw.watched(), 20)
    (sub / "Small-Q8_0.gguf").write_bytes(b"\0" * 100)
    assert pump(app, lambda: str(sub / "Small-Q8_0.gguf") in added, 20)
    # partial files with a leading dot are ignored until they are renamed into place
    (root / ".Next-Q4_K_M.gguf.part").write_bytes(b"\0" * 10)
    pump(app, lambda: False, 0.6)
    assert not any("Next" in a for a in added)
    big.unlink()
    assert pump(app, lambda: removed == [str(big)], 20)


def gguf_image(path):
    w = gguf.GGUFWriter(str(path), "qwen_image")
    w.add_block_count(1)
    w.add_tensor("blk.0.w", np.zeros((8, 8), dtype=np.float16))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()


def test_dropping_models_on_the_window_puts_them_in_the_folder_and_announces_them(
        app, win, tmp_path, fast):
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    chat = downloads / "Fresh-Chat-Q4_K_M.gguf"
    write_tiny(chat)
    image = downloads / "Qwen-Image-Q2_K.gguf"
    gguf_image(image)
    win.add_models_to_folder([str(chat), str(image)])
    placed = win.folder / chat.name
    assert pump(app, lambda: placed.exists() and (win.folder / image.name).exists(), 20)
    assert os.stat(placed).st_ino == os.stat(chat).st_ino  # same drive: a hard link
    assert pump(app, lambda: "## NEW IN YOUR MODELS FOLDER" in printed(win), 20)
    text = printed(win)
    assert "✓ Fresh-Chat-Q4_K_M" in text and "ready: /model" in text
    assert "✗ Qwen-Image-Q2_K" in text and "not a chat model" in text
    assert any(p.path == str(placed) for p in win.known_profiles())
    # dropping one that is already there says so instead of copying it again
    win.add_models_to_folder([str(placed)])
    assert "already in your models folder" in win.log.toPlainText()


def test_a_model_copied_in_by_hand_registers_without_a_rescan(app, win, fast):
    # not asserted: the scan may never run in this test, so this wait is a pause with a
    # way out, and its limit is the time it costs (kept at its original 10 s)
    pump(app, lambda: win.models_scanned(), 10)
    target = win.folder / "ollama" / "handmade" / "handmade.gguf"
    target.parent.mkdir(parents=True)
    write_tiny(target)
    assert pump(app, lambda: any(p.path == str(target) for p in win.known_profiles()), 20)
    assert "## NEW IN YOUR MODELS FOLDER" in printed(win)


def test_with_no_model_at_all_the_first_dropped_model_loads_by_itself(app, tmp_path,
                                                                      monkeypatch, fast):
    import stat
    import sys

    from phosphor import bench, config, llamacpp, models, testlog
    from phosphor.plugins import load_registry
    from phosphor.ui import picker
    from phosphor.ui import window as window_mod
    from test_pages import FAKE
    exe = tmp_path / "bin" / "llama-server"
    exe.parent.mkdir()
    exe.write_text(f"#!{sys.executable}\nimport runpy, sys\nsys.argv[0] = {str(FAKE)!r}\n"
                   f"runpy.run_path({str(FAKE)!r}, run_name='__main__')\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(picker, "strata_installed", lambda: False)
    monkeypatch.setattr(window_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(models, "STATE_PATH", tmp_path / "models.json")
    monkeypatch.setattr(bench, "BENCH_PATH", tmp_path / "bench.csv")
    monkeypatch.setattr(testlog, "PATH", tmp_path / "testlog.csv")
    monkeypatch.setattr(models, "discover_lmstudio", lambda *a, **k: [])
    folder = tmp_path / "empty-models"
    folder.mkdir()
    cfg = config.load(Path("/nonexistent.toml"))
    cfg["strata"]["url"] = cfg["lmstudio"]["url"] = "http://127.0.0.1:9"
    cfg["tts"]["backend"] = "none"
    cfg["ui"]["boot_animation"] = False
    cfg["ui"]["show_hardware"] = False
    cfg["stt"]["preload"] = False
    cfg["models"]["folders"] = [str(folder)]
    cfg["llamacpp"]["command"] = str(exe)
    cfg["llamacpp"]["port"] = 18900 + os.getpid() % 50
    w = window_mod.MainWindow(cfg, load_registry(), hw=HW)
    try:
        w.show()
        assert w.no_model
        src = tmp_path / "First-Model-Q4_K_M.gguf"
        write_tiny(src)
        w.add_models_to_folder([str(src)])
        assert pump(app, lambda: not w.no_model and w.engine.profile is not None
                    and w.engine.profile.is_folder and w.server_online(), 30)
        assert "loads First-Model-Q4_K_M now" in printed(w)
    finally:
        w.closeEvent = lambda e: (w.engine.shutdown(), llamacpp.stop_current(), e.accept())
        w.close()
        llamacpp.stop_current()
