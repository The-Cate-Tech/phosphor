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
