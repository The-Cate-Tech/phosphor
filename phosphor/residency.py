# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Which parts of a model are in memory, and which would be read from the drive.

llama.cpp maps the model file into memory (mmap): the parts it keeps for the processor
(layers or experts in "system RAM") are pages of the file that Linux keeps in its page
cache. When the model is bigger than the RAM there is to spare, some of those pages
aren't in memory: each time a token needs them, they are read from the drive again.
On an SSD that costs milliseconds; on a hard disk, seconds.

Two measurements, both free of side effects:

  in memory      mincore() asks Linux which pages of the file are in the page cache,
                 without reading any of them. Done per layer, from where each tensor
                 sits in the file (gguf_info.layer_ranges): "layer 41's experts:
                 3.1 of 4.0 GB on the drive".
  read so far    /proc/<pid>/io read_bytes: what llama-server has really read from
                 storage (page-cache hits don't count). The difference across an
                 answer is how much of it came off the drive.

Linux only. Anything that can't be measured is None: the screens then fall back to the
estimate in placement.py and say so.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import mmap
import os
import threading
import time
from dataclasses import dataclass, field

from . import oscompat
from .oscompat import LINUX  # page residency and /proc are Linux's; elsewhere: unknown

PAGE = mmap.PAGESIZE
_PROT_READ, _MAP_SHARED = 0x1, 0x01
_libc = None
_lock = threading.Lock()


def _c():
    global _libc
    if _libc is None:
        lib = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
        lib.mmap.restype = ctypes.c_void_p
        lib.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_long]
        lib.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        lib.mincore.argtypes = [ctypes.c_void_p, ctypes.c_size_t,
                                ctypes.POINTER(ctypes.c_ubyte)]
        _libc = lib
    return _libc


def resident_in(path: str, ranges: list[tuple[int, int]]) -> list[int] | None:
    """For each (start, length) in the file: how many of its bytes are in the page cache.
    None when it can't be told (not Linux, file gone). Reads nothing from the drive."""
    if not LINUX:
        return None
    try:
        lib = _c()
        fd = os.open(path, os.O_RDONLY)
    except (OSError, AttributeError):
        return None
    try:
        size = os.fstat(fd).st_size
        if size <= 0:
            return None
        addr = lib.mmap(None, size, _PROT_READ, _MAP_SHARED, fd, 0)
        if addr in (None, ctypes.c_void_p(-1).value):
            return None
        try:
            out = []
            for start, length in ranges:
                if length <= 0 or start >= size:
                    out.append(0)
                    continue
                first = start // PAGE * PAGE
                end = min(size, start + length)
                n_pages = (end - first + PAGE - 1) // PAGE
                vec = (ctypes.c_ubyte * n_pages)()
                if lib.mincore(ctypes.c_void_p(addr + first), end - first, vec) != 0:
                    return None
                # count in C, not page by page in Python: a 100 GB model is 25 million
                # pages, and a Python loop that long would hold up the window
                raw = bytes(vec)
                held = n_pages - raw.count(0) if raw.count(0) + raw.count(1) == n_pages \
                    else sum(1 for b in raw if b & 1)
                out.append(min(length, held * PAGE))
            return out
        finally:
            lib.munmap(ctypes.c_void_p(addr), size)
    finally:
        os.close(fd)


@dataclass
class LayerResidency:
    index: int
    total: int = 0  # the layer's bytes in the file
    in_memory: int = 0  # of those, in the page cache now
    expert_total: int = 0
    expert_in_memory: int = 0

    @property
    def on_drive(self) -> int:
        return max(0, self.total - self.in_memory)

    @property
    def expert_on_drive(self) -> int:
        return max(0, self.expert_total - self.expert_in_memory)


@dataclass
class Residency:
    layers: dict[int, LayerResidency] = field(default_factory=dict)
    when: float = 0.0
    seconds: float = 0.0  # how long the measurement took


def measure(layer_ranges: dict, only: set[int] | None = None) -> Residency | None:
    """Page-cache residency of each layer (only those in `only`, when given: the layers
    whose bytes the processor reads; a card's layers are copied to the card and their
    file pages don't matter)."""
    if not LINUX:
        return None
    t0 = time.monotonic()
    by_file: dict[str, list[tuple[int, int, int, bool]]] = {}
    for layer, rows in layer_ranges.items():
        if only is not None and layer not in only:
            continue
        for path, start, length, expert in rows:
            by_file.setdefault(path, []).append((layer, start, length, expert))
    res = Residency(when=time.time())
    with _lock:
        for path, rows in by_file.items():
            got = resident_in(path, [(s, n) for _, s, n, _ in rows])
            if got is None:
                return None
            for (layer, _s, n, expert), held in zip(rows, got):
                lr = res.layers.setdefault(layer, LayerResidency(layer))
                lr.total += n
                lr.in_memory += held
                if expert:
                    lr.expert_total += n
                    lr.expert_in_memory += held
    res.seconds = time.monotonic() - t0
    return res


def read_bytes(pid: int | None) -> int | None:
    """What process `pid` has read from storage so far (page-cache hits not counted)."""
    if not LINUX:
        return None
    if not pid:
        return None
    try:
        with open(f"/proc/{pid}/io") as fh:
            for line in fh:
                if line.startswith("read_bytes:"):
                    return int(line.split()[1])
    except (OSError, ValueError):
        return None
    return None


# ------------------------------------------------------------------ other engines
# LM Studio, Strata or any other engine runs the model in its own process. Phosphor
# didn't start it, so it finds it: the process of yours that has the model file mapped
# into memory, or failing that, open. Only your own processes are looked at (Linux lets
# no one read another user's /proc/<pid>/maps or fd anyway).


@dataclass
class EngineUse:
    pid: int
    name: str  # the process's own name (/proc/<pid>/comm)
    mapped: bool  # the file is memory-mapped: the page cache says what is in memory
    opened: bool  # the file is open: what it reads can still be counted


def _comm(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/comm") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _maps_file(pid: int, path: str) -> bool:
    try:
        with open(f"/proc/{pid}/maps", errors="replace") as fh:
            for line in fh:
                # "start-end perms offset dev inode      /path/to/file"
                if line.rstrip("\n").endswith(path):
                    return True
    except OSError:
        pass
    return False


def _opens_file(pid: int, path: str) -> bool:
    fd_dir = f"/proc/{pid}/fd"
    try:
        for fd in os.listdir(fd_dir):
            try:
                if os.readlink(f"{fd_dir}/{fd}") == path:
                    return True
            except OSError:
                continue
    except OSError:
        pass
    return False


def uses(pid: int, path: str) -> EngineUse | None:
    """How process `pid` uses `path` now, or None if it doesn't (or is gone)."""
    path = os.path.realpath(path)
    mapped = _maps_file(pid, path)
    opened = mapped or _opens_file(pid, path)
    if not opened:
        return None
    return EngineUse(pid, _comm(pid), mapped, True)


def find_engine(path: str) -> EngineUse | None:
    """The process of yours (not Phosphor itself) that has the model file `path` mapped
    into memory, or else open. Reads /proc only; touches neither the file nor the drive.
    Several: the mapping one wins, then the one that has read the most."""
    if not LINUX:
        return None
    if not path:
        return None
    path = os.path.realpath(path)
    me, uid = os.getpid(), oscompat.uid()
    found: list[EngineUse] = []
    try:
        pids = [int(p) for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return None
    for pid in pids:
        if pid == me:
            continue
        try:
            if os.stat(f"/proc/{pid}").st_uid != uid:
                continue
        except OSError:
            continue
        use = uses(pid, path)
        if use is not None:
            found.append(use)
    if not found:
        return None
    found.sort(key=lambda u: (not u.mapped, -(read_bytes(u.pid) or 0)))
    return found[0]


def summary(res: Residency | None) -> tuple[int, int, list[tuple[int, int]]]:
    """(bytes of the layers, bytes of them not in memory, [(layer, bytes not in memory)]
    worst first) for a whole-file measurement."""
    if res is None:
        return 0, 0, []
    total = sum(lr.total for lr in res.layers.values())
    out = [(i, lr.on_drive) for i, lr in res.layers.items() if lr.on_drive]
    out.sort(key=lambda kv: -kv[1])
    return total, sum(b for _, b in out), out
