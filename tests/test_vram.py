# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""CH5 VRAM: reading NVML (through a stand-in), naming processes, the engine's own split,
the page, and PICK FOR ME leaving room for other programs."""

import ctypes
import re
import subprocess

import pytest

from phosphor import hardware, llamacpp, vram
from phosphor.ui import screens

from test_pages import HW, app, win  # noqa: F401  (fixtures)

MiB = 1048576


class FakeNVML:
    """The C library's calls, as ctypes would make them: out-arguments come by byref()."""

    def __init__(self, cards):
        self.cards = cards  # [(name, total_mb, used_mb, compute[(pid, mb)], graphics[...])]
        self.grow_once = True

    def nvmlInit_v2(self):
        return 0

    def nvmlDeviceGetCount_v2(self, ref):
        ref._obj.value = len(self.cards)
        return 0

    def nvmlDeviceGetHandleByIndex_v2(self, index, ref):
        ref._obj.value = index.value + 1  # never 0, which ctypes reads as NULL
        return 0

    def _card(self, h):
        return self.cards[(h.value or 0) - 1]

    def nvmlDeviceGetName(self, h, buf, size):
        buf.value = self._card(h)[0].encode()
        return 0

    def nvmlDeviceGetMemoryInfo(self, h, ref):
        _, total, used, *_ = self._card(h)
        ref._obj.total, ref._obj.used = total * MiB, used * MiB
        ref._obj.free = (total - used) * MiB
        return 0

    def _procs(self, h, count, arr, which):
        procs = self._card(h)[which]
        if arr is None:
            if not procs:
                return 0
            count._obj.value = len(procs)
            return 7  # NVML_ERROR_INSUFFICIENT_SIZE
        if self.grow_once and len(procs) > 1 and which == 3:
            self.grow_once = False  # a process started between the two calls
            count._obj.value = len(procs) + 10
            return 7
        for i, (pid, mb) in enumerate(procs):
            arr[i].pid = pid
            arr[i].usedGpuMemory = vram.NOT_AVAILABLE if mb is None else int(mb * MiB)
        count._obj.value = len(procs)
        return 0

    def nvmlDeviceGetComputeRunningProcesses_v3(self, h, count, arr):
        return self._procs(h, count, arr, 3)

    def nvmlDeviceGetGraphicsRunningProcesses_v3(self, h, count, arr):
        return self._procs(h, count, arr, 4)


@pytest.fixture
def proc(tmp_path):
    names = {100: "llama-server", 200: "resolve", 300: "kwin_wayland", 400: "python3"}
    for pid, comm in names.items():
        (tmp_path / str(pid)).mkdir()
        (tmp_path / str(pid) / "comm").write_text(comm + "\n")
    (tmp_path / "400" / "cmdline").write_bytes(b"python3\0-u\0/opt/comfy/main.py\0--listen\0")
    return tmp_path


def _cards(proc, nvml=None):
    nvml = nvml or vram.NVML(FakeNVML([
        ("NVIDIA GeForce RTX 4070 Ti SUPER", 16376, 14200,
         [(100, 9800), (200, 3100), (400, None), (555, 300)], [(300, 600), (200, 3100)])]))
    return vram.nvml_cards(nvml, engine_pid=100, own_pid=99, proc=proc)


def test_nvml_gives_every_holder_once_and_names_it(proc):
    (c,) = _cards(proc)
    assert c.name.endswith("4070 Ti SUPER") and c.total_mb == 16376 and c.used_mb == 14200
    by_pid = {h.pid: h for h in c.holders}
    assert by_pid[100].role == "engine" and "Phosphor's engine" in by_pid[100].name
    assert by_pid[200].kinds == {"compute", "graphics"} and by_pid[200].mb == 3100  # once
    assert by_pid[400].name == "main.py (python3)" and by_pid[400].mb is None
    assert "not visible here" in by_pid[555].name
    assert [h.pid for h in c.holders][:2] == [100, 200]  # biggest first
    assert c.unattributed_mb == pytest.approx(14200 - 9800 - 3100 - 600 - 300)
    assert c.others_mb() == pytest.approx(3100 + 600 + 300)


def test_nvml_that_will_not_start_is_no_error():
    class Dead(FakeNVML):
        def nvmlInit_v2(self):
            return 9
    with pytest.raises(OSError):
        vram.NVML(Dead([]))
    assert vram.snapshot((), nvml=None) is not None  # no driver here: an empty list, no raise


def test_nvidia_smi_fallback_reads_compute_apps(monkeypatch):
    gpu = hardware.GPU(0, "NVIDIA GeForce RTX 4070 Ti SUPER", 16376, 12000,
                       bus_id="0000:01:00.0")
    out = "00000000:01:00.0, 4242, 9800\n00000000:01:00.0, 77, [N/A]\nbad line\n"
    monkeypatch.setattr(vram.shutil, "which", lambda n: "/usr/bin/nvidia-smi")
    monkeypatch.setattr(hardware, "query_nvidia", lambda timeout=3.0: [gpu])
    run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, out, "")  # noqa: E731
    (c,) = vram.smi_cards([gpu], engine_pid=4242, run=run)
    assert c.source == "nvidia-smi" and [h.pid for h in c.holders] == [4242, 77]
    assert c.holders[0].role == "engine" and c.holders[1].mb is None


def _report():
    rep = llamacpp.LoadReport()
    for line in ("load_tensors: loading model tensors, this can take a while",
                 "load_tensors:        CUDA0 model buffer size =  9216.00 MiB",
                 "load_tensors:   CPU_Mapped model buffer size =   300.00 MiB",
                 "llama_kv_cache:      CUDA0 KV buffer size =  384.00 MiB",
                 "llama_context:      CUDA0 compute buffer size =   200.00 MiB",
                 "llama_context:  CUDA_Host compute buffer size =    20.00 MiB"):
        rep.feed(line)
    return rep


def test_the_engine_split_comes_from_its_load_log(proc):
    (c,) = _cards(proc)
    parts = vram.engine_parts(_report(), c, 1)
    assert parts == {"weights": 9216.0, "kv": 384.0, "compute": 200.0}
    second = vram.Card(1, "second", 8192, 0)
    assert vram.engine_parts(_report(), second, 2) == {}  # CUDA0 is the first card
    assert vram.engine_parts(None, c, 1) == {}


def test_ch5_page_shows_the_bar_the_holders_and_the_split(proc):
    (c,) = _cards(proc)
    amd = vram.Card(1, "AMD Radeon RX 7800 XT", 16368, 2048, [], "sysfs", per_process=False)
    text = screens.render_vram({"cards": [c, amd], "report": _report(), "refresh": 2,
                                "engine_model": "Qwen3.6-35B-A3B-UD-Q4_K_XL"}, 100, 60)
    plain = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)
    for want in ("CH5 VRAM", "RTX 4070 Ti SUPER", "llama-server (Phosphor's engine)",
                 "weights (the model)", "9,216 MB", "KV cache (the context)", "384 MB",
                 "compute buffers", "resolve", "main.py (python3)", "? MB",
                 "driver, desktop, unseen processes", "free", "AMD Radeon",
                 "gives the totals, not who holds them", "never go into the stats image"):
        assert want in plain, want
    bars = [line for line in plain.splitlines() if "░" in line and "█" in line
            and "free" not in line]
    assert bars and all(len(b.strip()) == len(bars[0].strip()) for b in bars)
    empty = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", screens.render_vram({"cards": []}, 80, 30))
    assert "No graphics card's memory could be read" in empty


def test_the_bar_always_fills_its_width():
    for parts in ([(1, "█", ""), (0, "▓", ""), (0, "▒", ""), (16000, "░", "")],
                  [(8000, "█", ""), (8000, "▓", ""), (0.5, "▒", ""), (0, "░", "")]):
        bar = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", screens._seg_bar(parts, 16000.5, 40))
        assert len(bar) == 40 and "█" in bar  # even 1 MB of Phosphor shows


def test_pick_for_me_leaves_out_what_other_programs_hold(proc):
    from phosphor.ui.pickdlg import machine_line
    (c,) = _cards(proc)
    room, note = vram.room_for_models_gb([c])
    others = c.others_mb() + c.unattributed_mb
    assert room == pytest.approx((16376 - (others - vram.DESKTOP_SHARE_MB)) / 1024)
    assert "resolve 3.0 GB" in note
    quiet = vram.Card(0, "x", 16376, 900, [vram.Holder(1, "kwin", 600, {"graphics"})], "nvml")
    assert vram.room_for_models_gb([quiet]) == (16376 / 1024, "")  # the desktop is allowed for

    class HW:
        gpus = [hardware.GPU(0, "NVIDIA GeForce RTX 4070 Ti SUPER", 16376)]
        ram_gb = 128.0
    v, ram, line = machine_line(HW(), [c])
    assert v == pytest.approx(room) and "free for a model" in line and ram == 128
    assert machine_line(HW())[0] == pytest.approx(16376 / 1024)


def test_process_names_come_from_proc_only(proc):
    assert vram.process_name(200, proc) == "resolve"
    assert vram.process_name(400, proc) == "main.py (python3)"
    assert vram.process_name(9, proc).startswith("process 9")


def test_ch5_in_the_window(app, win):
    from test_pages import page, pump
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    card = vram.Card(0, "NVIDIA GeForce RTX 4070 Ti SUPER", 16376, 3000,
                     [vram.Holder(321, "resolve", 2500.0, {"compute"})], "nvml")
    win.run_bg = lambda work, then=None: then([card]) if then else None
    from phosphor.ui import window as window_mod
    # a first start greets on CH2 a moment after opening: let it, then switch
    assert pump(app, lambda: (window_mod.DATA_DIR / "welcomed").exists())
    win.eventFilter(win.term, QKeyEvent(QKeyEvent.KeyPress, Qt.Key_5, Qt.AltModifier))
    assert win.term.channel == "vram"
    assert pump(app, lambda: "resolve" in page(win, "vram"))
    assert "2,500 MB" in page(win, "vram")
    win._send_text("/vram")
    assert win.term.channel == "vram"
    assert ctypes.sizeof(vram._Process) == 24  # nvmlProcessInfo_t: uint, ull, uint, uint
