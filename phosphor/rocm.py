# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""ROCm, AMD's compute stack, as llama.cpp's ROCm build needs it (0.19.2).

llama.cpp's ROCm build carries its own code for every AMD chip from the RX 5000 to the
RX 9000 and the Instinct cards, but not AMD's runtime: it loads libamdhip64.so.7,
libhipblas.so.3 and librocblas.so.5 from the system (ROCm 7). On Rocky Linux and RHEL 10
those come from EPEL (rocm-hip, hipblas, rocblas), not BaseOS or AppStream, which is why
ROCm is opt-in and Vulkan is the default for AMD. Measured on Rocky 10 with EPEL's
ROCm 7.2: 1.4 GB to download, 2.8 GB installed, and the build loads against it.

Everything here is read from files: the kernel's GPU topology under /sys/class/kfd (the
chip of each card, gfx1100 and the like), the library folders, and rocBLAS's kernel
folder. Nothing runs rocminfo, nothing needs root, nothing touches the network.

Three things decide whether ROCm works on a card, and each has a check here:
- the runtime libraries are installed (runtime_missing),
- this user may open /dev/kfd, which on RHEL means the render group (kfd_access),
- rocBLAS has kernels for the card's chip. EPEL's build leaves some out (the RX 6600's
  gfx1032, the RX 6400/6500's gfx1033/gfx1034, the RX 5500's gfx1011); those run on the
  kernels of their family's first chip when HSA_OVERRIDE_GFX_VERSION says so, AMD's own
  long-standing workaround (override_for).
"""
from __future__ import annotations

import glob
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

RUNTIME = ("libamdhip64.so.7", "libhipblas.so.3", "librocblas.so.5")
LIB_DIRS = ("/usr/lib64", "/opt/rocm/lib", "/opt/rocm/lib64", "/usr/lib/x86_64-linux-gnu")
ROCBLAS_DIRS = ("/usr/lib64/rocblas/library", "/opt/rocm/lib/rocblas/library",
                "/usr/lib/x86_64-linux-gnu/rocblas/library")
# Rocky Linux and RHEL 10: EPEL carries ROCm 7. --setopt keeps weak extras out.
INSTALL_RHEL = ("sudo dnf install epel-release && sudo dnf install "
                "--setopt=install_weak_deps=False rocm-hip hipblas rocblas")
GROUPS_FIX = "sudo usermod -aG render,video $USER   (then log out and back in)"

# A chip with no kernels of its own borrows its family's first chip's. Only families
# whose chips share one instruction set are listed: RDNA 1 (gfx101x), RDNA 2 (gfx103x),
# RDNA 3 (gfx110x), RDNA 3.5 (gfx115x), RDNA 4 (gfx120x).
_FAMILY = (("gfx101", "10.1.0", "gfx1010"), ("gfx103", "10.3.0", "gfx1030"),
           ("gfx110", "11.0.0", "gfx1100"), ("gfx115", "11.5.0", "gfx1150"),
           ("gfx120", "12.0.0", "gfx1200"))


def gfx_name(target_version: int) -> str:
    """The kernel's gfx_target_version as AMD's chip name: 110000 -> gfx1100,
    100302 -> gfx1032, 90010 -> gfx90a, 120001 -> gfx1201. '' for a CPU node (0)."""
    if target_version <= 0:
        return ""
    major, rest = divmod(target_version, 10000)
    minor, step = divmod(rest, 100)
    return f"gfx{major}{minor}{step:x}"


@dataclass
class Agent:
    """One AMD GPU as ROCm sees it."""
    gfx: str  # gfx1100
    bus_id: str  # 0000:03:00.0, to match hardware.GPU.bus_id
    unique_id: str  # for ROCR_VISIBLE_DEVICES=GPU-<id>; '' when the card doesn't report one
    node: int


def _props(path: Path) -> dict[str, int]:
    out = {}
    try:
        for line in path.read_text().splitlines():
            k, _, v = line.partition(" ")
            if v.strip().lstrip("-").isdigit():
                out[k] = int(v)
    except OSError:
        pass
    return out


def agents(root: str | Path = "/sys/class/kfd/kfd/topology/nodes") -> list[Agent]:
    """Every AMD GPU the kernel's compute driver (amdkfd) knows, in node order."""
    out = []
    for d in sorted(Path(root).glob("[0-9]*"), key=lambda p: int(p.name)):
        p = _props(d / "properties")
        gfx = gfx_name(p.get("gfx_target_version", 0))
        if not gfx:
            continue  # the CPU
        loc = p.get("location_id", 0)  # PCI bus << 8 | device << 3 | function
        bus = f"{p.get('domain', 0):04x}:{loc >> 8:02x}:{(loc >> 3) & 0x1f:02x}.{loc & 7:x}"
        uid = p.get("unique_id", 0)
        out.append(Agent(gfx, bus, f"{uid:016x}" if uid else "", int(d.name)))
    return out


def _ldconfig() -> str:
    for exe in ("ldconfig", "/sbin/ldconfig", "/usr/sbin/ldconfig"):
        try:
            return subprocess.run([exe, "-p"], capture_output=True, text=True,
                                  timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            continue
    return ""


def runtime_missing(lib_dirs: tuple = LIB_DIRS, ldcache: str | None = None) -> list[str]:
    """Which of ROCm 7's three libraries llama.cpp's ROCm build can't find; [] when all are
    there."""
    cache = _ldconfig() if ldcache is None else ldcache
    missing = []
    for so in RUNTIME:
        if so in cache or any(os.path.exists(os.path.join(d, so)) for d in lib_dirs):
            continue
        missing.append(so)
    return missing


def rocblas_kernels(dirs: tuple = ROCBLAS_DIRS) -> set[str]:
    """The chips rocBLAS has kernels for, from the names of its kernel files."""
    found: set[str] = set()
    for d in dirs:
        for f in glob.glob(os.path.join(d, "*")):
            found.update(re.findall(r"gfx[0-9a-f]{3,4}", os.path.basename(f)))
    return found


def override_for(gfxs: list[str], kernels: set[str]) -> tuple[str | None, list[str]]:
    """(HSA_OVERRIDE_GFX_VERSION to set, or None; chips that still can't run).

    The override applies to every AMD card in the process, so it is only set when every
    card either needs it and shares one family, or already has its own kernels in that
    same family. With no kernel list (rocBLAS not found), nothing is guessed."""
    if not kernels or not gfxs:
        return None, []
    lacking = [g for g in gfxs if g not in kernels]
    if not lacking:
        return None, []
    wanted = set()
    for g in lacking:
        fam = next((f for f in _FAMILY if g.startswith(f[0]) and f[2] in kernels), None)
        if fam is None:
            return None, lacking
        wanted.add(fam)
    if len(wanted) != 1:
        return None, lacking
    prefix, version, base = wanted.pop()
    if any(not g.startswith(prefix) for g in gfxs):  # another family would break
        return None, lacking
    return version, []


def kfd_access(dev: str = "/dev/kfd") -> bool | None:
    """May this user open ROCm's compute device? None when there is no such device (no
    amdgpu compute driver, or no AMD card)."""
    if not os.path.exists(dev):
        return None
    return os.access(dev, os.R_OK | os.W_OK)


def launch_env(environ: dict | None = None, gfxs: list[str] | None = None,
               kernels: set[str] | None = None) -> dict:
    """What to add to llama-server's environment when it is the ROCm build: the gfx
    override for chips without kernels of their own, unless the person set one."""
    environ = os.environ if environ is None else environ
    if "HSA_OVERRIDE_GFX_VERSION" in environ:
        return {}
    gfxs = [a.gfx for a in agents()] if gfxs is None else gfxs
    kernels = rocblas_kernels() if kernels is None else kernels
    version, _ = override_for(gfxs, kernels)
    return {"HSA_OVERRIDE_GFX_VERSION": version} if version else {}


@dataclass
class Status:
    agents: list[Agent]
    missing: list[str]
    kfd: bool | None
    kernels: set[str]
    override: str | None
    unsupported: list[str]

    @property
    def ready(self) -> bool:
        return bool(self.agents) and not self.missing and self.kfd is not False \
            and not self.unsupported

    def lines(self) -> list[str]:
        """Plain-words lines for /gpu rocm and the doctor."""
        if not self.agents:
            return ["ROCm: no AMD card with ROCm's compute driver here (Vulkan works on any card)."]
        out = ["ROCm cards: " + ", ".join(f"{a.gfx} at {a.bus_id}" for a in self.agents)]
        if self.missing:
            out.append("ROCm runtime: missing " + ", ".join(self.missing)
                       + f". On Rocky Linux or RHEL 10: {INSTALL_RHEL}"
                       "  (about 1.4 GB, from EPEL)")
        else:
            out.append("ROCm runtime: installed (ROCm 7)")
        if self.kfd is False:
            out.append(f"ROCm access: this user can't open /dev/kfd. {GROUPS_FIX}")
        if self.kernels:
            if self.override:
                out.append(f"rocBLAS has no kernels of its own for "
                           f"{', '.join(sorted({a.gfx for a in self.agents} - self.kernels))}; "
                           f"Phosphor runs it with HSA_OVERRIDE_GFX_VERSION={self.override} "
                           "(its family's kernels).")
            elif self.unsupported:
                out.append("rocBLAS has no kernels for " + ", ".join(self.unsupported)
                           + " and no safe stand-in: use the Vulkan build for it.")
            else:
                out.append("rocBLAS: kernels for every card")
        out.append("ROCm: ready" if self.ready else "ROCm: not ready yet (see above)")
        return out


def status() -> Status:
    ags = agents()
    kernels = rocblas_kernels()
    version, unsupported = override_for([a.gfx for a in ags], kernels)
    return Status(ags, runtime_missing() if ags else [], kfd_access(), kernels, version,
                  unsupported)


def visible_devices(gpus_on: list, ags: list[Agent] | None = None) -> str | None:
    """ROCR_VISIBLE_DEVICES for the AMD cards that are switched on, by their unique id
    (bus order isn't guaranteed to match ROCm's), or by ROCm's own index when a card
    reports no id. None when there are no AMD agents."""
    ags = agents() if ags is None else ags
    if not ags:
        return None
    on_bus = {g.bus_id for g in gpus_on if getattr(g, "vendor", "") == "amd"}
    picks = []
    for i, a in enumerate(ags):
        if a.bus_id in on_bus:
            picks.append(f"GPU-{a.unique_id}" if a.unique_id else str(i))
    return ",".join(picks)
