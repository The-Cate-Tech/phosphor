# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""CH5 VRAM: where every megabyte of graphics memory goes, and who holds it.

NVIDIA's management library (NVML, libnvidia-ml.so.1, installed with the driver) says
how much each process holds on each card. It is read through ctypes, so nothing new is
installed; without it, `nvidia-smi --query-compute-apps` gives the compute processes.
Inside Phosphor's own llama-server the split (weights, KV cache, compute buffers) comes
from the server's load log, which llamacpp.LoadReport already reads.

AMD and Intel cards: the kernel's sysfs gives the total and the used amount, not who
holds it, so CH5 shows the bar without the list there.

Everything here is read locally and shown only on CH5. Process names never go into the
stats image, /copy bench, the Link API or anything else meant for sharing.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

NVML_SUCCESS = 0
NVML_ERROR_INSUFFICIENT_SIZE = 7
NOT_AVAILABLE = (1 << 64) - 1  # NVML_VALUE_NOT_AVAILABLE for an unsigned long long
DESKTOP_SHARE_MB = 512  # what catalog.ROOM_GIB already allows for the desktop


class _Memory(ctypes.Structure):  # nvmlMemory_t
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong),
                ("used", ctypes.c_ulonglong)]


class _Process(ctypes.Structure):  # nvmlProcessInfo_t (v2 and v3 share the layout)
    _fields_ = [("pid", ctypes.c_uint), ("usedGpuMemory", ctypes.c_ulonglong),
                ("gpuInstanceId", ctypes.c_uint), ("computeInstanceId", ctypes.c_uint)]


@dataclass
class Holder:
    pid: int
    name: str
    mb: float | None  # None: the driver won't say (some containers, some drivers)
    kinds: set = field(default_factory=set)  # {"compute", "graphics"}
    role: str = ""  # "engine" (Phosphor's llama-server), "phosphor" (this app), ""


@dataclass
class Card:
    index: int
    name: str
    total_mb: float
    used_mb: float
    holders: list[Holder] = field(default_factory=list)
    source: str = ""  # nvml | nvidia-smi | sysfs
    per_process: bool = True  # False: the source can't say who holds what

    @property
    def free_mb(self) -> float:
        return max(0.0, self.total_mb - self.used_mb)

    @property
    def counted_mb(self) -> float:
        return sum(h.mb or 0 for h in self.holders)

    @property
    def unattributed_mb(self) -> float:
        """Used but in no listed process: the driver itself, and processes this account
        can't see (another user's, or outside this container)."""
        return max(0.0, self.used_mb - self.counted_mb) if self.per_process else 0.0

    def others_mb(self) -> float:
        """What programs other than Phosphor hold here."""
        return sum(h.mb or 0 for h in self.holders if not h.role)


# ------------------------------------------------------------------ NVML

class NVML:
    """The few NVML calls CH5 needs. `lib` can be a stand-in for tests."""

    def __init__(self, lib=None) -> None:
        self.lib = lib if lib is not None else ctypes.CDLL("libnvidia-ml.so.1")
        init = getattr(self.lib, "nvmlInit_v2", None) or self.lib.nvmlInit
        if init() != NVML_SUCCESS:
            raise OSError("NVML would not start (is the NVIDIA driver loaded?)")

    def count(self) -> int:
        n = ctypes.c_uint(0)
        fn = getattr(self.lib, "nvmlDeviceGetCount_v2", None) or self.lib.nvmlDeviceGetCount
        if fn(ctypes.byref(n)) != NVML_SUCCESS:
            return 0
        return n.value

    def handle(self, index: int):
        h = ctypes.c_void_p()
        fn = (getattr(self.lib, "nvmlDeviceGetHandleByIndex_v2", None)
              or self.lib.nvmlDeviceGetHandleByIndex)
        if fn(ctypes.c_uint(index), ctypes.byref(h)) != NVML_SUCCESS:
            raise OSError(f"NVML has no card {index}")
        return h

    def name(self, h) -> str:
        buf = ctypes.create_string_buffer(96)
        if self.lib.nvmlDeviceGetName(h, buf, ctypes.c_uint(96)) != NVML_SUCCESS:
            return "NVIDIA card"
        return buf.value.decode(errors="replace")

    def memory(self, h) -> tuple[int, int]:
        m = _Memory()
        if self.lib.nvmlDeviceGetMemoryInfo(h, ctypes.byref(m)) != NVML_SUCCESS:
            raise OSError("NVML gave no memory figures")
        return m.total, m.used

    def processes(self, h, kind: str) -> list[tuple[int, int | None]]:
        """[(pid, bytes or None)] for "compute" or "graphics"."""
        base = ("nvmlDeviceGetComputeRunningProcesses" if kind == "compute"
                else "nvmlDeviceGetGraphicsRunningProcesses")
        fn = None
        for suffix in ("_v3", "_v2", ""):
            fn = getattr(self.lib, base + suffix, None)
            if fn is not None:
                break
        if fn is None:
            return []
        count = ctypes.c_uint(0)
        ret = fn(h, ctypes.byref(count), None)
        if ret == NVML_SUCCESS:
            return []
        for _ in range(3):  # processes may start between the two calls
            if ret != NVML_ERROR_INSUFFICIENT_SIZE:
                return []
            count.value = count.value * 2 + 5
            arr = (_Process * count.value)()
            ret = fn(h, ctypes.byref(count), arr)
            if ret == NVML_SUCCESS:
                return [(arr[i].pid, None if arr[i].usedGpuMemory == NOT_AVAILABLE
                         else int(arr[i].usedGpuMemory)) for i in range(count.value)]
        return []


_nvml: NVML | None = None
_nvml_failed = False


def _get_nvml() -> NVML | None:
    global _nvml, _nvml_failed
    if _nvml is None and not _nvml_failed:
        try:
            _nvml = NVML()
        except (OSError, AttributeError):
            _nvml_failed = True
    return _nvml


# ------------------------------------------------------------------ naming processes

def process_name(pid: int, proc: Path = Path("/proc")) -> str:
    """What to call a process: its command name, or for an interpreter (python3, java)
    the script it runs. Read from /proc; nothing else is looked at."""
    try:
        comm = (proc / str(pid) / "comm").read_text().strip()
    except OSError:
        return f"process {pid} (another user's, or not visible here)"
    if comm.startswith(("python", "java", "node", "wine", "mono")):
        try:
            args = (proc / str(pid) / "cmdline").read_bytes().split(b"\0")
        except OSError:
            args = []
        for a in args[1:]:
            a = a.decode(errors="replace")
            if a and not a.startswith("-"):
                return f"{Path(a).name} ({comm})"
    return comm or f"process {pid}"


def _label(h: Holder, engine_pid: int | None, own_pid: int) -> None:
    if engine_pid and h.pid == engine_pid:
        h.role = "engine"
        h.name = "llama-server (Phosphor's engine)"
    elif h.pid == own_pid:
        h.role = "phosphor"
        h.name = "Phosphor (Whisper on the graphics card)"


# ------------------------------------------------------------------ reading the cards

def nvml_cards(nvml: NVML, engine_pid: int | None = None, own_pid: int | None = None,
               proc: Path = Path("/proc")) -> list[Card]:
    own_pid = os.getpid() if own_pid is None else own_pid
    cards = []
    for i in range(nvml.count()):
        h = nvml.handle(i)
        total, used = nvml.memory(h)
        holders: dict[int, Holder] = {}
        for kind in ("compute", "graphics"):
            for pid, b in nvml.processes(h, kind):
                mb = None if b is None else b / 1048576
                if pid in holders:  # in both lists: the same memory, counted once
                    old = holders[pid]
                    old.kinds.add(kind)
                    if mb is not None:
                        old.mb = max(old.mb or 0, mb)
                    continue
                holders[pid] = Holder(pid, process_name(pid, proc), mb, {kind})
        for hd in holders.values():
            _label(hd, engine_pid, own_pid)
        cards.append(Card(i, nvml.name(h), total / 1048576, used / 1048576,
                          sorted(holders.values(), key=lambda x: -(x.mb or 0)), "nvml"))
    return cards


def parse_compute_apps(csv_text: str) -> list[tuple[str, int, float | None]]:
    """nvidia-smi --query-compute-apps=gpu_bus_id,pid,used_memory --format=csv,noheader,nounits
    -> [(bus id, pid, MiB or None)]"""
    out = []
    for line in csv_text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 3 or not parts[1].isdigit():
            continue
        try:
            mb = float(parts[2])
        except ValueError:
            mb = None  # "[N/A]"
        out.append((parts[0], int(parts[1]), mb))
    return out


def smi_cards(gpus, engine_pid: int | None = None, own_pid: int | None = None,
              timeout: float = 3.0, run=subprocess.run) -> list[Card]:
    """The fallback without NVML: nvidia-smi's compute processes (not graphics ones, so
    the desktop shows as not attributed)."""
    own_pid = os.getpid() if own_pid is None else own_pid
    nv = [g for g in gpus if g.vendor == "nvidia"]
    if not nv or not shutil.which("nvidia-smi"):
        return []
    try:
        res = run(["nvidia-smi", "--query-compute-apps=gpu_bus_id,pid,used_memory",
                   "--format=csv,noheader,nounits"], capture_output=True, text=True,
                  timeout=timeout)
        apps = parse_compute_apps(res.stdout) if res.returncode == 0 else []
    except (OSError, subprocess.SubprocessError):
        apps = []
    from .hardware import _norm_bus, query_nvidia
    fresh = {g.index: g for g in query_nvidia(timeout)} or {g.index: g for g in nv}
    cards = []
    for g in nv:
        g = fresh.get(g.index, g)
        bus = _norm_bus(getattr(g, "bus_id", "") or "")
        holders = []
        for b, pid, mb in apps:
            if len(nv) == 1 or _norm_bus(b) == bus:
                hd = Holder(pid, process_name(pid), mb, {"compute"})
                _label(hd, engine_pid, own_pid)
                holders.append(hd)
        cards.append(Card(g.index, g.name, float(g.vram_mb), float(g.used_mb),
                          sorted(holders, key=lambda x: -(x.mb or 0)), "nvidia-smi"))
    return cards


def sysfs_cards(root: str | Path = "/sys/class/drm") -> list[Card]:
    """AMD and Intel: the amounts, not the holders."""
    from .hardware import sysfs_gpus
    return [Card(g.index, g.name, float(g.vram_mb), float(g.used_mb), [], "sysfs",
                 per_process=False)
            for g in sysfs_gpus(root) if g.vram_mb and not g.integrated]


def snapshot(gpus=(), engine_pid: int | None = None, nvml: NVML | None = None) -> list[Card]:
    """Every card, NVIDIA first. Never raises: what can't be read is left out."""
    cards: list[Card] = []
    nv = nvml or _get_nvml()
    if nv is not None:
        try:
            cards = nvml_cards(nv, engine_pid)
        except OSError:
            cards = []
    if not cards:
        cards = smi_cards(list(gpus), engine_pid)
    try:
        others = sysfs_cards()
    except OSError:
        others = []
    base = max((c.index for c in cards), default=-1) + 1
    for k, c in enumerate(others):
        c.index = base + k
    return cards + others


# ------------------------------------------------------------------ inside llama-server

def engine_parts(report, card: Card, n_cards: int) -> dict[str, float]:
    """{"weights", "kv", "compute"} in MiB that Phosphor's llama-server put on this card,
    from its load log. CUDA0/Vulkan0... are matched to the card by number (one card:
    everything that isn't the CPU's)."""
    if report is None:
        return {}
    out = {"weights": 0.0, "kv": 0.0, "compute": 0.0}
    for key, table in (("weights", report.model_buffers_mb), ("kv", report.kv_buffers_mb),
                       ("compute", report.compute_buffers_mb)):
        for dev, mb in table.items():
            if dev.upper().startswith("CPU") or "Host" in dev or dev == "AMX":
                continue  # system RAM (CUDA_Host is pinned RAM, not the card's)
            num = "".join(ch for ch in dev if ch.isdigit())
            if n_cards == 1 or (num.isdigit() and int(num) == card.index):
                out[key] += mb
    return out if any(out.values()) else {}


def room_for_models_gb(cards: list[Card]) -> tuple[float | None, str]:
    """Graphics memory a new model may count on, on the biggest card: its size, less what
    other programs hold beyond the desktop's usual share. Phosphor's own engine counts as
    free (it unloads for the new model). (None, "") when nothing could be read."""
    nv = [c for c in cards if c.per_process and c.total_mb]
    if not nv:
        return None, ""
    c = max(nv, key=lambda x: x.total_mb)
    others = c.others_mb() + c.unattributed_mb
    held = max(0.0, others - DESKTOP_SHARE_MB)
    if held < 512:  # under half a GB past the desktop's share: not worth a word
        return c.total_mb / 1024, ""
    top = [h for h in c.holders if not h.role and (h.mb or 0) >= 256][:2]
    names = ", ".join(f"{h.name.split(' (')[0]} {h.mb / 1024:.1f} GB" for h in top)
    return ((c.total_mb - held) / 1024,
            f"other programs hold {others / 1024:.1f} GB of it" + (f" ({names})" if names
                                                                    else ""))
