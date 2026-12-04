# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Bench every model in one go: planning (skip what can't run), the window's run (load,
bench, next, put the old model back, export), and phosphor --bench-all without a window."""

import csv
import json

from phosphor import bench, benchall, llamacpp, loadfail, models

from make_gguf import write_tiny
from mock_strata import serve
from test_compat import fake_build, gguf_with
from test_pages import HW, app, pump, printed, win  # noqa: F401


def folder_with_models(tmp_path):
    folder = tmp_path / "bench-models"
    folder.mkdir()
    write_tiny(folder / "Tiny-A-Q4_K_M.gguf")
    write_tiny(folder / "Tiny-B-Q8_0.gguf")
    gguf_with(folder / "Qwen-Image-Q2_K.gguf", "qwen_image", tokenizer=False)
    crashy = folder / "Crashy-Q4_0.gguf"
    write_tiny(crashy)
    return folder, crashy


def test_plan_skips_what_cannot_run(tmp_path):
    exe = fake_build(tmp_path)
    folder, crashy = folder_with_models(tmp_path)
    loadfail.record(str(crashy), "b12017", "killed by signal 11", crashed=True)
    todo, skipped = benchall.plan(models.scan_folders([folder]), exe)
    assert sorted(p.name for p in todo) == ["Tiny-A-Q4_K_M", "Tiny-B-Q8_0"]
    why = {p.name: w for p, w in skipped}
    assert why == {"Qwen-Image-Q2_K": "picture model: opens in CH6", "Crashy-Q4_0": "crashed on b12017"}


def test_headless_bench_all_exports_csv_and_json(tmp_path, monkeypatch):
    exe = fake_build(tmp_path)
    folder, _ = folder_with_models(tmp_path)
    srv, _, url = serve("tags", delay=0.001)
    monkeypatch.setattr(llamacpp, "server_binary", lambda cfg: exe)
    monkeypatch.setattr(llamacpp, "stop_current", lambda: True)
    monkeypatch.setattr(bench, "BENCH_PATH", tmp_path / "bench.csv")

    def fake_prepare(p, say, cfg=None, hw=None, cancel=None, **kw):
        if "Image" in p.name or "Crashy" in p.name:
            say("should have been skipped")
            return None
        p.url = url
        return p.model or p.name
    monkeypatch.setattr(models, "prepare_folder", fake_prepare)
    cfg = {"models": {"folders": [str(folder)]}, "llamacpp": {}}
    monkeypatch.setattr(models, "model_folders", lambda cfg: [folder])
    lines = []
    out = tmp_path / "out"
    try:
        assert benchall.run_headless(cfg, HW, "quick", out=lines.append, folder=out) == 0
    finally:
        srv.shutdown()
    text = "\n".join(lines)
    assert "3 models, 1 skipped" in text and "skip  Qwen-Image-Q2_K: picture model: opens in CH6" in text
    assert "failed to load: should have been skipped" in text
    (csv_path,) = out.glob("phosphor-bench-all-*.csv")
    rows = list(csv.DictReader(open(csv_path)))
    assert {r["model"]: r["status"] for r in rows} == {
        "Tiny-A-Q4_K_M": "ok", "Tiny-B-Q8_0": "ok", "Qwen-Image-Q2_K": "skipped",
        "Crashy-Q4_0": "load failed"}
    assert all(float(r["tok_s"]) > 0 for r in rows if r["status"] == "ok")
    data = json.loads(csv_path.with_suffix(".json").read_text())
    assert data["by"] == "Cate-Tech" and len(data["results"]) == 4 and data["mode"] == "quick"
    assert len(bench.rows(tmp_path / "bench.csv")) == 2  # every result is on the board too


def test_bench_all_in_the_window_loads_benches_and_puts_back(app, win, tmp_path, monkeypatch):
    from phosphor.ui import card
    exe = fake_build(tmp_path)
    folder, crashy = folder_with_models(tmp_path)
    loadfail.record(str(crashy), "b12017", "killed by signal 11", crashed=True)
    found = models.scan_folders([folder])
    monkeypatch.setattr(llamacpp, "server_binary", lambda cfg: exe)
    monkeypatch.setattr(win, "known_profiles", lambda: found)
    monkeypatch.setattr(win, "models_scanned", lambda: True)
    original = win.engine.profile
    loads, benches = [], []

    def fake_switch(p, free_memory=True):
        loads.append(p.name)
        win.bridge.model_ready.emit(p, None if "B-Q8" in p.name else p.name)
    monkeypatch.setattr(win, "switch_model", fake_switch)
    monkeypatch.setattr(win, "_apply_profile", lambda p, mid: setattr(win.engine, "profile", p))

    def fake_bench(mode="quick"):
        benches.append((win.engine.profile.name, mode))
        win.bridge.bench_done.emit({"model": win.engine.profile.name, "mode": mode,
                                    "runs": [{"gen_tok_s": 88.0, "first_token_s": 0.2,
                                              "gen_tokens": 300}], "tok_s": 88.0,
                                    "first_token_s": 0.2, "tokens": 300, "error": None})
    monkeypatch.setattr(win.engine, "run_bench", fake_bench)
    win._send_text("/bench all")
    assert pump(app, lambda: win.bench_all is None and "## BENCH ALL   " in printed(win)
                and "benched" in printed(win), 10)
    assert loads[:2] == ["Tiny-A-Q4_K_M", "Tiny-B-Q8_0"]
    assert benches == [("Tiny-A-Q4_K_M", "quick")]  # B failed to load: no bench
    text = printed(win)
    assert "1 of 4 benched" in text and "load failed" in text and "skipped" in text
    files = list(card.downloads_dir().glob("phosphor-bench-all-*"))
    assert sorted(f.suffix for f in files) == [".csv", ".json"]
    if original is not None:
        assert loads[-1] == original.name


def test_hush_stops_bench_all_after_the_current_model(app, win, tmp_path, monkeypatch):
    exe = fake_build(tmp_path)
    folder, crashy = folder_with_models(tmp_path)
    loadfail.record(str(crashy), "b12017", "killed by signal 11", crashed=True)
    found = models.scan_folders([folder])
    monkeypatch.setattr(llamacpp, "server_binary", lambda cfg: exe)
    monkeypatch.setattr(win, "known_profiles", lambda: found)
    monkeypatch.setattr(win, "models_scanned", lambda: True)
    loads = []

    def fake_switch(p, free_memory=True):
        loads.append(p.name)
        win.cancel_all()  # HUSH while the first one loads
        win.bridge.model_ready.emit(p, p.name)
    monkeypatch.setattr(win, "switch_model", fake_switch)
    monkeypatch.setattr(win, "_apply_profile", lambda p, mid: None)
    monkeypatch.setattr(win.engine, "run_bench", lambda mode="quick": None)
    win._send_text("/bench all")
    assert pump(app, lambda: win.bench_all is None, 5)
    assert loads[:1] == ["Tiny-A-Q4_K_M"] and "Tiny-B-Q8_0" not in loads
    assert "stopped early" in printed(win)
