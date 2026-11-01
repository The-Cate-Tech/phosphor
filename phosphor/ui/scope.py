"""Retro instruments: an oscilloscope for the mic and indicator lamps for state."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from . import theme


class Oscilloscope(QWidget):
    """Green trace with phosphor persistence, a level meter and the speech threshold."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(120)
        self._samples = np.zeros(480, dtype=np.float32)
        self._level = 0.0
        self._threshold = 0.0
        self._trail: QImage | None = None
        self._timer = QTimer(self, interval=33, timeout=self.update)
        self._timer.start()

    def push(self, frame: np.ndarray) -> None:
        self._samples = frame.astype(np.float32) / 32768.0

    def set_level(self, level: float, threshold: float) -> None:
        self._level = 0.7 * self._level + 0.3 * level
        self._threshold = threshold

    def paintEvent(self, event) -> None:
        w, h = self.width(), self.height()
        meter_w = 26
        sw = w - meter_w - 8
        if self._trail is None or self._trail.size() != self.size():
            self._trail = QImage(self.size(), QImage.Format_ARGB32_Premultiplied)
            self._trail.fill(QColor("#040805"))

        t = QPainter(self._trail)
        t.fillRect(self._trail.rect(), QColor(4, 8, 5, 90))  # fade = persistence
        t.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        n = len(self._samples)
        gain = 3.0
        mid = h / 2
        for i in range(0, n, 2):
            x = 8 + (sw - 16) * i / max(1, n - 1)
            y = mid - max(-1.0, min(1.0, float(self._samples[i]) * gain)) * (h / 2 - 8)
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        t.setPen(QPen(QColor(51, 255, 138, 90), 4))
        t.drawPath(path)
        t.setPen(QPen(QColor(150, 255, 190), 1.4))
        t.drawPath(path)
        t.end()

        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.PANEL_BG))
        p.drawImage(0, 0, self._trail, 0, 0, sw, h)
        p.setPen(QPen(QColor(51, 255, 138, 28), 1))
        for gx in range(1, 10):
            x = sw * gx / 10
            p.drawLine(QPointF(x, 0), QPointF(x, h))
        for gy in range(1, 6):
            y = h * gy / 6
            p.drawLine(QPointF(0, y), QPointF(sw, y))
        if self._threshold:
            ty = self._threshold * gain * (h / 2 - 8)
            p.setPen(QPen(QColor(255, 184, 74, 110), 1, Qt.DashLine))
            p.drawLine(QPointF(0, mid - ty), QPointF(sw, mid - ty))
            p.drawLine(QPointF(0, mid + ty), QPointF(sw, mid + ty))
        p.setPen(QPen(QColor("#0b0a08"), 2))
        p.drawRoundedRect(QRectF(1, 1, sw - 2, h - 2), 6, 6)

        # LED level meter: green, then amber, then red
        segs = 14
        seg_h = (h - 8) / segs
        lit = min(segs, int(self._level / 0.12 * segs + 0.5))
        thr_seg = min(segs, int(self._threshold / 0.12 * segs + 0.5)) if self._threshold else -1
        for i in range(segs):
            y = h - 4 - (i + 1) * seg_h
            color = QColor(theme.GREEN if i < segs * 0.6 else
                           theme.AMBER if i < segs * 0.85 else theme.RED)
            if i >= lit:
                color = color.darker(500)
            p.fillRect(QRectF(w - meter_w, y + 1, meter_w - 4, seg_h - 2), color)
            if i == thr_seg:
                p.fillRect(QRectF(w - meter_w - 4, y + seg_h / 2 - 1, 3, 2),
                           QColor(theme.AMBER))
        p.end()


class Lamps(QWidget):
    """A row of indicator lamps; one glows for the current state."""

    LABELS = [("listening", "LISTEN"), ("hearing", "HEAR"), ("transcribing", "STT"),
              ("thinking", "THINK"), ("speaking", "SPEAK")]
    COLORS = {"listening": theme.GREEN, "hearing": theme.AMBER, "transcribing": theme.AMBER,
              "thinking": "#7fb8ff", "speaking": theme.GREEN, "loading": theme.AMBER}

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.state = "idle"
        self.setMinimumHeight(48)
        self._pulse = 0
        self._timer = QTimer(self, interval=60, timeout=self._tick)
        self._timer.start()

    def _tick(self) -> None:
        self._pulse = (self._pulse + 1) % 40
        self.update()

    def set_state(self, state: str) -> None:
        self.state = state
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.PANEL_BG))
        n = len(self.LABELS)
        cell = self.width() / n
        font = QFont(self.font())
        font.setPointSize(7)
        font.setBold(True)
        p.setFont(font)
        pulse = 0.65 + 0.35 * abs(20 - self._pulse) / 20
        for i, (key, label) in enumerate(self.LABELS):
            cx = cell * i + cell / 2
            active = self.state == key or (self.state == "loading" and key == "transcribing")
            base = QColor(self.COLORS.get(key, theme.GREEN))
            if active:
                halo = QRadialGradient(QPointF(cx, 16), 16)
                c = QColor(base)
                c.setAlphaF(0.55 * pulse)
                halo.setColorAt(0, c)
                halo.setColorAt(1, QColor(0, 0, 0, 0))
                p.setPen(Qt.NoPen)
                p.setBrush(halo)
                p.drawEllipse(QPointF(cx, 16), 16, 16)
                lamp = base
            else:
                lamp = base.darker(420)
            p.setPen(QPen(QColor("#0b0a08"), 1.5))
            p.setBrush(lamp)
            p.drawEllipse(QPointF(cx, 16), 7, 7)
            p.setPen(QColor(theme.LABEL if active else theme.DIM))
            p.drawText(QRectF(cell * i, 30, cell, 16), Qt.AlignCenter, label)
        p.end()
