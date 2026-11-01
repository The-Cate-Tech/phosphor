"""Reads the machine: Ryzen (or any x86-64) CPU, RAM and NVIDIA GPUs.

Used to pick sensible settings per machine (the Strata command, where Whisper
runs, how many threads) and to drive the live gauges under the CRT.
Everything degrades gracefully: no nvidia-smi means "no NVIDIA GPU", not a crash.
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field


@dataclass
class GPU:
    index: int
    name: str
    vram_mb: int
    used_mb: int = 0
    util: float | None = None
    temp: float | None = None
    power: float | None = None
    power_limit: float | None = None
    driver: str = ""

    @property
    def free_mb(self) -> int:
        return max(0, self.vram_mb - self.used_mb)

    @property
    def short(self) -> str:
        n = re.sub(r"^NVIDIA\s+", "", self.name)
        return re.sub(r"^GeForce\s+", "", n)


@dataclass
class Hardware:
    cpu_model: str = "unknown CPU"
    physical_cores: int = 1
    threads: int = 1
    avx2: bool = False
    avx512: bool = False
    ram_gb: float = 0.0
    gpus: list[GPU] = field(default_factory=list)

    @property
    def cpu_short(self) -> str:
        s = re.sub(r"\s+(\d+-Core\s+)?Processor\s*$", "", self.cpu_model)
        s = re.sub(r"\s+(with|w/) Radeon.*$", "", s)
        return s.replace("(R)", "").replace("(TM)", "").strip()

    @property
    def is_ryzen(self) -> bool:
        return "ryzen" in self.cpu_model.lower()

    @property
    def max_vram_gb(self) -> float:
        return max((g.vram_mb for g in self.gpus), default=0) / 1024

    def summary(self) -> list[str]:
        isa = "AVX-512" if self.avx512 else ("AVX2" if self.avx2 else "no AVX2")
        lines = [f"{self.cpu_short} ({self.physical_cores}c/{self.threads}t, {isa})",
                 f"{self.ram_gb:.0f} GB RAM"]
        if not self.gpus:
            lines.append("no NVIDIA GPU found (Strata can still use AMD/Intel cards)")
        for g in self.gpus:
            lines.append(f"GPU {g.index}: {g.short} {g.vram_mb / 1024:.0f} GB"
                         + (f", driver {g.driver}" if g.driver else ""))
        return lines


# ------------------------------------------------------------------ parsing

def parse_cpuinfo(text: str) -> dict:
    model = "unknown CPU"
    cores: set[tuple[str, str]] = set()
    threads = 0
    flags: set[str] = set()
    phys = core = None
    for line in text.splitlines():
        if ":" not in line:
            if phys is not None and core is not None:
                cores.add((phys, core))
            phys = core = None
            continue
        key, _, val = (part.strip() for part in line.partition(":"))
        if key == "processor":
            threads += 1
        elif key == "model name" and model == "unknown CPU":
            model = val
        elif key == "physical id":
            phys = val
        elif key == "core id":
            core = val
        elif key == "flags" and not flags:
            flags = set(val.split())
    if phys is not None and core is not None:
        cores.add((phys, core))
    return {"cpu_model": model, "physical_cores": len(cores) or threads or 1,
            "threads": threads or 1, "avx2": "avx2" in flags,
            "avx512": "avx512f" in flags}


def _num(s: str) -> float | None:
    try:
        return float(s.strip())
    except ValueError:
        return None  # "[N/A]" on many laptops for power


GPU_QUERY = ("index,name,memory.total,memory.used,utilization.gpu,temperature.gpu,"
             "power.draw,power.limit,driver_version")


def parse_nvidia_smi(csv_text: str) -> list[GPU]:
    gpus = []
    for line in csv_text.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4 or not parts[0].isdigit():
            continue
        parts += [""] * (9 - len(parts))
        gpus.append(GPU(
            index=int(parts[0]), name=parts[1],
            vram_mb=int(_num(parts[2]) or 0), used_mb=int(_num(parts[3]) or 0),
            util=_num(parts[4]), temp=_num(parts[5]), power=_num(parts[6]),
            power_limit=_num(parts[7]), driver=parts[8]))
    return gpus


def query_gpus(timeout: float = 3.0) -> list[GPU]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        out = subprocess.run([exe, f"--query-gpu={GPU_QUERY}",
                              "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_nvidia_smi(out.stdout) if out.returncode == 0 else []


def ram_gb() -> float:
    try:
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) / 1024 / 1024
    except OSError:
        pass
    return 0.0


def detect() -> Hardware:
    try:
        with open("/proc/cpuinfo") as fh:
            info = parse_cpuinfo(fh.read())
    except OSError:
        info = {}
    return Hardware(**info, ram_gb=ram_gb(), gpus=query_gpus())


# ------------------------------------------------------------------ choices

def strata_command(hw: Hardware, port: int = 8081) -> str:
    """The `strata launch` line for this machine.

    Small cards (< 12 GB) get the settings proven on the 8 GB laptop: no draft
    layer, 8K context. Bigger cards let Strata pick context and keep its draft
    layer, which it measures as faster. The RAM cap leaves 4 GB for the desktop
    and Phosphor so a model that does not fit gets stopped instead of freezing
    the machine.
    """
    cmd = (f"strata launch --family qwen36 --model ud-q4_k_xl --vision off "
           f"--port {port}")
    if 0 < hw.max_vram_gb < 12:
        cmd += " --mtp off --context 8k"
    if shutil.which("systemd-run") and hw.ram_gb:
        cap = max(8, round(hw.ram_gb) - 4)
        cmd = f"systemd-run --user --scope -p MemoryMax={cap}G -p MemorySwapMax=0 {cmd}"
    return cmd


def whisper_placement(hw: Hardware, setting: str, cuda_ok: bool,
                      need_mb: int = 3000) -> tuple[str, int]:
    """Where Whisper should run: ('cpu', 0) or ('cuda', gpu_index).

    'auto' only uses a GPU on multi-GPU machines, on a card Strata is not busy
    with, and only if it has room. On a single card Whisper would steal VRAM
    Strata uses for its experts, which costs more than it saves.
    """
    if setting == "cpu":
        return "cpu", 0
    if setting.startswith("cuda"):
        idx = int(setting.split(":")[1]) if ":" in setting else 0
        return "cuda", idx
    if not cuda_ok or len(hw.gpus) < 2:
        return "cpu", 0
    busiest = max(hw.gpus, key=lambda g: g.used_mb)
    spare = [g for g in hw.gpus if g.index != busiest.index and g.free_mb >= need_mb]
    if not spare:
        return "cpu", 0
    return "cuda", max(spare, key=lambda g: g.free_mb).index


def cpu_threads(hw: Hardware, setting) -> int:
    if isinstance(setting, int) and setting > 0:
        return setting
    # Whisper runs between Strata's turns, so it can use every physical core
    return max(2, hw.physical_cores)


# ------------------------------------------------------------------ live gauges

class CpuSampler:
    """CPU utilisation from /proc/stat deltas, temperature from hwmon."""

    def __init__(self) -> None:
        self._last: tuple[int, int] | None = None
        self.temp_path = self._find_temp()

    @staticmethod
    def _find_temp() -> str | None:
        # Ryzen: k10temp (Tctl) or zenpower; Intel: coretemp package
        for hw in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
            try:
                name = open(os.path.join(hw, "name")).read().strip()
            except OSError:
                continue
            if name in ("k10temp", "zenpower", "coretemp"):
                for label_file in sorted(glob.glob(os.path.join(hw, "temp*_label"))):
                    try:
                        label = open(label_file).read().strip()
                    except OSError:
                        continue
                    if label in ("Tctl", "Tdie", "Package id 0"):
                        return label_file.replace("_label", "_input")
                path = os.path.join(hw, "temp1_input")
                if os.path.exists(path):
                    return path
        return None

    def sample(self) -> tuple[float | None, float | None]:
        util = None
        try:
            with open("/proc/stat") as fh:
                vals = [int(v) for v in fh.readline().split()[1:]]
            idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
            total = sum(vals)
            if self._last:
                dt = total - self._last[1]
                di = idle - self._last[0]
                util = 100.0 * (1 - di / dt) if dt > 0 else None
            self._last = (idle, total)
        except (OSError, ValueError, IndexError):
            pass
        temp = None
        if self.temp_path:
            try:
                temp = int(open(self.temp_path).read().strip()) / 1000
            except (OSError, ValueError):
                pass
        return util, temp


def ram_used_gb() -> float | None:
    try:
        info = {}
        with open("/proc/meminfo") as fh:
            for line in fh:
                k, v = line.split(":", 1)
                info[k] = int(v.split()[0])
        return (info["MemTotal"] - info["MemAvailable"]) / 1024 / 1024
    except (OSError, KeyError, ValueError):
        return None
