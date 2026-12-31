# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Whisper models kept by Phosphor itself, so speech-to-text never needs the internet.

The offline packs (and install.sh) put each model in ~/.local/share/phosphor/whisper/
<name>/ (model.bin, config.json, the tokenizer). A model there is loaded from there,
by path: faster-whisper never looks online for it. A name that isn't there falls back
to faster-whisper's own download (and its cache), as before.

The whisper.cpp engine (0.21.0, plugins/stt_whispercpp.py) keeps its models in the same
folder, one file each: ggml-<name>.bin, downloaded and checked the first time you talk.

/whisper lists them and picks one; the choice is kept in whisper.json.
"""

from __future__ import annotations

import os
from pathlib import Path

from . import statefile
from .config import DATA_DIR

# name -> (about, size in MB): what each is good for, in words
ABOUT = {
    "tiny.en": ("English, fastest, least accurate", 75),
    "base.en": ("English, fast", 145),
    "small.en": ("English, the default: good and quick on a processor", 485),
    "medium.en": ("English, more accurate, wants a graphics card", 1530),
    "tiny": ("99 languages, fastest", 75),
    "base": ("99 languages, fast", 145),
    "small": ("99 languages, good", 485),
    "medium": ("99 languages, accurate, wants a graphics card", 1530),
    "large-v3": ("99 languages, the most accurate, slow without a graphics card", 3090),
    "large-v3-turbo": ("99 languages, nearly large-v3's accuracy at several times its speed",
                       1620),
    "distil-large-v3": ("English, large-v3's accuracy at medium's speed", 1515),
}


def root(data_dir: Path | None = None) -> Path:
    return (data_dir or DATA_DIR) / "whisper"


def bundled_root() -> Path | None:
    """The models the AppImage carries (small.en), read-only inside it: there from the
    first start, so the mic works with no download. None outside the AppImage."""
    share = os.environ.get("PHOSPHOR_SHARE")
    return Path(share) / "whisper" if share else None


def _roots(data_dir: Path | None = None) -> list[Path]:
    out = [root(data_dir)]
    b = bundled_root() if data_dir is None else None
    if b is not None:
        out.append(b)
    return out


def installed(data_dir: Path | None = None, engine: str = "faster-whisper") -> list[str]:
    """The models on disk for a speech engine, in ABOUT's order, then any others.
    faster-whisper keeps a folder per model (NAME/model.bin); whisper.cpp one file
    (ggml-NAME.bin). They are the same Whisper models in two file formats."""
    have: list[str] = []
    for r in _roots(data_dir):
        if not r.is_dir():
            continue
        if engine == "whisper.cpp":
            have += [f.name[5:-4] for f in r.glob("ggml-*.bin")
                     if f.is_file() and f.name[5:-4] not in have]
        else:
            have += [d.name for d in r.iterdir()
                     if (d / "model.bin").is_file() and d.name not in have]
    return [n for n in ABOUT if n in have] + sorted(n for n in have if n not in ABOUT)


def path_for(name: str, data_dir: Path | None = None) -> str:
    """What to give WhisperModel: the folder when Phosphor keeps the model, else the name
    (faster-whisper then uses its own cache, or downloads it)."""
    for r in _roots(data_dir):  # your own copy first, then the AppImage's
        d = r / name
        if (d / "model.bin").is_file():
            return str(d)
    return name


def _state(data_dir: Path | None = None) -> Path:
    return (data_dir or DATA_DIR) / "whisper.json"


def chosen(cfg: dict, data_dir: Path | None = None) -> str:
    """The model /whisper picked, else config.toml's [stt] model."""
    name = statefile.read_json(_state(data_dir)).get("model")
    if not isinstance(name, str):
        name = ""
    return name or str((cfg.get("stt") or {}).get("model") or "small.en")


def choose(name: str, data_dir: Path | None = None) -> None:
    statefile.write_json(_state(data_dir), {"model": name})
