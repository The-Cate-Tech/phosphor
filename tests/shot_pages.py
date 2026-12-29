# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Screenshots for the README: CH1 (the engine's log), CH2 (a conversation and /doctor),
CH3 STATS, CH4 EXPERTS, the MODEL window, and an example /card.

The sandbox has no GPU, so the hardware readings, the model file's layout and the
engine's load report are stand-ins shaped like the reference workstation (5900X, RTX 4070 Ti Super plus an
RTX 4060 in the chipset slot) running a 30B mixture of experts with half its experts in
system RAM. The pages, the window and the engine plumbing are the real ones.

QT_QPA_PLATFORM=offscreen python tests/shot_pages.py docs/
SHOT_LOOK=modern (or glass, synthwave) makes the same pictures in that look, named
screenshot-chat-modern.png and so on. SHOT_LOOK=modern SHOT_STORE=1 makes the three
pictures of the store page (data/screenshots/) with an everyday conversation in them. GLASS is see-through: its pictures are laid over
a made-up desktop so the effect shows.
"""

import os
import stat
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["FAKE_LLAMA_TPS"] = "48"
os.environ["FAKE_LLAMA_PP"] = "910"
tmp = Path(tempfile.mkdtemp())
os.environ["XDG_DATA_HOME"] = str(tmp / "data")
LOOK = os.environ.get("SHOT_LOOK", "crt")
STORE = bool(os.environ.get("SHOT_STORE"))
# the store page's conversation (the answers are written by hand, like the readings below)
ASK_1 = "My landlord wants 60 days notice, but my lease says 30. Which one counts?"
ASK_2 = "Write that as a short, polite email."
if STORE:
    import json
    (tmp / "replies.json").write_text(json.dumps({
        ASK_1: "Usually the signed lease. If it says 30 days, a later request for 60 doesn't "
               "change it unless you both agreed in writing.\n\n"
               "Two things to check first:\n"
               "1. Whether you signed a renewal or an addendum with a new notice period.\n"
               "2. Your state's minimum notice, which can override a shorter one.\n\n"
               "I can't look at local law from here, so confirm the second one with a "
               "tenant help line.",
        ASK_2: "Subject: Notice period for my apartment\n\n"
               "Hello,\n\n"
               "Thank you for your message. My lease asks for 30 days' notice, so I plan to "
               "follow that. If there is a newer agreement that I missed, could you send me a "
               "copy?\n\n"
               "Thank you,\nSam"}))
    os.environ["FAKE_LLAMA_REPLIES"] = str(tmp / "replies.json")
(tmp / "data" / "phosphor").mkdir(parents=True)
(tmp / "data" / "phosphor" / "look.json").write_text('{"theme": "%s"}' % LOOK)

from PySide6.QtWidgets import QApplication  # noqa: E402

from make_gguf import write_tiny  # noqa: E402
from mock_strata import serve  # noqa: E402
from phosphor import config, gguf_info, hardware, llamacpp, models  # noqa: E402
from phosphor.plugins import load_registry  # noqa: E402
from phosphor.ui import window as window_mod  # noqa: E402

out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
GB = 1024 ** 3


STORE_NAMES = {"screenshot-chat.png": "phosphor-panel.png",
               "screenshot-simple.png": "phosphor-simple.png",
               "screenshot-picker.png": "phosphor-picker.png"}


def named(file: str) -> Path:
    if STORE:
        return out / STORE_NAMES[file]
    stem, dot, ext = file.rpartition(".")
    return out / (file if LOOK == "crt" else f"{stem}-{LOOK}.{ext}")


def snap(widget, file: str) -> None:
    """Save a picture of a window; a see-through one is laid over a made-up desktop."""
    if STORE and file not in STORE_NAMES:
        return
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap, QRadialGradient
    pm = widget.grab()
    if LOOK == "glass":
        desk = QPixmap(pm.size())
        desk.setDevicePixelRatio(pm.devicePixelRatio())
        p = QPainter(desk)
        w, h = pm.width() / pm.devicePixelRatio(), pm.height() / pm.devicePixelRatio()
        sky = QLinearGradient(0, 0, w, h)
        sky.setColorAt(0, QColor("#1d3b6b"))
        sky.setColorAt(0.5, QColor("#5b3a7a"))
        sky.setColorAt(1, QColor("#c2627a"))
        p.fillRect(0, 0, int(w), int(h), sky)
        for cx, cy, r, c in ((0.2, 0.25, 0.35, "#7fd0ff"), (0.75, 0.7, 0.4, "#ffb36b"),
                             (0.55, 0.15, 0.2, "#b8ffcf")):
            g = QRadialGradient(QPointF(w * cx, h * cy), w * r)
            col = QColor(c)
            col.setAlpha(170)
            g.setColorAt(0, col)
            g.setColorAt(1, QColor(0, 0, 0, 0))
            p.fillRect(0, 0, int(w), int(h), g)
        p.drawPixmap(0, 0, pm)
        p.end()
        pm = desk
    pm.save(str(named(file)))
    print("saved", named(file))


def gpus(busy: bool):
    return [hardware.GPU(0, "NVIDIA GeForce RTX 4070 Ti SUPER", 16376,
                         used_mb=12100 if busy else 11900, util=91.0 if busy else 3.0,
                         temp=66.0 if busy else 44.0, power=247.0 if busy else 24.0,
                         power_limit=285.0, driver="580.95.05", bus_id="0000:2b:00.0",
                         pcie_gen=4 if busy else 1, pcie_width=16, pcie_gen_max=4,
                         pcie_width_max=16),
            hardware.GPU(1, "NVIDIA GeForce RTX 4060", 8188, used_mb=310, util=1.0, temp=38.0,
                         power=11.0, power_limit=115.0, driver="580.95.05",
                         bus_id="0000:05:00.0", pcie_gen=1, pcie_width=4, pcie_gen_max=3,
                         pcie_width_max=4)]


HW = hardware.Hardware(cpu_model="AMD Ryzen 9 5900X 12-Core Processor", physical_cores=12,
                       threads=24, avx2=True, ram_gb=125.7, cpu_vendor="amd", cpu_family=25,
                       cpu_model_id=0x21, distro="Rocky Linux 10.2 (Red Quartz)",
                       distro_id="rocky", gpus=gpus(False))
state = {"busy": False}
hardware.query_gpus = lambda timeout=3.0: gpus(state["busy"])
models.discover_lmstudio = lambda *a, **k: []
hardware.storage_of = lambda path: {"device": "nvme0n1", "rotational": False, "kind": "NVMe SSD"}

# a Qwen3-30B-A3B-shaped layout: 48 layers, 128 experts with 8 firing, about 17.3 GB
info = gguf_info.ModelInfo(path="", arch="qwen3moe", name="Qwen3 30B A3B", n_layer=48,
                           n_expert=128, n_expert_used=8, n_ctx_train=40960, n_embd=2048,
                           n_params=30_532_000_000, file_type="Q4_K_M",
                           embed_bytes=int(0.17 * GB), output_bytes=int(0.25 * GB))
info.layers = [gguf_info.LayerBytes(i, experts=int(0.336 * GB), shared=0,
                                    other=int(0.021 * GB)) for i in range(48)]
info.size_bytes = info.tensor_bytes + 6_000_000

exe = tmp / "bin" / "llama-server"
exe.parent.mkdir(parents=True)
fake = HERE / "fake_llama_server.py"
exe.write_text(f"#!{sys.executable}\nimport runpy, sys\nsys.argv[0] = {str(fake)!r}\n"
               f"runpy.run_path({str(fake)!r}, run_name='__main__')\n")
exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
folder = tmp / "models"
folder.mkdir()
write_tiny(folder / "Qwen3-30B-A3B-Q4_K_M.gguf", n_expert=8, n_expert_used=2, n_layer=4)
info.path = str(folder / "Qwen3-30B-A3B-Q4_K_M.gguf")

srv, _, url = serve("tags")
cfg = config.load(Path("/nonexistent.toml"))
cfg["strata"]["url"] = url
cfg["tts"]["backend"] = "none"
cfg["ui"]["boot_animation"] = False
cfg["stt"]["preload"] = False
cfg["models"]["folders"] = [str(folder)]
cfg["llamacpp"]["command"] = str(exe)
cfg["llamacpp"]["port"] = 18777

app = QApplication(sys.argv)
win = window_mod.MainWindow(cfg, load_registry(), hw=HW)
win.resize(1440, 900)
win.show()
win.model_info = lambda path: info  # the stand-in layout above
# the stand-in llama-server has no CUDA libraries beside it; say what the reference workstation would have
llamacpp.backend_of = lambda exe: "cuda"
llamacpp.build_of = lambda exe: "b12017"


def pump(pred, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.01)
    return False


pump(lambda: win.server_online(), 5)
win.scan_models()
pump(lambda: win.models_scanned())
prof = next(p for p in win.known_profiles() if p.is_folder)
prof.device, prof.cpu_moe, prof.want_context = "gpu:0", 24, 16384
prof.size_gb = round(info.size_bytes / 1e9, 1)
prof.params, prof.quant = "30B", "Q4_K_M"
win.switch_model(prof)
pump(lambda: win.engine.profile is prof and win.model_btn.isEnabled() and win.server_online())
# what llama-server prints for this layout on a 16 GB card with 24 layers' experts in RAM
rep = llamacpp.LoadReport()
for line in ["print_info: n_layer = 48", "print_info: n_expert = 128",
             "print_info: n_expert_used = 8", "load_tensors: offloaded 49/49 layers to GPU",
             "load_tensors:  CUDA0 model buffer size =  9612.40 MiB",
             "load_tensors:  CPU_Mapped model buffer size =  8240.12 MiB",
             "llama_kv_cache:  CUDA0 KV buffer size =  1536.00 MiB",
             "sched_reserve:  CUDA0 compute buffer size =   552.00 MiB",
             "llama_context: n_ctx = 16384", "srv  server_run_i: model loaded"]:
    rep.feed(line)
llamacpp.current.report = rep
prof.context = 16384

win._send_text("explain how a CRT draws a picture")
pump(lambda: win._stats["answers"] == 1)
state["busy"] = True
win._send_text("/bench full")
pump(lambda: win._last_bench is not None, 60)
state["busy"] = False
win.sampler.poll()
pump(lambda: bool(win._live), 3)
win._live = {"cpu_util": 31.0, "cpu_temp": 61.0, "ram_used": 23.4, "gpus": gpus(True)}

for name, file in (("stats", "screenshot-stats.png"), ("experts", "screenshot-experts.png")):
    win.term.show_channel(name)
    win.term.refresh_page(name)
    pump(lambda: False, 0.6)
    snap(win, file)

# CH1: the engine's log from the load
win.term.show_channel("strata")
pump(lambda: False, 0.6)
snap(win, "screenshot.png")

# CH2: the conversation
win.term.show_channel("chat")
win.term.clear_chat_screen()
win.simple.clear()
if STORE:
    win.log.clear()
    win.engine.forget() if hasattr(win.engine, "forget") else None
    win.guide.set_off(True)
    win._send_text(ASK_1)
    pump(lambda: win._stats["answers"] == 2, 30)
    win._send_text(ASK_2)
    pump(lambda: win._stats["answers"] == 3, 30)
else:
    win._send_text("why does a CRT glow green?")
    pump(lambda: win._stats["answers"] == 2, 20)
pump(lambda: False, 1.5)
snap(win, "screenshot-chat.png")

# the same conversation in the Simple view (0.16): a plain chat window
win.set_view("simple")
pump(lambda: False, 1.0)
snap(win, "screenshot-simple.png")
win.set_view("full")

# CH2: the doctor (the stand-in Strata goes away first: it would be "still running")
srv.shutdown()
win.guide.set_off(True)  # no first-run nudges in the pictures
win.term.clear_chat_screen()
win._send_text("/doctor")
pump(lambda: "## DOCTOR" in "\n".join(str(a[0]) for k, a in win.term.tape.events
                                        if k == "print"), 10)
pump(lambda: False, 2.5)
snap(win, "screenshot-commands.png")

# an example /card
from phosphor.ui import card as card_mod  # noqa: E402
card_mod.card_dir = lambda: tmp / "cards"
win._send_text("/card")
if win.last_card and not STORE:
    import shutil
    shutil.copy(win.last_card, named("card-example.png"))
    print("saved", named("card-example.png"))

# the MODEL window on the PHOSPHOR tab, with LM Studio models on their own tab
from phosphor.models import Profile  # noqa: E402
from phosphor.ui import picker as picker_mod  # noqa: E402
picker_mod.strata_installed = lambda: True
picker_mod.home_short = lambda p: str(p).replace(str(folder), "~/Phosphor/models")
lm = [Profile(name=n, source="lmstudio", key=n, size_gb=sz) for n, sz in (
    ("lmstudio-community/gemma-3-4b-it-Q4_K_M", 3.3),
    ("bartowski/Dolphin3.0-Llama3.1-8B-Q4_K_M", 4.9))]
mine = [p for p in win.known_profiles() if p.is_folder] + [
    Profile(name="Qwen3-1.7B-Q8_0", source="folder", kind="llamacpp", size_gb=1.8,
            path=str(folder / "Qwen3-1.7B-Q8_0.gguf"), quant="Q8_0", params="1.7B",
            thinks=True).with_style("plain"),
    Profile(name="ollama/qwen3-8b", source="folder", kind="llamacpp", size_gb=5.2,
            path=str(folder / "ollama/qwen3-8b/qwen3-8b.gguf")).with_style("plain")]
if STORE:  # describe the full layout, not the tiny stand-in file
    mine[0].note = info.summary()
dlg = picker_mod.ModelPicker(cfg, win.engine.profile, win, hw=HW,
                             discover=lambda: mine + lm, state_path=tmp / "picker.json")
dlg.resize(1100, 680)
dlg.show()
pump(lambda: dlg.scanned, 5)
pump(lambda: False, 0.4)
snap(dlg, "screenshot-picker.png")
dlg.reject()

llamacpp.stop_current()
