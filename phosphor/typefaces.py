# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The fonts you can choose (/font): one for the screen (the chat, logs and pages inside
the glass) and one for the interface (buttons, labels, the status line).

Every font here ships with Phosphor, under the SIL Open Font License 1.1 (each one's
licence is beside it in phosphor/fontfiles/), so a choice looks the same on every
computer and nothing is downloaded. Your choice is kept in fonts.json.

The screen is a grid of character cells. The monospaced fonts fill it exactly; the two
"bleeding" display fonts aren't monospaced, so Phosphor squeezes each letter into its
cell: readable, and deliberately a little ragged.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .config import DATA_DIR

FILES_DIR = Path(__file__).resolve().parent / "fontfiles"
PATH = DATA_DIR / "fonts.json"


@dataclass(frozen=True)
class Face:
    key: str
    family: str  # the family name inside the font files ("" = the system's or the look's own)
    files: tuple[str, ...]
    about: str
    mono: bool = True
    licence: str = ""  # the OFL file beside it
    scale: float = 1.0  # some fonts draw small for their size (VT323): evened out here


SCREEN = [
    Face("system", "", (), "your system's monospace font (the default)"),
    Face("jetbrains-mono", "JetBrains Mono", ("JetBrainsMono-Regular.ttf",
         "JetBrainsMono-Bold.ttf"), "modern, made for code, very clear", licence="JetBrainsMono-OFL.txt"),
    Face("ibm-plex-mono", "IBM Plex Mono", ("IBMPlexMono-Regular.ttf", "IBMPlexMono-Bold.ttf"),
         "modern, a little warmer, IBM's typewriter heritage", licence="IBMPlexMono-OFL.txt"),
    Face("share-tech-mono", "Share Tech Mono", ("ShareTechMono-Regular.ttf",),
         "narrow and technical, like a control panel", licence="ShareTechMono-OFL.txt"),
    Face("vt323", "VT323", ("VT323-Regular.ttf",),
         "the dot-matrix letters of a 1980s DEC VT320 terminal", licence="VT323-OFL.txt",
         scale=1.4),
    Face("creepster", "Creepster", ("Creepster-Regular.ttf",),
         "bleeding: letters that drip, readable at a larger size", mono=False,
         licence="Creepster-OFL.txt"),
    Face("nosifer", "Nosifer", ("Nosifer-Regular.ttf",),
         "bleeding hard: wide letters running with blood; best for short lines", mono=False,
         licence="Nosifer-OFL.txt"),
]

INTERFACE = [
    Face("look", "", (), "the look's own (the default: Inter for MODERN, a monospace for CRT)"),
    Face("inter", "Inter", ("Inter-Regular.ttf", "Inter-SemiBold.ttf"),
         "modern and neutral, made for screens", mono=False, licence="Inter-OFL.txt"),
    Face("ibm-plex-mono", "IBM Plex Mono", ("IBMPlexMono-Regular.ttf", "IBMPlexMono-Bold.ttf"),
         "monospaced labels, an engineering feel", licence="IBMPlexMono-OFL.txt"),
    Face("jetbrains-mono", "JetBrains Mono", ("JetBrainsMono-Regular.ttf", "JetBrainsMono-Bold.ttf"),
         "monospaced and crisp", licence="JetBrainsMono-OFL.txt"),
    Face("share-tech-mono", "Share Tech Mono", ("ShareTechMono-Regular.ttf",),
         "a control panel's labels", licence="ShareTechMono-OFL.txt"),
    Face("creepster", "Creepster", ("Creepster-Regular.ttf",),
         "bleeding buttons and labels", mono=False, licence="Creepster-OFL.txt"),
]

SIZES = range(8, 33)


def screen_face(key: str) -> Face:
    return next((f for f in SCREEN if f.key == key), SCREEN[0])


def interface_face(key: str) -> Face:
    return next((f for f in INTERFACE if f.key == key), INTERFACE[0])


def find(table: list[Face], text: str) -> Face | None:
    """A face by its key, its family name, or the start of either ('vt', 'plex')."""
    t = text.strip().lower().replace(" ", "-")
    if not t:
        return None
    exact = [f for f in table if t in (f.key, f.family.lower().replace(" ", "-"))]
    if exact:
        return exact[0]
    near = [f for f in table if f.key.startswith(t) or t in f.key]
    return near[0] if len(near) == 1 else None


def drawn_size(face: Face, size: int) -> int:
    """The point size to draw `face` at so it looks like `size` in the others."""
    return max(6, round(size * face.scale))


def all_files() -> list[Path]:
    names = {n for t in (SCREEN, INTERFACE) for f in t for n in f.files}
    return sorted(FILES_DIR / n for n in names)


def load(path: Path | None = None) -> dict:
    try:
        data = json.loads((path or PATH).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(choice: dict, path: Path | None = None) -> None:
    path = path or PATH
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(choice, indent=1) + "\n")
    except OSError:
        pass


def chosen(ui_cfg: dict | None = None, path: Path | None = None) -> tuple[Face, Face, int]:
    """(screen face, interface face, screen size). A choice made with /font wins; then the
    config's [ui] font_family and font_size; then the defaults."""
    ui_cfg = ui_cfg or {}
    c = load(path)
    screen = screen_face(c.get("screen", ""))
    if screen.key == "system" and ui_cfg.get("font_family") and "screen" not in c:
        screen = Face("config", str(ui_cfg["font_family"]), (), "from config.toml [ui] font_family")
    size = c.get("size") or ui_cfg.get("font_size") or 12
    try:
        size = int(size)
    except (TypeError, ValueError):
        size = 12
    size = min(max(size, SIZES.start), SIZES.stop - 1)
    return screen, interface_face(c.get("ui", "")), size
