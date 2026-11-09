# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Instrument cluster under the CRT: CPU, RAM and every GPU (NVIDIA, AMD, Intel), live."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .. import hardware
from . import theme


class HardwareSampler(QObject):
    """Samples the machine every 2 s on a worker thread."""

    sampled = Signal(object)

    def __init__(self, hw: hardware.Hardware, parent=None) -> None:
        super().__init__(parent)
        self.hw = hw
        self.cpu = hardware.CpuSampler()
        self._busy = False
        self._timer = QTimer(self, interval=2000, timeout=self.poll)

    def start(self) -> None:
        self.poll()
        self._timer.start()

    def poll(self) -> None:
        if self._busy:
            return
        self._busy = True

        def run():
            try:
                util, temp = self.cpu.sample()
                gpus = hardware.query_gpus() if self.hw.gpus else []
                self.sampled.emit({"cpu_util": util, "cpu_temp": temp,
                                   "ram_used": hardware.ram_used_gb(), "gpus": gpus})
            finally:
                self._busy = False
        threading.Thread(target=run, daemon=True).start()


def _bar_color(frac: float) -> QColor:
    return QColor(theme.GREEN if frac < 0.75 else theme.AMBER if frac < 0.92 else theme.RED)


class HardwarePanel(QWidget):
    def __init__(self, hw: hardware.Hardware, parent=None) -> None:
        super().__init__(parent)
        self.hw = hw
        self.data: dict = {}
        self.setMinimumHeight(70)
        self.setMaximumHeight(70)

    def update_data(self, data: dict) -> None:
        self.data = data
        self.update()

    def _cells(self):
        d = self.data
        cpu = {"title": self.hw.cpu_short.replace("AMD ", ""), "bars": [
            ("LOAD", (d.get("cpu_util") or 0) / 100, f"{d['cpu_util']:.0f}%"
             if d.get("cpu_util") is not None else "--")],
            "temp": d.get("cpu_temp")}
        ram_used = d.get("ram_used")
        ram = {"title": f"RAM {self.hw.ram_gb:.0f} GB", "bars": [
            ("USED", (ram_used or 0) / max(1, self.hw.ram_gb),
             f"{ram_used:.1f} GB" if ram_used is not None else "--")], "temp": None}
        cells = [cpu, ram]
        gpus = d.get("gpus") or self.hw.gpus
        for g in gpus:
            power = (f" {g.power:.0f}W" if g.power is not None else "")
            bars = [("LOAD", (g.util or 0) / 100,
                     f"{g.util:.0f}%{power}" if g.util is not None else "--")]
            if g.vram_mb:
                bars.append(("VRAM" if not g.integrated else "MEM", g.used_mb / max(1, g.vram_mb),
                             f"{g.used_mb / 1024:.1f}/{g.mem_text}"))
            elif g.integrated:
                bars.append(("MEM", 0.0, "shares RAM"))
            cells.append({"title": f"GPU{g.index} {g.short}", "bars": bars, "temp": g.temp})
        if not gpus:
            cells.append({"title": "NO GPU", "bars": [], "temp": None})
        return cells

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        if not theme.TRANSLUCENT:
            p.fillRect(self.rect(), theme.color(theme.PANEL_BG))
        cells = self._cells()
        gap = 8
        cw = (w - gap * (len(cells) - 1)) / len(cells)
        title_font = QFont(self.font())
        title_font.setPointSize(7)
        title_font.setBold(True)
        small = QFont(self.font())
        small.setPointSize(7)
        for i, cell in enumerate(cells):
            x = i * (cw + gap)
            r = QRectF(x, 2, cw, h - 4)
            p.setPen(QPen(theme.color(theme.SHADOW if theme.CASE in ("crt", "neon")
                                      else theme.PANEL_EDGE), 1.5))
            p.setBrush(QColor(theme.PANEL_FACE))
            p.drawRoundedRect(r, 5, 5)
            p.setFont(title_font)
            p.setPen(QColor(theme.LABEL))
            p.drawText(QRectF(x + 8, 5, cw - 60, 14), Qt.AlignLeft | Qt.AlignVCenter,
                       cell["title"].upper())
            temp = cell["temp"]
            if temp is not None:
                p.setPen(QColor(theme.RED if temp >= 85 else theme.AMBER if temp >= 75
                                else theme.GREEN))
                p.drawText(QRectF(x + cw - 56, 5, 48, 14), Qt.AlignRight | Qt.AlignVCenter,
                           f"{temp:.0f}°C")
            p.setFont(small)
            for j, (label, frac, text) in enumerate(cell["bars"]):
                y = 24 + j * 20
                p.setPen(QColor(theme.DIM))
                p.drawText(QRectF(x + 8, y, 34, 14), Qt.AlignLeft | Qt.AlignVCenter, label)
                bx, bw = x + 42, cw - 42 - 82
                frac = max(0.0, min(1.0, frac))
                if theme.CASE in ("flat", "glass"):
                    # a smooth bar in a rounded track, coloured by how full it is
                    p.setRenderHint(QPainter.Antialiasing)
                    p.setPen(Qt.NoPen)
                    p.setBrush(theme.color(theme.PANEL_EDGE))
                    p.drawRoundedRect(QRectF(bx + 1, y + 4, bw - 2, 6), 3, 3)
                    if frac > 0:
                        p.setBrush(_bar_color(frac))
                        p.drawRoundedRect(QRectF(bx + 1, y + 4, max(6.0, (bw - 2) * frac), 6),
                                          3, 3)
                    p.setPen(QColor(theme.LABEL))
                    p.drawText(QRectF(x + cw - 80, y, 72, 14), Qt.AlignRight | Qt.AlignVCenter,
                               text)
                    continue
                segs = max(4, int(bw // 7))
                lit = int(round(frac * segs))
                for s in range(segs):
                    seg_frac = (s + 1) / segs
                    c = _bar_color(seg_frac)
                    if s >= lit:
                        c = c.darker(520)
                    p.fillRect(QRectF(bx + s * bw / segs + 1, y + 3, bw / segs - 2, 8), c)
                p.setPen(QColor(theme.LABEL))
                p.drawText(QRectF(x + cw - 80, y, 72, 14), Qt.AlignRight | Qt.AlignVCenter,
                           text)
        p.end()
