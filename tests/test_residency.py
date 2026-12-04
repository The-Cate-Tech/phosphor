# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.16.3: which parts of a model are on the drive, measured instead of guessed."""

import os

from phosphor import placement, residency
from phosphor.gguf_info import LayerBytes, ModelInfo


def test_mincore_sees_what_is_in_memory_without_reading_it(tmp_path):
    f = tmp_path / "model.gguf"
    f.write_bytes(os.urandom(8 << 20))
    f.read_bytes()  # into the page cache
    held = residency.resident_in(str(f), [(0, 1 << 20), (4 << 20, 2 << 20)])
    assert held == [1 << 20, 2 << 20]
    fd = os.open(f, os.O_RDONLY)
    os.fsync(fd)  # written out first: Linux won't drop pages that haven't reached the disk
    os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)  # then drops it from memory
    os.close(fd)
    before = residency.read_bytes(os.getpid())
    assert residency.resident_in(str(f), [(0, 1 << 20)]) == [0]
    assert residency.read_bytes(os.getpid()) == before  # asking read nothing
    assert residency.resident_in(str(tmp_path / "gone.gguf"), [(0, 10)]) is None


def test_measure_groups_by_layer_and_keeps_experts_apart(tmp_path):
    f = tmp_path / "m.gguf"
    f.write_bytes(os.urandom(4 << 20))
    f.read_bytes()
    ranges = {0: [(str(f), 0, 1 << 20, False), (str(f), 1 << 20, 1 << 20, True)],
              1: [(str(f), 2 << 20, 2 << 20, True)]}
    r = residency.measure(ranges)
    assert r.layers[0].total == 2 << 20 and r.layers[0].expert_total == 1 << 20
    assert r.layers[1].on_drive == 0 and r.layers[1].expert_on_drive == 0
    assert set(residency.measure(ranges, only={1}).layers) == {1}


def _moe(n=4):
    info = ModelInfo(path="x.gguf", n_layer=n, n_expert=128, n_expert_used=8)
    info.layers = [LayerBytes(i, experts=8_000_000_000, other=500_000_000) for i in range(n)]
    return info


def test_measured_residency_replaces_the_guess_and_marks_the_layers():
    info = _moe()
    res = residency.Residency()
    for i in range(4):
        lr = residency.LayerResidency(i, total=8_500_000_000, expert_total=8_000_000_000)
        lr.in_memory = lr.total if i < 2 else 500_000_000  # layers 2, 3: experts on drive
        lr.expert_in_memory = lr.expert_total if i < 2 else 0
        res.layers[i] = lr
    pl = placement.estimate(info, [], ram_gb=128, cpu_moe=-1, storage_kind="SATA SSD",
                            residency=res)
    assert pl.disk_measured
    disk = next(lv for lv in pl.levels if lv.name == "disk")
    assert disk.bytes_total == 16_000_000_000  # two layers' experts
    assert disk.bytes_per_token == int(16_000_000_000 * 8 / 128)  # only the experts that fire
    assert pl.layer_map[:2] == ["C", "C"] and pl.layer_map[2:] == ["D", "D"]
    assert "D" in pl.legend
    assert set(pl.disk_by_layer) == {2, 3}


def test_everything_in_memory_means_nothing_on_the_drive():
    info = _moe()
    res = residency.Residency(layers={i: residency.LayerResidency(
        i, 8_500_000_000, 8_500_000_000, 8_000_000_000, 8_000_000_000) for i in range(4)})
    pl = placement.estimate(info, [], ram_gb=128, cpu_moe=-1, residency=res)
    assert pl.disk_measured and not pl.disk_by_layer
    assert next(lv for lv in pl.levels if lv.name == "disk").bytes_total == 0
    assert "D" not in pl.layer_map


def test_no_mmap_means_the_page_cache_says_nothing():
    class Rep:
        model_buffers_mb = {"CPU": 9000.0, "CUDA0": 4000.0}
        kv_buffers_mb, compute_buffers_mb = {}, {}
        layer_devices, layers_total, layers_offloaded, cpu_mb = {}, 0, 0, 9000.0

        def devices(self):
            return ["CUDA0"]
    assert not placement.mapped(Rep())
    Rep.model_buffers_mb = {"CPU_Mapped": 9000.0, "CUDA0": 4000.0}
    assert placement.mapped(Rep())
