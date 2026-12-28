# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Graphics cards you have switched off for Phosphor (/gpu off N).

A card that is off is left alone everywhere Phosphor starts something: its own engine
(llama-server), Strata, Whisper, and the picture engine. Useful when a second, slower
card (an RTX 3050 beside a 4070) would otherwise take a share of every model and slow
it down. The desktop and other programs can still use the card; Phosphor just doesn't.

Kept in cards.json, by the card's PCI address (which survives driver updates and
reordering), with its name to show and to fall back on.
"""

from __future__ import annotations

import json
from pathlib import Path

from .config import DATA_DIR

PATH = DATA_DIR / "cards.json"


def _key(gpu) -> str:
    return (getattr(gpu, "bus_id", "") or "").lower() or f"{gpu.index}:{gpu.name}"


def load(path: Path | None = None) -> list[dict]:
    try:
        data = json.loads((path or PATH).read_text())
        return [c for c in data.get("off", []) if isinstance(c, dict) and c.get("key")]
    except (OSError, ValueError, AttributeError):
        return []


def save(off: list[dict], path: Path | None = None) -> None:
    path = path or PATH
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"off": off}, indent=1) + "\n")
    except OSError:
        pass


def is_off(gpu, path: Path | None = None) -> bool:
    key = _key(gpu)
    return any(c["key"] == key for c in load(path))


def set_off(gpu, off: bool, path: Path | None = None) -> None:
    key = _key(gpu)
    keep = [c for c in load(path) if c["key"] != key]
    if off:
        keep.append({"key": key, "name": gpu.name})
    save(keep, path)


def usable(gpus: list, path: Path | None = None) -> list:
    """The cards Phosphor may use: every one not switched off."""
    off = {c["key"] for c in load(path)}
    return [g for g in gpus if _key(g) not in off]


def off_names(gpus: list, path: Path | None = None) -> list[str]:
    off = {c["key"] for c in load(path)}
    return [g.short for g in gpus if _key(g) in off]


def program_env(gpus: list, path: Path | None = None, vulkan_ids: dict | None = None) -> dict:
    """Environment for a program Phosphor starts (Strata, the picture engine) so it sees
    only the cards that are on. Empty when nothing is off.

    CUDA: CUDA_VISIBLE_DEVICES by nvidia-smi's index, with CUDA_DEVICE_ORDER=PCI_BUS_ID
    so CUDA counts the cards the same way nvidia-smi does. Vulkan (llama.cpp's and
    stable-diffusion.cpp's ggml): GGML_VK_VISIBLE_DEVICES, when vulkan_ids (gpu index ->
    Vulkan number, from llama-server's own list) says which number each card has. ROCm:
    ROCR_VISIBLE_DEVICES by each AMD card's unique id from the kernel (rocm.py)."""
    off = {c["key"] for c in load(path)}
    if not any(_key(g) in off for g in gpus):
        return {}
    env = {}
    nvidia = [g for g in gpus if g.vendor == "nvidia"]
    if nvidia:
        env["CUDA_DEVICE_ORDER"] = "PCI_BUS_ID"
        env["CUDA_VISIBLE_DEVICES"] = ",".join(str(g.index) for g in nvidia if _key(g) not in off)
    if vulkan_ids:
        on = [vulkan_ids[g.index] for g in gpus if _key(g) not in off and g.index in vulkan_ids]
        env["GGML_VK_VISIBLE_DEVICES"] = ",".join(str(n) for n in sorted(on))
    if any(g.vendor == "amd" for g in gpus):
        # ROCm (llama.cpp's ROCm build): by each card's own id, read from the kernel (0.19.2)
        from . import rocm
        rocr = rocm.visible_devices([g for g in gpus if _key(g) not in off])
        if rocr is not None:
            env["ROCR_VISIBLE_DEVICES"] = rocr
    return env


def env_prefix(env: dict) -> str:
    """`env A=1 B=2 ` to put before a shell command, so CH1 shows what was set."""
    if not env:
        return ""
    import shlex
    return "env " + " ".join(f"{k}={shlex.quote(v)}" for k, v in env.items()) + " "
