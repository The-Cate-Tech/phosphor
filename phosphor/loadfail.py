# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Models that failed to load, remembered per llama.cpp build.

Some .gguf files can't run on a given llama.cpp release (a newer architecture, or a
file made for another engine); some crash llama-server outright. Without a memory you
only find out by trying again. This keeps one line per file: which build it failed on,
whether it crashed, and why. The mark is shown only while the same build and the same
file are in place: a new llama.cpp, or a replaced file, gets a fresh chance. A load
that works clears it.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path

from .config import DATA_DIR

PATH = DATA_DIR / "load-failures.json"
_lock = threading.Lock()


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, data: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True))
        os.replace(tmp, path)
    except OSError:
        pass


def _size(model: str) -> int:
    """The model's size, every piece of a split model counted: a piece that arrives later
    makes it a different model, worth trying again."""
    import re
    try:
        m = re.search(r"-(\d{5})-of-(\d{5})\.gguf$", model, re.I)
        if not m:
            return os.path.getsize(model)
        stem, total = model[:m.start()], int(m.group(2))
        return sum(os.path.getsize(f"{stem}-{i:05d}-of-{total:05d}.gguf")
                   for i in range(1, total + 1)
                   if os.path.exists(f"{stem}-{i:05d}-of-{total:05d}.gguf"))
    except OSError:
        return -1


def _key(model: str) -> str:
    return str(Path(model).expanduser().resolve())


def record(model: str, build: str, why: str, crashed: bool, path: Path | None = None) -> None:
    path = path or PATH
    with _lock:
        data = _read(path)
        data[_key(model)] = {"build": build or "?", "crashed": bool(crashed),
                             "why": (why or "")[:300], "size": _size(model),
                             "when": datetime.now().strftime("%Y-%m-%d %H:%M")}
        _write(path, data)


def clear(model: str, path: Path | None = None) -> None:
    path = path or PATH
    with _lock:
        data = _read(path)
        if data.pop(_key(model), None) is not None:
            _write(path, data)


def get(model: str, build: str, path: Path | None = None) -> dict | None:
    """The failure on this build for this exact file, or None."""
    if not model:
        return None
    entry = _read(path or PATH).get(_key(model))
    if not entry:
        return None
    if entry.get("build") != (build or "?") or entry.get("size") != _size(model):
        return None  # a new llama.cpp or a different file: worth trying again
    if "killed by signal 15" in entry.get("why", "") or "killed by signal 9" in entry.get("why", ""):
        return None  # before 0.14.0 a load Phosphor stopped itself was taken for a failure
    return entry


def label(entry: dict) -> str:
    """'crashed on b12017' or 'failed on b12017'."""
    return ("crashed" if entry.get("crashed") else "failed") + f" on {entry.get('build', '?')}"
