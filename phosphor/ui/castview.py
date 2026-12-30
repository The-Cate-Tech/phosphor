# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""CH8 CAST: the cast's faces, drawn from plain shapes and moved a little (0.20.0).

Every character is a function that paints into a 100 x 100 square: circles, ellipses and a
few corners, no picture files. Movement is deliberately small: they bob, blink, wiggle an
ear or a moustache, and move their mouth while the model speaks. A timer runs only while a
face is on screen, about twelve times a second, so it costs next to nothing.

CastPicker is the grid you choose from (on CH8's glass, or in a window of its own from the
Simple view). CastPortrait is one small face: beside the chat while you talk to them.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen,
                           QPolygonF)
from PySide6.QtWidgets import QDialog, QVBoxLayout, QWidget

from .. import cast
from . import theme

TICK_MS = 80
INK = "#20222a"


@dataclass
class Pose:
    """Where the little movements are at one moment."""
    bob: float = 0.0  # up and down, in units of the 100-square
    wig: float = 0.0  # -1..1: ears, tails, scarves
    blink: bool = False
    talk: float = 0.0  # 0 (mouth shut) .. 1 (wide)
    t: float = 0.0


def pose(t: float, index: int = 0, talking: bool = False, lively: bool = False) -> Pose:
    """The pose at time t. `index` puts each character a little out of step with the
    others, so a grid of them doesn't move like a chorus line."""
    ph = index * 0.83
    amp = 2.4 if lively else 1.0
    return Pose(bob=math.sin(t * (3.2 if lively else 1.7) + ph) * amp,
                wig=math.sin(t * (5.0 if lively else 2.3) + ph * 1.7),
                blink=((t + ph * 1.3) % 4.3) < 0.14,
                talk=(0.25 + 0.75 * abs(math.sin(t * 9.0 + ph))) if talking else 0.0, t=t + ph)


# ---------------------------------------------------------------- shared shapes
def _c(color: str, alpha: int = 255) -> QColor:
    c = QColor(color)
    c.setAlpha(alpha)
    return c


def _fill(p: QPainter, color: str, alpha: int = 255) -> None:
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(_c(color, alpha)))


def _line(p: QPainter, color: str, width: float) -> None:
    pen = QPen(_c(color), width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)


def _oval(p: QPainter, cx: float, cy: float, rx: float, ry: float | None = None) -> None:
    p.drawEllipse(QPointF(cx, cy), rx, rx if ry is None else ry)


def _poly(p: QPainter, *pts: tuple[float, float]) -> None:
    p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))


def _turned(p: QPainter, cx: float, cy: float, deg: float, draw) -> None:
    p.save()
    p.translate(cx, cy)
    p.rotate(deg)
    draw()
    p.restore()


def _eyes(p: QPainter, a: Pose, cy: float, gap: float = 10.0, r: float = 3.2,
          cx: float = 50.0, color: str = INK, shine: bool = True) -> None:
    for x in (cx - gap, cx + gap):
        if a.blink:
            _line(p, color, 1.6)
            p.drawLine(QPointF(x - r, cy), QPointF(x + r, cy))
        else:
            _fill(p, color)
            _oval(p, x, cy, r, r * 1.15)
            if shine:
                _fill(p, "#ffffff")
                _oval(p, x + r * 0.35, cy - r * 0.4, r * 0.32)


def _mouth(p: QPainter, a: Pose, cx: float, cy: float, w: float = 7.0,
           color: str = INK, inside: str = "#7a2f3a") -> None:
    if a.talk > 0.15:
        _fill(p, inside)
        _oval(p, cx, cy + 1.0, w * 0.62, 1.4 + a.talk * 3.6)
    else:
        _line(p, color, 1.7)
        path = QPainterPath(QPointF(cx - w, cy))
        path.quadTo(QPointF(cx, cy + w * 0.75), QPointF(cx + w, cy))
        p.drawPath(path)


def _cheeks(p: QPainter, cy: float, gap: float, r: float = 3.4, color: str = "#ff8f9c") -> None:
    _fill(p, color, 120)
    _oval(p, 50 - gap, cy, r, r * 0.7)
    _oval(p, 50 + gap, cy, r, r * 0.7)


def _shoulders(p: QPainter, color: str, top: float = 72.0, half: float = 27.0) -> None:
    _fill(p, color)
    path = QPainterPath(QPointF(50 - half, 101))
    path.quadTo(QPointF(50 - half, top), QPointF(50 - 9, top))
    path.lineTo(QPointF(50 + 9, top))
    path.quadTo(QPointF(50 + half, top), QPointF(50 + half, 101))
    path.closeSubpath()
    p.drawPath(path)


def _face(p: QPainter, skin: str, cy: float = 47.0, r: float = 18.0) -> None:
    _fill(p, skin)
    p.drawRect(QRectF(45, cy + r - 4, 10, 10))  # a neck
    _oval(p, 50, cy, r, r * 1.05)


# ---------------------------------------------------------------- the animals
def _biscuit(p: QPainter, a: Pose) -> None:
    for side in (-1, 1):  # floppy ears, swinging
        _fill(p, "#b06a26")
        _turned(p, 50 + side * 23, 38, side * (-14 - a.wig * 7),
                lambda: p.drawRoundedRect(QRectF(-8, -4, 16, 32), 8, 8))
    _fill(p, "#e9a94b")
    _oval(p, 50, 52, 26, 24)
    _fill(p, "#f8dfae")
    _oval(p, 50, 62, 14, 11)
    _eyes(p, a, 46, gap=11)
    _fill(p, INK)
    _oval(p, 50, 56.5, 5, 3.5)
    _mouth(p, a, 50, 62.5, w=6)
    if a.talk <= 0.15:  # the tongue's out when he isn't talking
        _fill(p, "#ff7f96")
        p.drawRoundedRect(QRectF(47, 65.5, 6, 6.5 + a.wig * 0.8), 3, 3)
    _fill(p, "#b06a26", 170)  # a patch over one eye
    _oval(p, 61.5, 44, 7.5, 6.5)
    _eyes(p, a, 46, gap=11)


def _miso(p: QPainter, a: Pose) -> None:
    for side in (-1, 1):
        _fill(p, "#8d95a3")
        _poly(p, (50 + side * 25, 44), (50 + side * 22, 17 - a.wig * side * 1.2),
              (50 + side * 7, 33))
        _fill(p, "#f3b6c0")
        _poly(p, (50 + side * 21, 39), (50 + side * 20, 24), (50 + side * 12, 34))
    _fill(p, "#8d95a3")
    _oval(p, 50, 54, 26, 23)
    _fill(p, "#f4ead8")
    _oval(p, 44.5, 62, 7, 5.5)
    _oval(p, 55.5, 62, 7, 5.5)
    for x in (39, 61):  # cat's eyes: green, a slit, a sleepy lid
        if a.blink:
            _line(p, INK, 1.6)
            p.drawLine(QPointF(x - 4, 49), QPointF(x + 4, 49))
        else:
            _fill(p, "#bfe56f")
            _oval(p, x, 49, 4.6, 4.2)
            _fill(p, INK)
            _oval(p, x, 49, 1.3, 3.6)
            _fill(p, "#8d95a3")
            p.drawRect(QRectF(x - 5, 43.6, 10, 2.6))
    _fill(p, "#f08aa0")
    _poly(p, (47.6, 57.5), (52.4, 57.5), (50, 60.3))
    _mouth(p, a, 50, 62, w=3.4)
    _line(p, "#f4ead8", 0.9)
    for side in (-1, 1):
        for dy in (-2.5, 0.5, 3.5):
            p.drawLine(QPointF(50 + side * 12, 61 + dy * 0.4),
                       QPointF(50 + side * 29, 59 + dy + a.wig * 0.9))


def _hoot(p: QPainter, a: Pose) -> None:
    _fill(p, "#7d5a3c")
    for side in (-1, 1):  # ear tufts
        _poly(p, (50 + side * 24, 34), (50 + side * 25, 15 + a.wig * side), (50 + side * 9, 27))
        _turned(p, 50 + side * 27, 66, side * (8 + a.wig * 5),
                lambda: p.drawEllipse(QPointF(0, 0), 7, 17))
    _oval(p, 50, 56, 27, 30)
    _fill(p, "#e6c99a")
    _oval(p, 50, 70, 16, 15)
    _line(p, "#b8925f", 1.2)
    for x, y in ((44, 66), (56, 66), (50, 72), (42, 76), (58, 76)):
        path = QPainterPath(QPointF(x - 3, y))
        path.quadTo(QPointF(x, y + 3.5), QPointF(x + 3, y))
        p.drawPath(path)
    for x in (38.5, 61.5):
        _fill(p, "#fff3d6")
        _oval(p, x, 46, 11.5)
        if a.blink:
            _line(p, INK, 1.8)
            p.drawLine(QPointF(x - 5, 46), QPointF(x + 5, 46))
        else:
            _fill(p, INK)
            _oval(p, x, 46, 5)
            _fill(p, "#ffffff")
            _oval(p, x + 1.8, 44, 1.7)
        _line(p, "#2c3140", 1.7)  # spectacles
        _oval(p, x, 46, 12.2)
    _line(p, "#2c3140", 1.7)
    p.drawLine(QPointF(48, 45), QPointF(52, 45))
    _fill(p, "#f0a030")
    drop = 61.5 + a.talk * 2.8
    _poly(p, (46.3, 54), (53.7, 54), (50, drop))


def _pip(p: QPainter, a: Pose) -> None:
    for side in (-1, 1):  # flippers
        _fill(p, "#252a36")
        _turned(p, 50 + side * 24, 62, side * (-22 - a.wig * 14),
                lambda: p.drawEllipse(QPointF(0, 6), 5.5, 15))
    _fill(p, "#252a36")
    _oval(p, 50, 55, 25, 31)
    _fill(p, "#fbfbf6")
    _oval(p, 50, 64, 16.5, 21)
    _oval(p, 42, 44, 10, 10.5)
    _oval(p, 58, 44, 10, 10.5)
    _eyes(p, a, 44, gap=8.5, r=2.9)
    _cheeks(p, 51, 14, r=3.0)
    _fill(p, "#f79a2e")
    _poly(p, (45, 50.5), (55, 50.5), (50, 55 + a.talk * 2.5))
    if a.talk > 0.15:
        _fill(p, "#d97b17")
        _poly(p, (46.3, 52.2), (53.7, 52.2), (50, 57.5 + a.talk * 2.5))
    _fill(p, "#e23b4a")  # the scarf, and its end in the wind
    p.drawRoundedRect(QRectF(30, 66, 40, 7.5), 3.6, 3.6)
    _turned(p, 64, 71, -12 + a.wig * 16, lambda: p.drawRoundedRect(QRectF(-3.4, 0, 7, 17), 3, 3))
    _line(p, "#b9283a", 1.0)
    for x in (37, 44, 51, 58):
        p.drawLine(QPointF(x, 67), QPointF(x, 72.5))
    _fill(p, "#f79a2e")
    _oval(p, 42, 87, 7, 3)
    _oval(p, 58, 87, 7, 3)


def _fern(p: QPainter, a: Pose) -> None:
    _fill(p, "#3f9d54")  # a lily pad
    _oval(p, 50, 86, 34, 7)
    _fill(p, "#62c36b")
    _oval(p, 50, 72, 22, 14)
    _oval(p, 50, 56, 31, 19)
    for x in (35, 65):
        _fill(p, "#62c36b")
        _oval(p, x, 39, 11)
        _fill(p, "#fbfbf0")
        _oval(p, x, 38.5, 7.6)
        if a.blink:
            _fill(p, "#62c36b")
            _oval(p, x, 38.5, 7.8)
            _line(p, "#2f6f3a", 1.5)
            p.drawLine(QPointF(x - 5, 39.5), QPointF(x + 5, 39.5))
        else:
            _fill(p, INK)
            _oval(p, x, 39, 3.6, 4.2)
            _fill(p, "#ffffff")
            _oval(p, x + 1.2, 37.4, 1.2)
    _cheeks(p, 59, 21, r=3.6)
    _line(p, "#2f6f3a", 1.0)
    p.drawPoint(QPointF(47.5, 51))
    p.drawPoint(QPointF(52.5, 51))
    if a.talk > 0.15:
        _fill(p, "#7a2f3a")
        _oval(p, 50, 60, 9, 1.6 + a.talk * 4)
    else:
        _line(p, "#2f6f3a", 1.8)
        path = QPainterPath(QPointF(33, 57))
        path.quadTo(QPointF(50, 68), QPointF(67, 57))
        p.drawPath(path)
    _fill(p, "#f6c6d8")  # a flower on the pad
    for k in range(5):
        ang = k * 2 * math.pi / 5 + a.wig * 0.12
        _oval(p, 77 + math.cos(ang) * 2.6, 81 + math.sin(ang) * 1.6, 2.2, 1.5)
    _fill(p, "#ffd75e")
    _oval(p, 77, 81, 1.4, 1.0)


def _rusty(p: QPainter, a: Pose) -> None:
    for side in (-1, 1):
        _fill(p, "#e4732a")
        _poly(p, (50 + side * 27, 44), (50 + side * 26, 12 - a.wig * side * 1.5),
              (50 + side * 6, 32))
        _fill(p, "#2b2d38")
        _poly(p, (50 + side * 26.3, 22), (50 + side * 26, 12 - a.wig * side * 1.5),
              (50 + side * 18, 19.5))
        _fill(p, "#fbe9d2")
        _poly(p, (50 + side * 22, 38), (50 + side * 22.5, 24), (50 + side * 12, 33))
    _fill(p, "#e4732a")
    path = QPainterPath(QPointF(22, 44))
    path.quadTo(QPointF(50, 22), QPointF(78, 44))
    path.quadTo(QPointF(72, 66), QPointF(50, 80))
    path.quadTo(QPointF(28, 66), QPointF(22, 44))
    p.drawPath(path)
    _fill(p, "#fbf3e6")
    for side in (-1, 1):
        cheek = QPainterPath(QPointF(50, 80))
        cheek.quadTo(QPointF(50 + side * 21, 68), QPointF(50 + side * 28, 46))
        cheek.quadTo(QPointF(50 + side * 12, 56), QPointF(50, 58))
        cheek.closeSubpath()
        p.drawPath(cheek)
    _eyes(p, a, 47, gap=10.5, r=2.9)
    _line(p, "#9c4a14", 1.3)  # a raised eyebrow: he's thinking
    p.drawLine(QPointF(55.5, 41 - a.wig * 0.9), QPointF(64.5, 39.6 - a.wig * 1.4))
    p.drawLine(QPointF(35.5, 40.4), QPointF(44.5, 41.4))
    _fill(p, INK)
    _oval(p, 50, 63, 4.2, 3.2)
    _mouth(p, a, 50, 69.5, w=4.6)


# ---------------------------------------------------------------- the people
def _anselm(p: QPainter, a: Pose) -> None:
    _fill(p, "#6d4a2c")  # the hood, down on his shoulders
    _oval(p, 50, 70, 27, 13)
    _shoulders(p, "#86603c", top=70, half=30)
    _fill(p, "#6d4a2c")
    path = QPainterPath(QPointF(36, 73))
    path.quadTo(QPointF(50, 86), QPointF(64, 73))
    path.quadTo(QPointF(50, 79), QPointF(36, 73))
    p.drawPath(path)
    _fill(p, "#b9b3aa")  # grey hair at the sides, bald on top
    for side in (-1, 1):
        _oval(p, 50 + side * 17.5, 49, 4.2, 8.5)
    _face(p, "#f1c9a5", cy=46, r=18.5)
    _line(p, "#8f8a83", 1.3)
    for x in (41.5, 58.5):
        p.drawLine(QPointF(x - 3.6, 41.2), QPointF(x + 3.6, 40.4))
    _eyes(p, a, 46.5, gap=8.5, r=2.4)
    _cheeks(p, 53, 12.5)
    _mouth(p, a, 50, 55.5, w=6.4)
    # one of his bees, going round
    ang = a.t * 1.5
    bx, by = 50 + math.cos(ang) * 37, 26 + math.sin(ang * 2) * 7
    _fill(p, "#ffffff", 190)
    _oval(p, bx - 1, by - 2.6, 2.4, 1.7)
    _oval(p, bx + 2, by - 2.6, 2.4, 1.7)
    _fill(p, "#f6c21c")
    _oval(p, bx, by, 3.8, 2.6)
    _line(p, INK, 0.9)
    p.drawLine(QPointF(bx - 0.9, by - 2.2), QPointF(bx - 0.9, by + 2.2))
    p.drawLine(QPointF(bx + 1.3, by - 2.0), QPointF(bx + 1.3, by + 2.0))


def _marisol(p: QPainter, a: Pose) -> None:
    _fill(p, "#cfd3da")  # grey hair, in a braid over one shoulder
    _oval(p, 50, 47, 21.5, 22)
    _turned(p, 68, 62, -8 + a.wig * 5, lambda: p.drawRoundedRect(QRectF(-4, 0, 8, 24), 4, 4))
    _shoulders(p, "#27406b", top=71)
    _fill(p, "#f3c64e")
    for y in (80, 88, 96):
        _oval(p, 50, y, 1.7)
    _line(p, "#1b2e50", 1.3)
    p.drawLine(QPointF(41, 72), QPointF(50, 84))
    p.drawLine(QPointF(59, 72), QPointF(50, 84))
    _face(p, "#a56a43", cy=48, r=17.5)
    _fill(p, "#f7f5ee")  # the cap: white top, dark band, peak
    path = QPainterPath(QPointF(29, 33))
    path.quadTo(QPointF(50, 10), QPointF(71, 33))
    path.closeSubpath()
    p.drawPath(path)
    _fill(p, "#1b2e50")
    p.drawRoundedRect(QRectF(31, 30, 38, 6.5), 2, 2)
    path = QPainterPath(QPointF(33, 36.5))
    path.quadTo(QPointF(50, 44.5), QPointF(67, 36.5))
    path.closeSubpath()
    p.drawPath(path)
    _fill(p, "#f3c64e")
    _oval(p, 50, 26, 3.4)
    _eyes(p, a, 49, gap=8, r=2.5)
    _line(p, "#5d3519", 1.2)
    for side in (-1, 1):  # laughter lines
        p.drawLine(QPointF(50 + side * 13, 47.5), QPointF(50 + side * 15.4, 46.2))
    _mouth(p, a, 50, 57.5, w=6.6, inside="#5a1e28")


def _gus(p: QPainter, a: Pose) -> None:
    _shoulders(p, "#c4473a", top=71)  # a red shirt under blue overalls
    _fill(p, "#3d6aa8")
    p.drawRoundedRect(QRectF(38, 82, 24, 20), 3, 3)
    p.drawRect(QRectF(37, 72, 5, 14))
    p.drawRect(QRectF(58, 72, 5, 14))
    _fill(p, "#f3c64e")
    _oval(p, 39.5, 84, 1.6)
    _oval(p, 60.5, 84, 1.6)
    _face(p, "#e8b48c", cy=48, r=18)
    _fill(p, "#6c4a2e")
    for side in (-1, 1):  # sideburns
        p.drawRoundedRect(QRectF(50 + side * 16.5 - 2.2, 40, 4.4, 11), 2, 2)
    _fill(p, "#5f6b5a")  # a flat cap
    path = QPainterPath(QPointF(30, 37))
    path.quadTo(QPointF(34, 19), QPointF(55, 21))
    path.quadTo(QPointF(71, 23), QPointF(71, 36))
    path.closeSubpath()
    p.drawPath(path)
    _fill(p, "#4c5648")
    path = QPainterPath(QPointF(27, 37))
    path.quadTo(QPointF(40, 30), QPointF(60, 36))
    path.quadTo(QPointF(42, 41), QPointF(27, 39.5))
    path.closeSubpath()
    p.drawPath(path)
    _eyes(p, a, 47.5, gap=8, r=2.4)
    _mouth(p, a, 50, 59.5, w=4.6)
    _fill(p, "#6c4a2e")  # the moustache, which twitches
    for side in (-1, 1):
        _turned(p, 50 + side * 5.2, 55.5, side * (10 + a.wig * 5 + a.talk * 6),
                lambda: p.drawEllipse(QPointF(0, 0), 6.2, 2.5))
    # a cog from the workbench, turning
    p.save()
    p.translate(83, 27)
    p.rotate(a.t * 40)
    _fill(p, "#aab4c3")
    for k in range(8):
        p.rotate(45)
        p.drawRect(QRectF(-1.7, -8.6, 3.4, 4))
    _oval(p, 0, 0, 6)
    _fill(p, "#3c4250")
    _oval(p, 0, 0, 2.3)
    p.restore()


def _nanajo(p: QPainter, a: Pose) -> None:
    _fill(p, "#eef0f3")  # white hair and a bun
    _oval(p, 50, 21 + a.wig * 0.4, 9)
    _oval(p, 50, 44, 21.5, 20)
    _shoulders(p, "#8f6bb5", top=71)
    _fill(p, "#fbf2df")  # the apron
    p.drawRoundedRect(QRectF(39, 80, 22, 22), 3, 3)
    _line(p, "#fbf2df", 2.2)
    p.drawLine(QPointF(41, 81), QPointF(44, 72))
    p.drawLine(QPointF(59, 81), QPointF(56, 72))
    _face(p, "#f3d1b3", cy=48, r=17.5)
    _fill(p, "#eef0f3")
    path = QPainterPath(QPointF(32.5, 46))
    path.quadTo(QPointF(36, 27), QPointF(50, 30))
    path.quadTo(QPointF(64, 27), QPointF(67.5, 46))
    path.quadTo(QPointF(60, 34), QPointF(50, 36.5))
    path.quadTo(QPointF(40, 34), QPointF(32.5, 46))
    p.drawPath(path)
    _eyes(p, a, 48.5, gap=8, r=2.3)
    _line(p, "#7b6d8f", 1.4)  # round glasses
    _oval(p, 42, 48.5, 5.8)
    _oval(p, 58, 48.5, 5.8)
    p.drawLine(QPointF(47.8, 48), QPointF(52.2, 48))
    _cheeks(p, 55.5, 12, r=3.6)
    _mouth(p, a, 50, 58, w=6)
    # steam off the kettle
    _line(p, "#ffffff", 1.5)
    for k, x in enumerate((80, 86)):
        rise = (a.t * 9 + k * 9) % 18
        pen = QPen(_c("#ffffff", int(170 * (1 - rise / 18))), 1.5)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        path = QPainterPath(QPointF(x, 40 - rise))
        path.cubicTo(QPointF(x + 3, 36 - rise), QPointF(x - 3, 32 - rise), QPointF(x, 28 - rise))
        p.drawPath(path)


def _astra(p: QPainter, a: Pose) -> None:
    for k, (x, y) in enumerate(((14, 20), (88, 16), (90, 58), (11, 62), (78, 84))):  # stars
        tw = 0.5 + 0.5 * math.sin(a.t * 2.6 + k * 1.9)
        _fill(p, "#fff6c9", int(90 + 165 * tw))
        r = 1.0 + 1.3 * tw
        _poly(p, (x, y - r * 1.8), (x + r * 0.5, y - r * 0.5), (x + r * 1.8, y),
              (x + r * 0.5, y + r * 0.5), (x, y + r * 1.8), (x - r * 0.5, y + r * 0.5),
              (x - r * 1.8, y), (x - r * 0.5, y - r * 0.5))
    _shoulders(p, "#f1f3f6", top=70, half=30)
    _fill(p, "#e8743b")
    p.drawRoundedRect(QRectF(41, 84, 18, 5), 2, 2)
    _fill(p, "#c9ced8")
    p.drawRoundedRect(QRectF(37, 71, 26, 6), 3, 3)
    _fill(p, "#f1f3f6")  # the helmet
    _oval(p, 50, 45, 28)
    _fill(p, "#17213c")
    p.drawRoundedRect(QRectF(29, 28, 42, 35), 15, 15)
    _fill(p, "#c98d5e")
    _oval(p, 50, 47, 14.5, 15)
    _fill(p, "#33261f")  # hair, tucked in
    path = QPainterPath(QPointF(35.5, 45))
    path.quadTo(QPointF(37, 30), QPointF(50, 31))
    path.quadTo(QPointF(63, 30), QPointF(64.5, 45))
    path.quadTo(QPointF(58, 36.5), QPointF(50, 37.5))
    path.quadTo(QPointF(42, 36.5), QPointF(35.5, 45))
    p.drawPath(path)
    _eyes(p, a, 47, gap=6.5, r=2.2)
    _cheeks(p, 52, 9.5, r=2.6)
    _mouth(p, a, 50, 54.5, w=4.8)
    _line(p, "#ffffff", 2.0)  # light on the visor
    pen = p.pen()
    c = pen.color()
    c.setAlpha(120)
    pen.setColor(c)
    p.setPen(pen)
    p.drawArc(QRectF(32, 31, 22, 22), 100 * 16, 60 * 16)


def _wren(p: QPainter, a: Pose) -> None:
    _fill(p, "#a8532a")  # auburn hair and a ponytail
    _oval(p, 50, 48, 20.5, 21)
    _turned(p, 31, 54, 14 + a.wig * 7, lambda: p.drawRoundedRect(QRectF(-4.5, 0, 9, 22), 4.5, 4.5))
    _shoulders(p, "#5c8a4a", top=71)
    _fill(p, "#4c7540")
    _poly(p, (41, 72), (50, 82), (45, 86), (37, 76))
    _poly(p, (59, 72), (50, 82), (55, 86), (63, 76))
    _fill(p, "#f3c64e")
    p.drawRoundedRect(QRectF(60, 84, 7, 5), 1.5, 1.5)
    _face(p, "#d9a27a", cy=49, r=17)
    _fill(p, "#c8a76a")  # the hat: a wide brim, a crown with a band
    _oval(p, 50, 35, 33, 6.5)
    path = QPainterPath(QPointF(34, 35))
    path.quadTo(QPointF(35, 15), QPointF(50, 16))
    path.quadTo(QPointF(65, 15), QPointF(66, 35))
    path.closeSubpath()
    p.drawPath(path)
    _fill(p, "#6f5a34")
    p.drawRect(QRectF(34.4, 29, 31.2, 4))
    _eyes(p, a, 50, gap=7.6, r=2.3)
    _fill(p, "#b97a52", 150)  # freckles
    for x, y in ((40, 54.5), (43, 55.8), (57, 55.8), (60, 54.5)):
        _oval(p, x, y, 0.8)
    _mouth(p, a, 50, 58.5, w=5.6)
    # a leaf coming down
    fall = (a.t * 7) % 60
    p.save()
    p.translate(84 + math.sin(a.t * 1.6) * 5, 18 + fall)
    p.rotate(math.sin(a.t * 2.2) * 40)
    _fill(p, "#9bd16a", int(255 * min(1.0, (60 - fall) / 14)))
    path = QPainterPath(QPointF(-4, 0))
    path.quadTo(QPointF(0, -3.6), QPointF(4, 0))
    path.quadTo(QPointF(0, 3.6), QPointF(-4, 0))
    p.drawPath(path)
    p.restore()


FACES = {"biscuit": _biscuit, "miso": _miso, "hoot": _hoot, "pip": _pip, "fern": _fern,
         "rusty": _rusty, "anselm": _anselm, "marisol": _marisol, "gus": _gus,
         "nanajo": _nanajo, "astra": _astra, "wren": _wren}
# the colour behind each face
BACKDROP = {"biscuit": "#3d6fb3", "miso": "#7a4fa0", "hoot": "#2f7a6b", "pip": "#3f8fc4",
            "fern": "#2d6f8f", "rusty": "#3d7a4c", "anselm": "#4f7a3a", "marisol": "#2e8f9c",
            "gus": "#8a5a2f", "nanajo": "#b0577a", "astra": "#2b2f63", "wren": "#3f6f8f"}


def draw(p: QPainter, member_id: str, rect: QRectF, a: Pose, backdrop: bool = True) -> None:
    """Paint one cast member into `rect` (kept square, centred)."""
    face = FACES.get(member_id)
    if face is None:
        return
    side = min(rect.width(), rect.height())
    if side <= 4:
        return
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    p.translate(rect.center().x() - side / 2, rect.center().y() - side / 2)
    p.scale(side / 100.0, side / 100.0)
    clip = QPainterPath()
    clip.addEllipse(QPointF(50, 50), 49, 49)
    if backdrop:
        _fill(p, BACKDROP.get(member_id, "#3a4a6a"))
        p.drawPath(clip)
        _fill(p, "#ffffff", 22)
        _oval(p, 50, 30, 40, 26)
    p.setClipPath(clip)
    p.translate(0, a.bob)
    face(p, a)
    p.restore()


def draw_anyone(p: QPainter, rect: QRectF, a: Pose) -> None:
    """A plain smiling face: "nobody picked yet", for the Simple view's button."""
    side = min(rect.width(), rect.height())
    if side <= 4:
        return
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    p.translate(rect.center().x() - side / 2, rect.center().y() - side / 2)
    p.scale(side / 100.0, side / 100.0)
    _fill(p, theme.ACCENT or "#33ff8a", 60)
    _oval(p, 50, 50, 49)
    p.translate(0, a.bob)
    _fill(p, theme.ACCENT or "#33ff8a")
    _oval(p, 50, 50, 30)
    _eyes(p, a, 44, gap=11, r=3.6, shine=False)
    _mouth(p, a, 50, 58, w=11)
    p.restore()


# ---------------------------------------------------------------- one small face
class CastPortrait(QWidget):
    """One face that keeps moving while it shows. Click it and `clicked` fires."""
    clicked = Signal()

    def __init__(self, size: int = 44, parent=None) -> None:
        super().__init__(parent)
        self.member_id = ""
        self.talking = False
        self.motion = True
        self._t0 = time.monotonic()
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self._timer = QTimer(self, interval=TICK_MS, timeout=self.update)

    def set_member(self, member_id: str) -> None:
        if member_id != self.member_id:
            self.member_id = member_id
            self.update()

    def set_talking(self, on: bool) -> None:
        if on != self.talking:
            self.talking = on
            self.update()

    def showEvent(self, event) -> None:  # noqa: N802  (Qt's name)
        if self.motion:
            self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        t = (time.monotonic() - self._t0) if self.motion else 0.6
        a = pose(t, 0, self.talking and self.motion)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.member_id:
            draw(p, self.member_id, r, a)
        else:
            draw_anyone(p, r, a)
        p.end()


# ---------------------------------------------------------------- the grid
class CastPicker(QWidget):
    """Everyone in the cast, each moving a little. Arrows and Enter, or a click, choose;
    Esc goes back. `chosen` carries the member's id, `put_away` asks for the plain model."""
    chosen = Signal(str)
    put_away = Signal()
    closed = Signal()

    TITLE = "Who would you like to talk to?"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.members = list(cast.CAST)
        self.index = 0
        self.current = ""  # the member in use now ('' for none)
        self.motion = True
        self._t0 = time.monotonic()
        self._tiles: list[QRectF] = []
        self._away = QRectF()
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.ArrowCursor)
        self.setAccessibleName("The cast: pick a character to talk to")
        self._timer = QTimer(self, interval=TICK_MS, timeout=self.update)

    # -- what it is told
    def set_current(self, member_id: str) -> None:
        self.current = member_id or ""
        if member_id in cast.BY_ID:
            self.index = self.members.index(cast.BY_ID[member_id])
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802  (Qt's name)
        if self.motion:
            self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    # -- layout
    def _layout(self) -> tuple[int, float, float, QRectF]:
        """(columns, tile width, tile height, the grid's area): the arrangement that
        gives the biggest faces in this space."""
        w, h = float(self.width()), float(self.height())
        fm = QFontMetricsF(self._font(1.25, True))
        top = fm.height() * 1.9 + 8
        bottom = QFontMetricsF(self._font(0.85)).height() * 1.8 + 6
        area = QRectF(10, top, max(40.0, w - 20), max(40.0, h - top - bottom))
        n = len(self.members)
        best = (4, -1.0)
        for cols in (6, 4, 3, 2):
            rows = math.ceil(n / cols)
            tw, th = area.width() / cols, area.height() / rows
            face = min(tw - 18, th - 8 - self._caption_height(tw - 8) - 10)
            if face > best[1]:
                best = (cols, face)
        cols = best[0]
        rows = math.ceil(n / cols)
        return cols, area.width() / cols, area.height() / rows, area

    def _font(self, scale: float = 1.0, bold: bool = False) -> QFont:
        f = QFont(self.font())
        base = f.pointSizeF() if f.pointSizeF() > 0 else 10.0
        f.setPointSizeF(max(6.5, base * scale))
        f.setBold(bold)
        return f

    def _name_font(self, width: float) -> QFont:
        """The biggest of three sizes at which every name fits a tile this wide."""
        for scale in (1.0, 0.9, 0.8):
            f = self._font(scale, True)
            fm = QFontMetricsF(f)
            if all(fm.horizontalAdvance(m.name) <= width - 4 for m in self.members):
                break
        return f

    def _caption_height(self, width: float) -> float:
        """Room under a face for the name and the longest line, wrapped at this width."""
        line_f = QFontMetricsF(self._font(0.8))
        box = QRectF(0, 0, max(20.0, width - 6), 1000)
        tallest = max(line_f.boundingRect(box, Qt.AlignHCenter | Qt.TextWordWrap, m.line).height()
                      for m in self.members)
        return QFontMetricsF(self._name_font(width)).height() + min(tallest, line_f.height() * 3) + 4

    def _place(self) -> None:
        cols, tw, th, area = self._layout()
        self._cols = cols
        self._tiles = [QRectF(area.left() + (i % cols) * tw, area.top() + (i // cols) * th,
                              tw, th).adjusted(4, 4, -4, -4)
                       for i in range(len(self.members))]

    def member_at(self, pos) -> int:
        self._place()
        for i, r in enumerate(self._tiles):
            if r.contains(QPointF(pos)):
                return i
        return -1

    # -- keys and the mouse
    def keyPressEvent(self, event) -> None:  # noqa: N802
        self._place()
        key, n, cols = event.key(), len(self.members), getattr(self, "_cols", 4)
        if key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.chosen.emit(self.members[self.index].id)
        elif key == Qt.Key_Escape:
            self.closed.emit()
        elif key in (Qt.Key_Backspace, Qt.Key_Delete) and self.current:
            self.put_away.emit()
        elif key == Qt.Key_Right:
            self.index = (self.index + 1) % n
        elif key == Qt.Key_Left:
            self.index = (self.index - 1) % n
        elif key == Qt.Key_Down:
            self.index = self.index + cols if self.index + cols < n else self.index % cols
        elif key == Qt.Key_Up:
            self.index = (self.index - cols if self.index - cols >= 0 else
                          min(n - 1, self.index + cols * ((n - 1 - self.index) // cols)))
        elif key == Qt.Key_Home:
            self.index = 0
        elif key == Qt.Key_End:
            self.index = n - 1
        else:
            event.ignore()  # Alt+1..8 and the rest belong to the window
            return
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        i = self.member_at(event.position())
        over_away = bool(self.current) and self._away.contains(event.position())
        self.setCursor(Qt.PointingHandCursor if i >= 0 or over_away else Qt.ArrowCursor)
        if i >= 0 and i != self.index:
            self.index = i
            self.update()
        if i >= 0:
            m = self.members[i]
            self.setToolTip(f"{m.name}: {m.line.lower()}. Good for {m.good_for}.")

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        if self.current and self._away.contains(event.position()):
            self.put_away.emit()
            return
        i = self.member_at(event.position())
        if i >= 0:
            self.index = i
            self.chosen.emit(self.members[i].id)

    # -- drawing
    def paintEvent(self, _event) -> None:  # noqa: N802
        self._place()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        bg = QColor(theme.VIEW_BG or "#060a07")
        bg.setAlpha(255)
        p.fillRect(self.rect(), bg)
        accent = QColor(theme.ACCENT or theme.GREEN or "#33ff8a")
        text = QColor(theme.GREEN or "#33ff8a")
        dim = QColor(theme.DIM or "#6f7f74")
        t = (time.monotonic() - self._t0) if self.motion else 0.6

        p.setFont(self._font(1.25, True))
        p.setPen(text)
        head = QRectF(12, 6, self.width() - 24, QFontMetricsF(p.font()).height() * 1.6)
        p.drawText(head, Qt.AlignLeft | Qt.AlignVCenter, self.TITLE)

        tile_w = self._tiles[0].width() if self._tiles else 100.0
        name_f, line_f = self._name_font(tile_w), self._font(0.8)
        cap = self._caption_height(tile_w)
        for i, (m, r) in enumerate(zip(self.members, self._tiles)):
            picked = i == self.index
            using = m.id == self.current
            face_side = max(8.0, min(r.width() - 10, r.height() - cap - 8))
            # the face and its caption sit in the middle of the tile; the frame hugs them
            top = r.top() + max(0.0, (r.height() - face_side - cap - 10) / 2)
            box = QRectF(r.left(), top, r.width(), face_side + cap + 10)
            face = QRectF(r.center().x() - face_side / 2, top + 5, face_side, face_side)
            if picked or using:
                fill = QColor(accent)
                fill.setAlpha(34 if picked else 16)
                p.setPen(QPen(accent, 2.0 if picked else 1.2))
                p.setBrush(fill)
                p.drawRoundedRect(box, 12, 12)
            draw(p, m.id, face, pose(t, i, talking=False, lively=picked and self.motion))
            p.setPen(text)
            p.setFont(name_f)
            name_r = QRectF(r.left() + 2, face.bottom() + 3, r.width() - 4,
                            QFontMetricsF(name_f).height())
            p.drawText(name_r, Qt.AlignHCenter | Qt.AlignVCenter,
                       QFontMetricsF(name_f).elidedText(m.name, Qt.ElideRight, name_r.width()))
            p.setPen(accent if using else dim)
            p.setFont(line_f)
            line_r = QRectF(r.left() + 3, name_r.bottom(), r.width() - 6,
                            max(4.0, box.bottom() - name_r.bottom() - 2))
            p.drawText(line_r, Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap,
                       "talking with you now" if using else m.line)

        p.setFont(self._font(0.85))
        fm = QFontMetricsF(p.font())
        foot = QRectF(12, self.height() - fm.height() * 1.6 - 4, self.width() - 24,
                      fm.height() * 1.6)
        hint = "Click, or arrows and Enter: start talking  ·  Esc: back to the chat"
        self._away = QRectF()
        if self.current:
            label = "PUT AWAY: the model as itself"
            w = fm.horizontalAdvance(label) + 18
            self._away = QRectF(foot.right() - w, foot.top() + 1, w, foot.height() - 2)
            p.setPen(QPen(accent, 1.2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(self._away, 6, 6)
            p.setPen(accent)
            p.drawText(self._away, Qt.AlignCenter, label)
            foot.setRight(self._away.left() - 8)
        p.setPen(dim)
        p.drawText(foot, Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(hint, Qt.ElideRight, foot.width()))
        p.end()


class CastDialog(QDialog):
    """The picker in a window of its own, for the Simple view (which has no channels)."""

    def __init__(self, win) -> None:
        super().__init__(win)
        self.setObjectName("castWindow")
        self.setWindowTitle("Talk to a character")
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.resize(760, 560)
        self.picker = CastPicker(self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.picker)
        self.picker.closed.connect(self.reject)
