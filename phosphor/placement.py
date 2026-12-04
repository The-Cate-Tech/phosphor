# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Where a model's bytes live while it runs, and what that costs per token.

Three levels of memory, each read at its own speed:

  VRAM     the graphics card's memory, hundreds of GB/s
  RAM      system memory, tens of GB/s; the CPU computes what lives here
  disk     when the file is bigger than RAM and VRAM together, the rest is paged in
           from the drive on demand: a few GB/s on NVMe, far less on a hard disk

For a mixture of experts only the experts that fire read their bytes, so the cost
per token is the dense parts plus n_expert_used/n_expert of the expert bytes at each
level. The numbers here are estimates for understanding, with the engine's own
report shown beside them whenever it gave one; the measured speed is what /bench
says.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import learn
from .gguf_info import ModelInfo

RAM_GBS = learn.RAM_BANDWIDTH
DISK_GBS = {"NVMe SSD": 3.0, "SSD": 0.5, "HDD": 0.15, "unknown": 1.0}


@dataclass
class Level:
    name: str  # VRAM device name, "RAM" or "disk"
    bytes_total: int = 0  # model bytes resident here (estimate from the file)
    bytes_per_token: int = 0  # what one token has to read from here
    bandwidth_gbs: float | None = None
    reported_mb: float | None = None  # what the engine's log said, when it did
    extra_mb: float = 0.0  # KV cache and compute buffers the engine put here

    @property
    def ms_per_token(self) -> float | None:
        if not self.bandwidth_gbs or not self.bytes_per_token:
            return 0.0 if not self.bytes_per_token else None
        return self.bytes_per_token / (self.bandwidth_gbs * 1e9) * 1000


@dataclass
class Placement:
    levels: list[Level] = field(default_factory=list)
    layer_map: list[str] = field(default_factory=list)  # per layer: a one-letter code
    legend: dict[str, str] = field(default_factory=dict)  # code -> device
    experts_on_cpu_layers: int = 0  # layers whose experts live in RAM
    layers_on_cpu: int = 0  # whole layers in RAM
    source: str = ""  # how the map was worked out
    notes: list[str] = field(default_factory=list)

    @property
    def ms_per_token(self) -> float | None:
        total = 0.0
        for lv in self.levels:
            ms = lv.ms_per_token
            if ms is None:
                return None
            total += ms
        return total

    @property
    def ceiling_tok_s(self) -> float | None:
        ms = self.ms_per_token
        return 1000 / ms if ms else None


def gpu_for_device(dev: str, gpus: list):
    """The hardware.GPU behind a llama.cpp device id. CUDA counts NVIDIA cards, ROCm
    AMD cards, Vulkan every card, each in bus order (how both sides enumerate)."""
    import re
    from . import llamacpp
    named = llamacpp.gpu_for_id(dev, gpus)  # what llama-server said the device is
    if named is not None:
        return named
    m = re.match(r"([A-Za-z]+)(\d+)$", dev)
    if not m:
        return None
    kind, k = m.group(1).lower(), int(m.group(2))
    if kind == "cuda":
        pool = [g for g in gpus if g.vendor == "nvidia"]
    elif kind in ("rocm", "hip"):
        pool = [g for g in gpus if g.vendor == "amd"]
    elif kind == "sycl":
        pool = [g for g in gpus if g.vendor == "intel"]
    else:
        pool = list(gpus)
    return pool[k] if k < len(pool) else None


def _bw(name: str, gpus: list) -> float | None:
    g = gpu_for_device(name, gpus)
    if g is not None:
        bw = learn.gpu_bandwidth(g.name)
        if bw:
            return bw
    return learn.gpu_bandwidth(name)


def estimate(info: ModelInfo, gpus: list, ram_gb: float, report=None, device_names=None,
             cpu_moe: int = 0, storage_kind: str = "unknown") -> Placement:
    """info: the model file. gpus: hardware.GPU list (for bandwidth). report: the
    llama-server LoadReport, when Phosphor started the engine. device_names: which
    llama.cpp devices were used (['CUDA0'] ...), in report order; empty = CPU only.
    cpu_moe: the --n-cpu-moe setting (-1 = all experts on the CPU)."""
    pl = Placement()
    n = max(1, info.n_layer or len(info.layers))
    used_frac = (info.n_expert_used / info.n_expert) if info.is_moe and info.n_expert else 1.0
    devices = list(device_names or [])
    if report is not None and report.devices():
        devices = report.devices()

    # whole layers on the CPU: llama-server offloads the last layers first
    offloaded = n
    if report is not None and report.layers_total:
        # "offloaded 7/9 layers": the count includes the output layer, which only
        # moves once every repeating layer has
        repeating = max(1, report.layers_total - 1)
        offloaded = min(repeating, report.layers_offloaded)
        if repeating != n:
            offloaded = round(offloaded * n / repeating)
    if not devices:
        offloaded = 0
    layers_on_cpu = n - offloaded
    experts_cpu = n if cpu_moe < 0 else min(n, max(0, cpu_moe))
    if report is not None and report.layer_devices:
        pl.source = "the engine's log (layer by layer)"
    elif report is not None:
        pl.source = "the engine's layer count and the launch settings"
    else:
        pl.source = "the launch settings and the model file"

    codes = {dev: str(i) for i, dev in enumerate(devices)}
    pl.legend = {"C": "CPU / system RAM", **{v: k for k, v in codes.items()}}

    # 1. which device holds each layer
    layer_dev: list[str] = []
    if report is not None and len(report.layer_devices) >= n:
        for i in range(n):
            dev = report.layer_devices.get(i, "CPU")
            layer_dev.append("RAM" if dev.upper().startswith("CPU") else dev)
    else:
        gpu_layers = list(range(layers_on_cpu, n))
        shares: list[float] = []
        if devices and report is not None and report.model_buffers_mb:
            shares = [report.model_buffers_mb.get(d, 0.0) for d in devices]
        if devices and (not shares or not sum(shares)):
            shares = [1.0] * len(devices)
        assigned: dict[int, str] = {}
        if devices:
            total = sum(shares)
            start = 0
            for k, (dev, share) in enumerate(zip(devices, shares)):
                cnt = len(gpu_layers) - start if k == len(devices) - 1 else \
                    round(len(gpu_layers) * share / total)
                for i in gpu_layers[start:start + cnt]:
                    assigned[i] = dev
                start += cnt
        layer_dev = ["RAM" if i < layers_on_cpu or i not in assigned else assigned[i]
                     for i in range(n)]
    pl.layer_map = ["C" if d == "RAM" else "E" if (info.is_moe and i < experts_cpu)
                    else codes.get(d, "0") for i, d in enumerate(layer_dev)]
    if info.is_moe and experts_cpu and any(c == "E" for c in pl.layer_map):
        pl.legend["E"] = "on the card, its experts in system RAM"

    # 2. the bytes, and the bytes one token reads, at each level
    bytes_at: dict[str, int] = {}
    per_token_at: dict[str, int] = {}

    def add(level: str, b: int, per_tok: int) -> None:
        bytes_at[level] = bytes_at.get(level, 0) + b
        per_token_at[level] = per_token_at.get(level, 0) + per_tok

    for i in range(n):
        ly = info.layers[i] if i < len(info.layers) else None
        if ly is None:
            continue
        dev = layer_dev[i]
        dense = ly.other + ly.shared
        add(dev, dense, dense)
        exp_level = "RAM" if (i < experts_cpu or dev == "RAM") else dev
        add(exp_level, ly.experts, int(ly.experts * used_frac))
    # embeddings stay in RAM (looked up, not multiplied); the output layer goes with
    # the last layer's device
    add("RAM", info.embed_bytes, 0)
    out_level = layer_dev[-1] if layer_dev else "RAM"
    add(out_level, info.output_bytes, info.output_bytes)

    # spill to disk: what does not fit in RAM (after VRAM) is paged from the drive
    ram_bytes = bytes_at.get("RAM", 0)
    ram_room = max(0.0, ram_gb * 0.75) * 1e9
    disk_bytes = int(max(0, ram_bytes - ram_room)) if ram_gb else 0
    if disk_bytes:
        frac = disk_bytes / ram_bytes if ram_bytes else 0
        per_token_at["disk"] = int(per_token_at.get("RAM", 0) * frac)
        per_token_at["RAM"] = per_token_at.get("RAM", 0) - per_token_at["disk"]
        bytes_at["disk"] = disk_bytes
        bytes_at["RAM"] = ram_bytes - disk_bytes
        pl.notes.append("The file is bigger than RAM and graphics memory together, so part "
                        "of it is read from the drive on demand. Expect it to be slow.")

    for dev in devices:
        lv = Level(dev, bytes_at.get(dev, 0), per_token_at.get(dev, 0), _bw(dev, gpus))
        if report is not None:
            lv.reported_mb = report.model_buffers_mb.get(dev)
            lv.extra_mb = report.kv_buffers_mb.get(dev, 0.0) + report.compute_buffers_mb.get(
                dev, 0.0)
        pl.levels.append(lv)
    ram = Level("RAM", bytes_at.get("RAM", 0), per_token_at.get("RAM", 0), RAM_GBS)
    if report is not None:
        ram.reported_mb = report.cpu_mb or None
        ram.extra_mb = sum(v for k, v in report.kv_buffers_mb.items() if k.startswith("CPU")) \
            + sum(v for k, v in report.compute_buffers_mb.items() if k.startswith("CPU"))
    pl.levels.append(ram)
    pl.levels.append(Level("disk", bytes_at.get("disk", 0), per_token_at.get("disk", 0),
                           DISK_GBS.get(storage_kind, 1.0)))
    pl.experts_on_cpu_layers = min(n, experts_cpu) if info.is_moe else 0
    pl.layers_on_cpu = layers_on_cpu
    if report is not None and report.cpu_mb and ram.bytes_total:
        est = ram.bytes_total / (1024 ** 2)
        if abs(est - report.cpu_mb) > max(600, 0.3 * report.cpu_mb):
            pl.notes.append(f"The engine reports {report.cpu_mb / 1024:.1f} GB in system RAM; "
                            f"the estimate from the file says {est / 1024:.1f} GB. The "
                            "engine's number is the real one; the per-token costs are rough.")
    return pl


def map_rows(layer_map: list[str], width: int, group: int = 10) -> list[str]:
    """The layer map as rows of '00-09 CCCCCCCCCC' that fit in `width` columns."""
    if not layer_map:
        return []
    out, row = [], []
    per_row = max(1, (width - 7) // (group + 1))
    for start in range(0, len(layer_map), group):
        chunk = "".join(layer_map[start:start + group])
        row.append((start, chunk))
        if len(row) == per_row:
            out.append(_row(row))
            row = []
    if row:
        out.append(_row(row))
    return out


def _row(items: list[tuple[int, str]]) -> str:
    first = items[0][0]
    return f"{first:>3}   " + " ".join(chunk for _, chunk in items)
