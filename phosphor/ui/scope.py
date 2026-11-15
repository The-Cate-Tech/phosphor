# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Retro instruments: an oscilloscope for the mic and indicator lamps for state."""

from __future__ import annotations

import math
import time

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor, QFont, QImage, QPainter, QPen, QPixmap, QPolygonF, QRadialGradient,
)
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
        self._peak = 0.0
        self._gain = self.GAIN
        self._trail: QImage | None = None
        self._last_push = 0.0
        # animates only while the mic is delivering audio, then fades out and rests
        self._timer = QTimer(self, interval=33, timeout=self._tick)

    def push(self, frame: np.ndarray) -> None:
        self._samples = frame.astype(np.float32) / 32768.0
        self._last_push = time.monotonic()
        # A quiet microphone (a low input level, a far-away mic) used to draw a flat
        # line even though it was heard fine. The trace is magnified to fit what the
        # mic delivers; the LED meter beside it stays the true level.
        peak = float(np.max(np.abs(self._samples))) if self._samples.size else 0.0
        self._peak = max(peak, self._peak * 0.97)
        want = self.GAIN
        if self._peak > self.FLOOR:
            want = min(self.GAIN_MAX, max(self.GAIN, 0.7 / self._peak))
        self._gain += (want - self._gain) * 0.25
        if not self._timer.isActive():
            self._timer.start()

    def _tick(self) -> None:
        quiet = time.monotonic() - self._last_push
        if quiet > 0.2:
            self._samples = np.zeros_like(self._samples)
            self._level *= 0.5
        if quiet > 1.5:  # the trail has faded: stop drawing until the mic speaks again
            self._timer.stop()
        self.update()

    def set_level(self, level: float, threshold: float) -> None:
        self._level = 0.7 * self._level + 0.3 * level
        self._threshold = threshold

    POINTS = 120  # trace resolution; antialiased strokes cost per segment
    GAIN = 3.0       # for a normal microphone level
    GAIN_MAX = 200.0 # the most a quiet one is magnified
    FLOOR = 0.003    # below this it is silence (or hiss), which is left flat
    METER_W = 26

    def _trace(self, tw: float, th: float) -> QPolygonF:
        n = len(self._samples)
        idx = np.linspace(0, max(0, n - 1), self.POINTS).astype(int)
        xs = 4 + (tw - 8) * np.arange(self.POINTS) / (self.POINTS - 1)
        ys = th / 2 - np.clip(self._samples[idx] * self._gain, -1.0, 1.0) * (th / 2 - 4)
        return QPolygonF(list(map(QPointF, xs.tolist(), ys.tolist())))

    def _grid_pixmap(self, sw: int, h: int) -> QPixmap:
        """Graticule and rim: drawn once per size, laid over the trace every frame."""
        pm = QPixmap(self.size() * self.devicePixelRatioF())
        pm.setDevicePixelRatio(self.devicePixelRatioF())
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setPen(QPen(theme.color(theme.TRACE, 28), 1))
        for gx in range(1, 10):
            x = sw * gx / 10
            p.drawLine(QPointF(x, 0), QPointF(x, h))
        for gy in range(1, 6):
            y = h * gy / 6
            p.drawLine(QPointF(0, y), QPointF(sw, y))
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(theme.color(theme.SHADOW if theme.CASE in ("crt", "neon")
                                  else theme.PANEL_EDGE), 2))
        p.drawRoundedRect(QRectF(1, 1, sw - 2, h - 2), 6, 6)
        p.end()
        return pm

    def restyle(self) -> None:
        self._trail = None
        self.update()

    def paintEvent(self, event) -> None:
        w, h = self.width(), self.height()
        meter_w = self.METER_W
        sw = w - meter_w - 8
        # the trace lives in a half-resolution picture with phosphor persistence; scaling
        # it up softens it like a real tube and costs a quarter of the drawing
        tw, th = max(8, sw // 2), max(8, h // 2)
        if self._trail is None or (self._trail.width(), self._trail.height()) != (tw, th):
            self._trail = QImage(tw, th, QImage.Format_ARGB32_Premultiplied)
            self._trail.fill(Qt.transparent)
            self._grid = self._grid_pixmap(sw, h)

        t = QPainter(self._trail)
        # fade what was drawn before (phosphor persistence), on a see-through layer so
        # the screen colour under it is the look's own
        t.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        t.fillRect(self._trail.rect(), QColor(0, 0, 0, 165))
        t.setCompositionMode(QPainter.CompositionMode_SourceOver)
        trace = self._trace(tw, th)
        t.setPen(QPen(theme.color(theme.TRACE, 90), 2))
        t.drawPolyline(trace)
        t.setRenderHint(QPainter.Antialiasing)
        t.setPen(QPen(theme.color(theme.TRACE_CORE), 0.8))
        t.drawPolyline(trace)
        t.end()

        p = QPainter(self)
        if not theme.TRANSLUCENT:
            p.fillRect(QRectF(sw, 0, w - sw, h), theme.color(theme.PANEL_BG))
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.color(theme.SCOPE_BG))
        p.drawRoundedRect(QRectF(1, 1, sw - 2, h - 2), 6, 6)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(QRectF(0, 0, sw, h), self._trail)
        p.drawPixmap(0, 0, self._grid)
        mid = h / 2
        if self._threshold:
            ty = min(1.0, self._threshold * self._gain) * (h / 2 - 8)
            p.setPen(QPen(theme.color(theme.AMBER, 110), 1, Qt.DashLine))
            p.drawLine(QPointF(0, mid - ty), QPointF(sw, mid - ty))
            p.drawLine(QPointF(0, mid + ty), QPointF(sw, mid + ty))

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
              ("thinking", "THINK"), ("searching", "WEB"), ("speaking", "SPEAK")]
    @property
    def COLORS(self) -> dict:  # read at paint time, so a new look shows at once
        return {"listening": theme.GREEN, "hearing": theme.AMBER, "transcribing": theme.AMBER,
                "thinking": theme.THINK, "searching": theme.SEARCH, "speaking": theme.GREEN,
                "loading": theme.AMBER}

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.state = "idle"
        self.setMinimumHeight(48)
        self._pulse = 0
        self._timer = QTimer(self, interval=60, timeout=self._tick)  # runs only when lit

    def _tick(self) -> None:
        self._pulse = (self._pulse + 1) % 40
        self.update()

    def set_state(self, state: str) -> None:
        self.state = state
        lit = state not in ("idle", "")
        if lit and not self._timer.isActive():
            self._timer.start()
        elif not lit:
            self._timer.stop()
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not theme.TRANSLUCENT:
            p.fillRect(self.rect(), theme.color(theme.PANEL_BG))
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
            p.setPen(QPen(theme.color(theme.SHADOW), 1.5))
            p.setBrush(lamp)
            p.drawEllipse(QPointF(cx, 16), 7, 7)
            p.setPen(QColor(theme.LABEL if active else theme.DIM))
            p.drawText(QRectF(cell * i, 30, cell, 16), Qt.AlignCenter, label)
        p.end()


class VoiceWave(QWidget):
    """The model's voice as a green soundwave: a scrolling mirrored envelope with
    the live waveform drawn over it. Flat and gently breathing when it is quiet."""

    BAR = 5  # px per bar

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(84)
        self._env: list[float] = []
        self._wave = np.zeros(256, dtype=np.float32)
        self._last_push = 0.0
        self._t = 0
        # 30 frames a second while the voice plays; a slow, cheap breath when quiet
        self._timer = QTimer(self, interval=self.IDLE_MS, timeout=self._tick)
        self._timer.start()

    IDLE_MS = 200
    LIVE_MS = 33

    def push(self, frame: np.ndarray) -> None:
        self._last_push = time.monotonic()
        if self._timer.interval() != self.LIVE_MS:
            self._timer.setInterval(self.LIVE_MS)
        f = frame.astype(np.float32) / 32768.0
        rms = float(np.sqrt(np.mean(f * f))) if f.size else 0.0
        self._env.append(min(1.0, rms * 4.0))
        if f.size:
            idx = np.linspace(0, f.size - 1, 256).astype(int)
            self._wave = f[idx]

    def _tick(self) -> None:
        self._t += 1
        quiet = time.monotonic() - self._last_push
        if quiet > 0.15:  # silent: let it decay
            last = self._env[-1] if self._env else 0.0
            self._env.append(last * 0.6)
            self._wave *= 0.6
            if quiet > 1.0 and self._timer.interval() != self.IDLE_MS:
                self._timer.setInterval(self.IDLE_MS)
        keep = max(1, self.width() // self.BAR)
        if len(self._env) > keep:
            del self._env[: len(self._env) - keep]
        self.update()

    @property
    def active(self) -> bool:
        return bool(self._env) and max(self._env[-6:]) > 0.02

    POINTS = 96

    def _background(self) -> QPixmap:
        w, h = self.width(), self.height()
        key = (w, h, self.devicePixelRatioF(), theme.CURRENT)
        if getattr(self, "_bg_key", None) != key:
            self._bg_key = key
            pm = QPixmap(self.size() * self.devicePixelRatioF())
            pm.setDevicePixelRatio(self.devicePixelRatioF())
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(theme.color(theme.SCOPE_BG))
            p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 6, 6)
            p.setPen(QPen(theme.color(theme.TRACE, 22), 1))
            for gx in range(1, 12):
                p.drawLine(QPointF(w * gx / 12, 0), QPointF(w * gx / 12, h))
            p.drawLine(QPointF(0, h / 2), QPointF(w, h / 2))
            p.end()
            self._bg = pm
        return self._bg

    def paintEvent(self, event) -> None:
        w, h = self.width(), self.height()
        # bars and waveform are drawn at half resolution and scaled up: softer, and
        # a quarter of the pixels to fill
        hw_, hh = max(8, w // 2), max(8, h // 2)
        if getattr(self, "_live", None) is None or self._live.size().toTuple() != (hw_, hh):
            self._live = QImage(hw_, hh, QImage.Format_ARGB32_Premultiplied)
        img = self._live
        img.fill(Qt.transparent)
        q = QPainter(img)
        mid = hh / 2
        bar = self.BAR / 2
        n = len(self._env)
        for i, level in enumerate(self._env):
            x = hw_ - (n - i) * bar
            breath = 0.012 + 0.008 * math.sin((self._t + i) * 0.25)
            amp = max(level, breath) * (hh / 2 - 3)
            age = (i + 1) / max(1, n)
            q.fillRect(QRectF(x + 0.5, mid - amp, bar - 1, amp * 2),
                       theme.color(theme.TRACE, int(70 + 150 * age)))
        if float(np.max(np.abs(self._wave))) > 0.002:
            m = len(self._wave)
            idx = np.linspace(0, m - 1, self.POINTS).astype(int)
            xs = hw_ * np.arange(self.POINTS) / (self.POINTS - 1)
            ys = mid - np.clip(self._wave[idx] * 2.5, -1.0, 1.0) * (hh / 2 - 3)
            line = QPolygonF(list(map(QPointF, xs.tolist(), ys.tolist())))
            q.setPen(QPen(theme.color(theme.TRACE, 70), 2.5))
            q.drawPolyline(line)
            q.setRenderHint(QPainter.Antialiasing)
            q.setPen(QPen(theme.color(theme.TRACE_CORE), 0.7))
            q.drawPolyline(line)
        q.end()

        p = QPainter(self)
        p.drawPixmap(0, 0, self._background())
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(QRectF(0, 0, w, h), img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(theme.color(theme.SHADOW if theme.CASE in ("crt", "neon")
                                  else theme.PANEL_EDGE), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 6, 6)
        p.end()
