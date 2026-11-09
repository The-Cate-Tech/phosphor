# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Models that failed to load are remembered per llama.cpp build and per file."""

from phosphor import llamacpp, loadfail, models

from test_llamacpp import fake_server  # noqa: F401  (fixture)


def test_a_failure_holds_only_for_the_same_build_and_the_same_file(tmp_path):
    f = tmp_path / "m.gguf"
    f.write_bytes(b"GGUF" + b"\0" * 100)
    loadfail.record(str(f), "b12017", "killed by signal 11", crashed=True)
    got = loadfail.get(str(f), "b12017")
    assert got and got["crashed"] and loadfail.label(got) == "crashed on b12017"
    assert loadfail.get(str(f), "b12500") is None  # a newer llama.cpp: a fresh try
    f.write_bytes(b"GGUF" + b"\0" * 200)  # a different file under the same name
    assert loadfail.get(str(f), "b12017") is None
    loadfail.record(str(f), "b12017", "unknown model architecture", crashed=False)
    assert loadfail.label(loadfail.get(str(f), "b12017")) == "failed on b12017"
    loadfail.clear(str(f))
    assert loadfail.get(str(f), "b12017") is None


def test_a_crash_is_recorded_and_a_good_load_clears_it(tmp_path, fake_server):
    from phosphor import hardware
    b = tmp_path / "b12017-cuda-13.4"
    b.mkdir()
    crash = b / "llama-server"
    crash.write_text("#!/bin/sh\necho 'I srv load_model: loading model'\nkill -SEGV $$\n")
    crash.chmod(0o755)
    model = tmp_path / "Weird-Q4_0.gguf"
    import make_gguf
    make_gguf.write_tiny(model)
    prof = models.Profile(name="Weird-Q4_0", kind="llamacpp", source="folder",
                          path=str(model), model="weird")
    cfg = {"llamacpp": {"command": str(crash), "port": 18561}}
    hw = hardware.Hardware(physical_cores=2)
    assert models.prepare(prof, lambda *_: None, cfg=cfg, hw=hw, load_timeout=20) is None
    entry = models.load_failure(prof, cfg)
    assert entry and entry["crashed"] and entry["build"] == "b12017"
    assert "signal 11" in entry["why"]
    # the same file with a build that works: it loads, and the mark goes
    good = b / "llama-server"
    good.write_text(open(fake_server).read())  # same folder, so the same build tag
    try:
        assert models.prepare(prof, lambda *_: None, cfg=cfg, hw=hw, load_timeout=30)
    finally:
        llamacpp.stop_current()
    assert models.load_failure(prof, cfg) is None


def test_the_picker_and_model_list_mark_a_model_that_crashed(tmp_path, monkeypatch):
    import os
    import time
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from phosphor import config
    from phosphor.ui.picker import ModelPicker
    app = QApplication.instance() or QApplication([])
    b = tmp_path / "b12017-cuda-13.4"
    b.mkdir()
    exe = b / "llama-server"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    model = tmp_path / "mtp-Qwen3.8-Flash-Next-Q4_0.gguf"
    model.write_bytes(b"GGUF" + b"\0" * 64)
    cfg = config.load(tmp_path / "none.toml")
    cfg["llamacpp"]["command"] = str(exe)
    loadfail.record(str(model), "b12017", "llama-server was killed by signal 11", crashed=True)
    found = [models.Profile(name="mtp-Qwen3.8-Flash-Next-Q4_0", source="folder",
                            kind="llamacpp", path=str(model), size_gb=3.1)]
    dlg = ModelPicker(cfg, models.builtin_profile(cfg), discover=lambda: found,
                      state_path=tmp_path / "models.json")
    end = time.time() + 5
    while not dlg.scanned and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    row = dlg.list.item(0)
    assert "✗ crashed on b12017" in row.text() and "signal 11" in row.toolTip()
    dlg.list.setCurrentRow(0)
    text = dlg.details.toPlainText()
    assert "crashed llama-server on llama.cpp b12017" in text and "double-click to try it" in text
