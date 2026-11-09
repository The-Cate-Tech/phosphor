# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Offscreen GUI run: launches a fake monitor in the CRT, sends a typed message to
a mock Strata, wiggles the scope, then saves a screenshot.

QT_QPA_PLATFORM=offscreen python tests/gui_smoke.py out.png [green|amber|color]
"""

import faulthandler
import signal
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).parent)]

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from mock_strata import serve  # noqa: E402
from phosphor import config, hardware  # noqa: E402
from phosphor.plugins import load_registry  # noqa: E402
from phosphor.ui.window import MainWindow  # noqa: E402

faulthandler.register(signal.SIGUSR1, all_threads=True)
out_png = sys.argv[1] if len(sys.argv) > 1 else "screenshot.png"
mode = sys.argv[2] if len(sys.argv) > 2 else "color"

style = sys.argv[3] if len(sys.argv) > 3 else "tags"
srv, _, url = serve(style, delay=0.02)
cfg = config.load(Path("/nonexistent.toml"))
cfg["strata"]["url"] = url
cfg["strata"]["command"] = f"{sys.executable} {Path(__file__).parent / 'fake_monitor.py'} 30"
cfg["tts"]["backend"] = "none"
cfg["ui"]["boot_animation"] = False
cfg["ui"]["phosphor"] = mode
cfg["stt"]["preload"] = False  # no Hugging Face access in the test box
cfg["ui"]["crt_follow"] = not (len(sys.argv) > 4 and sys.argv[4] == "ch1")

hw = hardware.Hardware(
    cpu_model="AMD Ryzen 7 7735HS with Radeon Graphics", physical_cores=8, threads=16,
    avx2=True, ram_gb=30.6,
    gpus=hardware.parse_nvidia_smi(
        "0, NVIDIA GeForce RTX 4060 Laptop GPU, 8188, 7900, 87, 61, [N/A], [N/A], 615.71.10"))


class FakeBox:
    """Stand-in web tools so the screenshot shows a lookup without the internet."""
    tools = {"web_search": 1}

    def specs(self):
        return [{"type": "function", "function": {"name": "web_search"}}]

    def cue(self, name):
        return "Searching the web."

    def call(self, name, args, cancel=None):
        return "[1] Laudato si' (24 May 2015) | Francis\n    https://www.vatican.va/..."


app = QApplication(sys.argv)
win = MainWindow(cfg, load_registry(), hw=hw)
win.engine.toolbox = FakeBox()
win.sampler._timer.stop()
win.gauges.update_data({"cpu_util": 34.0, "cpu_temp": 71.5, "ram_used": 24.5,
                        "gpus": hw.gpus})
win.resize(1440, 900)
win.show()
errors = []
win.bridge.error.connect(errors.append)


_k = [0]


def wiggle_step():
    """Feed the mic scope and the voice display like live audio (30 frames a second)."""
    k = _k[0] = _k[0] + 1
    t = (np.arange(480) + k * 480) / 16000
    frame = (0.18 * np.sin(2 * np.pi * 180 * t) * (1 + 0.6 * np.sin(2 * np.pi * 9 * t))
             * 32767).astype(np.int16)
    win.scope.push(frame)
    win.scope.set_level(0.07, 0.02)
    # "speech" for the voice display: syllable-shaped bursts
    rate = 22050
    tt = (np.arange(882) + k * 882) / rate
    env = abs(np.sin(2 * np.pi * 2.3 * tt)) * (0.4 + 0.6 * abs(np.sin(2 * np.pi * 0.7 * tt)))
    voice = (env * 0.35 * (np.sin(2 * np.pi * 140 * tt) + 0.5 * np.sin(2 * np.pi * 420 * tt))
             * 32767).astype(np.int16)
    win.voice_wave.push(voice)


_feeder = QTimer(interval=33, timeout=wiggle_step)


def wiggle():
    _feeder.start()
    win.lamps.set_state("speaking")


QTimer.singleShot(400, win._launch)
QTimer.singleShot(2000, lambda: (win.input.setText(
    "what does Laudato Si say about creation?" if style == "tool"
    else "what is a mixture of experts model?"),
                                 win._send_typed()))
QTimer.singleShot(4200, wiggle)


def type_prompt():
    # crt_chat_shot: leave a half-typed question at the CH2 prompt for the picture
    win.term.chat_buffer = "and what did he say about work?"


QTimer.singleShot(4300, type_prompt)


def shoot():
    win.gauges.update_data({"cpu_util": 34.0, "cpu_temp": 71.5, "ram_used": 24.5,
                            "gpus": hw.gpus})
    win.grab().save(out_png)
    print("saved", out_png, "running:", win.term.running, "errors:", errors)
    print("transcript:", win.log.toPlainText()[:400].replace("\n", " | "))
    win.term.terminate()
    win.closeEvent = lambda e: (win.engine.shutdown(), e.accept())
    app.quit()


QTimer.singleShot(5200, shoot)
app.exec()
srv.shutdown()
