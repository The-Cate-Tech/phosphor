# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Reads the machine: the CPU and its generation, RAM, and every GPU it can find.

NVIDIA cards come from nvidia-smi (memory, load, temperature, power, PCIe link).
AMD and Intel cards come from the kernel's own files under /sys/class/drm (amdgpu
reports memory, load, temperature, power and the PCIe link there; Intel iGPUs only
their name and link). Everything degrades gracefully: no nvidia-smi means "no NVIDIA
GPU", a missing sysfs file means "unknown", never a crash.

Used to pick settings per machine (the Strata command, llama-server's device, where
Whisper runs, how many threads), for the gauges under the CRT, and for the STATS and
EXPERTS screens.
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .oscompat import WINDOWS

VENDORS = {"0x10de": "nvidia", "0x1002": "amd", "0x1022": "amd", "0x8086": "intel"}
# PCIe link speed per lane -> generation
_PCIE_GEN = {2.5: 1, 5.0: 2, 8.0: 3, 16.0: 4, 32.0: 5, 64.0: 6}
# bytes per second per lane, after encoding (gen 1-2 use 8b/10b, 3+ use 128b/130b)
_PCIE_LANE_GBS = {1: 0.25, 2: 0.5, 3: 0.985, 4: 1.969, 5: 3.938, 6: 7.563}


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
    vendor: str = "nvidia"  # nvidia | amd | intel
    bus_id: str = ""  # 0000:01:00.0
    pcie_gen: int = 0  # the link right now (cards drop to gen 1 when idle)
    pcie_width: int = 0
    pcie_gen_max: int = 0  # what the card and the slot can do
    pcie_width_max: int = 0
    integrated: bool = False  # an iGPU/APU: its "VRAM" is a slice of system RAM
    gtt_mb: int = 0  # AMD: system RAM the GPU can also use (GTT)
    device_id: str = ""  # PCI device id, e.g. 0x2782

    @property
    def free_mb(self) -> int:
        return max(0, self.vram_mb - self.used_mb)

    @property
    def mem_text(self) -> str:
        """'8 GB', '16 GB', '0.5 GB': a decimal under 10 GB so a 512 MB slice is not '0 GB'."""
        gb = self.vram_mb / 1024
        return f"{gb:.0f} GB" if gb >= 10 or abs(gb - round(gb)) < 0.05 else f"{gb:.1f} GB"

    @property
    def short(self) -> str:
        n = re.sub(r"^NVIDIA\s+", "", self.name)
        n = re.sub(r"^(AMD|Advanced Micro Devices, Inc\.\s*\[AMD/ATI\])\s+", "", n)
        n = re.sub(r"^Intel(\(R\))?\s+(Corporation\s+)?", "", n)
        n = re.sub(r"^(GeForce|Radeon)\s+", "", n)
        return n.strip()

    @property
    def pcie(self) -> str:
        """'Gen4 x16 (max Gen4 x16)' or '' when unknown."""
        if not self.pcie_gen_max and not self.pcie_gen:
            return ""
        now = f"Gen{self.pcie_gen} x{self.pcie_width}" if self.pcie_gen else "?"
        if self.pcie_gen_max and (self.pcie_gen_max, self.pcie_width_max) != (
                self.pcie_gen, self.pcie_width):
            return f"{now} (max Gen{self.pcie_gen_max} x{self.pcie_width_max})"
        return now

    def pcie_gbs(self, use_max: bool = False) -> float | None:
        gen = self.pcie_gen_max if use_max else self.pcie_gen
        width = self.pcie_width_max if use_max else self.pcie_width
        if not gen or not width or gen not in _PCIE_LANE_GBS:
            return None
        return _PCIE_LANE_GBS[gen] * width


@dataclass
class Hardware:
    cpu_model: str = "unknown CPU"
    physical_cores: int = 1
    threads: int = 1
    avx2: bool = False
    avx512: bool = False
    ram_gb: float = 0.0
    gpus: list[GPU] = field(default_factory=list)
    cpu_family: int = 0
    cpu_model_id: int = 0
    cpu_vendor: str = ""  # amd | intel | other
    distro: str = ""  # "Rocky Linux 10.2 (Red Quartz)"
    distro_id: str = ""  # rocky | fedora | bazzite | cachyos | linuxmint | ...

    @property
    def cpu_short(self) -> str:
        s = re.sub(r"\s+(\d+-Core\s+)?Processor\s*$", "", self.cpu_model)
        s = re.sub(r"\s+(with|w/) Radeon.*$", "", s)
        s = re.sub(r"\s+CPU\s+@.*$", "", s)
        return s.replace("(R)", "").replace("(TM)", "").strip()

    @property
    def is_ryzen(self) -> bool:
        return "ryzen" in self.cpu_model.lower()

    @property
    def cpu_generation(self) -> str:
        return cpu_generation(self.cpu_vendor, self.cpu_family, self.cpu_model_id)

    @property
    def max_vram_gb(self) -> float:
        return max((g.vram_mb for g in self.discrete_gpus or self.gpus), default=0) / 1024

    @property
    def discrete_gpus(self) -> list[GPU]:
        return [g for g in self.gpus if not g.integrated]

    @property
    def nvidia_gpus(self) -> list[GPU]:
        return [g for g in self.gpus if g.vendor == "nvidia"]

    def summary(self) -> list[str]:
        isa = "AVX-512" if self.avx512 else ("AVX2" if self.avx2 else "no AVX2")
        gen = f", {self.cpu_generation}" if self.cpu_generation else ""
        lines = [f"{self.cpu_short} ({self.physical_cores}c/{self.threads}t, {isa}{gen})",
                 f"{self.ram_gb:.0f} GB RAM"]
        if self.distro:
            lines.append(self.distro)
        if not self.gpus:
            lines.append("no GPU found (the CPU will do the work)")
        for g in self.gpus:
            kind = " (integrated, shares system RAM)" if g.integrated else ""
            lines.append(f"GPU {g.index}: {g.short} {g.mem_text}{kind}"
                         + (f", PCIe {g.pcie}" if g.pcie else "")
                         + (f", driver {g.driver}" if g.driver else ""))
        return lines


# ------------------------------------------------------------------ CPU

def parse_cpuinfo(text: str) -> dict:
    model = "unknown CPU"
    cores: set[tuple[str, str]] = set()
    threads = 0
    flags: set[str] = set()
    phys = core = None
    family = model_id = 0
    vendor = ""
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
        elif key == "vendor_id" and not vendor:
            vendor = {"AuthenticAMD": "amd", "GenuineIntel": "intel"}.get(val, "other")
        elif key == "cpu family" and not family and val.isdigit():
            family = int(val)
        elif key == "model" and not model_id and val.isdigit():
            model_id = int(val)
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
            "avx512": "avx512f" in flags, "cpu_family": family, "cpu_model_id": model_id,
            "cpu_vendor": vendor}


# (vendor, family): {model id: generation}. Desktop and laptop parts since 2019, plus
# the 2018 ones still common. Unknown ids get "family F model M" so nothing is hidden.
_AMD_GENS = {
    23: {0x31: "Zen 2 (Threadripper 3000 / EPYC Rome)", 0x60: "Zen 2 (Ryzen 4000 APU)",
         0x68: "Zen 2 (Ryzen 5000 Lucienne APU)", 0x71: "Zen 2 (Ryzen 3000)",
         0x90: "Zen 2 (Van Gogh, Steam Deck)", 0x98: "Zen 2 (Mendocino)",
         0xa0: "Zen 2 (Ryzen 7020)"},
    25: {0x01: "Zen 3 (EPYC Milan)", 0x08: "Zen 3 (Threadripper 5000)",
         0x21: "Zen 3 (Ryzen 5000)", 0x50: "Zen 3 (Ryzen 5000 APU)",
         0x40: "Zen 3+ (Ryzen 6000/7035)", 0x44: "Zen 3+ (Ryzen 6000/7035)",
         0x61: "Zen 4 (Ryzen 7000)", 0x70: "Zen 4 (Ryzen 7040/8000G Phoenix)",
         0x74: "Zen 4 (Ryzen 7040/8000G Phoenix)", 0x75: "Zen 4 (Ryzen 8000G Phoenix)",
         0x78: "Zen 4 (Ryzen 8040/7040U Phoenix 2)", 0x18: "Zen 4 (Threadripper 7000)",
         0x11: "Zen 4 (EPYC Genoa)", 0xa0: "Zen 4c (EPYC Bergamo)"},
    26: {0x02: "Zen 5 (EPYC Turin)", 0x08: "Zen 5 (Threadripper 9000)",
         0x24: "Zen 5 (Ryzen AI 300 Strix Point)", 0x44: "Zen 5 (Ryzen 9000)",
         0x60: "Zen 5 (Ryzen AI 300 Krackan)", 0x70: "Zen 5 (Ryzen AI Max Strix Halo)"},
}
_INTEL_GENS = {
    0x9e: "9th gen Coffee Lake (2018)", 0xa5: "10th gen Comet Lake", 0xa6: "10th gen Comet Lake",
    0x7d: "10th gen Ice Lake", 0x7e: "10th gen Ice Lake", 0x8c: "11th gen Tiger Lake",
    0x8d: "11th gen Tiger Lake", 0xa7: "11th gen Rocket Lake", 0x97: "12th gen Alder Lake",
    0x9a: "12th gen Alder Lake", 0xb7: "13th/14th gen Raptor Lake", 0xba: "13th gen Raptor Lake",
    0xbf: "13th gen Raptor Lake", 0xbe: "Alder Lake-N", 0xaa: "Core Ultra 100 Meteor Lake",
    0xac: "Core Ultra 100 Meteor Lake", 0xbd: "Core Ultra 200V Lunar Lake",
    0xc6: "Core Ultra 200S Arrow Lake", 0xc5: "Core Ultra 200 Arrow Lake",
    0xcc: "Core Ultra 300 Panther Lake", 0x8f: "4th gen Xeon Sapphire Rapids",
    0xcf: "5th gen Xeon Emerald Rapids", 0x55: "Xeon Scalable (Skylake/Cascade Lake)",
}


def cpu_generation(vendor: str, family: int, model: int) -> str:
    if not family:
        return ""
    if vendor == "amd":
        hit = _AMD_GENS.get(family, {}).get(model)
        if hit is None and family == 25 and 0x40 <= model <= 0x4f:
            hit = "Zen 3+ (Ryzen 6000/7035)"
        if hit is None and family == 25 and 0x70 <= model <= 0x7f:
            hit = "Zen 4 (Phoenix)"
        if hit is None and family == 26 and 0x40 <= model <= 0x4f:
            hit = "Zen 5 (Ryzen 9000)"
        if hit is None:
            hit = {23: "Zen / Zen 2", 25: "Zen 3 / Zen 4", 26: "Zen 5"}.get(family)
        return hit or f"family {family} model {model}"
    if vendor == "intel" and family == 6:
        return _INTEL_GENS.get(model) or f"family 6 model 0x{model:x}"
    return f"family {family} model {model}"


# ------------------------------------------------------------------ NVIDIA

def _num(s: str) -> float | None:
    try:
        return float(s.strip())
    except ValueError:
        return None  # "[N/A]" on many laptops for power


GPU_QUERY = ("index,name,memory.total,memory.used,utilization.gpu,temperature.gpu,"
             "power.draw,power.limit,driver_version,pci.bus_id,pcie.link.gen.current,"
             "pcie.link.gen.max,pcie.link.width.current,pcie.link.width.max")
_N_FIELDS = GPU_QUERY.count(",") + 1


def _norm_bus(bus: str) -> str:
    """nvidia-smi writes 00000000:01:00.0, sysfs 0000:01:00.0."""
    bus = bus.strip().lower()
    m = re.match(r"^([0-9a-f]+):([0-9a-f]{2}):([0-9a-f]{2}\.[0-9a-f])$", bus)
    return f"{int(m.group(1), 16):04x}:{m.group(2)}:{m.group(3)}" if m else bus


def parse_nvidia_smi(csv_text: str) -> list[GPU]:
    gpus = []
    for line in csv_text.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4 or not parts[0].isdigit():
            continue
        parts += [""] * (_N_FIELDS - len(parts))
        gpus.append(GPU(
            index=int(parts[0]), name=parts[1],
            vram_mb=int(_num(parts[2]) or 0), used_mb=int(_num(parts[3]) or 0),
            util=_num(parts[4]), temp=_num(parts[5]), power=_num(parts[6]),
            power_limit=_num(parts[7]), driver=parts[8], vendor="nvidia",
            bus_id=_norm_bus(parts[9]) if parts[9] else "",
            pcie_gen=int(_num(parts[10]) or 0), pcie_gen_max=int(_num(parts[11]) or 0),
            pcie_width=int(_num(parts[12]) or 0), pcie_width_max=int(_num(parts[13]) or 0)))
    return gpus


def query_nvidia(timeout: float = 3.0) -> list[GPU]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        out = subprocess.run([exe, f"--query-gpu={GPU_QUERY}",
                              "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return []
    if out.returncode != 0:  # an older driver may not know a field: ask for less
        try:
            out = subprocess.run([exe, "--query-gpu=" + ",".join(GPU_QUERY.split(",")[:9]),
                                  "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.SubprocessError):
            return []
    return parse_nvidia_smi(out.stdout) if out.returncode == 0 else []


# ------------------------------------------------------------------ sysfs (AMD, Intel)

def _read(path: Path | str, default: str = "") -> str:
    try:
        return Path(path).read_text().strip()
    except (OSError, UnicodeDecodeError):
        return default


def _read_int(path: Path | str) -> int | None:
    txt = _read(path)
    try:
        return int(txt.split()[0]) if txt else None
    except ValueError:
        return None


def _link(speed_text: str) -> int:
    m = re.match(r"([\d.]+)\s*GT/s", speed_text)
    return _PCIE_GEN.get(float(m.group(1)), 0) if m else 0


def _pci_ids_name(vendor: str, device: str, pci_ids: Path | None = None) -> str:
    """The card's name from the PCI id database the distro ships (hwdata)."""
    paths = [pci_ids] if pci_ids else [Path("/usr/share/hwdata/pci.ids"),
                                       Path("/usr/share/misc/pci.ids"),
                                       Path("/usr/share/pci.ids")]
    vendor, device = vendor.lower().replace("0x", ""), device.lower().replace("0x", "")
    for p in paths:
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                in_vendor = False
                for line in fh:
                    if line.startswith("#") or not line.strip():
                        continue
                    if not line.startswith("\t"):
                        in_vendor = line[:4].lower() == vendor
                        continue
                    if in_vendor and not line.startswith("\t\t") and line[1:5].lower() == device:
                        name = line[5:].strip()
                        # "Navi 31 [Radeon RX 7900 XT/7900 XTX]" -> what people call it
                        m = re.search(r"\[([^\]]+)\]", name)
                        return m.group(1) if m else name
        except OSError:
            continue
    return ""


def _hwmon_values(dev: Path) -> dict:
    out: dict = {}
    for hw in sorted(glob.glob(str(dev / "hwmon" / "hwmon*"))):
        temp = _read_int(Path(hw) / "temp1_input")
        if temp is not None:
            out["temp"] = temp / 1000
        for name in ("power1_average", "power1_input"):
            p = _read_int(Path(hw) / name)
            if p is not None:
                out["power"] = p / 1e6  # microwatts
                break
        cap = _read_int(Path(hw) / "power1_cap")
        if cap is not None:
            out["power_limit"] = cap / 1e6
    return out


def sysfs_gpus(root: str | Path = "/sys/class/drm", skip_vendors: tuple = ("nvidia",),
               pci_ids: Path | None = None, first_index: int = 0) -> list[GPU]:
    """Cards the kernel knows about: AMD (amdgpu) with memory, load, PCIe link and
    temperature; Intel (i915/xe) with name and link only. NVIDIA cards are left to
    nvidia-smi unless skip_vendors says otherwise."""
    gpus: list[GPU] = []
    root = Path(root)
    cards = sorted((p for p in root.glob("card[0-9]*") if "-" not in p.name),
                   key=lambda p: int(re.sub(r"\D", "", p.name) or 0))
    for card in cards:
        dev = card / "device"
        vendor = VENDORS.get(_read(dev / "vendor").lower())
        if vendor is None or vendor in skip_vendors:
            continue
        uevent = _read(dev / "uevent")
        driver = re.search(r"^DRIVER=(.*)$", uevent, re.M)
        bus = re.search(r"^PCI_SLOT_NAME=(.*)$", uevent, re.M)
        device_id = _read(dev / "device").lower()
        if vendor == "intel" and driver and driver.group(1) not in ("i915", "xe"):
            continue  # not a graphics device
        vram = _read_int(dev / "mem_info_vram_total")
        used = _read_int(dev / "mem_info_vram_used")
        gtt = _read_int(dev / "mem_info_gtt_total")
        lmem = _read_int(dev / "lmem_total_bytes")  # Intel discrete
        name = _read(dev / "product_name") or _pci_ids_name(_read(dev / "vendor"), device_id,
                                                           pci_ids)
        if not name:
            name = {"amd": "AMD GPU", "intel": "Intel GPU"}[vendor] + f" {device_id}"
        # an APU/iGPU: its VRAM is a slice of system RAM. amdgpu tells us; for Intel
        # i915/xe, no lmem means integrated.
        integrated = False
        if vendor == "amd":
            integrated = (_read(dev / "mem_info_vis_vram_total") == _read(dev / "mem_info_vram_total")
                          and (vram or 0) <= 4 * 1024 ** 3 and (gtt or 0) > (vram or 0)) \
                or bool(re.search(r"(graphics|radeon 6\d0m|radeon 7\d0m|radeon 8\d0m|vega \d+$|"
                                  r"raphael|phoenix|rembrandt|renoir|cezanne|strix|krackan)",
                                  name, re.I))
        elif vendor == "intel":
            integrated = lmem is None
            vram = lmem
        util = _read_int(dev / "gpu_busy_percent")
        hw = _hwmon_values(dev)
        g = GPU(index=first_index + len(gpus), name=name,
                vram_mb=int((vram or 0) / 1024 / 1024), used_mb=int((used or 0) / 1024 / 1024),
                util=float(util) if util is not None else None,
                temp=hw.get("temp"), power=hw.get("power"), power_limit=hw.get("power_limit"),
                driver=driver.group(1) if driver else "", vendor=vendor,
                bus_id=bus.group(1).lower() if bus else "", integrated=integrated,
                gtt_mb=int((gtt or 0) / 1024 / 1024), device_id=device_id,
                pcie_gen=_link(_read(dev / "current_link_speed")),
                pcie_width=_read_int(dev / "current_link_width") or 0,
                pcie_gen_max=_link(_read(dev / "max_link_speed")),
                pcie_width_max=_read_int(dev / "max_link_width") or 0)
        gpus.append(g)
    return gpus


def sysfs_pcie(bus_id: str, root: str | Path = "/sys/bus/pci/devices") -> dict:
    """The PCIe link of any card by bus id (nvidia-smi already knows its own)."""
    dev = Path(root) / bus_id
    return {"pcie_gen": _link(_read(dev / "current_link_speed")),
            "pcie_width": _read_int(dev / "current_link_width") or 0,
            "pcie_gen_max": _link(_read(dev / "max_link_speed")),
            "pcie_width_max": _read_int(dev / "max_link_width") or 0}


def query_gpus(timeout: float = 3.0) -> list[GPU]:
    """Every GPU, NVIDIA first (nvidia-smi), then what sysfs knows (AMD, Intel)."""
    gpus = query_nvidia(timeout)
    for g in gpus:  # fill the link in from sysfs when nvidia-smi did not know it
        if g.bus_id and not g.pcie_gen_max:
            for k, v in sysfs_pcie(g.bus_id).items():
                if v:
                    setattr(g, k, v)
    try:
        gpus += sysfs_gpus(first_index=len(gpus))
    except OSError:
        pass
    return gpus


def ram_gb() -> float:
    if WINDOWS:
        import psutil
        return psutil.virtual_memory().total / 1024 ** 3
    try:
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) / 1024 / 1024
    except OSError:
        pass
    return 0.0


def parse_os_release(text: str) -> tuple[str, str]:
    """('Rocky Linux 10.2 (Red Quartz)', 'rocky') from /etc/os-release."""
    kv: dict[str, str] = {}
    for line in text.splitlines():
        if "=" in line and not line.startswith("#"):
            k, _, v = line.partition("=")
            kv[k.strip()] = v.strip().strip('"').strip("'")
    pretty = kv.get("PRETTY_NAME") or " ".join(x for x in (kv.get("NAME"), kv.get("VERSION"))
                                               if x)
    ident = (kv.get("ID") or "").lower()
    variant = (kv.get("VARIANT_ID") or "").lower()
    if ident == "fedora" and variant and variant not in ("workstation", "kde", "server"):
        ident = variant  # Bazzite and the other Fedora Atomic spins
    if "bazzite" in (kv.get("NAME") or "").lower() or "bazzite" in variant:
        ident = "bazzite"
    return pretty, ident


# ------------------------------------------------------------------ system packages

# What a tool or library is called by each package manager. Phosphor installs nothing
# itself: these name the package in a hint, so the line can be pasted as it is.
SYSTEM_PACKAGES: dict[str, dict[str, str]] = {
    "pdftotext": {"dnf": "poppler-utils", "apt": "poppler-utils", "pacman": "poppler",
                  "zypper": "poppler-tools"},
    "espeak-ng": {"dnf": "espeak-ng", "apt": "espeak-ng", "pacman": "espeak-ng",
                  "zypper": "espeak-ng"},
    "libgomp.so.1": {"dnf": "libgomp", "apt": "libgomp1", "pacman": "gcc-libs",
                     "zypper": "libgomp1"},
    "libvulkan.so.1": {"dnf": "vulkan-loader", "apt": "libvulkan1",
                       "pacman": "vulkan-icd-loader", "zypper": "libvulkan1"},
    # a mic and speaker tool: pw-cat where PipeWire is 1.2 or newer (it needs --raw);
    # PulseAudio's parecord and paplay (which talk to PipeWire too) on Debian and Ubuntu
    "audio": {"dnf": "pipewire-utils", "apt": "pulseaudio-utils", "pacman": "pipewire-audio",
              "zypper": "pulseaudio-utils"},
    "libxcb-cursor.so.0": {"dnf": "xcb-util-cursor", "apt": "libxcb-cursor0",
                           "pacman": "xcb-util-cursor", "zypper": "libxcb-cursor0"},
    "podman": {"dnf": "podman", "apt": "podman", "pacman": "podman", "zypper": "podman"},
}

_INSTALL = {"dnf": "sudo dnf install", "apt": "sudo apt install",
            "pacman": "sudo pacman -S", "zypper": "sudo zypper install"}


def package_manager() -> str:
    """dnf | apt | pacman | zypper | rpm-ostree | "" (by what this system has)."""
    if os.path.exists("/run/ostree-booted"):
        return "rpm-ostree"  # Bazzite, Silverblue: image-based, packages need a reboot
    for pm, exe in (("dnf", "dnf"), ("apt", "apt-get"), ("pacman", "pacman"),
                    ("zypper", "zypper")):
        if shutil.which(exe):
            return pm
    return ""


def qt_missing_libraries() -> list[str]:
    """System libraries Qt's X11 plugin can't find (ldd's 'not found'); empty when
    it's fine or can't be checked."""
    try:
        import PySide6
        plug = Path(PySide6.__file__).parent / "Qt" / "plugins" / "platforms" / "libqxcb.so"
        if not plug.is_file():
            return []
        r = subprocess.run(["ldd", str(plug)], capture_output=True, text=True, timeout=15)
    except (ImportError, OSError, subprocess.SubprocessError):
        return []
    return sorted({ln.split("=>")[0].strip() for ln in r.stdout.splitlines()
                   if "not found" in ln})


def install_hint(*needs: str, pm: str | None = None) -> str:
    """The command that installs what's needed here: 'sudo apt install poppler-utils'.
    needs are keys of SYSTEM_PACKAGES (or plain package names)."""
    pm = package_manager() if pm is None else pm
    base = pm if pm in _INSTALL else "dnf"  # rpm-ostree, or unknown: the Fedora names
    names: list[str] = []
    libs: list[str] = []  # libraries with no known package: named, not guessed
    for n in needs:
        name = SYSTEM_PACKAGES.get(n, {}).get(base)
        if name is None and ".so" in n:
            libs.append(n)
            continue
        name = name or n
        if name not in names:
            names.append(name)
    if not names:
        return f"install the packages that provide {', '.join(libs)}"
    joined = " ".join(names)
    if pm == "rpm-ostree":
        return f"rpm-ostree install {joined} (then reboot), or use a Distrobox"
    if pm in _INSTALL:
        return f"{_INSTALL[pm]} {joined}"
    return f"install {joined} with your package manager"


def detect_distro(path: str = "/etc/os-release") -> tuple[str, str]:
    return parse_os_release(_read(path))


def windows_cpu() -> dict:
    """What /proc/cpuinfo says on Linux, from Windows' registry and kernel32."""
    import ctypes
    import psutil
    import winreg
    info: dict = {"threads": os.cpu_count() or 1,
                  "physical_cores": psutil.cpu_count(logical=False) or 1}
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                             r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
        info["cpu_model"] = " ".join(str(winreg.QueryValueEx(key, "ProcessorNameString")[0])
                                     .split())
        vendor = str(winreg.QueryValueEx(key, "VendorIdentifier")[0])
        info["cpu_vendor"] = {"AuthenticAMD": "amd", "GenuineIntel": "intel"}.get(vendor, "other")
        ident = str(winreg.QueryValueEx(key, "Identifier")[0])  # "… Family 25 Model 33 …"
        fam = re.search(r"Family (\d+)", ident)
        mod = re.search(r"Model (\d+)", ident)
        info["cpu_family"] = int(fam.group(1)) if fam else 0
        info["cpu_model_id"] = int(mod.group(1)) if mod else 0
    except OSError:
        pass
    present = ctypes.windll.kernel32.IsProcessorFeaturePresent
    info["avx2"] = bool(present(40))  # PF_AVX2_INSTRUCTIONS_AVAILABLE
    info["avx512"] = bool(present(41))  # PF_AVX512F_INSTRUCTIONS_AVAILABLE
    return info


def detect() -> Hardware:
    if WINDOWS:
        import platform
        try:
            info = windows_cpu()
        except Exception:
            info = {}
        release = platform.release()
        build = platform.version().rsplit(".", 1)[-1]
        if release == "10" and build.isdigit() and int(build) >= 22000:
            release = "11"  # Windows 11 still says 10; its builds start at 22000
        return Hardware(**info, ram_gb=ram_gb(), gpus=query_gpus(),
                        distro=f"Windows {release} (build {build})", distro_id="windows")
    try:
        with open("/proc/cpuinfo") as fh:
            info = parse_cpuinfo(fh.read())
    except OSError:
        info = {}
    distro, distro_id = detect_distro()
    return Hardware(**info, ram_gb=ram_gb(), gpus=query_gpus(), distro=distro,
                    distro_id=distro_id)


# ------------------------------------------------------------------ choices

def strata_mtp_setting() -> str:
    """What /mtp chose for Strata: auto | on | off (kept in models.json)."""
    from . import models
    v = str(models.load_state().get("strata_mtp") or "auto")
    return v if v in ("auto", "on", "off") else "auto"


def set_strata_mtp(value: str) -> None:
    from . import models
    state = models.load_state()
    state["strata_mtp"] = value
    models.save_state(state)


def strata_command(hw: Hardware, port: int = 8081, mtp: str | None = None) -> str:
    """The `strata launch` line for this machine.

    Small cards (< 12 GB) get the settings proven on the 8 GB laptop: no draft
    layer, 8K context. Bigger cards let Strata pick context and keep its draft
    layer, which it measures as faster. The RAM cap leaves 4 GB for the desktop
    and Phosphor so a model that does not fit gets stopped instead of freezing
    the machine.
    """
    cmd = (f"strata launch --family qwen36 --model ud-q4_k_xl --vision off "
           f"--port {port}")
    mtp = mtp or strata_mtp_setting()
    small = 0 < hw.max_vram_gb < 12
    if mtp == "on":
        cmd += " --mtp on" + (" --context 8k" if small else "")
    elif mtp == "off" or small:  # auto: a small card has no room for the draft layer
        cmd += " --mtp off" + (" --context 8k" if small else "")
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
    from . import cards
    nv = cards.usable(hw.nvidia_gpus)  # never a card switched off for Phosphor
    if not cuda_ok or len(nv) < 2:
        return "cpu", 0
    busiest = max(nv, key=lambda g: g.used_mb)
    spare = [g for g in nv if g.index != busiest.index and g.free_mb >= need_mb]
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
        if WINDOWS:
            return None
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
        if WINDOWS:  # psutil reads it from Windows; temperature isn't offered there
            import psutil
            pct = psutil.cpu_percent(interval=None)
            first, self._last = self._last is None, (0, 0)
            return (None if first else pct), None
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
    if WINDOWS:
        import psutil
        vm = psutil.virtual_memory()
        return (vm.total - vm.available) / 1024 ** 3
    try:
        info = {}
        with open("/proc/meminfo") as fh:
            for line in fh:
                k, v = line.split(":", 1)
                info[k] = int(v.split()[0])
        return (info["MemTotal"] - info["MemAvailable"]) / 1024 / 1024
    except (OSError, KeyError, ValueError):
        return None


# ------------------------------------------------------------------ bench monitor

def _stat(values: list[float]) -> dict:
    vals = [v for v in values if v is not None]
    if not vals:
        return {"avg": None, "max": None}
    return {"avg": sum(vals) / len(vals), "max": max(vals)}


class BenchMonitor:
    """Samples every GPU (and the CPU) a few times a second while a benchmark runs,
    so the result can say what the hardware was really doing: average and peak
    load, power, memory, temperature, and the PCIe link while busy."""

    def __init__(self, hw: Hardware, interval: float = 0.5, query=None, cpu=None) -> None:
        self.hw = hw
        self.interval = interval
        self._query = query or query_gpus
        self._cpu = cpu or CpuSampler()
        self._samples: list[list[GPU]] = []
        self._cpu_samples: list[tuple] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> "BenchMonitor":
        self._stop.clear()
        self._cpu.sample()  # prime the /proc/stat delta
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._samples.append(self._query())
                self._cpu_samples.append(self._cpu.sample())
            except Exception:
                pass
            self._stop.wait(self.interval)

    def stop(self) -> dict:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
        return self.summary()

    def summary(self) -> dict:
        """{'gpus': [{index, name, util{avg,max}, power{}, vram_used_mb{}, temp{},
        pcie_gen{avg,max}, pcie_width{avg,max}}], 'cpu_util': {avg,max}, 'samples': n}"""
        by_bus: dict[str, list[GPU]] = {}
        order: list[str] = []
        for sample in self._samples:
            for g in sample:
                key = g.bus_id or f"i{g.index}"
                if key not in by_bus:
                    by_bus[key] = []
                    order.append(key)
                by_bus[key].append(g)
        gpus = []
        for key in order:
            gs = by_bus[key]
            last = gs[-1]
            gpus.append({
                "index": last.index, "name": last.short, "vendor": last.vendor,
                "util": _stat([g.util for g in gs]), "power": _stat([g.power for g in gs]),
                "vram_used_mb": _stat([float(g.used_mb) for g in gs]),
                "temp": _stat([g.temp for g in gs]),
                "pcie_gen": _stat([float(g.pcie_gen) for g in gs if g.pcie_gen]),
                "pcie_width": _stat([float(g.pcie_width) for g in gs if g.pcie_width]),
                "pcie_gen_max": last.pcie_gen_max, "pcie_width_max": last.pcie_width_max,
            })
        return {"gpus": gpus, "cpu_util": _stat([u for u, _ in self._cpu_samples]),
                "cpu_temp": _stat([t for _, t in self._cpu_samples]),
                "samples": len(self._samples), "seconds": len(self._samples) * self.interval}


def storage_of(path: str | Path) -> dict:
    """Where a file lives: the block device, whether it spins, and its name, so a
    model that has to be read from disk can be described honestly."""
    out = {"device": "", "rotational": None, "kind": "unknown", "name": ""}
    if WINDOWS:  # the drive's kind comes from /sys on Linux; Windows: unknown for now
        return out
    try:
        st = os.stat(path)
    except OSError:
        return out
    major, minor = os.major(st.st_dev), os.minor(st.st_dev)
    link = Path(f"/sys/dev/block/{major}:{minor}")
    try:
        real = link.resolve()
    except OSError:
        return out
    # a partition's parent holds the queue/ folder
    for cand in (real, real.parent):
        rot = _read_int(cand / "queue" / "rotational")
        if rot is not None:
            out["device"] = cand.name
            out["rotational"] = bool(rot)
            out["kind"] = ("HDD" if rot else "NVMe SSD" if cand.name.startswith("nvme")
                           else "SATA SSD" if cand.name.startswith("sd") else "SSD")
            # the drive's own name ("Samsung SSD 870 EVO 2TB"), as the kernel has it
            for f in (cand / "device" / "model", cand / "device" / "name"):
                try:
                    name = " ".join(f.read_text(errors="replace").split())
                except OSError:
                    continue
                if name:
                    out["name"] = name
                    break
            break
    return out


def pcie_summary(gpus: list[GPU]) -> str:
    return ", ".join(f"{g.short}: PCIe {g.pcie}" for g in gpus if g.pcie)

