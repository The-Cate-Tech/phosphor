# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
from unittest import mock

from phosphor import hardware
from phosphor.hardware import GPU, Hardware, parse_cpuinfo, parse_nvidia_smi


def cpuinfo(model, cores, smt=2, flags="fpu sse4_2 avx avx2 fma"):
    blocks = []
    n = 0
    for core in range(cores):
        for _ in range(smt):
            blocks.append(f"processor\t: {n}\nvendor_id\t: AuthenticAMD\n"
                          f"model name\t: {model}\nphysical id\t: 0\n"
                          f"core id\t\t: {core}\ncpu cores\t: {cores}\nflags\t\t: {flags}\n")
            n += 1
    return "\n".join(blocks) + "\n"


def test_ryzen_9_9900x():
    info = parse_cpuinfo(cpuinfo("AMD Ryzen 9 9900X 12-Core Processor", 12,
                                 flags="avx avx2 avx512f avx512bw"))
    hw = Hardware(**info, ram_gb=62.5)
    assert (hw.physical_cores, hw.threads, hw.avx2, hw.avx512) == (12, 24, True, True)
    assert hw.cpu_short == "AMD Ryzen 9 9900X"
    assert hw.is_ryzen


def test_ryzen_9_5900x():
    info = parse_cpuinfo(cpuinfo("AMD Ryzen 9 5900X 12-Core Processor", 12))
    hw = Hardware(**info)
    assert (hw.physical_cores, hw.threads, hw.avx2, hw.avx512) == (12, 24, True, False)
    assert hw.cpu_short == "AMD Ryzen 9 5900X"


def test_ryzen_laptop_7735hs():
    info = parse_cpuinfo(cpuinfo("AMD Ryzen 7 7735HS with Radeon Graphics", 8))
    hw = Hardware(**info)
    assert (hw.physical_cores, hw.threads) == (8, 16)
    assert hw.cpu_short == "AMD Ryzen 7 7735HS"


SMI = """0, NVIDIA GeForce RTX 4070 Ti SUPER, 16376, 15100, 87, 64, 210.55, 285.00, 615.71.10
1, NVIDIA GeForce RTX 4060, 8188, 310, 0, 41, 9.80, 115.00, 615.71.10
"""
SMI_LAPTOP = "0, NVIDIA GeForce RTX 4060 Laptop GPU, 8188, 7900, 45, 61, [N/A], [N/A], 615.71.10\n"


def test_parse_nvidia_smi_two_cards():
    gpus = parse_nvidia_smi(SMI)
    assert [g.short for g in gpus] == ["RTX 4070 Ti SUPER", "RTX 4060"]
    assert gpus[0].vram_mb == 16376 and gpus[0].free_mb == 1276
    assert gpus[1].temp == 41 and gpus[1].power == 9.8


def test_parse_nvidia_smi_laptop_na_power():
    (g,) = parse_nvidia_smi(SMI_LAPTOP)
    assert g.power is None and g.util == 45 and g.driver == "615.71.10"


def _with_systemd(fn):
    with mock.patch("phosphor.hardware.shutil.which", return_value="/usr/bin/systemd-run"):
        return fn()


def test_strata_command_laptop_matches_proven_settings():
    hw = Hardware(ram_gb=30.6, gpus=parse_nvidia_smi(SMI_LAPTOP))
    cmd = _with_systemd(lambda: hardware.strata_command(hw))
    assert "MemoryMax=27G" in cmd
    assert "--mtp off --context 8k" in cmd
    assert "--family qwen36 --model ud-q4_k_xl --vision off --port 8081" in cmd


def test_strata_command_big_card_lets_strata_choose():
    hw = Hardware(ram_gb=125.7, gpus=parse_nvidia_smi(SMI))
    cmd = _with_systemd(lambda: hardware.strata_command(hw))
    assert "MemoryMax=122G" in cmd
    assert "--mtp off" not in cmd and "--context" not in cmd


def test_strata_command_rtx_4060_desktop():
    hw = Hardware(ram_gb=31.2, gpus=[GPU(0, "NVIDIA GeForce RTX 4060", 8188)])
    cmd = _with_systemd(lambda: hardware.strata_command(hw))
    assert "--mtp off --context 8k" in cmd and "MemoryMax=27G" in cmd


def test_strata_command_without_systemd_run():
    hw = Hardware(ram_gb=64, gpus=[])
    with mock.patch("phosphor.hardware.shutil.which", return_value=None):
        cmd = hardware.strata_command(hw)
    assert cmd.startswith("strata launch")


def test_whisper_placement():
    two = Hardware(gpus=parse_nvidia_smi(SMI))
    laptop = Hardware(gpus=parse_nvidia_smi(SMI_LAPTOP))
    # two cards: Strata fills the 4070 Ti SUPER, Whisper goes to the idle 4060
    assert hardware.whisper_placement(two, "auto", cuda_ok=True) == ("cuda", 1)
    # no CUDA libraries: stay on CPU
    assert hardware.whisper_placement(two, "auto", cuda_ok=False) == ("cpu", 0)
    # one card: never steal Strata's VRAM
    assert hardware.whisper_placement(laptop, "auto", cuda_ok=True) == ("cpu", 0)
    # explicit settings win
    assert hardware.whisper_placement(laptop, "cuda:0", cuda_ok=True) == ("cuda", 0)
    assert hardware.whisper_placement(two, "cpu", cuda_ok=True) == ("cpu", 0)


def test_cpu_threads():
    hw = Hardware(physical_cores=12, threads=24)
    assert hardware.cpu_threads(hw, "auto") == 12
    assert hardware.cpu_threads(hw, 0) == 12
    assert hardware.cpu_threads(hw, 6) == 6


def test_live_detection_runs_here():
    hw = hardware.detect()
    assert hw.threads >= 1 and hw.ram_gb > 0
    util, temp = hardware.CpuSampler().sample()
    assert util is None  # first sample has no delta yet


# ------------------------------------------------------------------ 0.6: generations, sysfs GPUs

def test_cpu_generations_for_the_lab_machines():
    gen = hardware.cpu_generation
    assert gen("amd", 25, 0x21).startswith("Zen 3 (Ryzen 5000")       # 5900X
    assert gen("amd", 25, 0x44).startswith("Zen 3+")                    # 7735HS
    assert gen("amd", 25, 0x75).startswith("Zen 4")                     # 8700G
    assert gen("amd", 26, 0x44).startswith("Zen 5 (Ryzen 9000")        # 9900X
    assert gen("intel", 6, 0x97) == "12th gen Alder Lake"
    assert gen("intel", 6, 0xb7).startswith("13th/14th gen")
    assert gen("amd", 25, 0x99) == "Zen 3 / Zen 4"   # unknown id: the family at least
    assert gen("intel", 6, 0xee) == "family 6 model 0xee"
    assert gen("other", 0, 0) == ""


def test_cpuinfo_carries_family_and_model():
    text = ("processor\t: 0\nvendor_id\t: AuthenticAMD\ncpu family\t: 25\nmodel\t\t: 33\n"
            "model name\t: AMD Ryzen 9 5900X 12-Core Processor\nphysical id\t: 0\n"
            "core id\t\t: 0\nflags\t\t: avx2\n\n")
    hw = Hardware(**parse_cpuinfo(text))
    assert (hw.cpu_vendor, hw.cpu_family, hw.cpu_model_id) == ("amd", 25, 33)
    assert hw.cpu_generation.startswith("Zen 3 (Ryzen 5000")


def test_nvidia_smi_pcie_fields_and_bus_id():
    g = parse_nvidia_smi("0, NVIDIA GeForce RTX 4070 Ti SUPER, 16376, 1200, 3, 45, 20.5, "
                         "285.0, 580.65.06, 00000000:2B:00.0, 1, 4, 16, 16")[0]
    assert g.bus_id == "0000:2b:00.0"
    assert (g.pcie_gen, g.pcie_width, g.pcie_gen_max, g.pcie_width_max) == (1, 16, 4, 16)
    assert g.pcie == "Gen1 x16 (max Gen4 x16)"
    assert round(g.pcie_gbs(use_max=True), 1) == 31.5
    # an older driver that only answered the first nine fields still parses
    g2 = parse_nvidia_smi("1, NVIDIA GeForce RTX 4060, 8188, 0, 0, 30, [N/A], [N/A], 550.1")[0]
    assert g2.pcie == "" and g2.vendor == "nvidia"


def _card(root, n, vendor, device, driver, files):
    dev = root / f"card{n}" / "device"
    dev.mkdir(parents=True)
    (dev / "vendor").write_text(vendor + "\n")
    (dev / "device").write_text(device + "\n")
    (dev / "uevent").write_text(f"DRIVER={driver}\nPCI_SLOT_NAME=0000:0{n}:00.0\n")
    for name, value in files.items():
        p = dev / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(value) + "\n")
    (root / f"card{n}-DP-1").mkdir()  # a connector, not a card
    return dev


def test_sysfs_finds_amd_cards_and_apus(tmp_path):
    root = tmp_path / "drm"
    ids = tmp_path / "pci.ids"
    ids.write_text("1002  Advanced Micro Devices, Inc. [AMD/ATI]\n"
                   "\t747e  Navi 32 [Radeon RX 7700 XT / 7800 XT]\n"
                   "\t\t1002 0e3b  Radeon RX 7800 XT\n"
                   "\t15bf  Phoenix1\n10de  NVIDIA Corporation\n\t2782  AD104 [GeForce RTX 4070 Ti SUPER]\n")
    gb = 1024 ** 3
    _card(root, 0, "0x10de", "0x2782", "nvidia", {})  # left to nvidia-smi
    _card(root, 1, "0x1002", "0x747e", "amdgpu", {
        "mem_info_vram_total": 16 * gb, "mem_info_vram_used": 2 * gb,
        "mem_info_vis_vram_total": 16 * gb, "mem_info_gtt_total": 32 * gb,
        "gpu_busy_percent": 7, "current_link_speed": "16.0 GT/s PCIe",
        "current_link_width": 16, "max_link_speed": "16.0 GT/s PCIe", "max_link_width": 16,
        "hwmon/hwmon3/temp1_input": 51000, "hwmon/hwmon3/power1_average": 33_000_000,
        "hwmon/hwmon3/power1_cap": 263_000_000})
    _card(root, 2, "0x1002", "0x15bf", "amdgpu", {  # the 8700G's Radeon 780M
        "mem_info_vram_total": 512 * 1024 ** 2, "mem_info_vram_used": 100 * 1024 ** 2,
        "mem_info_vis_vram_total": 512 * 1024 ** 2, "mem_info_gtt_total": 31 * gb,
        "product_name": "AMD Radeon 780M Graphics", "current_link_speed": "16.0 GT/s PCIe",
        "current_link_width": 16, "max_link_speed": "16.0 GT/s PCIe", "max_link_width": 16})
    _card(root, 3, "0x8086", "0x46a6", "i915", {"current_link_speed": "Unknown",
                                               "current_link_width": 0})
    gpus = hardware.sysfs_gpus(root, pci_ids=ids, first_index=1)
    assert [g.vendor for g in gpus] == ["amd", "amd", "intel"]
    rx = gpus[0]
    assert rx.name == "Radeon RX 7700 XT / 7800 XT" and rx.short.startswith("RX 7700")
    assert (rx.vram_mb, rx.used_mb, rx.util, rx.temp, rx.power, rx.power_limit) == (
        16384, 2048, 7.0, 51.0, 33.0, 263.0)
    assert rx.pcie == "Gen4 x16" and rx.bus_id == "0000:01:00.0" and not rx.integrated
    assert rx.index == 1
    apu = gpus[1]
    assert apu.integrated and apu.gtt_mb == 31 * 1024 and apu.short == "780M Graphics"
    igpu = gpus[2]
    assert igpu.integrated and igpu.vram_mb == 0 and igpu.name.startswith("Intel GPU")
    assert igpu.pcie == ""


def test_sysfs_skips_non_graphics_intel_devices(tmp_path):
    root = tmp_path / "drm"
    _card(root, 0, "0x8086", "0x1234", "something_else", {})
    assert hardware.sysfs_gpus(root) == []


def test_os_release_variants():
    p = hardware.parse_os_release
    assert p('NAME="Rocky Linux"\nVERSION="10.2 (Red Quartz)"\nID="rocky"\n'
             'PRETTY_NAME="Rocky Linux 10.2 (Red Quartz)"\n') == (
        "Rocky Linux 10.2 (Red Quartz)", "rocky")
    assert p('NAME="Bazzite"\nID=bazzite\nID_LIKE="fedora"\nPRETTY_NAME="Bazzite 42"\n')[1] == "bazzite"
    assert p('NAME="Fedora Linux"\nID=fedora\nVARIANT_ID=bazzite\nPRETTY_NAME="Fedora Linux 42"\n'
             )[1] == "bazzite"
    assert p('NAME="Fedora Linux"\nID=fedora\nVARIANT_ID=workstation\n'
             'PRETTY_NAME="Fedora Linux 43 (Workstation Edition)"\n')[1] == "fedora"
    assert p('NAME="CachyOS Linux"\nID=cachyos\nID_LIKE=arch\nPRETTY_NAME="CachyOS"\n')[1] == "cachyos"
    assert p('NAME="Linux Mint"\nID=linuxmint\nPRETTY_NAME="Linux Mint 22.1"\n') == (
        "Linux Mint 22.1", "linuxmint")
    assert p("") == ("", "")


def test_bench_monitor_averages_and_peaks():
    samples = iter([
        [GPU(0, "NVIDIA GeForce RTX 4060", 8188, used_mb=3000, util=40.0, power=60.0,
             temp=50.0, bus_id="0000:01:00.0", pcie_gen=1, pcie_width=8, pcie_gen_max=4,
             pcie_width_max=8)],
        [GPU(0, "NVIDIA GeForce RTX 4060", 8188, used_mb=5000, util=90.0, power=110.0,
             temp=70.0, bus_id="0000:01:00.0", pcie_gen=4, pcie_width=8, pcie_gen_max=4,
             pcie_width_max=8)],
        [GPU(0, "NVIDIA GeForce RTX 4060", 8188, used_mb=5000, util=80.0, power=None,
             temp=72.0, bus_id="0000:01:00.0", pcie_gen=4, pcie_width=8, pcie_gen_max=4,
             pcie_width_max=8)],
    ])

    class FakeCpu:
        def sample(self):
            return (55.0, 60.0)
    mon = hardware.BenchMonitor(Hardware(), interval=0.01,
                                query=lambda: next(samples, []), cpu=FakeCpu())
    mon.start()
    import time
    time.sleep(0.15)
    out = mon.stop()
    g = out["gpus"][0]
    assert g["name"] == "RTX 4060" and out["samples"] >= 3
    assert g["util"]["max"] == 90.0 and round(g["util"]["avg"]) == 70
    assert g["power"]["avg"] == 85.0 and g["power"]["max"] == 110.0  # None samples skipped
    assert g["vram_used_mb"]["max"] == 5000.0
    assert g["pcie_gen"]["max"] == 4.0 and g["pcie_gen"]["avg"] == 3.0
    assert g["pcie_gen_max"] == 4 and g["pcie_width_max"] == 8
    assert out["cpu_util"]["avg"] == 55.0


def test_whisper_placement_ignores_amd_cards():
    hw = Hardware(gpus=[GPU(0, "NVIDIA GeForce RTX 4060", 8188, used_mb=7000),
                        GPU(1, "Radeon RX 7800 XT", 16384, vendor="amd")])
    assert hardware.whisper_placement(hw, "auto", True) == ("cpu", 0)
