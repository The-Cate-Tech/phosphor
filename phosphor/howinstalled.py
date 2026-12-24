# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""How this Phosphor was installed (0.19). Several things depend on it:
- where updates come from: the RPM through GNOME Software or dnf, the AppImage from its own
  update button, a copy from the repository through git;
- who fetches llama.cpp and the voice: the RPM and the AppImage on the first start (SET
  UP), install.sh for a copy from the repository;
- the menu entry: the RPM brings its own; Phosphor writes one only for an AppImage.

The RPM's launcher says so in PHOSPHOR_PACKAGE=rpm, the AppImage's in PHOSPHOR_APPIMAGE."""
from __future__ import annotations

import os
from pathlib import Path

RPM, APPIMAGE, SOURCE = "rpm", "appimage", "source"
PACKAGE = "phosphor-local-ai"  # the RPM's name in the Phosphor repository
DESKTOP_ID = "io.github.the_cate_tech.Phosphor"


def kind() -> str:
    if os.environ.get("PHOSPHOR_PACKAGE") == RPM:
        return RPM
    if os.environ.get("PHOSPHOR_APPIMAGE"):
        return APPIMAGE
    return SOURCE


def self_contained() -> bool:
    """Brings its own Python and fetches llama.cpp on the first start (no install.sh)."""
    return kind() in (RPM, APPIMAGE)


def describe() -> str:
    """For bug reports and /version: how it was installed, in words."""
    k = kind()
    if k == RPM:
        return "the RPM from the Phosphor repository"
    if k == APPIMAGE:
        return "the AppImage"
    here = Path(__file__).resolve()
    if ".local/share/phosphor" in str(here) or "site-packages" in str(here):
        return "installed by install.sh"
    return "run from the source folder"


RPM_UPDATES = (f"This Phosphor was installed from the Phosphor repository, so updates come "
               f"through GNOME Software (Updates) or `sudo dnf upgrade {PACKAGE}`, like your "
               f"other apps.")
