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
from phosphor import config  # noqa: E402
from phosphor.plugins import load_registry  # noqa: E402
from phosphor.ui.window import MainWindow  # noqa: E402

faulthandler.register(signal.SIGUSR1, all_threads=True)
out_png = sys.argv[1] if len(sys.argv) > 1 else "screenshot.png"
mode = sys.argv[2] if len(sys.argv) > 2 else "color"

srv, _, url = serve("tags", delay=0.02)
cfg = config.load(Path("/nonexistent.toml"))
cfg["strata"]["url"] = url
cfg["strata"]["command"] = f"{sys.executable} {Path(__file__).parent / 'fake_monitor.py'} 30"
cfg["tts"]["backend"] = "none"
cfg["ui"]["boot_animation"] = False
cfg["ui"]["phosphor"] = mode

app = QApplication(sys.argv)
win = MainWindow(cfg, load_registry())
win.resize(1440, 860)
win.show()
errors = []
win.bridge.error.connect(errors.append)


def wiggle():
    t = np.arange(480) / 16000
    frame = (0.18 * np.sin(2 * np.pi * 180 * t) * (1 + 0.6 * np.sin(2 * np.pi * 9 * t))
             * 32767).astype(np.int16)
    for _ in range(12):
        win.scope.push(frame)
        win.scope.set_level(0.07, 0.02)
    win.lamps.set_state("speaking")


QTimer.singleShot(400, win._launch)
QTimer.singleShot(1200, lambda: (win.input.setText("what is a mixture of experts model?"),
                                 win._send_typed()))
QTimer.singleShot(3200, wiggle)


def shoot():
    win.grab().save(out_png)
    print("saved", out_png, "running:", win.term.running, "errors:", errors)
    print("transcript:", win.log.toPlainText()[:400].replace("\n", " | "))
    win.term.terminate()
    win.closeEvent = lambda e: (win.engine.shutdown(), e.accept())
    app.quit()


QTimer.singleShot(4000, shoot)
app.exec()
srv.shutdown()
