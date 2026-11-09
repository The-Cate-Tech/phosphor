# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""/doctor's reasoning, on made-up machines (no GPU needed)."""

from phosphor import doctor, hardware, placement
from phosphor.llamacpp import LoadReport

LAPTOP = hardware.Hardware(cpu_model="AMD Ryzen 7 7735HS", ram_gb=30.3, gpus=[
    hardware.GPU(0, "NVIDIA GeForce RTX 4060 Laptop GPU", 8188),
    hardware.GPU(1, "AMD Radeon 680M", 512, vendor="amd", integrated=True)])


def levels(vram_gb, ram_gb, per_tok_vram, per_tok_ram):
    return placement.Placement(levels=[
        placement.Level("CUDA0", int(vram_gb * 1e9), int(per_tok_vram * 1e9), 256.0),
        placement.Level("RAM", int(ram_gb * 1e9), int(per_tok_ram * 1e9), 55.0)],
        layers_on_cpu=10)


def titles(fs):
    return [f.title for f in fs]


def test_a_dense_model_spilling_to_ram_gets_a_smaller_quant_and_a_speedup():
    pl = levels(6.5, 4.0, 6.5, 4.0)
    fs = doctor.diagnose({"engine": "llamacpp", "hw": LAPTOP, "placement": pl,
                          "size_gb": 10.5, "quant": "Q8_0", "n_ctx": 32768, "backend": "cuda"})
    spill = next(f for f in fs if f.title == "The model spills out of graphics memory")
    assert spill.level == "fix" and spill.gain and spill.gain > 2
    assert "Q4_K_M" in spill.action or "Q5_K_M" in spill.action
    assert "/context 8k" in spill.action
    assert fs[0] is spill  # the biggest fix first


def test_a_moe_split_by_layers_gets_the_moe_tip_and_planned_ram_is_normal():
    pl = levels(4.0, 14.0, 1.0, 0.6)  # whole layers went to RAM
    fs = doctor.diagnose({"engine": "llamacpp", "hw": LAPTOP, "placement": pl, "is_moe": True,
                          "size_gb": 18.0, "quant": "Q4_K_M"})
    spill = next(f for f in fs if "spills" in f.title)
    assert spill.level == "fix" and "/moe all" in spill.action
    pl.layers_on_cpu, pl.experts_on_cpu_layers = 0, 40  # /moe all: experts in RAM on purpose
    fs = doctor.diagnose({"engine": "llamacpp", "hw": LAPTOP, "placement": pl, "is_moe": True,
                          "size_gb": 18.0, "quant": "Q4_K_M"})
    spill = next(f for f in fs if "spills" in f.title)
    assert spill.level == "check" and "normal" in spill.why and not spill.gain


def test_cpu_build_battery_heat_and_other_programs():
    rep = LoadReport(model_buffers_mb={"CPU_Mapped": 4000.0}, ready=True)
    live = [hardware.GPU(0, "NVIDIA GeForce RTX 4060 Laptop GPU", 8188, used_mb=3500, temp=88.0)]
    fs = doctor.diagnose({"engine": "llamacpp", "hw": LAPTOP, "backend": "cpu", "report": rep,
                          "battery": True, "live_gpus": live})
    t = titles(fs)
    assert "The graphics card isn't being used" in t and "Running on battery" in t
    assert any("88°C" in x for x in t)
    idle = next(f for f in fs if f.title == "The graphics card isn't being used")
    assert "install.sh --llama=auto" in idle.action and idle.gain > 3
    rep2 = LoadReport(model_buffers_mb={"CUDA0": 2000.0}, kv_buffers_mb={"CUDA0": 300.0},
                      ready=True)
    live2 = [hardware.GPU(0, "NVIDIA GeForce RTX 4060 Laptop GPU", 8188, used_mb=6200)]
    fs2 = doctor.diagnose({"engine": "llamacpp", "hw": LAPTOP, "report": rep2,
                           "live_gpus": live2, "lmstudio_loaded": ["x"]})
    assert any("used by something else" in x for x in titles(fs2))
    assert "LM Studio still has a model loaded" in titles(fs2)


def test_pcie_and_the_easy_cases():
    fs = doctor.diagnose({"engine": "llamacpp", "hw": LAPTOP,
                          "bench": {"pcie_now": "Gen3 x4", "pcie_max": "Gen4 x16"}})
    assert any(f.title.startswith("PCIe link reached Gen3 x4 of Gen4 x16") for f in fs)
    stuck = doctor.diagnose({"engine": "llamacpp", "hw": LAPTOP,
                             "bench": {"pcie_now": "Gen1 x8", "pcie_max": "Gen4 x8"}})
    assert "never woke up" in stuck[0].why
    assert doctor.diagnose({"engine": "none"})[0].title == "No model yet"
    lm = doctor.diagnose({"engine": "lmstudio", "hw": LAPTOP})
    assert "/import" in lm[0].action
    ok = doctor.diagnose({"engine": "llamacpp", "hw": LAPTOP,
                          "placement": placement.Placement(levels=[
                              placement.Level("CUDA0", int(4e9), int(4e9), 256.0)])})
    assert ok[0].level == "ok"
    lines = doctor.report_lines(lm, 80, "x")
    assert lines[0] == "## DOCTOR   x" and any(l.startswith("? CHECK") for l in lines)


def test_thinking_and_slow_first_word_and_battery_reader(tmp_path):
    fs = doctor.diagnose({"engine": "llamacpp", "hw": LAPTOP, "thinks": True,
                          "last": {"thought_chars": 900, "answer_chars": 100,
                                   "first_token_s": 7.2, "prompt_tokens": 40}})
    t = titles(fs)
    assert "Most of the time went into thinking" in t and "The first word took 7.2 s" in t
    for name, kind, online in (("AC", "Mains", "0"), ("BAT0", "Battery", None)):
        d = tmp_path / name
        d.mkdir()
        (d / "type").write_text(kind)
        if online is not None:
            (d / "online").write_text(online)
    assert doctor.on_battery(tmp_path) is True
    (tmp_path / "AC" / "online").write_text("1")
    assert doctor.on_battery(tmp_path) is False
    assert doctor.on_battery(tmp_path / "missing") is None


def test_smaller_quant():
    assert doctor.smaller_quant(8.5, "Q8_0", 6.0) == ("Q5_K_M", 8.5 * 5.7 / 8.5)
    assert doctor.smaller_quant(4.0, "Q2_K", 1.0) is None
    assert doctor._quant_of("Qwen3-8B-Q4_K_M") == "Q4_K_M"


def test_the_engines_report_beats_a_guessed_backend():
    rep = LoadReport(model_buffers_mb={"CUDA0": 3000.0}, ready=True)
    fs = doctor.diagnose({"engine": "llamacpp", "hw": LAPTOP, "backend": "cpu", "report": rep})
    assert "The graphics card isn't being used" not in titles(fs)


def test_a_model_on_the_card_with_only_the_word_table_in_ram_gets_a_good_report():
    pl = levels(1.8, 0.2, 1.8, 0.0)  # nothing read from RAM per word
    pl.layers_on_cpu = 0
    fs = doctor.diagnose({"engine": "llamacpp", "hw": LAPTOP, "placement": pl,
                          "size_gb": 2.1, "quant": "Q6_K", "backend": "cuda",
                          "bench": {"tok_s": 93.7, "pcie_now": "Gen4 x8", "pcie_max": "Gen4 x8"}})
    t = titles(fs)
    assert "All the layers run on the card" in t
    assert all(f.level == "ok" for f in fs)
    assert not any("spills" in x for x in t)
