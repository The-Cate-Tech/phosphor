# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""A button whose label shortens instead of being cut off when the panel is narrow (big
fonts, a small screen, 125% scaling): "◑ LOOK: SYNTHWAVE" becomes "◑ SYNTHWAVE", then
"◑ SYNTHW…". text() still returns the full label."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QPushButton

PADDING = 22  # the stylesheet's left and right padding, the border, a little air


class FitButton(QPushButton):
    label_changed = Signal(str)  # the full label, whenever it is set (the Simple view copies it)

    def __init__(self, text: str = "", *args, short: str = "", **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._full = ""
        self._short = short
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802  (Qt's name)
        self._full = text
        self._fit()
        self.label_changed.emit(text)

    def text(self) -> str:
        return self._full

    def setShort(self, short: str) -> None:  # noqa: N802
        self._short = short
        self._fit()

    def options(self) -> list[str]:
        full = self._full
        out = [full]
        if self._short:
            out.append(self._short)
        icon, sep, rest = full.partition(" ")
        if sep and ": " in rest and len(icon) <= 2:  # "◑ LOOK: CRT" -> "◑ CRT"
            out.append(f"{icon} {rest.split(': ', 1)[1]}")
        return out

    def _fit(self) -> None:
        room = self.width() - PADDING
        fm = self.fontMetrics()
        options = self.options()
        shown = next((o for o in options if fm.horizontalAdvance(o) <= room), None)
        if shown is None:
            shown = fm.elidedText(options[-1], Qt.ElideRight, max(room, 10))
        QPushButton.setText(self, shown)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def changeEvent(self, event) -> None:  # noqa: N802  (a new look changes the font)
        super().changeEvent(event)
        if event.type() in (event.Type.FontChange, event.Type.StyleChange):
            self._fit()
