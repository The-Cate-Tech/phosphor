# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.16.5: the drive, measured for models another engine runs (LM Studio, Strata...).
Phosphor didn't start that engine, so it finds the process that has the model file and
counts from outside what Linux can say: what each answer reads from the drive (always),
and which layers aren't in memory (when the file is mapped)."""

import os
import subprocess
import sys

import pytest

from phosphor import models, residency
from phosphor.gguf_info import LayerBytes, ModelInfo
from phosphor.ui import screens

from test_commands import app, pump, win  # noqa: E402,F401  (the real window fixture)

HOLD = """
import mmap, sys, time
f = open(sys.argv[1], "rb")
if sys.argv[2] == "map":
    m = mmap.mmap(f.fileno(), 0, prot=mmap.PROT_READ)
print("ready", flush=True)
time.sleep(60)
"""


@pytest.fixture
def holder(tmp_path):
    procs = []

    def start(path, how):
        p = subprocess.Popen([sys.executable, "-c", HOLD, str(path), how],
                             stdout=subprocess.PIPE, text=True)
        assert p.stdout.readline().strip() == "ready"
        procs.append(p)
        return p
    yield start
    for p in procs:
        p.kill()
        p.wait()


def test_finds_the_process_that_maps_the_model(tmp_path, holder):
    f = tmp_path / "model.gguf"
    f.write_bytes(os.urandom(1 << 20))
    assert residency.find_engine(str(f)) is None  # nobody has it
    p = holder(f, "map")
    use = residency.find_engine(str(f))
    assert use is not None and use.pid == p.pid and use.mapped and use.opened
    assert use.name  # its own name, for CH4
    assert residency.uses(p.pid, str(f)).mapped  # the cheap re-check finds it again


def test_an_engine_that_only_reads_the_file_is_found_too(tmp_path, holder):
    f = tmp_path / "model.gguf"
    f.write_bytes(os.urandom(1 << 20))
    p = holder(f, "open")
    use = residency.find_engine(str(f))
    assert use is not None and use.pid == p.pid and not use.mapped and use.opened


def test_a_symlinked_folder_still_matches(tmp_path, holder):
    real = tmp_path / "real"
    real.mkdir()
    f = real / "model.gguf"
    f.write_bytes(os.urandom(1 << 20))
    (tmp_path / "link").symlink_to(real)
    p = holder(f, "map")
    use = residency.find_engine(str(tmp_path / "link" / "model.gguf"))
    assert use is not None and use.pid == p.pid


def _plain(lines):
    import re
    return re.sub(r"\x1b\[[0-9;]*m", "", "\n".join(lines))


def test_ch4_says_what_it_measured_and_what_it_cant():
    use = residency.EngineUse(4242, "lmstudio-node", True, True)
    text = _plain(screens.outside_drive_lines(
        {"engine": "lmstudio", "use": use, "read_gb": 3.2, "read_s": 2.0,
         "residency": (40_000_000_000, 12_000_000_000, [(30, 4_000_000_000)])}, 100))
    assert "measured from outside LM Studio" in text
    assert "3.20 GB read from the drive" in text and "1.60 GB/s" in text
    assert "lmstudio-node's count, exact" in text
    assert "12.0 GB" in text and "layer 30: 4.0 GB" in text
    assert "At most this much" in text  # it can't see what LM Studio put on the card
    # an engine that reads instead of mapping: the count, and plainly no layers
    text = _plain(screens.outside_drive_lines(
        {"engine": "strata", "use": residency.EngineUse(1, "strata", False, True),
         "read_gb": 0.0}, 100))
    assert "nothing read from the drive" in text and "reads the file directly" in text
    # nobody has the file
    text = _plain(screens.outside_drive_lines({"engine": "strata", "use": None}, 100))
    assert "No program of yours has this model file open" in text
    # everything in memory
    text = _plain(screens.outside_drive_lines(
        {"engine": "lmstudio", "use": use, "residency": (40_000_000_000, 0, [])}, 100))
    assert "all of the file" in text


def test_an_lmstudio_answer_counts_what_its_process_read(app, win, tmp_path, monkeypatch):
    f = tmp_path / "qwen.gguf"
    f.write_bytes(os.urandom(1 << 20))
    prof = models.Profile(name="qwen", source="lmstudio", kind="lmstudio",
                          key="qwen", path=str(f))
    monkeypatch.setattr(win.engine, "profile", prof)
    info = ModelInfo(path=str(f), n_layer=2, n_expert=8, n_expert_used=2)
    info.layers = [LayerBytes(i, experts=1 << 19) for i in range(2)]
    info.layer_ranges = {0: [(str(f), 0, 1 << 19, True)], 1: [(str(f), 1 << 19, 1 << 19, True)]}
    info.size_bytes = 1 << 20
    monkeypatch.setattr(win, "model_info", lambda path: info)
    use = residency.EngineUse(777, "lms-worker", True, True)
    monkeypatch.setattr(residency, "find_engine", lambda path: use)
    monkeypatch.setattr(residency, "uses", lambda pid, path: use)
    counts = iter([5_000_000_000, 7_500_000_000])
    monkeypatch.setattr(residency, "read_bytes", lambda pid: next(counts) if pid == 777 else None)
    win._engine_use = None
    win._external_engine(str(f))
    pump(app, lambda: getattr(win, "_engine_use", None) is not None, timeout=3)
    assert win._engine_pid() == 777
    win._io_start = None
    win._on_state("thinking")
    win._on_turn_done({})
    assert win._last_turn["disk_read_gb"] == pytest.approx(2.5)
    win._render_experts(100, 60)  # starts the residency measurement
    pump(app, lambda: getattr(win, "_residency", None) is not None, timeout=3)
    text = _plain([win._render_experts(100, 60)])
    assert "2.50 GB read from the drive" in text and "lms-worker" in text
    assert "DRIVE" in text
