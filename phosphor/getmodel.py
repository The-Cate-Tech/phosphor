# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Starter models: a short list of small, permissively licensed .gguf files that
Phosphor can fetch into your models folder, so a first conversation needs nothing
but this app and llama-server.

Every entry says who publishes it and under what license; the download goes
straight to Hugging Face over HTTPS and nothing else is sent. Models are files you
run: only add publishers you trust to this list.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

HF = "https://huggingface.co"
from . import statefile
from . import USER_AGENT  # noqa: E402  (the one plain User-Agent)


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


def by_key(key: str):
    """A starter, or a catalog entry (catalog.py), by key or file name."""
    from . import catalog
    key = key.lower().strip()
    for s in list(STARTERS) + list(catalog.ENTRIES):
        if s.key == key or s.filename.lower() == key:
            return s
    return None


def pick_for(ram_gb: float, vram_gb: float) -> Starter:
    """The starter that suits this machine: the biggest one that fits comfortably."""
    room = max(vram_gb, 0) * 1024 if vram_gb >= 3 else max(2, ram_gb * 0.25) * 1024
    fits = [s for s in STARTERS if s.size_mb * 1.6 <= room]
    return max(fits, key=lambda s: s.size_mb) if fits else STARTERS[0]


def download(starter, folder: Path, progress: Callable[[int, int], None] | None = None,
             timeout: float = 60.0, cancel=None, verify: bool = True,
             report: dict | None = None, local_name: str | None = None,
             require: bool = False) -> Path:
    """Fetch the file into `folder`, resuming a partial download, and check it against
    Hugging Face's SHA-256 as it arrives. Returns the path; `report` (if given) gets
    sha256 and verified. Raises OSError (network, disk, a checksum that doesn't match)
    with a readable message. Works for starters, catalog entries and voice files alike
    (`local_name` saves under another name than the repo's). A small file Hugging Face
    keeps in git rather than LFS has no SHA-256 there: its git object id is checked
    instead. When the checksum can't be fetched it is asked for again at the end, and if
    that fails too the file isn't used: the part is kept, so trying again only checks it
    (0.19.3). `require` also refuses a file Hugging Face publishes no checksum for (voices
    and picture parts, which all have one)."""
    import hashlib

    from . import sums
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / (local_name or starter.filename)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    expected, lookup = None, None

    def ask() -> str | None:
        return (sums.remote_sha256(starter.repo, starter.filename, timeout=timeout)
                or sums.remote_git_oid(starter.repo, starter.filename, timeout=timeout))

    if verify:
        try:
            expected = ask()
        except OSError:
            lookup = ask  # the download itself will say what's wrong; _finish asks again
    have = part.stat().st_size if part.exists() else 0
    h = hashlib.sha256()
    headers = {"User-Agent": USER_AGENT}
    if have:
        headers["Range"] = f"bytes={have}-"
    req = urllib.request.Request(starter.url, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code == 416 and have:  # the part is already complete
            return _finish(starter, part, dest, _hash_part(part, h), expected, report,
                           lookup, require)
        from . import sums
        later = sums.cant_say(exc.code)  # "too many requests": said as that, with what to do
        raise OSError(f"{later} ({starter.filename}; what has arrived is kept)" if later else
                      f"Hugging Face answered HTTP {exc.code} for {starter.filename}") from exc
    except urllib.error.URLError as exc:
        raise OSError(f"could not reach Hugging Face: {exc.reason}") from exc
    with resp:
        if resp.status == 200 and have:  # the server ignored the range: start over
            have = 0
        total = int(resp.headers.get("Content-Length") or 0) + (have if resp.status == 206 else 0)
        mode = "ab" if (have and resp.status == 206) else "wb"
        if mode == "ab":
            _hash_part(part, h)
        done = have if mode == "ab" else 0
        last = 0.0
        with open(part, mode) as fh:
            while True:
                if cancel is not None and cancel.is_set():
                    raise OSError("stopped (the part is kept: run it again to resume)")
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                fh.write(chunk)
                h.update(chunk)
                done += len(chunk)
                now = time.monotonic()
                if progress is not None and (now - last > 0.5 or done == total):
                    last = now
                    progress(done, total)
    return _finish(starter, part, dest, h, expected, report, lookup, require)


def _hash_part(part: Path, h):
    with open(part, "rb") as f:
        for block in iter(lambda: f.read(4 << 20), b""):
            h.update(block)
    return h


def _finish(starter, part: Path, dest: Path, h, expected: str | None,
            report: dict | None, lookup=None, require: bool = False) -> Path:
    from . import sums
    name = Path(starter.filename).name
    if lookup is not None:  # the checksum couldn't be fetched before the download
        try:
            expected = lookup()
        except OSError as exc:
            raise OSError(f"{name} is downloaded, but its checksum couldn't be fetched from "
                          f"Hugging Face ({exc}), so it isn't used yet. Try again: the "
                          "download is kept and only needs checking") from exc
    if require and not expected:
        raise OSError(f"Hugging Face publishes no checksum for {name}, so it can't be "
                      "checked and isn't used")
    sha = h.hexdigest()
    got = sha
    if expected and expected.startswith("git:"):
        got = "git:" + sums.git_oid(part)  # a small git-kept file: its blob id
    if expected and got != expected:
        part.unlink(missing_ok=True)  # never resume from a damaged part
        raise OSError(f"{Path(starter.filename).name} arrived damaged: its checksum doesn't "
                      "match Hugging Face's, so it was deleted. Try again")
    # onto the disk first, then given its name in one step: after a power cut the file is
    # either the checked download or not there, never a model that only looks complete
    statefile.sync_file(part)
    part.replace(dest)
    statefile.sync_folder(dest.parent)
    sums.record(dest, sha, {"repo": starter.repo, "file": starter.filename,
                            "source": "huggingface", "verified": bool(expected)})
    if report is not None:
        report.update(sha256=sha, verified=bool(expected))
    return dest


def check_text(report: dict) -> str:
    """What was checked about a finished download, in words."""
    return ("its checksum matches Hugging Face's" if report.get("verified") else
            "NOT checked: Hugging Face publishes no checksum for it")


def describe(s: Starter) -> str:
    note = s.note[:1].upper() + s.note[1:]
    return f"{s.title}: {s.size_mb / 1024:.1f} GB, {s.license}, from {s.repo}. {note}."
