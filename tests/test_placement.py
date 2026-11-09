# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
import pytest

pytest.importorskip("gguf")

from phosphor import gguf_info, hardware, llamacpp, placement  # noqa: E402
from make_gguf import write_tiny  # noqa: E402

GPUS = [hardware.GPU(0, "NVIDIA GeForce RTX 4070 Ti SUPER", 16376),
        hardware.GPU(1, "NVIDIA GeForce RTX 4060", 8188)]


def moe(tmp_path, n_layer=8):
    p = tmp_path / "moe.gguf"
    write_tiny(p, n_expert=8, n_expert_used=2, n_layer=n_layer)
    return gguf_info.read_info(p)


def test_all_on_one_gpu(tmp_path):
    info = moe(tmp_path)
    pl = placement.estimate(info, GPUS, 128.0, device_names=["CUDA0"])
    assert pl.layer_map == ["0"] * 8 and pl.layers_on_cpu == 0 and pl.experts_on_cpu_layers == 0
    by = {lv.name: lv for lv in pl.levels}
    assert set(by) == {"CUDA0", "RAM", "disk"}
    assert by["CUDA0"].bytes_total == info.tensor_bytes - info.embed_bytes
    assert by["RAM"].bytes_total == info.embed_bytes and by["RAM"].bytes_per_token == 0
    assert by["disk"].bytes_total == 0
    # two of eight experts fire per token
    assert by["CUDA0"].bytes_per_token == info.dense_bytes - info.embed_bytes + info.expert_bytes // 4
    assert by["CUDA0"].bandwidth_gbs == 672.0
    assert pl.ceiling_tok_s and pl.ceiling_tok_s > 1000  # a tiny model: the ceiling is silly high
    assert pl.source.startswith("the launch settings")


def test_experts_on_cpu_for_some_layers(tmp_path):
    info = moe(tmp_path)
    pl = placement.estimate(info, GPUS, 128.0, device_names=["CUDA0"], cpu_moe=3)
    by = {lv.name: lv for lv in pl.levels}
    exp = info.layers[0].experts
    assert by["RAM"].bytes_total == info.embed_bytes + 3 * exp
    assert by["RAM"].bytes_per_token == 3 * (exp // 4)
    assert by["RAM"].bandwidth_gbs == placement.RAM_GBS
    assert pl.experts_on_cpu_layers == 3 and pl.layer_map == ["E"] * 3 + ["0"] * 5
    assert pl.legend["E"].startswith("on the card")
    allcpu = placement.estimate(info, GPUS, 128.0, device_names=["CUDA0"], cpu_moe=-1)
    assert {lv.name: lv for lv in allcpu.levels}["RAM"].bytes_total == info.embed_bytes + 8 * exp
    assert allcpu.experts_on_cpu_layers == 8


def test_report_decides_whole_layers_and_two_cards(tmp_path):
    info = moe(tmp_path)
    rep = llamacpp.LoadReport()
    for line in ["load_tensors: offloaded 6/9 layers to GPU",  # 6 of 8 repeating; output stays
                 "load_tensors:  CUDA0 model buffer size = 3000.00 MiB",
                 "load_tensors:  CUDA1 model buffer size = 1000.00 MiB",
                 "load_tensors:  CPU_Mapped model buffer size = 900.00 MiB",
                 "llama_kv_cache:  CUDA0 KV buffer size = 64.00 MiB",
                 "sched_reserve:  CUDA0 compute buffer size = 32.00 MiB"]:
        rep.feed(line)
    pl = placement.estimate(info, GPUS, 128.0, report=rep)
    assert pl.layers_on_cpu == 2
    assert pl.layer_map == ["C", "C", "0", "0", "0", "0", "1", "1"]  # 3:1 by buffer size (4.5 rounds to 4)
    by = {lv.name: lv for lv in pl.levels}
    assert by["CUDA0"].reported_mb == 3000.0 and by["CUDA0"].extra_mb == 96.0
    assert by["CUDA1"].bandwidth_gbs == 272.0
    assert by["RAM"].reported_mb == 900.0
    assert by["RAM"].bytes_total == info.embed_bytes + 2 * info.layers[0].total
    assert pl.legend == {"C": "CPU / system RAM", "0": "CUDA0", "1": "CUDA1"}
    assert pl.source == "the engine's layer count and the launch settings"
    assert any("engine reports" in n for n in pl.notes)  # 900 MiB vs a tiny file


def test_layer_devices_from_a_debug_log(tmp_path):
    info = moe(tmp_path, n_layer=4)
    rep = llamacpp.LoadReport()
    for i, dev in enumerate(["CPU", "CUDA0", "CUDA0", "CUDA1"]):
        rep.feed(f"D load_tensors: layer   {i} assigned to device {dev}, is_swa = 0")
    rep.feed("load_tensors:  CUDA0 model buffer size = 10.00 MiB")
    rep.feed("load_tensors:  CUDA1 model buffer size = 5.00 MiB")
    rep.feed("load_tensors: offloaded 4/5 layers to GPU")
    pl = placement.estimate(info, GPUS, 64.0, report=rep)
    assert pl.layer_map == ["C", "0", "0", "1"] and pl.source.endswith("(layer by layer)")


def test_cpu_only_and_disk_spill(tmp_path):
    info = moe(tmp_path)
    pl = placement.estimate(info, [], 64.0)
    assert pl.layer_map == ["C"] * 8 and [lv.name for lv in pl.levels] == ["RAM", "disk"]
    by = {lv.name: lv for lv in pl.levels}
    assert by["RAM"].bytes_total == info.tensor_bytes and by["disk"].bytes_total == 0
    # a machine with almost no RAM: most of it pages from disk
    tiny_ram = placement.estimate(info, [], 0.0001, storage_kind="HDD")
    by = {lv.name: lv for lv in tiny_ram.levels}
    assert by["disk"].bytes_total > 0 and by["disk"].bandwidth_gbs == 0.15
    assert any("read from the drive" in n for n in tiny_ram.notes)
    assert tiny_ram.ms_per_token > pl.ms_per_token


def test_gpu_for_device():
    g = placement.gpu_for_device
    amd = hardware.GPU(2, "Radeon RX 7800 XT", 16384, vendor="amd")
    gpus = GPUS + [amd]
    assert g("CUDA1", gpus) is GPUS[1] and g("ROCm0", gpus) is amd
    assert g("Vulkan2", gpus) is amd and g("CUDA2", gpus) is None and g("CPU", gpus) is None


def test_map_rows():
    rows = placement.map_rows(["0"] * 23 + ["C"] * 25, width=40)
    assert rows[0].startswith("  0   0000000000 0000000000")
    assert all(len(r) <= 40 for r in rows)
    assert sum(len(r.split()) - 1 for r in rows) == 5
    assert placement.map_rows([], 40) == []
