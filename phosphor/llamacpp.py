# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Phosphor's own engine: llama.cpp's `llama-server`, run on .gguf files from your
models folder.

Drop a model into ~/Phosphor/models (or any folder you point Phosphor at), pick it
in the MODEL picker, and Phosphor starts llama-server on it: on the graphics card you
choose, with the context you choose, with an OpenAI-style API on a local port, the
same API Strata and LM Studio speak. While it loads, Phosphor reads the server's log
to learn where the model's bytes went (each card's memory, system RAM) for the
EXPERTS screen.

Nothing here needs LM Studio. The server binary comes from llama.cpp's own releases
(install.sh fetches the right build: CUDA for NVIDIA, Vulkan for AMD and everything
else, plain CPU as a last resort) or from your distro's package.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import net
from . import statefile
from . import oscompat
from .config import DATA_DIR

DEFAULT_PORT = 8083
LOG_LINES = 600  # of the server's output kept for /copy log and the EXPERTS screen
DEFAULT_FOLDER = Path.home() / "Phosphor" / "models"


# ------------------------------------------------------------------ finding things

def server_binary(cfg: dict | None = None, data_dir: Path | None = None) -> str | None:
    """The llama-server to run: the config's, Phosphor's own copy, or the system's."""
    want = ((cfg or {}).get("llamacpp", {}) or {}).get("command", "auto") or "auto"
    if want != "auto":
        exe = os.path.expanduser(want)
        return exe if os.access(exe, os.X_OK) else shutil.which(exe)
    if os.environ.get("PHOSPHOR_LLAMA_SERVER"):
        exe = os.environ["PHOSPHOR_LLAMA_SERVER"]
        if os.access(exe, os.X_OK):
            return exe
    data_dir = data_dir or DATA_DIR
    current = data_dir / "llama.cpp" / "current" / f"llama-server{oscompat.EXE}"
    own = [current] + sorted((data_dir / "llama.cpp").glob(f"*/llama-server{oscompat.EXE}"),
                             reverse=True)
    for exe in own:
        if os.access(exe, os.X_OK):
            return str(exe)
    for name in ("llama-server", "llama-cpp-server"):
        found = shutil.which(name)
        if found:
            return found
    for guess in ("/usr/local/bin/llama-server", "/opt/llama.cpp/bin/llama-server",
                  Path.home() / ".local" / "bin" / "llama-server"):
        if os.access(guess, os.X_OK):
            return str(guess)
    return None


def backend_of(exe: str) -> str:
    """cuda | vulkan | rocm | sycl | cpu, from the libraries next to the binary."""
    folder = Path(exe).resolve().parent
    names = " ".join(p.name for p in folder.glob("libggml-*"))
    if not names and folder.name == "bin":
        # a system's package (/usr/bin/llama-server) keeps them in its library folders
        for lib in ("lib64", "lib"):
            names += " ".join(p.name for p in (folder.parent / lib).glob("libggml-*")) + " "
    for key in ("cuda", "hip", "vulkan", "sycl", "metal"):
        if f"libggml-{key}" in names:
            return "rocm" if key == "hip" else key
    parent = folder.name.lower()
    for key in ("cuda", "rocm", "vulkan", "sycl"):
        if key in parent:
            return key
    return "cpu"


def build_of(exe: str) -> str:
    """The llama.cpp release tag (b12017, v1.1.0) when the folder names it, else ''."""
    m = re.search(r"(?<![\w.])(b\d{4,6}|v\d+\.\d+\.\d+)(?![\w.])", str(Path(exe).resolve()))
    return m.group(1) if m else ""


_DEVICE = re.compile(r"^\s*([A-Za-z]+\d+):\s*(.+?)\s*\((\d+)\s*MiB,\s*(\d+)\s*MiB free\)")


@dataclass
class Device:
    id: str  # CUDA0, Vulkan1, ROCm0, SYCL0
    name: str
    total_mb: int
    free_mb: int

    @property
    def backend(self) -> str:
        return re.sub(r"\d+$", "", self.id)


def parse_devices(text: str) -> list[Device]:
    out = []
    for line in text.splitlines():
        m = _DEVICE.match(line)
        if m:
            out.append(Device(m.group(1), m.group(2), int(m.group(3)), int(m.group(4))))
    return out


_devices_cache: dict[str, tuple[float, list[Device]]] = {}


def list_devices(exe: str, timeout: float = 20.0, max_age: float = 30.0) -> list[Device]:
    """What `llama-server --list-devices` reports: the accelerators this build can use
    (the CPU is never listed). Cached briefly: the call initialises the backend."""
    hit = _devices_cache.get(exe)
    if hit and time.monotonic() - hit[0] < max_age:
        return hit[1]
    try:
        r = subprocess.run([exe, "--list-devices"], capture_output=True, text=True,
                           timeout=timeout, stdin=subprocess.DEVNULL)
        devs = parse_devices(r.stdout + r.stderr)
    except (OSError, subprocess.SubprocessError):
        devs = []
    _devices_cache[exe] = (time.monotonic(), devs)
    return devs


def match_device(devices: list[Device], gpu, all_gpus: list | None = None) -> Device | None:
    """The llama.cpp device that is this GPU (hardware.GPU), by name and memory.
    Two identical cards are matched in order: both lists follow the PCI bus order."""
    name = gpu.short.lower()
    cands = [d for d in devices if name and name in d.name.lower()]
    if len(cands) > 1:
        same = [g for g in (all_gpus or []) if g.short == gpu.short]
        pos = next((i for i, g in enumerate(same) if g.index == gpu.index), 0)
        return cands[min(pos, len(cands) - 1)]
    if cands:
        return cands[0]
    by_mem = [d for d in devices if abs(d.total_mb - gpu.vram_mb) < 600]
    return by_mem[0] if len(by_mem) == 1 else None


_help_cache: dict[str, str] = {}


def help_text(exe: str, timeout: float = 20.0) -> str:
    """`llama-server --help`, once per build: what this build's flags are."""
    if exe not in _help_cache:
        try:
            r = subprocess.run([exe, "--help"], capture_output=True, text=True,
                               timeout=timeout, stdin=subprocess.DEVNULL)
            _help_cache[exe] = r.stdout + r.stderr
        except (OSError, subprocess.SubprocessError):
            _help_cache[exe] = ""
    return _help_cache[exe]


def supports_mtp(exe: str) -> bool:
    """This build can draft with a model's own MTP heads (--spec-type draft-mtp)."""
    return "draft-mtp" in help_text(exe)


def device_speed(dev: Device) -> tuple:
    """How fast a card runs a model: its memory bandwidth (what token generation waits
    on), then its size. An unknown card ranks by size alone, after the known ones."""
    from . import learn
    bw = learn.gpu_bandwidth(dev.name)
    return (bw is not None, bw or 0.0, dev.total_mb)


def fastest_first(devs: list[Device]) -> list[Device]:
    return sorted(devs, key=device_speed, reverse=True)


# cards whose memory bandwidth is within this share of each other generate text at the
# same speed for Phosphor's purposes: the 4070 Ti SUPER (672 GB/s) and the A4500 (640)
SAME_SPEED = 0.10


def as_fast(dev: Device, than: Device) -> bool:
    """Whether a card generates about as fast as another, by memory bandwidth. A card
    whose bandwidth Phosphor doesn't know is never called as fast: it can't be told."""
    from . import learn
    a, b = learn.gpu_bandwidth(dev.name), learn.gpu_bandwidth(than.name)
    return bool(a and b) and a >= b * (1 - SAME_SPEED)


def _short(dev: Device) -> str:
    return dev.name.replace("NVIDIA GeForce ", "").replace("NVIDIA ", "")


def usable_mb(dev: Device, engine_running: bool = False) -> int:
    """Room for a model on a card. While Phosphor's own llama-server holds a model it is
    about to replace, the card's free memory undercounts, so its size is used instead,
    less what a desktop typically keeps."""
    if engine_running:
        return int(dev.total_mb * 0.92) - 700
    return min(dev.free_mb, int(dev.total_mb * 0.95)) - 300


def choose_auto(devs: list[Device], need_mb: int, engine_running: bool = False
                ) -> tuple[str, str]:
    """What 'auto' means with more than one card: the fastest card alone when the model
    fits there (splitting a model that fits makes it wait on the slower card for its
    share of every token); otherwise every card, the fastest first, so it takes the
    biggest share and the output layer. Returns (llama.cpp devices, why, for the log)."""
    if len(devs) < 2:
        return "auto", ""
    ranked = fastest_first(devs)
    best = ranked[0]
    names = " + ".join(_short(d) for d in ranked)
    # a margin: llama.cpp's own buffers, a draft model's or MTP's, the desktop. Run out on
    # the fastest card and --fit puts what is left in system RAM (DDR4 is a fifth of a
    # 3050's speed), so a model near the edge is better split across the cards
    if need_mb > 0 and need_mb * 1.1 <= usable_mb(best, engine_running):
        return best.id, (f"{_short(best)} alone: the model "
                         f"(about {need_mb / 1024:.1f} GB with its context) fits on the "
                         "fastest card.")
    # too big for the fastest card, but it may fit on another card that is as fast (an
    # RTX 4070 Ti SUPER at 672 GB/s and an RTX A4500 at 640): alone there it runs at the
    # same speed as split, and the fastest card stays free for something else. A slower
    # card is never used alone, because a split over the faster one beats it
    twins = [d for d in ranked[1:]
             if as_fast(d, best) and need_mb > 0
             and need_mb * 1.1 <= usable_mb(d, engine_running)]
    if twins:
        alone = max(twins, key=lambda d: usable_mb(d, engine_running))
        return alone.id, (f"{_short(alone)} alone: the model (about {need_mb / 1024:.1f} GB "
                          f"with its context) is too big for the {_short(best)} but fits "
                          f"on this card, which is as fast, so the {_short(best)} stays "
                          "free.")
    why = (f"split across {names}, the fastest first: "
           + (f"the model (about {need_mb / 1024:.1f} GB with its context) is bigger "
              "than the fastest card." if need_mb > 0 else "the model's size is unknown."))
    return ",".join(d.id for d in ranked), why


def tensor_split(spec: str, exe: str, need_mb: int, engine_running: bool = False) -> str:
    """For a model split across cards ('CUDA0,CUDA1'): how much goes on each, the fastest
    filled first. Left to itself llama.cpp splits by free memory, giving a slow 8 GB card
    a third of a model that only overflowed the fast one by a gigabyte; every token then
    waits on the slow card for that third. '' when it can't be told."""
    ids = [d for d in spec.split(",") if d]
    if len(ids) < 2 or need_mb <= 0:
        return ""
    devs = {d.id: d for d in list_devices(exe)}
    if not all(i in devs for i in ids):
        return ""
    # a split by hand switches llama.cpp's --fit off, so it must really fit: the estimate,
    # a tenth more, and each card's own working buffers (about a gigabyte apiece)
    left = need_mb * 1.1 + 1024 * len(ids)
    shares = []
    for i in ids:
        room = max(0, usable_mb(devs[i], engine_running))
        take = min(room, left)
        shares.append(take)
        left -= take
    if left > 0:  # more than every card holds: the rest goes to RAM either way
        return ""
    total = sum(shares) or 1
    return ",".join(f"{max(s / total, 0.0):.2f}" for s in shares)


def gpu_for_id(dev_id: str, gpus: list):
    """The hardware.GPU behind a llama.cpp device id, by the name and memory llama-server
    reported for it (--list-devices), not by position: Vulkan's numbering need not follow
    the PCI bus. None when it was never listed."""
    for _, devs in list(_devices_cache.values()):
        d = next((x for x in devs if x.id == dev_id), None)
        if d is None:
            continue
        named = [g for g in gpus if g.short and g.short.lower() in d.name.lower()]
        if len(named) == 1:
            return named[0]
        pool = named or list(gpus)
        by_mem = [g for g in pool if abs(g.vram_mb - d.total_mb) < 600]
        if len(by_mem) == 1:
            return by_mem[0]
        if named:  # identical cards: both sides count them in the same order
            same = [x for x in devs if x.name == d.name]
            k = same.index(d)
            return named[min(k, len(named) - 1)]
    return None


def vulkan_numbers(gpus: list) -> dict:
    """gpu index -> its Vulkan number, from what llama-server listed (Vulkan's order need
    not follow the PCI bus). Empty when no Vulkan build has been asked yet."""
    out = {}
    for _, devs in list(_devices_cache.values()):
        for d in devs:
            if d.id.lower().startswith("vulkan"):
                g = device_gpu(d, gpus)
                if g is not None:
                    out[g.index] = int(re.sub(r"\D", "", d.id) or 0)
    return out


def device_gpu(d: Device, gpus: list):
    """The hardware.GPU behind one of llama-server's devices, or None."""
    g = gpu_for_id(d.id, gpus)
    if g is not None:
        return g
    named = [g for g in gpus if g.short and g.short.lower() in d.name.lower()]
    return named[0] if len(named) == 1 else None


def resolve_device(spec: str, exe: str, gpus: list, say=None, need_mb: int = 0,
                   engine_running: bool = False) -> str:
    """The picker stores what you meant ('auto', 'cpu', 'gpu:1', 'gpu:all'); llama-server
    wants its own device names ('CUDA0', 'Vulkan1,Vulkan0'). Already-real names pass
    through.

    'auto' with two or more cards: the fastest card alone when the model fits (need_mb),
    every card fastest first when not (choose_auto). Cards switched off (/gpu off N,
    cards.py) are never given to llama-server, whatever was picked; when that leaves one
    card it is named explicitly, since llama-server left to itself would use them all."""
    from . import cards
    spec = (spec or "auto").strip()
    if spec in ("cpu", "none"):
        return "cpu"
    if not spec.startswith("gpu:") and spec != "auto":
        return spec  # llama.cpp's own names, written by hand
    all_devs = list_devices(exe)
    if not all_devs:
        if spec != "auto" and say:
            say("This llama-server sees no graphics card (a CPU-only build, or the driver "
                "is missing), so the model runs on the CPU.")
        return "cpu" if spec != "auto" else "auto"
    on_ids = {id(g) for g in cards.usable(gpus)}
    devs = [d for d in all_devs
            if (g := device_gpu(d, gpus)) is None or id(g) in on_ids]
    some_off = len(devs) < len(all_devs)

    def auto() -> str:
        if not devs:
            if say:
                say("Every graphics card is switched off for Phosphor (/gpu lists them), "
                    "so the model runs on the CPU.")
            return "cpu"
        if len(devs) == 1:
            if not some_off:
                return "auto"
            if say:
                say(f"Graphics card: {devs[0].name.replace('NVIDIA GeForce ', '')} (the "
                    "only one switched on).")
            return devs[0].id  # named, or llama-server would use the others too
        chosen, why = choose_auto(devs, need_mb, engine_running)
        if say and why:
            say("Graphics card: " + why + " (/gpu chooses another.)")
        return chosen

    if spec == "auto":
        return auto()
    want = spec[4:]
    if want == "all":
        # every card that is on, the fastest first: it takes the biggest share of the
        # layers, and the output
        pool = [d for d in devs if not (device_gpu(d, gpus) and device_gpu(d, gpus).integrated)]
        return ",".join(d.id for d in fastest_first(pool or devs)) if devs else auto()
    try:
        idx = int(want)
    except ValueError:
        return auto()
    gpu = next((g for g in gpus if g.index == idx), None)
    if gpu is not None and id(gpu) not in on_ids:
        if say:
            say(f"GPU {idx} ({gpu.short}) is switched off (/gpu on {idx} switches it back "
                "on), so Phosphor picks from the cards that are on.")
        return auto()
    d = match_device(all_devs, gpu, gpus) if gpu is not None else None
    if d is None:
        if say:
            say(f"llama-server can't see GPU {idx}"
                + (f" ({gpu.short})" if gpu is not None else "")
                + f"; it sees {', '.join(x.id + ' ' + x.name for x in all_devs)}. Using auto.")
        return auto()
    return d.id


def describe_device(spec: str, gpus: list) -> str:
    """'GPU 1: RTX 4060' for the picker and the STATS page."""
    if spec in ("", "auto"):
        return "auto (the fastest card; the others too only when the model doesn't fit)"
    if spec in ("cpu", "none"):
        return "CPU only"
    if spec == "gpu:all":
        return "all cards, split by layers, the fastest first"
    if spec.startswith("gpu:"):
        try:
            idx = int(spec[4:])
        except ValueError:
            return spec
        g = next((g for g in gpus if g.index == idx), None)
        return f"GPU {idx}: {g.short}" if g is not None else f"GPU {idx}"
    return spec


# ------------------------------------------------------------------ the folders

def folders(cfg: dict | None = None, extra: list | None = None) -> list[Path]:
    """Where Phosphor looks for .gguf files: [models] folders in config.toml (else
    ~/Phosphor/models), then folders added with ADD FOLDER or /folder add. Missing
    folders are listed too (the picker offers to create the default one)."""
    raw = ((cfg or {}).get("models", {}) or {}).get("folders") or []
    if isinstance(raw, str):
        raw = [raw]
    out: list[Path] = []
    for item in list(raw or [str(DEFAULT_FOLDER)]) + list(extra or []):
        p = Path(os.path.expanduser(str(item)))
        if p not in out:
            out.append(p)
    return out


FOLDER_README = """PHOSPHOR MODELS FOLDER
======================

Phosphor runs every .gguf file in this folder (and in folders below it) with its own
engine, llama.cpp. Nothing else needs to be installed.

HOW TO ADD A MODEL
  1. The easy way: in Phosphor's chat (CH2) type  /get  for a small free model
     picked for your machine.
  2. Already have models in LM Studio or Alpaca?  /import  shows them, and
     /import move  brings them here (/import undo puts them back). Or press
     MODEL, then IMPORT, and tick the ones you want.
  3. Downloaded one yourself? Drop the .gguf file here (or onto Phosphor's window).
     Phosphor notices it as soon as it has finished copying, says whether it can
     run it, and lists it under MODEL. Nothing to press.

WHERE TO FIND MORE
  huggingface.co: search for a model's name plus "GGUF". A model comes in several
  sizes ("quantizations"): Q4_K_M is the usual balance, Q8_0 is close to the
  original, Q3/Q2 are small and rough. Pick a file a little smaller than your
  graphics card's memory. In Phosphor, /decode NAME explains a file name and /fit
  says whether your models fit.

GOOD TO KNOW
  - A model split into parts (-00001-of-00003.gguf) needs every part, together.
  - An mmproj-*.gguf file next to a model is its "eyes" (vision); leave it there.
  - Subfolders are fine: LM Studio's publisher/model/ layout is kept on import.
  - Not every .gguf is a chat model: image models (Flux, Qwen-Image...) are GGUF
    files too, and Phosphor marks them. A model newer than Phosphor's llama.cpp is
    marked as well: /llama update fetches the newest llama.cpp.
  - Models are files you run: take them from publishers you trust.
  - Another folder (Downloads, a big drive): /folder add PATH.
"""

_README_0_7 = """PHOSPHOR MODELS FOLDER
======================

Phosphor runs every .gguf file in this folder (and in folders below it) with its own
engine, llama.cpp. Nothing else needs to be installed.

HOW TO ADD A MODEL
  1. The easy way: in Phosphor's chat (CH2) type  /get  for a small free model
     picked for your machine.
  2. Already have models in LM Studio or Alpaca?  /import  shows them, and
     /import move  brings them here (/import undo puts them back). Or press
     MODEL, then IMPORT, and tick the ones you want.
  3. Downloaded one yourself? Put the .gguf file here, then press RESCAN in the
     MODEL window (or type /folder scan).

WHERE TO FIND MORE
  huggingface.co: search for a model's name plus "GGUF". A model comes in several
  sizes ("quantizations"): Q4_K_M is the usual balance, Q8_0 is close to the
  original, Q3/Q2 are small and rough. Pick a file a little smaller than your
  graphics card's memory. In Phosphor, /decode NAME explains a file name and /fit
  says whether your models fit.

GOOD TO KNOW
  - A model split into parts (-00001-of-00003.gguf) needs every part, together.
  - An mmproj-*.gguf file next to a model is its "eyes" (vision); leave it there.
  - Subfolders are fine: LM Studio's publisher/model/ layout is kept on import.
  - Models are files you run: take them from publishers you trust.
  - Another folder (Downloads, a big drive): /folder add PATH.
"""

_OLD_READMES = ("Put .gguf model files in this folder and Phosphor will list them under",)


def ensure_default_folder() -> Path:
    """Create ~/Phosphor/models with its README (an old, unedited README is updated)."""
    DEFAULT_FOLDER.mkdir(parents=True, exist_ok=True)
    readme = DEFAULT_FOLDER / "README.txt"
    try:
        old = readme.read_text() if readme.exists() else ""
    except OSError:
        old = None
    if old is not None and (not old or old.startswith(_OLD_READMES) or old == _README_0_7):
        try:
            readme.write_text(FOLDER_README)
        except OSError:
            pass
    return DEFAULT_FOLDER


# ------------------------------------------------------------------ the command

def build_command(exe: str, model_path: str, port: int = DEFAULT_PORT, alias: str = "",
                  device: str = "auto", context: int = 0, threads: int = 0,
                  cpu_moe: int = 0, extra: list[str] | None = None,
                  split: str = "layer") -> list[str]:
    """The llama-server command line.

    device: 'auto' (every accelerator the build sees, layers split across them),
            'cpu' (no offloading), one id ('CUDA0'), or several ('CUDA0,CUDA1').
    context: 0 lets the model's own default stand (then --fit trims it to memory).
    cpu_moe: 0 = experts where llama.cpp puts them; N = the first N layers' experts
            in system RAM; -1 = all experts in system RAM (what Strata does).
    """
    cmd = [exe, "-m", model_path, "--host", "127.0.0.1", "--port", str(port),
           "--jinja", "--log-colors", "off", "-lv", "4", "--metrics", "--fit", "on"]
    if alias:
        cmd += ["-a", alias]
    if context > 0:
        cmd += ["-c", str(context)]
    if threads > 0:
        cmd += ["-t", str(threads)]
    if device == "cpu":
        cmd += ["--device", "none"]
    elif device and device != "auto":
        cmd += ["--device", device]
        if "," in device and split:
            cmd += ["-sm", split]
    elif split and split != "layer":
        cmd += ["-sm", split]
    if cpu_moe < 0:
        cmd.append("--cpu-moe")
    elif cpu_moe > 0:
        cmd += ["--n-cpu-moe", str(cpu_moe)]
    cmd += list(extra or [])
    return cmd


def shell_line(cmd: list[str]) -> str:
    import shlex
    return " ".join(shlex.quote(c) for c in cmd)


# ------------------------------------------------------------------ the server's log

_BUF = re.compile(r"(\S+)\s+model buffer size\s*=\s*([\d.]+)\s*MiB")
_KV = re.compile(r"(\S+)\s+KV buffer size\s*=\s*([\d.]+)\s*MiB")
_COMPUTE = re.compile(r"(\S+)\s+compute buffer size\s*=\s*([\d.]+)\s*MiB")
_OFFLOAD = re.compile(r"offloaded (\d+)/(\d+) layers to GPU")
_ASSIGNED = re.compile(r"layer\s+(\d+) assigned to device ([A-Za-z0-9_]+)")
_INFO = re.compile(r"print_info:\s+(n_layer|n_expert|n_expert_used|n_ctx_train)\s*=\s*(\d+)")
_PARAMS = re.compile(r"print_info:\s+model params\s*=\s*([\d.]+)\s*([KMBT]?)")
_FILESIZE = re.compile(r"print_info:\s+file size\s*=\s*([\d.]+)\s*(MiB|GiB)")
_FTYPE = re.compile(r"print_info:\s+file type\s*=\s*(\S+)")
_ARCH = re.compile(r"print_info:\s+arch\s*=\s*(\S+)")
_CTX = re.compile(r"n_ctx\s*=\s*(\d+)")
_ERROR = re.compile(r"(error|failed to|cannot|unable to|out of memory)", re.I)
_LOADING = re.compile(r"loading model tensors")
_MUL = {"": 1, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}


# llama.cpp's own follow-ups to a failed load: true, but they never say why
_GENERIC = re.compile(r"exiting due to|failed to load model|load_model: failed|"
                      r"llama_model_load_from_file|error loading model$|"
                      r"main: exiting|init: failed to initialize", re.I)
_STAMP = re.compile(r"^\s*[\d.]+\s+[EWI]\s+")


_OOM = re.compile(r"out of memory|cudaMalloc failed|unable to allocate|failed to allocate|"
                  r"ErrorOutOfDeviceMemory|hipMalloc failed", re.I)


def out_of_memory(error: str) -> bool:
    """Did a load fail for want of graphics memory?"""
    return bool(_OOM.search(error or ""))


def _meaning(reason: str) -> str:
    """What a few of llama.cpp's load errors mean, in words."""
    m = re.search(r"unknown pre-tokenizer type: '([^']+)'", reason)
    if m:
        return (f". This llama.cpp doesn't know the model's tokenizer ('{m.group(1)}'): the "
                "model is newer than the build. /llama update, or /llama use with a newer "
                "build number, fixes it")
    m = re.search(r"tensor '([^']+)' not found", reason)
    if m:
        return (f". The file lacks a piece every copy of this model has ({m.group(1)}): it "
                "was made wrong or cut short. A newer llama.cpp won't help; get it again, or "
                "another upload of the same model")
    if re.search(r"unknown model architecture", reason):
        return ". The model is newer than this llama.cpp: /llama update"
    return ""


def pick_error(errors: list[str]) -> str:
    """The error line that says why a load failed. llama.cpp prints the reason first
    ("llama_model_load: error loading model: missing tensor 'blk.0.attn_k.weight'") and
    then two or three generic lines ("failed to load model, '/path'"); the generic ones
    were what Phosphor used to show."""
    clean = [_STAMP.sub("", e).strip() for e in errors]
    for e in clean:
        if "error loading model:" in e:
            reason = e.split("error loading model:", 1)[1].strip()
            if reason:
                return "llama.cpp could not load it: " + reason + _meaning(reason)
    real = [e for e in clean if e and not _GENERIC.search(e)]
    if real:
        return real[0]
    return clean[-1] if clean else ""


@dataclass
class LoadReport:
    """What the server said while loading: where the bytes went."""
    model_buffers_mb: dict[str, float] = field(default_factory=dict)  # device -> MiB
    kv_buffers_mb: dict[str, float] = field(default_factory=dict)
    compute_buffers_mb: dict[str, float] = field(default_factory=dict)
    layers_offloaded: int = 0
    layers_total: int = 0
    layer_devices: dict[int, str] = field(default_factory=dict)  # only at debug verbosity
    n_layer: int = 0
    n_expert: int = 0
    n_expert_used: int = 0
    n_ctx_train: int = 0
    n_ctx: int = 0
    params: float = 0.0
    file_size_mb: float = 0.0
    file_type: str = ""
    arch: str = ""
    errors: list[str] = field(default_factory=list)
    ready: bool = False

    @staticmethod
    def in_ram(name: str) -> bool:
        """A buffer in system RAM: CPU, CPU_Mapped, CPU_REPACK, AMX, and CUDA_Host (pinned
        system memory the card reads over the bus: still RAM, not the card's own)."""
        return name.startswith("CPU") or name == "AMX" or "Host" in name

    @property
    def gpu_mb(self) -> float:
        return sum(v for k, v in self.model_buffers_mb.items() if not self.in_ram(k))

    @property
    def cpu_mb(self) -> float:
        return sum(v for k, v in self.model_buffers_mb.items() if self.in_ram(k))

    def devices(self) -> list[str]:
        return [k for k in self.model_buffers_mb if not self.in_ram(k)]

    def per_device(self) -> list[tuple[str, float]]:
        """(device, MB) for each card, the one holding most first."""
        return sorted(((k, v) for k, v in self.model_buffers_mb.items()
                       if not self.in_ram(k)), key=lambda kv: -kv[1])

    def feed(self, line: str) -> None:
        if _LOADING.search(line):
            # llama-server loads twice when --fit measures first: keep the last pass
            self.model_buffers_mb.clear()
            self.kv_buffers_mb.clear()
            self.compute_buffers_mb.clear()
            self.layer_devices.clear()
        m = _BUF.search(line)
        if m:
            self.model_buffers_mb[m.group(1)] = self.model_buffers_mb.get(m.group(1), 0.0) \
                + float(m.group(2))
            return
        m = _KV.search(line)
        if m:
            self.kv_buffers_mb[m.group(1)] = self.kv_buffers_mb.get(m.group(1), 0.0) \
                + float(m.group(2))
            return
        m = _COMPUTE.search(line)
        if m:
            self.compute_buffers_mb[m.group(1)] = float(m.group(2))
            return
        m = _OFFLOAD.search(line)
        if m:
            self.layers_offloaded, self.layers_total = int(m.group(1)), int(m.group(2))
            return
        m = _ASSIGNED.search(line)
        if m:
            self.layer_devices[int(m.group(1))] = m.group(2)
            return
        m = _INFO.search(line)
        if m:
            setattr(self, m.group(1), int(m.group(2)))
            return
        m = _PARAMS.search(line)
        if m:
            self.params = float(m.group(1)) * _MUL.get(m.group(2), 1)
            return
        m = _FILESIZE.search(line)
        if m:
            self.file_size_mb = float(m.group(1)) * (1024 if m.group(2) == "GiB" else 1)
            return
        m = _FTYPE.search(line)
        if m:
            self.file_type = m.group(1)
            return
        m = _ARCH.search(line)
        if m:
            self.arch = m.group(1)
            return
        if "model loaded" in line or "server is listening" in line:
            self.ready = True
            return
        m = _CTX.search(line)
        if m and "n_ctx_slot" not in line and "n_ctx_train" not in line \
                and "n_ctx_seq" not in line:
            self.n_ctx = int(m.group(1))
        if _ERROR.search(line) and " E " in line[:40]:
            self.errors.append(line.strip())


# ------------------------------------------------------------------ running it

class Server:
    """One llama-server under Phosphor's control. Its log is kept in memory; the
    load report fills in as it reads the model."""

    def __init__(self, cmd: list[str], port: int = DEFAULT_PORT) -> None:
        self.cmd = cmd
        self.port = port
        self.url = f"http://127.0.0.1:{port}"
        self.proc: subprocess.Popen | None = None
        self.lines: list[str] = []
        self.stopped = False  # Phosphor stopped it (not a failure of the model or build)
        self.report = LoadReport()
        self.started = 0.0
        self.exit_code: int | None = None
        self._lock = threading.Lock()
        self.on_line = None  # optional callback(str) for the CRT
        self._notes: list[str] = []  # Phosphor's own lines, shown before the engine's first

    def start(self) -> None:
        env = dict(os.environ)
        exe_dir = str(Path(self.cmd[0]).resolve().parent)
        # its own libraries beside it: LD_LIBRARY_PATH on Linux; Windows looks beside the
        # .exe by itself
        if not oscompat.WINDOWS:
            env["LD_LIBRARY_PATH"] = exe_dir + os.pathsep + env.get("LD_LIBRARY_PATH", "")
            if backend_of(self.cmd[0]) == "rocm":
                # cards whose chip rocBLAS has no kernels for run on their family's (0.19.2)
                from . import rocm
                extra = rocm.launch_env(env)
                env.update(extra)
                for k, v in extra.items():
                    self._notes.append(f"[phosphor] {k}={v}: this AMD card's chip has no "
                                       "rocBLAS kernels of its own, so it uses its family's")
        self.proc = subprocess.Popen(self.cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, text=True, errors="replace",
                                     env=env, bufsize=1, **oscompat.own_group())
        self.started = time.monotonic()
        _write_pidfile(self.proc.pid, self.port, self.cmd[0])
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        assert self.proc is not None and self.proc.stdout is not None
        for line in self.proc.stdout:
            line = line.rstrip("\n")
            # Phosphor's notes (the ROCm override) go out with the engine's first line, by
            # which time the window is listening; they stay in the log after that
            notes, self._notes = self._notes, []
            for note in notes:
                with self._lock:
                    self.lines.append(note)
                if self.on_line is not None:
                    try:
                        self.on_line(note)
                    except Exception:
                        pass
            with self._lock:
                self.lines.append(line)
                if len(self.lines) > LOG_LINES:
                    del self.lines[: len(self.lines) - LOG_LINES]
                self.report.feed(line)
            if self.on_line is not None:
                try:
                    self.on_line(line)
                except Exception:
                    pass
        self.exit_code = self.proc.wait()

    @property
    def crashed(self) -> bool:
        """It was killed by a signal it didn't ask for (a segfault, an abort), not stopped
        by Phosphor and not exited with an error of its own."""
        code = self.proc.poll() if self.proc is not None else self.exit_code
        return oscompat.crashed(code)

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def log_text(self) -> str:
        with self._lock:
            return "\n".join(self.lines)

    def health(self, timeout: float = 2.0) -> bool:
        try:
            with net.urlopen(f"{self.url}/health", timeout=timeout) as r:
                return r.status == 200
        except urllib.error.HTTPError:
            return False  # 503 while loading
        except (OSError, ValueError):
            return False

    def wait_ready(self, timeout: float = 900.0, say=None, cancel=None) -> bool:
        """Until /health answers, the process dies, the time is up, or `cancel` is set."""
        end = time.monotonic() + timeout
        told = time.monotonic()
        while time.monotonic() < end:
            if cancel is not None and cancel.is_set():
                return False
            if not self.running:
                return False
            if self.health():
                self.report.ready = True
                return True
            now = time.monotonic()
            if say is not None and now - told > 15:
                told = now
                mb = self.report.gpu_mb + self.report.cpu_mb
                say(f"Still loading{f' ({mb / 1024:.1f} GB placed so far)' if mb else ''}...")
            time.sleep(0.5)
        return False

    def last_error(self) -> str:
        with self._lock:
            best = pick_error(self.report.errors)
            if best:
                return best
            tail = [ln for ln in self.lines[-8:] if ln.strip()]
        code = self.proc.poll() if self.proc is not None else self.exit_code
        if self.stopped or oscompat.stopped_by_us(code):
            # Phosphor (an engine update, another load, UNLOAD, closing) or someone with
            # `kill` stopped it: that says nothing about the build or the model
            return ("llama-server was stopped before it finished loading (by Phosphor: "
                    "another load, an engine update, UNLOAD or closing; or by a kill). "
                    "Nothing is wrong with the model: load it again")
        if code is not None and code != 0 and not self.report.ready:
            how = (f"was killed by signal {-code}" if code < 0 else f"exited with code {code}")
            last = tail[-1].strip()[:90] if tail else "nothing"
            # no error line at all means it fell over rather than failed: say so, and where
            return (f"llama-server {how} without saying why (its last line: {last}). "
                    "That usually means this llama.cpp build can't run this model; "
                    "/copy log copies the full log")
        return tail[-1] if tail else f"llama-server exited with code {self.exit_code}"

    def stop(self, timeout: float = 10.0) -> None:
        if self.proc is None:
            return
        if self.proc.poll() is None:
            self.stopped = True  # only a server still running is stopped by us
            if not oscompat.stop_group(self.proc.pid):
                return
            end = time.monotonic() + timeout
            while self.proc.poll() is None and time.monotonic() < end:
                time.sleep(0.1)
            if self.proc.poll() is None:
                oscompat.stop_group(self.proc.pid, hard=True)
        self.exit_code = self.proc.poll()
        _clear_pidfile(self.proc.pid)


# ---- a llama-server outliving Phosphor
# llama-server runs in its own session (so Ctrl+C in a terminal doesn't take it down
# mid-answer). The flip side: if Phosphor is killed or crashes, the server keeps running
# and keeps the model in graphics memory. So Phosphor notes which server it started, and
# the next Phosphor stops one left behind by a Phosphor that is gone.
def _pidfile() -> Path:
    return DATA_DIR / "llama-server.pid"


def _write_pidfile(pid: int, port: int, exe: str) -> None:
    statefile.save_json(_pidfile(), {"pid": pid, "owner": os.getpid(), "port": port,
                                     "exe": str(exe)})


def _clear_pidfile(pid: int) -> None:
    import json
    try:
        if json.loads(_pidfile().read_text()).get("pid") == pid:
            _pidfile().unlink()
    except (OSError, ValueError, AttributeError):
        pass


def _alive(pid: int) -> bool:
    return oscompat.alive(pid)


def reap_leftover() -> str:
    """Stop a llama-server that an earlier Phosphor started and left behind. Returns what
    was done ('' when nothing). Never touches a server whose Phosphor is still running,
    or a process that isn't llama-server (the pid may have been reused)."""
    import json
    try:
        info = json.loads(_pidfile().read_text())
        pid, owner = int(info["pid"]), int(info.get("owner", 0))
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    if owner and _alive(owner):
        return ""  # a Phosphor that is running (this one, or another) owns it
    names = [Path(c).name for c in oscompat.command_line(pid)[:2]]
    if not any("llama-server" in n for n in names):
        try:
            _pidfile().unlink()
        except OSError:
            pass
        return ""
    if not oscompat.stop_group(pid):
        return ""
    for _ in range(50):
        if not _alive(pid):
            break
        time.sleep(0.1)
    else:
        oscompat.stop_group(pid, hard=True)
    try:
        _pidfile().unlink()
    except OSError:
        pass
    return (f"Stopped a llama-server (port {info.get('port', '?')}) that an earlier Phosphor "
            "left running: it was still holding its model in graphics memory.")


current: Server | None = None
last_failed: Server | None = None  # the last server that did not come up, for /copy log
_current_lock = threading.Lock()


def stop_current() -> bool:
    """Stop the llama-server Phosphor started, if any. Returns whether there was one."""
    global current
    with _current_lock:
        srv, current = current, None
    if srv is None:
        return False
    srv.stop()
    return True


def start(cmd: list[str], port: int, say=None, timeout: float = 900.0,
          on_line=None, cancel=None) -> Server | None:
    """Stop any server Phosphor runs, start this one, wait until it answers.
    Returns the Server, or None (with the reason said) when it could not start."""
    global current, last_failed
    last_failed = None  # only ever this attempt's server, never an older one
    stop_current()
    srv = Server(cmd, port)
    srv.on_line = on_line
    try:
        srv.start()
    except OSError as exc:
        if say:
            say(f"Could not start llama-server: {exc}")
        return None
    with _current_lock:
        current = srv
    if not srv.wait_ready(timeout, say=say, cancel=cancel):
        cancelled = cancel is not None and cancel.is_set()
        why = srv.last_error()
        last_failed = srv  # so /copy log still works after the server is gone
        srv.stop()
        with _current_lock:
            if current is srv:
                current = None
        if say:
            say("Load cancelled." if cancelled else f"llama-server did not come up: {why}")
        return None
    return srv


def free_port(preferred: int = DEFAULT_PORT) -> int:
    import socket
    for port in range(preferred, preferred + 20):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return preferred


def props(url: str, timeout: float = 3.0) -> dict | None:
    """GET /props: the loaded model's path, context size and build info."""
    try:
        import json
        with net.urlopen(f"{url.rstrip('/')}/props", timeout=timeout) as r:
            data = json.load(r)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, urllib.error.URLError):
        return None
