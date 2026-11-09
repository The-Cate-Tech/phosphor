# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""PICK FOR ME: open-licensed models matched to this computer and to what you want to do.

Every entry is a single .gguf file under Apache-2.0 (no "publisher's own terms"), from
the publisher or a well-known packager on Hugging Face. File names and sizes were checked
against Hugging Face's file lists when they were added (November 2026); each download is
checked against Hugging Face's SHA-256 as it arrives (getmodel.download).

How a model is matched to a machine (fit()):
  fast   the whole file plus room to talk fits in graphics memory
  good   a mixture-of-experts model whose experts sit in system RAM while the graphics
         card does the rest: only a few billion weights are read per token, so it stays
         quick (llama.cpp's --fit arranges this; /moe tunes it)
  cpu    no graphics card worth using, but small (or sparse) enough for the processor
  slow   a dense model bigger than the card: part runs on the CPU, at a few tokens/s
  no     doesn't fit in memory at all
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import getmodel

TASKS = ("chat", "write", "code", "study", "story")
GIB = 1 << 30
ROOM_GIB = 1.3  # context (32k), compute buffers and the desktop's own share


@dataclass(frozen=True)
class Entry:
    key: str
    title: str
    repo: str
    filename: str
    size_bytes: int
    license: str
    params_b: float
    active_b: float  # weights read per token: params_b for a dense model
    tasks: dict = field(default_factory=dict)  # task -> how good at it, 1..10
    note: str = ""
    open_data: bool = False  # training data and code published too
    thinks: bool = False

    @property
    def url(self) -> str:
        return f"{getmodel.HF}/{self.repo}/resolve/main/{self.filename}"

    @property
    def page(self) -> str:
        return f"{getmodel.HF}/{self.repo}"

    @property
    def size_mb(self) -> int:
        return self.size_bytes // (1 << 20)

    @property
    def size_gib(self) -> float:
        return self.size_bytes / GIB

    @property
    def moe(self) -> bool:
        return self.active_b < self.params_b * 0.4


ENTRIES: list[Entry] = [
    Entry("qwen3.6-35b-a3b", "Qwen3.6 35B-A3B (UD-Q4_K_XL)", "unsloth/Qwen3.6-35B-A3B-GGUF",
          "Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf", 22_360_456_160, "Apache-2.0", 35, 3,
          {"chat": 9, "write": 8, "code": 8, "study": 9, "story": 7},
          "Qwen's 2026 all-rounder: a mixture of experts with 3B of its 35B weights at work "
          "per token, so it stays quick with its experts in system RAM. Thinks first",
          thinks=True),
    Entry("qwen3-coder-30b-a3b", "Qwen3 Coder 30B-A3B (Q4_K_M)",
          "unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF",
          "Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf", 18_556_689_568, "Apache-2.0", 30.5, 3.3,
          {"code": 9},
          "Qwen's coding model: writes, fixes and explains code and shell commands, answers "
          "at once (no thinking pause). Mixture of experts, 3B at work per token"),
    Entry("mistral-small-3.2-24b", "Mistral Small 3.2 24B (Q4_K_M)",
          "unsloth/Mistral-Small-3.2-24B-Instruct-2506-GGUF",
          "Mistral-Small-3.2-24B-Instruct-2506-Q4_K_M.gguf", 14_333_922_848, "Apache-2.0",
          24, 24, {"write": 9, "story": 8, "chat": 7},
          "Mistral's 24B: natural prose and dialogue in many languages. Dense, so it wants "
          "a 16 GB graphics card"),
    Entry("gpt-oss-20b", "gpt-oss 20B (MXFP4)", "ggml-org/gpt-oss-20b-GGUF",
          "gpt-oss-20b-MXFP4.gguf", 12_109_566_624, "Apache-2.0", 21, 3.6,
          {"study": 8, "code": 7, "chat": 7},
          "OpenAI's open-weight mixture of experts: careful reasoning and clear explanations. "
          "Thinks first", thinks=True),
    Entry("qwen3.5-9b", "Qwen3.5 9B (Q4_K_M)", "unsloth/Qwen3.5-9B-GGUF",
          "Qwen3.5-9B-Q4_K_M.gguf", 5_680_522_464, "Apache-2.0", 9, 9,
          {"chat": 7, "write": 7, "code": 7, "study": 7, "story": 6},
          "the best all-rounder that fits an 8 GB graphics card. Thinks first", thinks=True),
    Entry("mistral-nemo-12b", "Mistral Nemo 12B (Q4_K_M)",
          "bartowski/Mistral-Nemo-Instruct-2407-GGUF", "Mistral-Nemo-Instruct-2407-Q4_K_M.gguf",
          7_477_208_192, "Apache-2.0", 12.2, 12.2, {"story": 8, "write": 6, "chat": 5},
          "Mistral and NVIDIA's 12B, a long-time favourite for stories and role-play: warm, "
          "plain prose that answers at once"),
    Entry("olmo-2-7b", "OLMo 2 7B Instruct (Q4_K_M)", "allenai/OLMo-2-1124-7B-Instruct-GGUF",
          "olmo-2-1124-7B-instruct-Q4_K_M.gguf", 4_472_020_256, "Apache-2.0", 7.3, 7.3,
          {"study": 5, "chat": 5, "write": 5},
          "Ai2's fully open model: its training data, code and recipe are published too, so "
          "anyone can check how it was made", open_data=True),
    Entry("qwen3.5-4b", "Qwen3.5 4B (Q4_K_M)", "unsloth/Qwen3.5-4B-GGUF",
          "Qwen3.5-4B-Q4_K_M.gguf", 2_740_937_888, "Apache-2.0", 4, 4,
          {"chat": 5, "study": 5, "write": 5, "code": 5, "story": 4},
          "small and quick: fits a 4 GB card, or runs on the processor alone. Thinks first",
          thinks=True),
    Entry("qwen3.5-2b", "Qwen3.5 2B (Q4_K_M)", "unsloth/Qwen3.5-2B-GGUF",
          "Qwen3.5-2B-Q4_K_M.gguf", 1_280_835_840, "Apache-2.0", 2, 2,
          {"chat": 3, "study": 3, "write": 3, "code": 3, "story": 3},
          "the smallest sensible pick: any computer, even without a graphics card", thinks=True),
]

FIT_ORDER = {"fast": 0, "good": 1, "cpu": 2, "slow": 3, "no": 4}
FIT_TEXT = {
    "fast": "fits in your graphics memory: fast",
    "good": "experts in system RAM, the rest on the graphics card: quick",
    "cpu": "runs on the processor: usable, not quick",
    "slow": "bigger than your graphics card: part runs on the processor, so slow",
    "no": "doesn't fit in this computer's memory",
}


def by_key(key: str) -> Entry | None:
    key = key.lower().strip()
    return next((e for e in ENTRIES if e.key == key or e.filename.lower() == key), None)


def fit(e: Entry, vram_gb: float, ram_gb: float) -> str:
    size = e.size_gib
    gpu = vram_gb >= 3.5
    if gpu and size + ROOM_GIB <= vram_gb:
        return "fast"
    ram_room = ram_gb * 0.75 - 2  # leave the desktop and browser their share
    if e.moe and size + ROOM_GIB <= (vram_gb if gpu else 0) + ram_room:
        return "good" if gpu else "cpu"
    if not gpu and e.active_b <= 4.5 and size + 1 <= ram_room:
        return "cpu"
    if size + ROOM_GIB <= (vram_gb if gpu else 0) + ram_room:
        return "slow"
    return "no"


@dataclass
class Pick:
    entry: Entry
    fit: str
    why: str  # "best on this computer", "fastest", "smallest"

    @property
    def text(self) -> str:
        return FIT_TEXT[self.fit]


def recommend(task: str, vram_gb: float, ram_gb: float, have: set[str] | None = None) -> list[Pick]:
    """Up to three picks for `task`: the best this computer runs well, the fastest, and a
    small one. `have`: file names already in your folders (shown, not hidden)."""
    task = task if task in TASKS else "chat"
    scored = [(e, fit(e, vram_gb, ram_gb)) for e in ENTRIES if task in e.tasks]
    usable = [(e, f) for e, f in scored if f in ("fast", "good", "cpu")]
    if not usable:  # nothing runs well: the smallest there is
        e, f = min(scored, key=lambda x: x[0].size_bytes)
        return [Pick(e, f, "the best this computer can run" if f != "no" else
                     "the smallest there is (tight on this computer)")]
    picks: list[Pick] = []
    best = max(usable, key=lambda x: (x[0].tasks[task], -FIT_ORDER[x[1]], -x[0].size_bytes))
    picks.append(Pick(*best, "best on this computer"))
    fast = [x for x in usable if x[1] == "fast" and x[0] is not best[0]]
    if fast:
        quick = max(fast, key=lambda x: (x[0].tasks[task], -x[0].size_bytes))
        picks.append(Pick(*quick, "fastest good one"))
    small = min(usable, key=lambda x: x[0].size_bytes)
    if all(p.entry is not small[0] for p in picks):
        picks.append(Pick(*small, "smallest: quick to download and to load"))
    return picks[:3]


def describe(p: Pick, folder_names: set[str] | None = None) -> str:
    e = p.entry
    extra = " Open data." if e.open_data else ""
    have = " (already in your folder)" if folder_names and e.filename in folder_names else ""
    return (f"{e.title}{have}: {e.size_bytes / 1e9:.1f} GB, {e.license}, from {e.repo}. "
            f"{e.note[:1].upper() + e.note[1:]}.{extra} On this computer: {p.text}.")
