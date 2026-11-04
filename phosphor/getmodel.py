"""Starter models: a short list of small, permissively licensed .gguf files that
Phosphor can fetch into your models folder, so a first conversation needs nothing
but this app and llama-server.

Every entry says who publishes it and under what license; the download goes
straight to Hugging Face over HTTPS and nothing else is sent. Models are files you
run: only add publishers you trust to this list.
"""

from __future__ import annotations

import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

HF = "https://huggingface.co"


@dataclass(frozen=True)
class Starter:
    key: str
    title: str
    repo: str  # Hugging Face repo
    filename: str
    size_mb: int  # roughly, for the fit check and progress
    license: str
    note: str
    params_b: float
    tier: str  # starter | mid

    @property
    def url(self) -> str:
        return f"{HF}/{self.repo}/resolve/main/{self.filename}"

    @property
    def page(self) -> str:
        return f"{HF}/{self.repo}"


STARTERS: list[Starter] = [
    Starter("qwen3-0.6b", "Qwen3 0.6B (Q8_0)", "Qwen/Qwen3-0.6B-GGUF", "Qwen3-0.6B-Q8_0.gguf",
            639, "Apache-2.0", "the smallest sensible chat model: runs on anything, even an "
            "iGPU or a plain CPU, and thinks before answering", 0.6, "starter"),
    Starter("qwen3-1.7b", "Qwen3 1.7B (Q8_0)", "Qwen/Qwen3-1.7B-GGUF", "Qwen3-1.7B-Q8_0.gguf",
            1830, "Apache-2.0", "noticeably smarter than 0.6B, still fits a 4 GB card",
            1.7, "starter"),
    Starter("avalon-2b", "Avalon 2B (Q4_K_M)", "nuroai/Avalon-2B-GGUF", "avalon-2b-q4km.gguf",
            1560, "Apache-2.0", "Nuro AI's small self-reflective model built on Qwen 3.5 2B; "
            "it may emit [Retrieval] markers, which Phosphor shows as they come",
            1.9, "starter"),
]


def by_key(key: str) -> Starter | None:
    key = key.lower().strip()
    for s in STARTERS:
        if s.key == key or s.filename.lower() == key:
            return s
    return None


def pick_for(ram_gb: float, vram_gb: float) -> Starter:
    """The starter that suits this machine: the biggest one that fits comfortably."""
    room = max(vram_gb, 0) * 1024 if vram_gb >= 3 else max(2, ram_gb * 0.25) * 1024
    fits = [s for s in STARTERS if s.size_mb * 1.6 <= room]
    return max(fits, key=lambda s: s.size_mb) if fits else STARTERS[0]


def download(starter: Starter, folder: Path, progress: Callable[[int, int], None] | None = None,
             timeout: float = 60.0) -> Path:
    """Fetch the file into `folder`, resuming a partial download. Returns the path.
    Raises OSError (network, disk) with a readable message."""
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / starter.filename
    part = dest.with_suffix(dest.suffix + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = {"User-Agent": "Phosphor (local AI front-end)"}
    if have:
        headers["Range"] = f"bytes={have}-"
    req = urllib.request.Request(starter.url, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code == 416 and have:  # the part is already complete
            part.replace(dest)
            return dest
        raise OSError(f"Hugging Face answered HTTP {exc.code} for {starter.filename}") from exc
    except urllib.error.URLError as exc:
        raise OSError(f"could not reach Hugging Face: {exc.reason}") from exc
    with resp:
        if resp.status == 200 and have:  # the server ignored the range: start over
            have = 0
        total = int(resp.headers.get("Content-Length") or 0) + (have if resp.status == 206 else 0)
        mode = "ab" if (have and resp.status == 206) else "wb"
        done = have if mode == "ab" else 0
        last = 0.0
        with open(part, mode) as fh:
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                now = time.monotonic()
                if progress is not None and (now - last > 0.5 or done == total):
                    last = now
                    progress(done, total)
    if dest.exists():
        os.remove(dest)
    part.replace(dest)
    return dest


def describe(s: Starter) -> str:
    note = s.note[:1].upper() + s.note[1:]
    return f"{s.title}: {s.size_mb / 1024:.1f} GB, {s.license}, from {s.repo}. {note}."
