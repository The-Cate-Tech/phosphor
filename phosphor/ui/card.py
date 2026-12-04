# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""/card: a picture of a benchmark run, for posting.

1200 × 630 (the size social sites preview), drawn like the CRT: phosphor-green text on
a dark tube with scanlines. Everything that decides the number is printed on it (model
and quantization, engine and build, context, how many runs, the card and its PCIe link,
the CPU, RAM and OS) so a number on the card can be compared with someone else's.
Nothing private goes on it: no user or computer name, no paths.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen, \
    QRadialGradient

from .. import brand
from . import theme
from ..config import DATA_DIR

W, H = 1200, 630


STATE_PATH = DATA_DIR / "card.json"  # the folder the last stats image went to


def downloads_dir() -> Path:
    """This user's Downloads folder, by the desktop's own name for it (XDG user dirs:
    "Téléchargements", "Descargas"... on other languages), else ~/Downloads, else home."""
    try:
        from PySide6.QtCore import QStandardPaths
        found = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        if found and Path(found).is_dir():
            return Path(found)
    except Exception:
        pass
    plain = Path.home() / "Downloads"
    return plain if plain.is_dir() else Path.home()


def card_dir() -> Path:
    """Where a stats image goes: the folder you saved the last one to, else Downloads."""
    try:
        folder = Path(json.loads(STATE_PATH.read_text()).get("folder", ""))
        if str(folder) not in ("", ".") and folder.is_dir():
            return folder
    except (OSError, ValueError, AttributeError):
        pass
    return downloads_dir()


def remember_dir(folder: Path) -> None:
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps({"folder": str(folder)}))
    except OSError:
        pass


def default_name() -> str:
    return "phosphor-stats-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".png"


def card_lines(d: dict) -> dict:
    """The text on the card, from plain data (kept separate so it can be tested):
    d: model, quant, params, arch, engine, build, context, mode, runs, tok_s, prompt_tok_s,
    first_token_s, counts, gpu, gpu_mem, pcie_now (one link, or "Gen4 x16 + Gen3 x4" for a
    split model), pcie_max, power_avg, temp_max, cpu, cpu_gen, cpu_util (% busy during the
    run), ram_gb, model_ram_gb (the model's weights held in system RAM), distro, version,
    date."""
    model = d.get("model") or "?"
    params = d.get("params") or ""
    if params.rstrip("BbMm") in ("0", "0.0"):
        params = ""  # too small to say anything (a test model)
    bits = [b for b in (params, d.get("quant"), d.get("arch")) if b]
    engine = d.get("engine") or "?"
    if d.get("build"):
        engine += f" {d['build']}"
    runs = d.get("runs") or 1
    how = (f"/bench full, median of {runs}" if d.get("mode") == "full" and runs > 1
           else "/bench, one run")
    eng_line = engine + (f" · context {d['context']:,}" if d.get("context") else "") + f" · {how}"
    second = []
    if d.get("prompt_tok_s"):
        second.append(f"{d['prompt_tok_s']:,.0f} tok/s reading")
    if d.get("first_token_s") is not None:
        second.append(f"first word {d['first_token_s']:.2f} s")
    second.append("exact count" if d.get("counts") == "server" else "estimated count")
    total, on = d.get("layers_total") or 0, d.get("layers_on_gpu")
    if total and on is not None:
        # where the layers ran: a model partly in system RAM is slow for that reason, and
        # a number without this can't be compared with one that ran wholly on the card.
        # (llama.cpp keeps the token table in RAM always; layers are what counts.)
        second.append(f"all {total} layers on the GPU" if on >= total
                      else f"{total - on} of {total} layers in system RAM")
    gpu = []
    if d.get("gpu"):
        gpu.append(d["gpu"] + (f" {d['gpu_mem']}" if d.get("gpu_mem") else ""))
        if d.get("pcie_now"):
            gpu.append(f"PCIe {d['pcie_now']}" + (f" (max {d['pcie_max']})"
                                                   if d.get("pcie_max") and d["pcie_max"] != d["pcie_now"] else ""))
        if d.get("power_avg"):
            gpu.append(f"{d['power_avg']:.0f} W avg")
        if d.get("temp_max"):
            gpu.append(f"{d['temp_max']:.0f}°C max")
    cpu = [d.get("cpu") or "?"]
    if d.get("cpu_gen"):
        cpu[0] += f", {d['cpu_gen']}"
    if d.get("cpu_util") is not None:
        # what the processor did during the run: with experts or layers in system RAM it
        # does real work, and that is part of the number
        cpu.append(f"{d['cpu_util']:.0f}% busy")
    if d.get("ram_gb"):
        ram = f"{d['ram_gb']:.0f} GB RAM"
        if d.get("model_ram_gb") and d["model_ram_gb"] >= 0.1:
            ram += f" ({d['model_ram_gb']:.1f} GB of the model in it)"
        cpu.append(ram)
    if d.get("distro"):
        cpu.append(d["distro"])
    return {
        "title": "PHOSPHOR · LOCAL AI BENCHMARK",
        "date": d.get("date") or datetime.now().strftime("%Y-%m-%d"),
        "model": model, "model_bits": " · ".join(bits), "engine": eng_line,
        "big": f"{d['tok_s']:.1f}" if d.get("tok_s") else "-",
        "big_unit": "tok/s generating", "second": " · ".join(second),
        "gpu": " · ".join(gpu) or "no graphics card used",
        "cpu": " · ".join(cpu),
        "foot": " · ".join([brand.name(d.get("version") or None)] + brand.links()
                           + ["runs entirely on this computer"]),
    }


def render(d: dict, path: Path) -> Path:
    """Draw the card in the current look (theme.CURRENT) and save it as a PNG."""
    t = card_lines(d)
    style = theme.CASE
    green, dim, amber = (theme.color(theme.CARD_TEXT), theme.color(theme.CARD_DIM),
                         theme.color(theme.CARD_HOT))
    img = QImage(W, H, QImage.Format_RGB32)
    img.fill(theme.color(theme.CARD_FRAME))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    tube = QRectF(28, 28, W - 56, H - 56)
    if style in ("crt", "neon"):
        # the tube: a rounded dark screen with a soft glow in the middle
        glow = QRadialGradient(W / 2, H / 2, W * 0.65)
        glow.setColorAt(0.0, theme.color(theme.CARD_GLOW))
        glow.setColorAt(1.0, theme.color(theme.CARD_DARK))
        p.setPen(QPen(theme.color(theme.CARD_RIM), 6 if style == "crt" else 2))
        p.setBrush(glow)
        p.drawRoundedRect(tube, 36, 36)
        if style == "neon":
            for width, alpha in ((14, 30), (8, 60)):
                p.setPen(QPen(theme.color(theme.CARD_RIM, alpha), width))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(tube, 36, 36)
    elif style == "glass":
        # frosted glass over a soft colour field
        field = QLinearGradient(0, 0, W, H)
        field.setColorAt(0.0, theme.color(theme.CARD_GLOW))
        field.setColorAt(0.55, theme.color(theme.CARD_FRAME))
        field.setColorAt(1.0, QColor("#2a2348"))
        p.fillRect(QRectF(0, 0, W, H), field)
        for cx, cy, r, c in ((W * 0.18, H * 0.2, 260, QColor(120, 170, 255, 70)),
                             (W * 0.85, H * 0.85, 300, QColor(190, 120, 255, 60))):
            blob = QRadialGradient(cx, cy, r)
            blob.setColorAt(0, c)
            blob.setColorAt(1, QColor(0, 0, 0, 0))
            p.fillRect(QRectF(0, 0, W, H), blob)
        p.setPen(QPen(QColor(255, 255, 255, 70), 1.5))
        p.setBrush(QColor(255, 255, 255, 22))
        p.drawRoundedRect(tube, 28, 28)
    else:  # flat
        p.setPen(QPen(theme.color(theme.CARD_RIM), 1.5))
        p.setBrush(theme.color(theme.CARD_DARK))
        p.drawRoundedRect(tube, 20, 20)

    mono = style in ("crt", "neon")
    bloom = theme.color(theme.CARD_BLOOM)

    def font(px: int, bold: bool = False) -> QFont:
        f = QFont()
        f.setFamilies(["DejaVu Sans Mono", "Noto Sans Mono"] if mono
                      else ["Inter", "Noto Sans", "Cantarell", "DejaVu Sans"])
        f.setStyleHint(QFont.Monospace if mono else QFont.SansSerif)
        f.setPixelSize(px)
        f.setBold(bold)
        return f

    def text(x, y, s, px, color=green, bold=False, align=Qt.AlignLeft, w=W - 160):
        p.setFont(font(px, bold))
        # a faint bloom under bright text, like phosphor
        if color == green and bloom.alpha():
            p.setPen(bloom)
            p.drawText(QRectF(x + 1, y - px + 1, w, px * 1.4), align | Qt.AlignVCenter, s)
        p.setPen(color)
        p.drawText(QRectF(x, y - px, w, px * 1.4), align | Qt.AlignVCenter, s)

    def fit(s: str, px: int, w: int) -> int:
        """Shrink a line until it fits the width."""
        while px > 12:
            p.setFont(font(px))
            if p.fontMetrics().horizontalAdvance(s) <= w:
                return px
            px -= 1
        return px

    x = 80
    text(x, 92, t["title"], 22, dim, True)
    text(x, 92, t["date"], 22, dim, align=Qt.AlignRight)
    p.setPen(QPen(dim, 1))
    p.drawLine(x, 112, W - 80, 112)
    text(x, 158, t["model"], fit(t["model"], 34, W - 160), green, True)
    if t["model_bits"]:
        text(x, 194, t["model_bits"], 20, dim)
    text(x, 228, t["engine"], fit(t["engine"], 20, W - 160), dim)
    text(x, 350, t["big"], 112, green, True, Qt.AlignHCenter)
    text(x, 400, t["big_unit"], 26, green, False, Qt.AlignHCenter)
    if t["second"]:
        text(x, 440, t["second"], 22, amber, False, Qt.AlignHCenter)
    text(x, 500, "GPU  " + t["gpu"], fit("GPU  " + t["gpu"], 20, W - 160), green)
    text(x, 532, "CPU  " + t["cpu"], fit("CPU  " + t["cpu"], 20, W - 160), green)
    p.setPen(QPen(dim, 1))
    p.drawLine(x, 552, W - 80, 552)
    text(x, 580, t["foot"], fit(t["foot"], 18, W - 160), dim)
    if style in ("crt", "neon"):
        # scanlines over the tube
        p.setClipRect(tube)
        p.setPen(QPen(QColor(0, 0, 0, 70 if style == "crt" else 45), 1))
        for y in range(int(tube.top()), int(tube.bottom()), 3):
            p.drawLine(int(tube.left()), y, int(tube.right()), y)
        shade = QLinearGradient(0, tube.top(), 0, tube.bottom())
        shade.setColorAt(0.0, QColor(255, 255, 255, 10))
        shade.setColorAt(0.5, QColor(0, 0, 0, 0))
        shade.setColorAt(1.0, QColor(0, 0, 0, 60))
        p.fillRect(tube, shade)
    p.end()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not img.save(str(path), "PNG"):
        raise OSError(f"could not write {path}")
    return path
