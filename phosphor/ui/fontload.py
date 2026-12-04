# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Make Phosphor's own fonts (typefaces.py) available to Qt, once per run. They are
added for this program only: nothing is installed on the system."""

from __future__ import annotations

from PySide6.QtGui import QFontDatabase

_loaded: dict[str, list[str]] = {}


def load_bundled() -> dict[str, list[str]]:
    """file name -> the families Qt found in it. A file that can't be read is skipped
    (that font then falls back to the look's own)."""
    if _loaded:
        return _loaded
    from .. import typefaces
    for path in typefaces.all_files():
        fid = QFontDatabase.addApplicationFont(str(path))
        _loaded[path.name] = list(QFontDatabase.applicationFontFamilies(fid)) if fid >= 0 else []
    return _loaded
