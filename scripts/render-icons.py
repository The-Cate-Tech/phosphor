# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""data/phosphor.svg -> data/icons/phosphor-SIZE.png for the menu and the store (one source,
every size, as the suite's playbook asks). Run with a Python that has PySide6 (with QtSvg)."""
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

SRC = Path(__file__).resolve().parent.parent / "data"
app = QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])
svg = QSvgRenderer(str(SRC / "phosphor.svg"))
for size in (16, 24, 32, 48, 64, 128, 256, 512):
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    svg.render(p)
    p.end()
    img.save(str(SRC / "icons" / f"phosphor-{size}.png"))
    print(f"phosphor-{size}.png")
