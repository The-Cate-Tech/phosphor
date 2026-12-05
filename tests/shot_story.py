# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Screenshots for the README's characters section (0.18): a role-play on the full panel
with 🎭 CHARACTER lit, the character editor beside it, and the same story in the Simple
view with its ⚙ menu open. MODERN look.

QT_QPA_PLATFORM=offscreen python tests/shot_story.py docs/

The model is a stand-in that answers with fixed lines (the sandbox has no GPU); the
window, the card, the editor and the menus are the real ones.
"""

import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = Path(tempfile.mkdtemp())
os.environ["XDG_DATA_HOME"] = str(tmp / "data")
(tmp / "data" / "phosphor").mkdir(parents=True)
(tmp / "data" / "phosphor" / "look.json").write_text('{"theme": "modern"}')

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import mock_strata  # noqa: E402
from phosphor import config, hardware, models, story  # noqa: E402
from phosphor.plugins import load_registry  # noqa: E402
from phosphor.ui import window as window_mod  # noqa: E402

out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
models.discover_lmstudio = lambda *a, **k: []
HW = hardware.Hardware(cpu_model="AMD Ryzen 9 5900X 12-Core Processor", physical_cores=12,
                       threads=24, avx2=True, ram_gb=125.7, cpu_vendor="amd",
                       distro="Rocky Linux 10.3", distro_id="rocky", gpus=[])
hardware.query_gpus = lambda timeout=3.0: []

# the stand-in model's part of the scene
mock_strata.THOUGHT = "Ana stays cold. She wants the ledger, and she knows he's lying."
mock_strata.ANSWER = (
    "Ana doesn't sit. She flips the file open and turns it around so the photograph faces "
    "him: a Buick, trunk open, under the sodium lights of the Delgado warehouse.\n\n"
    "\"You swear a lot for an accountant, friend.\" She taps the picture. \"That's your "
    "car. That's your ledger page in my evidence bag. You've got thirty seconds to tell me "
    "who you were meeting before I stop being the nice one.\"")

srv, _, url = mock_strata.serve("tags")
cfg = config.load(Path("/nonexistent.toml"))
cfg["strata"]["url"] = url
cfg["tts"]["backend"] = "none"
cfg["ui"]["boot_animation"] = False
cfg["stt"]["preload"] = False

ANA = story.Card(
    name="Ana Ruiz", mode="roleplay", you_name="Marcus Hale",
    who="A night-shift homicide detective in 1987 Miami, twelve years on the job.",
    voice="Short sentences. Dry. Calls everyone 'friend' when she's angry.",
    wants="To close the Delgado case before her captain buries it.",
    never="Takes a bribe. Raises her voice.",
    world="1987 Miami: neon, humidity, cocaine money, a department half on the take.",
    scene="The interrogation room, 3 a.m. The air conditioning is broken.",
    you="A nervous accountant who knows where the money went.",
    opening="Ana drops a file on the table. \"Sit.\"",
    memory="Marcus was picked up outside the Delgado warehouse with a ledger page.")
story.save(ANA)
story.save(story.Card(name="Brother Cadfael", mode="cowrite",
                      who="A Benedictine monk and herbalist in 1140s Shrewsbury."))
story.save(story.Card(name="Night Shift", mode="screenplay",
                      scene="A 24-hour diner on the Tamiami Trail."))

app = QApplication(sys.argv)
win = window_mod.MainWindow(cfg, load_registry(), hw=HW)
win.resize(1440, 900)
win.show()


def pump(pred, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.01)
    return False


def snap(widget, file: str, menu=None) -> None:
    pm = widget.grab()
    if menu is not None:  # a menu is its own window: draw it under its button
        btn = win.simple.gear_btn
        mp = menu.grab()
        mp = mp.scaled(mp.size() / mp.devicePixelRatio()) if mp.devicePixelRatio() > 1 else mp
        at = btn.mapTo(widget, btn.rect().bottomRight()) + QPoint(-mp.width(), 4)
        p = QPainter(pm)
        p.drawPixmap(at, mp)
        p.end()
    pm.save(str(out / file))
    print("saved", out / file)


win.guide.set_off(True)  # no first-run steps in the pictures
win.switch_model(models.builtin_profile(cfg))  # the stand-in, as the engine
pump(lambda: win.engine.profile is not None and win.server_online(), 20)
pump(lambda: False, 0.5)
win.term.show_channel("chat")
win.term.clear_chat_screen()
win.simple.clear()
win.engine.clear_history()
win._send_text("/character ana")
pump(lambda: win.character is not None, 5)
pump(lambda: False, 0.5)
win._send_text("I didn't take anything. I swear. I just do their books.")
pump(lambda: win._stats["answers"] >= 1, 20)
pump(lambda: False, 1.5)
snap(win, "screenshot-story-panel.png")

# the editor: the library on the left, the card on the right
win.open_characters()
dlg = win._character_dlg
dlg.resize(1100, 760)
pump(lambda: False, 0.6)
snap(dlg, "screenshot-character-editor.png")
dlg.hide()

# the Simple view, with the ⚙ menu showing Character… and Save the story…
win.set_view("simple")
pump(lambda: False, 1.0)
menu = win.simple.gear_menu()
btn = win.simple.gear_btn
menu.popup(btn.mapToGlobal(btn.rect().bottomLeft()))
pump(lambda: False, 0.6)
snap(win, "screenshot-story-simple.png", menu=menu)
menu.close()
srv.shutdown()
