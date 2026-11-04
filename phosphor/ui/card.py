"""/card: a picture of a benchmark run, for posting.

1200 × 630 (the size social sites preview), drawn like the CRT: phosphor-green text on
a dark tube with scanlines. Everything that decides the number is printed on it (model
and quantization, engine and build, context, how many runs, the card and its PCIe link,
the CPU, RAM and OS) so a number on the card can be compared with someone else's.
Nothing private goes on it: no user or computer name, no paths.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen, \
    QRadialGradient

from .. import brand
from ..config import DATA_DIR

W, H = 1200, 630
GREEN = QColor(80, 255, 140)
DIM = QColor(70, 160, 100)
AMBER = QColor(255, 190, 80)
BG = QColor(6, 14, 9)


def card_dir() -> Path:
    pics = Path.home() / "Pictures"
    return pics / "Phosphor" if pics.is_dir() else DATA_DIR / "cards"


def card_lines(d: dict) -> dict:
    """The text on the card, from plain data (kept separate so it can be tested):
    d: model, quant, params, arch, engine, build, context, mode, runs, tok_s, prompt_tok_s,
    first_token_s, counts, gpu, gpu_mem, pcie_now, pcie_max, power_avg, temp_max,
    cpu, cpu_gen, ram_gb, distro, version, date."""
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
    if d.get("ram_gb"):
        cpu.append(f"{d['ram_gb']:.0f} GB RAM")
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
    t = card_lines(d)
    img = QImage(W, H, QImage.Format_RGB32)
    img.fill(QColor(20, 18, 14))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    # the tube: a rounded dark screen with a soft glow in the middle
    tube = QRectF(28, 28, W - 56, H - 56)
    glow = QRadialGradient(W / 2, H / 2, W * 0.65)
    glow.setColorAt(0.0, QColor(10, 30, 18))
    glow.setColorAt(1.0, QColor(2, 6, 4))
    p.setPen(QPen(QColor(50, 46, 38), 6))
    p.setBrush(glow)
    p.drawRoundedRect(tube, 36, 36)

    def font(px: int, bold: bool = False) -> QFont:
        f = QFont("DejaVu Sans Mono")
        f.setStyleHint(QFont.Monospace)
        f.setPixelSize(px)
        f.setBold(bold)
        return f

    def text(x, y, s, px, color=GREEN, bold=False, align=Qt.AlignLeft, w=W - 160):
        p.setFont(font(px, bold))
        # a faint bloom under bright text, like phosphor
        if color == GREEN:
            p.setPen(QColor(40, 140, 80, 90))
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
    text(x, 92, t["title"], 22, DIM, True)
    text(x, 92, t["date"], 22, DIM, align=Qt.AlignRight)
    p.setPen(QPen(DIM, 1))
    p.drawLine(x, 112, W - 80, 112)
    text(x, 158, t["model"], fit(t["model"], 34, W - 160), GREEN, True)
    if t["model_bits"]:
        text(x, 194, t["model_bits"], 20, DIM)
    text(x, 228, t["engine"], fit(t["engine"], 20, W - 160), DIM)
    text(x, 350, t["big"], 112, GREEN, True, Qt.AlignHCenter)
    text(x, 400, t["big_unit"], 26, GREEN, False, Qt.AlignHCenter)
    if t["second"]:
        text(x, 440, t["second"], 22, AMBER, False, Qt.AlignHCenter)
    text(x, 500, "GPU  " + t["gpu"], fit("GPU  " + t["gpu"], 20, W - 160), GREEN)
    text(x, 532, "CPU  " + t["cpu"], fit("CPU  " + t["cpu"], 20, W - 160), GREEN)
    p.setPen(QPen(DIM, 1))
    p.drawLine(x, 552, W - 80, 552)
    text(x, 580, t["foot"], fit(t["foot"], 18, W - 160), DIM)
    # scanlines over the tube
    p.setClipRect(tube)
    p.setPen(QPen(QColor(0, 0, 0, 70), 1))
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
